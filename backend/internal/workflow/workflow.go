// Package workflow implements the v5 14-Stage pipeline engine
// (ARCHITECTURE 6). The pipeline is the data-flow backbone that
// turns a raw novel into a final short-form video; each Stage
// reads the previous Stage's output, runs its own logic, and
// writes a structured artefact to SQLite + (optionally) the
// asset store.
//
// The 14 Stages are listed in ARCHITECTURE 6.2; v5 B1
// implements the first five text-only stages (Stage 0 / 0.5 /
// 1 / 2) so the canvas can go end-to-end from "new project" to
// "asset manifest" without burning any model budget. Stages
// 3-12 follow in B2 once a real LLM is wired in.
//
// This file holds the engine surface (Stage interface, input /
// output / gate types, and the Registry that maps StageID to
// a concrete implementation). The Store (SQLite persistence
// of run state) lives in store.go, and the five concrete
// stages live under stages/stage*.go.
package workflow

import (
	"context"
	"errors"
	"fmt"
	"sync"
)

// StageID is the canonical stage identifier. It matches the
// values hardcoded in provider.stageDefaults so a Stage can ask
// for "the model key my stage should use" without duplicating
// the lookup logic.
type StageID string

const (
	Stage0Script      StageID = "stage_0"
	Stage05Episode    StageID = "stage_0_5"
	Stage1Init        StageID = "stage_1"
	Stage2Assets      StageID = "stage_2"
	Stage3aCharacter  StageID = "stage_3a"
	Stage3bScene      StageID = "stage_3b"
	Stage3cProp       StageID = "stage_3c"
	Stage4Storyboard  StageID = "stage_4"
	Stage5Image       StageID = "stage_5"
	Stage6Video       StageID = "stage_6"
	Stage7QA          StageID = "stage_7"
	Stage8Subtitles   StageID = "stage_8"
	Stage9Concat      StageID = "stage_9"
	Stage10Burn       StageID = "stage_10"
	Stage11Final      StageID = "stage_11"
	Stage12Review     StageID = "stage_12"
)

// AllStages is the canonical stage order. B1 only registers
// the first four; B2 adds the rest. The slice is used by
// /api/v1/projects/{id}/workflow/state to report progress.
var AllStages = []StageID{
	Stage0Script, Stage05Episode, Stage1Init, Stage2Assets,
	Stage3aCharacter, Stage3bScene, Stage3cProp, Stage4Storyboard,
	Stage5Image, Stage6Video, Stage7QA, Stage8Subtitles,
	Stage9Concat, Stage10Burn, Stage11Final, Stage12Review,
}

// Common errors. Stages may wrap these with errors.Is to
// surface richer context to the HTTP layer.
var (
	ErrNotFound      = errors.New("workflow: stage not registered")
	ErrAlreadyRun    = errors.New("workflow: stage already ran for this project; re-run requires explicit flag")
	ErrInvalidInput  = errors.New("workflow: invalid stage input")
	ErrGateFailed    = errors.New("workflow: gate check failed")
)

// StageInput is the uniform input every Stage receives. The
// PID (project id) is mandatory (the engine scopes all state
// to a project). Params is the stage-specific knob bag (e.g.
// "source_text" for Stage 0, "target_episode_count" for
// Stage 0.5). Upstream is the merged output of all earlier
// stages, indexed by stage ID, so a Stage never has to query
// the Store for its predecessor.
type StageInput struct {
	PID         string                 `json:"project_id"`
	Params      map[string]interface{} `json:"params"`
	Upstream    map[StageID]StageOutput `json:"upstream"`
	ProjectKeys map[string]string      `json:"project_keys"` // per-project model overrides (e.g. "llm" -> "llm:dashscope:qwen3.7-plus")
}

