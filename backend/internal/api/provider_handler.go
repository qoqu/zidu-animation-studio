// provider_handler.go exposes the provider.Registry to the
// canvas UI. The P0-AI-5 task "model picker" needs the list of
// every registered provider + its model + capabilities, grouped
// by capability class (image / video / llm / audio), so the user
// can pick a model from a dropdown when generating.
//
// B1.1 uses provider.Default() (the package-global registry)
// because every concrete provider self-registers via init()
// and the registry is read-only at runtime; we don't need to
// inject it through Deps.
package api

import (
	"encoding/json"
	"net/http"

	"zidu-animation-studio-v5/backend/internal/provider"
)

// ProviderDTO is one entry in the /api/v1/providers response.
type ProviderDTO struct {
	Key          string   `json:"key"`           // full registry key, e.g. "image:dashscope:qwen-image-plus"
	Type         string   `json:"type"`          // "image" / "video" / "llm" / "audio"
	Vendor       string   `json:"vendor"`        // "dashscope" / "openai" / "volces" / "mock"
	Model        string   `json:"model"`         // "qwen-image-plus" / "wan2.2-i2v-flash" / ...
	Capabilities []string `json:"capabilities"`  // ["t2i","i2i","multi_image_ref"] etc.
	CostRMB      float64  `json:"cost_rmb"`      // P0-AI-5: pre-call estimate (1 张 / 5s / 1 次)
	CostUnit     string   `json:"cost_unit"`     // "per_image" / "per_5s_video" / "per_call" / "free"
}

// costUnitForType returns a short label for the picker UI:
// "per_image" / "per_5s_video" / "per_call" / "free".
// Mock providers report 0 cost → "free".
func costUnitForType(t provider.ProviderType) string {
	switch t {
	case provider.TypeImage:
		return "per_image"
	case provider.TypeVideo:
		return "per_5s_video"
	case provider.TypeLLM:
		return "per_call"
	case provider.TypeAudio:
		return "per_call"
	}
	return "per_call"
}

// ProvidersResponseDTO is the JSON body the canvas UI receives.
// The "providers" array is grouped by Type (image/video/llm/audio)
// so the UI can render a tabbed picker; each group preserves
// registry order, which is sorted alphabetically by key (see
// Registry.Names).
type ProvidersResponseDTO struct {
	Providers []ProviderDTO `json:"providers"`
	Count     int           `json:"count"`
}

// NewProviderHandler returns a handler for GET /api/v1/providers.
// Kept as a function (not a struct with state) because the
// registry is global and read-only; the handler is a thin shim
// that walks the registry and serialises the result.
func NewProviderHandler() http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodGet {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		reg := provider.Default()
		names := reg.Names()
		out := make([]ProviderDTO, 0, len(names))
		for _, key := range names {
			p, err := reg.Get(key)
			if err != nil {
				continue // race-condition safe: skip stale keys
			}
			caps := p.Capabilities()
			capStrs := make([]string, 0, len(caps))
			for _, c := range caps {
				capStrs = append(capStrs, string(c))
			}
			out = append(out, ProviderDTO{
				Key:          p.Name(),
				Type:         string(p.Type()),
				Vendor:       p.Vendor(),
				Model:        p.Model(),
				Capabilities: capStrs,
				CostRMB:      p.EstimateCost(provider.GenerationRequest{}),
				CostUnit:     costUnitForType(p.Type()),
			})
		}
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		_ = json.NewEncoder(w).Encode(ProvidersResponseDTO{
			Providers: out,
			Count:     len(out),
		})
	})
}
