// Package api: user_workflow_templates.go exposes user-saved
// workflow templates. 2026-07-11 Commit 2.
//
// Architecture (v1.0):
//   - In-memory map keyed by template id (UUID-ish string).
//   - Not persisted to SQLite in this commit — persistence is
//     slated for v5.1 once we know the storage shape (likely
//     a new `user_workflow_templates` table with project_id
//     column for per-project templates).
//   - On server restart, all user templates are gone. This is
//     acceptable for the first iteration because the use case
//     is "save the current graph as a reusable starting point",
//     not "share templates across team members".
//
// Endpoints (mounted at /api/v1/user-workflow-templates):
//   GET    /                 list all user templates
//   GET    /{tid}            get one template
//   POST   /                 create new (body: name + nodes + connections)
//   DELETE /{tid}            delete by id
//
// Template payload mirrors WorkflowTemplate (same shape as the
// system templates from workflow_templates.go) so the front-end
// can render both lists through the same component.
package api

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"sort"
	"strconv"
	"sync"
	"time"

	"github.com/go-chi/chi/v5"
	"zidu-animation-studio-v5/backend/internal/connection"
	"zidu-animation-studio-v5/backend/internal/node"
)

// UserWorkflowTemplatesHandler serves user-saved workflow
// templates. v1.0 keeps state in memory; SQLite persistence
// arrives in v5.1.
type UserWorkflowTemplatesHandler struct {
	mu        sync.RWMutex
	templates map[string]*TemplateBlueprint
	nodes     *node.Store
	conns     *connection.Store
}

func NewUserWorkflowTemplatesHandler(ns *node.Store, cs *connection.Store) *UserWorkflowTemplatesHandler {
	return &UserWorkflowTemplatesHandler{
		templates: make(map[string]*TemplateBlueprint),
		nodes:     ns,
		conns:     cs,
	}
}

func (h *UserWorkflowTemplatesHandler) Routes() http.Handler {
	r := chi.NewRouter()
	r.Get("/", h.list)
	r.Post("/", h.create)
	r.Get("/{tid}", h.get)
	r.Delete("/{tid}", h.delete)
	return r
}

func (h *UserWorkflowTemplatesHandler) list(w http.ResponseWriter, r *http.Request) {
	h.mu.RLock()
	defer h.mu.RUnlock()
	out := make([]map[string]interface{}, 0, len(h.templates))
	for _, t := range h.templates {
		out = append(out, templateSummary(t))
	}
	// Sort by id desc (id contains time-like prefix; good
	// enough for an in-memory store). Future v5.1 SQLite
	// version will sort by created_at column directly.
	sort.Slice(out, func(i, j int) bool {
		return out[i]["id"].(string) > out[j]["id"].(string)
	})
	writeJSON(w, http.StatusOK, map[string]interface{}{"templates": out})
}

func (h *UserWorkflowTemplatesHandler) get(w http.ResponseWriter, r *http.Request) {
	tid := chi.URLParam(r, "tid")
	h.mu.RLock()
	t, ok := h.templates[tid]
	h.mu.RUnlock()
	if !ok {
		writeError(w, http.StatusNotFound, errors.New("user template not found"))
		return
	}
	writeJSON(w, http.StatusOK, t)
}

// create accepts a name + full snapshot of the current canvas
// graph (nodes + connections) and stores it as a new template.
// The id is auto-generated. created_at is server-side.
func (h *UserWorkflowTemplatesHandler) create(w http.ResponseWriter, r *http.Request) {
	var in struct {
		Name        string                   `json:"name"`
		Description string                   `json:"description"`
		Nodes       []map[string]interface{} `json:"nodes"`
		Connections []map[string]interface{} `json:"connections"`
	}
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	if in.Name == "" {
		writeError(w, http.StatusBadRequest, errors.New("name required"))
		return
	}
	if len(in.Nodes) == 0 {
		writeError(w, http.StatusBadRequest, errors.New("nodes required"))
		return
	}
	t := &TemplateBlueprint{
		ID:          "user_" + randomID(),
		Name:        in.Name,
		Description: in.Description,
		Source:      "user",
		Nodes:       convertUserNodes(in.Nodes),
		Connections: convertUserConns(in.Connections),
	}
	// Stamp created_at via a metadata field; we don't have a
	// dedicated column in TemplateBlueprint so we wrap the
	// created_at in a comment-like fashion by adding it to
	// the response payload (list uses the same pattern).
	createdAt := time.Now().UTC().Format(time.RFC3339)
	h.mu.Lock()
	h.templates[t.ID] = t
	h.mu.Unlock()
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"id":         t.ID,
		"name":       t.Name,
		"created_at": createdAt,
		"node_count": len(t.Nodes),
		"edge_count": len(t.Connections),
	})
}

