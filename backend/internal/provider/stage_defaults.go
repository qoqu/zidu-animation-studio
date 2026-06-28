// stage_defaults.go is the hardcoded model-key table for the
// v5 14-Stage pipeline. Each entry maps a stage ID to the
// provider key the stage should use when neither the node nor
// the project has overridden it.
//
// Today these are hardcoded — they live here so a single
// `grep stage_defaults.go` answers "what model does Stage X
// use by default?". When real providers (DashScope, OpenAI,
// Volces) get registered, these keys will start resolving to
// actual working providers automatically; until then they
// return "not registered" errors and the resolver falls through
// to layer 4 (registry scan).
//
// Stage IDs follow the ARCHITECTURE.md 14-Stage naming. Stages
// that do not produce model calls (e.g. stage-1 baseline init,
// stage-12 data review) are intentionally absent — the resolver
// never consults the table for them because nothing in the
// workflow asks for a model key on those stages.
package provider

// stageDefaults is the canonical mapping. Keys are stage IDs
// (kebab-case, matching ARCHITECTURE.md 7.3). Values are
// provider keys ("type:vendor:model") that must exist in the
// registry for the stage to actually run.
//
// IMPORTANT: keep this in sync with ARCHITECTURE.md §7.3 when
// new stages are added. The verify_resolver.py test asserts
// that the entry for "stage3a-image" exists, so renaming a
// stage is a two-place change.
//
// Free-tier note (2025-08): DashScope's free quota for
// qwen3.7-* LLM models is exhausted on the project's current
// API key. Stages that need LLM inference default to
// `llm:mock:mock-chat` so the workflow can run end-to-end
// without burning budget. Override per-project (set
// `projects.default_model_keys["llm"] = "llm:dashscope:qwen3.7-plus"`)
// once the key has a paid tier attached.
var stageDefaults = map[string]string{
	// Stage 0: novel → structured assets
	//   0.1c uses an LLM to extract asset definitions from raw
	//   novel text. Mocked by default; real qwen3.7-plus when
	//   the project's API key has paid tier.
	"stage0-llm-extract": "llm:mock:mock-chat",
	//   0.2 designs per-episode plans.
	"stage0-llm-design": "llm:mock:mock-chat",

	// Stage 3: image generation
	//   3a (merged image+scene+prop) uses qwen-image-plus as
	//   the 3D realistic default. Override per-project for
	//   anime / painterly looks.
	"stage3a-image": "image:dashscope:qwen-image-plus",
	//   3b is the storyboard layer (a separate NodeType in v5);
	//   same model by default to keep visual style consistent
	//   across character / scene / storyboard shots.
	"stage3b-image": "image:dashscope:qwen-image-plus",

	// Stage 4: per-shot storyboard refinement. Same model as
	// 3b for consistency.
	"stage4-image": "image:dashscope:qwen-image-plus",

	// Stage 5: video
	//   5a (t2v) for shots without a reference. wan2.5-t2v
	//   produces 5s clips at 720p.
	"stage5a-t2v": "video:dashscope:wan2.5-t2v",
	//   5b (i2v) for shots that have a storyboard still. Flash
	//   variant for speed; preview variant for higher quality
	//   when budget allows.
	"stage5b-i2v": "video:dashscope:wan2.2-i2v-flash",
}

// StageDefault returns the hardcoded default provider key for
// the given stage, or ("", false) if the stage is not in the
// table. Callers should fall through to layer 4 (registry scan)
// when the lookup misses.
func StageDefault(stageID string) (string, bool) {
	v, ok := stageDefaults[stageID]
	return v, ok
}
