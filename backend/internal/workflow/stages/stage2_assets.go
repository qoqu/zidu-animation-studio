package stages

import (
	"context"
	"fmt"
	"regexp"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 2: project_spec + episode_plans -> asset_manifest.json.
// Builds a structured list of characters, scenes, and props
// to produce for the project. B1 extracts candidate names by
// scanning the script text for Chinese names and a small set
// of scene/prop keywords. B2 will replace this with an LLM
// call (Stage 0.1c in the v4 plan) but the manifest shape is
// stable so downstream stages don't change.
type stage2Assets struct{}

func NewStage2Assets() workflow.Stage { return &stage2Assets{} }

func (s *stage2Assets) ID() workflow.StageID { return workflow.Stage2Assets }
func (s *stage2Assets) DisplayName() string { return "资产清单" }
func (s *stage2Assets) Description() string {
	return "Compiles an asset_manifest.json (characters / scenes / props) from the project spec + script. B1 uses regex + a name-occurrence heuristic; B2 will swap to LLM extraction."
}

// chineseNameRe matches a 2-4 character Chinese proper noun
// that appears at a sentence start. Cheap heuristic; LLM
// extraction in B2 will replace it.
var chineseNameRe = regexp.MustCompile(`[\x{4e00}-\x{9fff}]{2,4}`)

// sceneKeywords / propKeywords seed the per-asset tagger.
// Anything after these words in the script counts as a
// scene/prop candidate.
var sceneKeywords = []string{"城", "宫", "山", "殿", "府", "谷", "海", "镇", "楼", "阁", "堂", "寺", "观"}
var propKeywords  = []string{"剑", "玉", "镜", "珠", "书", "丹", "令", "旗", "炉", "鼎", "图", "符"}

func (s *stage2Assets) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	spec, _ := input.Upstream[workflow.Stage1Init].Data["project_spec"].(map[string]interface{})
	plansRaw, _ := input.Upstream[workflow.Stage05Episode].Data["episode_plans"].([]interface{})
	plans := make([]map[string]interface{}, 0, len(plansRaw))
	for _, p := range plansRaw {
		if pm, ok := p.(map[string]interface{}); ok {
			plans = append(plans, pm)
		}
	}

	// Build the full script text (all segments concatenated)
	// for regex scanning. Real Stage 0.1c would call an LLM
	// per segment; B1 shortcuts to a single pass.
	var allText strings.Builder
	for _, p := range plans {
		beatsRaw, _ := p["beats"].([]interface{})
		beats := make([]map[string]interface{}, 0, len(beatsRaw))
		for _, b := range beatsRaw {
			if bm, ok := b.(map[string]interface{}); ok {
				beats = append(beats, bm)
			}
		}
		for _, b := range beats {
			if t, ok := b["text"].(string); ok {
				allText.WriteString(t)
				allText.WriteString("\n")
			}
		}
	}
	text := allText.String()

	// Character name scan: any 2-4 Chinese run at sentence start.
	// We cap at the top 8 most-frequent names to keep the
	// manifest a manageable size.
	names := map[string]int{}
	starts := strings.Split(text, "。")
	for _, s := range starts {
		s = strings.TrimSpace(s)
		if len([]rune(s)) == 0 {
			continue
		}
		first4 := []rune(s)
		if len(first4) > 4 {
			first4 = first4[:4]
		}
		for _, r := range chineseNameRe.FindAllString(string(first4), -1) {
			names[r]++
		}
	}
	type nameCount struct {
		Name  string
		Count int
	}
	nc := make([]nameCount, 0, len(names))
	for n, c := range names {
		nc = append(nc, nameCount{n, c})
	}
	// Sort descending by count, take top 8.
	for i := 0; i < len(nc); i++ {
		for j := i + 1; j < len(nc); j++ {
			if nc[j].Count > nc[i].Count {
				nc[i], nc[j] = nc[j], nc[i]
			}
		}
	}
	if len(nc) > 8 {
		nc = nc[:8]
	}

	characters := make([]map[string]interface{}, 0, len(nc))
	for i, n := range nc {
		characters = append(characters, map[string]interface{}{
			"asset_id":  fmt.Sprintf("C%02d", i+1),
			"name":      n.Name,
			"mentions":  n.Count,
			"asset_type": "character",
		})
	}

	scenes := []map[string]interface{}{}
	for i, kw := range sceneKeywords {
		if strings.Contains(text, kw) {
			scenes = append(scenes, map[string]interface{}{
				"asset_id":   fmt.Sprintf("S%02d", i+1),
				"keyword":    kw,
				"asset_type": "scene",
			})
		}
	}

	props := []map[string]interface{}{}
	for i, kw := range propKeywords {
		if strings.Contains(text, kw) {
			props = append(props, map[string]interface{}{
				"asset_id":   fmt.Sprintf("P%02d", i+1),
				"keyword":    kw,
				"asset_type": "prop",
			})
		}
	}

	manifest := map[string]interface{}{
		"project_id":  input.PID,
		"characters":  characters,
		"scenes":      scenes,
		"props":       props,
		"total_assets": len(characters) + len(scenes) + len(props),
		"created_at":  time.Now().UTC().Format(time.RFC3339),
		"budget_rmb":  spec["budget_rmb"],
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"asset_manifest": manifest,
		},
	}, nil
}

func (s *stage2Assets) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	checks := []workflow.GateCheck{
		{Name: "manifest_present", Weight: 20, Passed: false, Message: "no manifest"},
		{Name: "has_characters",   Weight: 30, Passed: false, Message: "no characters"},
		{Name: "has_scenes",       Weight: 25, Passed: false, Message: "no scenes"},
		{Name: "has_props",        Weight: 25, Passed: false, Message: "no props"},
	}
	m, _ := output.Data["asset_manifest"].(map[string]interface{})
	checks[0].Passed = m != nil
	if checks[0].Passed {
		checks[0].Message = "asset_manifest present"
	}
	if m != nil {
		// Same as stage05: in-process Execute builds these as
		// []map[string]interface{}, while JSON round-trip turns
		// them into []interface{}. Accept both shapes.
		countAsset := func(v interface{}) int {
			switch x := v.(type) {
			case []interface{}:
				return len(x)
			case []map[string]interface{}:
				return len(x)
			}
			return 0
		}
		if n := countAsset(m["characters"]); n > 0 {
			checks[1].Passed = true
			checks[1].Message = fmt.Sprintf("%d characters", n)
		}
		if n := countAsset(m["scenes"]); n > 0 {
			checks[2].Passed = true
			checks[2].Message = fmt.Sprintf("%d scenes", n)
		}
		if n := countAsset(m["props"]); n > 0 {
			checks[3].Passed = true
			checks[3].Message = fmt.Sprintf("%d props", n)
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

func (s *stage2Assets) EstimateCost(input workflow.StageInput) (float64, error) { return 0, nil }
func (s *stage2Assets) EstimatedDuration(input workflow.StageInput) (int64, error) {
	return 100 * time.Millisecond.Nanoseconds() / int64(time.Millisecond), nil
}
