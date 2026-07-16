package stages

import (
	"context"
	"encoding/json"
	"fmt"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 8: subtitle generation.
// Reads storyboard panels from Stage 4, extracts dialogue and
// action descriptions, and produces an SRT subtitle sequence.
//
// For panels with dialogue, the subtitle text is the dialogue
// line. For panels without dialogue but with meaningful action,
// the LLM generates a concise narration line (optional, controlled
// by params["narration_mode"]: "off" / "action_only" / "all").
//
// The SRT output is both a structured array (for the canvas to
// render in UI) and a raw SRT string (for Stage 10 to burn in).
//
// Output shape:
//
//	{
//	  "subtitles": [
//	    {"index": 1, "start_ms": 0, "end_ms": 3000, "text": "...", "shot_id": "EP01_SH01"}
//	  ],
//	  "srt_content": "1\n00:00:00,000 --> 00:00:03,000\n...\n",
//	  "total_subtitles": N,
//	  "per_episode": {"1": 3, "2": 5, ...}
//	}
type stage8Subtitles struct{}

func NewStage8Subtitles() workflow.Stage { return &stage8Subtitles{} }

func (s *stage8Subtitles) ID() workflow.StageID  { return workflow.Stage8Subtitles }
func (s *stage8Subtitles) DisplayName() string  { return "字幕生成" }
func (s *stage8Subtitles) Description() string {
	return "Generates SRT subtitles from Stage 4 storyboard dialogue. LLM narrates action-only panels when narration_mode is set."
}

const stage8SystemPrompt = `你是漫剧字幕编剧。请为给定的镜头生成简洁的旁白字幕。

规则：
1. 只为有画面的镜头生成一句旁白，不超过 15 个字
2. 旁白用第三人称，描述画面中正在发生的事
3. 不要重复镜头描述里已有的内容，要提炼
4. 如果镜头已有台词，不要生成旁白
5. 严格 JSON 输出：{"narration": "旁白文字"}`

func (s *stage8Subtitles) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	// Get Stage 4 panels
	stage4, ok := input.Upstream[workflow.Stage4Storyboard]
	if !ok || !stage4.Success {
		return workflow.StageOutput{}, fmt.Errorf("%w: Stage 4 output missing", workflow.ErrInvalidInput)
	}

	panels := extractSegmentsAsMapSlice(stage4.Data["panels"])
	if len(panels) == 0 {
		return workflow.StageOutput{}, fmt.Errorf("%w: no panels in Stage 4 output", workflow.ErrInvalidInput)
	}

	// Determine narration mode
	narrationMode := "action_only" // default
	if params := input.Params; params != nil {
		if nm, ok := params["narration_mode"].(string); ok && nm != "" {
			narrationMode = nm
		}
	}

	// Build timeline: each panel's start_ms is the cumulative
	// sum of previous durations. End_ms = start + duration.
	subtitles := make([]map[string]interface{}, 0, len(panels))
	perEpisode := map[string]int{}
	var srtBuilder strings.Builder
	srtIndex := 1
	modelsUsed := []string{}
	totalCost := 0.0
	lastModel := ""
	currentMs := 0

	for _, panel := range panels {
		shotID, _ := panel["shot_id"].(string)
		dialogue, _ := panel["dialogue"].(string)
		action, _ := panel["action"].(string)
		epNum := int(toFloat64(panel["episode"]))
		if epNum == 0 {
			epNum = 1
		}
		epStr := fmt.Sprintf("%d", int(epNum))

		duration := 3
		switch d := panel["duration"].(type) {
		case int:
			duration = d
		case float64:
			duration = int(d)
		}

		startMs := currentMs
		endMs := currentMs + duration*1000

		text := strings.TrimSpace(dialogue)
		subtitleType := "dialogue"

		// If no dialogue and narration mode allows it, generate narration via LLM
		if text == "" && narrationMode != "off" && strings.TrimSpace(action) != "" {
			// Only narrate action-only panels in "action_only" mode,
			// or all empty panels in "all" mode
			shouldNarrate := narrationMode == "all" ||
				(narrationMode == "action_only" && isActionNarratable(action))

			if shouldNarrate {
				userPrompt := fmt.Sprintf("镜头描述：%s\n请生成一句旁白字幕。", action)
				model, raw, cost, err := callLLMWithFallback(ctx, stage8SystemPrompt, userPrompt, input.ProjectKeys, string(workflow.Stage8Subtitles))
				if err == nil {
					modelsUsed = append(modelsUsed, model)
					totalCost += cost
					lastModel = model
					narration := extractNarrationFromJSON(raw)
					if narration != "" {
						text = narration
						subtitleType = "narration"
					}
				}
			}
		}

		// Only add subtitle if we have text
		if text != "" {
			sub := map[string]interface{}{
				"index":   srtIndex,
				"start_ms": startMs,
				"end_ms":   endMs,
				"text":     text,
				"shot_id":  shotID,
				"type":     subtitleType,
				"episode":  int(epNum),
			}
			subtitles = append(subtitles, sub)
			perEpisode[epStr]++

			// Build SRT entry
			fmt.Fprintf(&srtBuilder, "%d\n", srtIndex)
			fmt.Fprintf(&srtBuilder, "%s --> %s\n", formatSRTTime(startMs), formatSRTTime(endMs))
			fmt.Fprintf(&srtBuilder, "%s\n\n", text)
			srtIndex++
		}

		currentMs = endMs
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"subtitles":        subtitles,
			"srt_content":      srtBuilder.String(),
			"total_subtitles":  len(subtitles),
			"per_episode":      perEpisode,
			"narration_mode":   narrationMode,
			"llm_models":       modelsUsed,
			"total_duration_s": currentMs / 1000,
		},
		CostRMB: totalCost,
		LLMModel: lastModel,
	}, nil
}

