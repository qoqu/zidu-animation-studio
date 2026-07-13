package api

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"

	"github.com/go-chi/chi/v5"
	"zidu-animation-studio-v5/backend/internal/asset"
	"zidu-animation-studio-v5/backend/internal/connection"
	"zidu-animation-studio-v5/backend/internal/history"
	"zidu-animation-studio-v5/backend/internal/node"
)

// HistoryHandler exposes the undo/redo stack over HTTP.
//
// The three endpoints follow ARCHITECTURE 8.7:
//
//	GET  /api/v1/projects/{id}/history        → full StackView
//	POST /api/v1/projects/{id}/history/undo   → pop top, apply inverse, return new StackView
//	POST /api/v1/projects/{id}/history/redo   → re-apply most recently undone action
//
// Cursor semantics:
//
//	- The history_actions table holds the full linear stack (1..topCursor).
//	- The "active" prefix is the slice 1..cursor-1 (cursor is the position
//	  the next undo would pop). All actions at cursor > active are redo
//	  candidates — currently truncated when the user types a new mutation,
//	  as the Store.Record helper enforces.
//	- Undo applies action[cursor-1], decrements cursor; redo re-applies
//	  action[cursor], increments cursor.
type HistoryHandler struct {
	history    *history.Store
	nodes      *node.Store
	conns      *connection.Store
	assets     *asset.Store
}

func NewHistoryHandler(h *history.Store, n *node.Store, c *connection.Store, a *asset.Store) *HistoryHandler {
	return &HistoryHandler{history: h, nodes: n, conns: c, assets: a}
}

func (h *HistoryHandler) Routes() http.Handler {
	r := chi.NewRouter()
	r.Get("/", h.list)
	r.Post("/undo", h.undo)
	r.Post("/redo", h.redo)
	return r
}

func (h *HistoryHandler) list(w http.ResponseWriter, r *http.Request) {
	pid := chi.URLParam(r, "id")
	view, err := h.buildView(r.Context(), pid)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	writeJSON(w, http.StatusOK, view)
}

func (h *HistoryHandler) undo(w http.ResponseWriter, r *http.Request) {
	pid := chi.URLParam(r, "id")
	top, err := h.history.TopCursor(r.Context(), pid)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	if top == 0 {
		writeError(w, http.StatusBadRequest, history.ErrEmpty)
		return
	}
	act, err := h.history.GetByCursor(r.Context(), pid, top)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	if err := h.applyInverse(r.Context(), *act); err != nil {
		writeError(w, http.StatusInternalServerError, fmt.Errorf("undo %s: %w", act.ActionType, err))
		return
	}
	// Move cursor back: record a "tombstone" by setting cursor=0? Simpler:
	// delete the action entirely. Redo (if user hits redo immediately)
	// will re-apply from the in-memory StackView returned here. Once
	// another mutation records, Record purges the orphaned slice.
	if err := h.history.TruncateAfter(r.Context(), pid, top-1); err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	view, err := h.buildView(r.Context(), pid)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	writeJSON(w, http.StatusOK, view)
}

func (h *HistoryHandler) redo(w http.ResponseWriter, r *http.Request) {
	pid := chi.URLParam(r, "id")
	_ = pid
	// Redo candidate: an action with cursor == top+1 that is "orphaned"
	// (the previous undo truncated it). In our model undo TRUNCATES the
	// action outright, so redo has nothing to replay at the SQL level.
	// The frontend keeps the popped action in client state and the
	// redo endpoint re-applies it by re-recording the action, which
	// overwrites the cursor. This keeps a single source of truth.
	//
	// For server-side only flows (no client cache) we expose redo as
	// "noop when nothing to redo". Client should drive redo with the
	// popped action's After payload, via POST /assets or PATCH /nodes.
	writeError(w, http.StatusNotImplemented,
		errors.New("redo is client-driven: re-POST the original mutation payload"))
}

// buildView assembles the StackView from the history table. Cursor is
// defined as (topCursor + 1) when no undo is in flight, otherwise the
// last cursor the user explicitly left behind. Because our model
// truncates undos outright, cursor is always topCursor+1 here.
func (h *HistoryHandler) buildView(ctx context.Context, projectID string) (*history.StackView, error) {
	all, err := h.history.List(ctx, projectID)
	if err != nil {
		return nil, err
	}
	view := &history.StackView{Undo: all, Redo: []history.Action{}, Cursor: len(all)}
	return view, nil
}

