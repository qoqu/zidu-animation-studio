// mock_llm.go provides a mock LLM provider for tests, CI,
// and offline dev. The real DashScope qwen3.7-plus requires
// a non-free-tier API key; the mock returns task-shaped
// canned responses so the workflow can run end-to-end
// without burning budget.
//
// The mock inspects the system prompt to decide which task
// the caller wants (chapter split / episode plan / asset
// extraction) and emits a deterministic JSON object that
// matches the shape the caller is parsing. The chapter
// split mock uses simple regex over "第N章"/"第N回" markers
// in the user prompt; the episode plan mock splits each
// segment into 3 equal beats; the asset extraction mock
// harvests Chinese-looking names from the prompt and
// produces a 5-character / 3-scene / 2-prop manifest.
//
// Real LLM output is much richer (deep visual anchor
// descriptions, climax_point nuance, etc). The mock is a
// shape placeholder, not a quality placeholder.
package provider

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"regexp"
	"strings"
	"time"
)

func min(a, b int) int {
	if a < b {
		return a
	}
	return b
}

type mockLLM struct {
	model string
}

func NewMockLLM(model string) *mockLLM {
	return &mockLLM{model: model}
}

func (m *mockLLM) Name() string       { return Key(TypeLLM, "mock", m.model) }
func (m *mockLLM) Type() ProviderType { return TypeLLM }
func (m *mockLLM) Vendor() string     { return "mock" }
func (m *mockLLM) Model() string      { return m.model }

func (m *mockLLM) Capabilities() []Capability {
	return []Capability{CapChat}
}

func (m *mockLLM) HasCapability(cap Capability) bool {
	return cap == CapChat
}

func (m *mockLLM) HealthCheck(ctx context.Context) error {
	return nil
}

// extractUserPrompt strips the "小说内容：\n\n" prefix that
// every stage's user prompt starts with.
func extractUserPrompt(p string) string {
	if idx := strings.Index(p, "\n\n"); idx >= 0 {
		return p[idx+2:]
	}
	return p
}

// chapterSplitMock implements Stage 0 fallback segmentation.
// It scans for "第N章" / "第N回" / "Chapter N" markers in the
// source text and emits one segment per chapter. The title
// captures the whole header line (e.g. "第一章 落魄少年");
// the body is everything from the end of the header up to
// the next chapter marker. If no marker is found, returns
// one segment with the whole text.
func chapterSplitMock(text string) string {
	// Match the chapter marker + the rest of the same line
	// (non-greedy) as the title. This gives us "第一章 落魄
	// 少年" instead of just "第一章".
	chapterRe := regexp.MustCompile(`(?m)^(第[一二三四五六七八九十百千]+[章回]|Chapter\s+\d+)[　\s]*([^\n]*)$`)
	matches := chapterRe.FindAllStringSubmatchIndex(text, -1)
	type seg struct {
		Episode int
		Title   string
		Text    string
	}
	var segs []seg
	if len(matches) == 0 {
		segs = append(segs, seg{Episode: 1, Title: "全篇", Text: strings.TrimSpace(text)})
	} else {
		for i, m := range matches {
			// Title is the entire header line (group 0)
			titleStart, titleEnd := m[0], m[1]
			// Body starts after the header line
			bodyStart := titleEnd
			bodyEnd := len(text)
			if i+1 < len(matches) {
				bodyEnd = matches[i+1][0]
			}
			title := strings.TrimSpace(text[titleStart:titleEnd])
			// If group 2 captured a name, append it. Note:
			// m[4]/m[5] are the start/end of group 2 in
			// FindAllStringSubmatchIndex. Group 2 is the
			// chapter name (e.g. "落魄少年").
			if m[4] >= 0 && m[5] > m[4] {
				name := strings.TrimSpace(text[m[4]:m[5]])
				if name != "" {
					title = title + " " + name
				}
			}
			segs = append(segs, seg{
				Episode: i + 1,
				Title:   title,
				Text:    strings.TrimSpace(text[bodyStart:bodyEnd]),
			})
		}
	}
	type out struct {
		Episode     int    `json:"episode"`
		Title       string `json:"title"`
		Text        string `json:"text"`
		CharCount   int    `json:"char_count"`
		ClimaxPoint string `json:"climax_point"`
		Hook        string `json:"hook"`
	}
	var outSegs []out
	totalChars := 0
	for _, s := range segs {
		body := s.Text
		if len([]rune(body)) > 1500 {
			runes := []rune(body)
			body = string(runes[:1500]) + "..."
		}
		cc := len([]rune(s.Text))
		totalChars += cc
		outSegs = append(outSegs, out{
			Episode:     s.Episode,
			Title:       s.Title,
			Text:        body,
			CharCount:   cc,
			ClimaxPoint: fmt.Sprintf("[mock] 本集核心冲突点 (%s)", s.Title),
			Hook:        fmt.Sprintf("[mock] 本集结尾钩子 (%s)", s.Title),
		})
	}
	wrapped := map[string]interface{}{
		"segments":       outSegs,
		"total_episodes": len(outSegs),
		"total_chars":    totalChars,
		"_mock":          true,
	}
	b, _ := json.Marshal(wrapped)
	return string(b)
}

