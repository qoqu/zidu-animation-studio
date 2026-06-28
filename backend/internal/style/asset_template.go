// asset_template.go builds the prompt template for a single
// (baseline, asset_type) cell of the art-matrix.
//
// The v5 contract is:
//
//   1. Stage 3 (image generation) calls Build() to get a
//      pre-filled template, then fills in the asset's
//      dynamic descriptors (e.g. character name, scene
//      environment) and sends to the upstream model.
//
//   2. The template is deterministic for a given (bl, at)
//      pair so the audit log can re-render it from the
//      baseline id alone.
//
//   3. The template is the SAME format v4 used (style
//      prefix → asset body → global suffix), so v4 prompt
//      migration is a drop-in.
//
// Build() returns a Template, which is the assembled string
// plus the negative prompt (also split into baseline-specific
// and global-anti-conflict). The caller can further append
// per-asset negations if needed.
package style

import (
	"fmt"
	"strings"
	"time"
)

// AssetBody is the per-asset descriptors that go between the
// baseline prefix and the global suffix. Each field is a
// free-form string the workflow stage composes; the template
// builder doesn't validate their content.
type AssetBody struct {
	Subject  string            // e.g. "萧珩" / "玄冰宫论道台"
	Desc     string            // e.g. "身穿灰色汉服, 持玉简"
	Extras   map[string]string // optional dimensional hints
	Negative string            // additional negative tokens (overrides defaults if set)
}

// Template is the assembled prompt + negative prompt. Both
// fields are non-empty when Build succeeds; the caller
// appends ConcatenateSeparator (default: ", ") when joining
// multiple body fields.
type Template struct {
	Prompt        string `json:"prompt"`         // prefix + body + global suffix
	Negative      string `json:"negative"`       // baseline neg + global neg + body neg
	BaselineID    string `json:"baseline_id"`    // echoes the input for audit log
	AssetType     string `json:"asset_type"`     // echoes the input
	GeneratedAtMs int64  `json:"generated_at_ms"`
}

// Separator is the delimiter used between body fragments. v4
// used ", "; we keep that as the default.
const Separator = ", "

// ConcatenateSeparator is exported so tests can verify the
// constant value; the runtime just uses the unexported
// Separator.
var ConcatenateSeparator = Separator

// Build assembles the prompt template for the given (baseline,
// asset) cell. It returns ErrNotFound if the baseline id is
// unknown, or an error if the asset type is unknown.
func Build(baselineID string, asset AssetType, body AssetBody) (Template, error) {
	bl, err := Default.Get(baselineID)
	if err != nil {
		return Template{}, err
	}
	if !isValidAsset(asset) {
		return Template{}, fmt.Errorf("style: unknown asset type %q", asset)
	}

	parts := []string{bl.Prefix}
	if asset == AssetScene && strings.TrimSpace(bl.SceneSupplement) != "" {
		// Scene assets append the scene-specific supplement
		// so the scene's lighting / material / color logic
		// matches the characters' from the same baseline.
		parts = append(parts, bl.SceneSupplement)
	}
	if body.Subject != "" {
		parts = append(parts, body.Subject)
	}
	if body.Desc != "" {
		parts = append(parts, body.Desc)
	}
	for k, v := range body.Extras {
		if v == "" {
			continue
		}
		parts = append(parts, fmt.Sprintf("%s: %s", k, v))
	}
	parts = append(parts, GlobalSuffix)

	prompt := strings.Join(parts, Separator)

	// Negative prompt: baseline-specific + global + per-asset
	// (per-asset wins, separated by "; " for visual clarity
	// in the model UI).
	negParts := []string{}
	if bl.NegativePrompt != "" {
		negParts = append(negParts, bl.NegativePrompt)
	}
	negParts = append(negParts, GlobalNegative)
	if body.Negative != "" {
		negParts = append(negParts, body.Negative)
	}
	negative := strings.Join(negParts, "; ")

	return Template{
		Prompt:        prompt,
		Negative:      negative,
		BaselineID:    bl.ID,
		AssetType:     string(asset),
		GeneratedAtMs: time.Now().UnixMilli(),
	}, nil
}

func isValidAsset(a AssetType) bool {
	for _, t := range AllAssetTypes {
		if t == a {
			return true
		}
	}
	return false
}
