// dashscope_llm.go implements the DashScope LLM provider for v5.
//
// DashScope exposes an OpenAI-compatible Chat Completions
// endpoint at https://dashscope.aliyuncs.com/compatible-mode/v1/.
// We use github.com/sashabaranov/go-openai as the wire
// client and pass the DashScope base URL + the same
// DASHSCOPE_API_KEY auth that the image/video providers use.
//
// v5 cares about three Qwen chat models:
//
//   - qwen3.7-plus   (workhorse; stage 0 extraction)
//   - qwen3.7-coder  (code-aware, optional for asset code-gen)
//   - qwen3-max      (premium; rare use, deep reasoning)
//
// Cost is approximated as 0.002 RMB per 1k tokens (input
// counts, output counts double). This is intentionally
// coarse — exact pricing requires the usage block from the
// upstream response, which we surface in RawMeta for the
// budget tracker to refine later.
package provider

import (
	"context"
	"errors"
	"fmt"
	"net/http"
	"os"
	"time"

	goopenai "github.com/sashabaranov/go-openai"
)

// dashScopeOpenAIBase is the OpenAI-compatible base URL for
// DashScope. Trailing slash matters — the go-openai client
// appends "/chat/completions" verbatim.
const dashScopeOpenAIBase = "https://dashscope.aliyuncs.com/compatible-mode/v1/"

const dashScopeLLMTimeout = 120 * time.Second

// dashScopeLLM is a single (model) configuration. Each Qwen
// chat variant shares the same wire format; the differences
// are cost (RMB per 1k tokens) and the system prompt we use
// to nudge JSON output when the workflow stage asks for it.
type dashScopeLLM struct {
	model        string
	costPerKTok  float64 // RMB per 1k input tokens
	modelKTokOut float64 // RMB per 1k output tokens
	client       *goopenai.Client
}

func NewDashScopeLLM(model string, costIn, costOut float64, apiKey string) *dashScopeLLM {
	cfg := goopenai.DefaultConfig(apiKey)
	cfg.BaseURL = dashScopeOpenAIBase
	// The go-openai Config's HTTPClient field is the
	// HTTPDoer interface, not *http.Client, so we set the
	// timeout on a fresh *http.Client and assign it. The
	// default client is the package-level http.DefaultClient
	// which has no timeout.
	cfg.HTTPClient = &http.Client{Timeout: dashScopeLLMTimeout}
	return &dashScopeLLM{
		model:        model,
		costPerKTok:  costIn,
		modelKTokOut: costOut,
		client:       goopenai.NewClientWithConfig(cfg),
	}
}

func (d *dashScopeLLM) Name() string         { return Key(TypeLLM, "dashscope", d.model) }
func (d *dashScopeLLM) Type() ProviderType   { return TypeLLM }
func (d *dashScopeLLM) Vendor() string       { return "dashscope" }
func (d *dashScopeLLM) Model() string        { return d.model }

func (d *dashScopeLLM) Capabilities() []Capability {
	return []Capability{CapChat}
}

func (d *dashScopeLLM) HasCapability(cap Capability) bool {
	return cap == CapChat
}

// HealthCheck does a 1-token probe call. We use the cheapest
// model variant on the registry as the ping target so the
// health check costs effectively nothing. If the upstream
// is down or the key is wrong, this surfaces the error.
func (d *dashScopeLLM) HealthCheck(ctx context.Context) error {
	_, err := d.client.CreateChatCompletion(ctx, goopenai.ChatCompletionRequest{
		Model: d.model,
		Messages: []goopenai.ChatCompletionMessage{
			{Role: "user", Content: "ping"},
		},
		MaxTokens: 1,
	})
	if err != nil {
		return fmt.Errorf("%w: %v", ErrUpstream, err)
	}
	return nil
}

