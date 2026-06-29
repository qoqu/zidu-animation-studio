package stages

import (
	"context"
	"fmt"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/style"
	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 3a: character key-image prompts.
// Reads the asset_manifest from Stage 2, picks the "characters"
// array, and for each character calls style.Build() to compile
// a full prompt using the project's style baseline.
//
// This stage does NOT call any image API — it only produces
// the prompt text that the canvas P0-AI generate flow will
// send to the provider when the user clicks "generate" on a
// character node. This keeps the workflow side cheap (zero
// model budget) and leaves the API choice to the per-node
// configuration the user set up via P1-UX-API.
//
// Output shape:
//
//	{
//	  "prompts": [
//	    {
//	      "asset_id": "C01",
//	      "name": "萧珩",
//	      "asset_type": "character",
//	      "prompt": "<full compiled prompt>",
//	      "negative": "<negative prompt>",
//	      "baseline_id": "xianxia-v1",
//	      "size_hint": "1024*1536"
//	    }
//	  ]
//	}
type stage3aCharacter struct{}

func NewStage3aCharacter() workflow.Stage { return &stage3aCharacter{} }

func (s *stage3aCharacter) ID() workflow.StageID  { return workflow.Stage3aCharacter }
func (s *stage3aCharacter) DisplayName() string  { return "角色母图 prompt" }
func (s *stage3aCharacter) Description() string {
	return "Compiles character key-image prompts from the Stage 2 asset manifest using the project's style baseline. Pure computation — no model calls."
}

func (s *stage3aCharacter) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	manifest, err := getAssetManifest(input)
	if err != nil {
		return workflow.StageOutput{}, err
	}

	baselineID, _ := manifest["baseline_id"].(string)
	if baselineID == "" {
		baselineID = string(style.IDGuofeng2D) // 国产古风二维动画
	}

	characters := extractSegmentsAsMapSlice(manifest["characters"])
	if len(characters) == 0 {
		return workflow.StageOutput{}, fmt.Errorf("%w: no characters in manifest", workflow.ErrInvalidInput)
	}

	prompts := make([]map[string]interface{}, 0, len(characters))
	for _, ch := range characters {
		assetID, _ := ch["asset_id"].(string)
		name, _ := ch["name"].(string)
		desc := buildCharacterDesc(ch)

		body := style.AssetBody{
			Subject: name,
			Desc:    desc,
			Extras: map[string]string{
				"character_reference": "full body, standing pose, front view",
				"scale":               "1:1.5 portrait",
			},
		}

		tmpl, err := style.Build(baselineID, style.AssetCharacter, body)
		if err != nil {
			return workflow.StageOutput{}, fmt.Errorf("style.Build character %s: %w", assetID, err)
		}

		prompts = append(prompts, map[string]interface{}{
			"asset_id":    assetID,
			"name":        name,
			"asset_type":  "character",
			"prompt":      tmpl.Prompt,
			"negative":    tmpl.Negative,
			"baseline_id": tmpl.BaselineID,
			"size_hint":   "1024*1536",
		})
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"prompts":     prompts,
			"count":       len(prompts),
			"baseline_id": baselineID,
		},
	}, nil
}

func (s *stage3aCharacter) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	checks := []workflow.GateCheck{
		{Name: "has_prompts", Weight: 30, Passed: false, Message: "no prompts produced"},
		{Name: "prompt_non_empty", Weight: 25, Passed: false, Message: "some prompts are empty"},
		{Name: "has_negative", Weight: 20, Passed: false, Message: "some negatives are empty"},
		{Name: "has_baseline", Weight: 15, Passed: false, Message: "baseline_id missing"},
		{Name: "asset_ids", Weight: 10, Passed: false, Message: "asset_id missing on some"},
	}
	prompts := extractSegmentsAsMapSlice(output.Data["prompts"])
	checks[0].Passed = len(prompts) > 0
	if checks[0].Passed {
		checks[0].Message = fmt.Sprintf("%d prompts", len(prompts))
	}
	allNonEmpty := true
	allNeg := true
	allID := true
	baseline := ""
	for _, p := range prompts {
		if pt, _ := p["prompt"].(string); strings.TrimSpace(pt) == "" {
			allNonEmpty = false
		}
		if ng, _ := p["negative"].(string); strings.TrimSpace(ng) == "" {
			allNeg = false
		}
		if id, _ := p["asset_id"].(string); id == "" {
			allID = false
		}
	}
	checks[1].Passed = allNonEmpty && len(prompts) > 0
	checks[2].Passed = allNeg && len(prompts) > 0
	if b, ok := output.Data["baseline_id"].(string); ok && b != "" {
		baseline = b
		checks[3].Passed = true
		checks[3].Message = baseline
	}
	checks[4].Passed = allID && len(prompts) > 0

	score := 0
	pass := true
	for _, c := range checks {
		if c.Passed {
			score += c.Weight
		} else {
			pass = false
		}
	}
	return workflow.GateResult{Pass: pass, Score: float64(score), Details: checks}, nil
}

func (s *stage3aCharacter) EstimateCost(input workflow.StageInput) (float64, error) {
	return 0, nil // pure computation
}

func (s *stage3aCharacter) EstimatedDuration(input workflow.StageInput) (int64, error) {
	return 1 * time.Second.Nanoseconds() / int64(time.Nanosecond), nil
}

// buildCharacterDesc composes a single description string from
// the character fields the LLM extracted in Stage 2. The order
// follows v4's character prompt template: costume → accessories
// → visual_anchor → personality → description.
func buildCharacterDesc(ch map[string]interface{}) string {
	parts := []string{}
	for _, key := range []string{"costume", "accessories", "visual_anchor", "personality", "age", "occupation", "description"} {
		if v, ok := ch[key].(string); ok && strings.TrimSpace(v) != "" {
			parts = append(parts, v)
		}
	}
	return strings.Join(parts, ", ")
}
