// Package stages contains the concrete Stage implementations
// for the v5 14-Stage pipeline. B1 registers Stage 0, 0.5,
// 1, and 2 (the four text-only stages); B2 adds 3a, 3b, 3c,
// 4, 5, 6, 7, 8, 9, 10, 11, 12.
//
// Each stage file is self-contained: it implements workflow.Stage
// and pulls no other state. The Store (workflow.Store) is the
// source of truth for upstream StageOutput; Execute receives
// the merged map of upstream outputs in input.Upstream.
//
// B1.1 (LLM 升级): Stage 0 / 0.5 / 2 全部接 qwen3.7-plus 走
// JSON 模式 + 7 级降级链。Stage 0 一次调用包揽分集 + 高潮段
// + 钩子 (v4 的 0.1a+0.1b 合并); Stage 0.5 一次调用做分集
// 剧情段落 + 情绪曲线; Stage 2 三次调用抽角色/场景/道具
// (v4 0.1c 拆 3 次保证单次 LLM 关注点集中)。
package stages

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"regexp"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 0: novel -> script. Takes raw novel text (params.source_text)
// and splits it into "episode" segments with the help of an LLM.
// B1 used regex chapter detection; B1.1 swaps to qwen3.7-plus
// with a 7-model fallback chain for richer segmentation
// (climax points, hooks per episode, narrative arc).
//
// The LLM call shape:
//
//	system: stage0 script planning prompt (see stage0SystemPrompt)
//	user:   <source_text truncated to 25000 chars>
//	json:   response_format = "json_object"
//	cost:   ~0.005-0.020 RMB per 10k characters
//
// On full model-chain failure the stage returns ErrLLMUnavailable
// (wrapping ErrInvalidInput) so the verify script can see the
// red state. We do NOT silently fall back to regex — that would
// hide a real LLM outage from the user.
type stage0Script struct{}

func NewStage0Script() workflow.Stage { return &stage0Script{} }

func (s *stage0Script) ID() workflow.StageID  { return workflow.Stage0Script }
func (s *stage0Script) DisplayName() string  { return "小说→剧本" }
func (s *stage0Script) Description() string {
	return "Splits raw novel text into per-episode script segments with LLM-driven climax/hook tagging. B1.1 uses qwen3.7-plus with 7-model fallback; earlier commits used regex."
}

// stage0SystemPrompt is the LLM system prompt for Stage 0.
// Kept identical in spirit to v4's adapt_novel.py 0.1a/0.1b
// combined prompt, condensed to fit qwen3.7-plus's preferred
// instruction style. The model must reply with strict JSON.
const stage0SystemPrompt = `你是小说→漫剧剧本结构化专家。请从提供的小说正文里提取分集结构，输出严格 JSON：

{
  "segments": [
    {
      "episode": 1,
      "title": "第N章 章节名",
      "text": "该集对应的原文（清洗过，保留核心情节）",
      "char_count": 1234,
      "climax_point": "本集核心冲突的一句话概括（20-40字）",
      "hook": "本集结尾的钩子（一句话，30字内，制造悬念/反转/危机）"
    }
  ],
  "total_episodes": 4,
  "total_chars": 5678
}

要求：
1. 按章节切分（识别"第X章""第X回""Chapter N"等标记），每章对应一集
2. 抽每集的核心冲突（climax_point）—— 读者最爽/最虐的那个点
3. 写每集结尾钩子（hook）—— 让观众想看下一集
4. 严格按 JSON 输出，不要 markdown 包裹，不要任何解释文字
5. text 字段保留原文核心情节（去掉环境/心理铺陈），每集 200-1500 字
6. 没识别到章节则把整篇当一集，title = "全篇"`

// stage0LLMFallbackChain re-exports the shared 7-model chain
// for code that imports this file directly. See llm_helper.go
// for the canonical declaration.
var stage0LLMFallbackChain = llmFallbackChain

// callStage0LLM walks the shared 7-model fallback chain
// (see llm_helper.go). Returns (modelName, text, cost, nil)
// on success. Falls through to mock if all real models fail.
func callStage0LLM(ctx context.Context, sourceText string, projectKeys map[string]string) (string, string, float64, error) {
	truncated := sourceText
	if len([]rune(truncated)) > 25000 {
		truncated = string([]rune(truncated)[:25000])
	}
	return callLLMWithFallback(ctx, stage0SystemPrompt,
		fmt.Sprintf("小说内容：\n\n%s", truncated), projectKeys, string(workflow.Stage0Script))
}

// stripJSONFence removes the optional ```json ... ``` wrapper
// some LLMs add even with response_format=json_object. v4 used
// the same regex; we mirror it.
var jsonFenceRe = regexp.MustCompile(`(?s)^` + "```" + `(?:json)?\s*\n(.*?)\n` + "```" + `\s*$`)

func parseStage0JSON(raw string) (map[string]interface{}, error) {
	stripped := jsonFenceRe.ReplaceAllString(strings.TrimSpace(raw), "$1")
	stripped = strings.TrimSpace(stripped)
	var data map[string]interface{}
	if err := json.Unmarshal([]byte(stripped), &data); err != nil {
		return nil, fmt.Errorf("parse stage0 JSON: %w (raw first 200 chars: %s)",
			err, raw[:min(200, len(raw))])
	}
	return data, nil
}

func min(a, b int) int {
	if a < b {
		return a
	}
	return b
}

