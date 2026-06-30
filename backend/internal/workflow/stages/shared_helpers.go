package stages

// Shared helpers used by Stage 3a/3b/3c and Stage 4.

import (
	"fmt"
	"strings"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// getAssetManifest pulls the asset_manifest from the Stage 2
// upstream output. It handles both the in-process type
// (map[string]interface{}) and any post-JSON-round-trip
// shape. Returns the inner manifest map or an error.
func getAssetManifest(input workflow.StageInput) (map[string]interface{}, error) {
	stage2, ok := input.Upstream[workflow.Stage2Assets]
	if !ok || !stage2.Success {
		return nil, fmt.Errorf("%w: Stage 2 output missing", workflow.ErrInvalidInput)
	}
	manifest, ok := stage2.Data["asset_manifest"].(map[string]interface{})
	if !ok {
		return nil, fmt.Errorf("%w: asset_manifest not found in Stage 2 output", workflow.ErrInvalidInput)
	}
	return manifest, nil
}

// gatePromptOutput is the shared gate for Stage 3a/3b (any
// stage that requires ≥1 non-empty prompt). Stage 3c uses
// a relaxed gate because zero props is valid.
func gatePromptOutput(output workflow.StageOutput) (workflow.GateResult, error) {
	prompts := extractSegmentsAsMapSlice(output.Data["prompts"])
	checks := []workflow.GateCheck{
		{Name: "has_prompts", Weight: 30, Passed: false, Message: "no prompts produced"},
		{Name: "prompt_non_empty", Weight: 25, Passed: false, Message: "some prompts are empty"},
		{Name: "has_negative", Weight: 20, Passed: false, Message: "some negatives are empty"},
		{Name: "has_baseline", Weight: 15, Passed: false, Message: "baseline_id missing"},
		{Name: "asset_ids", Weight: 10, Passed: false, Message: "asset_id missing on some"},
	}
	checks[0].Passed = len(prompts) > 0
	if checks[0].Passed {
		checks[0].Message = fmt.Sprintf("%d prompts", len(prompts))
	}
	allNonEmpty := true
	allNeg := true
	allID := true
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
		checks[3].Passed = true
		checks[3].Message = b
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

// getEpisodePlans pulls episode_plans from Stage 0.5 upstream.
func getEpisodePlans(input workflow.StageInput) ([]map[string]interface{}, error) {
	stage05, ok := input.Upstream[workflow.Stage05Episode]
	if !ok || !stage05.Success {
		return nil, fmt.Errorf("%w: Stage 0.5 output missing", workflow.ErrInvalidInput)
	}
	plans := extractSegmentsAsMapSlice(stage05.Data["episode_plans"])
	if len(plans) == 0 {
		return nil, fmt.Errorf("%w: no episode_plans in Stage 0.5 output", workflow.ErrInvalidInput)
	}
	return plans, nil
}

// getStage3Prompts pulls the compiled prompts from a Stage 3
// sub-stage (3a/3b/3c) upstream output.
func getStage3Prompts(input workflow.StageInput, stageID workflow.StageID) ([]map[string]interface{}, error) {
	up, ok := input.Upstream[stageID]
	if !ok || !up.Success {
		return nil, fmt.Errorf("%w: %s output missing", workflow.ErrInvalidInput, stageID)
	}
	prompts := extractSegmentsAsMapSlice(up.Data["prompts"])
	return prompts, nil
}

// toFloat64 converts a numeric value from StageOutput.Data to
// float64. Go's type system means an `int` stored in a
// map[string]interface{} stays an `int`, not a `float64` —
// so `.(float64)` assertions silently fail on `len()` results.
// This helper handles int / int64 / float64 / uint in one call.
func toFloat64(v interface{}) float64 {
	switch n := v.(type) {
	case float64:
		return n
	case float32:
		return float64(n)
	case int:
		return float64(n)
	case int64:
		return float64(n)
	case int32:
		return float64(n)
	case uint:
		return float64(n)
	case uint64:
		return float64(n)
	}
	return 0
}
