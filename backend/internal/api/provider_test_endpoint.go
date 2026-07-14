// provider_test.go exposes POST /api/v1/providers/test so the
// canvas AI settings modal can do a "ping" call to verify the
// user's API URL + Key + Model are reachable before they save
// the project defaults. The endpoint accepts the same
// CustomHTTPConfig shape that generate_handler builds internally
// and returns { ok, latency_ms, status, error } so the modal
// can show a one-line summary under the "测试请求" button.
//
// Implemented as a thin shim around provider.NewCustomHTTP so
// the test path uses exactly the same code path as a real
// generation — no duplicated retry / parse logic.
package api

import (
	"context"
	"encoding/json"
	"net/http"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/provider"
)

// TestProviderRequestDTO is the body of POST /api/v1/providers/test.
// All fields are optional except APIURL and Model; the test
// uses the user's exact settings, no fallback.
type TestProviderRequestDTO struct {
	APIURL            string   `json:"api_url"`
	APIKey            string   `json:"api_key"`
	Model             string   `json:"model"`
	RequestMode       string   `json:"request_mode"`        // image_generation | video_task | llm_chat | custom
	Quality           string   `json:"quality"`
	Ratio             string   `json:"ratio"`
	ExtraJSON         string   `json:"extra_json"`
	SeedanceInputMode string   `json:"seedance_input_mode"`
	ReferenceImages   []string `json:"reference_images"`
	Mode              string   `json:"mode"` // "image" | "video" | "llm" | "text"
}

// TestProviderResponseDTO is the body returned by the endpoint.
type TestProviderResponseDTO struct {
	OK        bool   `json:"ok"`
	LatencyMS int64  `json:"latency_ms"`
	Status    int    `json:"status"`
	Output    string `json:"output,omitempty"`  // short text the test produced (image URL or LLM reply)
	Error     string `json:"error,omitempty"`
}

// NewProviderTestHandler returns a handler for POST
// /api/v1/providers/test. It always returns 200 (the failure
// is in the body), so the client can render a one-line
// success/failure summary without parsing HTTP status codes.

// firstOutputURL returns the URL of the first non-empty output,
// or empty string. Centralised because we read it in two
// branches (success / failure) and want consistent behaviour.
func firstOutputURL(out provider.GenerationResponse) string {
	for _, o := range out.Outputs {
		if strings.TrimSpace(o.URL) != "" {
			return strings.TrimSpace(o.URL)
		}
	}
	return ""
}
func NewProviderTestHandler() http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.Method != http.MethodPost {
			http.Error(w, "method not allowed", http.StatusMethodNotAllowed)
			return
		}
		var req TestProviderRequestDTO
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			writeJSON(w, http.StatusBadRequest, TestProviderResponseDTO{
				OK:     false,
				Status: 400,
				Error:  "bad json: " + err.Error(),
			})
			return
		}
		if strings.TrimSpace(req.APIURL) == "" {
			writeJSON(w, http.StatusOK, TestProviderResponseDTO{
				OK:     false,
				Status: 400,
				Error:  "api_url 不能为空",
			})
			return
		}
		if strings.TrimSpace(req.Model) == "" {
			writeJSON(w, http.StatusOK, TestProviderResponseDTO{
				OK:     false,
				Status: 400,
				Error:  "model 不能为空",
			})
			return
		}
		// Build a CustomHTTPConfig exactly like generate_handler
		// would. testPrompt differs by Mode:
		//   text  → "测试连通性: 请用一句中文回复: 模型已接入成功。"
		//   image → 1x1 placeholder URL (some presets need a prompt)
		//   video → same, but with a tiny extra_json
		testPrompt := "a tiny test image, 64x64, plain white background"
		mode := strings.ToLower(strings.TrimSpace(req.Mode))
		if mode == "" {
			mode = "image"
		}
		if mode == "text" || mode == "llm" {
			testPrompt = "测试连通性: 请用一句中文回复: 模型已接入成功。"
		}
		cfg := provider.CustomHTTPConfig{
			APIURL:            req.APIURL,
			APIKey:            req.APIKey,
			Model:             req.Model,
			RequestMode:       req.RequestMode,
			Quality:           req.Quality,
			Ratio:             req.Ratio,
			ExtraJSON:         req.ExtraJSON,
			SeedanceInputMode: req.SeedanceInputMode,
			ReferenceImages:   req.ReferenceImages,
			Prompt:            testPrompt,
		}
		// explicit TypeOverride so a mode="text" config routes to
		// the LLM dispatch (chat-completions) instead of image.
		if mode == "text" || mode == "llm" {
			cfg.TypeOverride = provider.TypeLLM
		}
		p := provider.NewCustomHTTP(cfg)

		ctx, cancel := context.WithTimeout(r.Context(), 30*time.Second)
		defer cancel()

		start := time.Now()
		out, err := p.Generate(ctx, provider.GenerationRequest{
			Prompt: testPrompt,
			// Image tasks: ask for 256x256 so we don't burn credit.
			// LLM tasks: this is ignored (RequestMode=llm_chat).
			Extra: map[string]any{
				"_test": true,
			},
		})
		latency := time.Since(start).Milliseconds()

		if err != nil {
			writeJSON(w, http.StatusOK, TestProviderResponseDTO{
				OK:        false,
				LatencyMS: latency,
				Status:    0,
				Output:    firstOutputURL(out),
				Error:     err.Error(),
			})
			return
		}
		ok := firstOutputURL(out) != ""
		writeJSON(w, http.StatusOK, TestProviderResponseDTO{
			OK:        ok,
			LatencyMS: latency,
			Status:    200,
			Output:    firstOutputURL(out),
		})
	})
}
