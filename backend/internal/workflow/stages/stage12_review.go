package stages

import (
	"context"
	"fmt"
	"strings"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 12: Data Review
// Collects pipeline metrics for post-release analysis.
// In production, this would ingest market feedback (views, retention,
// comments) and feed insights back to Stage 0 for next episode.
// In dev mode, it summarizes pipeline run statistics.

type stage12Review struct{}

func (s *stage12Review) ID() workflow.StageID      { return workflow.Stage12Review }
func (s *stage12Review) DisplayName() string       { return "数据复盘" }
func (s *stage12Review) Description() string       { return "Pipeline metrics + market feedback → Stage 0 loop" }
func (s *stage12Review) EstimateCost(input workflow.StageInput) (float64, error) {
	return 0, nil
}
func (s *stage12Review) EstimatedDuration(input workflow.StageInput) (int64, error) {
	return 2, nil
}

func (s *stage12Review) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	stage11, ok := input.Upstream[workflow.Stage11Final]
	if !ok || !stage11.Success {
		return workflow.StageOutput{Success: false, Data: map[string]interface{}{"error": "stage_11 output missing"}}, workflow.ErrInvalidInput
	}

	manifest, _ := stage11.Data["manifest"].(map[string]interface{})
	if manifest == nil {
		manifest = map[string]interface{}{}
	}

	// Collect pipeline metrics from all upstream
	var metrics = map[string]interface{}{
		"total_episodes":  toFloat64(stage11.Data["total_episodes"]),
		"total_artifacts": toFloat64(stage11.Data["total_artifacts"]),
	}

	// Gather cost from each stage
	totalCost := 0.0
	for _, stageID := range []workflow.StageID{
		workflow.Stage0Script, workflow.Stage05Episode,
		workflow.Stage2Assets, workflow.Stage3aCharacter, workflow.Stage3bScene,
		workflow.Stage3cProp, workflow.Stage4Storyboard,
		workflow.Stage5Image, workflow.Stage6Video,
	} {
		if up, ok := input.Upstream[stageID]; ok {
			totalCost += toFloat64(up.Data["total_cost_rmb"])
		}
	}
	metrics["total_cost_rmb"] = totalCost

	// Build review report
	issues := []string{}
	recommendations := []string{}

	// Check completion rate
	epCount := toFloat64(stage11.Data["total_episodes"])
	if epCount == 0 {
		issues = append(issues, "no episodes produced")
	} else if epCount < 4 {
		recommendations = append(recommendations, fmt.Sprintf("only %d episodes, consider expanding", int(epCount)))
	}

	// Check artifact count
	artifactCount := toFloat64(stage11.Data["total_artifacts"])
	if artifactCount < 10 {
		issues = append(issues, fmt.Sprintf("low artifact count: %d", int(artifactCount)))
	}

	if totalCost > 100 {
		recommendations = append(recommendations, fmt.Sprintf("cost ¥%.2f exceeds ¥100 budget threshold", totalCost))
	}

	// Market feedback placeholder (in production: fetch from analytics)
	marketFeedback := map[string]interface{}{
		"status": "pending_release",
		"views":  0,
		"likes":  0,
		"comments": []string{},
	}

	report := map[string]interface{}{
		"pipeline_metrics":  metrics,
		"market_feedback":   marketFeedback,
		"issues":            strings.Join(issues, "; "),
		"recommendations":   strings.Join(recommendations, "; "),
		"stage0_feedback":   "placeholder: feed insights to Stage 0 for next iteration",
		"manifest_snapshot": manifest,
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"report":          report,
			"total_cost":      totalCost,
			"issues":          strings.Join(issues, "; "),
			"recommendations": strings.Join(recommendations, "; "),
			"feedback_status": "pending_release",
		},
	}, nil
}

func (s *stage12Review) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	report, _ := output.Data["report"].(map[string]interface{})
	totalCost := toFloat64(output.Data["total_cost"])
	issues, _ := output.Data["issues"].(string)

	checks := []workflow.GateCheck{
		{Name: "report_generated", Weight: 40, Passed: report != nil,
			Message: "review report present"},
		{Name: "cost_within_budget", Weight: 30, Passed: totalCost <= 100,
			Message: fmt.Sprintf("¥%.2f / ¥100 budget", totalCost)},
		{Name: "no_critical_issues", Weight: 30, Passed: issues == "",
			Message: fmt.Sprintf("issues: %s", issues)},
	}

	score := 0
	for _, c := range checks {
		if c.Passed {
			score += c.Weight
		}
	}
	// Stage 12 always passes — it's informational, not blocking
	return workflow.GateResult{Pass: true, Score: float64(score), Details: checks}, nil
}

var _ = strings.TrimSpace

func NewStage12Review() workflow.Stage {
	return &stage12Review{}
}
