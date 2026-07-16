package stages

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 4: per-shot storyboard.
// Reads episode_plans from Stage 0.5 and character prompts from
// Stage 3a. For each episode, calls the LLM to expand the beats
// into per-shot storyboard panels.
//
// Each panel has:
//   - shot_id (e.g. "EP01_SH01")
//   - episode (1-based)
//   - beat_index (which beat this shot belongs to)
//   - shot_type (establishing / close-up / medium / wide / over-shoulder)
//   - camera (static / pan / zoom / tracking)
//   - action (what happens in this shot, 1-2 sentences)
//   - dialogue (spoken lines, or "" for silent)
//   - duration (seconds, 2-5)
//   - characters_present (asset_ids of characters visible)
//   - scene_id (which S0x scene this shot is set in)
//   - notes (director notes, optional)
//
// Output shape:
//
//	{
//	  "panels": [...],
//	  "total_shots": N,
//	  "per_episode": {"1": 6, "2": 8, ...}
//	}
type stage4Storyboard struct{}

func NewStage4Storyboard() workflow.Stage { return &stage4Storyboard{} }

func (s *stage4Storyboard) ID() workflow.StageID  { return workflow.Stage4Storyboard }
func (s *stage4Storyboard) DisplayName() string  { return "逐镜故事板" }
func (s *stage4Storyboard) Description() string {
	return "Expands episode beats into per-shot storyboard panels via LLM. Each panel has shot type, camera, action, dialogue, duration."
}

const stage4SystemPrompt = `你是漫剧分镜导演。请把给定的剧集 beat 展开为逐镜分镜面板，输出严格 JSON：

{
  "panels": [
    {
      "shot_index": 1,
      "beat_index": 0,
      "shot_type": "establishing",
      "camera": "static",
      "action": "镜头从远处推进，展示玄冰宫全景",
      "dialogue": "",
      "duration": 3,
      "characters_present": [],
      "scene_hint": "玄冰宫论道台",
      "notes": ""
    }
  ]
}

分镜规则：
1. 每个 beat 展开为 2-5 个镜头，总镜头数每集 6-12 个（30 秒短剧）
2. shot_type 从以下选：establishing, wide, medium, close-up, over-shoulder, insert
3. camera 从以下选：static, pan, tilt, zoom, tracking, dolly
4. action 要有画面感，描述观众看到的画面（不写心理活动）
5. dialogue 只写台词本身，不加角色名，无声镜头留空字符串
6. duration 范围 2-5 秒，整集总时长 25-35 秒
7. characters_present 写角色名（跟输入的 characters 列表对应）
8. 每集开头用一个 establishing 镜头交代环境
9. 高潮 beat 用 close-up 强调情绪
10. 严格 JSON 输出，不要 markdown 包裹`

func (s *stage4Storyboard) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	plans, err := getEpisodePlans(input)
	if err != nil {
		return workflow.StageOutput{}, err
	}

	characters, _ := getStage3Prompts(input, workflow.Stage3aCharacter)
	// Characters may be empty if Stage 3a hasn't run yet; that's
	// OK — the LLM can still produce panels without character names.
	charNames := make([]string, 0, len(characters))
	for _, ch := range characters {
		if name, ok := ch["name"].(string); ok && name != "" {
			charNames = append(charNames, name)
		}
	}

	allPanels := []map[string]interface{}{}
	perEpisode := map[string]int{}
	modelsUsed := []string{}
	totalCost := 0.0
	lastModel := ""

	for _, plan := range plans {
		epNum, _ := plan["episode"].(float64)
		if epNum == 0 {
			epNum = float64(len(allPanels) + 1)
		}
		epInt := int(epNum)

		beats := extractSegmentsAsMapSlice(plan["beats"])
		if len(beats) == 0 {
			continue
		}

		// Build user prompt: episode context + beats + character list
		var userPrompt strings.Builder
		fmt.Fprintf(&userPrompt, "第 %d 集\n", epInt)
		if title, ok := plan["title"].(string); ok && title != "" {
			fmt.Fprintf(&userPrompt, "标题：%s\n", title)
		}
		if climax, ok := plan["climax_point"].(string); ok && climax != "" {
			fmt.Fprintf(&userPrompt, "本集高潮：%s\n", climax)
		}
		fmt.Fprintf(&userPrompt, "\n角色列表：%s\n", strings.Join(charNames, " / "))
		fmt.Fprintf(&userPrompt, "\nBeats：\n")
		for i, b := range beats {
			text, _ := b["text"].(string)
			label, _ := b["label"].(string)
			if label == "" {
				label = fmt.Sprintf("beat_%d", i)
			}
			fmt.Fprintf(&userPrompt, "  [%s] %s\n", label, text)
		}

		model, raw, cost, err := callLLMWithFallback(ctx, stage4SystemPrompt, userPrompt.String(), input.ProjectKeys, string(workflow.Stage4Storyboard))
		if err != nil {
			return workflow.StageOutput{}, fmt.Errorf("stage4 ep%d LLM: %w", epInt, err)
		}
		modelsUsed = append(modelsUsed, model)
		totalCost += cost
		lastModel = model

		panels, err := parseStage4JSON(raw, epInt)
		if err != nil {
			return workflow.StageOutput{}, fmt.Errorf("stage4 ep%d parse: %w", epInt, err)
		}

		allPanels = append(allPanels, panels...)
		perEpisode[fmt.Sprintf("%d", epInt)] = len(panels)
	}

	// Convert []map[string]interface{} → []interface{} so
	// the canvas spawner (which asserts .([]interface{}))
	// can iterate.
	panelsAny := make([]interface{}, len(allPanels))
	for i, p := range allPanels {
		panelsAny[i] = p
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"panels":       panelsAny,
			"total_shots":  len(allPanels),
			"per_episode":  perEpisode,
			"llm_models":   modelsUsed,
		},
		CostRMB: totalCost,
		LLMModel: lastModel,
	}, nil
}

