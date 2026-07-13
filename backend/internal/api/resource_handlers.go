package api

import (
	"context"
	"encoding/json"
	"errors"
	"net/http"

	"github.com/go-chi/chi/v5"
	"zidu-animation-studio-v5/backend/internal/asset"
	"zidu-animation-studio-v5/backend/internal/connection"
	"zidu-animation-studio-v5/backend/internal/history"
	"zidu-animation-studio-v5/backend/internal/node"
)

type NodeHandler struct {
	store   *node.Store
	history *history.Store
}

func NewNodeHandler(s *node.Store) *NodeHandler { return &NodeHandler{store: s} }

// WithHistory attaches a history.Store so the handler can record
// every mutation (create/update/delete) for undo/redo.
func (h *NodeHandler) WithHistory(hs *history.Store) *NodeHandler { h.history = hs; return h }

func (h *NodeHandler) Routes() http.Handler {
	r := chi.NewRouter()
	r.Get("/", h.list)
	r.Post("/", h.create)
	r.Get("/{id}", h.get)
	r.Patch("/{id}", h.update)
	r.Delete("/{id}", h.delete)
	return r
}

// recordHistory best-effort records a history action; failures are
// swallowed because losing a single history entry is far less harmful
// than failing the originating mutation.
func (h *NodeHandler) recordHistory(ctx context.Context, actionType history.ActionType, projectID, targetID string, before, after map[string]interface{}) {
	if h.history == nil {
		return
	}
	_, _ = h.history.Record(ctx, history.Action{
		ProjectID:  projectID,
		ActionType: actionType,
		TargetID:   targetID,
		Before:     before,
		After:      after,
	})
}

// nodeToMap marshals a node struct to a map[string]interface{} via JSON
// round-trip, suitable for storing in history before/after snapshots.
func nodeToMap(n *node.Node) map[string]interface{} {
	if n == nil {
		return nil
	}
	raw, err := json.Marshal(n)
	if err != nil {
		return nil
	}
	var out map[string]interface{}
	_ = json.Unmarshal(raw, &out)
	return out
}

func (h *NodeHandler) list(w http.ResponseWriter, r *http.Request) {
	pid := r.URL.Query().Get("project_id")
	if pid == "" {
		writeError(w, http.StatusBadRequest, errors.New("project_id required"))
		return
	}
	nodes, err := h.store.ListByProject(r.Context(), pid)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	if nodes == nil {
		nodes = []*node.Node{}
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{"nodes": nodes})
}

func (h *NodeHandler) create(w http.ResponseWriter, r *http.Request) {
	var in node.CreateInput
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	if in.ProjectID == "" {
		writeError(w, http.StatusBadRequest, errors.New("project_id required"))
		return
	}
	n, err := h.store.Create(r.Context(), in)
	if err != nil {
		status := http.StatusBadRequest
		if errors.Is(err, node.ErrNotFound) {
			status = http.StatusNotFound
		}
		writeError(w, status, err)
		return
	}
	h.recordHistory(r.Context(), history.ActionCreateNode, n.ProjectID, n.ID, nil, nodeToMap(n))
	writeJSON(w, http.StatusCreated, n)
}

func (h *NodeHandler) get(w http.ResponseWriter, r *http.Request) {
	n, err := h.store.Get(r.Context(), chi.URLParam(r, "id"))
	if err != nil {
		status := http.StatusInternalServerError
		if errors.Is(err, node.ErrNotFound) {
			status = http.StatusNotFound
		}
		writeError(w, status, err)
		return
	}
	writeJSON(w, http.StatusOK, n)
}

func (h *NodeHandler) update(w http.ResponseWriter, r *http.Request) {
	var in node.UpdateInput
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	id := chi.URLParam(r, "id")
	before, _ := h.store.Get(r.Context(), id)
	n, err := h.store.Update(r.Context(), id, in)
	if err != nil {
		status := http.StatusInternalServerError
		if errors.Is(err, node.ErrNotFound) {
			status = http.StatusNotFound
		}
		writeError(w, status, err)
		return
	}
	var beforeMap map[string]interface{}
	if before != nil {
		beforeMap = nodeToMap(before)
	}
	h.recordHistory(r.Context(), history.ActionUpdateNode, n.ProjectID, n.ID, beforeMap, nodeToMap(n))
	writeJSON(w, http.StatusOK, n)
}

