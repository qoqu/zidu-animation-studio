// generate_handler.go is the P0-AI-1 "AI 一键生成按钮" entry
// point. The canvas UI calls POST /api/v1/nodes/{id}/generate
// with an optional model_key + prompt + ref_assets; the handler
// resolves the model via the 4-layer provider resolver, calls
// the provider, and creates an Asset row in the project for the
// output (image / video / text depending on node type).
//
// B1.1 implementation: synchronous. The HTTP request blocks
// until the provider returns. P0-AI-4 (SSE task panel) will
// replace this with a real background task pool + SSE progress
// events. For now, the goal is "the button works end-to-end" —
// even a 30s synchronous call is good enough to demo.
//
// Endpoint shape (P0-AI-1):
//
//	POST /api/v1/nodes/{id}/generate
//	  body: { model_key?, prompt?, ref_assets?, params? }
//	  resp: 200 TaskInfo (state=succeeded|failed)
//
//	GET /api/v1/tasks/{id}
//	  resp: 200 TaskInfo (the persisted task record)
package api

import (
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"strings"
	"sync"
	"time"

	"github.com/go-chi/chi/v5"
	"github.com/google/uuid"
	"zidu-animation-studio-v5/backend/internal/asset"
	"zidu-animation-studio-v5/backend/internal/node"
	"zidu-animation-studio-v5/backend/internal/provider"
)

// TaskInfo is the JSON shape returned by /generate + /tasks/{id}.
// Mirrors the frontend Generate.TaskInfo type in lib/api.ts.
type TaskInfo struct {
	ID              string  `json:"id"`
	NodeID          string  `json:"node_id"`
	State           string  `json:"state"` // pending|running|succeeded|failed
	Progress        int     `json:"progress"` // 0-100
	ModelKey        string  `json:"model_key"`
	Error           string  `json:"error"`
	OutputAssetID   string  `json:"output_asset_id"`
	OutputURL       string  `json:"output_url"`
	CostRMB         float64 `json:"cost_rmb"`
	DurationMs      int64   `json:"duration_ms"`
	CreatedAt       string  `json:"created_at"`
	FinishedAt      string  `json:"finished_at"`
}

// GenerateRequest is the body of POST /nodes/{id}/generate.
type GenerateRequest struct {
	ModelKey   string                 `json:"model_key"`
	Prompt     string                 `json:"prompt"`
	RefAssets  []string               `json:"ref_assets"`
	Params     map[string]interface{} `json:"params"`
}

// taskStore is a process-local in-memory store for tasks.
// B1.1 keeps tasks here; P0-AI-4 will swap to SQLite.
type taskStore struct {
	mu   sync.RWMutex
	task map[string]TaskInfo
}

var globalTasks = &taskStore{task: make(map[string]TaskInfo)}

func (s *taskStore) put(t TaskInfo) {
	s.mu.Lock()
	defer s.mu.Unlock()
	s.task[t.ID] = t
	// P0-AI-4: notify all SSE subscribers of the new state.
	// We always publish on put; the broker is no-op when no
	// subscribers are attached (a single map lookup).
	globalBroker.Publish(t.ID, Event{Type: "state", Task: t})
}

func (s *taskStore) get(id string) (TaskInfo, bool) {
	s.mu.RLock()
	defer s.mu.RUnlock()
	t, ok := s.task[id]
	return t, ok
}

