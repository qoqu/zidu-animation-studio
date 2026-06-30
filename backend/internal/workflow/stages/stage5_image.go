package stages

import (
	"context"
	"fmt"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/provider"
	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 5: per-shot image generation.
//
// Reads storyboard panels from Stage 4 and compiled prompts
// from Stage 3a/3b/3c. For each panel, constructs an image
// generation request that combines:
//   - The scene prompt (from Stage 3b, matched by scene_hint)
//   - The character prompt (from Stage 3a, for characters_present)
//   - The panel action description (from Stage 4)
//
// The stage calls provider.Generate() directly — it does NOT
// go through the canvas P0-AI HTTP endpoint. This is the
// workflow's batch generation path; the canvas P0-AI is the
// interactive single-node path. Both paths use the same
// provider abstraction.
//
// Model resolution: the stage uses stage_defaults.go's
// "stage4-image" key (qwen-image-plus by default). Override
// per-project via project.default_model_keys["image"].
//
// Output shape:
//
//	{
//	  "images": [
//	    {
//	      "shot_id": "EP01_SH01",
//	      "episode": 1,
//	      "url": "https://... or /storage/...",
//	      "asset_id": "gen_abc123",
//	      "model": "qwen-image-plus",
//	      "cost_rmb": 0.20,
//	      "duration_ms": 12000,
//	      "status": "succeeded",
//	      "error": ""
//	    }
//	  ],
//	  "total": 35,
//	  "succeeded": 33,
//	  "failed": 2,
//	  "total_cost_rmb": 6.60
//	}
//
// Error handling: a single panel failure does NOT fail the
// stage. The stage collects all results and reports success/
// failure per panel. The gate checks the success ratio.
type stage5Image struct{}

func NewStage5Image() workflow.Stage { return &stage5Image{} }

func (s *stage5Image) ID() workflow.StageID  { return workflow.Stage5Image }
func (s *stage5Image) DisplayName() string  { return "镜头图生成" }
func (s *stage5Image) Description() string {
	return "Generates per-shot images by calling image provider with compiled prompts. Batch path — does not go through canvas P0-AI."
}

func (s *stage5Image) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	// Get Stage 4 panels
	stage4, ok := input.Upstream[workflow.Stage4Storyboard]
	if !ok || !stage4.Success {
		return workflow.StageOutput{}, fmt.Errorf("%w: Stage 4 output missing", workflow.ErrInvalidInput)
	}
	panels := extractSegmentsAsMapSlice(stage4.Data["panels"])
	if len(panels) == 0 {
		return workflow.StageOutput{}, fmt.Errorf("%w: no panels in Stage 4 output", workflow.ErrInvalidInput)
	}

	// Get Stage 3b scene prompts (for scene descriptions)
	scenePrompts, _ := getStage3Prompts(input, workflow.Stage3bScene)
	sceneByName := map[string]string{}
	for _, sp := range scenePrompts {
		name, _ := sp["name"].(string)
		prompt, _ := sp["prompt"].(string)
		if name != "" && prompt != "" {
			sceneByName[name] = prompt
		}
	}

	// Get Stage 3a character prompts (for character descriptions)
	charPrompts, _ := getStage3Prompts(input, workflow.Stage3aCharacter)
	charByID := map[string]string{}
	for _, cp := range charPrompts {
		assetID, _ := cp["asset_id"].(string)
		name, _ := cp["name"].(string)
		prompt, _ := cp["prompt"].(string)
		if assetID != "" && prompt != "" {
			charByID[assetID] = prompt
		}
		if name != "" && prompt != "" {
			charByID[name] = prompt
		}
	}

	// Resolve model key
	modelKey := resolveImageModelKey(input)
	if modelKey == "" {
		return workflow.StageOutput{}, fmt.Errorf("%w: no image provider available (set project.default_model_keys[\"image\"] or register an image provider)", workflow.ErrInvalidInput)
	}

	reg := provider.Default()
	p, err := reg.Get(modelKey)
	if err != nil {
		return workflow.StageOutput{}, fmt.Errorf("%w: provider %s not registered: %v", workflow.ErrInvalidInput, modelKey, err)
	}

	// Generate images for each panel
	images := make([]map[string]interface{}, 0, len(panels))
	totalCost := 0.0
	succeeded := 0
	failed := 0

	for _, panel := range panels {
		shotID, _ := panel["shot_id"].(string)
		epNum, _ := panel["episode"].(float64)
		if epNum == 0 {
			epNum = 1
		}
		action, _ := panel["action"].(string)
		sceneHint, _ := panel["scene_hint"].(string)

		// Build composite prompt
		promptParts := []string{}

		// Add scene context
		scenePrompt := matchScenePrompt(sceneHint, sceneByName)
		if scenePrompt != "" {
			promptParts = append(promptParts, scenePrompt)
		}

		// Add character context
		charIDs := extractCharactersPresent(panel)
		for _, cid := range charIDs {
			if cp, ok := charByID[cid]; ok {
				promptParts = append(promptParts, cp)
			}
		}

		// Add panel action
		if action != "" {
			promptParts = append(promptParts, action)
		}

		// Fallback: if no prompt parts, use action alone
		if len(promptParts) == 0 {
			promptParts = append(promptParts, "a scene from a story")
		}

		fullPrompt := strings.Join(promptParts, "\n\n")

		// Call provider
		start := time.Now()
		resp, err := p.Generate(ctx, provider.GenerationRequest{
			Prompt: fullPrompt,
			Size:   "1280x720",
			Count:  1,
		})
		dur := time.Since(start)

		img := map[string]interface{}{
			"shot_id":     shotID,
			"episode":     int(epNum),
			"model":       modelKey,
			"duration_ms": dur.Milliseconds(),
			"prompt":      fullPrompt,
		}

		if err != nil {
			failed++
			img["status"] = "failed"
			img["error"] = err.Error()
			img["url"] = ""
			img["cost_rmb"] = 0.0
		} else {
			succeeded++
			totalCost += resp.CostRMB
			img["status"] = "succeeded"
			img["error"] = ""
			img["cost_rmb"] = resp.CostRMB
			if len(resp.Outputs) > 0 {
				img["url"] = resp.Outputs[0].URL
			} else {
				img["url"] = ""
			}
		}

		images = append(images, img)
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"images":         images,
			"total":          len(images),
			"succeeded":      succeeded,
			"failed":         failed,
			"total_cost_rmb": totalCost,
			"model":          modelKey,
		},
	}, nil
}

