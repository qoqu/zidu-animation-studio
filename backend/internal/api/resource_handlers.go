package api

import (
	"encoding/json"
	"errors"
	"net/http"

	"github.com/go-chi/chi/v5"
	"zidu-animation-studio-v5/backend/internal/asset"
	"zidu-animation-studio-v5/backend/internal/connection"
	"zidu-animation-studio-v5/backend/internal/node"
)

type NodeHandler struct {
	store *node.Store
}

func NewNodeHandler(s *node.Store) *NodeHandler { return &NodeHandler{store: s} }

func (h *NodeHandler) Routes() http.Handler {
	r := chi.NewRouter()
	r.Get("/", h.list)
	r.Post("/", h.create)
	r.Get("/{id}", h.get)
	r.Patch("/{id}", h.update)
	r.Delete("/{id}", h.delete)
	return r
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
	n, err := h.store.Update(r.Context(), chi.URLParam(r, "id"), in)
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

func (h *NodeHandler) delete(w http.ResponseWriter, r *http.Request) {
	if err := h.store.Delete(r.Context(), chi.URLParam(r, "id")); err != nil {
		status := http.StatusInternalServerError
		if errors.Is(err, node.ErrNotFound) {
			status = http.StatusNotFound
		}
		writeError(w, status, err)
		return
	}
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
