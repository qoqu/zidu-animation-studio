// dashscope_image.go implements the DashScope image generation
// provider for v5. It supports two capabilities:
//
//   - CapText2Image (qwen-image-plus / qwen-image-max / qwen-image-2.0):
//     synchronous POST to the DashScope image-synthesis endpoint.
//     The response carries the generated image as a public URL.
//
//   - CapI2I (qwen-image-plus only for now): asynchronous POST
//     to image-synthesis-async, followed by GET polling of the
//     task URL until status==SUCCEEDED. The reference image URL
//     must be publicly reachable (OSS upload is the workflow's
//     responsibility, not this file's).
//
// Auth: DASHSCOPE_API_KEY (Bearer token). The key is read from
// the env at Register time; the Provider struct does not retain
// a separate key — the HTTP transport re-reads the env on every
// call so a key rotation in dev is picked up without restarting
// the server.
//
// Error mapping: every upstream error is wrapped in one of the
// package-level sentinels (ErrUpstream / ErrRateLimited /
// ErrInvalidRequest) so callers can errors.Is. Cost tracking is
// approximate: we charge the documented per-image price for the
// model when the call succeeds, 0 when it fails.
package provider

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"strings"
	"time"
)

// dashScopeImageBase is the DashScope image-generation base URL.
// Both sync and async endpoints live under this host; the path
// is selected per capability.
const dashScopeImageBase = "https://dashscope.aliyuncs.com"

// dashScopeTimeout is the per-request deadline. Sync image
// generation is typically 5-20s; we leave a generous 60s for
// large models like qwen-image-max.
const dashScopeTimeout = 60 * time.Second

// dashScopeAsyncPollInterval is how often we poll an async task
// when waiting for completion. 5s is the recommended minimum
// (the upstream documentation warns against faster polling).
const dashScopeAsyncPollInterval = 5 * time.Second

// dashScopeAsyncMaxWait is the total budget for async polling.
// 5 minutes covers the slowest video tasks; image-to-image
// typically finishes in 30-60s.
const dashScopeAsyncMaxWait = 5 * time.Minute

// dashScopeImage is a single (model) configuration. Each qwen-image
// variant shares the same wire format; the differences are
// cost (RMB per image) and quality knobs (negative prompt
// support, size choices).
type dashScopeImage struct {
	model      string
	costPerImg float64 // RMB; charged once per successful generation
	supportsI2I bool
	client     *http.Client
}

// NewDashScopeImage constructs the provider. It is called from
// init() in this file with hardcoded model metadata, and can
// also be called by tests with a custom client.
func NewDashScopeImage(model string, cost float64, supportsI2I bool) *dashScopeImage {
	return &dashScopeImage{
		model:       model,
		costPerImg:  cost,
		supportsI2I: supportsI2I,
		client: &http.Client{
			Timeout: dashScopeTimeout,
		},
	}
}

func (d *dashScopeImage) Name() string         { return Key(TypeImage, "dashscope", d.model) }
func (d *dashScopeImage) Type() ProviderType   { return TypeImage }
func (d *dashScopeImage) Vendor() string       { return "dashscope" }
func (d *dashScopeImage) Model() string        { return d.model }

func (d *dashScopeImage) Capabilities() []Capability {
	caps := []Capability{CapText2Image}
	if d.supportsI2I {
		caps = append(caps, CapI2I)
	}
	return caps
}

func (d *dashScopeImage) HasCapability(cap Capability) bool {
	for _, c := range d.Capabilities() {
		if c == cap {
			return true
		}
	}
	return false
}

// HealthCheck pings the DashScope base URL with a HEAD request.
// We do not call any model endpoint here (cost: free + avoids
// burning budget during health checks). A 401/403 is treated
// as healthy (the server is up; the key might be wrong, but
// that's a configuration issue surfaced elsewhere).
func (d *dashScopeImage) HealthCheck(ctx context.Context) error {
	req, err := http.NewRequestWithContext(ctx, "HEAD", dashScopeImageBase, nil)
	if err != nil {
		return err
	}
	resp, err := d.client.Do(req)
	if err != nil {
		return fmt.Errorf("%w: %v", ErrUpstream, err)
	}
	defer resp.Body.Close()
	if resp.StatusCode >= 500 {
		return fmt.Errorf("%w: status %d", ErrUpstream, resp.StatusCode)
	}
	return nil
}

