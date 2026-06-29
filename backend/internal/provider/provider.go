package provider

import (
	"context"
	"fmt"
	"sort"
	"sync"
)

// Provider is the uniform interface every concrete backend
// (dashscope_image, openai_image, volces_video, …) implements.
//
// ARCHITECTURE 7.1 lists the read-only metadata methods. Generate
// is the single write method; it must be safe for concurrent
// callers (concrete providers are expected to serialize on a
// per-vendor HTTP client and gate by their own rate limits).
type Provider interface {
	// Name is the full registry key, e.g.
	// "image:dashscope:qwen-image-plus". Useful for logs.
	Name() string

	// Type returns the broad capability class
	// (image / video / llm / audio).
	Type() ProviderType

	// Vendor returns the vendor prefix, e.g. "dashscope",
	// "openai", "volces". Used in registry keys and in the
	// workflow config to express "give me any dashscope
	// image provider".
	Vendor() string

	// Model returns the concrete model name, e.g.
	// "qwen-image-plus". Combined with Vendor and Type
	// this is the registry key.
	Model() string

	// Capabilities returns the fine-grained operations this
	// implementation supports. Used by the workflow engine
	// to pick a provider that can do the requested op.
	Capabilities() []Capability

	// HasCapability is a small convenience: registry callers
	// can ask "can you do i2i?" without scanning a slice.
	HasCapability(cap Capability) bool

	// HealthCheck probes the vendor endpoint and returns nil
	// on healthy. Implementation should be cheap (one HEAD or
	// a small GET) and short-lived (a few seconds).
	HealthCheck(ctx context.Context) error

	// Generate runs the request and returns the response.
	// Errors must wrap one of the package-level sentinels
	// (ErrUnsupportedCapability / ErrRateLimited /
	// ErrUpstream / ErrInvalidRequest) so callers can errors.Is.
	Generate(ctx context.Context, req GenerationRequest) (GenerationResponse, error)

	// EstimateCost returns the rough RMB cost of a Generate call
	// without actually running it. Used by the canvas UI to show
	// "≈¥0.20/张" next to each model in the picker so users can
	// pick by price.
	//
	// req carries the same knobs as Generate (prompt, size, count,
	// duration) so the estimate can be specific. The function MUST
	// be cheap and side-effect-free (no network). The exact returned
	// value is best-effort — final CostRMB on the GenerationResponse
	// is the source of truth.
	EstimateCost(req GenerationRequest) float64

	// Close releases any owned resources (HTTP client,
	// SDK handles, …). Idempotent.
	Close() error
}

// Registry is a process-global lookup table from "type:vendor:model"
// to a concrete Provider. Concrete providers self-register via
// init() (see mock_image.go for an example). The workflow engine
// looks up by full key (default) or by capability + type prefix
// scan.
type Registry struct {
	mu        sync.RWMutex
	providers map[string]Provider
}

// NewRegistry returns an empty registry. Use the package-level
// Default() in production code; the explicit constructor exists
// for tests that need an isolated registry.
func NewRegistry() *Registry {
	return &Registry{providers: make(map[string]Provider)}
}

// Register adds a provider to the registry, keyed by its Name().
// Returns an error if a provider with the same key is already
// registered. Concurrent registration is safe; the first writer
// wins on a race.
func (r *Registry) Register(p Provider) error {
	if p == nil {
		return fmt.Errorf("provider: nil provider")
	}
	key := p.Name()
	r.mu.Lock()
	defer r.mu.Unlock()
	if _, ok := r.providers[key]; ok {
		return fmt.Errorf("provider: %q already registered", key)
	}
	r.providers[key] = p
	return nil
}

// Get returns the provider registered under key, or wraps
// ErrUnregistered if no such key exists.
func (r *Registry) Get(key string) (Provider, error) {
	r.mu.RLock()
	defer r.mu.RUnlock()
	p, ok := r.providers[key]
	if !ok {
		return nil, fmt.Errorf("%w: %q", ErrUnregistered, key)
	}
	return p, nil
}

// Unregister removes a provider. Mostly useful in tests; production
// code never unregisters because the registry is process-global.
func (r *Registry) Unregister(key string) {
	r.mu.Lock()
	defer r.mu.Unlock()
	delete(r.providers, key)
}

// Names returns every registered key, sorted. Snapshot-only: not
// safe to enumerate while registering.
func (r *Registry) Names() []string {
	r.mu.RLock()
	defer r.mu.RUnlock()
	out := make([]string, 0, len(r.providers))
	for k := range r.providers {
		out = append(out, k)
	}
	sort.Strings(out)
	return out
}

// ByType returns every provider whose Type() matches typ, sorted
// by key. Used by the workflow engine to ask "give me every image
// provider" and pick the cheapest / fastest / only-capable one.
func (r *Registry) ByType(typ ProviderType) []Provider {
	r.mu.RLock()
	defer r.mu.RUnlock()
	out := make([]Provider, 0)
	for _, p := range r.providers {
		if p.Type() == typ {
			out = append(out, p)
		}
	}
	return out
}

// ByCapability returns every provider that supports cap. Used by
// the workflow engine to ask "give me every provider that can do
// i2i" without caring about the vendor.
func (r *Registry) ByCapability(cap Capability) []Provider {
	r.mu.RLock()
	defer r.mu.RUnlock()
	out := make([]Provider, 0)
	for _, p := range r.providers {
		if p.HasCapability(cap) {
			out = append(out, p)
		}
	}
	return out
}

// defaultReg is the package-global registry. Concrete providers
// register into it via init(). Tests should use NewRegistry
// instead of mutating the global.
var defaultReg = NewRegistry()

// Default returns the package-global registry.
func Default() *Registry { return defaultReg }

// Register is a convenience for the common pattern
// "register a provider into the package-global registry at init".
func Register(p Provider) error { return defaultReg.Register(p) }

// ErrUnregistered is returned by Get when the key is not in the
// registry. Exposed for callers that want to errors.Is.
var ErrUnregistered = fmt.Errorf("provider: not registered")
