package stages

import (
	"context"
	"fmt"
	"time"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stages 5-12: post-generation pipeline stages.
// These are skeleton implementations that return structured
// "not yet implemented" outputs. They are registered so the
// /workflow/stages endpoint lists all 16 stages and the
// workflow state UI can show the full pipeline.
//
// Each will be replaced by a real implementation in a future
// B2 sub-phase:
//   - Stage 5: image generation (delegates to per-node P0-AI)
//   - Stage 6: video generation (delegates to per-node P0-AI)
//   - Stage 7: QA (visual consistency / audio sync checks)
//   - Stage 8: subtitles (LLM-generated SRT from storyboard dialogue)
//   - Stage 9: video concatenation (ffmpeg concat)
//   - Stage 10: subtitle burn-in (ffmpeg subtitles filter)
//   - Stage 11: final render (cover + metadata)
//   - Stage 12: data review (market feedback → Stage 0)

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

func NewStage5Image() workflow.Stage {
	return &stagePlaceholder{id: workflow.Stage5Image, displayName: "镜头图生成", desc: "Generates per-shot images via canvas P0-AI flow. Skeleton pending."}
}
func NewStage6Video() workflow.Stage {
	return &stagePlaceholder{id: workflow.Stage6Video, displayName: "镜头视频生成", desc: "Generates per-shot videos via canvas P0-AI flow. Skeleton pending."}
}
func NewStage7QA() workflow.Stage {
	return &stagePlaceholder{id: workflow.Stage7QA, displayName: "QA 质检", desc: "Visual consistency / audio sync checks. Skeleton pending."}
}
func NewStage8Subtitles() workflow.Stage {
	return &stagePlaceholder{id: workflow.Stage8Subtitles, displayName: "字幕生成", desc: "LLM-generated SRT from storyboard dialogue. Skeleton pending."}
}
func NewStage9Concat() workflow.Stage {
	return &stagePlaceholder{id: workflow.Stage9Concat, displayName: "视频拼接", desc: "Concatenates per-shot videos into episode master. Skeleton pending."}
}
func NewStage10Burn() workflow.Stage {
	return &stagePlaceholder{id: workflow.Stage10Burn, displayName: "字幕烧入", desc: "Burns subtitles into master video. Skeleton pending."}
}
func NewStage11Final() workflow.Stage {
	return &stagePlaceholder{id: workflow.Stage11Final, displayName: "终稿输出", desc: "Final render with cover + metadata. Skeleton pending."}
}
func NewStage12Review() workflow.Stage {
	return &stagePlaceholder{id: workflow.Stage12Review, displayName: "数据复盘", desc: "Market feedback → Stage 0 loop. Skeleton pending."}
}

// ensure time import is used (placeholder for future implementations)
var _ = time.Now
