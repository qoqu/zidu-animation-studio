package stages

import (
	"context"
	"fmt"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/style"
	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 3c: prop key-image prompts.
// Same pattern as 3a/3b. Props get a 4-grid layout hint and
// strict "no humans" negative to ensure clean object shots.
type stage3cProp struct{}

func NewStage3cProp() workflow.Stage { return &stage3cProp{} }

func (s *stage3cProp) ID() workflow.StageID  { return workflow.Stage3cProp }
func (s *stage3cProp) DisplayName() string  { return "道具母图 prompt" }
func (s *stage3cProp) Description() string {
	return "Compiles prop key-image prompts from the Stage 2 asset manifest using the project's style baseline. Pure computation."
}

func (s *stage3cProp) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	manifest, err := getAssetManifest(input)
	if err != nil {
		return workflow.StageOutput{}, err
	}

	baselineID, _ := manifest["baseline_id"].(string)
	if baselineID == "" {
		baselineID = string(style.IDGuofeng2D)
	}

	props := extractSegmentsAsMapSlice(manifest["props"])
	if len(props) == 0 {
		// Props are optional (1-5 cap). Empty is OK.
		return workflow.StageOutput{
			Success: true,
			Data: map[string]interface{}{
				"prompts":     []map[string]interface{}{},
				"count":       0,
				"baseline_id": baselineID,
				"note":        "no props extracted from novel",
			},
		}, nil
	}

	prompts := make([]map[string]interface{}, 0, len(props))
	for _, pr := range props {
		assetID, _ := pr["asset_id"].(string)
		name, _ := pr["name"].(string)
		desc := buildPropDesc(pr)

		body := style.AssetBody{
			Subject: name,
			Desc:    desc,
			Extras: map[string]string{
				"layout":   "4-grid multi-angle view",
				"angle_1":  "front view",
				"angle_2":  "side view",
				"angle_3":  "top view",
				"angle_4":  "detail close-up",
			},
			Negative: "people, person, human, hands, face, character, figure",
		}

		tmpl, err := style.Build(baselineID, style.AssetProp, body)
		if err != nil {
			return workflow.StageOutput{}, fmt.Errorf("style.Build prop %s: %w", assetID, err)
		}

		prompts = append(prompts, map[string]interface{}{
			"asset_id":    assetID,
			"name":        name,
			"asset_type":  "prop",
			"prompt":      tmpl.Prompt,
			"negative":    tmpl.Negative,
			"baseline_id": tmpl.BaselineID,
			"size_hint":   "1024*1024",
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

func (s *stage3cProp) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	// Props can be zero — relax the "has_prompts" check.
	prompts := extractSegmentsAsMapSlice(output.Data["prompts"])
	checks := []workflow.GateCheck{
		{Name: "baseline_set", Weight: 30, Passed: false, Message: "baseline_id missing"},
		{Name: "prompts_valid", Weight: 40, Passed: false, Message: "prompts array missing"},
		{Name: "no_humans_neg", Weight: 30, Passed: false, Message: "negative missing 'people/human'"},
	}
	if b, ok := output.Data["baseline_id"].(string); ok && b != "" {
		checks[0].Passed = true
		checks[0].Message = b
	}
	if prompts != nil {
		checks[1].Passed = true
		checks[1].Message = fmt.Sprintf("%d prop prompts", len(prompts))
	}
	allNegOK := true
	for _, p := range prompts {
		ng, _ := p["negative"].(string)
		if !strings.Contains(strings.ToLower(ng), "people") && !strings.Contains(strings.ToLower(ng), "human") {
			allNegOK = false
		}
	}
	if allNegOK && len(prompts) > 0 {
		checks[2].Passed = true
		checks[2].Message = "all negatives have no-humans"
	}
	if len(prompts) == 0 {
		// Zero props is valid — pass the negative check.
		checks[2].Passed = true
		checks[2].Message = "no props, skip"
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

func (s *stage3cProp) EstimateCost(input workflow.StageInput) (float64, error) {
	return 0, nil
}

func (s *stage3cProp) EstimatedDuration(input workflow.StageInput) (int64, error) {
	return 1 * time.Second.Nanoseconds() / int64(time.Nanosecond), nil
}

func buildPropDesc(pr map[string]interface{}) string {
	parts := []string{}
	for _, key := range []string{"visual", "significance", "owner", "description"} {
		if v, ok := pr[key].(string); ok && strings.TrimSpace(v) != "" {
			parts = append(parts, v)
		}
	}
	return strings.Join(parts, ", ")
}