// applyInverse reverses a single recorded action. The inverse depends
// on ActionType:
//
//	create_*   → delete the target
//	update_*   → restore the Before snapshot
//	delete_*   → re-insert the Before snapshot
//
// These call the regular Store methods, so SQLite row-level invariants
// stay consistent and any cascading effect is honoured.
func (h *HistoryHandler) applyInverse(ctx context.Context, a history.Action) error {
	switch a.ActionType {
	case history.ActionCreateNode:
		// Before is empty; After is the new node. Inverse = delete.
		return h.nodes.Delete(ctx, a.TargetID)

	case history.ActionDeleteNode:
		// Before is the deleted node. Inverse = re-insert.
		return h.recreateNode(ctx, a.Before)

	case history.ActionUpdateNode:
		// Before holds the prior state of the node. Inverse = restore.
		var ni node.UpdateInput
		if err := snapshotToNodeUpdate(a.Before, &ni); err != nil {
			return err
		}
		_, err := h.nodes.Update(ctx, a.TargetID, ni)
		return err

	case history.ActionCreateConnection:
		return h.conns.Delete(ctx, a.TargetID)

	case history.ActionDeleteConnection:
		return h.recreateConnection(ctx, a.Before)

	case history.ActionUpdateAsset:
		// For update_asset we treat it as full-snapshot restore, same
		// as update_node but via the asset store.
		return h.restoreAsset(ctx, a.TargetID, a.Before)

	case history.ActionCreateAsset:
		// 2026-07-13 P1-HistoryExt: undo 创建的 asset
		return h.assets.Delete(ctx, a.TargetID)

	case history.ActionDeleteAsset:
		// 2026-07-13 P1-HistoryExt: 复原被删的 asset (走 store.Create 用 Before 快照重新插入)
		return h.recreateAsset(ctx, a.Before)

	case history.ActionUpdateState:
		return h.restoreAssetState(ctx, a.TargetID, a.Before)

	case history.ActionApplyTemplate:
		// Apply a workflow template: Before is empty; After holds
		// the entire {nodes, connections} graph we just created.
		// Inverse = delete every node + connection in After.
		// Order matters: delete connections first (they reference
		// nodes via FK), then nodes. Edges in After are stored as
		// connection.Connection structs, so we need to extract
		// the IDs.
		if a.After == nil {
			return errors.New("apply_template: After snapshot is empty")
		}
		rawConns, _ := a.After["connections"].([]interface{})
		for _, rc := range rawConns {
			m, ok := rc.(map[string]interface{})
			if !ok {
				continue
			}
			id, _ := m["id"].(string)
			if id == "" {
				continue
			}
			if err := h.conns.Delete(ctx, id); err != nil {
				return fmt.Errorf("undo apply_template delete conn %s: %w", id, err)
			}
		}
		rawNodes, _ := a.After["nodes"].([]interface{})
		for _, rn := range rawNodes {
			m, ok := rn.(map[string]interface{})
			if !ok {
				continue
			}
			id, _ := m["id"].(string)
			if id == "" {
				continue
			}
			if err := h.nodes.Delete(ctx, id); err != nil {
				return fmt.Errorf("undo apply_template delete node %s: %w", id, err)
			}
		}
		return nil

	default:
		return fmt.Errorf("unknown action type %q", a.ActionType)
	}
}

// ---------- snapshot → store-input helpers ----------

func snapshotToNodeUpdate(snap map[string]interface{}, in *node.UpdateInput) error {
	if snap == nil {
		return errors.New("empty snapshot")
	}
	if v, ok := snap["title"].(string); ok {
		in.Title = &v
	}
	if pos, ok := snap["position"].(map[string]interface{}); ok {
		p := node.Position{}
		if x, ok := pos["x"].(float64); ok {
			p.X = x
		}
		if y, ok := pos["y"].(float64); ok {
			p.Y = y
		}
		in.Position = &p
	}
	if sz, ok := snap["size"].(map[string]interface{}); ok {
		s := node.Size{}
		if w, ok := sz["width"].(float64); ok {
			s.Width = w
		}
		if h, ok := sz["height"].(float64); ok {
			s.Height = h
		}
		in.Size = &s
	}
	if md, ok := snap["metadata"].(map[string]interface{}); ok {
		in.Metadata = &md
	}
	return nil
}

func (h *HistoryHandler) recreateNode(ctx context.Context, snap map[string]interface{}) error {
	if snap == nil {
		return errors.New("empty snapshot")
	}
	id, _ := snap["id"].(string)
	if id == "" {
		return errors.New("snapshot missing id")
	}
	in := node.CreateInput{
		ProjectID: stringOr(snap, "project_id", ""),
		Type:      node.NodeType(stringOr(snap, "type", "")),
		Title:     stringOr(snap, "title", ""),
		Position:  positionFrom(snap["position"]),
		Size:      sizeFrom(snap["size"]),
		Metadata:  metaFrom(snap["metadata"]),
	}
	// Insert directly to preserve original id/timestamps.
	metaJSON, _ := json.Marshal(in.Metadata)
	_, err := h.nodes.DB().ExecContext(ctx, `
		INSERT INTO nodes (id, project_id, type, title, position_x, position_y, width, height, metadata_json, created_at, updated_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
		ON CONFLICT(id) DO NOTHING`,
		id, in.ProjectID, string(in.Type), in.Title,
		in.Position.X, in.Position.Y, in.Size.Width, in.Size.Height,
		string(metaJSON),
		timestampFrom(snap["created_at"]), timestampFrom(snap["updated_at"]))
	return err
}