// Generate routes to text2image (sync) or i2i (async) based on
// the request shape. ReferenceImages[0] non-empty triggers i2i;
// everything else is text2image. The cost is multiplied by Count
// so a 4-up batch is 4 images' worth.
func (d *dashScopeImage) Generate(ctx context.Context, req GenerationRequest) (GenerationResponse, error) {
	start := time.Now()
	apiKey := os.Getenv("DASHSCOPE_API_KEY")
	if apiKey == "" {
		return GenerationResponse{}, fmt.Errorf("%w: DASHSCOPE_API_KEY not set", ErrInvalidRequest)
	}

	if len(req.ReferenceImages) > 0 && d.supportsI2I {
		return d.generateI2I(ctx, apiKey, req, start)
	}
	return d.generateText2Image(ctx, apiKey, req, start)
}

// generateText2Image is the async path (DashScope qwen-image
// variants all require X-DashScope-Async: enable). We submit
// the job to the same /image-synthesis endpoint that the sync
// docs use, but with the async header, then poll /tasks/{id}
// until status==SUCCEEDED. Output is an image URL.
//
// Note: the upstream's "results" array length is the
// n-images batch size; qwen-image-plus caps it at 1 today
// but the model field is wired to surface the full array
// when the limit is raised.
func (d *dashScopeImage) generateText2Image(ctx context.Context, apiKey string, req GenerationRequest, start time.Time) (GenerationResponse, error) {
	count := req.Count
	if count <= 0 {
		count = 1
	}
	body := map[string]interface{}{
		"model": d.model,
		"input": map[string]interface{}{
			"prompt": req.Prompt,
		},
		"parameters": map[string]interface{}{
			"n":    count,
			"size": dashScopeSize(req.Size),
		},
	}
	if req.Negative != "" {
		body["input"].(map[string]interface{})["negative_prompt"] = req.Negative
	}

	raw, status, err := d.postAsync(ctx, "/api/v1/services/aigc/text2image/image-synthesis", apiKey, body)
	if err != nil {
		return GenerationResponse{}, err
	}
	if status == 429 {
		return GenerationResponse{}, fmt.Errorf("%w: %s", ErrRateLimited, snippet(raw, 200))
	}
	if status >= 400 {
		return GenerationResponse{}, fmt.Errorf("%w: status=%d body=%s", ErrUpstream, status, snippet(raw, 400))
	}

	taskID, err := parseAsyncSubmitResponse(raw)
	if err != nil {
		return GenerationResponse{}, err
	}

	results, err := d.pollAsyncImageTask(ctx, apiKey, taskID)
	if err != nil {
		return GenerationResponse{}, err
	}

	return GenerationResponse{
		Outputs:    results,
		CostRMB:    d.costPerImg * float64(len(results)),
		DurationMs: time.Since(start).Milliseconds(),
		RawMeta: map[string]interface{}{
			"upstream_status": status,
			"model":           d.model,
			"task_id":         taskID,
		},
	}, nil
}

