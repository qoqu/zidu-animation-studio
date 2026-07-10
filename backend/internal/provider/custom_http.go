// custom_http.go is the "custom HTTP provider" — a dynamic provider
// that sends requests to any OpenAI-compatible image/video API
// endpoint using user-supplied URL, Key, Model, and extra JSON.
//
// It is NOT registered in the init() registry because it has no
// fixed identity — each call constructs a fresh instance from the
// node's API settings. The generate_handler creates it on-the-fly
// when params.api_preset is set.
//
// Supported request modes (matching the fox presets):
//
//   image_generation      — POST /v1/images/generations (OpenAI compat)
//   video_task            — POST /v1/videos or /v1/video/generations,
//                           then poll GET /{task_id} until done
//   agnes_image_generation — same as image_generation but different
//                           response shape (data[].url inside extra_body)
//   agnes_video_task       — same as video_task but agnes response shape
//   ai666_video_task       — /v1/videos with content + metadata format
//
// The provider is best-effort: it does not retry (the generate
// handler's 5-min context cap is the only timeout). Errors are
// surfaced as ErrUpstream with the HTTP status + body snippet.
package provider

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"strings"
	"time"
)

// CustomHTTPConfig holds the user-supplied API settings from the
// node's params field. All fields are optional except APIURL and
// Model.
type CustomHTTPConfig struct {
	APIURL             string
	APIKey             string
	Model              string
	RequestMode        string // image_generation | video_task | agnes_image_generation | agnes_video_task | ai666_video_task | llm_chat
	Quality            string // e.g. "1024x1024" or "720p"
	Ratio              string // e.g. "16:9"
	ExtraJSON          string // raw JSON string merged into request body
	SeedanceInputMode  string // "reference" | "first_last" (video only)
	ReferenceImages    []string
	Prompt             string
	TypeOverride       ProviderType // TypeImage for image/video modes, TypeLLM for llm_chat. If empty, auto-detected.
}

// customHTTPProvider implements the Provider interface for dynamic
// HTTP calls. It is constructed per-request, not registered.
type customHTTPProvider struct {
	cfg CustomHTTPConfig
	cli *http.Client
}

// NewCustomHTTP creates a one-shot provider for the given config.
// The caller is expected to call Generate exactly once; the provider
// is not safe for reuse after Close.
func NewCustomHTTP(cfg CustomHTTPConfig) Provider {
	// Auto-detect type from request mode if not set
	if cfg.TypeOverride == "" {
		if cfg.RequestMode == "llm_chat" {
			cfg.TypeOverride = TypeLLM
		} else {
			cfg.TypeOverride = TypeImage
		}
	}
	return &customHTTPProvider{
		cfg: cfg,
		cli: &http.Client{Timeout: 4 * time.Minute},
	}
}

func (c *customHTTPProvider) Name() string       { return "custom:http:" + c.cfg.Model }
func (c *customHTTPProvider) Type() ProviderType { return c.cfg.TypeOverride }
func (c *customHTTPProvider) Vendor() string     { return "custom" }
func (c *customHTTPProvider) Model() string      { return c.cfg.Model }
func (c *customHTTPProvider) Capabilities() []Capability {
	if c.cfg.TypeOverride == TypeLLM {
		return []Capability{CapChat}
	}
	return []Capability{CapText2Image}
}
func (c *customHTTPProvider) HasCapability(cap Capability) bool {
	if c.cfg.TypeOverride == TypeLLM {
		return cap == CapChat
	}
	return cap == CapText2Image || cap == CapI2V
}
func (c *customHTTPProvider) HealthCheck(ctx context.Context) error { return nil }
func (c *customHTTPProvider) Close() error                            { return nil }
func (c *customHTTPProvider) EstimateCost(req GenerationRequest) float64 { return 0 }

