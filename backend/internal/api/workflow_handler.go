// Package api: workflow_handler exposes the 14-Stage pipeline
// over HTTP. B1 ships 4 endpoints:
//
//   GET  /api/v1/workflow/stages                       list registered stages
//   GET  /api/v1/projects/{pid}/workflow/state        list every run for a project
//   GET  /api/v1/workflow/runs/{rid}                   fetch one run record
//   POST /api/v1/projects/{pid}/workflow/stages/{sid}  run a single stage
//
// The 14-stage run-all (POST /workflow/run) and the SSE
// progress stream are part of B2.
package api

import (
	"encoding/json"
	"errors"
	"net/http"
	"strings"

	"github.com/go-chi/chi/v5"
	"zidu-animation-studio-v5/backend/internal/project"
	"zidu-animation-studio-v5/backend/internal/workflow"
)

type WorkflowHandler struct {
	store    *workflow.Store
	registry *workflow.Registry
	projects *project.Store
}

func NewWorkflowHandler(store *workflow.Store, registry *workflow.Registry, projects *project.Store) *WorkflowHandler {
	return &WorkflowHandler{store: store, registry: registry, projects: projects}
}

func (h *WorkflowHandler) Routes() http.Handler {
	r := chi.NewRouter()

	// Global (not project-scoped) endpoints.
	r.Get("/stages", h.listStages)

	// Project-scoped endpoints. The {pid} is the project UUID.
	r.Route("/projects/{pid}", func(pr chi.Router) {
		pr.Get("/state", h.projectState)
		pr.Post("/stages/{sid}", h.runStage)
	})

	// Run-scoped (single run).
	r.Get("/runs/{rid}", h.getRun)

	return r
}

// listStages returns every registered stage. B1 returns 4;
// B2 will return 14 as more stages land.
func (h *WorkflowHandler) listStages(w http.ResponseWriter, r *http.Request) {
	stages := h.registry.List()
	out := make([]map[string]interface{}, 0, len(stages))
	for _, s := range stages {
		out = append(out, map[string]interface{}{
			"id":           string(s.ID()),
			"display_name": s.DisplayName(),
			"description":  s.Description(),
		})
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{"stages": out})
}

// projectState returns every run (newest first) for a project.
// The canvas polls this to render the per-stage progress UI.
func (h *WorkflowHandler) projectState(w http.ResponseWriter, r *http.Request) {
	pid := chi.URLParam(r, "pid")
	runs, err := h.store.ListByProject(r.Context(), pid)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	if runs == nil {
		runs = []*workflow.Run{}
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{"runs": runs})
}

// getRun returns one run by id. Used by the canvas detail view.
func (h *WorkflowHandler) getRun(w http.ResponseWriter, r *http.Request) {
	rid := chi.URLParam(r, "rid")
	run, err := h.store.Get(r.Context(), rid)
	if err != nil {
		if errors.Is(err, workflow.ErrNotFound) {
			writeError(w, http.StatusNotFound, err)
			return
		}
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	writeJSON(w, http.StatusOK, run)
}

// runStageInput is the JSON body for POST run. UpstreamParams
// are forwarded into Stage.Params (e.g. "source_text" for
// Stage 0).
type runStageInput struct {
	Params map[string]interface{} `json:"params"`
}

// runStage runs one stage end-to-end. The body is optional;
// for stages that need an input (Stage 0 needs source_text)
// the caller passes it via params. Upstream outputs are
// pulled from the Store so the caller never has to chain
// stages manually.
func (h *WorkflowHandler) runStage(w http.ResponseWriter, r *http.Request) {
	pid := chi.URLParam(r, "pid")
	sid := workflow.StageID(chi.URLParam(r, "sid"))

	stage, err := h.registry.Get(sid)
	if err != nil {
		writeError(w, http.StatusNotFound, err)
		return
	}

	var in runStageInput
	if r.ContentLength > 0 {
		if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
			writeError(w, http.StatusBadRequest, err)
			return
		}
	}

	// Build upstream map: pull the latest successful run for
	// every earlier stage (per workflow.AllStages order).
	upstream := map[workflow.StageID]workflow.StageOutput{}
	for _, earlier := range workflow.AllStages {
		if earlier == sid {
			break
		}
		prevRun, err := h.store.LatestByStage(r.Context(), pid, earlier)
		if err != nil || prevRun == nil {
			continue
		}
		if prevRun.State != workflow.RunSucceeded {
			continue
		}
		var out workflow.StageOutput
		if jerr := json.Unmarshal([]byte(prevRun.OutputJSON), &out); jerr == nil {
			upstream[earlier] = out
		}
	}

	// Create the run record, mark running, execute, gate,
	// finish. Errors at any step are written to the run row
	// (state = failed) and surfaced in the HTTP response so
	// the UI can show the gate detail rather than a 500.
	run, err := h.store.Create(r.Context(), pid, sid)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}
	if err := h.store.MarkRunning(r.Context(), run.ID); err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}

	// Load project default_model_keys so stages can use
	// project-level model overrides via the resolver.
	var projectKeys map[string]string
	if h.projects != nil {
		proj, err := h.projects.Get(r.Context(), pid)
		if err == nil && proj.DefaultModelKeys != nil {
			projectKeys = proj.DefaultModelKeys
		}
	}

	input := workflow.StageInput{
		PID:         pid,
		Params:      in.Params,
		Upstream:    upstream,
		ProjectKeys: projectKeys,
	}
	out, execErr := stage.Execute(r.Context(), input)
	gate, _ := stage.Gate(input, out)

	finalState := workflow.RunSucceeded
	if execErr != nil {
		finalState = workflow.RunFailed
	} else if !gate.Pass {
		finalState = workflow.RunFailed
	}
	if err := h.store.Finish(r.Context(), run.ID, finalState, out, gate, execErr); err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}

	// Re-read the row so the response carries the final
	// started_at / finished_at / state values.
	final, err := h.store.Get(r.Context(), run.ID)
	if err != nil {
		writeError(w, http.StatusInternalServerError, err)
		return
	}

	status := http.StatusOK
	if finalState == workflow.RunFailed {
		// 200 + state=failed is more useful than 422: the
		// caller wants to inspect gate details, not handle
		// an opaque failure.
		status = http.StatusOK
		_ = strings.TrimSpace // keep import
	}
	writeJSON(w, status, map[string]interface{}{
		"run":   final,
		"stage": map[string]interface{}{
			"id":           string(stage.ID()),
			"display_name": stage.DisplayName(),
		},
	})
}
