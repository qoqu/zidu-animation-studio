package stages

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 10: Subtitle Burn-in
// Reads master videos from Stage 9 and subtitles from Stage 8,
// burns subtitles into each master video via ffmpeg subtitles filter.
// In mock mode, skips ffmpeg and returns mock output.

type stage10Burn struct{}

func (s *stage10Burn) ID() workflow.StageID      { return workflow.Stage10Burn }
func (s *stage10Burn) DisplayName() string       { return "字幕烧入" }
func (s *stage10Burn) Description() string       { return "Burns subtitles into master video via ffmpeg" }
func (s *stage10Burn) EstimateCost(input workflow.StageInput) (float64, error) {
	return 0, nil // ffmpeg is local
}
func (s *stage10Burn) EstimatedDuration(input workflow.StageInput) (int64, error) {
	stage9, ok := input.Upstream[workflow.Stage9Concat]
	if !ok {
		return 0, nil
	}
	masters := extractSegmentsAsMapSlice(stage9.Data["masters"])
	return int64(len(masters)) * 10, nil // ~10s per episode to burn
}

func (s *stage10Burn) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	stage9, ok := input.Upstream[workflow.Stage9Concat]
	if !ok || !stage9.Success {
		return workflow.StageOutput{Success: false, Data: map[string]interface{}{"error": "stage_9 output missing"}}, workflow.ErrInvalidInput
	}
	stage8, ok := input.Upstream[workflow.Stage8Subtitles]
	if !ok || !stage8.Success {
		return workflow.StageOutput{Success: false, Data: map[string]interface{}{"error": "stage_8 output missing"}}, workflow.ErrInvalidInput
	}

	masters := extractSegmentsAsMapSlice(stage9.Data["masters"])
	subtitles := extractSegmentsAsMapSlice(stage8.Data["subtitles"])
	if len(masters) == 0 {
		return workflow.StageOutput{Success: false, Data: map[string]interface{}{"error": "no master videos to burn subtitles into"}}, nil
	}

	// Check mock mode
	isMock := false
	if v, ok := stage9.Data["mock_mode"].(bool); ok && v {
		isMock = true
	}

	// Group subtitles by episode
	epSubs := map[int][]map[string]interface{}{}
	for _, sub := range subtitles {
		ep := int(toFloat64(sub["episode"]))
		if ep == 0 {
			ep = 1
		}
		epSubs[ep] = append(epSubs[ep], sub)
	}

	storageDir := os.Getenv("ZIDU_STORAGE_DIR")
	if storageDir == "" {
		storageDir = "./storage"
	}
	projectDir := filepath.Join(storageDir, input.PID, "stage10")
	os.MkdirAll(projectDir, 0755)

	type burnedResult struct {
		Episode     int     `json:"episode"`
		OutputPath  string  `json:"output_path"`
		SubCount    int     `json:"subtitle_count"`
		Duration    float64 `json:"duration_seconds"`
		HasSubtitle bool    `json:"has_subtitle"`
	}

	results := make([]map[string]interface{}, 0)
	totalBurned := 0
	var allErrors []string

	for _, m := range masters {
		ep := int(toFloat64(m["episode"]))
		masterPath, _ := m["master_path"].(string)
		outputName := fmt.Sprintf("EP%02d_final.mp4", ep)
		outputPath := filepath.Join(projectDir, outputName)

		subs := epSubs[ep]
		subCount := len(subs)

		if isMock {
			results = append(results, map[string]interface{}{
				"episode":      ep,
				"output_path":  outputPath,
				"subtitle_count": subCount,
				"duration_seconds": toFloat64(m["duration_seconds"]),
				"has_subtitle": subCount > 0,
				"mock":         true,
			})
			totalBurned += subCount
			continue
		}

		// Build SRT file for this episode
		srtPath := filepath.Join(projectDir, fmt.Sprintf("EP%02d.srt", ep))
		srtContent := buildSRT(subs)
		os.WriteFile(srtPath, []byte(srtContent), 0644)

		// ffmpeg: burn subtitles
		// Use subtitles filter: -vf subtitles=path
		// Escape backslashes and colons in path for ffmpeg filter
		escapedPath := strings.ReplaceAll(srtPath, "\\", "/")
		escapedPath = strings.ReplaceAll(escapedPath, ":", "\\:")

		cmd := exec.CommandContext(ctx, "ffmpeg", "-y",
			"-i", masterPath,
			"-vf", fmt.Sprintf("subtitles='%s'", escapedPath),
			"-c:a", "copy",
			outputPath)
		cmd.Stderr = os.Stderr
		if err := cmd.Run(); err != nil {
			allErrors = append(allErrors, fmt.Sprintf("EP%02d burn failed: %v", ep, err))
			continue
		}

		// Get duration
		duration := 0.0
		probeCmd := exec.CommandContext(ctx, "ffprobe", "-v", "quiet",
			"-show_entries", "format=duration",
			"-of", "default=noprint_wrappers=1:nokey=1", outputPath)
		if out, err := probeCmd.Output(); err == nil {
			fmt.Sscanf(strings.TrimSpace(string(out)), "%f", &duration)
		}

		results = append(results, map[string]interface{}{
			"episode":          ep,
			"output_path":      outputPath,
			"subtitle_count":   subCount,
			"duration_seconds": duration,
			"has_subtitle":     subCount > 0,
		})
		totalBurned += subCount
	}

	success := len(allErrors) == 0
	return workflow.StageOutput{
		Success: success,
		Data: map[string]interface{}{
			"results":        results,
			"total_episodes": len(results),
			"total_burned":   totalBurned,
			"errors":         strings.Join(allErrors, "; "),
			"mock_mode":      isMock,
		},
	}, nil
}