// Generate dispatches to the right sub-handler based on RequestMode.
func (c *customHTTPProvider) Generate(ctx context.Context, req GenerationRequest) (GenerationResponse, error) {
	start := time.Now()

	// Merge config prompt with request prompt (request wins if non-empty)
	prompt := c.cfg.Prompt
	if req.Prompt != "" {
		prompt = req.Prompt
	}
	// Merge reference images
	refImgs := c.cfg.ReferenceImages
	if len(req.ReferenceImages) > 0 {
		refImgs = req.ReferenceImages
	}

	var resp GenerationResponse
	var err error

	switch c.cfg.RequestMode {
	case "llm_chat":
		resp, err = c.doLLMChat(ctx, prompt, req.Extra)
	case "llm_anthropic":
		resp, err = c.doLLMAnthropic(ctx, prompt, req.Extra)
	case "image_generation":
		resp, err = c.doImageGeneration(ctx, prompt, refImgs)
	case "agnes_image_generation":
		resp, err = c.doAgnesImage(ctx, prompt, refImgs)
	case "video_task":
		resp, err = c.doVideoTask(ctx, prompt, refImgs, "volces")
	case "agnes_video_task":
		resp, err = c.doVideoTask(ctx, prompt, refImgs, "agnes")
	case "ai666_video_task":
		resp, err = c.doVideoTask(ctx, prompt, refImgs, "ai666")
	default:
		// Default to image_generation for unknown modes
		resp, err = c.doImageGeneration(ctx, prompt, refImgs)
	}

	resp.DurationMs = time.Since(start).Milliseconds()
	return resp, err
}

// parseExtra merges the extraJson string into the base body map.
// If extraJson is empty or invalid JSON, it's silently skipped.
func parseExtra(extraJSON string, base map[string]interface{}) {
	extraJSON = strings.TrimSpace(extraJSON)
	if extraJSON == "" {
		return
	}
	var extra map[string]interface{}
	if err := json.Unmarshal([]byte(extraJSON), &extra); err != nil {
		return
	}
	for k, v := range extra {
		base[k] = v
	}
}

// doImageGeneration handles OpenAI-compatible /v1/images/generations.
// Supports both text2image (no ref) and i2i (with ref images).
func (c *customHTTPProvider) doImageGeneration(ctx context.Context, prompt string, refImgs []string) (GenerationResponse, error) {
	body := map[string]interface{}{
		"model":          c.cfg.Model,
		"prompt":         prompt,
		"response_format": "url",
	}
	if c.cfg.Quality != "" {
		body["size"] = c.cfg.Quality
	}
	parseExtra(c.cfg.ExtraJSON, body)

	// If reference images are provided, add them as the "image" field
	// (OpenAI gpt-image-1 style) or as a content array.
	if len(refImgs) > 0 {
		// For OpenAI-compatible APIs that accept image references,
		// pass them in the "image" field as an array.
		body["image"] = refImgs
	}

	bodyBytes, _ := json.Marshal(body)

	httpReq, err := http.NewRequestWithContext(ctx, "POST", c.cfg.APIURL, bytes.NewReader(bodyBytes))
	if err != nil {
		return GenerationResponse{}, fmt.Errorf("%w: %v", ErrInvalidRequest, err)
	}
	httpReq.Header.Set("Content-Type", "application/json")
	if c.cfg.APIKey != "" {
		httpReq.Header.Set("Authorization", "Bearer "+c.cfg.APIKey)
	}

	httpResp, err := c.cli.Do(httpReq)
	if err != nil {
		return GenerationResponse{}, fmt.Errorf("%w: %v", ErrUpstream, err)
	}
	defer httpResp.Body.Close()

	raw, _ := io.ReadAll(httpResp.Body)
	if httpResp.StatusCode >= 400 {
		return GenerationResponse{}, fmt.Errorf("%w: status=%d body=%s", ErrUpstream, httpResp.StatusCode, truncate(string(raw), 500))
	}

	// Parse OpenAI-compatible response: {data: [{url: "..."}]}
	var resp struct {
		Data []struct {
			URL      string `json:"url"`
			B64JSON  string `json:"b64_json"`
		} `json:"data"`
		Error *struct {
			Message string `json:"message"`
			Type    string `json:"type"`
		} `json:"error"`
	}
	if err := json.Unmarshal(raw, &resp); err != nil {
		return GenerationResponse{}, fmt.Errorf("%w: unmarshal: %v body=%s", ErrUpstream, err, truncate(string(raw), 200))
	}
	if resp.Error != nil {
		return GenerationResponse{}, fmt.Errorf("%w: %s", ErrUpstream, resp.Error.Message)
	}
	if len(resp.Data) == 0 {
		return GenerationResponse{}, fmt.Errorf("%w: empty data array", ErrUpstream)
	}

	out := GenerationResponse{
		Outputs: []Output{},
		RawMeta: map[string]interface{}{
			"request_mode": "image_generation",
			"model":        c.cfg.Model,
		},
	}
	for _, d := range resp.Data {
		if d.URL != "" {
			out.Outputs = append(out.Outputs, Output{URL: d.URL, MimeType: "image/png"})
		} else if d.B64JSON != "" {
			out.Outputs = append(out.Outputs, Output{URL: "data:image/png;base64," + d.B64JSON, MimeType: "image/png"})
		}
	}
	if len(out.Outputs) == 0 {
		return GenerationResponse{}, fmt.Errorf("%w: no image url in response", ErrUpstream)
	}
	return out, nil
}

