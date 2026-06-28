package workflow

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/google/uuid"
)

// RunState is the lifecycle of a single (project, stage)
// execution. State transitions:
//
//	pending -> running -> (succeeded | failed)
//
// B1 treats a stage as atomic (a stage either runs to
// completion or fails); the running state exists so a UI
// can poll for progress and a restart of the server can
// detect a half-finished run and re-run it.
type RunState string

const (
	RunPending   RunState = "pending"
	RunRunning   RunState = "running"
	RunSucceeded RunState = "succeeded"
	RunFailed    RunState = "failed"
)

// Run is one Stage execution record. The Output is stored as
// raw JSON so callers can decode it into the stage-specific
// structure without the engine needing to know the shape.
type Run struct {
	ID         string    `json:"id"`
	ProjectID  string    `json:"project_id"`
	StageID    StageID   `json:"stage_id"`
	State      RunState  `json:"state"`
	OutputJSON string    `json:"output_json"`
	GateJSON   string    `json:"gate_json"`
	Error      string    `json:"error,omitempty"`
	StartedAt  time.Time `json:"started_at"`
	FinishedAt time.Time `json:"finished_at,omitempty"`
}

// Store persists Run records in SQLite. The table layout is
// one row per (project, stage, attempt) so re-running a
// stage is just an INSERT with a fresh UUID.
type Store struct {
	db *sql.DB
}

// NewStore wraps the shared *sql.DB. The caller owns the DB
// lifecycle (main.go opens / closes it once).
func NewStore(db *sql.DB) *Store {
	return &Store{db: db}
}

// Create inserts a new run record in pending state. The
// caller is expected to Update it through running -> terminal
// state once Execute / Gate complete.
func (s *Store) Create(ctx context.Context, projectID string, stageID StageID) (*Run, error) {
	now := time.Now().UTC()
	r := &Run{
		ID:         uuid.NewString(),
		ProjectID:  projectID,
		StageID:    stageID,
		State:      RunPending,
		StartedAt:  now,
	}
	_, err := s.db.ExecContext(ctx, `
		INSERT INTO workflow_runs (id, project_id, stage_id, state, output_json, gate_json, error, started_at, finished_at)
		VALUES (?, ?, ?, ?, '', '', '', ?, NULL)
	`, r.ID, r.ProjectID, string(r.StageID), string(r.State), r.StartedAt)
	if err != nil {
		return nil, fmt.Errorf("insert workflow_run: %w", err)
	}
	return r, nil
}

// MarkRunning flips pending -> running. Updates StartedAt
// defensively in case the create-then-execute gap was long.
func (s *Store) MarkRunning(ctx context.Context, id string) error {
	_, err := s.db.ExecContext(ctx, `UPDATE workflow_runs SET state = ?, started_at = ? WHERE id = ?`,
		string(RunRunning), time.Now().UTC(), id)
	return err
}

// Finish writes the terminal state + output JSON + optional
// error message. finished_at is set even on failure so the
// caller knows the run is over.
func (s *Store) Finish(ctx context.Context, id string, state RunState, output StageOutput, gate GateResult, runErr error) error {
	outJSON, err := json.Marshal(output)
	if err != nil {
		return fmt.Errorf("marshal output: %w", err)
	}
	gateJSON, err := json.Marshal(gate)
	if err != nil {
		return fmt.Errorf("marshal gate: %w", err)
	}
	errMsg := ""
	if runErr != nil {
		errMsg = runErr.Error()
	}
	_, err = s.db.ExecContext(ctx, `
		UPDATE workflow_runs
		SET state = ?, output_json = ?, gate_json = ?, error = ?, finished_at = ?
		WHERE id = ?
	`, string(state), string(outJSON), string(gateJSON), errMsg, time.Now().UTC(), id)
	if err != nil {
		return fmt.Errorf("update workflow_run: %w", err)
	}
	return nil
}

// Get returns one run by id, or ErrNotFound.
func (s *Store) Get(ctx context.Context, id string) (*Run, error) {
	row := s.db.QueryRowContext(ctx, `
		SELECT id, project_id, stage_id, state, output_json, gate_json, error, started_at, finished_at
		FROM workflow_runs WHERE id = ?
	`, id)
	return scanRun(row)
}

// LatestByStage returns the most recent run for (project,
// stage). B1 uses this when the engine needs the prior
// stage's output to feed into the current stage. Returns
// (nil, nil) when there is no run yet for that stage.
func (s *Store) LatestByStage(ctx context.Context, projectID string, stageID StageID) (*Run, error) {
	row := s.db.QueryRowContext(ctx, `
		SELECT id, project_id, stage_id, state, output_json, gate_json, error, started_at, finished_at
		FROM workflow_runs
		WHERE project_id = ? AND stage_id = ?
		ORDER BY started_at DESC LIMIT 1
	`, projectID, string(stageID))
	run, err := scanRun(row)
	if err == sql.ErrNoRows {
		return nil, nil
	}
	return run, err
}

// ListByProject returns every run for a project, newest
// first. Used by GET /api/v1/projects/{id}/workflow/state
// to drive the canvas progress UI.
func (s *Store) ListByProject(ctx context.Context, projectID string) ([]*Run, error) {
	rows, err := s.db.QueryContext(ctx, `
		SELECT id, project_id, stage_id, state, output_json, gate_json, error, started_at, finished_at
		FROM workflow_runs
		WHERE project_id = ?
		ORDER BY started_at DESC
	`, projectID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()

	var out []*Run
	for rows.Next() {
		r, err := scanRun(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, r)
	}
	return out, rows.Err()
}

type scanner interface {
	Scan(dest ...interface{}) error
}

func scanRun(s scanner) (*Run, error) {
	var (
		r          Run
		stageID    string
		state      string
		finishedAt sql.NullTime
		errorMsg   sql.NullString
	)
	err := s.Scan(&r.ID, &r.ProjectID, &stageID, &state, &r.OutputJSON, &r.GateJSON, &errorMsg, &r.StartedAt, &finishedAt)
	if err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, fmt.Errorf("scan run: %w", err)
	}
	r.StageID = StageID(stageID)
	r.State = RunState(state)
	r.Error = errorMsg.String
	if finishedAt.Valid {
		r.FinishedAt = finishedAt.Time
	}
	return &r, nil
}