func (s *stage10Burn) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	results := extractSegmentsAsMapSlice(output.Data["results"])
	totalBurned := toFloat64(output.Data["total_burned"])

	checks := []workflow.GateCheck{
		{Name: "has_results", Weight: 30, Passed: len(results) > 0,
			Message: fmt.Sprintf("%d episodes", len(results))},
	}

	allHaveSubs := true
	for _, r := range results {
		if !r["has_subtitle"].(bool) {
			allHaveSubs = false
		}
	}
	checks = append(checks, workflow.GateCheck{
		Name: "all_have_subtitles", Weight: 30,
		Passed: allHaveSubs,
		Message: fmt.Sprintf("all have subtitles: %v", allHaveSubs),
	})

	checks = append(checks, workflow.GateCheck{
		Name: "subtitles_burned", Weight: 20,
		Passed: totalBurned > 0,
		Message: fmt.Sprintf("%d subtitles burned", int(totalBurned)),
	})

	errStr, _ := output.Data["errors"].(string)
	checks = append(checks, workflow.GateCheck{
		Name: "no_errors", Weight: 20,
		Passed: errStr == "",
		Message: fmt.Sprintf("errors: %s", errStr),
	})

	score := 0
	for _, c := range checks {
		if c.Passed {
			score += c.Weight
		}
	}
	pass := len(results) > 0 && allHaveSubs
	return workflow.GateResult{Pass: pass, Score: float64(score), Details: checks}, nil
}

// buildSRT converts subtitle segments into SRT format
func buildSRT(subs []map[string]interface{}) string {
	var b strings.Builder
	for i, sub := range subs {
		start, _ := sub["start_time"].(string)
		end, _ := sub["end_time"].(string)
		text, _ := sub["text"].(string)
		if start == "" {
			start = fmt.Sprintf("00:00:%02d,000", i*3)
		}
		if end == "" {
			end = fmt.Sprintf("00:00:%02d,000", i*3+3)
		}
		b.WriteString(fmt.Sprintf("%d\n%s --> %s\n%s\n\n", i+1, start, end, text))
	}
	return b.String()
}

func NewStage10Burn() workflow.Stage {
	return &stage10Burn{}
}
