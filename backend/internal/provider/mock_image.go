package provider

import (
	"context"
	"fmt"
	"sync"
	"time"
)

// mockImage is a deterministic test provider that pretends to do
// text2image. It is NOT a real model; it returns placeholder bytes
// and synthesised metadata. The point of the mock is to validate
// the Provider interface, the Registry, and the caller's wiring
// (workflow stage �?registry.Get �?provider.Generate) without
// burning API budget.
//
// The mock can simulate three failure modes selected at Register
// time so workflow error paths get exercised in tests too.
//
// mockImage is registered into the package-global registry under
// the key "image:mock:mock-t2i" at init() so any code path that
// wants a working image provider can find one without a vendor
// setup.
type mockImage struct {
	mu         sync.Mutex
	failKind   string // "rate" / "upstream" / "" (ok)
	delay      time.Duration
	costPerGen float64
	closed     bool
}

func init() {
	// Register a healthy mock by default. Tests can call
	// provider.Default().Get(...) and exercise the full
	// provider path without network.
	_ = Register(&mockImage{
		failKind:   "",
		delay:      0,
		costPerGen: 0.0,
	})
}

func (m *mockImage) Name() string         { return Key(TypeImage, "mock", "mock-t2i") }
func (m *mockImage) Type() ProviderType   { return TypeImage }
func (m *mockImage) Vendor() string       { return "mock" }
func (m *mockImage) Model() string        { return "mock-t2i" }
func (m *mockImage) Capabilities() []Capability {
	return []Capability{CapText2Image, CapI2I}
}

func (m *mockImage) HasCapability(cap Capability) bool {
	for _, c := range m.Capabilities() {
		if c == cap {
			return true
		}
	}
	return false
}

func (m *mockImage) HealthCheck(ctx context.Context) error {
	m.mu.Lock()
	defer m.mu.Unlock()
	if m.closed {
		return fmt.Errorf("mock: closed")
	}
	return nil
}

func (m *mockImage) Generate(ctx context.Context, req GenerationRequest) (GenerationResponse, error) {
	m.mu.Lock()
	closed := m.closed
	delay := m.delay
	fail := m.failKind
	cost := m.costPerGen
	m.mu.Unlock()

	if closed {
		return GenerationResponse{}, fmt.Errorf("mock: closed")
	}

	// Simulate a small processing delay (so timing-related
	// tests have something to time).
	if delay > 0 {
		select {
		case <-ctx.Done():
			return GenerationResponse{}, ctx.Err()
		case <-time.After(delay):
		}
	} else {
		if err := ctx.Err(); err != nil {
			return GenerationResponse{}, err
		}
	}

	switch fail {
	case "rate":
		return GenerationResponse{}, fmt.Errorf("%w: mock rate-limited", ErrRateLimited)
	case "upstream":
		return GenerationResponse{}, fmt.Errorf("%w: mock upstream blew up", ErrUpstream)
	}

	// Default path: synthesise Count placeholder outputs.
	// We return a tiny data: URI containing a 1x1 PNG so the
	// P1-UX-6 mounter (and any real http fetcher) can read
	// it. 67 bytes of base64 = 1px transparent PNG; this is
	// enough to validate mount end-to-end without burning
	// disk space or requiring network access.
	const onePxPNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
	count := req.Count
	if count <= 0 {
		count = 1
	}
	out := make([]Output, 0, count)
	for i := 0; i < count; i++ {
		out = append(out, Output{
			URL:      onePxPNG,
			Bytes:    67,
			MimeType: "image/png",
			Width:    1,
			Height:   1,
		})
	}
	return GenerationResponse{
		Outputs:    out,
		CostRMB:    cost * float64(count),
		DurationMs: 1,
		RawMeta: map[string]interface{}{
			"mock":   true,
			"prompt": req.Prompt,
		},
	}, nil
}

func (m *mockImage) Close() error {
	m.mu.Lock()
	defer m.mu.Unlock()
	m.closed = true
	return nil
}

// EstimateCost returns 0 (mock providers are free).
func (m *mockImage) EstimateCost(req GenerationRequest) float64 {
	return 0
}