func (s *stage5Image) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	total := toFloat64(output.Data["total"])
	succeeded := toFloat64(output.Data["succeeded"])
	failed := toFloat64(output.Data["failed"])
	cost := toFloat64(output.Data["total_cost_rmb"])

	checks := []workflow.GateCheck{
		{Name: "has_images", Weight: 30, Passed: total > 0, Message: fmt.Sprintf("%d total", int(total))},
	}
	successRatio := 0.0
	if total > 0 {
		successRatio = succeeded / total
	}
	checks = append(checks, workflow.GateCheck{
		Name: "success_ratio", Weight: 40,
		Passed: successRatio >= 0.8,
		Message: fmt.Sprintf("%.0f%% succeeded (%d/%d)", successRatio*100, int(succeeded), int(total)),
	})
	checks = append(checks, workflow.GateCheck{
		Name: "no_failures", Weight: 20,
		Passed: failed == 0,
		Message: fmt.Sprintf("%d failed", int(failed)),
	})
	checks = append(checks, workflow.GateCheck{
		Name: "cost_tracked", Weight: 10,
		Passed: cost >= 0, // mock provider returns 0 cost, which is valid
		Message: fmt.Sprintf("¥%.2f", cost),
	})

	// Gate passes if success_ratio >= 0.8 (the critical check).
	// Other checks are informational; failures only reduce score.
	score := 0
	for _, c := range checks {
		if c.Passed {
			score += c.Weight
		}
	}
	// Gate passes if success ratio is good enough
	pass := successRatio >= 0.8
	return workflow.GateResult{Pass: pass, Score: float64(score), Details: checks}, nil
}

func (s *stage5Image) EstimateCost(input workflow.StageInput) (float64, error) {
	stage4, ok := input.Upstream[workflow.Stage4Storyboard]
	if !ok {
		return 0, nil
	}
	panels := extractSegmentsAsMapSlice(stage4.Data["panels"])
	// qwen-image-plus ≈ ¥0.20/image
	return float64(len(panels)) * 0.20, nil
}

func (s *stage5Image) EstimatedDuration(input workflow.StageInput) (int64, error) {
	stage4, ok := input.Upstream[workflow.Stage4Storyboard]
	if !ok {
		return 0, nil
	}
	panels := extractSegmentsAsMapSlice(stage4.Data["panels"])
	// ~15s per image, sequential
	return int64(len(panels)) * 15000, nil
}

// resolveImageModelKey walks the resolver chain for the image
// capability. It checks params, then stage defaults, then
// registry scan.
func resolveImageModelKey(input workflow.StageInput) string {
	// Check params first
	if mk, ok := input.Params["model_key"].(string); ok && mk != "" {
		if _, err := provider.Default().Get(mk); err == nil {
			return mk
		}
	}

	// Stage default
	if v, ok := provider.StageDefault("stage4-image"); ok {
		if _, err := provider.Default().Get(v); err == nil {
			return v
		}
	}

	// Registry scan: first image provider
	for _, p := range provider.Default().ByType(provider.TypeImage) {
		return p.Name()
	}

	return ""
}

// matchScenePrompt finds the best matching scene prompt for a
// panel's scene_hint using fuzzy matching.
func matchScenePrompt(hint string, scenes map[string]string) string {
	if hint == "" {
		return ""
	}
	// Exact match
	if p, ok := scenes[hint]; ok {
		return p
	}
	// Fuzzy: check if any scene name is contained in hint or vice versa
	for name, p := range scenes {
		if strings.Contains(hint, name) || strings.Contains(name, hint) {
			return p
		}
	}
	return ""
}

// extractCharactersPresent pulls character IDs/names from a panel.
func extractCharactersPresent(panel map[string]interface{}) []string {
	raw, _ := panel["characters_present"].([]interface{})
	out := make([]string, 0, len(raw))
	for _, c := range raw {
		if s, ok := c.(string); ok && s != "" {
			out = append(out, s)
		}
	}
	return out
}