// Generate sends a single chat completion. The GenerationRequest
// shape does not yet have a System field, so for now we
// prepend the system prompt (if any) by stuffing it into the
// first message. This will move to a proper field in v5.1.
//
// For JSON-mode callers: set Extra["response_format"] to
// "json_object" (string) or {"type":"json_object"} (struct).
// The upstream requires the word "json" somewhere in the
// prompt; we don't enforce that here, the workflow stage does.
func (d *dashScopeLLM) Generate(ctx context.Context, req GenerationRequest) (GenerationResponse, error) {
	start := time.Now()
	if os.Getenv("DASHSCOPE_API_KEY") == "" {
		return GenerationResponse{}, fmt.Errorf("%w: DASHSCOPE_API_KEY not set", ErrInvalidRequest)
	}

	messages := []goopenai.ChatCompletionMessage{}
	if sysMsg, ok := req.Extra["system"].(string); ok && sysMsg != "" {
		messages = append(messages, goopenai.ChatCompletionMessage{
			Role: "system", Content: sysMsg,
		})
	}
	messages = append(messages, goopenai.ChatCompletionMessage{
		Role: "user", Content: req.Prompt,
	})

	chatReq := goopenai.ChatCompletionRequest{
		Model:    d.model,
		Messages: messages,
	}
	if v, ok := req.Extra["max_tokens"].(int); ok && v > 0 {
		chatReq.MaxTokens = v
	}
	if v, ok := req.Extra["temperature"].(float64); ok {
		chatReq.Temperature = float32(v)
	}
	if v, ok := req.Extra["response_format"].(string); ok && v == "json_object" {
		chatReq.ResponseFormat = &goopenai.ChatCompletionResponseFormat{
			Type: "json_object",
		}
	}

	resp, err := d.client.CreateChatCompletion(ctx, chatReq)
	if err != nil {
		var apiErr *goopenai.APIError
		if errors.As(err, &apiErr) {
			if apiErr.HTTPStatusCode == 429 {
				return GenerationResponse{}, fmt.Errorf("%w: %s", ErrRateLimited, apiErr.Message)
			}
			return GenerationResponse{}, fmt.Errorf("%w: status=%d msg=%s", ErrUpstream, apiErr.HTTPStatusCode, apiErr.Message)
		}
		return GenerationResponse{}, fmt.Errorf("%w: %v", ErrUpstream, err)
	}

	if len(resp.Choices) == 0 {
		return GenerationResponse{}, fmt.Errorf("%w: empty choices array", ErrUpstream)
	}

	text := resp.Choices[0].Message.Content
	cost := d.estimateCost(resp.Usage.PromptTokens, resp.Usage.CompletionTokens)

	return GenerationResponse{
		Outputs: []Output{{
			URL:      "", // chat has no URL; text lives in Metadata
			MimeType: "text/plain",
			// Bytes is unused for chat; the workflow reads
			// Outputs[0].Metadata["text"] instead.
		}},
		CostRMB:    cost,
		DurationMs: time.Since(start).Milliseconds(),
		RawMeta: map[string]interface{}{
			"model":             d.model,
			"text":              text,
			"prompt_tokens":     resp.Usage.PromptTokens,
			"completion_tokens": resp.Usage.CompletionTokens,
			"total_tokens":      resp.Usage.TotalTokens,
			"finish_reason":     resp.Choices[0].FinishReason,
			"request_id":        resp.ID,
		},
	}, nil
}

// estimateCost returns the rough RMB cost for a chat
// completion, given the upstream's usage counters. Output
// tokens are charged at 2x input in our coarse model
// (matches DashScope's published ratio for qwen3.7-plus).
func (d *dashScopeLLM) estimateCost(inTok, outTok int) float64 {
	if inTok <= 0 && outTok <= 0 {
		return 0
	}
	inCost := float64(inTok) / 1000.0 * d.costPerKTok
	outCost := float64(outTok) / 1000.0 * d.modelKTokOut
	return inCost + outCost
}

// EstimateCost returns a pre-call RMB estimate. We don't know
// exact token counts until the model responds, so we use a
// fixed 2k-in / 1k-out budget as the picker display. Users see
// "≈¥0.010" next to the model in P0-AI-5 picker.
//
// P0-AI-5 canvas picker reuses this to display price-per-call
// without actually invoking the LLM.
func (d *dashScopeLLM) EstimateCost(req GenerationRequest) float64 {
	return d.estimateCost(2000, 1000)
}

func (d *dashScopeLLM) Close() error {
	return nil // http client has no Close
}

func init() {
	// Register the Qwen chat models v5 cares about. Costs
	// are per-1k-token RMB (2025-08 snapshot). LLM is the
	// only provider type that re-reads the DASHSCOPE_API_KEY
	// at every Generate call (see the env-var check at the
	// top of Generate). The apiKey passed to NewDashScopeLLM
	// is the value at init() time and may go stale; if the
	// workflow sees auth errors, restart the server to
	// re-init the LLM providers.
	//
	// B1.1: extended to 7-model fallback chain (mirrors v4
	// novel_to_source.py TEXT_MODEL_FALLBACK_CHAIN). All
	// entries are dashscope OpenAI-compatible chat models.
	apiKey := os.Getenv("DASHSCOPE_API_KEY")
	// Primary trio (registered before B1, kept for compat)
	_ = Register(NewDashScopeLLM("qwen3.7-plus", 0.002, 0.006, apiKey))
	_ = Register(NewDashScopeLLM("qwen3.7-coder", 0.002, 0.006, apiKey))
	_ = Register(NewDashScopeLLM("qwen3-max", 0.020, 0.060, apiKey))
	// B1.1 7-model fallback chain extras (cheaper / older
	// variants; same OpenAI-compatible API). Each name
	// gets registered so the resolver layer can pick it
	// up; if a model name is deprecated upstream the call
	// will surface a 4xx and we move to the next.
	_ = Register(NewDashScopeLLM("qwen3.7-plus-2026-05-26", 0.002, 0.006, apiKey))
	_ = Register(NewDashScopeLLM("qwen3.7-max-preview", 0.020, 0.060, apiKey))
	_ = Register(NewDashScopeLLM("qwen3.6-plus-2026-04-02", 0.002, 0.006, apiKey))
	_ = Register(NewDashScopeLLM("qwen3.6-max-preview", 0.020, 0.060, apiKey))
	_ = Register(NewDashScopeLLM("qwen3.6-flash", 0.000, 0.000, apiKey))     // free tier
	_ = Register(NewDashScopeLLM("qwen3.5-flash", 0.000, 0.000, apiKey))     // free tier
}
