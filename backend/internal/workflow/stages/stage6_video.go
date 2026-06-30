package stages

import (
	"context"
	"fmt"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/provider"
	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 6: per-shot video generation.
//
// Reads storyboard panels from Stage 4 and generated images
// from Stage 5. For each panel that has a succeeded image,
// constructs a video generation request (i2v if image exists,
// t2v fallback if not) and calls the video provider.
//
// Like Stage 5, this stage calls provider.Generate() directly.
// The wan2.x video models are async (submit + poll), so each
// call may take 30-90 seconds. The stage processes panels
// sequentially to avoid rate limits.
//
// Model resolution: stage_defaults.go's "stage5b-i2v" key
// (wan2.2-i2v-flash by default). Override per-project via
// project.default_model_keys["video"].
//
// Output shape:
//
//	{
//	  "videos": [
//	    {
//	      "shot_id": "EP01_SH01",
//	      "episode": 1,
//	      "url": "https://...",
//	      "image_url": "https://...",  // source image
//	      "model": "wan2.2-i2v-flash",
//	      "cost_rmb": 0.50,
//	      "duration_ms": 45000,
//	      "duration_seconds": 3,
//	      "status": "succeeded",
//	      "error": ""
//	    }
//	  ],
//	  "total": 35,
//	  "succeeded": 33,
//	  "failed": 2,
//	  "total_cost_rmb": 16.50,
//	  "mode": "i2v"
//	}
type stage6Video struct{}

func NewStage6Video() workflow.Stage { return &stage6Video{} }

func (s *stage6Video) ID() workflow.StageID  { return workflow.Stage6Video }
func (s *stage6Video) DisplayName() string  { return "镜头视频生成" }
func (s *stage6Video) Description() string {
	return "Generates per-shot videos via i2v (or t2v fallback) provider. Uses Stage 5 images as reference."
}

func (s *stage6Video) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	// Get Stage 4 panels
	stage4, ok := input.Upstream[workflow.Stage4Storyboard]
	if !ok || !stage4.Success {
		return workflow.StageOutput{}, fmt.Errorf("%w: Stage 4 output missing", workflow.ErrInvalidInput)
	}
	panels := extractSegmentsAsMapSlice(stage4.Data["panels"])
	if len(panels) == 0 {
		return workflow.StageOutput{}, fmt.Errorf("%w: no panels in Stage 4 output", workflow.ErrInvalidInput)
	}

	// Get Stage 5 images (optional — may have partial failures)
	stage5, hasStage5 := input.Upstream[workflow.Stage5Image]
	var images []map[string]interface{}
	imageByShot := map[string]string{} // shot_id -> url
	if hasStage5 && stage5.Success {
		images = extractSegmentsAsMapSlice(stage5.Data["images"])
		for _, img := range images {
			shotID, _ := img["shot_id"].(string)
			status, _ := img["status"].(string)
			url, _ := img["url"].(string)
			if shotID != "" && status == "succeeded" && url != "" {
				imageByShot[shotID] = url
			}
		}
	}

	// Resolve model key
	modelKey := resolveVideoModelKey(input)
	if modelKey == "" {
		return workflow.StageOutput{}, fmt.Errorf("%w: no video provider available (set project.default_model_keys[\"video\"] or register a video provider)", workflow.ErrInvalidInput)
	}

	reg := provider.Default()
	p, err := reg.Get(modelKey)
	if err != nil {
		return workflow.StageOutput{}, fmt.Errorf("%w: provider %s not registered: %v", workflow.ErrInvalidInput, modelKey, err)
	}

	// Determine mode: i2v if we have images, t2v fallback
	mode := "t2v"
	if len(imageByShot) > 0 {
		mode = "i2v"
	}

	// Generate videos for each panel
	videos := make([]map[string]interface{}, 0, len(panels))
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
		dialogue, _ := panel["dialogue"].(string)

		// Get panel duration (default 3s)
		duration := 3
		switch d := panel["duration"].(type) {
		case int:
			duration = d
		case float64:
			duration = int(d)
		}

		// Build prompt: action + dialogue for context
		promptParts := []string{}
		if action != "" {
			promptParts = append(promptParts, action)
		}
		if strings.TrimSpace(dialogue) != "" {
			promptParts = append(promptParts, "台词："+dialogue)
		}
		if len(promptParts) == 0 {
			promptParts = append(promptParts, "a cinematic shot")
		}
		videoPrompt := strings.Join(promptParts, "\n")

		// Build generation request
		genReq := provider.GenerationRequest{
			Prompt:          videoPrompt,
			DurationSeconds: duration,
			Resolution:      "720P",
		}

		// Use i2v if we have an image for this shot
		imageURL := ""
		if imgURL, ok := imageByShot[shotID]; ok {
			imageURL = imgURL
			genReq.ReferenceImages = []string{imgURL}
		}

		// Call provider
		start := time.Now()
		resp, err := p.Generate(ctx, genReq)
		dur := time.Since(start)

		vid := map[string]interface{}{
			"shot_id":          shotID,
			"episode":          int(epNum),
			"model":            modelKey,
			"duration_ms":      dur.Milliseconds(),
			"duration_seconds": duration,
			"image_url":        imageURL,
			"prompt":           videoPrompt,
		}

		if err != nil {
			failed++
			vid["status"] = "failed"
			vid["error"] = err.Error()
			vid["url"] = ""
			vid["cost_rmb"] = 0.0
		} else {
			succeeded++
			totalCost += resp.CostRMB
			vid["status"] = "succeeded"
			vid["error"] = ""
			vid["cost_rmb"] = resp.CostRMB
			if len(resp.Outputs) > 0 {
				vid["url"] = resp.Outputs[0].URL
			} else {
				vid["url"] = ""
			}
		}

		videos = append(videos, vid)
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"videos":         videos,
			"total":          len(videos),
			"succeeded":      succeeded,
			"failed":         failed,
			"total_cost_rmb": totalCost,
			"model":          modelKey,
			"mode":           mode,
		},
	}, nil
}

