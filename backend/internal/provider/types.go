// Package provider implements the v5 Provider abstraction layer
// (ARCHITECTURE 7). Each provider exposes a uniform Generate method
// over a 4-class capability surface (image / video / llm / audio) so
// the workflow stages can swap backends without rewriting the stage
// logic.
//
// Concrete providers (dashscope_image, openai_image, volces_video
// etc.) live in sibling files and register themselves into the
// package-global Registry at init().
package provider

import (
	"errors"
	"fmt"
)

// ProviderType is the broad capability class a provider belongs to.
// The 4 values match ARCHITECTURE 7.1.
type ProviderType string

const (
	TypeImage ProviderType = "image"
	TypeVideo ProviderType = "video"
	TypeLLM   ProviderType = "llm"
	TypeAudio ProviderType = "audio"
)

// Capability is a fine-grained operation a provider supports. Each
// ProviderType has a typical capability subset:
//
//	image: text2image, i2i, multi_image_ref
//	video: t2v, i2v
//	llm:   chat
//	audio: tts, music
//
// Capabilities() reports which subset the concrete implementation
// actually supports so the workflow engine can pick a provider that
// can do the requested operation.
type Capability string

const (
	CapText2Image    Capability = "text2image"
	CapI2I           Capability = "i2i"
	CapMultiImageRef Capability = "multi_image_ref"
	CapT2V           Capability = "t2v"
	CapI2V           Capability = "i2v"
	CapChat          Capability = "chat"
	CapTTS           Capability = "tts"
	CapMusic         Capability = "music"
)

// Common errors returned by the provider layer. Concrete providers
// may wrap these (errors.Is) to expose richer context.
var (
	ErrUnsupportedCapability = errors.New("provider: capability not supported")
	ErrRateLimited           = errors.New("provider: rate limited")
	ErrUpstream              = errors.New("provider: upstream error")
	ErrInvalidRequest        = errors.New("provider: invalid request")
)

// GenerationRequest is the uniform request shape every provider
// consumes. Fields not relevant to a given capability are ignored
// (e.g. ReferenceImages is only consulted by image-i2i / video-i2v /
// multi_image_ref providers).
//
// Negative holds the negative prompt (image/video). Size is the
// canonical "WxH" string, e.g. "1280x720". Count is the number of
// outputs to produce per request (image / video). DurationSeconds
// and Resolution are video-only (Default 5s, 720P).
// ReferenceImages[0] is the i2i/i2v source image. Extra is a free
// form bag for vendor-specific knobs the workflow stage may set
// (e.g. seed, guidance_scale).
type GenerationRequest struct {
	Model            string
	Prompt           string
	Negative         string
	Size             string
	Count            int
	DurationSeconds  int
	Resolution       string
	ReferenceImages  []string
	Extra            map[string]interface{}
}

// GenerationResponse is what a provider returns. Outputs is the
// payload (image / video / text). CostRMB is the total cost of the
// request in CNY (used for budget tracking in workflow stages).
// DurationMs is wall-clock time spent inside Generate. RawMeta
// carries vendor-specific response data (request id, full JSON
// payload, etc.) for audit / debugging.
type GenerationResponse struct {
	Outputs    []Output
	CostRMB    float64
	DurationMs int64
	RawMeta    map[string]interface{}
}

// Output is a single generated artefact. URL is the storage
// location (HTTP URL, OSS URL, or local file path — providers
// should pick whatever they can return). The other fields are
// metadata: Bytes for size, MimeType for content sniffing,
// Width/Height in pixels, DurationSec for video/audio.
type Output struct {
	URL         string
	Bytes       int64
	MimeType    string
	Width       int
	Height      int
	DurationSec int
}

// Key returns the registry key for a (type, vendor, model) triple.
// Example: Key("image", "dashscope", "qwen-image-plus") -> "image:dashscope:qwen-image-plus"
//
// ARCHITECTURE 7.2's example uses "dashscope:qwen-image-plus"
// (vendor:model). This helper adds the type as a first component
// so the registry can answer "give me all image providers" via a
// prefix scan without parsing.
func Key(typ ProviderType, vendor, model string) string {
	return fmt.Sprintf("%s:%s:%s", typ, vendor, model)
}
