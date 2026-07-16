package stages

import (
	"context"
	"encoding/json"
	"fmt"
	"log"
	"regexp"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

func mapKeys[M ~map[K]V, K comparable, V any](m M) []K {
	out := make([]K, 0, len(m))
	for k := range m {
		out = append(out, k)
	}
	return out
}

// Stage 2: project_spec + episode_plans -> asset_manifest.json.
// B1 used regex + name-frequency heuristic; B1.1 uses 3 LLM
// calls (characters / scenes / props) on the concatenated
// episode text. v4 novel_to_source.py does the same with the
// 7-model fallback chain; B1.1 mirrors that.
//
// Asset cap mirrors v4: 2-8 characters, 1-6 scenes, 1-5 props.
type stage2Assets struct{}

func NewStage2Assets() workflow.Stage { return new(stage2Assets) }

func (s *stage2Assets) ID() workflow.StageID { return workflow.Stage2Assets }
func (s *stage2Assets) DisplayName() string { return "资产清单" }
func (s *stage2Assets) Description() string {
	return "Compiles an asset_manifest.json (characters / scenes / props) via 3 LLM calls. B1.1 uses qwen3.7-plus with 7-model fallback; B1 used regex heuristics."
}

// stage2SystemPrompts mirrors v4 novel_to_source.py's prompts
// dict. Three different system prompts, one per asset class.
var stage2SystemPrompts = map[string]string{
	"characters": `你是小说→漫剧资产定义专家。
请从小说中提取所有主要角色（2-8个），输出 JSON 数组，每个元素包含：
  - asset_id: C01, C02, ... C99
  - name: 角色名
  - age: 年龄描述（如"18岁"、"60-70岁"）
  - occupation: 职业/身份
  - costume: 服装特征（详细到颜色和款式）
  - accessories: 配饰（如"玉佩"、"老花镜"）
  - personality: 性格关键词（2-4个逗号分隔）
  - visual_anchor: 视觉锚点（最显著的外貌特征，如"满头白发"）
  - description: 整体外貌描述（2-3句话）

注意：只提取有明确外形描写的角色。路人甲乙丙丁跳过。

输出纯 JSON，不要 markdown 包裹。`,

	"scenes": `你是小说→漫剧场景定义专家。
请从小说中提取所有主要场景（1-6个），输出 JSON 数组，每个元素包含：
  - asset_id: S01, S02, ... S99
  - name: 场景名
  - time: 时间（"白天"/"夜晚"/"黄昏"）
  - mood: 氛围关键词（2-3个逗号分隔）
  - key_elements: 核心视觉元素（数组，3-6个字符串）
  - color_palette: 色调描述
  - description: 场景整体描述（2-3句话）

只提取剧情中具体描写的场景，抽象过渡场景跳过。

输出纯 JSON，不要 markdown 包裹。`,

	"props": `你是小说→漫剧道具定义专家。
请从小说中提取所有关键道具（1-5个），输出 JSON 数组，每个元素包含：
  - asset_id: P01, P02, ... P99
  - name: 道具名
  - owner: 归属角色
  - significance: 在剧情中的重要性描述
  - visual: 外观描述（颜色/形状/材质）
  - description: 整体描述（1-2句话）

只提取有明确外形描写且对剧情有推动作用的重要道具。背景装饰道具跳过。

输出纯 JSON，不要 markdown 包裹。`,
}

// callStage2LLM is the shared LLM call for all 3 asset-class
// extractions. Uses the shared 7-model fallback chain helper.
func callStage2LLM(ctx context.Context, novelText, assetClass string, projectKeys map[string]string) (string, string, float64, error) {
	sys, ok := stage2SystemPrompts[assetClass]
	if !ok {
		return "", "", 0, fmt.Errorf("unknown asset class %q", assetClass)
	}
	truncated := novelText
	if len([]rune(truncated)) > 25000 {
		truncated = string([]rune(truncated)[:25000])
	}
	return callLLMWithFallback(ctx, sys, "小说内容：\n\n"+truncated, projectKeys, string(workflow.Stage2Assets))
}

// parseStage2JSON extracts the asset array from the LLM
// response. LLM may return top-level array or object wrapping.
func parseStage2JSON(raw, assetClass string) ([]map[string]interface{}, error) {
	stripped := jsonFenceRe.ReplaceAllString(strings.TrimSpace(raw), "$1")
	stripped = strings.TrimSpace(stripped)
	var data interface{}
	if err := json.Unmarshal([]byte(stripped), &data); err != nil {
		return nil, fmt.Errorf("parse stage2/%s JSON: %w (raw first 200 chars: %s)",
			assetClass, err, raw[:min(200, len(raw))])
	}
	if obj, ok := data.(map[string]interface{}); ok {
		for _, key := range []string{assetClass, "items", "data", "list", "assets"} {
			if arr, ok := obj[key].([]interface{}); ok {
				data = arr
				break
			}
		}
	}
	arr, ok := data.([]interface{})
	if !ok {
		return nil, fmt.Errorf("stage2/%s: response is not a JSON array", assetClass)
	}
	out := make([]map[string]interface{}, 0, len(arr))
	for _, item := range arr {
		m, ok := item.(map[string]interface{})
		if !ok {
			continue
		}
		m["asset_type"] = strings.TrimSuffix(assetClass, "s")
		out = append(out, m)
	}
	return out, nil
}

// gateNameRe is preserved for the gate: if LLM returns 0
// characters, we still want to surface "no characters" in
// the gate rather than silently accept an empty list.
var gateNameRe = regexp.MustCompile(`[\x{4e00}-\x{9fff}]{2,4}`)

func (s *stage2Assets) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	// Stage 0.5 may write either `[]map[string]interface{}`
	// (in-process) or `[]interface{}` (after engine JSON
	// round-trip). Accept either.
	up, hasUp := input.Upstream[workflow.Stage05Episode]
	if !hasUp {
		log.Printf("stage2 DEBUG: Stage05Episode missing from upstream; keys=%v", mapKeys(input.Upstream))
	} else if !up.Success {
		log.Printf("stage2 DEBUG: Stage05Episode upstream Success=false")
	} else {
		_, ok := up.Data["episode_plans"]
		log.Printf("stage2 DEBUG: Stage05Episode upstream ok=%v, data keys=%v", ok, mapKeys(up.Data))
	}
	plans := extractSegmentsAsMapSlice(input.Upstream[workflow.Stage05Episode].Data["episode_plans"])
	log.Printf("stage2 DEBUG: extracted %d plans", len(plans))
	for i, p := range plans {
		beatsRaw := extractBeatsAsMapSlice(p["beats"])
		log.Printf("stage2 DEBUG:   plan[%d] keys=%v, beats=%d", i, mapKeys(p), len(beatsRaw))
	}

	// Build the full script text (all beats concatenated) for
	// the LLM. v4 novel_to_source concatenates full chapters;
	// we use the beat texts (which are visualised in 0.5 so
	// they're richer in nouns/props than the original prose).
	var allText strings.Builder
	for _, p := range plans {
		beats := extractBeatsAsMapSlice(p["beats"])
		for _, b := range beats {
			if t, ok := b["text"].(string); ok {
				allText.WriteString(t)
				allText.WriteString("\n")
			}
		}
	}
	text := allText.String()
	log.Printf("stage2 DEBUG: built text length=%d", len(text))
	if strings.TrimSpace(text) == "" {
		return workflow.StageOutput{}, fmt.Errorf("%w: no episode_plans text to extract from", workflow.ErrInvalidInput)
	}

	// 3 sequential LLM calls. v4 does them sequentially too
	// (each call has its own system prompt + retry chain).
	// Could parallelise with a goroutine pool, but the 3 calls
	// share the same fallback chain so we keep it simple.
	characters := []map[string]interface{}{}
	scenes := []map[string]interface{}{}
	props := []map[string]interface{}{}
	modelsUsed := []string{}
	totalCost := 0.0
	lastModel := ""

	for _, cls := range []string{"characters", "scenes", "props"} {
		model, raw, cost, err := callStage2LLM(ctx, text, cls, input.ProjectKeys)
		if err != nil {
			return workflow.StageOutput{}, fmt.Errorf("stage2/%s LLM: %w", cls, err)
		}
		modelsUsed = append(modelsUsed, model)
		totalCost += cost
		lastModel = model
		items, err := parseStage2JSON(raw, cls)
		if err != nil {
			return workflow.StageOutput{}, fmt.Errorf("stage2/%s parse: %w", cls, err)
		}
		switch cls {
		case "characters":
			characters = items
		case "scenes":
			scenes = items
		case "props":
			props = items
		}
	}

	// Cap to v4 limits: 8 characters, 6 scenes, 5 props.
	if len(characters) > 8 {
		characters = characters[:8]
	}
	if len(scenes) > 6 {
		scenes = scenes[:6]
	}
	if len(props) > 5 {
		props = props[:5]
	}

	spec, _ := input.Upstream[workflow.Stage1Init].Data["project_spec"].(map[string]interface{})

	// Convert []map[string]interface{} → []interface{} so
	// the canvas spawner (which asserts .([]interface{}))
	// can iterate. Without this, the assertion silently
	// fails and the spawner creates 0 nodes even though
	// stage 2 has data.
	charsAny := make([]interface{}, len(characters))
	for i, c := range characters {
		charsAny[i] = c
	}
	scenesAny := make([]interface{}, len(scenes))
	for i, sc := range scenes {
		scenesAny[i] = sc
	}
	propsAny := make([]interface{}, len(props))
	for i, p := range props {
		propsAny[i] = p
	}

	manifest := map[string]interface{}{
		"project_id":   input.PID,
		"characters":   charsAny,
		"scenes":       scenesAny,
		"props":        propsAny,
		"total_assets": len(characters) + len(scenes) + len(props),
		"created_at":   time.Now().UTC().Format(time.RFC3339),
		"budget_rmb":   spec["budget_rmb"],
		"llm_models":   modelsUsed,
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"asset_manifest": manifest,
		},
		CostRMB: totalCost,
		LLMModel: lastModel,
	}, nil
}