func (h *NodeHandler) delete(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, "id")
	before, _ := h.store.Get(r.Context(), id)
	if before == nil {
		writeError(w, http.StatusNotFound, node.ErrNotFound)
		return
	}
	if err := h.store.Delete(r.Context(), id); err != nil {
		status := http.StatusInternalServerError
		if errors.Is(err, node.ErrNotFound) {
			status = http.StatusNotFound
		}
		writeError(w, status, err)
		return
	}
	h.recordHistory(r.Context(), history.ActionDeleteNode, before.ProjectID, id, nodeToMap(before), nil)
	w.WriteHeader(http.StatusNoContent)
}

type ConnectionHandler struct {
	store   *connection.Store
	history *history.Store
}

func NewConnectionHandler(s *connection.Store) *ConnectionHandler {
	return &ConnectionHandler{store: s}
}

// WithHistory attaches a history.Store so the handler can record
// every mutation (create/delete) for undo/redo. 2026-07-13 P1-HistoryExt:
// 跟 NodeHandler.WithHistory 同款, 连边 CRUD 也能进 undo 栈.
func (h *ConnectionHandler) WithHistory(hs *history.Store) *ConnectionHandler { h.history = hs; return h }

func (h *ConnectionHandler) Routes() http.Handler {
	r := chi.NewRouter()
	r.Get("/", h.list)
	r.Post("/", h.create)
	r.Delete("/{id}", h.delete)
	return r
}

// recordConnectionHistory best-effort records a history action;
// failures are swallowed (跟 NodeHandler 同).
func (h *ConnectionHandler) recordConnectionHistory(ctx context.Context, actionType history.ActionType, projectID, targetID string, before, after map[string]interface{}) {
	if h.history == nil {
		return
	}
	_, _ = h.history.Record(ctx, history.Action{
		ProjectID:  projectID,
		ActionType: actionType,
		TargetID:   targetID,
		Before:     before,
		After:      after,
	})
}

func connectionToMap(c *connection.Connection) map[string]interface{} {
	if c == nil {
		return nil
	}
	raw, err := json.Marshal(c)
	if err != nil {
		return nil
	}
	var m map[string]interface{}
	_ = json.Unmarshal(raw, &m)
	return m
}

func (h *ConnectionHandler) list(w http.ResponseWriter, r *http.Request) {
	pid := r.URL.Query().Get("project_id")
	if pid == "" {
		writeError(w, http.StatusBadRequest, errors.New("project_id required"))
		return
	}
	conns, err := h.store.ListByProject(r.Context(), pid)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	if conns == nil {
		conns = []*connection.Connection{}
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{"connections": conns})
}

func (h *ConnectionHandler) create(w http.ResponseWriter, r *http.Request) {
	var in connection.CreateInput
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	c, err := h.store.Create(r.Context(), in)
	if err != nil {
		status := http.StatusBadRequest
		if errors.Is(err, connection.ErrNotFound) {
			status = http.StatusNotFound
		}
		writeError(w, status, err)
		return
	}
	// 2026-07-13 P1-HistoryExt: 记录 create_connection (undo 时调用 conns.Delete 复原)
	h.recordConnectionHistory(r.Context(), history.ActionCreateConnection, c.ProjectID, c.ID, nil, connectionToMap(c))
	writeJSON(w, http.StatusCreated, c)
}

func (h *ConnectionHandler) delete(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, "id")
	// 2026-07-13 P1-HistoryExt: 先 Get 抓 Before snapshot, 再 Delete, 再 record
	before, _ := h.store.Get(r.Context(), id)
	if err := h.store.Delete(r.Context(), id); err != nil {
		status := http.StatusInternalServerError
		if errors.Is(err, connection.ErrNotFound) {
			status = http.StatusNotFound
		}
		writeError(w, status, err)
		return
	}
	if before != nil {
		h.recordConnectionHistory(r.Context(), history.ActionDeleteConnection, before.ProjectID, id, connectionToMap(before), nil)
	}
	w.WriteHeader(http.StatusNoContent)
}

type AssetHandler struct {
	store   *asset.Store
	history *history.Store
}

func NewAssetHandler(s *asset.Store) *AssetHandler { return &AssetHandler{store: s} }

// WithHistory 2026-07-13 P1-HistoryExt: 跟 NodeHandler/ConnectionHandler 同款, asset 状态变更进栈.
func (h *AssetHandler) WithHistory(hs *history.Store) *AssetHandler { h.history = hs; return h }

