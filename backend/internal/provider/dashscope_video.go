// dashscope_video.go implements the DashScope video generation
// provider for v5.
//
// DashScope video models (wan2.x) are all async-only: a POST
// returns a task_id, and a follow-up GET on /tasks/{id} blocks
// until status==SUCCEEDED and the upstream returns a video URL.
// The wire format mirrors the image-synthesis-async one — only
// the endpoint path, model name, and request schema differ.
//
// Two capabilities are wired:
//
//   - CapT2V (wan2.5-t2v / wan2.6-t2i family): text prompt
//     only, no reference image.
//   - CapI2V (wan2.2-i2v-flash / wan2.5-i2v-preview): reference
//     image URL required in the request body.
//
// Cost is charged per finished video at the documented
// per-second × duration rate for the model. We multiply
// req.DurationSeconds by the per-second price on success and
// record 0 on failure.
//
// Polling budget is 5 minutes total; tasks for the wan2.x
// family typically complete in 30-90 seconds at 720p/5s.
package provider

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"time"
)

// dashScopeVideoBase is the video-synthesis base URL. The
// path is selected per capability; task lookup uses the same
// /api/v1/tasks/{id} endpoint as the image path.
const dashScopeVideoBase = "https://dashscope.aliyuncs.com"

const dashScopeVideoTimeout = 60 * time.Second
const dashScopeVideoPollInterval = 5 * time.Second
const dashScopeVideoMaxWait = 5 * time.Minute

// dashScopeVideo is a single (model) configuration. Each wan2.x
// variant shares the same wire format; the differences are
// capabilities (T2V vs I2V), per-second price, and default
// resolution caps.
type dashScopeVideo struct {
	model         string
	costPerSecond float64 // RMB; multiplied by DurationSeconds
	supportsI2V   bool
	client        *http.Client
}

func NewDashScopeVideo(model string, costPerSec float64, supportsI2V bool) *dashScopeVideo {
	return &dashScopeVideo{
		model:         model,
		costPerSecond: costPerSec,
		supportsI2V:   supportsI2V,
		client:        &http.Client{Timeout: dashScopeVideoTimeout},
	}
}

func (d *dashScopeVideo) Name() string         { return Key(TypeVideo, "dashscope", d.model) }
func (d *dashScopeVideo) Type() ProviderType   { return TypeVideo }
func (d *dashScopeVideo) Vendor() string       { return "dashscope" }
func (d *dashScopeVideo) Model() string        { return d.model }

func (d *dashScopeVideo) Capabilities() []Capability {
	caps := []Capability{CapT2V}
	if d.supportsI2V {
		caps = append(caps, CapI2V)
	}
	return caps
}

func (d *dashScopeVideo) HasCapability(cap Capability) bool {
	for _, c := range d.Capabilities() {
		if c == cap {
			return true
		}
	}
	return false
}

