package stages

import (
	"context"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"strings"

	"zidu-animation-studio-v5/backend/internal/provider"
)

// extractSegmentsAsMapSlice accepts either the in-process
// type `[]map[string]interface{}` (when a Stage handed its
// output directly to a sibling without JSON serialisation)
// or the post-JSON type `[]interface{}` (when the engine
// round-tripped through the Store). Returns a uniformly-
// typed slice of maps; empty input → empty slice.
//
// The cost of one extra type-switch is paid on every
// upstream read; for the volumes v5 B1 sees (one slice
// per project) this is noise.
func extractSegmentsAsMapSlice(v interface{}) []map[string]interface{} {
	switch s := v.(type) {
	case []map[string]interface{}:
		return s
	case []interface{}:
		out := make([]map[string]interface{}, 0, len(s))
		for _, item := range s {
			if m, ok := item.(map[string]interface{}); ok {
				out = append(out, m)
			}
		}
		return out
	}
	return nil
}

// extractBeatsAsMapSlice is the nested version: a plan's
// "beats" field can be []interface{} (after JSON round-trip)
// or []map[string]interface{} (when a Stage produced it
// directly without re-marshalling). Mirrors the
// extractSegmentsAsMapSlice pattern, one level deeper.
func extractBeatsAsMapSlice(v interface{}) []map[string]interface{} {
	switch s := v.(type) {
	case []map[string]interface{}:
		return s
	case []interface{}:
		out := make([]map[string]interface{}, 0, len(s))
		for _, item := range s {
			if m, ok := item.(map[string]interface{}); ok {
				out = append(out, m)
			}
		}
		return out
	}
	return nil
}

// llmFallbackChain is the 7-model fallback order shared by
// Stage 0, 0.5, and 2. Mirrors v4 novel_to_source.py
// TEXT_MODEL_FALLBACK_CHAIN. Each entry is the bare model
// name; provider is dashscope. The chain is tried top-to-
// bottom; the first to return a non-error wins. 403 free-
// tier errors skip without retry (matches v4 behaviour).
//
// v5.0.0-dev-WF-Cleanup: dashscope LLM registrations
// removed. Real LLM access now goes through the
// "custom HTTP LLM" form in the WorkflowPanel, which
// writes a `custom:llm:{base64(json)}` key into
// projectKeys. This chain is intentionally empty so that
// when no project-level override is set, the stage
// falls straight through to the mock provider. Re-populate
// if dashscope registration is restored.
var llmFallbackChain = []string{}

