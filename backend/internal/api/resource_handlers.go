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
	store *connection.Store
}

func NewConnectionHandler(s *connection.Store) *ConnectionHandler {
	return &ConnectionHandler{store: s}
}

func (h *ConnectionHandler) Routes() http.Handler {
	r := chi.NewRouter()
	r.Get("/", h.list)
	r.Post("/", h.create)
	r.Delete("/{id}", h.delete)
	return r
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
	writeJSON(w, http.StatusCreated, c)
}

func (h *ConnectionHandler) delete(w http.ResponseWriter, r *http.Request) {
	if err := h.store.Delete(r.Context(), chi.URLParam(r, "id")); err != nil {
		status := http.StatusInternalServerError
		if errors.Is(err, connection.ErrNotFound) {
			status = http.StatusNotFound
		}
		writeError(w, status, err)
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

type AssetHandler struct {
	store *asset.Store
}

func NewAssetHandler(s *asset.Store) *AssetHandler { return &AssetHandler{store: s} }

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
	var in asset.UpdateInput
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	a, err := h.store.Update(r.Context(), chi.URLParam(r, "id"), in)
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
	writeJSON(w, http.StatusOK, a)
}

func (h *AssetHandler) delete(w http.ResponseWriter, r *http.Request) {
	if err := h.store.Delete(r.Context(), chi.URLParam(r, "id")); err != nil {
		status := http.StatusInternalServerError
		if errors.Is(err, asset.ErrNotFound) {
			status = http.StatusNotFound
		}
		writeError(w, status, err)
		return
	}
	w.WriteHeader(http.StatusNoContent)
}