// generateI2I is the async path. Submit task → poll task URL
// until SUCCEEDED → return resulting image URL. Reference image
// must be a publicly accessible URL (OSS upload is the workflow's
// responsibility).
func (d *dashScopeImage) generateI2I(ctx context.Context, apiKey string, req GenerationRequest, start time.Time) (GenerationResponse, error) {
	ref := req.ReferenceImages[0]
	body := map[string]interface{}{
		"model": d.model,
		"input": map[string]interface{}{
			"prompt":  req.Prompt,
			"ref_img": ref,
		},
		"parameters": map[string]interface{}{
			"size": dashScopeSize(req.Size),
			"n":    1,
		},
	}
	if req.Negative != "" {
		body["input"].(map[string]interface{})["negative_prompt"] = req.Negative
	}

	raw, status, err := d.postAsync(ctx, "/api/v1/services/aigc/text2image/image-synthesis", apiKey, body)
	if err != nil {
		return GenerationResponse{}, err
	}
	if status == 429 {
		return GenerationResponse{}, fmt.Errorf("%w: %s", ErrRateLimited, snippet(raw, 200))
	}
	if status >= 400 {
		return GenerationResponse{}, fmt.Errorf("%w: status=%d body=%s", ErrUpstream, status, snippet(raw, 400))
	}

	taskID, err := parseAsyncSubmitResponse(raw)
	if err != nil {
		return GenerationResponse{}, err
	}

	// Poll for completion.
	results, err := d.pollAsyncImageTask(ctx, apiKey, taskID)
	if err != nil {
		return GenerationResponse{}, err
	}

	return GenerationResponse{
		Outputs:    results,
		CostRMB:    d.costPerImg * float64(len(results)),
		DurationMs: time.Since(start).Milliseconds(),
		RawMeta: map[string]interface{}{
			"upstream_status": status,
			"model":           d.model,
			"task_id":         taskID,
			"reference_image": ref,
		},
	}, nil
}

// pollAsyncImageTask polls the task URL until status==SUCCEEDED
// or status==FAILED. Returns the Output slice with image URLs.
// The polling budget is dashScopeAsyncMaxWait; callers can
// shrink that via context cancellation.
func (d *dashScopeImage) pollAsyncImageTask(ctx context.Context, apiKey, taskID string) ([]Output, error) {
	taskURL := fmt.Sprintf("%s/api/v1/tasks/%s", dashScopeImageBase, taskID)
	deadline := time.Now().Add(dashScopeAsyncMaxWait)

	for {
		if time.Now().After(deadline) {
			return nil, fmt.Errorf("%w: async task %s timeout", ErrUpstream, taskID)
		}
		if err := ctx.Err(); err != nil {
			return nil, err
		}

		results, status, done, err := d.fetchAsyncImageTask(ctx, taskURL, apiKey)
		if err != nil {
			return nil, err
		}
		if done {
			return results, nil
		}
		if status == "FAILED" {
			return nil, fmt.Errorf("%w: async task %s FAILED", ErrUpstream, taskID)
		}

		select {
		case <-ctx.Done():
			return nil, ctx.Err()
		case <-time.After(dashScopeAsyncPollInterval):
		}
	}
}

func (d *dashScopeImage) fetchAsyncImageTask(ctx context.Context, taskURL, apiKey string) ([]Output, string, bool, error) {
	req, err := http.NewRequestWithContext(ctx, "GET", taskURL, nil)
	if err != nil {
		return nil, "", false, err
	}
	req.Header.Set("Authorization", "Bearer "+apiKey)
	resp, err := d.client.Do(req)
	if err != nil {
		return nil, "", false, fmt.Errorf("%w: %v", ErrUpstream, err)
	}
	defer resp.Body.Close()
	body, _ := io.ReadAll(resp.Body)
	if resp.StatusCode >= 400 {
		return nil, "", false, fmt.Errorf("%w: status=%d body=%s", ErrUpstream, resp.StatusCode, snippet(body, 200))
	}

	var parsed struct {
		Output struct {
			TaskID    string `json:"task_id"`
			TaskStatus string `json:"task_status"`
			Results   []struct {
				URL string `json:"url"`
			} `json:"results"`
		} `json:"output"`
	}
	if err := json.Unmarshal(body, &parsed); err != nil {
		return nil, "", false, fmt.Errorf("parse task response: %w", err)
	}

	if parsed.Output.TaskStatus == "SUCCEEDED" {
		out := make([]Output, 0, len(parsed.Output.Results))
		for _, r := range parsed.Output.Results {
			out = append(out, Output{
				URL:      r.URL,
				MimeType: "image/png",
			})
		}
		return out, parsed.Output.TaskStatus, true, nil
	}
	return nil, parsed.Output.TaskStatus, false, nil
}

