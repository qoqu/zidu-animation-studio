package stages

import (
	"context"
	"fmt"
	"time"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stages 9-12: post-generation pipeline stages.
// These are skeleton implementations that return structured
// "not yet implemented" outputs. They are registered so the
// /workflow/stages endpoint lists all 16 stages and the
// workflow state UI can show the full pipeline.
//
// Stage 7 (QA) and Stage 8 (Subtitles) have real implementations
// in stage7_qa.go and stage8_subtitles.go.
// Stage 5 (Image) and Stage 6 (Video) have real implementations
// in stage5_image.go and stage6_video.go.
//
// Stage 9/10/11/12 have real implementations in stage9_concat.go,
// stage10_burn.go, stage11_final.go, stage12_review.go.
// Only the stagePlaceholder type and its methods remain here
// for potential future use.

type stagePlaceholder struct {
	id          workflow.StageID
	displayName string
	desc        string
}

func (s *stagePlaceholder) ID() workflow.StageID  { return s.id }
func (s *stagePlaceholder) DisplayName() string  { return s.displayName }
func (s *stagePlaceholder) Description() string  { return s.desc }

func (s *stagePlaceholder) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"status":  "placeholder",
			"message": fmt.Sprintf("%s is a skeleton stage; implementation pending B2 sub-phase", s.id),
		},
	}, nil
}

func (s *stagePlaceholder) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	return workflow.GateResult{
		Pass:  true,
		Score: 100,
		Details: []workflow.GateCheck{
			{Name: "placeholder", Passed: true, Message: "skeleton stage, always passes", Weight: 100},
		},
	}, nil
}

func (s *stagePlaceholder) EstimateCost(input workflow.StageInput) (float64, error) { return 0, nil }
func (s *stagePlaceholder) EstimatedDuration(input workflow.StageInput) (int64, error) {
	return 0, nil
}

// Stage 5-12 all have real implementations now:
// stage5_image.go, stage6_video.go, stage7_qa.go, stage8_subtitles.go,
// stage9_concat.go, stage10_burn.go, stage11_final.go, stage12_review.go.
// The stagePlaceholder type is kept for reference but no longer used.

// --- placeholder constructors removed; stages 9-12 now have real implementations ---

// ensure time import is used (placeholder for future implementations)
var _ = time.Now