func parseStage4JSON(raw string, epInt int) ([]map[string]interface{}, error) {
	stripped := jsonFenceRe.ReplaceAllString(strings.TrimSpace(raw), "$1")
	stripped = strings.TrimSpace(stripped)

	var data map[string]interface{}
	if err := json.Unmarshal([]byte(stripped), &data); err != nil {
		return nil, fmt.Errorf("parse stage4 JSON: %w (raw first 200 chars: %s)",
			err, raw[:min(200, len(raw))])
	}

	panelsRaw, _ := data["panels"].([]interface{})
	if len(panelsRaw) == 0 {
		return nil, fmt.Errorf("stage4: no panels in LLM output for ep%d", epInt)
	}

	panels := make([]map[string]interface{}, 0, len(panelsRaw))
	for i, pr := range panelsRaw {
		pm, _ := pr.(map[string]interface{})
		shotIdx, _ := pm["shot_index"].(float64)
		if shotIdx == 0 {
			shotIdx = float64(i + 1)
		}
		beatIdx, _ := pm["beat_index"].(float64)
		duration, _ := pm["duration"].(float64)
		if duration == 0 {
			duration = 3
		}
		dialogue, _ := pm["dialogue"].(string)
		action, _ := pm["action"].(string)
		shotType, _ := pm["shot_type"].(string)
		camera, _ := pm["camera"].(string)
		sceneHint, _ := pm["scene_hint"].(string)
		notes, _ := pm["notes"].(string)

		// characters_present may come back as []interface{}
		charPresent := []string{}
		if cp, ok := pm["characters_present"].([]interface{}); ok {
			for _, c := range cp {
				if s, ok := c.(string); ok && s != "" {
					charPresent = append(charPresent, s)
				}
			}
		}

		shotID := fmt.Sprintf("EP%02d_SH%02d", epInt, int(shotIdx))

		panels = append(panels, map[string]interface{}{
			"shot_id":            shotID,
			"episode":            epInt,
			"shot_index":         int(shotIdx),
			"beat_index":         int(beatIdx),
			"shot_type":          shotType,
			"camera":             camera,
			"action":             action,
			"dialogue":           dialogue,
			"duration":           int(duration),
			"characters_present": charPresent,
			"scene_hint":         sceneHint,
			"notes":              notes,
		})
	}

	return panels, nil
}

func (s *stage4Storyboard) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	panels := extractSegmentsAsMapSlice(output.Data["panels"])
	checks := []workflow.GateCheck{
		{Name: "has_panels", Weight: 25, Passed: false, Message: "no panels produced"},
		{Name: "action_non_empty", Weight: 25, Passed: false, Message: "some panels have empty action"},
		{Name: "shot_types_valid", Weight: 20, Passed: false, Message: "some shot_type unrecognized"},
		{Name: "duration_range", Weight: 15, Passed: false, Message: "some durations outside 2-5s"},
		{Name: "shot_ids_unique", Weight: 15, Passed: false, Message: "shot_id collision"},
	}
	checks[0].Passed = len(panels) > 0
	if checks[0].Passed {
		checks[0].Message = fmt.Sprintf("%d panels", len(panels))
	}

	allAction := true
	allShotType := true
	allDuration := true
	seenIDs := map[string]bool{}
	idCollision := false
	validShotTypes := map[string]bool{
		"establishing": true, "wide": true, "medium": true,
		"close-up": true, "close up": true, "closeup": true,
		"over-shoulder": true, "over shoulder": true,
		"insert": true, "long": true, "full": true,
		"medium-close": true, "extreme-close": true,
		"two-shot": true, "aerial": true, "pov": true,
	}
	for _, p := range panels {
		if a, _ := p["action"].(string); strings.TrimSpace(a) == "" {
			allAction = false
		}
		if st, _ := p["shot_type"].(string); st != "" && !validShotTypes[st] {
			allShotType = false
		}
		if d := toFloat64(p["duration"]); d > 0 && (d < 2 || d > 5) {
			allDuration = false
		}
		if id, ok := p["shot_id"].(string); ok && id != "" {
			if seenIDs[id] {
				idCollision = true
			}
			seenIDs[id] = true
		}
	}
	checks[1].Passed = allAction && len(panels) > 0
	checks[2].Passed = allShotType && len(panels) > 0
	checks[3].Passed = allDuration && len(panels) > 0
	checks[4].Passed = !idCollision && len(seenIDs) > 0

	score := 0
	// Only fail if score < 60 (critical checks like has_panels must pass)
	for _, c := range checks {
		if c.Passed {
			score += c.Weight
		}
	}
	pass := score >= 60
	return workflow.GateResult{Pass: pass, Score: float64(score), Details: checks}, nil
}

func (s *stage4Storyboard) EstimateCost(input workflow.StageInput) (float64, error) {
	plans, _ := getEpisodePlans(input)
	// 1 LLM call per episode, ~2k input + ~1k output tokens
	return float64(len(plans)) * 0.01, nil
}

func (s *stage4Storyboard) EstimatedDuration(input workflow.StageInput) (int64, error) {
	plans, _ := getEpisodePlans(input)
	return int64(len(plans)) * 10 * time.Second.Nanoseconds() / int64(time.Nanosecond), nil
}