// doAgnesImage handles Agnes-specific image generation.
// Response shape: {data: [{url: "..."}]} (same as OpenAI but
// with extra_body wrapper).
func (c *customHTTPProvider) doAgnesImage(ctx context.Context, prompt string, refImgs []string) (GenerationResponse, error) {
	// Agnes uses the same request/response shape as OpenAI images;
	// the difference is in the extraJson (extra_body wrapper).
	// We can reuse doImageGeneration with the Agnes extraJson.
	return c.doImageGeneration(ctx, prompt, refImgs)
}

// doVideoTask handles async video generation APIs that use a
// submit-then-poll pattern. The vendor determines the exact
// request/response shape.
//
//	volces: POST /api/v3/contents/generations/tasks -> {id}, poll GET /tasks/{id}
//	agnes:  POST /v1/videos -> {id}, poll GET /v1/videos/{id}
//	ai666:  POST /v1/videos or /v1/video/generations -> {id}, poll GET /{id}
func (c *customHTTPProvider) doVideoTask(ctx context.Context, prompt string, refImgs []string, vendor string) (GenerationResponse, error) {
	body := c.buildVideoRequestBody(prompt, refImgs, vendor)
	bodyBytes, _ := json.Marshal(body)

	httpReq, err := http.NewRequestWithContext(ctx, "POST", c.cfg.APIURL, bytes.NewReader(bodyBytes))
	if err != nil {
		return GenerationResponse{}, fmt.Errorf("%w: %v", ErrInvalidRequest, err)
	}
	httpReq.Header.Set("Content-Type", "application/json")
	if c.cfg.APIKey != "" {
		httpReq.Header.Set("Authorization", "Bearer "+c.cfg.APIKey)
	}

	httpResp, err := c.cli.Do(httpReq)
	if err != nil {
		return GenerationResponse{}, fmt.Errorf("%w: %v", ErrUpstream, err)
	}
	defer httpResp.Body.Close()

	raw, _ := io.ReadAll(httpResp.Body)
	if httpResp.StatusCode >= 400 {
		return GenerationResponse{}, fmt.Errorf("%w: submit status=%d body=%s", ErrUpstream, httpResp.StatusCode, truncate(string(raw), 500))
	}

	// Extract task ID from submit response
	taskID := extractTaskID(raw, vendor)
	if taskID == "" {
		return GenerationResponse{}, fmt.Errorf("%w: no task id in submit response: %s", ErrUpstream, truncate(string(raw), 300))
	}

	// Poll for completion
	resultURL, err := c.pollVideoTask(ctx, taskID, vendor)
	if err != nil {
		return GenerationResponse{}, err
	}

	return GenerationResponse{
		Outputs: []Output{{URL: resultURL, MimeType: "video/mp4"}},
		RawMeta: map[string]interface{}{
			"request_mode": c.cfg.RequestMode,
			"model":        c.cfg.Model,
			"task_id":      taskID,
			"vendor":       vendor,
		},
	}, nil
}

