// mock_llm.go provides a mock LLM provider for tests, CI,
// and offline dev. The real DashScope qwen3.7-plus requires
// a non-free-tier API key; the mock returns canned
// responses so the workflow can run end-to-end without
// burning budget.
package provider

import (
	"context"
	"fmt"
	"strings"
	"time"
)

type mockLLM struct {
	model string
}

func NewMockLLM(model string) *mockLLM {
	return &mockLLM{model: model}
}

func (m *mockLLM) Name() string         { return Key(TypeLLM, "mock", m.model) }
func (m *mockLLM) Type() ProviderType   { return TypeLLM }
func (m *mockLLM) Vendor() string       { return "mock" }
func (m *mockLLM) Model() string        { return m.model }

func (m *mockLLM) Capabilities() []Capability {
	return []Capability{CapChat}
}

func (m *mockLLM) HasCapability(cap Capability) bool {
	return cap == CapChat
}

// HealthCheck is a no-op; mock always healthy.
func (m *mockLLM) HealthCheck(ctx context.Context) error {
	return nil
}

// Generate returns a deterministic canned response that
// echoes the input prompt's first 80 chars. Workflow
// stages that need real LLM output should swap to
// `llm:dashscope:qwen3.7-plus` once the key has a paid
// tier attached.
func (m *mockLLM) Generate(ctx context.Context, req GenerationRequest) (GenerationResponse, error) {
	start := time.Now()

	echo := req.Prompt
	if len(echo) > 80 {
		echo = echo[:80] + "..."
	}
	text := fmt.Sprintf("[mock-%s] %s", m.model, echo)
	// crude JSON mode detection: if response_format is
	// json_object, return a JSON object back
	if rf, ok := req.Extra["response_format"].(string); ok && rf == "json_object" {
		text = fmt.Sprintf(`{"mock":true,"model":"%s","echo":%q}`, m.model, echo)
	}
	text = strings.TrimSpace(text)

	return GenerationResponse{
		Outputs: []Output{{MimeType: "text/plain"}},
		CostRMB: 0,
		DurationMs: time.Since(start).Milliseconds(),
		RawMeta: map[string]interface{}{
			"model":            m.model,
			"mock":             true,
			"text":             text,
			"prompt_tokens":    len(req.Prompt) / 4,
			"completion_tokens": len(text) / 4,
			"total_tokens":     (len(req.Prompt) + len(text)) / 4,
		},
	}, nil
}

func (m *mockLLM) Close() error {
	return nil
}

func init() {
	_ = Register(NewMockLLM("mock-chat"))
}