func (s *stage0Script) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	text, _ := input.Params["source_text"].(string)
	if text == "" {
		return workflow.StageOutput{}, fmt.Errorf("%w: source_text required", workflow.ErrInvalidInput)
	}

	model, raw, cost, err := callStage0LLM(ctx, text, input.ProjectKeys)
	if err != nil {
		return workflow.StageOutput{}, fmt.Errorf("stage0 LLM: %w", err)
	}
	data, err := parseStage0JSON(raw)
	if err != nil {
		return workflow.StageOutput{}, fmt.Errorf("stage0 LLM output: %w", err)
	}

	segsRaw, _ := data["segments"].([]interface{})
	if len(segsRaw) == 0 {
		return workflow.StageOutput{}, fmt.Errorf("stage0 LLM: no segments in output")
	}

	segments := make([]map[string]interface{}, 0, len(segsRaw))
	totalChars := 0
	for i, sr := range segsRaw {
		sm, _ := sr.(map[string]interface{})
		ep, _ := sm["episode"].(float64)
		title, _ := sm["title"].(string)
		body, _ := sm["text"].(string)
		climax, _ := sm["climax_point"].(string)
		hook, _ := sm["hook"].(string)
		charCount, _ := sm["char_count"].(float64)
		if charCount == 0 {
			charCount = float64(len([]rune(body)))
		}
		segments = append(segments, map[string]interface{}{
			"episode":      int(ep),
			"title":        title,
			"text":         body,
			"char_count":   int(charCount),
			"climax_point": climax,
			"hook":         hook,
			"index":        i, // preserve model order
		})
		totalChars += int(charCount)
	}

	// Stable re-sort by episode in case model returned
	// out of order. v4 novel_to_source does the same.
	// Insertion sort: segments length is small (≤ 200).
	for i := 1; i < len(segments); i++ {
		for j := i; j > 0 && segments[j-1]["episode"].(int) > segments[j]["episode"].(int); j-- {
			segments[j-1], segments[j] = segments[j], segments[j-1]
		}
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"segments":       segments,
			"total_episodes": len(segments),
			"total_chars":    totalChars,
			"llm_model":      model,
		},
		Artifacts: []workflow.Artifact{{
			Type: "stage0_raw",
			ID:   "stage0_llm_response",
			Path: raw, // keep raw for audit
		}},
		CostRMB: cost,
		LLMModel: model,
	}, nil
}

func (s *stage0Script) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	checks := []workflow.GateCheck{
		{Name: "has_segments", Weight: 25, Passed: false, Message: "no segments produced"},
		{Name: "non_empty_text", Weight: 25, Passed: false, Message: "all segments are empty"},
		{Name: "min_total_chars", Weight: 20, Passed: false, Message: "total chars < 50"},
		{Name: "climax_per_episode", Weight: 15, Passed: false, Message: "some episodes missing climax_point"},
		{Name: "hook_per_episode", Weight: 15, Passed: false, Message: "some episodes missing hook"},
	}
	segs, _ := output.Data["segments"].([]map[string]interface{})
	if segs == nil {
		// Try []interface{} (JSON round-trip case)
		if rawSegs, ok := output.Data["segments"].([]interface{}); ok {
			for _, rs := range rawSegs {
				if sm, ok := rs.(map[string]interface{}); ok {
					segs = append(segs, sm)
				}
			}
		}
	}
	checks[0].Passed = len(segs) > 0
	if checks[0].Passed {
		checks[0].Message = fmt.Sprintf("%d segments", len(segs))
	}
	nonEmpty := 0
	totalChars := 0
	climaxOK := 0
	hookOK := 0
	for _, seg := range segs {
		t, _ := seg["text"].(string)
		if strings.TrimSpace(t) != "" {
			nonEmpty++
		}
		switch c := seg["char_count"].(type) {
		case int:
			totalChars += c
		case float64:
			totalChars += int(c)
		}
		if cp, _ := seg["climax_point"].(string); strings.TrimSpace(cp) != "" {
			climaxOK++
		}
		if hk, _ := seg["hook"].(string); strings.TrimSpace(hk) != "" {
			hookOK++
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
	checks[3].Passed = climaxOK == len(segs) && len(segs) > 0
	if checks[3].Passed {
		checks[3].Message = fmt.Sprintf("all %d episodes have climax_point", len(segs))
	}
	checks[4].Passed = hookOK == len(segs) && len(segs) > 0
	if checks[4].Passed {
		checks[4].Message = fmt.Sprintf("all %d episodes have hook", len(segs))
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
	fmt.Fprintf(os.Stderr, "STAGE0_GATE: score=%.0f pass=%v segs=%d nonEmpty=%d totalChars=%d climaxOK=%d hookOK=%d\n",
		float64(score), pass, len(segs), nonEmpty, totalChars, climaxOK, hookOK)
	for _, c := range checks {
		fmt.Fprintf(os.Stderr, "STAGE0_GATE:   check=%-22s weight=%-3d passed=%v msg=%s\n", c.Name, c.Weight, c.Passed, c.Message)
	}
	return workflow.GateResult{Pass: pass, Score: float64(score), Details: checks}, nil
}

func (s *stage0Script) EstimateCost(input workflow.StageInput) (float64, error) {
	text, _ := input.Params["source_text"].(string)
	runes := len([]rune(text))
	// qwen3.7-plus: 0.002/0.006 RMB per 1k tokens. rough:
	// 1 char ≈ 0.7 token for Chinese. Estimate input + output
	// at 6000 tokens output max (3k segments + climax + hook).
	inTokens := float64(runes) * 0.7
	outTokens := 6000.0
	cost := inTokens/1000.0*0.002 + outTokens/1000.0*0.006
	return cost, nil
}

func (s *stage0Script) EstimatedDuration(input workflow.StageInput) (int64, error) {
	// LLM call wall-clock: 5-15s typical
	return 10 * time.Second.Nanoseconds() / int64(time.Nanosecond), nil
}
