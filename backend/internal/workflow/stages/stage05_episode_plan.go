package stages

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"reflect"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 0.5: script -> episode plan. Takes the segments
// produced by Stage 0 and emits a beat skeleton for each
// episode with LLM-driven 3-act structure (setup /
// confrontation / climax) + per-episode emotion intensity curve.
// B1 used a deterministic equal-split (text length / 3); B1.1
// uses qwen3.7-plus to read the segment and produce narrative-
// aware beats with the v4 three-act template.
//
// The LLM call shape:
//
//	system: stage0.5 episode planning prompt
//	user:   JSON of {segments: [{episode, title, text, climax_point, hook}]}
//	json:   response_format = "json_object"
//	cost:   ~0.003-0.010 RMB per episode
type stage05EpisodePlan struct{}

func NewStage05EpisodePlan() workflow.Stage { return new(stage05EpisodePlan) }

func (s *stage05EpisodePlan) ID() workflow.StageID { return workflow.Stage05Episode }
func (s *stage05EpisodePlan) DisplayName() string { return "闆嗙骇澶х翰" }
func (s *stage05EpisodePlan) Description() string {
	return "Turns Stage 0 segments into 3-act beat skeletons (setup/confrontation/climax) + emotion intensity 1-10. B1.1 uses qwen3.7-plus for narrative-aware beats; B1 used length-equal-split."
}

const stage05SystemPrompt = `浣犳槸灏忚鈫掓极鍓у垎闆嗚鍒掍笓瀹躲€傝涓烘瘡闆嗚璁′笁骞曡妭鎷嶉鏋讹紙setup/confrontation/climax锛夛紝杈撳嚭涓ユ牸 JSON锛?
{
  "episode_plans": [
    {
      "episode": 1,
      "title": "绗琋绔?绔犺妭鍚?,
      "beats": [
        {"label": "setup",         "text": "寮€绡囬摵闄堬紙20-60瀛楋級", "char_count": 35},
        {"label": "confrontation", "text": "鍐茬獊瀵规姉锛?0-60瀛楋級", "char_count": 42},
        {"label": "climax",        "text": "楂樻疆/閽╁瓙锛?0-60瀛楋級", "char_count": 38}
      ],
      "emotion_intensity": 4,
      "core_conflict": "鏈泦鏍稿績鐭涚浘鐨勪竴鍙ヨ瘽锛?5-30瀛楋級"
    }
  ],
  "total_episodes": 4
}

瑕佹眰锛?1. 涓ユ牸涓夊箷锛歴etup锛堥摵闄堣鑹?鎯呭锛夆啋 confrontation锛堟牳蹇冨啿绐佺垎鍙戯級鈫?climax锛堥珮娼垨閽╁瓙钀藉湴锛?2. 姣忓箷 text 瀛楁鐢ㄧ敾闈㈠寲璇█鎻忚堪锛堜笉鏄墽鎯呭杩帮級锛岃鐢诲笀/缂栧墽鑳界洿鎺ヨ浆闀滃ご
3. emotion_intensity 1-10 鏁存暟锛?0=鏈€鐖?鏈€铏愶級锛屽崟璋冧笂鍗囨槸甯歌鑺傚浣嗕笉蹇呮鏉?4. core_conflict 鎶撴湰闆嗘渶鏍稿績鐨勬垙鍓х煕鐩撅紙涓嶆槸鐜鎻忓啓锛?5. 涓ユ牸鎸?JSON 杈撳嚭锛屼笉瑕?markdown 鍖呰９`

func callStage05LLM(ctx context.Context, segmentsJSON string, projectKeys map[string]string) (string, string, float64, error) {
	return callLLMWithFallback(ctx, stage05SystemPrompt,
		"灏忚鍒嗛泦鍘熸枃锛歕n\n"+segmentsJSON, projectKeys, string(workflow.Stage05Episode))
}