// NewGenerateHandler returns POST /nodes/{id}/generate handler.
// Kept as a closure (rather than a struct method) because it
// reads only package-globals (provider.Default, globalTasks) and
// the node store passed in. P1-UX-6 also wires the asset
// store + storage dir for auto-mount.
func NewGenerateHandler(nodeStore *node.Store, assetStore *asset.Store, storageDir string) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		// path is /api/v1/nodes/{id}/generate
		// chi URL param "id" is the node id
		nodeID := chi.URLParam(r, "id")
		if nodeID == "" {
			http.Error(w, "node id required", http.StatusBadRequest)
			return
		}
		n, err := nodeStore.Get(r.Context(), nodeID)
		if err != nil {
			http.Error(w, fmt.Sprintf("node not found: %v", err), http.StatusNotFound)
			return
		}

		var req GenerateRequest
		if r.ContentLength > 0 {
			if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
				http.Error(w, fmt.Sprintf("bad json: %v", err), http.StatusBadRequest)
				return
			}
		}

		// Resolve model key. If the client passed an explicit
		// model_key, use it; otherwise walk the resolver.
		// For now we just look up directly in the registry;
		// the resolver 4-layer chain (node/project/stage/registry)
		// can be plugged in once we wire node.model_key
		// reads (C6). B1.1 keeps the surface tiny.
		chosenKey := req.ModelKey
		if chosenKey == "" {
			// pick a default per node type
			chosenKey = defaultModelForNodeType(n.Type)
		}
		if chosenKey == "" {
			http.Error(w, "no model_key given and no default for node type", http.StatusBadRequest)
			return
		}
		// P0-AI-4: model lookup happens in the background worker.
		// We don't validate it here — a bad model_key will
		// fail the task asynchronously, and the SSE stream
		// will deliver the error to the client.
		_ = chosenKey // referenced via runGenerate below

		// Build the generation request
		prompt := req.Prompt
		if prompt == "" {
			// fall back to node.prompt metadata
			if pm, ok := n.Metadata["prompt"].(string); ok {
				prompt = pm
			}
		}
		if prompt == "" {
			http.Error(w, "no prompt in request and node has no prompt metadata", http.StatusBadRequest)
			return
		}

		task := TaskInfo{
			ID:        uuid.NewString(),
			NodeID:    nodeID,
			ModelKey:  chosenKey,
			State:     "running",
			Progress:  0,
			CreatedAt: time.Now().UTC().Format(time.RFC3339),
		}
		globalTasks.put(task)

		// P0-AI-4: generate is now ASYNC. We return immediately
		// with state=running; the actual provider call runs in
		// a background goroutine and pushes state transitions
		// through the broker. SSE subscribers on /tasks/{id}/events
		// will see the updates.
		//
		// We pass a NEW context (not r.Context()) so the call
		// survives the HTTP request returning. We use a 5-min
		// hard cap to keep the goroutine pool bounded.
		bgCtx, bgCancel := context.WithTimeout(context.Background(), 5*time.Minute)
		_ = bgCancel // captured by goroutine; no defer on the handler path
		chosenPrompt := prompt
		// P1-UX-6: pass node + asset store + storage dir so the
		// background worker can auto-mount the remote URL.
		var mounter *AssetMounter
		if assetStore != nil && storageDir != "" {
			mounter = NewAssetMounter(storageDir, assetStore)
		}
		go runGenerate(bgCtx, n, task.ID, chosenKey, chosenPrompt, req.RefAssets, req.Params, mounter, assetStore)

		writeJSON(w, http.StatusOK, task)
	})
}