// callLLMWithFallback is the shared LLM caller used by all
// LLM-driven stages (Stage 0 / 0.5 / 2 / 4 / 8). It first
// checks projectKeys for a stage-specific or "llm" override,
// then walks the 7-model fallback chain; if all dashscope
// models fail, it falls through to the mock provider so the
// stage can still emit a structured response. Returns
// (modelName, text, costRMB, nil) on success. modelName
// starts with "mock:" if the result came from the mock
// fallback (the gate flags this so the user sees the run is
// degraded). costRMB is 0 for mock / failed paths, real for
// successful provider calls. The cost comes from
// resp.CostRMB which each provider computes from upstream
// usage (DashScope sums input * 0.002 + output * 0.004 per
// 1k tokens at the call site).
func callLLMWithFallback(ctx context.Context, systemPrompt, userPrompt string, projectKeys map[string]string, stageID string) (string, string, float64, error) {
	reg := provider.Default()

	// 1. Check project-level override for this specific stage
	//    Keys tried: stageID (e.g. "stage_0"), then "llm" (generic)
	//    Supports two key formats:
	//    - Registry key: "llm:dashscope:qwen3.7-plus" (looked up in registry)
	//    - Custom key:   "custom:llm:{base64(json)}" (dynamic, not in registry)
	for _, k := range []string{stageID, "llm"} {
		v, ok := projectKeys[k]
		if !ok || v == "" {
			continue
		}

		var p provider.Provider
		if strings.HasPrefix(v, "custom:llm:") {
			p = parseCustomLLMKey(v)
			if p == nil {
				continue
			}
		} else {
			var err error
			p, err = reg.Get(v)
			if err != nil {
				continue
			}
		}

		resp, err := p.Generate(ctx, provider.GenerationRequest{
			Prompt: userPrompt,
			Extra: map[string]interface{}{
				"system":          systemPrompt,
				"response_format": "json_object",
				"max_tokens":      4096,
				"temperature":     0.3,
				"stage_id":        stageID,
			},
		})
		if err != nil {
			continue
		}
		text, _ := resp.RawMeta["text"].(string)
		if text != "" {
			return p.Model(), text, resp.CostRMB, nil
		}
	}
	var lastErr error
	for _, modelName := range llmFallbackChain {
		for attempt := 0; attempt < 2; attempt++ {
			key := provider.Key(provider.TypeLLM, "dashscope", modelName)
			p, err := reg.Get(key)
			if err != nil {
				lastErr = fmt.Errorf("provider %s not registered: %w", key, err)
				break
			}
			resp, err := p.Generate(ctx, provider.GenerationRequest{
				Prompt: userPrompt,
				Extra: map[string]interface{}{
					"system":          systemPrompt,
					"response_format": "json_object",
					"max_tokens":      4096,
					"temperature":     0.3,
					"stage_id":        stageID,
				},
			})
			if err == nil {
				text, _ := resp.RawMeta["text"].(string)
				if text != "" {
					return modelName, text, resp.CostRMB, nil
				}
				lastErr = fmt.Errorf("provider %s returned empty text", key)
			} else {
				lastErr = err
				if strings.Contains(err.Error(), "403") {
					break
				}
				if attempt == 0 {
					continue
				}
			}
		}
	}

	// All real models failed. Fall through to the mock.
	mockKey := provider.Key(provider.TypeLLM, "mock", "mock-chat")
	mock, err := reg.Get(mockKey)
	if err == nil {
		resp, err := mock.Generate(ctx, provider.GenerationRequest{
			Prompt: userPrompt,
			Extra: map[string]interface{}{
				"system":          systemPrompt,
				"response_format": "json_object",
				"max_tokens":      4096,
				"temperature":     0.3,
				"stage_id":        stageID,
			},
		})
		if err == nil {
			text, _ := resp.RawMeta["text"].(string)
			if text != "" {
				return "mock:mock-chat", text, 0, nil
			}
		}
	}
	return "", "", 0, fmt.Errorf("llm fallback chain empty and mock unreachable: %w", lastErr)
}

// parseCustomLLMKey decodes a "custom:llm:{base64(json)}" key into a
// custom HTTP provider configured for LLM chat. The JSON payload has
// fields: api_url, api_key, model. This lets users configure any
// OpenAI-compatible LLM endpoint from the frontend without registering
// a new provider in the backend.
func parseCustomLLMKey(key string) provider.Provider {
	// Format: custom:llm:{base64(json)}
	parts := strings.SplitN(key, ":", 3)
	if len(parts) < 3 || parts[0] != "custom" || parts[1] != "llm" {
		return nil
	}
	jsonBytes, err := base64.StdEncoding.DecodeString(parts[2])
	if err != nil {
		return nil
	}
	var cfg struct {
		APIURL string `json:"api_url"`
		APIKey string `json:"api_key"`
		Model  string `json:"model"`
	}
	if err := json.Unmarshal(jsonBytes, &cfg); err != nil {
		return nil
	}
	if cfg.APIURL == "" || cfg.Model == "" {
		return nil
	}
	return provider.NewCustomHTTP(provider.CustomHTTPConfig{
		APIURL:       cfg.APIURL,
		APIKey:       cfg.APIKey,
		Model:        cfg.Model,
		RequestMode:  "llm_chat",
		TypeOverride: provider.TypeLLM,
	})
}