func parseStage05JSON(raw string) (map[string]interface{}, error) {
	stripped := jsonFenceRe.ReplaceAllString(strings.TrimSpace(raw), "$1")
	stripped = strings.TrimSpace(stripped)
	var data map[string]interface{}
	if err := json.Unmarshal([]byte(stripped), &data); err != nil {
		return nil, fmt.Errorf("parse stage05 JSON: %w (raw first 200 chars: %s)",
			err, raw[:min(200, len(raw))])
	}
	return data, nil
}

func (s *stage05EpisodePlan) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	prev, ok := input.Upstream[workflow.Stage0Script]
	if !ok || !prev.Success {
		return workflow.StageOutput{}, fmt.Errorf("%w: Stage 0 output missing", workflow.ErrInvalidInput)
	}
	// Stage 0 wrote `[]map[string]interface{}` in-process,
	// but after the engine round-trips through JSON the
	// concrete type becomes `[]interface{}` of `map[string]
	// interface{}`. Accept either.
	segs := extractSegmentsAsMapSlice(prev.Data["segments"])
	if len(segs) == 0 {
		return workflow.StageOutput{}, fmt.Errorf("%w: Stage 0 segments empty", workflow.ErrInvalidInput)
	}

	// Build the prompt payload: lightweight summary of each
	// segment so we don't re-paste the full 25k chars. v4
	// passes the full text but per-episode LLM cost would
	// be O(N) for the same context; we cut it.
	lightSegs := make([]map[string]interface{}, 0, len(segs))
	for _, seg := range segs {
		ep, _ := seg["episode"].(int)
		if ep == 0 {
			if ef, ok := seg["episode"].(float64); ok {
				ep = int(ef)
			}
		}
		title, _ := seg["title"].(string)
		text, _ := seg["text"].(string)
		climax, _ := seg["climax_point"].(string)
		hook, _ := seg["hook"].(string)
		// Per-segment text truncated to 1500 chars; climax + hook preserved.
		runes := []rune(text)
		if len(runes) > 1500 {
			text = string(runes[:1500]) + "..."
		}
		lightSegs = append(lightSegs, map[string]interface{}{
			"episode":      ep,
			"title":        title,
			"text":         text,
			"climax_point": climax,
			"hook":         hook,
		})
	}
	segBlob, err := json.Marshal(map[string]interface{}{"segments": lightSegs})
	if err != nil {
		return workflow.StageOutput{}, fmt.Errorf("marshal segments: %w", err)
	}

	model, raw, cost, err := callStage05LLM(ctx, string(segBlob), input.ProjectKeys)
	if err != nil {
		return workflow.StageOutput{}, fmt.Errorf("stage05 LLM: %w", err)
	}
	data, err := parseStage05JSON(raw)
	if err != nil {
		return workflow.StageOutput{}, fmt.Errorf("stage05 LLM output: %w", err)
	}
	log.Printf("stage05 DEBUG: parseStage05JSON data keys=%v", mapKeys(data))
	plansRawAny, plansOk := data["episode_plans"]
	log.Printf("stage05 DEBUG: episode_plans type=%T, ok=%v", plansRawAny, plansOk)
	if plansOk {
		log.Printf("stage05 DEBUG: episode_plans len=%d", reflect.ValueOf(plansRawAny).Len())
		if pr, ok := plansRawAny.([]interface{}); ok && len(pr) > 0 {
			first, _ := pr[0].(map[string]interface{})
			log.Printf("stage05 DEBUG: plan[0] keys=%v", mapKeys(first))
			if beatsAny, hasB := first["beats"]; hasB {
				log.Printf("stage05 DEBUG: plan[0].beats type=%T, len=%d", beatsAny, reflect.ValueOf(beatsAny).Len())
			}
		}
	}

	plansRaw, _ := plansRawAny.([]interface{})
	if len(plansRaw) == 0 {
		return workflow.StageOutput{}, fmt.Errorf("stage05 LLM: no episode_plans in output")
	}

	episodePlans := make([]map[string]interface{}, 0, len(plansRaw))
	for _, pr := range plansRaw {
		pm, _ := pr.(map[string]interface{})
		ep, _ := pm["episode"].(float64)
		title, _ := pm["title"].(string)
		emotion, _ := pm["emotion_intensity"].(float64)
		conflict, _ := pm["core_conflict"].(string)
		beatsRaw, _ := pm["beats"].([]interface{})

		beats := make([]map[string]interface{}, 0, 3)
		for _, br := range beatsRaw {
			bm, _ := br.(map[string]interface{})
			label, _ := bm["label"].(string)
			text, _ := bm["text"].(string)
			cc, _ := bm["char_count"].(float64)
			if cc == 0 {
				cc = float64(len([]rune(text)))
			}
			beats = append(beats, map[string]interface{}{
				"label":      label,
				"text":       text,
				"char_count": int(cc),
			})
		}
		// Pad to 3 beats if model under-delivered (e.g. only 2).
		for len(beats) < 3 {
			beats = append(beats, map[string]interface{}{
				"label":      []string{"setup", "confrontation", "climax"}[len(beats)],
				"text":       "",
				"char_count": 0,
			})
		}

		episodePlans = append(episodePlans, map[string]interface{}{
			"episode":            int(ep),
			"title":              title,
			"beats":              beats,
			"emotion_intensity":  int(emotion),
			"core_conflict":      conflict,
		})
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"episode_plans": episodePlans,
			"total_episodes": len(episodePlans),
			"llm_model":      model,
		},
		Artifacts: []workflow.Artifact{{
			Type: "stage05_raw",
			ID:   "stage05_llm_response",
			Path: raw,
		}},
		CostRMB: cost,
		LLMModel: model,
	}, nil
}