// runGenerate is the background worker for one task. It pulls
// the live task record, calls the provider, updates state +
// progress, and publishes through the broker on every
// transition. Errors are captured into the task.Error field
// so the SSE consumer sees them. P1-UX-6: on success, the
// remote URL is auto-mounted to local storage and the task
// is updated with output_asset_id + a local /storage URL.
func runGenerate(ctx context.Context, n *node.Node, taskID string, modelKey string, prompt string, refAssets []string, params map[string]interface{}, mounter *AssetMounter, assetStore *asset.Store) {
	// Mark progress: queued -> submitted to provider
	if t, ok := globalTasks.get(taskID); ok {
		t.Progress = 10
		globalTasks.put(t)
	}

	start := time.Now()

	// P1-UX-API: if params has api_preset, construct a custom HTTP
	// provider on-the-fly instead of using the registry. This lets
	// each node call any OpenAI-compatible API (volces/agnes/ai666/...)
	// with user-supplied URL + Key + Model.
	var p provider.Provider
	var err error
	if presetKey, hasPreset := params["api_preset"].(string); hasPreset && presetKey != "" {
		cfg := provider.CustomHTTPConfig{
			APIURL:            getStringParam(params, "api_url"),
			APIKey:            getStringParam(params, "api_key"),
			Model:             getStringParam(params, "model_id"),
			RequestMode:       getStringParam(params, "request_mode"),
			Quality:           getStringParam(params, "quality"),
			Ratio:             getStringParam(params, "ratio"),
			ExtraJSON:         getStringParam(params, "extra_json"),
			SeedanceInputMode: getStringParam(params, "seedance_input_mode"),
			Prompt:            prompt,
		}
		p = provider.NewCustomHTTP(cfg)
	} else {
		p, err = provider.Default().Get(modelKey)
		if err != nil {
			if t, ok := globalTasks.get(taskID); ok {
				t.State = "failed"
				t.Error = "model lookup: " + err.Error()
				t.FinishedAt = time.Now().UTC().Format(time.RFC3339)
				globalTasks.put(t)
			}
			return
		}
	}

	// P1-UX-2: resolve asset IDs -> local /storage URLs that
	// image-i2i / video-i2v providers can fetch. Best-effort:
	// if a refAsset id no longer exists, we just skip it (don't
	// fail the whole generation). The raw asset-id list is
	// still kept in Extra["ref_assets"] for debugging / for
	// providers that want to look it up themselves.
	refURLs := resolveRefURLs(ctx, assetStore, refAssets)
	resp, err := p.Generate(ctx, provider.GenerationRequest{
		Prompt:          prompt,
		ReferenceImages: refURLs,
		Extra: map[string]interface{}{
			"params":     params,
			"ref_assets": refAssets,
		},
	})
	dur := time.Since(start)

	// Re-read latest task (in case of concurrent updates) and
	// apply the result on top of it.
	t, ok := globalTasks.get(taskID)
	if !ok {
		// task was deleted from store mid-flight; nothing to update
		return
	}
	t.DurationMs = dur.Milliseconds()
	t.CostRMB = resp.CostRMB
	if err != nil {
		t.State = "failed"
		t.Error = err.Error()
		t.Progress = 0
		t.FinishedAt = time.Now().UTC().Format(time.RFC3339)
		globalTasks.put(t)
		return
	}
	t.State = "succeeded"
	t.Progress = 100
	t.FinishedAt = time.Now().UTC().Format(time.RFC3339)
	if len(resp.Outputs) > 0 {
		t.OutputURL = resp.Outputs[0].URL
	}
	// P1-UX-6: auto-mount the remote URL to local storage.
	// Best-effort: a mount failure is surfaced as a warning
	// in task.Error (so SSE consumers see it) but does NOT
	// downgrade the task to failed.
	if mounter != nil && t.OutputURL != "" && !strings.HasPrefix(t.OutputURL, "/storage/") {
		assetType := nodeTypeToAssetType(n.Type)
		if assetType != "" {
			mr, mErr := mounter.Mount(ctx, n.ProjectID, n.ID, t.OutputURL,
				assetType, prompt, modelKey, t.CostRMB)
			if mErr != nil {
				t.Error = "mount warning: " + mErr.Error()
			} else {
				t.OutputAssetID = mr.AssetID
				t.OutputURL = "/storage/" + mr.StorageKey
			}
			globalTasks.put(t)
		}
	}
	globalTasks.put(t)
}

// NewTaskGetHandler returns GET /tasks/{id}.
func NewTaskGetHandler() http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		id := chi.URLParam(r, "id")
		t, ok := globalTasks.get(id)
		if !ok {
			http.Error(w, "task not found", http.StatusNotFound)
			return
		}
		writeJSON(w, http.StatusOK, t)
	})
}

