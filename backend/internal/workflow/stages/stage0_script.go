// Package stages contains the concrete Stage implementations
// for the v5 14-Stage pipeline. B1 registers Stage 0, 0.5,
// 1, and 2 (the four text-only stages); B2 adds 3a, 3b, 3c,
// 4, 5, 6, 7, 8, 9, 10, 11, 12.
//
// Each stage file is self-contained: it implements workflow.Stage
// and pulls no other state. The Store (workflow.Store) is the
// source of truth for upstream StageOutput; Execute receives
// the merged map of upstream outputs in input.Upstream.
package stages

import (
	"context"
	"fmt"
	"regexp"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 0: novel -> script. Takes raw novel text (params.source_text
// or project.source_ref) and splits it into "episode" segments by
// detecting chapter / section headings. The output is a script
// segment list ready for Stage 0.5 to break into beats.
//
// B1 uses simple regex-based chapter detection (no LLM). B2
// will replace the splitter with an LLM call for richer
// segmentation but keep the StageOutput shape so callers
// downstream are unchanged.
type stage0Script struct{}

func NewStage0Script() workflow.Stage { return &stage0Script{} }

func (s *stage0Script) ID() workflow.StageID  { return workflow.Stage0Script }
func (s *stage0Script) DisplayName() string  { return "小说→剧本" }
func (s *stage0Script) Description() string {
	return "Splits raw novel text into per-episode script segments. B1 uses regex chapter detection; B2 will swap to an LLM for richer segmentation."
}

var chapterHeadingRe = regexp.MustCompile(`(?m)^(第[一二三四五六七八九十百千零〇\d]+[章节回集])\s*[:：、]?\s*(.*)$`)

func (s *stage0Script) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	text, _ := input.Params["source_text"].(string)
	if text == "" {
		return workflow.StageOutput{}, fmt.Errorf("%w: source_text required", workflow.ErrInvalidInput)
	}

	matches := chapterHeadingRe.FindAllStringSubmatchIndex(text, -1)
	if len(matches) == 0 {
		// No chapter headings: treat the whole input as one segment.
		segments := []map[string]interface{}{{
			"episode":    1,
			"title":      "全篇",
			"text":       strings.TrimSpace(text),
			"char_count": len([]rune(strings.TrimSpace(text))),
		}}
		return workflow.StageOutput{
			Success: true,
			Data: map[string]interface{}{
				"segments":      segments,
				"total_episodes": 1,
				"total_chars":   len([]rune(strings.TrimSpace(text))),
			},
		}, nil
	}

	segments := make([]map[string]interface{}, 0, len(matches))
	for i, m := range matches {
		start := m[1]
		end := len(text)
		if i+1 < len(matches) {
			end = matches[i+1][0]
		}
		heading := text[m[2]:m[3]]
		title := strings.TrimSpace(text[m[4]:m[5]])
		body := strings.TrimSpace(text[start:end])
		segText := strings.TrimSpace(body[len(heading):])
		segments = append(segments, map[string]interface{}{
			"episode":    i + 1,
			"title":      fmt.Sprintf("%s %s", heading, title),
			"text":       segText,
			"char_count": len([]rune(segText)),
		})
	}

	totalChars := 0
	for _, seg := range segments {
		if c, ok := seg["char_count"].(int); ok {
			totalChars += c
		}
	}
	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"segments":       segments,
			"total_episodes": len(segments),
			"total_chars":    totalChars,
		},
	}, nil
}

func (s *stage0Script) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	checks := []workflow.GateCheck{
		{Name: "has_segments", Weight: 30, Passed: false, Message: "no segments produced"},
		{Name: "non_empty_text", Weight: 30, Passed: false, Message: "all segments are empty"},
		{Name: "min_total_chars", Weight: 40, Passed: false, Message: "total chars < 50"},
	}
	segs, _ := output.Data["segments"].([]map[string]interface{})
	checks[0].Passed = len(segs) > 0
	if checks[0].Passed {
		checks[0].Message = fmt.Sprintf("%d segments", len(segs))
	}
	nonEmpty := 0
	totalChars := 0
	for _, seg := range segs {
		t, _ := seg["text"].(string)
		if strings.TrimSpace(t) != "" {
			nonEmpty++
		}
		if c, ok := seg["char_count"].(int); ok {
			totalChars += c
		}
	}
	checks[1].Passed = nonEmpty == len(segs) && len(segs) > 0
	if checks[1].Passed {
		checks[1].Message = fmt.Sprintf("all %d segments have text", len(segs))
	}
	checks[2].Passed = totalChars >= 50
	if checks[2].Passed {
		checks[2].Message = fmt.Sprintf("%d total chars", totalChars)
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

func (s *stage0Script) EstimateCost(input workflow.StageInput) (float64, error) { return 0, nil }
func (s *stage0Script) EstimatedDuration(input workflow.StageInput) (int64, error) {
	return 50 * time.Millisecond.Nanoseconds() / int64(time.Millisecond), nil
}
