package api

import (
	"context"
	"encoding/json"
	"net/http"

	"github.com/go-chi/chi/v5"
	"zidu-animation-studio-v5/backend/internal/project"
	"zidu-animation-studio-v5/backend/internal/provider"
)

// NewProviderPresetsHandler serves:
//   GET  /api/v1/provider-presets?mode=image|video|text
//   POST /api/v1/provider-presets   (create custom)
//
// The handler is read-only from the user's perspective for
// built-ins; the POST endpoint exists so users can add their
// own presets (the "custom-image" / "custom-video" slots in
// the canvas composer are convenience UI around this).
type ProviderPresetsHandler struct{ store *provider.PresetStore }

func NewProviderPresetsHandler(s *provider.PresetStore) *ProviderPresetsHandler {
	return &ProviderPresetsHandler{store: s}
}

func (h *ProviderPresetsHandler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	switch r.Method {
	case http.MethodGet:
		h.list(w, r)
	case http.MethodPost:
		h.create(w, r)
	default:
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
	}
}

func (h *ProviderPresetsHandler) list(w http.ResponseWriter, r *http.Request) {
	if h.store == nil {
		http.Error(w, "preset store not configured", http.StatusServiceUnavailable)
		return
	}
	mode := r.URL.Query().Get("mode")
	presets, err := h.store.ListByMode(mode)
	if err != nil {
		http.Error(w, "list presets: "+err.Error(), http.StatusInternalServerError)
		return
	}
	if presets == nil {
		presets = []provider.Preset{}
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{
		"presets": presets,
		"count":   len(presets),
		"mode":    mode,
	})
}

func (h *ProviderPresetsHandler) create(w http.ResponseWriter, r *http.Request) {
	if h.store == nil {
		http.Error(w, "preset store not configured", http.StatusServiceUnavailable)
		return
	}
	var in provider.Preset
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		http.Error(w, "invalid body: "+err.Error(), http.StatusBadRequest)
		return
	}
	key, err := h.store.CreateCustomPreset(in)
	if err != nil {
		http.Error(w, "create: "+err.Error(), http.StatusBadRequest)
		return
	}
	p, err := h.store.GetByKey(key)
	if err != nil {
		http.Error(w, "reload: "+err.Error(), http.StatusInternalServerError)
		return
	}
	writeJSON(w, http.StatusCreated, p)
}

// AISettingsHandler is mounted at /api/v1/projects/{id}/ai-settings
// (read+write). Speaks provider.AISettings JSON.
type AISettingsHandler struct {
	store   *provider.PresetStore
	project *project.Store
}

func NewAISettingsHandler(s *provider.PresetStore, p *project.Store) *AISettingsHandler {
	return &AISettingsHandler{store: s, project: p}
}

func (h *AISettingsHandler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	switch r.Method {
	case http.MethodGet:
		h.get(w, r)
	case http.MethodPut:
		h.put(w, r)
	default:
		http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
	}
}

func (h *AISettingsHandler) get(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, "id")
	if id == "" {
		http.Error(w, "project id required in path", http.StatusBadRequest)
		return
	}
	blob, err := h.project.GetAISettingsBlob(context.Background(), id)
	if err != nil {
		http.Error(w, "load: "+err.Error(), http.StatusNotFound)
		return
	}
	settings := provider.ParseAISettings(blob)
	writeJSON(w, http.StatusOK, settings)
}

func (h *AISettingsHandler) put(w http.ResponseWriter, r *http.Request) {
	id := chi.URLParam(r, "id")
	if id == "" {
		http.Error(w, "project id required in path", http.StatusBadRequest)
		return
	}
	var s provider.AISettings
	if err := json.NewDecoder(r.Body).Decode(&s); err != nil {
		http.Error(w, "invalid body: "+err.Error(), http.StatusBadRequest)
		return
	}
	if s.PresetKey != "" {
		if _, err := h.store.GetByKey(s.PresetKey); err != nil {
			http.Error(w, "unknown preset_key: "+s.PresetKey, http.StatusBadRequest)
			return
		}
	}
	blob, err := provider.SerializeAISettings(s)
	if err != nil {
		http.Error(w, "serialize: "+err.Error(), http.StatusInternalServerError)
		return
	}
	if err := h.project.SetAISettingsBlob(context.Background(), id, blob); err != nil {
		http.Error(w, "save: "+err.Error(), http.StatusInternalServerError)
		return
	}
	writeJSON(w, http.StatusOK, s)
}