func (s *stage05EpisodePlan) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	checks := []workflow.GateCheck{
		{Name: "has_episode_plans", Weight: 25, Passed: false, Message: "no episode plans"},
		{Name: "three_beats_each", Weight: 25, Passed: false, Message: "some episode missing 3 beats"},
		{Name: "beats_have_text", Weight: 15, Passed: false, Message: "some beats are empty"},
		{Name: "emotion_intensity_set", Weight: 15, Passed: false, Message: "emotion_intensity missing on some episodes"},
		{Name: "core_conflict_set", Weight: 20, Passed: false, Message: "core_conflict missing on some episodes"},
	}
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
	allEmotion := true
	allConflict := true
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
		if _, ok := p["emotion_intensity"]; !ok {
			allEmotion = false
		}
		if c, _ := p["core_conflict"].(string); strings.TrimSpace(c) == "" {
			allConflict = false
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
	checks[3].Passed = allEmotion
	if allEmotion {
		checks[3].Message = "all episodes have emotion_intensity"
	}
	checks[4].Passed = allConflict
	if allConflict {
		checks[4].Message = "all episodes have core_conflict"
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

func (s *stage05EpisodePlan) EstimateCost(input workflow.StageInput) (float64, error) {
	prev, ok := input.Upstream[workflow.Stage0Script]
	if !ok {
		return 0, nil
	}
	segs, _ := prev.Data["segments"].([]map[string]interface{})
	// ~1500 chars 脳 N episodes input, ~600 tokens 脳 3 beats 脳 N output
	eps := len(segs)
	inTokens := float64(eps) * 1500 * 0.7
	outTokens := float64(eps) * 3 * 600
	return inTokens/1000.0*0.002 + outTokens/1000.0*0.006, nil
}

func (s *stage05EpisodePlan) EstimatedDuration(input workflow.StageInput) (int64, error) {
	prev, ok := input.Upstream[workflow.Stage0Script]
	if !ok {
		return 5 * int64(time.Second), nil
	}
	segs, _ := prev.Data["segments"].([]map[string]interface{})
	// 5-10s per episode (sequential LLM calls)
	return int64(len(segs)) * 8 * int64(time.Second), nil
}
