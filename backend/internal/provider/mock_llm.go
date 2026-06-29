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
	"regexp"
	"strings"
	"time"
)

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

// Generate returns a deterministic canned response that
// matches the calling stage's expected shape. Detected
// from the system prompt keyword: "分集结构" → chapter
// split; "三幕节拍" → episode plan; "资产定义" → asset
// extraction (one of characters/scenes/props).
func (m *mockLLM) Generate(ctx context.Context, req GenerationRequest) (GenerationResponse, error) {
	start := time.Now()
	sys, _ := req.Extra["system"].(string)
	prompt := extractUserPrompt(req.Prompt)

	var text string
	switch {
	case strings.Contains(sys, "分集结构"):
		text = chapterSplitMock(prompt)
	case strings.Contains(sys, "三幕节拍"):
		text = episodePlanMock(prompt)
	case strings.Contains(sys, "角色"):
		text = assetExtractMock(prompt, "characters")
	case strings.Contains(sys, "场景"):
		text = assetExtractMock(prompt, "scenes")
	case strings.Contains(sys, "道具"):
		text = assetExtractMock(prompt, "props")
	default:
		// Unknown system prompt — echo with a marker
		echo := prompt
		if len(echo) > 80 {
			echo = echo[:80] + "..."
		}
		text = fmt.Sprintf("[mock-%s] %s", m.model, echo)
		if rf, ok := req.Extra["response_format"].(string); ok && rf == "json_object" {
			text = fmt.Sprintf(`{"mock":true,"model":"%s","echo":%q}`, m.model, echo)
		}
	}
	text = strings.TrimSpace(text)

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
