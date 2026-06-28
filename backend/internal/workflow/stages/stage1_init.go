package stages

import (
	"context"
	"fmt"
	"time"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 1: project init. Reads Stage 0.5's episode plans and
// produces a project_spec.json that budgets the rest of the
// pipeline. The spec is what Stage 2 (asset manifest) reads
// to know how many characters / scenes / props to plan for.
//
// B1 budgets per-episode cost at 6 RMB (image x12 + video x12
// at typical DashScope prices) and per-project cost at
// total_episodes * 6. Risk levels are based on episode_count
// (more episodes = more risk of drift). B2 will replace the
// numbers with a real LLM-driven assessment.
type stage1Init struct{}

func NewStage1Init() workflow.Stage { return &stage1Init{} }

func (s *stage1Init) ID() workflow.StageID { return workflow.Stage1Init }
func (s *stage1Init) DisplayName() string { return "项目初始化" }
func (s *stage1Init) Description() string {
	return "Builds project_spec.json: budget, model choices, risk. B1 uses flat RMB-per-episode; B2 will use LLM to estimate per-shot costs."
}

const (
	perEpisodeCostRMB  = 6.0
	scriptCharsPerShot = 70
)

func (s *stage1Init) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	prev, ok := input.Upstream[workflow.Stage05Episode]
	if !ok || !prev.Success {
		return workflow.StageOutput{}, fmt.Errorf("%w: Stage 0.5 output missing", workflow.ErrInvalidInput)
	}
	plansRaw, _ := prev.Data["episode_plans"].([]interface{})
	plans := make([]map[string]interface{}, 0, len(plansRaw))
	for _, p := range plansRaw {
		if pm, ok := p.(map[string]interface{}); ok {
			plans = append(plans, pm)
		}
	}

	totalEpisodes := len(plans)
	budgetRMB := float64(totalEpisodes) * perEpisodeCostRMB
	shotCount := totalEpisodes * 12

	risk := "low"
	if totalEpisodes > 30 {
		risk = "medium"
	}
	if totalEpisodes > 80 {
		risk = "high"
	}

	spec := map[string]interface{}{
		"project_id":       input.PID,
		"total_episodes":   totalEpisodes,
		"budget_rmb":       budgetRMB,
		"shot_count":       shotCount,
		"script_chars_per_shot": scriptCharsPerShot,
		"model_choices": map[string]string{
			"image": "image:dashscope:qwen-image-plus",
			"video": "video:dashscope:wan2.2-i2v-flash",
			"llm":   "llm:mock:mock-chat",
		},
		"risk_level": risk,
		"created_at": time.Now().UTC().Format(time.RFC3339),
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"project_spec": spec,
		},
	}, nil
}

func (s *stage1Init) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	checks := []workflow.GateCheck{
		{Name: "spec_present", Weight: 30, Passed: false, Message: "no project_spec"},
		{Name: "episodes_known", Weight: 30, Passed: false, Message: "total_episodes == 0"},
		{Name: "budget_positive", Weight: 20, Passed: false, Message: "budget_rmb == 0"},
		{Name: "risk_assessed", Weight: 20, Passed: false, Message: "risk_level empty"},
	}
	spec, _ := output.Data["project_spec"].(map[string]interface{})
	checks[0].Passed = spec != nil
	if checks[0].Passed {
		checks[0].Message = "project_spec present"
	}
	if spec != nil {
		if eps, ok := spec["total_episodes"].(int); ok && eps > 0 {
			checks[1].Passed = true
			checks[1].Message = fmt.Sprintf("%d episodes", eps)
		}
		// JSON unmarshals numbers into float64; accept both.
		if eps, ok := spec["total_episodes"].(float64); ok && int(eps) > 0 {
			checks[1].Passed = true
			checks[1].Message = fmt.Sprintf("%d episodes", int(eps))
		}
		if b, ok := spec["budget_rmb"].(float64); ok && b > 0 {
			checks[2].Passed = true
			checks[2].Message = fmt.Sprintf("¥%.2f budget", b)
		}
		// in-process Execute builds budget as float64; after
		// JSON round-trip it stays float64. Some legacy code
		// might keep it as int - accept both.
		if b, ok := spec["budget_rmb"].(int); ok && b > 0 {
			checks[2].Passed = true
			checks[2].Message = fmt.Sprintf("¥%.2f budget", float64(b))
		}
		if r, ok := spec["risk_level"].(string); ok && r != "" {
			checks[3].Passed = true
			checks[3].Message = fmt.Sprintf("risk = %s", r)
		}
	}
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

func (s *stage1Init) EstimateCost(input workflow.StageInput) (float64, error) { return 0, nil }
func (s *stage1Init) EstimatedDuration(input workflow.StageInput) (int64, error) {
	return 20 * time.Millisecond.Nanoseconds() / int64(time.Millisecond), nil
}
