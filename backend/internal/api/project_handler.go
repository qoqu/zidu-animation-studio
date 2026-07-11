package api

import (
	"encoding/json"
	"errors"
	"net/http"

	"github.com/go-chi/chi/v5"
	"zidu-animation-studio-v5/backend/internal/project"
)

type ProjectHandler struct {
	store   *project.Store
	history http.Handler
	// applyTpl is the workflow-template apply RPC, attached
	// via MountApply and registered at /{id}/apply-template
	// alongside /{id}/history. Optional: nil disables the
	// endpoint.
	applyTpl http.HandlerFunc
	// applyUserTpl is the user-saved workflow-template apply
	// RPC, attached via MountUserApply and registered at
	// /{id}/user-workflow-templates/{tid}/apply. 2026-07-11
	// Commit 2.
	applyUserTpl http.HandlerFunc
}

func NewProjectHandler(store *project.Store) *ProjectHandler {
	return &ProjectHandler{store: store}
}

// MountHistory attaches a sub-router (e.g. the HistoryHandler) at
// /{id}/history. The project's {id} URL parameter is preserved.
func (h *ProjectHandler) MountHistory(hh http.Handler) { h.history = hh }

// MountApply attaches a single handler (the workflow-templates
// apply RPC) at /{id}/apply-template. Wiring it via the project
// handler's own Routes() keeps it in the same chi scope as
// /{id}/history — siblings inside one router don't shadow each
// other, but adding it as a top-level r.Route("/projects/{pid}")
// on the parent router would shadow /{id}/history/undo because
// chi's Route creates a new sub-trie. ProjectHandler is the
// owner of /{id}/* and that's where all project-scoped actions
// belong.
func (h *ProjectHandler) MountApply(handler http.HandlerFunc) { h.applyTpl = handler }

// MountUserApply attaches the user-workflow-templates apply RPC
// at /{id}/user-workflow-templates/{tid}/apply. Same pattern as
// MountApply (single-handler slot per project). 2026-07-11
// Commit 2.
func (h *ProjectHandler) MountUserApply(handler http.HandlerFunc) { h.applyUserTpl = handler }

func (h *ProjectHandler) Routes() http.Handler {
	r := chi.NewRouter()
	r.Get("/", h.list)
	r.Post("/", h.create)
	r.Get("/{id}", h.get)
	r.Patch("/{id}", h.patch)
	r.Delete("/{id}", h.delete)
	if h.history != nil {
		r.Mount("/{id}/history", h.history)
	}
	if h.applyTpl != nil {
		r.Post("/{id}/apply-template", h.applyTpl)
	}
	if h.applyUserTpl != nil {
		// 2026-07-11 Commit 2: user workflow template apply.
		// chi wildcard {tid} inside the project sub-router:
		// POST /api/v1/projects/{id}/user-workflow-templates/{tid}/apply
		r.Route("/{id}/user-workflow-templates", func(r chi.Router) {
			r.Post("/{tid}/apply", h.applyUserTpl)
		})
	}
	return r
}

func (h *ProjectHandler) list(w http.ResponseWriter, r *http.Request) {
	projects, err := h.store.List(r.Context())
	if err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	if projects == nil {
		projects = []*project.Project{}
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{"projects": projects})
}

func (h *ProjectHandler) create(w http.ResponseWriter, r *http.Request) {
	var in project.CreateInput
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	p, err := h.store.Create(r.Context(), in)
	if err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	writeJSON(w, http.StatusCreated, p)
}

func (h *ProjectHandler) get(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, "id")
	p, err := h.store.Get(r.Context(), id)
	if err != nil {
		if errors.Is(err, project.ErrNotFound) {
			writeError(w, http.StatusNotFound, err)
			return
		}
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	writeJSON(w, http.StatusOK, p)
}

// patch is the partial update for projects. Today only
// default_model_keys is supported (titles, descriptions, source
// refs etc. are intentionally immutable post-create to keep the
// audit trail clean). The handler decodes the same shape as
// project.UpdateInput; nil fields are left untouched on the
// server side.
func (h *ProjectHandler) patch(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, "id")
	var in project.UpdateInput
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	p, err := h.store.Update(r.Context(), id, in)
	if err != nil {
		if errors.Is(err, project.ErrNotFound) {
			writeError(w, http.StatusNotFound, err)
			return
		}
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	writeJSON(w, http.StatusOK, p)
}

func (h *ProjectHandler) delete(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, "id")
	if err := h.store.Delete(r.Context(), id); err != nil {
		if errors.Is(err, project.ErrNotFound) {
			writeError(w, http.StatusNotFound, err)
			return
		}
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

func writeJSON(w http.ResponseWriter, status int, v interface{}) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(v)
}

func writeError(w http.ResponseWriter, status int, err error) {
	writeJSON(w, status, map[string]string{"error": err.Error()})
}
