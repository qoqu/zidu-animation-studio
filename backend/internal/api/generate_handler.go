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
	"encoding/base64"
	"encoding/json"
	"fmt"
	"net/http"
	"strings"
	"sync"
	"time"

	"github.com/go-chi/chi/v5"
	"github.com/google/uuid"
	"zidu-animation-studio-v5/backend/internal/asset"
	"zidu-animation-studio-v5/backend/internal/connection"
	"zidu-animation-studio-v5/backend/internal/node"
	"zidu-animation-studio-v5/backend/internal/project"
	"zidu-animation-studio-v5/backend/internal/provider"
	"zidu-animation-studio-v5/backend/internal/workflow"
	"zidu-animation-studio-v5/backend/internal/workflow/stages"
)

// TaskInfo is the JSON shape returned by /generate + /tasks/{id}.
// Mirrors the frontend Generate.TaskInfo type in lib/api.ts.
type TaskInfo struct {
	ID              string  `json:"id"`
	NodeID          string  `json:"node_id"`
	State           string  `json:"state"` // pending|running|succeeded|failed
	Progress        int     `json:"progress"` // 0-100
	ModelKey        string  `json:"model_key"`
	// ActualLLM is the model the stage runner actually
	// invoked for this task, distinct from ModelKey which
	// is the user's request. They may differ when the
	// fallback chain dropped down to the mock provider
	// (ActualLLM starts with "mock:") or the dashscope
	// free tier was exhausted and the chain fell through
	// (ActualLLM shows the first successful model name,
	// or "mock:mock-chat" if everything failed). The
	// frontend uses this to render a degraded-run banner
	// so users can see their task ran on a mock instead
	// of the model they picked.
	ActualLLM       string  `json:"actual_llm"`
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
// the stores passed in. P1-UX-6 also wires the asset
// store + storage dir for auto-mount.
//
// P1-UX-fox Step 3: also wires the workflow registry + project
// store + connection store + node store so the handler can
// dispatch by node type to the 16-stage runner. Script /
// episode_plan / character / scene / prop / storyboard /
// subtitles nodes route to the appropriate Stage.Execute().
// image / video / concatenate nodes keep the legacy provider
// path (the workflow runner doesn't generate raw image/video
// bytes — it orchestrates them, not produce them).
//
// The nodeStore is passed twice: once for the read-only node
// lookup at the top of the request, and once via Deps.Node so
// the stage-runner path can write spawned_node_ids back onto
// the origin node. The two parameters are intentionally the
// same instance (router.go wires a single *node.Store).
func NewGenerateHandler(nodeStore *node.Store, assetStore *asset.Store, connStore *connection.Store, projectStore *project.Store, registry *workflow.Registry, storageDir string) http.Handler {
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

		// Resolve model key. Resolution order (highest → lowest):
		//   1. req.ModelKey (前端 body 显式传, 临时覆盖)
		//   2. n.Metadata["model_key"] (节点级持久化, "保存到节点"按钮写入)
		//   3. projectKeys["llm"|"image"|"video"] (项目级 default_model_keys)
		//   4. defaultModelForNodeType(n.Type) (按类型硬编码兜底)
		// 注: 3 走 stage runner 的 StageInput.ProjectKeys 路径已通;
		//    direct provider 路径 (image/video/concatenate/post) 这里额外取一次。
		chosenKey := req.ModelKey
		if chosenKey == "" {
			if mk, ok := n.Metadata["model_key"].(string); ok && mk != "" {
				chosenKey = mk
			}
		}
		if chosenKey == "" {
			// 项目级 default_model_keys 兜底 (loadProjectKeys 走 SQL 读项目)
			pk := loadProjectKeys(r.Context(), projectStore, n.ProjectID)
			if pk != nil {
				switch n.Type {
				case node.TypeImage, node.TypeCharacter, node.TypeScene, node.TypeProp, node.TypeStoryboard:
					if v, ok := pk["image"]; ok && v != "" {
						chosenKey = v
					}
				case node.TypeVideo:
					if v, ok := pk["video"]; ok && v != "" {
						chosenKey = v
					}
				case node.TypeScript, node.TypeEpisodePlan, node.TypeStyleBaseline, node.TypeSubtitles, node.TypeConcatenate, node.TypePost:
					if v, ok := pk["llm"]; ok && v != "" {
						chosenKey = v
					}
				}
			}
		}
		if chosenKey == "" {
			// pick a default per node type (硬编码兜底)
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
		if prompt == "" && n.Type != node.TypeScript {
			// fall back to node.prompt metadata
			if pm, ok := n.Metadata["prompt"].(string); ok {
				prompt = pm
			}
		}
		if prompt == "" && n.Type != node.TypeScript {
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
		// P1-UX-fox Step 3: pass the workflow deps so
		// runGenerate can dispatch script / episode_plan /
		// character / scene / prop / storyboard / subtitles
		// to the 16-stage runner. The legacy provider path
		// stays for image / video / concatenate.
		go runGenerate(bgCtx, n, nodeStore, task.ID, chosenKey, chosenPrompt, req.RefAssets, req.Params, mounter, assetStore, connStore, projectStore, registry)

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
//
// P1-UX-fox Step 3: dispatches to the 16-stage workflow
// runner for nodes that have a Stage equivalent
// (script / episode_plan / character / scene / prop /
// storyboard / subtitles / concatenate_subtitles). The
// legacy provider-direct path is used for image / video /
// concatenate nodes — those are media-producing stages that
// the workflow runner doesn't run itself.
func runGenerate(ctx context.Context, n *node.Node, nodeStore *node.Store, taskID string, modelKey string, prompt string, refAssets []string, params map[string]interface{}, mounter *AssetMounter, assetStore *asset.Store, connStore *connection.Store, projectStore *project.Store, registry *workflow.Registry) {
	// Mark progress: queued -> submitted to provider
	if t, ok := globalTasks.get(taskID); ok {
		t.Progress = 10
		globalTasks.put(t)
	}

	// 2026-07-10 P1-UX-ModelSettings: 节点详情面板下拉选 preset:xxx 形式
	// (来自全局模型设置 49 个小狐狸预设),后端从 node.metadata 同步把
	// api_preset/api_url/api_key/model_id/quality/ratio/extra_json/
	// request_mode/seedance_input_mode 8 个字段补到 params (如果 params 里没有)
	// 这样 direct provider 路径 (image/video/post/concatenate) 跟 stage runner
	// 路径都认到,params.api_preset 非空走 custom_http 路径而不是 registry 默认
	//
	// 2026-07-14 P2-AISettings-Revived: 抄小狐狸画布两栏 AI 设置面板
	// 引入 project 级 ai_settings (api_url/api_key/model/request_mode/
	// quality/ratio/extra_json/seedance_input_mode), 这里在节点 metadata
	// 之前优先读 project 级 (capability = "llm" | "image" | "video")。
	// 能力映射跟 stage 1 兼容: type_image 等走 image, type_video 走 video,
	// type_script/episode_plan/style_baseline/subtitles/concatenate/post 走 llm。
	if projectStore != nil {
		cap := capabilityForNodeType(n.Type)
		if cap != "" {
			if p, err := projectStore.Get(ctx, n.ProjectID); err == nil && p != nil {
				if entry, ok := p.AISettings[cap]; ok {
					// project 级覆盖 metadata 级; metadata 仍可显式 override
					if entry.APIURL != "" {
						params["api_url"] = entry.APIURL
					}
					if entry.APIKey != "" {
						params["api_key"] = entry.APIKey
					}
					if entry.Model != "" {
						params["model_id"] = entry.Model
					}
					if entry.RequestMode != "" {
						params["request_mode"] = entry.RequestMode
					}
					if entry.Quality != "" {
						params["quality"] = entry.Quality
					}
					if entry.Ratio != "" {
						params["ratio"] = entry.Ratio
					}
					if entry.ExtraJSON != "" {
						params["extra_json"] = entry.ExtraJSON
					}
					if entry.SeedanceInputMode != "" {
						params["seedance_input_mode"] = entry.SeedanceInputMode
					}
					if entry.PresetKey != "" && entry.PresetKey != params["api_preset"] {
						params["api_preset"] = strings.TrimPrefix(entry.PresetKey, "preset:")
					}
				}
			}
		}
	}
	if n.Metadata != nil {
		for _, k := range []string{"api_preset", "api_url", "api_key", "model_id", "quality", "ratio", "extra_json", "request_mode", "seedance_input_mode"} {
			if v, ok := n.Metadata[k].(string); ok && v != "" {
				if _, exists := params[k]; !exists {
					params[k] = v
				}
			}
		}
		// preset:xxx 形式: 从 AI_PRESETS 列表查完整配置填到 params
		if presetKey, ok := n.Metadata["model_key"].(string); ok && strings.HasPrefix(presetKey, "preset:") {
			presetName := strings.TrimPrefix(presetKey, "preset:")
			if params["api_preset"] == nil || params["api_preset"] == "" {
				params["api_preset"] = presetName
			}
		}
	}

	// P1-UX-fox Step 3: dispatch by node type. The 16-stage
	// runner is the source of truth for the "business logic"
	// stages (script / episode_plan / asset extraction /
	// storyboard / subtitles); image / video / concatenate
	// keep the direct-provider path because the runner
	// orchestrates but does not produce raw media bytes.
	if registry != nil && projectStore != nil {
		if sid, ok := nodeTypeToStageID(n.Type); ok {
			runGenerateViaStages(ctx, n, nodeStore, taskID, sid, prompt, params, projectStore, registry, connStore)
			return
		}
		// script is special: it runs three stages back-to-back
		// (stage_0 novel→segments, stage_2 segments→assets,
		// stage_4 assets+segments→panels) and spawns 13 child
		// nodes + data_flow edges.
		if n.Type == node.TypeScript {
			runGenerateScriptThreeStage(ctx, n, nodeStore, taskID, prompt, params, projectStore, registry, connStore)
			return
		}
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
	} else if strings.HasPrefix(modelKey, "custom:llm:") {
		// 2026-07-09 P1-UX-LLM-CustomConfig: 节点 metadata 存的 custom:llm:base64(json)
		// 在 direct provider 路径也解一遭。stage runner 路径 (stages.parseCustomLLMKey) 已
		// 支持,现在 image/video/post/concatenate 这些直调 provider 的节点也能走。
		p = parseCustomLLMKeyLocal(modelKey)
		if p == nil {
			if t, ok := globalTasks.get(taskID); ok {
				t.State = "failed"
				t.Error = "custom:llm: key 格式错误,需要 base64({api_url, api_key, model})"
				t.FinishedAt = time.Now().UTC().Format(time.RFC3339)
				globalTasks.put(t)
			}
			return
		}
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

// ----------------------------------------------------------------------
// P1-UX-fox Step 3: workflow runner integration
// ----------------------------------------------------------------------

// capabilityForNodeType returns the capability class
// ("llm" | "image" | "video") used to look up project-level
// ai_settings overrides. Empty means the node has no
// project-level AI configuration (e.g. style_baseline).
func capabilityForNodeType(nt node.NodeType) string {
	switch nt {
	case node.TypeImage, node.TypeCharacter, node.TypeScene, node.TypeProp, node.TypeStoryboard:
		return "image"
	case node.TypeVideo:
		return "video"
	case node.TypeScript, node.TypeEpisodePlan, node.TypeSubtitles, node.TypeConcatenate, node.TypePost:
		return "llm"
	}
	return ""
}

// nodeTypeToStageID maps a v5 canvas node type to its equivalent
// workflow stage. Nodes that produce raw media bytes (image /
// video / concatenate) are intentionally NOT mapped here —
// those keep the direct provider path because the workflow
// runner orchestrates media production but does not run the
// image / video providers itself.
//
// Script is also not mapped: it triggers a three-stage run
// (see runGenerateScriptThreeStage) that ends with bulk node
// spawning.
func nodeTypeToStageID(nt node.NodeType) (workflow.StageID, bool) {
	switch nt {
	case node.TypeEpisodePlan:
		return workflow.Stage05Episode, true
	case node.TypeStyleBaseline:
		return workflow.Stage1Init, true
	case node.TypeCharacter:
		return workflow.Stage3aCharacter, true
	case node.TypeScene:
		return workflow.Stage3bScene, true
	case node.TypeProp:
		return workflow.Stage3cProp, true
	case node.TypeStoryboard:
		return workflow.Stage4Storyboard, true
	case node.TypeSubtitles:
		return workflow.Stage8Subtitles, true
	}
	return "", false
}

// runGenerateViaStages is the single-stage path: dispatch one
// canvas node's "AI 一键生成" to its workflow stage and write
// the stage's StageOutput back into the node's metadata. No
// downstream node spawning happens here — a character node
// just becomes "this character has been prompt-generated", a
// storyboard node becomes "this panel has been prompt-generated".
//
// The work is published through the global task broker so SSE
// consumers see progress + the final state. We update the
// task's OutputURL with a JSON-encoded dump of the stage output
// (a canvas-side fallback when no real media URL exists).
//
// Captures nodeStore from the enclosing NewGenerateHandler
// closure so we don't have to thread it through the call chain.
func runGenerateViaStages(ctx context.Context, n *node.Node, nodeStore *node.Store, taskID string, sid workflow.StageID, prompt string, params map[string]interface{}, projectStore *project.Store, registry *workflow.Registry, connStore *connection.Store) {
	stage, err := registry.Get(sid)
	if err != nil {
		markStageTaskFailed(taskID, "stage not found: "+err.Error())
		return
	}

	// Build StageInput. source_text is the standard carrier
	// for novel text / prompt text; the stages know to look
	// there. We also pre-populate params with type-specific
	// hints (e.g. asset_manifest for character nodes) when
	// they're available in the request.
	projectKeys := loadProjectKeys(ctx, projectStore, n.ProjectID)
	input := workflow.StageInput{
		PID:         n.ProjectID,
		Params:      cloneStringMap(params),
		Upstream:    map[workflow.StageID]workflow.StageOutput{},
		ProjectKeys: projectKeys,
	}
	if _, ok := input.Params["source_text"]; !ok && prompt != "" {
		input.Params["source_text"] = prompt
	}

	// Progress: 30 → submitted
	updateTaskProgress(taskID, 30)

	start := time.Now()
	out, execErr := stage.Execute(ctx, input)
	gate, _ := stage.Gate(input, out)
	dur := time.Since(start)

	if execErr != nil {
		markStageTaskFailed(taskID, "stage execute: "+execErr.Error())
		return
	}
	if !gate.Pass {
		// Build detailed gate failure message so the user can see which checks failed.
		failedNames := []string{}
		for _, c := range gate.Details {
			if !c.Passed {
				failedNames = append(failedNames, c.Name+"("+c.Message+")")
			}
		}
		markStageTaskFailed(taskID, fmt.Sprintf("gate failed: score=%.0f failed=[%s]", gate.Score, strings.Join(failedNames, ",")))
		return
	}

	// Write the stage output back to the node's metadata.
	// We keep the existing metadata and overlay the data +
	// gate + the LLM model name (so the user can see which
	// LLM was used).
	meta := map[string]interface{}{}
	for k, v := range n.Metadata {
		meta[k] = v
	}
	meta["stage_output"] = out.Data
	meta["gate_score"] = gate.Score
	if model, ok := out.Data["llm_model"].(string); ok {
		meta["llm_model"] = model
	}
	meta["stage_id"] = string(sid)
	meta["generated_at"] = time.Now().UTC().Format(time.RFC3339)

	if _, err := nodeStore.Update(ctx, n.ID, node.UpdateInput{Metadata: &meta}); err != nil {
		// Fall back to the direct node store call.
		markStageTaskFailed(taskID, "write metadata: "+err.Error())
		return
	}

	// Publish a final task record. We don't have a media URL
	// to point at (this is a text-generation stage), so we
	// embed the StageOutput as a JSON blob in OutputURL. The
	// frontend knows to JSON.parse it when state=succeeded
	// and output_url starts with "data:application/json".
	updateTaskSucceeded(taskID, dur, out.CostRMB, out.LLMModel, "data:application/json;base64,"+encodeJSONB64(out))
}

// runGenerateScriptThreeStage is the script node's "AI 一键
// 生成" path. It runs three workflow stages back-to-back:
//
//	Stage 0   (novel → segments / 剧本段落)
//	Stage 2   (segments → asset_manifest / 抽资产: 角色/场景/道具)
//	Stage 4   (asset_manifest + segments → panels / 6 panel 故事板)
//
// After Stage 4, SpawnFromScript creates one node per
// character / scene / prop / panel (13 nodes typical) and
// wires a data_flow edge from the script node to each. The
// origin node's metadata gets episode_plan + spawned_node_ids.
//
// The whole sequence runs in a single background goroutine
// so the SSE stream can emit "running" → "succeeded" cleanly.
// Any stage failure aborts the sequence and reports the
// failed stage id in the task error.
//
// Captures nodeStore from the enclosing closure.
func runGenerateScriptThreeStage(ctx context.Context, n *node.Node, nodeStore *node.Store, taskID string, prompt string, params map[string]interface{}, projectStore *project.Store, registry *workflow.Registry, connStore *connection.Store) {
	projectKeys := loadProjectKeys(ctx, projectStore, n.ProjectID)

	// Stage 0: novel → segments.
	updateTaskProgress(taskID, 15)
	stage0Out, err := runOneStage(ctx, registry, workflow.Stage0Script, workflow.StageInput{
		PID: n.ProjectID,
		Params: map[string]interface{}{
			"source_text": firstNonEmpty(stringFromParams(params, "source_text"), stringFromMeta(n.Metadata, "source_text"), prompt),
		},
		Upstream:    map[workflow.StageID]workflow.StageOutput{},
		ProjectKeys: projectKeys,
	})
	if err != nil {
		markStageTaskFailed(taskID, "stage 0: "+err.Error())
		return
	}

	// Stage 0.5: segments → episode_plans (3-act beats per
	// episode). Without this, Stage 2's "no episode_plans text
	// to extract from" gate trips. The mock LLM makes this
	// fast and deterministic.
	updateTaskProgress(taskID, 30)
	stage05Out, err := runOneStage(ctx, registry, workflow.Stage05Episode, workflow.StageInput{
		PID:         n.ProjectID,
		Params:      map[string]interface{}{},
		Upstream:    map[workflow.StageID]workflow.StageOutput{workflow.Stage0Script: stage0Out},
		ProjectKeys: projectKeys,
	})
	if err != nil {
		markStageTaskFailed(taskID, "stage 0.5: "+err.Error())
		return
	}

	// Stage 2: episode_plans → asset_manifest.
	updateTaskProgress(taskID, 55)
	stage2Out, err := runOneStage(ctx, registry, workflow.Stage2Assets, workflow.StageInput{
		PID:         n.ProjectID,
		Params:      map[string]interface{}{},
		Upstream:    map[workflow.StageID]workflow.StageOutput{workflow.Stage05Episode: stage05Out},
		ProjectKeys: projectKeys,
	})
	if err != nil {
		markStageTaskFailed(taskID, "stage 2: "+err.Error())
		return
	}

	// Stage 4: asset_manifest + segments → panels.
	updateTaskProgress(taskID, 80)
	stage4Out, err := runOneStage(ctx, registry, workflow.Stage4Storyboard, workflow.StageInput{
		PID: n.ProjectID,
		Params: map[string]interface{}{},
		Upstream: map[workflow.StageID]workflow.StageOutput{
			workflow.Stage0Script:  stage0Out,
			workflow.Stage05Episode: stage05Out,
			workflow.Stage2Assets:  stage2Out,
		},
		ProjectKeys: projectKeys,
	})
	if err != nil {
		markStageTaskFailed(taskID, "stage 4: "+err.Error())
		return
	}

	// Combine the three outputs into a single data blob the
	// Spawner can read, then call SpawnFromScript to fan out
	// 13 nodes + data_flow edges.
	combined := workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"segments":      stage0Out.Data["segments"],
			"asset_manifest": stage2Out.Data["asset_manifest"],
			"panels":        stage4Out.Data["panels"],
		},
	}

	// Spawn.
	updateTaskProgress(taskID, 90)
	spawner := stages.NewSpawner(nodeStore, connStore)
	report, err := spawner.SpawnFromScript(ctx, stages.SpawnOptions{
		StageID:    workflow.Stage0Script,
		OriginNode: n,
		Output:     combined,
	})
	if err != nil {
		markStageTaskFailed(taskID, "spawn: "+err.Error())
		return
	}

	// Final task record. OutputURL is a JSON blob of the
	// report so the frontend can refresh its canvas tree
	// without a second round-trip.
	// sum of all 4 stages (0+0.5+2+4) LLM cost + model
	totalCost := stage0Out.CostRMB + stage05Out.CostRMB + stage2Out.CostRMB + stage4Out.CostRMB
	lastModel := stage4Out.LLMModel
	if lastModel == "" {
		lastModel = stage2Out.LLMModel
	}
	if lastModel == "" {
		lastModel = stage05Out.LLMModel
	}
	if lastModel == "" {
		lastModel = stage0Out.LLMModel
	}
	updateTaskSucceeded(taskID, 0, totalCost, lastModel, "data:application/json;base64,"+encodeSpawnReportB64(report))
}

// runOneStage is a tiny helper that calls registry.Get +
// stage.Execute + stage.Gate, returning the StageOutput on
// success. Errors are wrapped with the stage id for the SSE
// error trail.
func runOneStage(ctx context.Context, registry *workflow.Registry, sid workflow.StageID, input workflow.StageInput) (workflow.StageOutput, error) {
	stage, err := registry.Get(sid)
	if err != nil {
		return workflow.StageOutput{}, fmt.Errorf("get %s: %w", sid, err)
	}
	out, err := stage.Execute(ctx, input)
	if err != nil {
		return workflow.StageOutput{}, fmt.Errorf("execute %s: %w", sid, err)
	}
	gate, _ := stage.Gate(input, out)
	if !gate.Pass {
		failedNames := []string{}
		for _, c := range gate.Details {
			if !c.Passed {
				failedNames = append(failedNames, c.Name+"("+c.Message+")")
			}
		}
		msg := fmt.Sprintf("%s gate failed (score=%.0f failed=[%s])", sid, gate.Score, strings.Join(failedNames, ","))
		return workflow.StageOutput{}, fmt.Errorf("%s", msg)
	}
	return out, nil
}

// loadProjectKeys reads the project's DefaultModelKeys (which
// the frontend populates from ai-settings). Empty map on miss
// so call sites don't have to nil-check.
func loadProjectKeys(ctx context.Context, projectStore *project.Store, pid string) map[string]string {
	if projectStore == nil {
		return map[string]string{}
	}
	proj, err := projectStore.Get(ctx, pid)
	if err != nil || proj == nil || proj.DefaultModelKeys == nil {
		return map[string]string{}
	}
	return proj.DefaultModelKeys
}

func updateTaskProgress(taskID string, progress int) {
	if t, ok := globalTasks.get(taskID); ok {
		t.Progress = progress
		globalTasks.put(t)
	}
}

func markStageTaskFailed(taskID, reason string) {
	if t, ok := globalTasks.get(taskID); ok {
		t.State = "failed"
		t.Error = reason
		t.Progress = 0
		t.FinishedAt = time.Now().UTC().Format(time.RFC3339)
		globalTasks.put(t)
	}
}

func updateTaskSucceeded(taskID string, dur time.Duration, cost float64, actualLLM string, outputURL string) {
	if t, ok := globalTasks.get(taskID); ok {
		t.State = "succeeded"
		t.Progress = 100
		t.CostRMB = cost
		t.ActualLLM = actualLLM
		t.OutputURL = outputURL
		if dur > 0 {
			t.DurationMs = dur.Milliseconds()
		}
		t.FinishedAt = time.Now().UTC().Format(time.RFC3339)
		globalTasks.put(t)
	}
}

func firstNonEmpty(vals ...string) string {
	for _, v := range vals {
		if strings.TrimSpace(v) != "" {
			return v
		}
	}
	return ""
}

func stringFromMeta(m map[string]interface{}, key string) string {
	if v, ok := m[key].(string); ok {
		return v
	}
	return ""
}

func stringFromParams(m map[string]interface{}, key string) string {
	if m == nil {
		return ""
	}
	if v, ok := m[key].(string); ok {
		return v
	}
	return ""
}

// cloneStringMap shallow-copies a map[string]interface{} so
// the caller's params are not mutated. Doesn't recurse.
func cloneStringMap(in map[string]interface{}) map[string]interface{} {
	out := make(map[string]interface{}, len(in))
	for k, v := range in {
		out[k] = v
	}
	return out
}

// encodeJSONB64 returns a base64-encoded JSON blob of v. Used
// for the data:application/json URL the SSE consumer reads to
// pull stage output back into the canvas.
func encodeJSONB64(v interface{}) string {
	b, err := json.Marshal(v)
	if err != nil {
		return ""
	}
	return base64.StdEncoding.EncodeToString(b)
}

// encodeSpawnReportB64 is the same idea but for a SpawnReport
// pointer. Kept separate so the call site reads cleanly.
func encodeSpawnReportB64(r *stages.SpawnReport) string {
	return encodeJSONB64(r)
}

// 2026-07-09 P1-UX-LLM-CustomConfig: 解析 custom:llm:{base64(json)} 格式的 model key。
// 与 stages.parseCustomLLMKey 等价(那边是私有函数),在 api 包内重写一份。
// JSON 字段: api_url, api_key, model。任一缺失返回 nil。
func parseCustomLLMKeyLocal(key string) provider.Provider {
	parts := strings.SplitN(key, ":", 3)
	if len(parts) < 3 || parts[0] != "custom" || parts[1] != "llm" {
		return nil
	}
	jsonBytes, err := base64.StdEncoding.DecodeString(parts[2])
	if err != nil {
		return nil
	}
	var cfg struct {
		APIURL string `json:"api_url"`
		APIKey string `json:"api_key"`
		Model  string `json:"model"`
	}
	if err := json.Unmarshal(jsonBytes, &cfg); err != nil {
		return nil
	}
	if cfg.APIURL == "" || cfg.Model == "" {
		return nil
	}
	return provider.NewCustomHTTP(provider.CustomHTTPConfig{
		APIURL:       cfg.APIURL,
		APIKey:       cfg.APIKey,
		Model:        cfg.Model,
		RequestMode:  "llm_chat",
		TypeOverride: provider.TypeLLM,
	})
}