// episodePlanMock implements Stage 0.5 fallback. Splits the
// (concatenated) user prompt into roughly 3 equal beats
// per "episode" (the prompt is a JSON blob containing
// segments, but for the mock we treat the whole thing as
// 1 episode of 3 equal beats — Stage 0.5 callers run
// EpisodePlan per project so this matches B1's behaviour
// of 1 episode in the mock case).
func episodePlanMock(text string) string {
	// Try to detect how many episodes the input suggests
	// (count "episode": N entries if it's the segments JSON)
	epRe := regexp.MustCompile(`"episode":\s*\d+`)
	matches := epRe.FindAllString(text, -1)
	epCount := len(matches)
	if epCount == 0 {
		epCount = 1
	}
	type beat struct {
		Label     string `json:"label"`
		Text      string `json:"text"`
		CharCount int    `json:"char_count"`
	}
	type plan struct {
		Episode           int    `json:"episode"`
		Title             string `json:"title"`
		Beats             []beat `json:"beats"`
		EmotionIntensity  int    `json:"emotion_intensity"`
		CoreConflict      string `json:"core_conflict"`
	}
	plans := make([]plan, epCount)
	for i := 0; i < epCount; i++ {
		plans[i] = plan{
			Episode: i + 1,
			Title:   fmt.Sprintf("[mock] 第%d集", i+1),
			Beats: []beat{
				{Label: "setup", Text: "[mock] 开篇铺陈角色与情境", CharCount: 12},
				{Label: "confrontation", Text: "[mock] 核心冲突爆发, 人物立场对立", CharCount: 16},
				{Label: "climax", Text: "[mock] 高潮或钩子落地, 引发下一步", CharCount: 15},
			},
			EmotionIntensity: 4 + i,
			CoreConflict:     fmt.Sprintf("[mock] 第%d集核心矛盾", i+1),
		}
	}
	wrapped := map[string]interface{}{
		"episode_plans": plans,
		"total_episodes": epCount,
		"_mock":          true,
	}
	b, _ := json.Marshal(wrapped)
	return string(b)
}

// assetExtractMock implements Stage 2 fallback for one
// asset class. It harvests Chinese-looking 2-4 char tokens
// from the user prompt and emits a manifest of the right
// shape for that class.
func assetExtractMock(text, assetClass string) string {
	// Re-use the gate's chinese-name regex
	nameRe := regexp.MustCompile(`[\x{4e00}-\x{9fff}]{2,4}`)
	candidates := nameRe.FindAllString(text, -1)
	// Dedup
	seen := map[string]bool{}
	uniq := []string{}
	for _, n := range candidates {
		if !seen[n] && len(uniq) < 10 {
			seen[n] = true
			uniq = append(uniq, n)
		}
	}
	var items []map[string]interface{}
	switch assetClass {
	case "characters":
		limit := 5
		if len(uniq) < limit {
			limit = len(uniq)
		}
		for i := 0; i < limit; i++ {
			items = append(items, map[string]interface{}{
				"asset_id":      fmt.Sprintf("C%02d", i+1),
				"name":          uniq[i],
				"age":           "[mock] 18-25",
				"occupation":    "[mock] 修士",
				"costume":       "[mock] 玄青色长袍",
				"accessories":   "[mock] 玉佩一枚",
				"personality":   "[mock] 冷静、坚韧",
				"visual_anchor": "[mock] 剑眉星目",
				"description":   fmt.Sprintf("[mock] 角色 %s 的整体外貌描述。", uniq[i]),
			})
		}
	case "scenes":
		limit := 3
		if len(uniq) < limit {
			limit = len(uniq)
		}
		for i := 0; i < limit; i++ {
			items = append(items, map[string]interface{}{
				"asset_id":      fmt.Sprintf("S%02d", i+1),
				"name":          fmt.Sprintf("场景_%s", uniq[i]),
				"time":          "白天",
				"mood":          "[mock] 紧张, 神秘",
				"key_elements":  []string{"[mock] 古树", "[mock] 石案", "[mock] 玉镜"},
				"color_palette": "[mock] 冷青, 暗金",
				"description":   fmt.Sprintf("[mock] 场景 %s 的整体描述。", uniq[i]),
			})
		}
	case "props":
		limit := 2
		if len(uniq) < limit {
			limit = len(uniq)
		}
		for i := 0; i < limit; i++ {
			items = append(items, map[string]interface{}{
				"asset_id":     fmt.Sprintf("P%02d", i+1),
				"name":         uniq[i],
				"owner":        "[mock] 主角",
				"significance": "[mock] 推动剧情的关键道具",
				"visual":       "[mock] 古朴铜绿, 雕花精细",
				"description":  fmt.Sprintf("[mock] 道具 %s 的整体描述。", uniq[i]),
			})
		}
	}
	b, _ := json.Marshal(items)
	return string(b)
}

