// style_handler.go exposes the v5 art-matrix over HTTP.
//
// Routes (all under /api/v1):
//   GET  /style-baselines              — list all (13 builtins + user-added)
//   GET  /style-baselines/{id}         — single baseline detail
//   POST /style-baselines              — add a user baseline
//   DELETE /style-baselines/{id}       — remove a user baseline (built-ins 403)
//   GET  /style-baselines/{id}/preview — render a sample prompt for a given asset type
//
// The preview endpoint is the workflow's primary integration
// point: Stage 3 calls it to assemble the prompt for an asset
// without re-implementing the prefix/suffix concatenation
// logic.
package api

import (
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"strings"

	"zidu-animation-studio-v5/backend/internal/style"
)

// StyleHandler bundles the dependencies. The store is nil-able
// for handlers that only need read access (list, get, preview);
// the routes that need writes (POST, DELETE) return 503 when
// store is nil.
type StyleHandler struct {
	Store *style.Store // nil if persistence not wired
}

func NewStyleHandler(store *style.Store) *StyleHandler {
	return &StyleHandler{Store: store}
}

// RegisterRoutes wires the style handler into the chi router.
func (h *StyleHandler) RegisterRoutes(r RouteRegister) {
	r.Get("/style-baselines", h.List)
	r.Get("/style-baselines/{id}", h.Get)
	r.Post("/style-baselines", h.Create)
	r.Delete("/style-baselines/{id}", h.Delete)
	r.Get("/style-baselines/{id}/preview", h.Preview)
}

// List returns every baseline in the registry. The JSON
// shape is {"baselines": [...]} so we can add metadata later
// (counts, last-modified, etc.) without breaking clients.
func (h *StyleHandler) List(w http.ResponseWriter, r *http.Request) {
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"baselines": style.Default.List(),
		"count":     style.Default.Count(),
	})
}

// Get returns a single baseline. 404 when not found.
func (h *StyleHandler) Get(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	b, err := style.Default.Get(id)
	if err != nil {
		writeError(w, http.StatusNotFound, err)
		return
	}
	writeJSON(w, http.StatusOK, b)
}

// CreateInput is the POST body for adding a user baseline.
// Origin is always forced to "user" regardless of what the
// caller sends — the server is the only place that can mint
// "builtin" rows.
type CreateInput struct {
	ID              string   `json:"id"`
	DisplayName     string   `json:"display_name"`
	Family          string   `json:"family"`
	Description     string   `json:"description"`
	Prefix          string   `json:"prefix"`
	CoreFeatures    []string `json:"core_features"`
	NegativePrompt  string   `json:"negative_prompt"`
	SceneSupplement string   `json:"scene_supplement"`
	Genres          []string `json:"genres"`
}

// Create persists a user baseline. The minimum required field
// is id; an empty prefix is allowed (the user might want to
// define a baseline purely for organizational purposes), but
// the typical use is to copy a built-in and tweak the prefix.
func (h *StyleHandler) Create(w http.ResponseWriter, r *http.Request) {
	if h.Store == nil {
		writeError(w, http.StatusServiceUnavailable, errors.New("style store not wired"))
		return
	}
	var input CreateInput
	if err := json.NewDecoder(r.Body).Decode(&input); err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	if strings.TrimSpace(input.ID) == "" {
		writeError(w, http.StatusBadRequest, errors.New("id is required"))
		return
	}
	b := style.Baseline{
		ID:              input.ID,
		DisplayName:     input.DisplayName,
		Family:          input.Family,
		Description:     input.Description,
		Prefix:          input.Prefix,
		CoreFeatures:    input.CoreFeatures,
		NegativePrompt:  input.NegativePrompt,
		SceneSupplement: input.SceneSupplement,
		Genres:          input.Genres,
		Origin:          "user",
	}
	if err := h.Store.Insert(b); err != nil {
		if errors.Is(err, style.ErrDuplicate) {
			writeError(w, http.StatusConflict, err)
			return
		}
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	writeJSON(w, http.StatusCreated, b)
}

// Delete removes a user baseline. 403 when the target is a
// built-in. 503 when the store is not wired.
func (h *StyleHandler) Delete(w http.ResponseWriter, r *http.Request) {
	if h.Store == nil {
		writeError(w, http.StatusServiceUnavailable, errors.New("style store not wired"))
		return
	}
	id := r.PathValue("id")
	if err := h.Store.Delete(id); err != nil {
		if errors.Is(err, style.ErrNotFound) {
			writeError(w, http.StatusNotFound, err)
			return
		}
		// The store rejects built-in deletes with a
		// descriptive error; surface as 403.
		if strings.Contains(err.Error(), "built-in") {
			writeError(w, http.StatusForbidden, err)
			return
		}
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	w.WriteHeader(http.StatusNoContent)
}

// PreviewInput is the query/body for the preview endpoint.
// Either the query string (?asset=character&subject=萧珩&desc=...) or
// a JSON body is accepted; we read both.
type PreviewInput struct {
	Asset    string            `json:"asset"`    // "character" / "scene" / etc.
	Subject  string            `json:"subject"`  // 萧珩
	Desc     string            `json:"desc"`     // 描述
	Extras   map[string]string `json:"extras"`   // 维度
	Negative string            `json:"negative"` // 自定义负面词
}

// Preview assembles a sample prompt template for the given
// baseline + asset type. The query is the workflow's
// primary integration point.
func (h *StyleHandler) Preview(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	input := PreviewInput{
		Asset:   r.URL.Query().Get("asset"),
		Subject: r.URL.Query().Get("subject"),
		Desc:    r.URL.Query().Get("desc"),
	}
	// JSON body wins if present
	if r.ContentLength > 0 && r.Header.Get("Content-Type") == "application/json" {
		_ = json.NewDecoder(r.Body).Decode(&input)
	}
	if input.Asset == "" {
		writeError(w, http.StatusBadRequest, errors.New("asset query param is required (character/scene/prop/storyboard/shot/video/subtitle)"))
		return
	}
	tmpl, err := style.Build(id, style.AssetType(input.Asset), style.AssetBody{
		Subject:  input.Subject,
		Desc:     input.Desc,
		Extras:   input.Extras,
		Negative: input.Negative,
	})
	if err != nil {
		if errors.Is(err, style.ErrNotFound) {
			writeError(w, http.StatusNotFound, err)
			return
		}
		writeError(w, http.StatusBadRequest, err)
		return
	}
	writeJSON(w, http.StatusOK, tmpl)
}

// writeJSON and writeError are defined in project_handler.go;
// we use them via the package's existing helpers.

// RouteRegister is the slice of the chi router we actually
// use. Defining it as an interface keeps the handler package
// free of a direct chi import (which would otherwise be
// dragged into the style package's deps tree via the store
// round-trip).
type RouteRegister interface {
	Get(pattern string, handler http.HandlerFunc)
	Post(pattern string, handler http.HandlerFunc)
	Delete(pattern string, handler http.HandlerFunc)
}

// fmt is reserved for future formatted-error helpers.
var _ = fmt.Sprintf
