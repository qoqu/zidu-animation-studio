package stages

import (
	"context"
	"fmt"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 7: QA quality check.
// Reads storyboard panels from Stage 4 and compiled prompts from
// Stage 3a/3b/3c, runs a series of consistency checks:
//
//  1. Character consistency: every character referenced in panels
//     exists in the Stage 3a prompt list
//  2. Scene consistency: scene_hint in panels matches Stage 3b scenes
//  3. Duration check: per-episode total duration is 25-35s
//  4. Shot variety: no more than 3 consecutive same shot_type
//  5. Dialogue ratio: dialogue panels between 20%-80% of total
//  6. Establishing shot: each episode starts with an establishing or wide shot
//
// Output shape:
//
//	{
//	  "checks": [
//	    {"name": "character_consistency", "passed": true, "detail": "...", "weight": 20},
//	    ...
//	  ],
//	  "total_score": 85,
//	  "pass": true,
//	  "issues": ["issue 1", "issue 2"],
//	  "recommendations": ["fix X", "adjust Y"]
//	}
type stage7QA struct{}

func NewStage7QA() workflow.Stage { return &stage7QA{} }

func (s *stage7QA) ID() workflow.StageID  { return workflow.Stage7QA }
func (s *stage7QA) DisplayName() string  { return "QA 质检" }
func (s *stage7QA) Description() string {
	return "Runs consistency checks on Stage 4 storyboard against Stage 3 prompts. Pure computation — no model calls."
}

func (s *stage7QA) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	// Get Stage 4 panels
	stage4, ok := input.Upstream[workflow.Stage4Storyboard]
	if !ok || !stage4.Success {
		return workflow.StageOutput{}, fmt.Errorf("%w: Stage 4 output missing", workflow.ErrInvalidInput)
	}
	panels := extractSegmentsAsMapSlice(stage4.Data["panels"])
	if len(panels) == 0 {
		return workflow.StageOutput{}, fmt.Errorf("%w: no panels in Stage 4 output", workflow.ErrInvalidInput)
	}

	// Get Stage 3a characters (optional — may not have run)
	characters, _ := getStage3Prompts(input, workflow.Stage3aCharacter)
	charNames := map[string]bool{}
	for _, ch := range characters {
		if name, ok := ch["name"].(string); ok && name != "" {
			charNames[name] = true
		}
	}

	// Get Stage 3b scenes (optional)
	scenes, _ := getStage3Prompts(input, workflow.Stage3bScene)
	sceneNames := map[string]bool{}
	for _, sc := range scenes {
		if name, ok := sc["name"].(string); ok && name != "" {
			sceneNames[name] = true
		}
	}

	// Group panels by episode
	epPanels := map[int][]map[string]interface{}{}
	for _, p := range panels {
		epNum, _ := p["episode"].(float64)
		if epNum == 0 {
			epNum = 1
		}
		epPanels[int(epNum)] = append(epPanels[int(epNum)], p)
	}

	// Run checks
	checks := []workflow.GateCheck{}
	issues := []string{}
	recommendations := []string{}

	// Check 1: Character consistency (weight 20)
	charIssues := 0
	if len(charNames) > 0 {
		for _, p := range panels {
			cpRaw, _ := p["characters_present"].([]interface{})
			for _, c := range cpRaw {
				if name, ok := c.(string); ok && name != "" {
					if !charNames[name] {
						charIssues++
					}
				}
			}
		}
	}
	charPassed := charIssues == 0
	checks = append(checks, workflow.GateCheck{
		Name: "character_consistency", Weight: 20, Passed: charPassed,
		Message: fmt.Sprintf("%d character references not in Stage 3a", charIssues),
	})
	if !charPassed {
		issues = append(issues, fmt.Sprintf("%d 个角色引用在 Stage 3a 角色表中找不到", charIssues))
		recommendations = append(recommendations, "检查 Stage 2 资产提取是否遗漏角色，或 Stage 4 LLM 是否幻觉了不存在的角色名")
	}

	// Check 2: Scene consistency (weight 15)
	sceneIssues := 0
	if len(sceneNames) > 0 {
		for _, p := range panels {
			sceneHint, _ := p["scene_hint"].(string)
			if sceneHint == "" {
				continue
			}
			// Fuzzy match: check if any scene name is contained in scene_hint
			matched := false
			for sn := range sceneNames {
				if strings.Contains(sceneHint, sn) || strings.Contains(sn, sceneHint) {
					matched = true
					break
				}
			}
			if !matched {
				sceneIssues++
			}
		}
	}
	scenePassed := sceneIssues == 0
	checks = append(checks, workflow.GateCheck{
		Name: "scene_consistency", Weight: 15, Passed: scenePassed,
		Message: fmt.Sprintf("%d scene references not in Stage 3b", sceneIssues),
	})
	if !scenePassed {
		issues = append(issues, fmt.Sprintf("%d 个场景引用在 Stage 3b 场景表中找不到匹配", sceneIssues))
		recommendations = append(recommendations, "检查 Stage 2 场景提取是否完整，或 Stage 4 scene_hint 描述是否需要调整")
	}

	// Check 3: Duration per episode (weight 20)
	durationIssues := []string{}
	for ep, eps := range epPanels {
		total := 0
		for _, p := range eps {
			switch d := p["duration"].(type) {
			case int:
				total += d
			case float64:
				total += int(d)
			}
		}
		if total < 25 || total > 35 {
			durationIssues = append(durationIssues, fmt.Sprintf("EP%02d: %ds", ep, total))
		}
	}
	durationPassed := len(durationIssues) == 0
	checks = append(checks, workflow.GateCheck{
		Name: "duration_range", Weight: 20, Passed: durationPassed,
		Message: fmt.Sprintf("episodes outside 25-35s: %s", strings.Join(durationIssues, ", ")),
	})
	if !durationPassed {
		issues = append(issues, fmt.Sprintf("以下集数总时长不在 25-35 秒范围内: %s", strings.Join(durationIssues, ", ")))
		recommendations = append(recommendations, "调整 Stage 4 分镜数量或单个镜头时长，使每集总时长落入 30±5 秒区间")
	}

	// Check 4: Shot variety — no more than 3 consecutive same shot_type (weight 15)
	varietyIssues := 0
	for _, eps := range epPanels {
		consecutive := 1
		prevType := ""
		for _, p := range eps {
			shotType, _ := p["shot_type"].(string)
			if shotType == prevType {
				consecutive++
				if consecutive > 3 {
					varietyIssues++
				}
			} else {
				consecutive = 1
			}
			prevType = shotType
		}
	}
	varietyPassed := varietyIssues == 0
	checks = append(checks, workflow.GateCheck{
		Name: "shot_variety", Weight: 15, Passed: varietyPassed,
		Message: fmt.Sprintf("%d sequences of >3 consecutive same shot_type", varietyIssues),
	})
	if !varietyPassed {
		issues = append(issues, fmt.Sprintf("%d 处超过 3 个连续相同镜头类型", varietyIssues))
		recommendations = append(recommendations, "在连续相同景别之间插入不同景别的镜头，增强视觉节奏感")
	}

	// Check 5: Dialogue ratio (weight 15)
	dialogueCount := 0
	for _, p := range panels {
		if d, _ := p["dialogue"].(string); strings.TrimSpace(d) != "" {
			dialogueCount++
		}
	}
	dialogueRatio := float64(dialogueCount) / float64(len(panels))
	dialoguePassed := dialogueRatio >= 0.20 && dialogueRatio <= 0.80
	checks = append(checks, workflow.GateCheck{
		Name: "dialogue_ratio", Weight: 15, Passed: dialoguePassed,
		Message: fmt.Sprintf("%.0f%% dialogue (%d/%d)", dialogueRatio*100, dialogueCount, len(panels)),
	})
	if !dialoguePassed {
		if dialogueRatio < 0.20 {
			issues = append(issues, fmt.Sprintf("台词镜头占比 %.0f%% 低于 20%%，偏少", dialogueRatio*100))
			recommendations = append(recommendations, "适当增加对话镜头，增强叙事可读性")
		} else {
			issues = append(issues, fmt.Sprintf("台词镜头占比 %.0f%% 高于 80%%，偏多", dialogueRatio*100))
			recommendations = append(recommendations, "增加空镜或动作镜头，给观众呼吸空间")
		}
	}

	// Check 6: Establishing shot (weight 15)
	establishingIssues := []string{}
	for ep, eps := range epPanels {
		if len(eps) == 0 {
			continue
		}
		firstType, _ := eps[0]["shot_type"].(string)
		if firstType != "establishing" && firstType != "wide" {
			establishingIssues = append(establishingIssues, fmt.Sprintf("EP%02d starts with %s", ep, firstType))
		}
	}
	establishingPassed := len(establishingIssues) == 0
	checks = append(checks, workflow.GateCheck{
		Name: "establishing_shot", Weight: 15, Passed: establishingPassed,
		Message: fmt.Sprintf("episodes not starting with establishing/wide: %s", strings.Join(establishingIssues, ", ")),
	})
	if !establishingPassed {
		issues = append(issues, fmt.Sprintf("以下集数未以 establishing 或 wide 镜头开场: %s", strings.Join(establishingIssues, ", ")))
		recommendations = append(recommendations, "每集第一个镜头改为 establishing 或 wide，先交代环境再进入叙事")
	}

	// Calculate total score
	score := 0
	pass := true
	for _, c := range checks {
		if c.Passed {
			score += c.Weight
		} else {
			pass = false
		}
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"checks":           checks,
			"total_score":      score,
			"pass":             pass,
			"issues":           issues,
			"recommendations":  recommendations,
			"panel_count":      len(panels),
			"episode_count":    len(epPanels),
			"dialogue_ratio":   dialogueRatio,
		},
	}, nil
}

func (s *stage7QA) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	// QA is an inspector, not a gate. The stage always passes
	// because finding issues IS the successful outcome of QA.
	// The issues and recommendations are carried in the output
	// data for the UI to display; they should not block the
	// pipeline.
	checks := extractSegmentsAsMapSlice(output.Data["checks"])
	gateChecks := make([]workflow.GateCheck, 0, len(checks))
	for _, c := range checks {
		name, _ := c["name"].(string)
		passed, _ := c["passed"].(bool)
		msg, _ := c["message"].(string)
		weight, _ := c["weight"].(float64)
		gateChecks = append(gateChecks, workflow.GateCheck{
			Name: name, Passed: passed, Message: msg, Weight: int(weight),
		})
	}

	score, _ := output.Data["total_score"].(float64)

	return workflow.GateResult{
		Pass: true, // QA never blocks the pipeline
		Score: score, Details: gateChecks,
	}, nil
}

func (s *stage7QA) EstimateCost(input workflow.StageInput) (float64, error) {
	return 0, nil // pure computation
}

func (s *stage7QA) EstimatedDuration(input workflow.StageInput) (int64, error) {
	return 1 * time.Second.Nanoseconds() / int64(time.Nanosecond), nil
}
