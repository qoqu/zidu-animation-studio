package api

import (
	"encoding/json"
	"fmt"
	"net/http"

	"github.com/go-chi/chi/v5"
	"zidu-animation-studio-v5/backend/internal/storage"
)

// SystemSettingsHandler exposes the global (system-level) AI
// settings that act as fallback for every project. Projects
// store their own per-capability overrides; when a project
// field is empty the system value fills in (server-side merge
// in project.Store.applySystemDefaults).
//
// The wire shape is identical to the project.ai_settings
// payload:
//   {
//     "default_model_keys": { "image": "preset:...", "llm": "..." },
//     "ai_settings": {
//        "image": { "api_url": "...", "api_key": "...", ... },
//        "llm":   { ... }
//     }
//   }
//
// Why system instead of another project row:
//   - 「模型设置」 on the home page has no project context
//   - The user's intent is "default for all my projects",
//     not "default for this one project"
//   - A carrier project (AI 全局设置) was tried first; it
//     polluted the project list and the merge was ambiguous
type SystemSettingsHandler struct {
	store *storage.SystemStore
}

func NewSystemSettingsHandler(s *storage.SystemStore) *SystemSettingsHandler {
	return &SystemSettingsHandler{store: s}
}

// Get returns the current system AI settings. Empty object
// if nothing has been written yet.
func (h *SystemSettingsHandler) Get(w http.ResponseWriter, r *http.Request) {
	val, err := h.store.Get(storage.SystemKeyAISettings)
	if err != nil {
		writeError(w, http.StatusInternalServerError, fmt.Errorf("load failed: %w", err))
		return
	}
	if val == nil {
		val = map[string]any{}
	}
	writeJSON(w, http.StatusOK, val)
}

// Put replaces the system AI settings wholesale. The body
// is the same shape as Get returns.
func (h *SystemSettingsHandler) Put(w http.ResponseWriter, r *http.Request) {
	var body map[string]any
	if err := json.NewDecoder(r.Body).Decode(&body); err != nil {
		writeError(w, http.StatusBadRequest, fmt.Errorf("invalid json: %w", err))
		return
	}
	// Normalize nested maps to {} when null so downstream
	// consumers never see literal null.
	if v, ok := body["default_model_keys"]; ok && v == nil {
		body["default_model_keys"] = map[string]any{}
	}
	if v, ok := body["ai_settings"]; ok && v == nil {
		body["ai_settings"] = map[string]any{}
	}
	encoded, err := json.Marshal(body)
	if err != nil {
		writeError(w, http.StatusInternalServerError, fmt.Errorf("encode failed: %w", err))
		return
	}
	if err := h.store.SetJSON(storage.SystemKeyAISettings, string(encoded)); err != nil {
		writeError(w, http.StatusInternalServerError, fmt.Errorf("save failed: %w", err))
		return
	}
	writeJSON(w, http.StatusOK, body)
}

// Routes returns a chi sub-router for the system AI settings
// endpoints. Mounted under /api/v1/system/ai-settings so the
// final URL is /api/v1/system/ai-settings (GET) and
// /api/v1/system/ai-settings (PUT).
func (h *SystemSettingsHandler) Routes() http.Handler {
	r := chi.NewRouter()
	r.Get("/", h.Get)
	r.Put("/", h.Put)
	return r
}
