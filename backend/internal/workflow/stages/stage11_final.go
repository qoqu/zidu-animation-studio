package stages

import (
	"context"
	"fmt"
	"strings"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 11: Final Output
// Collects all artifacts from upstream stages, generates a manifest,
// and marks the episode as ready for delivery.

type stage11Final struct{}

func (s *stage11Final) ID() workflow.StageID      { return workflow.Stage11Final }
func (s *stage11Final) DisplayName() string       { return "终稿输出" }
func (s *stage11Final) Description() string       { return "Final render with cover + metadata manifest" }
func (s *stage11Final) EstimateCost(input workflow.StageInput) (float64, error) {
	return 0, nil
}
func (s *stage11Final) EstimatedDuration(input workflow.StageInput) (int64, error) {
	return 5, nil
}

func (s *stage11Final) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	stage9, ok9 := input.Upstream[workflow.Stage9Concat]
	stage10, ok10 := input.Upstream[workflow.Stage10Burn]
	stage8, ok8 := input.Upstream[workflow.Stage8Subtitles]
	stage5, ok5 := input.Upstream[workflow.Stage5Image]
	stage6, ok6 := input.Upstream[workflow.Stage6Video]

	if !ok10 || !stage10.Success {
		return workflow.StageOutput{Success: false, Data: map[string]interface{}{"error": "stage_10 output missing"}}, workflow.ErrInvalidInput
	}

	burnedResults := extractSegmentsAsMapSlice(stage10.Data["results"])
	if len(burnedResults) == 0 {
		return workflow.StageOutput{Success: false, Data: map[string]interface{}{"error": "no final videos"}}, nil
	}

	// Collect artifact counts
	imageCount := 0
	if ok5 {
		imageCount = int(toFloat64(stage5.Data["total"]))
	}
	videoCount := 0
	if ok6 {
		videoCount = int(toFloat64(stage6.Data["total"]))
	}
	subCount := 0
	if ok8 {
		subs := extractSegmentsAsMapSlice(stage8.Data["subtitles"])
		subCount = len(subs)
	}
	masterCount := 0
	if ok9 {
		masters := extractSegmentsAsMapSlice(stage9.Data["masters"])
		masterCount = len(masters)
	}

	// Build final deliverables list
	deliverables := make([]map[string]interface{}, 0)
	for _, r := range burnedResults {
		ep := int(toFloat64(r["episode"]))
		path, _ := r["output_path"].(string)
		deliverables = append(deliverables, map[string]interface{}{
			"episode":    ep,
			"type":       "final_video",
			"path":       path,
			"format":     "mp4",
			"has_subtitle": r["has_subtitle"],
			"duration":   toFloat64(r["duration_seconds"]),
		})
	}

	// Build manifest
	manifest := map[string]interface{}{
		"project_id":       input.PID,
		"total_episodes":   len(deliverables),
		"total_images":     imageCount,
		"total_videos":     videoCount,
		"total_subtitles":  subCount,
		"total_masters":    masterCount,
		"deliverables":     deliverables,
		"pipeline_version": "v5.0.0-dev",
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"manifest":      manifest,
			"deliverables":  deliverables,
			"total_episodes": len(deliverables),
			"total_artifacts": imageCount + videoCount + subCount + masterCount + len(deliverables),
		},
	}, nil
}

func (s *stage11Final) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	deliverables := extractSegmentsAsMapSlice(output.Data["deliverables"])
	totalArtifacts := toFloat64(output.Data["total_artifacts"])

	checks := []workflow.GateCheck{
		{Name: "has_deliverables", Weight: 40, Passed: len(deliverables) > 0,
			Message: fmt.Sprintf("%d deliverables", len(deliverables))},
		{Name: "has_artifacts", Weight: 30, Passed: totalArtifacts > 0,
			Message: fmt.Sprintf("%d total artifacts", int(totalArtifacts))},
		{Name: "manifest_built", Weight: 30, Passed: output.Data["manifest"] != nil,
			Message: "manifest present"},
	}

	score := 0
	for _, c := range checks {
		if c.Passed {
			score += c.Weight
		}
	}
	pass := len(deliverables) > 0
	return workflow.GateResult{Pass: pass, Score: float64(score), Details: checks}, nil
}

var _ = strings.TrimSpace

func NewStage11Final() workflow.Stage {
	return &stage11Final{}
}