// buildVideoRequestBody constructs the vendor-specific request body.
func (c *customHTTPProvider) buildVideoRequestBody(prompt string, refImgs []string, vendor string) map[string]interface{} {
	body := map[string]interface{}{
		"model":  c.cfg.Model,
		"prompt": prompt,
	}

	switch vendor {
	case "volces":
		// Volces Seedance: content array + extraJson
		content := []interface{}{}
		// Add reference images as image content items
		for _, img := range refImgs {
			content = append(content, map[string]interface{}{
				"type": "image_url",
				"image_url": map[string]string{"url": img},
			})
		}
		// Add text prompt
		content = append(content, map[string]interface{}{
			"type": "text",
			"text": prompt,
		})
		body["content"] = content
		if c.cfg.SeedanceInputMode != "" {
			body["seedance_input_mode"] = c.cfg.SeedanceInputMode
		}
		parseExtra(c.cfg.ExtraJSON, body)

	case "ai666":
		// AI X platform: various formats depending on model
		// Most use content + metadata, some use simple prompt
		content := []interface{}{}
		for _, img := range refImgs {
			content = append(content, map[string]interface{}{
				"type": "image_url",
				"image_url": map[string]string{"url": img},
			})
		}
		content = append(content, map[string]interface{}{
			"type": "text",
			"text": prompt,
		})
		body["content"] = content
		parseExtra(c.cfg.ExtraJSON, body)
		// Some ai666 models need the prompt at top level too
		body["prompt"] = prompt

	case "agnes":
		// Agnes video: similar to ai666
		content := []interface{}{}
		for _, img := range refImgs {
			content = append(content, map[string]interface{}{
				"type": "image_url",
				"image_url": map[string]string{"url": img},
			})
		}
		content = append(content, map[string]interface{}{
			"type": "text",
			"text": prompt,
		})
		body["content"] = content
		parseExtra(c.cfg.ExtraJSON, body)

	default:
		parseExtra(c.cfg.ExtraJSON, body)
	}

	return body
}

// extractTaskID pulls the task ID from the submit response.
// Different vendors put it in different places.
func extractTaskID(raw []byte, vendor string) string {
	// Try common shapes:
	// {id: "..."}
	// {data: {id: "..."}}
	// {task_id: "..."}
	var generic map[string]interface{}
	if err := json.Unmarshal(raw, &generic); err != nil {
		return ""
	}
	if id, ok := generic["id"].(string); ok {
		return id
	}
	if tid, ok := generic["task_id"].(string); ok {
		return tid
	}
	if data, ok := generic["data"].(map[string]interface{}); ok {
		if id, ok := data["id"].(string); ok {
			return id
		}
		if tid, ok := data["task_id"].(string); ok {
			return tid
		}
	}
	return ""
}