func (d *dashScopeVideo) HealthCheck(ctx context.Context) error {
	req, err := http.NewRequestWithContext(ctx, "HEAD", dashScopeVideoBase, nil)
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

// Generate routes to T2V or I2V based on ReferenceImages[0].
// DurationSeconds default is 5 (the upstream minimum for the
// wan2.x family at 720p). Resolution defaults to 720P and can
// be overridden via GenerationRequest.Resolution.
func (d *dashScopeVideo) Generate(ctx context.Context, req GenerationRequest) (GenerationResponse, error) {
	start := time.Now()
	apiKey := os.Getenv("DASHSCOPE_API_KEY")
	if apiKey == "" {
		return GenerationResponse{}, fmt.Errorf("%w: DASHSCOPE_API_KEY not set", ErrInvalidRequest)
	}

	dur := req.DurationSeconds
	if dur <= 0 {
		dur = 5
	}
	res := req.Resolution
	if res == "" {
		res = "720P"
	}

	body := map[string]interface{}{
		"model": d.model,
		"input": map[string]interface{}{
			"prompt": req.Prompt,
		},
		"parameters": map[string]interface{}{
			"duration": dur,
			"resolution": res,
		},
	}
	if len(req.ReferenceImages) > 0 {
		if !d.supportsI2V {
			return GenerationResponse{}, fmt.Errorf("%w: model %s does not support i2v", ErrInvalidRequest, d.model)
		}
		body["input"].(map[string]interface{})["img_url"] = req.ReferenceImages[0]
	}

	raw, status, err := d.postJSON(ctx, "/api/v1/services/aigc/video-generation/video-synthesis", apiKey, body)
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

	results, err := d.pollAsyncVideoTask(ctx, apiKey, taskID)
	if err != nil {
		return GenerationResponse{}, err
	}

	return GenerationResponse{
		Outputs:    results,
		CostRMB:    d.costPerSecond * float64(dur),
		DurationMs: time.Since(start).Milliseconds(),
		RawMeta: map[string]interface{}{
			"upstream_status":  status,
			"model":            d.model,
			"task_id":          taskID,
			"duration_seconds": dur,
			"resolution":       res,
			"reference_image":  firstOrEmpty(req.ReferenceImages),
		},
	}, nil
}

func firstOrEmpty(s []string) string {
	if len(s) == 0 {
		return ""
	}
	return s[0]
}

// pollAsyncVideoTask polls the same /api/v1/tasks/{id} endpoint
// the image path uses. The response shape is slightly different
// (the upstream returns a single "video_url" string rather than
// a results array), so we parse it separately.
func (d *dashScopeVideo) pollAsyncVideoTask(ctx context.Context, apiKey, taskID string) ([]Output, error) {
	taskURL := fmt.Sprintf("%s/api/v1/tasks/%s", dashScopeVideoBase, taskID)
	deadline := time.Now().Add(dashScopeVideoMaxWait)

	for {
		if time.Now().After(deadline) {
			return nil, fmt.Errorf("%w: video task %s timeout", ErrUpstream, taskID)
		}
		if err := ctx.Err(); err != nil {
			return nil, err
		}

		out, status, done, err := d.fetchAsyncVideoTask(ctx, taskURL, apiKey)
		if err != nil {
			return nil, err
		}
		if done {
			return out, nil
		}
		if status == "FAILED" {
			return nil, fmt.Errorf("%w: video task %s FAILED", ErrUpstream, taskID)
		}

		select {
		case <-ctx.Done():
			return nil, ctx.Err()
		case <-time.After(dashScopeVideoPollInterval):
		}
	}
}

func (d *dashScopeVideo) fetchAsyncVideoTask(ctx context.Context, taskURL, apiKey string) ([]Output, string, bool, error) {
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
			TaskID     string `json:"task_id"`
			TaskStatus string `json:"task_status"`
			VideoURL   string `json:"video_url"`
		} `json:"output"`
	}
	if err := json.Unmarshal(body, &parsed); err != nil {
		return nil, "", false, fmt.Errorf("parse video task response: %w", err)
	}

	if parsed.Output.TaskStatus == "SUCCEEDED" {
		return []Output{{URL: parsed.Output.VideoURL, MimeType: "video/mp4"}}, parsed.Output.TaskStatus, true, nil
	}
	return nil, parsed.Output.TaskStatus, false, nil
}

// postJSON is the video path's HTTP POST helper. Unlike the
// image path, the video endpoint always runs async — there
// is no sync path — so we always set the X-DashScope-Async
// header (the upstream will ignore it for an already-async
// endpoint, but the explicit header documents intent).
func (d *dashScopeVideo) postJSON(ctx context.Context, path, apiKey string, body interface{}) ([]byte, int, error) {
	buf, _ := json.Marshal(body)
	req, err := http.NewRequestWithContext(ctx, "POST", dashScopeVideoBase+path, bytes.NewReader(buf))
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

func (d *dashScopeVideo) Close() error {
	d.client.CloseIdleConnections()
	return nil
}

// EstimateCost returns RMB ≈ costPerSecond * DurationSeconds.
// Default 5s if DurationSeconds is zero, so the picker can
// show a per-call price without knowing the target duration.
// P0-AI-5 canvas picker displays "≈¥1.00/5s" next to each
// video model.
func (d *dashScopeVideo) EstimateCost(req GenerationRequest) float64 {
	sec := req.DurationSeconds
	if sec <= 0 {
		sec = 5
	}
	return d.costPerSecond * float64(sec)
}

func init() {
	// Register the wan2.x variants v5 cares about. Prices
	// are per-second rates in RMB (2025-08 snapshot).
	// Tweak this single block when upstream pricing changes.
	_ = Register(NewDashScopeVideo("wan2.5-t2v", 0.40, false))
	_ = Register(NewDashScopeVideo("wan2.2-i2v-flash", 0.30, true))
}