// NewTaskEventsHandler returns GET /tasks/{id}/events as a
// Server-Sent Events stream. The first event sent is a snapshot
// of the current task state, then every subsequent state
// transition (queued/submitted/succeeded/failed) is published
// until the task reaches a terminal state and the connection
// is closed.
//
// P0-AI-4: replaces the polling-based /tasks/{id} with a
// push-based stream. Clients use EventSource on the frontend.
func NewTaskEventsHandler() http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		id := chi.URLParam(r, "id")
		t, ok := globalTasks.get(id)
		if !ok {
			http.Error(w, "task not found", http.StatusNotFound)
			return
		}

		// SSE headers
		w.Header().Set("Content-Type", "text/event-stream")
		w.Header().Set("Cache-Control", "no-cache")
		w.Header().Set("Connection", "keep-alive")
		w.Header().Set("X-Accel-Buffering", "no") // disable nginx buffering
		w.WriteHeader(http.StatusOK)

		flusher, ok := w.(http.Flusher)
		if !ok {
			http.Error(w, "streaming unsupported", http.StatusInternalServerError)
			return
		}

		// Subscribe FIRST so we don't miss the first event.
		// Subscribe takes a context tied to the request; when
		// the client disconnects, ctx.Done() fires and the
		// broker cleans up.
		subCtx, cancel := context.WithCancel(r.Context())
		defer cancel()
		events := globalBroker.Subscribe(subCtx, id, t)

		// Heartbeat: keep the connection alive through proxies.
		// Every 15s we send a comment line. EventSource ignores
		// comments; intermediate proxies will see the bytes
		// and not idle-close the connection.
		heartbeat := time.NewTicker(15 * time.Second)
		defer heartbeat.Stop()

		for {
			select {
			case <-r.Context().Done():
				return
			case <-heartbeat.C:
				if _, err := w.Write([]byte(": ping\n\n")); err != nil {
					return
				}
				flusher.Flush()
			case ev, ok := <-events:
				if !ok {
					// broker closed the channel (context cancel)
					return
				}
				payload, err := json.Marshal(ev.Task)
				if err != nil {
					continue
				}
				// SSE format: "data: <json>\n\n"
				if _, err := w.Write([]byte("data: ")); err != nil {
					return
				}
				if _, err := w.Write(payload); err != nil {
					return
				}
				if _, err := w.Write([]byte("\n\n")); err != nil {
					return
				}
				flusher.Flush()
				// Terminal states close the connection.
				if ev.Task.State == "succeeded" || ev.Task.State == "failed" {
					return
				}
			}
		}
	})
}

// defaultModelForNodeType picks a reasonable first model for
// a node type. B1.1 is intentionally dumb; B2 will replace this
// with the resolver 4-layer fallback.
func defaultModelForNodeType(nt node.NodeType) string {
	switch nt {
	case node.TypeImage, node.TypeCharacter, node.TypeScene, node.TypeProp, node.TypeStoryboard:
		return "image:dashscope:qwen-image-plus"
	case node.TypeVideo:
		return "video:dashscope:wan2.2-i2v-flash"
	case node.TypeScript, node.TypeEpisodePlan, node.TypeSubtitles, node.TypeStyleBaseline:
		return "llm:dashscope:qwen3.7-plus"
	}
	return ""
}

// resolveRefURLs turns a list of asset ids (from P1-UX-2's
// ref_assets request field) into the /storage/... URLs that
// image-i2i / video-i2v providers actually fetch. Best-effort:
// missing or broken asset rows are silently skipped so a
// single bad ref does not poison the whole generation.
// assetStore may be nil (older tests / no-asset envs) in which
// case we return nil.
func resolveRefURLs(ctx context.Context, assetStore *asset.Store, refAssets []string) []string {
	if assetStore == nil || len(refAssets) == 0 {
		return nil
	}
	out := make([]string, 0, len(refAssets))
	for _, id := range refAssets {
		if id == "" {
			continue
		}
		a, err := assetStore.Get(ctx, id)
		if err != nil || a == nil || a.StorageKey == "" {
			continue
		}
		// local /storage/... mount; provider can http.Get this
		// directly. (mock providers ignore the field; that's
		// fine for now.)
		out = append(out, "/storage/"+a.StorageKey)
	}
	return out
}

// getStringParam safely extracts a string from a params map.
// Returns "" if the key is missing or the value is not a string.
func getStringParam(m map[string]interface{}, key string) string {
	if v, ok := m[key].(string); ok {
		return v
	}
	return ""
}