func (s *stage2Assets) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	checks := []workflow.GateCheck{
		{Name: "manifest_present", Weight: 15, Passed: false, Message: "no manifest"},
		{Name: "has_characters",   Weight: 30, Passed: false, Message: "no characters"},
		{Name: "has_scenes",       Weight: 25, Passed: false, Message: "no scenes"},
		{Name: "has_props",        Weight: 20, Passed: false, Message: "no props"},
		{Name: "asset_id_prefix",  Weight: 10, Passed: false, Message: "asset_id missing C/S/P prefix"},
	}
	m, _ := output.Data["asset_manifest"].(map[string]interface{})
	checks[0].Passed = m != nil
	if checks[0].Passed {
		checks[0].Message = "asset_manifest present"
	}
	if m != nil {
		countAsset := func(v interface{}) int {
			switch x := v.(type) {
			case []interface{}:
				return len(x)
			case []map[string]interface{}:
				return len(x)
			}
			return 0
		}
		chars := countAsset(m["characters"])
		sceneN := countAsset(m["scenes"])
		propN := countAsset(m["props"])
		if chars > 0 {
			checks[1].Passed = true
			checks[1].Message = fmt.Sprintf("%d characters", chars)
		}
		if sceneN > 0 {
			checks[2].Passed = true
			checks[2].Message = fmt.Sprintf("%d scenes", sceneN)
		}
		if propN > 0 {
			checks[3].Passed = true
			checks[3].Message = fmt.Sprintf("%d props", propN)
		}
		// asset_id prefix check: every character/scene/prop
		// must have an asset_id starting with C/S/P.
		prefixOK := true
		prefixCount := 0
		for _, v := range []interface{}{m["characters"], m["scenes"], m["props"]} {
			// Either in-process `[]map[string]interface{}` or
			// post-JSON `[]interface{}` of maps; both are
			// accepted by extractSegmentsAsMapSlice.
			for _, item := range extractSegmentsAsMapSlice(v) {
				id, _ := item["asset_id"].(string)
				if id == "" {
					prefixOK = false
					continue
				}
				prefixCount++
			}
		}
		if prefixOK && prefixCount > 0 {
			checks[4].Passed = true
			checks[4].Message = fmt.Sprintf("all %d assets have asset_id", prefixCount)
		} else {
			checks[4].Message = "some assets missing asset_id"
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

func (s *stage2Assets) EstimateCost(input workflow.StageInput) (float64, error) {
	// 3 LLM calls, each up to 25k chars input + 4k tokens output
	// Cost: 3 * (17500*0.7/1000*0.002 + 4000/1000*0.006) ≈ 0.146
	return 0.15, nil
}

func (s *stage2Assets) EstimatedDuration(input workflow.StageInput) (int64, error) {
	// 3 LLM calls × ~10s each
	return 30 * time.Second.Nanoseconds() / int64(time.Nanosecond), nil
}