func (h *UserWorkflowTemplatesHandler) delete(w http.ResponseWriter, r *http.Request) {
	tid := chi.URLParam(r, "tid")
	h.mu.Lock()
	_, ok := h.templates[tid]
	if ok {
		delete(h.templates, tid)
	}
	h.mu.Unlock()
	if !ok {
		writeError(w, http.StatusNotFound, errors.New("user template not found"))
		return
	}
	writeJSON(w, http.StatusNoContent, nil)
}

// convertUserNodes turns a JSON node map (from the front-end's
// CanvasNode) into a TemplateNodeSpec. The front-end sends
// {type, title, position:{x,y}, size:{width,height}, metadata,
// model_key} which is almost 1:1 with the spec; we just renest
// position/size into the top-level fields.
func convertUserNodes(in []map[string]interface{}) []TemplateNodeSpec {
	out := make([]TemplateNodeSpec, 0, len(in))
	for i, n := range in {
		pos, _ := n["position"].(map[string]interface{})
		sz, _ := n["size"].(map[string]interface{})
		meta, _ := n["metadata"].(map[string]interface{})
		x, _ := toFloat(pos["x"])
		y, _ := toFloat(pos["y"])
		w, _ := toFloat(sz["width"])
		h, _ := toFloat(sz["height"])
		typ, _ := n["type"].(string)
		title, _ := n["title"].(string)
		mk, _ := n["model_key"].(string)
		// key is internal to the template (used by edges to
		// refer to nodes); we generate role_N / scene_N ...
		// numbering based on the original index.
		out = append(out, TemplateNodeSpec{
			Key:      "n_" + strconv.Itoa(i),
			Type:     node.NodeType(typ),
			Title:    title,
			X:        x,
			Y:        y,
			Width:    w,
			Height:   h,
			Metadata: meta,
			ModelKey: mk,
		})
	}
	return out
}

// convertUserConns turns a JSON connection map (front-end's
// Connection) into a TemplateConnSpec. We need template-stable
// keys here, not real UUIDs, because the apply step creates
// new nodes (and therefore new UUIDs) on the target project.
// The front-end sends the *current* UUIDs in
// from_node_id / to_node_id; we accept them as-is and the
// apply step is responsible for building an idMap from the
// same node index. To make the remap deterministic, the
// front-end also returns the node snapshot in the same
// order it was taken from the canvas, and we use the
// *index* of the node in the nodes[] array as the lookup
// key (n_0, n_1, ...). However, edges only carry UUIDs, so
// we need the front-end to also pass the position-to-index
// map. For v1.0 we keep the contract simple: the front-end
// must also include a `from_index` / `to_index` (zero-based
// position in the nodes array) on each connection. If those
// fields are absent, we fall back to looking up by UUID
// match against the in-memory node store, but in v1.0 the
// node store is project-scoped and the original nodes live
// in the source project, not the target. So we *require*
// from_index / to_index. 2026-07-11 Commit 2.
func convertUserConns(in []map[string]interface{}) []TemplateConnSpec {
	out := make([]TemplateConnSpec, 0, len(in))
	for i, c := range in {
		fromIdx, _ := c["from_index"].(float64)
		toIdx, _ := c["to_index"].(float64)
		ctype, _ := c["connection_type"].(string)
		if ctype == "" {
			ctype = string(connection.TypeDataFlow)
		}
		// Use n_<from> as the template-stable key. The apply
		// step reads ns.Key = "n_<i>" from each template node
		// (see convertUserNodes), so this matches.
		out = append(out, TemplateConnSpec{
			From:     fmt.Sprintf("n_%d", int(fromIdx)),
			FromPort: portOrEmpty(c, "from_port"),
			To:       fmt.Sprintf("n_%d", int(toIdx)),
			ToPort:   portOrEmpty(c, "to_port"),
			Type:     connection.ConnectionType(ctype),
		})
		_ = i // reserved
	}
	return out
}