// pollVideoTask polls the task status endpoint until the task
// succeeds or fails. Returns the output video URL on success.
//
// The polling URL is derived from the API URL:
//   volces: baseURL + "/tasks/" + taskID  (or the URL in the response)
//   ai666/agnes: baseURL + "/" + taskID
func (c *customHTTPProvider) pollVideoTask(ctx context.Context, taskID, vendor string) (string, error) {
	// Build poll URL from the submit URL
	baseURL := strings.TrimSuffix(c.cfg.APIURL, "/")
	var pollURL string
	switch vendor {
	case "volces":
		// Volces returns the poll URL in the response, but we
		// can also construct it: base + "/tasks/" + id
		pollURL = baseURL + "/tasks/" + taskID
	default:
		pollURL = baseURL + "/" + taskID
	}

	maxAttempts := 60 // 60 * 3s = 180s = 3 min max
	for i := 0; i < maxAttempts; i++ {
		select {
		case <-ctx.Done():
			return "", fmt.Errorf("%w: poll timeout: %v", ErrUpstream, ctx.Err())
		case <-time.After(3 * time.Second):
		}

		httpReq, err := http.NewRequestWithContext(ctx, "GET", pollURL, nil)
		if err != nil {
			continue
		}
		if c.cfg.APIKey != "" {
			httpReq.Header.Set("Authorization", "Bearer "+c.cfg.APIKey)
		}

		httpResp, err := c.cli.Do(httpReq)
		if err != nil {
			continue
		}
		raw, _ := io.ReadAll(httpResp.Body)
		httpResp.Body.Close()

		if httpResp.StatusCode >= 400 {
			continue
		}

		// Parse response and check status
		var resp map[string]interface{}
		if err := json.Unmarshal(raw, &resp); err != nil {
			continue
		}

		status := getString(resp, "status")
		if status == "" {
			if data, ok := resp["data"].(map[string]interface{}); ok {
				status = getString(data, "status")
			}
		}

		switch strings.ToLower(status) {
		case "succeeded", "success", "completed":
			url := extractVideoURL(resp, vendor)
			if url == "" {
				return "", fmt.Errorf("%w: succeeded but no video url in response: %s", ErrUpstream, truncate(string(raw), 300))
			}
			return url, nil
		case "failed", "error":
			errMsg := getString(resp, "error")
			if errMsg == "" {
				errMsg = truncate(string(raw), 300)
			}
			return "", fmt.Errorf("%w: video task failed: %s", ErrUpstream, errMsg)
		}
		// still running/queued, keep polling
	}

	return "", fmt.Errorf("%w: poll timeout after %d attempts", ErrUpstream, maxAttempts)
}

// extractVideoURL pulls the video URL from a completed task response.
func extractVideoURL(resp map[string]interface{}, vendor string) string {
	// Try common shapes:
	// {output: {video_url: "..."}} (volces)
	// {data: {video_url: "..."}} (ai666)
	// {video_url: "..."}
	// {output_url: "..."}
	// {url: "..."}

	candidates := []string{"video_url", "output_url", "url", "download_url"}
	for _, key := range candidates {
		if v := getString(resp, key); v != "" {
			return v
		}
	}
	if output, ok := resp["output"].(map[string]interface{}); ok {
		for _, key := range candidates {
			if v := getString(output, key); v != "" {
				return v
			}
		}
	}
	if data, ok := resp["data"].(map[string]interface{}); ok {
		for _, key := range candidates {
			if v := getString(data, key); v != "" {
				return v
			}
		}
		// Some vendors nest deeper: data.video_url.url
		if vu, ok := data["video_url"].(map[string]interface{}); ok {
			if u := getString(vu, "url"); u != "" {
				return u
			}
		}
	}
	// Try content array (some vendors)
	if content, ok := resp["content"].([]interface{}); ok && len(content) > 0 {
		if item, ok := content[0].(map[string]interface{}); ok {
			for _, key := range candidates {
				if v := getString(item, key); v != "" {
					return v
				}
			}
		}
	}
	return ""
}

// getString is a safe string extractor from a map.
func getString(m map[string]interface{}, key string) string {
	if v, ok := m[key].(string); ok {
		return v
	}
	return ""
}

// truncate clips a string to n characters, appending "..." if cut.
func truncate(s string, n int) string {
	if len(s) <= n {
		return s
	}
	return s[:n] + "..."
}