// StageOutput is what each Stage produces. Data is a free-form
// JSON-serialisable bag the next Stage knows how to consume.
// Artifacts lists the asset files generated this run (kept
// light for B1; the Asset table is the canonical record).
type StageOutput struct {
	Success   bool                   `json:"success"`
	Data      map[string]interface{} `json:"data"`
	Artifacts []Artifact             `json:"artifacts"`
	// CostRMB is the summed RMB cost of all LLM / provider
	// calls this Stage made during Execute. Populated by
	// the stage itself; stages that don't talk to a model
	// leave it at 0. The StageRunner reads this after
	// Execute to roll the per-stage cost up to the parent
	// Task. JSON-serialised so SSE consumers can see the
	// running total without a second round-trip.
	CostRMB float64 `json:"cost_rmb"`
	// LLMModel is the actual model name the Stage ended
	// up calling. "qwen3.7-plus" for real DashScope hits,
	// "mock:mock-chat" when the LLM fallback chain was
	// exhausted and the mock kicked in. Empty when the
	// Stage made no LLM call. Used by the task panel to
	// show "this task ran on the mock / on a real model"
	// so users can see degraded runs at a glance.
	LLMModel string `json:"llm_model"`
}

// Artifact describes a single file a Stage produced.
type Artifact struct {
	Type string `json:"type"` // asset type: "script" / "episode_plan" / etc.
	ID   string `json:"id"`   // stable id within the project
	Path string `json:"path"` // storage key (relative to data/storage)
}

// GateResult is the outcome of a Stage's gate check. Score
// is 0-100; Details enumerates individual checks so the UI
// can show "1 of 4 gate checks failed" rather than a flat
// pass/fail.
type GateResult struct {
	Pass    bool        `json:"pass"`
	Score   float64     `json:"score"`
	Details []GateCheck `json:"details"`
}

// GateCheck is one named check inside a GateResult.
type GateCheck struct {
	Name    string `json:"name"`
	Passed  bool   `json:"passed"`
	Message string `json:"message"`
	Weight  int    `json:"weight"`
}

// Stage is the interface every pipeline stage implements.
// EstimateCost / EstimatedDuration are best-effort; Stages
// that cannot estimate (e.g. Stage 0 until the novel is
// parsed) return 0 + nil.
type Stage interface {
	ID() StageID
	DisplayName() string
	Description() string
	Execute(ctx context.Context, input StageInput) (StageOutput, error)
	Gate(input StageInput, output StageOutput) (GateResult, error)
	EstimateCost(input StageInput) (float64, error)
	EstimatedDuration(input StageInput) (int64, error) // milliseconds
}

// Registry holds the concrete stages. Engine code looks up
// a Stage by ID through Registry.Get. The registry is
// concurrency-safe; B1 registers stages at process start.
type Registry struct {
	mu     sync.RWMutex
	stages map[StageID]Stage
}

// NewRegistry returns an empty registry. Use Register to add
// stages; the workflow handler reads them at request time.
func NewRegistry() *Registry {
	return &Registry{stages: make(map[StageID]Stage)}
}

// Register adds a stage. Duplicate IDs overwrite (useful for
// tests; the production main.go only registers once).
func (r *Registry) Register(s Stage) {
	r.mu.Lock()
	defer r.mu.Unlock()
	r.stages[s.ID()] = s
}

// Get returns the stage for an ID, or ErrNotFound.
func (r *Registry) Get(id StageID) (Stage, error) {
	r.mu.RLock()
	defer r.mu.RUnlock()
	s, ok := r.stages[id]
	if !ok {
		return nil, fmt.Errorf("%w: %s", ErrNotFound, id)
	}
	return s, nil
}

// List returns all registered stages (B1 returns 4, B2 returns
// 14). The slice is in the order callers prefer; v5 does not
// promise a particular order here.
func (r *Registry) List() []Stage {
	r.mu.RLock()
	defer r.mu.RUnlock()
	out := make([]Stage, 0, len(r.stages))
	for _, s := range r.stages {
		out = append(out, s)
	}
	return out
}
