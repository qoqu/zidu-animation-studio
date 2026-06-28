// registry.go manages the in-memory lookup of StyleBaseline
// rows. At startup Register() is called once per built-in (from
// init() in style.go) and the SQLite store hydrates any
// user-added rows on first use.
//
// The registry is concurrency-safe (sync.RWMutex) so the API
// handler can read while the SQLite hydration runs in a
// goroutine. Mutations (POST /api/v1/style-baselines) take the
// write lock; reads (GET) take the read lock.
package style

import (
	"errors"
	"fmt"
	"sort"
	"sync"
)

var (
	// ErrNotFound is returned by Get when the requested id
	// does not exist in either the built-in set or the
	// user-added set.
	ErrNotFound = errors.New("style: baseline not found")

	// ErrDuplicate is returned by Register when the id is
	// already taken. Both built-in and user-added ids share
	// the same namespace; collisions are rejected.
	ErrDuplicate = errors.New("style: baseline id already exists")
)

// Registry is the in-memory map of all baselines. The zero
// value is not usable — call NewRegistry().
type Registry struct {
	mu       sync.RWMutex
	baselines map[string]Baseline // keyed by id
}

// NewRegistry returns an empty registry. The caller is
// expected to call Register() once per built-in before serving
// requests.
func NewRegistry() *Registry {
	return &Registry{
		baselines: make(map[string]Baseline, 32),
	}
}

// Register adds a baseline to the registry. Built-in id
// collisions (same id registered twice) are rejected. User-added
// ids that collide with built-ins are also rejected — user
// ids must be unique across the whole namespace.
func (r *Registry) Register(b Baseline) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	if _, exists := r.baselines[b.ID]; exists {
		return fmt.Errorf("%w: %q", ErrDuplicate, b.ID)
	}
	r.baselines[b.ID] = b
	return nil
}

// MustRegister is Register that panics on error. Use only at
// init() time where a duplicate id is a programming error.
func (r *Registry) MustRegister(b Baseline) {
	if err := r.Register(b); err != nil {
		panic(err)
	}
}

// Get returns the baseline by id, or ErrNotFound.
func (r *Registry) Get(id string) (Baseline, error) {
	r.mu.RLock()
	defer r.mu.RUnlock()
	b, ok := r.baselines[id]
	if !ok {
		return Baseline{}, fmt.Errorf("%w: %q", ErrNotFound, id)
	}
	return b, nil
}

// Unregister removes a baseline by id. Returns ErrNotFound
// if the id is not present. Used by the SQLite store to
// remove user-added rows; the built-in rows are never
// removed (Delete() in store.go checks Origin first).
func (r *Registry) Unregister(id string) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	if _, ok := r.baselines[id]; !ok {
		return fmt.Errorf("%w: %q", ErrNotFound, id)
	}
	delete(r.baselines, id)
	return nil
}

// List returns all baselines, sorted by (family, id) so the UI
// renders in family-grouped order. The result is a fresh slice;
// callers may mutate it freely.
func (r *Registry) List() []Baseline {
	r.mu.RLock()
	defer r.mu.RUnlock()
	out := make([]Baseline, 0, len(r.baselines))
	for _, b := range r.baselines {
		out = append(out, b)
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].Family != out[j].Family {
			return out[i].Family < out[j].Family
		}
		return out[i].ID < out[j].ID
	})
	return out
}

// Count returns the number of baselines currently registered.
func (r *Registry) Count() int {
	r.mu.RLock()
	defer r.mu.RUnlock()
	return len(r.baselines)
}

// Default is the package-level registry. The 13 built-ins
// register themselves in init() below; the API handler hydrates
// any user-added rows on demand.
var Default = NewRegistry()

func init() {
	for _, b := range Builtins() {
		Default.MustRegister(b)
	}
}
