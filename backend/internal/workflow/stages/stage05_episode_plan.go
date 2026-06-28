package stages

import (
	"context"
	"fmt"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 0.5: script -> episode plan. Takes the segments
// produced by Stage 0 and emits a beat skeleton for each
// episode (3 acts: setup / confrontation / climax). B1 uses
// a deterministic equal-split with character-count driven
// beat boundaries; B2 will replace it with an LLM that
// reads the segment text and produces narrative-aware beats.
type stage05EpisodePlan struct{}

func NewStage05EpisodePlan() workflow.Stage { return &stage05EpisodePlan{} }

func (s *stage05EpisodePlan) ID() workflow.StageID { return workflow.Stage05Episode }
func (s *stage05EpisodePlan) DisplayName() string { return "集级大纲" }
func (s *stage05EpisodePlan) Description() string {
	return "Turns Stage 0 segments into 3-act beat skeletons. B1 is deterministic; B2 will swap to LLM for narrative-aware beats."
}

func (s *stage05EpisodePlan) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	prev, ok := input.Upstream[workflow.Stage0Script]
	if !ok || !prev.Success {
		return workflow.StageOutput{}, fmt.Errorf("%w: Stage 0 output missing", workflow.ErrInvalidInput)
	}
	segs, _ := prev.Data["segments"].([]interface{})

	episodePlans := make([]map[string]interface{}, 0, len(segs))
	for _, seg := range segs {
		segMap, _ := seg.(map[string]interface{})
		episode, _ := segMap["episode"].(float64)
		title, _ := segMap["title"].(string)
		text, _ := segMap["text"].(string)

		beats := buildBeats(text)
		episodePlans = append(episodePlans, map[string]interface{}{
			"episode": episode,
			"title":   title,
			"beats":   beats,
		})
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"episode_plans": episodePlans,
			"total_episodes": len(episodePlans),
		},
	}, nil
}

// buildBeats splits a segment's text into three roughly equal
// beats labelled setup / confrontation / climax. The labels
// match v4's beat taxonomy and let the UI render them as a
// fixed three-act structure.
func buildBeats(text string) []map[string]interface{} {
	runes := []rune(strings.TrimSpace(text))
	if len(runes) == 0 {
		return []map[string]interface{}{
			{ "label": "setup",        "text": "" },
			{ "label": "confrontation", "text": "" },
			{ "label": "climax",       "text": "" },
		}
	}
	third := len(runes) / 3
	setupText := string(runes[:third])
	confrontationText := string(runes[third : 2*third])
	climaxText := string(runes[2*third:])
	return []map[string]interface{}{
		{"label": "setup",         "text": setupText,        "char_count": len(setupText)},
		{"label": "confrontation", "text": confrontationText, "char_count": len(confrontationText)},
		{"label": "climax",        "text": climaxText,       "char_count": len(climaxText)},
	}
}

func (s *stage05EpisodePlan) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	checks := []workflow.GateCheck{
		{Name: "has_episode_plans", Weight: 40, Passed: false, Message: "no episode plans"},
		{Name: "three_beats_each",   Weight: 30, Passed: false, Message: "some episode missing 3 beats"},
		{Name: "beats_have_text",    Weight: 30, Passed: false, Message: "some beats are empty"},
	}
	// output.Data is freshly built in Execute, so it can be
	// either []map[string]interface{} (in-process) or
	// []interface{} (after JSON round-trip in tests / future
	// history replay). Accept both.
	plansRaw, _ := output.Data["episode_plans"].([]interface{})
	if plansRaw == nil {
		if pm2, ok := output.Data["episode_plans"].([]map[string]interface{}); ok {
			for _, p := range pm2 {
				plansRaw = append(plansRaw, p)
			}
		}
	}
	plans := make([]map[string]interface{}, 0, len(plansRaw))
	for _, p := range plansRaw {
		if pm, ok := p.(map[string]interface{}); ok {
			plans = append(plans, pm)
		}
	}
	checks[0].Passed = len(plans) > 0
	if checks[0].Passed {
		checks[0].Message = fmt.Sprintf("%d episode plans", len(plans))
	}
	allThree := true
	allText := true
	for _, p := range plans {
		beatsRaw, _ := p["beats"].([]interface{})
		if beatsRaw == nil {
			if bm2, ok := p["beats"].([]map[string]interface{}); ok {
				for _, b := range bm2 {
					beatsRaw = append(beatsRaw, b)
				}
			}
		}
		beats := make([]map[string]interface{}, 0, len(beatsRaw))
		for _, b := range beatsRaw {
			if bm, ok := b.(map[string]interface{}); ok {
				beats = append(beats, bm)
			}
		}
		if len(beats) != 3 {
			allThree = false
		}
		for _, b := range beats {
			if t, _ := b["text"].(string); strings.TrimSpace(t) == "" {
				allText = false
			}
		}
	}
	checks[1].Passed = allThree
	if allThree {
		checks[1].Message = "all episodes have 3 beats"
	}
	checks[2].Passed = allText
	if allText {
		checks[2].Message = "all beats have text"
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

func (s *stage05EpisodePlan) EstimateCost(input workflow.StageInput) (float64, error) { return 0, nil }
func (s *stage05EpisodePlan) EstimatedDuration(input workflow.StageInput) (int64, error) {
	return 50 * time.Millisecond.Nanoseconds() / int64(time.Millisecond), nil
}