func (s *stage8Subtitles) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	subs := extractSegmentsAsMapSlice(output.Data["subtitles"])
	srtContent, _ := output.Data["srt_content"].(string)

	checks := []workflow.GateCheck{
		{Name: "has_subtitles", Weight: 30, Passed: false, Message: "no subtitles produced"},
		{Name: "srt_non_empty", Weight: 25, Passed: false, Message: "srt_content is empty"},
		{Name: "text_non_empty", Weight: 20, Passed: false, Message: "some subtitles have empty text"},
		{Name: "time_valid", Weight: 15, Passed: false, Message: "some subtitles have invalid time ranges"},
		{Name: "index_sequential", Weight: 10, Passed: false, Message: "subtitle indices not sequential"},
	}

	checks[0].Passed = len(subs) > 0
	if checks[0].Passed {
		checks[0].Message = fmt.Sprintf("%d subtitles", len(subs))
	}
	checks[1].Passed = len(srtContent) > 0

	allText := true
	allTime := true
	allSequential := true
	for i, sub := range subs {
		if t, _ := sub["text"].(string); strings.TrimSpace(t) == "" {
			allText = false
		}
		startMs, _ := sub["start_ms"].(int)
		endMs, _ := sub["end_ms"].(int)
		if startMs < 0 || endMs <= startMs {
			allTime = false
		}
		idx, _ := sub["index"].(int)
		if idx != i+1 {
			allSequential = false
		}
	}
	checks[2].Passed = allText && len(subs) > 0
	checks[3].Passed = allTime && len(subs) > 0
	checks[4].Passed = allSequential && len(subs) > 0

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

func (s *stage8Subtitles) EstimateCost(input workflow.StageInput) (float64, error) {
	// LLM calls only for narration panels; estimate ~10% of panels need narration
	stage4, ok := input.Upstream[workflow.Stage4Storyboard]
	if !ok {
		return 0, nil
	}
	panels := extractSegmentsAsMapSlice(stage4.Data["panels"])
	narrationCount := 0
	for _, p := range panels {
		if d, _ := p["dialogue"].(string); d == "" {
			narrationCount++
		}
	}
	// ~$0.01 per LLM call, only for narrated panels
	return float64(narrationCount) * 0.01, nil
}

func (s *stage8Subtitles) EstimatedDuration(input workflow.StageInput) (int64, error) {
	stage4, ok := input.Upstream[workflow.Stage4Storyboard]
	if !ok {
		return 0, nil
	}
	panels := extractSegmentsAsMapSlice(stage4.Data["panels"])
	narrationCount := 0
	for _, p := range panels {
		if d, _ := p["dialogue"].(string); d == "" {
			narrationCount++
		}
	}
	return int64(narrationCount) * 5 * time.Second.Nanoseconds() / int64(time.Nanosecond), nil
}

// formatSRTTime converts milliseconds to SRT timestamp format: HH:MM:SS,mmm
func formatSRTTime(ms int) string {
	h := ms / 3600000
	ms %= 3600000
	m := ms / 60000
	ms %= 60000
	s := ms / 1000
	ms %= 1000
	return fmt.Sprintf("%02d:%02d:%02d,%03d", h, m, s, ms)
}

// isActionNarratable returns true if the action description is
// meaningful enough to warrant a narration subtitle. Rejects
// pure camera/movement descriptions that don't convey story.
func isActionNarratable(action string) bool {
	action = strings.TrimSpace(action)
	if len(action) < 5 {
		return false
	}
	// Reject pure camera instructions
	cameraOnly := []string{"镜头", "画面", "全景", "特写", "近景", "远景", "中景", "推进", "拉远", "平移", "摇"}
	words := 0
	for _, c := range cameraOnly {
		if strings.Contains(action, c) {
			words++
		}
	}
	// If the action is mostly camera terms, skip narration
	if words >= 2 && len(action) < 20 {
		return false
	}
	return true
}

// extractNarrationFromJSON parses the LLM response for the
// "narration" field. Falls back to empty string on any error.
func extractNarrationFromJSON(raw string) string {
	// Try JSON parse first
	stripped := jsonFenceRe.ReplaceAllString(strings.TrimSpace(raw), "$1")
	stripped = strings.TrimSpace(stripped)

	// Quick check: if it looks like JSON, parse it
	if strings.HasPrefix(stripped, "{") {
		var data map[string]interface{}
		if err := json.Unmarshal([]byte(stripped), &data); err == nil {
			if n, ok := data["narration"].(string); ok {
				return strings.TrimSpace(n)
			}
		}
	}
	// Fallback: use the raw text as narration if it's short enough
	stripped = strings.Trim(stripped, "\"'")
	if len(stripped) > 0 && len(stripped) <= 50 {
		return stripped
	}
	return ""
}