// doLLMChat handles OpenAI-compatible /v1/chat/completions endpoint.
// Supports system + user messages, JSON mode, temperature, max_tokens.
// The response text is returned in RawMeta["text"].
func (c *customHTTPProvider) doLLMChat(ctx context.Context, prompt string, extra map[string]interface{}) (GenerationResponse, error) {
	// Build request body — OpenAI chat completions format
	messages := []interface{}{}

	// System message from extra (set by llm_helper.go)
	systemMsg := ""
	if s, ok := extra["system"].(string); ok {
		systemMsg = s
	}
	if systemMsg != "" {
		messages = append(messages, map[string]interface{}{
			"role":    "system",
			"content": systemMsg,
		})
	}
	messages = append(messages, map[string]interface{}{
		"role":    "user",
		"content": prompt,
	})

	body := map[string]interface{}{
		"model":    c.cfg.Model,
		"messages": messages,
	}

	// Merge knobs from req.Extra (response_format, max_tokens, temperature, etc.)
	for k, v := range extra {
		if k == "system" {
			continue
		}
		body[k] = v
	}

	// Also merge config ExtraJSON for any additional overrides
	if c.cfg.ExtraJSON != "" {
		var cfgExtra map[string]interface{}
		if json.Unmarshal([]byte(c.cfg.ExtraJSON), &cfgExtra) == nil {
			delete(cfgExtra, "system")
			for k, v := range cfgExtra {
				body[k] = v
			}
		}
	}

	bodyBytes, _ := json.Marshal(body)

	httpReq, err := http.NewRequestWithContext(ctx, "POST", c.cfg.APIURL, bytes.NewReader(bodyBytes))
	if err != nil {
		return GenerationResponse{}, fmt.Errorf("%w: %v", ErrInvalidRequest, err)
	}
	httpReq.Header.Set("Content-Type", "application/json")
	if c.cfg.APIKey != "" {
		httpReq.Header.Set("Authorization", "Bearer "+c.cfg.APIKey)
	}

	httpResp, err := c.cli.Do(httpReq)
	if err != nil {
		return GenerationResponse{}, fmt.Errorf("%w: %v", ErrUpstream, err)
	}
	defer httpResp.Body.Close()

	raw, _ := io.ReadAll(httpResp.Body)
	if httpResp.StatusCode >= 400 {
		return GenerationResponse{}, fmt.Errorf("%w: status=%d body=%s", ErrUpstream, httpResp.StatusCode, truncate(string(raw), 500))
	}

	// Parse OpenAI-compatible response:
	// {choices: [{message: {content: "..."}}], usage: {...}}
	var resp struct {
		Choices []struct {
			Message struct {
				Content string `json:"content"`
			} `json:"message"`
		} `json:"choices"`
		Usage struct {
			TotalTokens int `json:"total_tokens"`
		} `json:"usage"`
		Error *struct {
			Message string `json:"message"`
			Type    string `json:"type"`
		} `json:"error"`
	}
	if err := json.Unmarshal(raw, &resp); err != nil {
		return GenerationResponse{}, fmt.Errorf("%w: unmarshal: %v body=%s", ErrUpstream, err, truncate(string(raw), 200))
	}
	if resp.Error != nil {
		return GenerationResponse{}, fmt.Errorf("%w: %s", ErrUpstream, resp.Error.Message)
	}
	if len(resp.Choices) == 0 {
		return GenerationResponse{}, fmt.Errorf("%w: empty choices array", ErrUpstream)
	}

	text := resp.Choices[0].Message.Content
	if text == "" {
		return GenerationResponse{}, fmt.Errorf("%w: empty content in response", ErrUpstream)
	}

	return GenerationResponse{
		Outputs: []Output{},
		RawMeta: map[string]interface{}{
			"text":         text,
			"model":        c.cfg.Model,
			"total_tokens": resp.Usage.TotalTokens,
		},
	}, nil
}