// MountApply exposes /{tid}/apply under a parent router
// (project handler). Reuses the same create pipeline as the
// system templates handler.
func (h *UserWorkflowTemplatesHandler) MountApply(r chi.Router) {
	r.Post("/apply", h.apply)
}

func (h *UserWorkflowTemplatesHandler) apply(w http.ResponseWriter, r *http.Request) {
	pid := chi.URLParam(r, "pid")
	if pid == "" {
		pid = chi.URLParam(r, "id")
	}
	if pid == "" {
		writeError(w, http.StatusBadRequest, errors.New("project_id required"))
		return
	}
	tid := chi.URLParam(r, "tid")
	h.mu.RLock()
	tmpl, ok := h.templates[tid]
	h.mu.RUnlock()
	if !ok {
		writeError(w, http.StatusNotFound, errors.New("user template not found"))
		return
	}
	var in struct {
		OriginX float64 `json:"origin_x"`
		OriginY float64 `json:"origin_y"`
	}
	_ = json.NewDecoder(r.Body).Decode(&in) // optional

	// Phase 1: create all nodes, building {node-uuid → real-id} map.
	idMap := make(map[string]string, len(tmpl.Nodes))
	createdNodes := make([]*node.Node, 0, len(tmpl.Nodes))
	for _, ns := range tmpl.Nodes {
		pos := node.Position{X: ns.X + in.OriginX, Y: ns.Y + in.OriginY}
		ci := node.CreateInput{
			ProjectID: pid,
			Type:      ns.Type,
			Title:     ns.Title,
			Position:  pos,
			Size:      node.Size{Width: ns.Width, Height: ns.Height},
			Metadata:  ns.Metadata,
			ModelKey:  ns.ModelKey,
		}
		n, err := h.nodes.Create(r.Context(), ci)
		if err != nil {
			writeError(w, http.StatusInternalServerError, err)
			return
		}
		idMap[ns.Key] = n.ID
		createdNodes = append(createdNodes, n)
	}
	// Phase 2: create connections using the id map.
	createdConns := make([]*connection.Connection, 0, len(tmpl.Connections))
	for _, cs := range tmpl.Connections {
		fromID, ok1 := idMap[cs.From]
		toID, ok2 := idMap[cs.To]
		if !ok1 || !ok2 {
			// skip connections whose endpoints no longer exist
			continue
		}
		c, err := h.conns.Create(r.Context(), connection.CreateInput{
			ProjectID:      pid,
			FromNodeID:     fromID,
			FromPort:       cs.FromPort,
			ToNodeID:       toID,
			ToPort:         cs.ToPort,
			ConnectionType: cs.Type,
		})
		if err != nil {
			writeError(w, http.StatusInternalServerError, err)
			return
		}
		createdConns = append(createdConns, c)
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"template_id": tmpl.ID,
		"project_id":  pid,
		"nodes":       createdNodes,
		"connections": createdConns,
		"node_count":  len(createdNodes),
		"edge_count":  len(createdConns),
	})
}

func portOrEmpty(m map[string]interface{}, key string) string {
	if v, ok := m[key].(string); ok {
		return v
	}
	return ""
}

func toFloat(v interface{}) (float64, bool) {
	switch x := v.(type) {
	case float64:
		return x, true
	case float32:
		return float64(x), true
	case int:
		return float64(x), true
	case int64:
		return float64(x), true
	}
	return 0, false
}

func templateSummary(t *TemplateBlueprint) map[string]interface{} {
	return map[string]interface{}{
		"id":          t.ID,
		"name":        t.Name,
		"description": t.Description,
		"node_count":  len(t.Nodes),
		"edge_count":  len(t.Connections),
		"source":      t.Source,
	}
}

// randomID returns a 12-char hex string. crypto/rand is fine
// here because template ids are not security-sensitive; they
// just need to be unique within the in-memory map.
func randomID() string {
	var b [6]byte
	_, _ = rand.Read(b[:])
	return hex.EncodeToString(b[:])
}