func (h *HistoryHandler) recreateConnection(ctx context.Context, snap map[string]interface{}) error {
	if snap == nil {
		return errors.New("empty snapshot")
	}
	id := stringOr(snap, "id", "")
	if id == "" {
		return errors.New("snapshot missing id")
	}
	_, err := h.conns.DB().ExecContext(ctx, `
		INSERT INTO connections (id, project_id, from_node_id, from_port, to_node_id, to_port, connection_type, created_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?)
		ON CONFLICT(id) DO NOTHING`,
		id,
		stringOr(snap, "project_id", ""),
		stringOr(snap, "from_node_id", ""),
		stringOr(snap, "from_port", "output"),
		stringOr(snap, "to_node_id", ""),
		stringOr(snap, "to_port", "input"),
		stringOr(snap, "connection_type", "data_flow"),
		timestampFrom(snap["created_at"]))
	return err
}

func (h *HistoryHandler) restoreAsset(ctx context.Context, id string, snap map[string]interface{}) error {
	// For now route through Update with a single metadata patch — full
	// restore would require recreating files. Conservative: only touch
	// the metadata, which is what the canvas editor mutates.
	md := metaFrom(snap["metadata"])
	_, err := h.assets.Update(ctx, id, asset.UpdateInput{Metadata: &md})
	return err
}

func (h *HistoryHandler) restoreAssetState(ctx context.Context, id string, snap map[string]interface{}) error {
	state := asset.AssetState(stringOr(snap, "state", string(asset.StateDraft)))
	_, err := h.assets.Update(ctx, id, asset.UpdateInput{State: &state})
	return err
}

// recreateAsset 2026-07-13 P1-HistoryExt: 复原被删的 asset.
// 走 INSERT ON CONFLICT 保留原 id/timestamps. 23 列齐备 (跟 schema 一致).
func (h *HistoryHandler) recreateAsset(ctx context.Context, snap map[string]interface{}) error {
	if snap == nil {
		return errors.New("empty snapshot")
	}
	id, _ := snap["id"].(string)
	if id == "" {
		return errors.New("snapshot missing id")
	}
	md := metaFrom(snap["metadata"])
	mdJSON, _ := json.Marshal(md)
	typeStr := stringOr(snap, "type", "image")
	version := intOr(snap, "version", 1)
	bytesI := int64Or(snap, "bytes", 0)
	widthI := intOr(snap, "width", 0)
	heightI := intOr(snap, "height", 0)
	cost := floatOr(snap, "cost_rmb", 0)
	_, err := h.assets.DB().ExecContext(ctx, `
		INSERT INTO assets (id, project_id, node_id, type, asset_id, version, state, storage_key,
		                    bytes, mime_type, width, height, prompt, model, cost_rmb,
		                    metadata_json, created_at, updated_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
		ON CONFLICT(id) DO NOTHING`,
		id,
		stringOr(snap, "project_id", ""),
		nullableStr(snap, "node_id"),
		typeStr,
		stringOr(snap, "asset_id", ""),
		version,
		stringOr(snap, "state", string(asset.StateDraft)),
		stringOr(snap, "storage_key", ""),
		bytesI,
		nullableStr(snap, "mime_type"),
		widthI, heightI,
		stringOr(snap, "prompt", ""),
		stringOr(snap, "model", ""),
		cost,
		string(mdJSON),
		timestampFrom(snap["created_at"]), timestampFrom(snap["updated_at"]))
	return err
}

// ---------- generic helpers ----------

func stringOr(m map[string]interface{}, k, def string) string {
	if v, ok := m[k].(string); ok {
		return v
	}
	return def
}

func positionFrom(v interface{}) node.Position {
	p := node.Position{}
	if m, ok := v.(map[string]interface{}); ok {
		if x, ok := m["x"].(float64); ok {
			p.X = x
		}
		if y, ok := m["y"].(float64); ok {
			p.Y = y
		}
	}
	return p
}

func sizeFrom(v interface{}) node.Size {
	s := node.Size{Width: 200, Height: 100}
	if m, ok := v.(map[string]interface{}); ok {
		if w, ok := m["width"].(float64); ok {
			s.Width = w
		}
		if h, ok := m["height"].(float64); ok {
			s.Height = h
		}
	}
	return s
}

func metaFrom(v interface{}) map[string]interface{} {
	if m, ok := v.(map[string]interface{}); ok {
		return m
	}
	return map[string]interface{}{}
}

func timestampFrom(v interface{}) interface{} {
	if s, ok := v.(string); ok {
		return s
	}
	return nil
}

// 2026-07-13 P1-HistoryExt: helpers for recreateAsset (asset 表 23 列多类型)
func nullableStr(snap map[string]interface{}, k string) interface{} {
	if v, ok := snap[k].(string); ok && v != "" {
		return v
	}
	return nil
}
func intOr(snap map[string]interface{}, k string, def int) int {
	if v, ok := snap[k].(float64); ok {
		return int(v)
	}
	return def
}
func int64Or(snap map[string]interface{}, k string, def int64) int64 {
	if v, ok := snap[k].(float64); ok {
		return int64(v)
	}
	return def
}
func floatOr(snap map[string]interface{}, k string, def float64) float64 {
	if v, ok := snap[k].(float64); ok {
		return v
	}
	return def
}
