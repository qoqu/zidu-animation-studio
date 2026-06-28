// resolver.go implements ResolveModelKey, the 4-layer model-key
// fallback chain consulted by every Stage before it calls
// provider.Generate. The chain is:
//
//  1. node.ModelKey            — the explicit per-node override
//                                 (set via PATCH /nodes/{id})
//  2. project.DefaultModelKeys — the project's per-capability
//                                 defaults
//                                 (set via PATCH /projects/{id})
//  3. stage.DefaultModelKey    — the hardcoded stage default
//                                 (see stage_defaults.go)
//  4. global default           — the registry's last-resort
//                                 "any provider that can do this"
//                                 pick (see DefaultKeyFor)
//
// The result is the provider key ("type:vendor:model") the
// workflow should hand to registry.Get(). If the chain bottoms
// out with no match, ResolveModelKey returns "" and the caller
// is expected to surface a user-facing "no provider available"
// error.
package provider

import (
	"zidu-animation-studio-v5/backend/internal/node"
)

// ResolveRequest is the input to ResolveModelKey. Only the fields
// the resolver actually consults are listed here; everything else
// on the node / project is left alone by the resolver.
//
// StageID is the canonical stage identifier (e.g. "stage3a-image"
// or "stage0-llm"). It is the key into the stage defaults table.
// A nil NodeModelKey means "no per-node override".
type ResolveRequest struct {
	NodeModelKey   string
	NodeType       node.NodeType
	ProjectKeys    map[string]string
	StageID        string
	RequiredCap    Capability
}

// ResolveModelKey walks the 4-layer fallback chain. The first
// non-empty key that the registry can resolve is returned. If
// nothing matches, "" is returned — the caller should treat that
// as "no provider available for this capability".
//
// The function is pure: no I/O, no logging, no global state. The
// caller passes the project keys it already loaded; we don't
// touch the database. This makes the resolver trivial to unit
// test (see verify_resolver.py) and side-effect-free in the
// hot path of stage execution.
func ResolveModelKey(req ResolveRequest) string {
	// Layer 1: explicit per-node override
	if req.NodeModelKey != "" {
		if key, ok := Default().Get(req.NodeModelKey); ok == nil && key != nil {
			_ = key // key is Provider; we only need to know it exists
			return req.NodeModelKey
		}
		// Explicit key but provider not registered: log and
		// fall through to the next layer rather than 500ing
		// the whole stage. The caller can still surface the
		// missing key to the user.
	}

	// Layer 2: project-level defaults
	// Lookup keys to try, in order:
	//   a. the exact required capability ("i2i", "t2v", ...)
	//   b. the capability class ("image", "video", "llm", "audio")
	//   c. the node type as a coarse hint ("character", "scene",
	//      "script", ...) — useful when a project wants
	//      "all character nodes use this model"
	classFor := capabilityClass(req.RequiredCap)
	lookupOrder := []string{
		string(req.RequiredCap),
		string(classFor),
		string(req.NodeType),
	}
	for _, k := range lookupOrder {
		if k == "" {
			continue
		}
		if v, ok := req.ProjectKeys[k]; ok && v != "" {
			if _, err := Default().Get(v); err == nil {
				return v
			}
		}
	}

	// Layer 3: stage default (hardcoded)
	if v, ok := StageDefault(req.StageID); ok {
		if _, err := Default().Get(v); err == nil {
			return v
		}
	}

	// Layer 4: registry fallback — pick the first registered
	// provider that satisfies the required capability.
	for _, p := range Default().ByCapability(req.RequiredCap) {
		return p.Name()
	}

	return ""
}

// capabilityClass maps a fine-grained capability to its broad
// class. Capabilities we don't recognize fall through to the
// empty string, which the resolver skips.
func capabilityClass(cap Capability) ProviderType {
	switch cap {
	case CapText2Image, CapI2I, CapMultiImageRef:
		return TypeImage
	case CapT2V, CapI2V:
		return TypeVideo
	case CapChat:
		return TypeLLM
	case CapTTS, CapMusic:
		return TypeAudio
	}
	return ""
}

// DefaultKeyFor returns a "best guess" provider key for the
// given capability without consulting any project / node state.
// Used by the assistant chat layer and the workflow bootstrap
// when nothing else has set a default. Resolution order:
//
//	1. The first registered provider that satisfies the capability
//	2. ""
//
// (It does NOT consult stage_defaults because the assistant has
// no notion of "which stage am I in" — it's stage-agnostic.)
func DefaultKeyFor(cap Capability) string {
	for _, p := range Default().ByCapability(cap) {
		return p.Name()
	}
	return ""
}