// recordAssetHistory best-effort records a history action.
func (h *AssetHandler) recordAssetHistory(ctx context.Context, actionType history.ActionType, projectID, targetID string, before, after map[string]interface{}) {
	if h.history == nil {
		return
	}
	_, _ = h.history.Record(ctx, history.Action{
		ProjectID:  projectID,
		ActionType: actionType,
		TargetID:   targetID,
		Before:     before,
		After:      after,
	})
}

func assetToMap(a *asset.Asset) map[string]interface{} {
	if a == nil {
		return nil
	}
	raw, err := json.Marshal(a)
	if err != nil {
		return nil
	}
	var m map[string]interface{}
	_ = json.Unmarshal(raw, &m)
	return m
}

func (h *AssetHandler) Routes() http.Handler {
	r := chi.NewRouter()
	r.Get("/", h.list)
	r.Post("/", h.create)
	r.Get("/{id}", h.get)
	r.Patch("/{id}", h.update)
	r.Delete("/{id}", h.delete)
	return r
}

func (h *AssetHandler) list(w http.ResponseWriter, r *http.Request) {
	pid := r.URL.Query().Get("project_id")
	if pid == "" {
		writeError(w, http.StatusBadRequest, errors.New("project_id required"))
		return
	}
	aid := r.URL.Query().Get("asset_id")
	var (
		assets []*asset.Asset
		err    error
	)
	if aid != "" {
		assets, err = h.store.ListByAssetID(r.Context(), pid, aid)
	} else {
		assets, err = h.store.ListByProject(r.Context(), pid)
	}
	if err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	if assets == nil {
		assets = []*asset.Asset{}
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{"assets": assets})
}

func (h *AssetHandler) create(w http.ResponseWriter, r *http.Request) {
	var in asset.CreateInput
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	a, err := h.store.Create(r.Context(), in)
	if err != nil {
		status := http.StatusBadRequest
		if errors.Is(err, asset.ErrNotFound) {
			status = http.StatusNotFound
		}
		writeError(w, status, err)
		return
	}
	// 2026-07-13 P1-HistoryExt: 记录 create_asset (undo 时调用 store.Delete 复原)
	h.recordAssetHistory(r.Context(), history.ActionCreateAsset, a.ProjectID, a.ID, nil, assetToMap(a))
	writeJSON(w, http.StatusCreated, a)
}

func (h *AssetHandler) get(w http.ResponseWriter, r *http.Request) {
	a, err := h.store.Get(r.Context(), chi.URLParam(r, "id"))
	if err != nil {
		status := http.StatusInternalServerError
		if errors.Is(err, asset.ErrNotFound) {
			status = http.StatusNotFound
		}
		writeError(w, status, err)
		return
	}
	writeJSON(w, http.StatusOK, a)
}

func (h *AssetHandler) update(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, "id")
	// 2026-07-13 P1-HistoryExt: 先抓 Before 快照 (跟 NodeHandler.update 同模式)
	before, _ := h.store.Get(r.Context(), id)
	var in asset.UpdateInput
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	a, err := h.store.Update(r.Context(), id, in)
	if err != nil {
		status := http.StatusInternalServerError
		if errors.Is(err, asset.ErrNotFound) {
			status = http.StatusNotFound
		}
		if errors.Is(err, asset.ErrInvalidState) {
			status = http.StatusBadRequest
		}
		writeError(w, status, err)
		return
	}
	// 2026-07-13 P1-HistoryExt: 记录 update_asset (undo 时 restoreAsset 复原)
	if before != nil {
		h.recordAssetHistory(r.Context(), history.ActionUpdateAsset, before.ProjectID, id, assetToMap(before), assetToMap(a))
	}
	writeJSON(w, http.StatusOK, a)
}

func (h *AssetHandler) delete(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, "id")
	// 2026-07-13 P1-HistoryExt: 先 Get 抓 Before snapshot, 再 Delete, 再 record
	before, _ := h.store.Get(r.Context(), id)
	if err := h.store.Delete(r.Context(), id); err != nil {
		status := http.StatusInternalServerError
		if errors.Is(err, asset.ErrNotFound) {
			status = http.StatusNotFound
		}
		writeError(w, status, err)
		return
	}
	if before != nil {
		h.recordAssetHistory(r.Context(), history.ActionDeleteAsset, before.ProjectID, id, assetToMap(before), nil)
	}
	w.WriteHeader(http.StatusNoContent)
}
