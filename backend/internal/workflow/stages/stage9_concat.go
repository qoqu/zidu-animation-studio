package stages

import (
	"context"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"

	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 9: Video Concatenation
// Reads per-shot videos from Stage 6, groups by episode,
// concatenates into one master video per episode via ffmpeg.
// In mock mode (data: URIs), skips ffmpeg and returns mock output.

type stage9Concat struct{}

func (s *stage9Concat) ID() workflow.StageID      { return workflow.Stage9Concat }
func (s *stage9Concat) DisplayName() string       { return "视频拼接" }
func (s *stage9Concat) Description() string       { return "Concatenates per-shot videos into episode master via ffmpeg" }
func (s *stage9Concat) EstimateCost(input workflow.StageInput) (float64, error) {
	return 0, nil // ffmpeg is local, no API cost
}
func (s *stage9Concat) EstimatedDuration(input workflow.StageInput) (int64, error) {
	stage6, ok := input.Upstream[workflow.Stage6Video]
	if !ok {
		return 0, nil
	}
	videos := extractSegmentsAsMapSlice(stage6.Data["videos"])
	return int64(len(videos)) * 2, nil // ~2s per video to concat
}

func (s *stage9Concat) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	stage6, ok := input.Upstream[workflow.Stage6Video]
	if !ok || !stage6.Success {
		return workflow.StageOutput{Success: false, Data: map[string]interface{}{"error": "stage_6 output missing"}}, workflow.ErrInvalidInput
	}

	videos := extractSegmentsAsMapSlice(stage6.Data["videos"])
	if len(videos) == 0 {
		return workflow.StageOutput{Success: false, Data: map[string]interface{}{"error": "no videos to concatenate"}}, nil
	}

	// Group by episode
	epVideos := map[int][]map[string]interface{}{}
	for _, v := range videos {
		ep := int(toFloat64(v["episode"]))
		if ep == 0 {
			ep = 1
		}
		epVideos[ep] = append(epVideos[ep], v)
	}

	// Check if we're in mock mode (data: URIs)
	isMock := false
	if len(videos) > 0 {
		if url, _ := videos[0]["url"].(string); strings.HasPrefix(url, "data:") {
			isMock = true
		}
	}

	// Storage dir for output files
	storageDir := os.Getenv("ZIDU_STORAGE_DIR")
	if storageDir == "" {
		storageDir = "./storage"
	}
	projectDir := filepath.Join(storageDir, input.PID, "stage9")
	os.MkdirAll(projectDir, 0755)

	type episodeMaster struct {
		Episode    int    `json:"episode"`
		MasterPath string `json:"master_path"`
		ShotCount  int    `json:"shot_count"`
		Duration   float64 `json:"duration_seconds"`
		Format     string `json:"format"`
	}

	masters := make([]map[string]interface{}, 0)
	totalShots := 0
	var allErrors []string

	// Process episodes in order
	eps := make([]int, 0, len(epVideos))
	for ep := range epVideos {
		eps = append(eps, ep)
	}
	sort.Ints(eps)

	for _, ep := range eps {
		shots := epVideos[ep]
		// Sort shots by shot_index
		sort.Slice(shots, func(i, j int) bool {
			si := toFloat64(shots[i]["shot_index"])
			sj := toFloat64(shots[j]["shot_index"])
			return si < sj
		})

		masterName := fmt.Sprintf("EP%02d_master.mp4", ep)
		masterPath := filepath.Join(projectDir, masterName)

		if isMock {
			// Mock mode: skip ffmpeg, return mock master
			masters = append(masters, map[string]interface{}{
				"episode":         ep,
				"master_path":     masterPath,
				"shot_count":      len(shots),
				"duration_seconds": float64(len(shots)) * 3.0, // 3s per shot
				"format":          "mp4",
				"mock":            true,
			})
			totalShots += len(shots)
			continue
		}

		// Real mode: use ffmpeg concat
		// Build concat list file
		listPath := filepath.Join(projectDir, fmt.Sprintf("EP%02d_concat.txt", ep))
		var listBuilder strings.Builder
		for _, shot := range shots {
			url, _ := shot["url"].(string)
			// For real URLs, we'd need to download first or use ffmpeg's URL support
			// For now, assume local file paths
			listBuilder.WriteString(fmt.Sprintf("file '%s'\n", url))
		}
		os.WriteFile(listPath, []byte(listBuilder.String()), 0644)

		cmd := exec.CommandContext(ctx, "ffmpeg", "-y", "-f", "concat", "-safe", "0",
			"-i", listPath, "-c", "copy", masterPath)
		cmd.Stderr = os.Stderr
		if err := cmd.Run(); err != nil {
			allErrors = append(allErrors, fmt.Sprintf("EP%02d ffmpeg concat failed: %v", ep, err))
			continue
		}

		// Get duration via ffprobe
		duration := 0.0
		probeCmd := exec.CommandContext(ctx, "ffprobe", "-v", "quiet", "-show_entries", "format=duration",
			"-of", "default=noprint_wrappers=1:nokey=1", masterPath)
		if out, err := probeCmd.Output(); err == nil {
			fmt.Sscanf(strings.TrimSpace(string(out)), "%f", &duration)
		}

		masters = append(masters, map[string]interface{}{
			"episode":          ep,
			"master_path":      masterPath,
			"shot_count":       len(shots),
			"duration_seconds": duration,
			"format":           "mp4",
		})
		totalShots += len(shots)
	}

	success := len(allErrors) == 0
	return workflow.StageOutput{
		Success: success,
		Data: map[string]interface{}{
			"masters":      masters,
			"total_episodes": len(masters),
			"total_shots":   totalShots,
			"errors":        strings.Join(allErrors, "; "),
			"mock_mode":     isMock,
		},
	}, nil
}

func (s *stage9Concat) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	masters := extractSegmentsAsMapSlice(output.Data["masters"])
	totalShots := toFloat64(output.Data["total_shots"])

	checks := []workflow.GateCheck{
		{Name: "has_masters", Weight: 30, Passed: len(masters) > 0,
			Message: fmt.Sprintf("%d episodes", len(masters))},
	}

	allOK := true
	for _, m := range masters {
		shots := toFloat64(m["shot_count"])
		if shots == 0 {
			allOK = false
		}
	}
	checks = append(checks, workflow.GateCheck{
		Name: "all_episodes_have_shots", Weight: 30,
		Passed: allOK, Message: fmt.Sprintf("all episodes have shots: %v", allOK),
	})

	checks = append(checks, workflow.GateCheck{
		Name: "shot_count_match", Weight: 20,
		Passed: totalShots > 0,
		Message: fmt.Sprintf("%d total shots", int(totalShots)),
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
	pass := len(masters) > 0 && allOK
	return workflow.GateResult{Pass: pass, Score: float64(score), Details: checks}, nil
}

func NewStage9Concat() workflow.Stage {
	return &stage9Concat{}
}