// postAsync POSTs with the X-DashScope-Async: enable header,
// which switches the upstream into submit-and-poll mode. The
// response body always carries an `output.task_id` field on
// success; the caller then polls /tasks/{id} to retrieve the
// generated image URL.
func (d *dashScopeImage) postAsync(ctx context.Context, path, apiKey string, body interface{}) ([]byte, int, error) {
	buf, _ := json.Marshal(body)
	req, err := http.NewRequestWithContext(ctx, "POST", dashScopeImageBase+path, bytes.NewReader(buf))
	if err != nil {
		return nil, 0, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("Authorization", "Bearer "+apiKey)
	req.Header.Set("X-DashScope-Async", "enable")
	resp, err := d.client.Do(req)
	if err != nil {
		return nil, 0, fmt.Errorf("%w: %v", ErrUpstream, err)
	}
	defer resp.Body.Close()
	raw, _ := io.ReadAll(resp.Body)
	return raw, resp.StatusCode, nil
}

// parseSyncImageResponse is no longer used: every text2image
// path goes through async now. Kept removed in case future
// DashScope model variants return a sync-shaped body.
//
// (Left commented out below to keep the function signatures
// stable; uncomment if/when DashScope re-enables sync mode.)
//
// func parseSyncImageResponse(body []byte) ([]Output, error) { ... }

// parseAsyncSubmitResponse extracts the task_id from the
// image-synthesis-async submission response.
func parseAsyncSubmitResponse(body []byte) (string, error) {
	var parsed struct {
		Output struct {
			TaskID string `json:"task_id"`
		} `json:"output"`
	}
	if err := json.Unmarshal(body, &parsed); err != nil {
		return "", fmt.Errorf("parse async submit response: %w", err)
	}
	if parsed.Output.TaskID == "" {
		return "", fmt.Errorf("%w: empty task_id in submit response: %s", ErrUpstream, snippet(body, 200))
	}
	return parsed.Output.TaskID, nil
}

func (d *dashScopeImage) Close() error {
	d.client.CloseIdleConnections()
	return nil
}

// EstimateCost returns RMB ≈ count * costPerImg. Side-effect-free.
// P0-AI-5 canvas picker uses this to display "≈¥0.20/张" next
// to each model so the user can compare before clicking.
func (d *dashScopeImage) EstimateCost(req GenerationRequest) float64 {
	n := req.Count
	if n <= 0 {
		n = 1
	}
	return float64(n) * d.costPerImg
}

// snippet returns the first n bytes of b as a string, or
// "<empty>" if b is empty. Used to keep error messages bounded.
func snippet(b []byte, n int) string {
	if len(b) == 0 {
		return "<empty>"
	}
	if len(b) <= n {
		return string(b)
	}
	return string(b[:n]) + "..."
}

func init() {
	// Register the three qwen-image variants that v5 cares
	// about. Costs are documented per-image prices (RMB,
	// 2025-08 price snapshot); tweak in this one place when
	// upstream pricing changes.
	_ = Register(NewDashScopeImage("qwen-image-plus", 0.20, true))
	_ = Register(NewDashScopeImage("qwen-image-max", 0.40, false))
	_ = Register(NewDashScopeImage("qwen-image-2.0", 0.0, true))
}

// dashScopeSize normalizes a user-supplied size string to the
// "WIDTH*HEIGHT" format DashScope expects. Callers commonly
// pass the WxH form ("1280x720") or the dash form; this helper
// accepts both and always returns the asterisk form so the
// upstream never sees an unexpected separator.
//
//	"1280x720" -> "1280*720"
//	"1280*720" -> "1280*720"
//	""         -> ""  (let the upstream pick a default)
func dashScopeSize(s string) string {
	if s == "" {
		return s
	}
	return strings.ReplaceAll(s, "x", "*")
}