// storyboardMock builds a 6-panel storyboard (one per
// beat, 2-shot default) for stage 4. Matches the schema
// parseStage4JSON expects: {"panels":[...]} with shot_index,
// beat_index, shot_type, camera, action, dialogue, duration,
// characters_present, scene_hint, notes. Pure mock data —
// real LLM fills real prose based on the beat text.
func storyboardMock(text string) string {
	// Count the beats in the user prompt (lines starting
	// with "  ["). Default to 3 if none found.
	beatCount := 3
	for _, line := range strings.Split(text, "\n") {
		if strings.HasPrefix(strings.TrimSpace(line), "[") {
			beatCount++
		}
	}
	if beatCount > 6 {
		beatCount = 6
	}
	if beatCount < 1 {
		beatCount = 1
	}
	panels := make([]map[string]interface{}, 0, beatCount*2)
	idx := 1
	for b := 0; b < beatCount; b++ {
		// 2 panels per beat (a setup + a beat close).
		for k := 0; k < 2; k++ {
			shotType := "establishing"
			camera := "static"
			if k == 1 {
				shotType = "closeup"
				camera = "push_in"
			}
			panels = append(panels, map[string]interface{}{
				"shot_index":         idx,
				"beat_index":         b,
				"shot_type":          shotType,
				"camera":             camera,
				"action":             fmt.Sprintf("[mock] 第 %d 拍镜头 %d：交代 beat %d 的视觉", b+1, k+1, b+1),
				"dialogue":           "",
				"duration":           3,
				"characters_present": []string{"[mock] 主角"},
				"scene_hint":         "[mock] 玄冰宫论道台",
				"notes":              "",
			})
			idx++
		}
	}
	out := map[string]interface{}{"panels": panels}
	b, _ := json.Marshal(out)
	return string(b)
}

// Generate returns a deterministic canned response that
// matches the calling stage's expected shape. Detected
// from the system prompt keyword: "分集结构" → chapter
// split; "三幕节拍" → episode plan; "资产定义" → asset
// extraction (one of characters/scenes/props).
func (m *mockLLM) Generate(ctx context.Context, req GenerationRequest) (GenerationResponse, error) {
	start := time.Now()
	sys, _ := req.Extra["system"].(string)
	prompt := extractUserPrompt(req.Prompt)

	// Primary routing: stage_id injected by callLLMWithFallback.
	// More reliable than the legacy Chinese-keyword matcher because
	// stage system prompts are sometimes stored as GBK bytes.
	stageID, _ := req.Extra["stage_id"].(string)

	var text string
	switch stageID {
	case "stage_0":
		text = chapterSplitMock(prompt)
	case "stage_0_5":
		text = episodePlanMock(prompt)
	case "stage_2_characters":
		text = assetExtractMock(prompt, "characters")
	case "stage_2_scenes":
		text = assetExtractMock(prompt, "scenes")
	case "stage_2_props":
		text = assetExtractMock(prompt, "props")
	case "stage_4":
		text = storyboardMock(prompt)
	default:
		// Order matters: most-specific keyword first. The
		// props system prompt contains "角色" (归属角色),
		// so checking "角色" before "道具" makes every
		// stage 2 call resolve to characters. Use the user
		// prompt keyword (which has class-specific framing)
		// rather than the system prompt.
		combined := sys + "\n" + prompt
		switch {
		case strings.Contains(sys, "分集结构"):
			text = chapterSplitMock(prompt)
		case strings.Contains(sys, "三幕节拍"):
			text = episodePlanMock(prompt)
		case strings.Contains(combined, "道具"):
			text = assetExtractMock(prompt, "props")
		case strings.Contains(combined, "场景"):
			text = assetExtractMock(prompt, "scenes")
		case strings.Contains(combined, "角色"):
			text = assetExtractMock(prompt, "characters")
		}
		if text == "" {
			echo := prompt
			if len(echo) > 80 {
				echo = echo[:80] + "..."
			}
			text = fmt.Sprintf("[mock-%s] %s", m.model, echo)
			if rf, ok := req.Extra["response_format"].(string); ok && rf == "json_object" {
				text = fmt.Sprintf(`{"mock":true,"model":"%s","echo":%q}`, m.model, echo)
			}
		}
	}
	text = strings.TrimSpace(text)
	fmt.Fprintf(os.Stderr, "MOCK_LLM_DEBUG: model=%s sys_match=%q textlen=%d text_first80=%q\n", m.model, sys[:min(40,len(sys))], len(text), text[:min(80,len(text))])

	return GenerationResponse{
		Outputs: []Output{{MimeType: "text/plain"}},
		CostRMB: 0,
		DurationMs: time.Since(start).Milliseconds(),
		RawMeta: map[string]interface{}{
			"model":             m.model,
			"mock":              true,
			"text":              text,
			"prompt_tokens":     len(req.Prompt) / 4,
			"completion_tokens": len(text) / 4,
			"total_tokens":      (len(req.Prompt) + len(text)) / 4,
		},
	}, nil
}

func (m *mockLLM) Close() error { return nil }

// EstimateCost returns 0 (mock providers are free).
func (m *mockLLM) EstimateCost(req GenerationRequest) float64 {
	return 0
}

func init() {
	_ = Register(NewMockLLM("mock-chat"))
}