func (s *stage6Video) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	total := toFloat64(output.Data["total"])
	succeeded := toFloat64(output.Data["succeeded"])
	failed := toFloat64(output.Data["failed"])
	cost := toFloat64(output.Data["total_cost_rmb"])

	checks := []workflow.GateCheck{
		{Name: "has_videos", Weight: 30, Passed: total > 0, Message: fmt.Sprintf("%d total", int(total))},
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
	score := 0
	for _, c := range checks {
		if c.Passed {
			score += c.Weight
		}
	}
	pass := successRatio >= 0.8
	return workflow.GateResult{Pass: pass, Score: float64(score), Details: checks}, nil
}

func (s *stage6Video) EstimateCost(input workflow.StageInput) (float64, error) {
	stage4, ok := input.Upstream[workflow.Stage4Storyboard]
	if !ok {
		return 0, nil
	}
	panels := extractSegmentsAsMapSlice(stage4.Data["panels"])
	// wan2.2-i2v-flash ≈ ¥0.50/5s, average 3s → ¥0.30/video
	return float64(len(panels)) * 0.30, nil
}

func (s *stage6Video) EstimatedDuration(input workflow.StageInput) (int64, error) {
	stage4, ok := input.Upstream[workflow.Stage4Storyboard]
	if !ok {
		return 0, nil
	}
	panels := extractSegmentsAsMapSlice(stage4.Data["panels"])
	// ~60s per video (async submit + poll), sequential
	return int64(len(panels)) * 60000, nil
}

// resolveVideoModelKey walks the resolver chain for the video
// capability.
func resolveVideoModelKey(input workflow.StageInput) string {
	// Check params first
	if mk, ok := input.Params["model_key"].(string); ok && mk != "" {
		if _, err := provider.Default().Get(mk); err == nil {
			return mk
		}
	}

	// Stage default: prefer i2v
	if v, ok := provider.StageDefault("stage5b-i2v"); ok {
		if _, err := provider.Default().Get(v); err == nil {
			return v
		}
	}
	// Fallback: t2v
	if v, ok := provider.StageDefault("stage5a-t2v"); ok {
		if _, err := provider.Default().Get(v); err == nil {
			return v
		}
	}

	// Registry scan: first video provider
	for _, p := range provider.Default().ByType(provider.TypeVideo) {
		return p.Name()
	}

	return ""
}
