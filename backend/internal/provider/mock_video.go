package provider

import (
	"context"
	"fmt"
	"sync"
	"time"
)

// mockVideo is a deterministic test provider that pretends to do
// t2v/i2v. It returns a placeholder data: URI (1x1 transparent
// PNG) as the "video" URL so downstream code that expects a URL
// gets something usable. Registered under "video:mock:mock-t2v".
type mockVideo struct {
	mu         sync.Mutex
	delay      time.Duration
	costPerSec float64
	closed     bool
}

func init() {
	_ = Register(&mockVideo{
		delay:      10 * time.Millisecond,
		costPerSec: 0.0, // free mock
	})
}

func (m *mockVideo) Name() string         { return Key(TypeVideo, "mock", "mock-t2v") }
func (m *mockVideo) Type() ProviderType   { return TypeVideo }
func (m *mockVideo) Vendor() string       { return "mock" }
func (m *mockVideo) Model() string        { return "mock-t2v" }
func (m *mockVideo) Capabilities() []Capability {
	return []Capability{CapT2V, CapI2V}
}

func (m *mockVideo) HasCapability(cap Capability) bool {
	for _, c := range m.Capabilities() {
		if c == cap {
			return true
		}
	}
	return false
}

func (m *mockVideo) HealthCheck(ctx context.Context) error {
	return nil
}

func (m *mockVideo) Generate(ctx context.Context, req GenerationRequest) (GenerationResponse, error) {
	m.mu.Lock()
	defer m.mu.Unlock()

	if m.closed {
		return GenerationResponse{}, fmt.Errorf("%w: mock video provider closed", ErrUpstream)
	}

	select {
	case <-time.After(m.delay):
	case <-ctx.Done():
		return GenerationResponse{}, ctx.Err()
	}

	dur := req.DurationSeconds
	if dur <= 0 {
		dur = 5
	}

	// Return a data: URI so downstream code gets a usable URL
	// without network access. Using a tiny PNG as placeholder.
	dataURI := "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="

	return GenerationResponse{
		Outputs: []Output{
			{
				URL:         dataURI,
				MimeType:    "video/mp4",
				DurationSec: dur,
				Width:       1280,
				Height:      720,
			},
		},
		CostRMB:    m.costPerSec * float64(dur),
		DurationMs: m.delay.Milliseconds(),
		RawMeta: map[string]interface{}{
			"mock":   true,
			"model":  m.Model(),
			"dur_s":  dur,
			"had_ref": len(req.ReferenceImages) > 0,
		},
	}, nil
}

func (m *mockVideo) EstimateCost(req GenerationRequest) float64 {
	dur := req.DurationSeconds
	if dur <= 0 {
		dur = 5
	}
	return m.costPerSec * float64(dur)
}

func (m *mockVideo) Close() error {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.closed = true
	return nil
}