// doLLMAnthropic handles Anthropic-compatible /v1/messages endpoint.
// Differences from OpenAI chat completions:
//   - Header: x-api-key (not Authorization: Bearer), plus anthropic-version: 2023-06-01
//   - Body: system is a top-level field, not in messages
//   - max_tokens is REQUIRED (Anthropic rejects requests without it)
//   - Response: content[0].text (not choices[0].message.content)
func (c *customHTTPProvider) doLLMAnthropic(ctx context.Context, prompt string, extra map[string]interface{}) (GenerationResponse, error) {
	// Build request body — Anthropic messages format
	messages := []interface{}{}
	// System message: Anthropic uses a top-level "system" field, not in messages array
	systemMsg := ""
	if s, ok := extra["system"].(string); ok {
		systemMsg = s
	}
	messages = append(messages, map[string]interface{}{
		"role":    "user",
		"content": prompt,
	})

	body := map[string]interface{}{
		"model":    c.cfg.Model,
		"messages": messages,
	}
	if systemMsg != "" {
		body["system"] = systemMsg
	}

	// Merge knobs from req.Extra (max_tokens, temperature, etc.)
	// Anthropic REQUIRES max_tokens, so default to 4096 if missing.
	hasMaxTokens := false
	for k, v := range extra {
		if k == "system" {
			continue
		}
		if k == "max_tokens" {
			hasMaxTokens = true
		}
		body[k] = v
	}
	if !hasMaxTokens {
		body["max_tokens"] = 4096
	}

	// Also merge config ExtraJSON for any additional overrides
	if c.cfg.ExtraJSON != "" {
		var cfgExtra map[string]interface{}
		if json.Unmarshal([]byte(c.cfg.ExtraJSON), &cfgExtra) == nil {
			delete(cfgExtra, "system")
			for k, v := range cfgExtra {
				if k == "max_tokens" {
					hasMaxTokens = true
				}
				body[k] = v
			}
		}
	}
	if _, ok := body["max_tokens"]; !ok {
		body["max_tokens"] = 4096
	}

	bodyBytes, _ := json.Marshal(body)

	httpReq, err := http.NewRequestWithContext(ctx, "POST", c.cfg.APIURL, bytes.NewReader(bodyBytes))
	if err != nil {
		return GenerationResponse{}, fmt.Errorf("%w: %v", ErrInvalidRequest, err)
	}
	httpReq.Header.Set("Content-Type", "application/json")
	if c.cfg.APIKey != "" {
		httpReq.Header.Set("x-api-key", c.cfg.APIKey)
	}
	httpReq.Header.Set("anthropic-version", "2023-06-01")

	httpResp, err := c.cli.Do(httpReq)
	if err != nil {
		return GenerationResponse{}, fmt.Errorf("%w: %v", ErrUpstream, err)
	}
	defer httpResp.Body.Close()

	raw, _ := io.ReadAll(httpResp.Body)
	if httpResp.StatusCode >= 400 {
		return GenerationResponse{}, fmt.Errorf("%w: status=%d body=%s", ErrUpstream, httpResp.StatusCode, truncate(string(raw), 500))
	}

	// Parse Anthropic response:
	// {content: [{type: "text", text: "..."}], usage: {input_tokens, output_tokens}}
	var resp struct {
		Content []struct {
			Type string `json:"type"`
			Text string `json:"text"`
		} `json:"content"`
		Usage struct {
			InputTokens  int `json:"input_tokens"`
			OutputTokens int `json:"output_tokens"`
		} `json:"usage"`
		Error *struct {
			Message string `json:"message"`
			Type    string `json:"type"`
		} `json:"error"`
	}
	if err := json.Unmarshal(raw, &resp); err != nil {
		return GenerationResponse{}, fmt.Errorf("%w: unmarshal: %v body=%s", ErrUpstream, err, truncate(string(raw), 200))
	}
	if resp.Error != nil {
		return GenerationResponse{}, fmt.Errorf("%w: %s", ErrUpstream, resp.Error.Message)
	}
	if len(resp.Content) == 0 {
		return GenerationResponse{}, fmt.Errorf("%w: empty content array", ErrUpstream)
	}

	text := ""
	for _, c := range resp.Content {
		if c.Type == "text" && c.Text != "" {
			text = c.Text
			break
		}
	}
	if text == "" {
		return GenerationResponse{}, fmt.Errorf("%w: no text in content array", ErrUpstream)
	}

	totalTokens := resp.Usage.InputTokens + resp.Usage.OutputTokens
	return GenerationResponse{
		Outputs: []Output{},
		RawMeta: map[string]interface{}{
			"text":                text,
			"model":               c.cfg.Model,
			"input_tokens":        resp.Usage.InputTokens,
			"output_tokens":       resp.Usage.OutputTokens,
			"total_tokens":        totalTokens,
			"request_mode":        "llm_anthropic",
		},
	}, nil
}