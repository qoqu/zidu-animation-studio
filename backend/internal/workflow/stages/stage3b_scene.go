package stages

import (
	"context"
	"fmt"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/style"
	"zidu-animation-studio-v5/backend/internal/workflow"
)

// Stage 3b: scene key-image prompts.
// Same pattern as Stage 3a but for scenes. Scenes get the
// SceneSupplement from the baseline (characters don't), so
// the prompt is richer in lighting/material/color logic.
//
// Output shape mirrors 3a:
//
//	{
//	  "prompts": [
//	    {
//	      "asset_id": "S01",
//	      "name": "玄冰宫论道台",
//	      "asset_type": "scene",
//	      "prompt": "...",
//	      "negative": "...",
//	      "baseline_id": "xianxia-v1",
//	      "size_hint": "1536*1024"
//	    }
//	  ]
//	}
type stage3bScene struct{}

func NewStage3bScene() workflow.Stage { return &stage3bScene{} }

func (s *stage3bScene) ID() workflow.StageID  { return workflow.Stage3bScene }
func (s *stage3bScene) DisplayName() string  { return "场景母图 prompt" }
func (s *stage3bScene) Description() string {
	return "Compiles scene key-image prompts from the Stage 2 asset manifest using the project's style baseline. Pure computation."
}

func (s *stage3bScene) Execute(ctx context.Context, input workflow.StageInput) (workflow.StageOutput, error) {
	manifest, err := getAssetManifest(input)
	if err != nil {
		return workflow.StageOutput{}, err
	}

	baselineID, _ := manifest["baseline_id"].(string)
	if baselineID == "" {
		baselineID = string(style.IDGuofeng2D)
	}

	scenes := extractSegmentsAsMapSlice(manifest["scenes"])
	if len(scenes) == 0 {
		return workflow.StageOutput{}, fmt.Errorf("%w: no scenes in manifest", workflow.ErrInvalidInput)
	}

	prompts := make([]map[string]interface{}, 0, len(scenes))
	for _, sc := range scenes {
		assetID, _ := sc["asset_id"].(string)
		name, _ := sc["name"].(string)
		desc := buildSceneDesc(sc)

		body := style.AssetBody{
			Subject: name,
			Desc:    desc,
			Extras: map[string]string{
				"scene_type":  "establishing wide shot",
				"no_humans":   "no people, no characters, environment only",
			},
			Negative: "people, person, character, face, figure, human",
		}

		tmpl, err := style.Build(baselineID, style.AssetScene, body)
		if err != nil {
			return workflow.StageOutput{}, fmt.Errorf("style.Build scene %s: %w", assetID, err)
		}

		prompts = append(prompts, map[string]interface{}{
			"asset_id":    assetID,
			"name":        name,
			"asset_type":  "scene",
			"prompt":      tmpl.Prompt,
			"negative":    tmpl.Negative,
			"baseline_id": tmpl.BaselineID,
			"size_hint":   "1536*1024",
		})
	}

	return workflow.StageOutput{
		Success: true,
		Data: map[string]interface{}{
			"prompts":     prompts,
			"count":       len(prompts),
			"baseline_id": baselineID,
		},
	}, nil
}

func (s *stage3bScene) Gate(input workflow.StageInput, output workflow.StageOutput) (workflow.GateResult, error) {
	return gatePromptOutput(output)
}

func (s *stage3bScene) EstimateCost(input workflow.StageInput) (float64, error) {
	return 0, nil
}

func (s *stage3bScene) EstimatedDuration(input workflow.StageInput) (int64, error) {
	return 1 * time.Second.Nanoseconds() / int64(time.Nanosecond), nil
}

// buildSceneDesc composes the scene description from the LLM-
// extracted fields. Order: time → mood → color_palette →
// key_elements → description.
func buildSceneDesc(sc map[string]interface{}) string {
	parts := []string{}
	for _, key := range []string{"time", "mood", "color_palette", "key_elements", "description"} {
		switch v := sc[key].(type) {
		case string:
			if strings.TrimSpace(v) != "" {
				parts = append(parts, v)
			}
		case []interface{}:
			strs := make([]string, 0, len(v))
			for _, item := range v {
				if s, ok := item.(string); ok && s != "" {
					strs = append(strs, s)
				}
			}
			if len(strs) > 0 {
				parts = append(parts, strings.Join(strs, ", "))
			}
		}
	}
	return strings.Join(parts, ", ")
}
