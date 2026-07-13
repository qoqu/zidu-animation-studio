// Package history implements the undo/redo stack for v5.
//
// Each user-visible mutation (create / update / delete a node or connection,
// update an asset, change an asset's state) is recorded as a HistoryAction
// with a snapshot of "before" and "after". The Record helper inserts an
// action into the history_actions table and returns it; a new mutation
// always clears any pending redo stack (standard editor behaviour).
//
// Undo / Redo is implemented in the API layer: given the most recent
// action, the handler applies the inverse mutation through the regular
// Store methods, then advances the cursor in the history table.
package history

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/google/uuid"
)

// ActionType is the discriminator for recorded mutations.
type ActionType string

const (
	ActionCreateNode       ActionType = "create_node"
	ActionUpdateNode       ActionType = "update_node"
	ActionDeleteNode       ActionType = "delete_node"
	ActionCreateConnection ActionType = "create_connection"
	ActionDeleteConnection ActionType = "delete_connection"
	ActionUpdateAsset      ActionType = "update_asset"
	ActionUpdateState      ActionType = "update_state"
	// 2026-07-13 P1-HistoryExt: asset create/delete 也进 undo 栈
	ActionCreateAsset      ActionType = "create_asset"
	ActionDeleteAsset      ActionType = "delete_asset"
	// P1-UX-fox Step 2: apply a workflow template (creates a batch
	// of nodes + connections in one shot). Undo reverts the entire
	// graph via the After snapshot.
	ActionApplyTemplate    ActionType = "apply_template"
)

// Action is one entry in the undo/redo stack.
type Action struct {
	ID         string                 `json:"id"`
	ProjectID  string                 `json:"project_id"`
	ActionType ActionType             `json:"action_type"`
	TargetID   string                 `json:"target_id"`
	Before     map[string]interface{} `json:"before"`
	After      map[string]interface{} `json:"after"`
	Timestamp  time.Time              `json:"timestamp"`
	UserID     string                 `json:"user_id,omitempty"`
	// cursor is the project-local position in the stack (1-based).
	// 0 means the action is on top of the stack (most recent, undoable).
	// After applying it once, the cursor moves; redo re-applies it.
	Cursor int `json:"cursor"`
}

// StackView is the payload returned by GET /api/v1/projects/{id}/history.
// It exposes the current undo list (newest first) and the redo list
// (oldest first, empty when the cursor sits at the top).
type StackView struct {
	Undo []Action `json:"undo"`
	Redo []Action `json:"redo"`
	// Cursor is the position the next undo/redo will operate on.
	// It points one past the most recent applied action; size of undo
	// is therefore Cursor-1 if 1-based, or 0 when nothing has been
	// undone yet (fresh stack).
	Cursor int `json:"cursor"`
}

var (
	ErrNotFound  = errors.New("history action not found")
	ErrEmpty     = errors.New("history stack is empty")
	ErrBadCursor = errors.New("history cursor out of range")
)

// Store wraps a *sql.DB and provides CRUD over the history_actions table.
type Store struct{ db *sql.DB }

func NewStore(db *sql.DB) *Store { return &Store{db: db} }

// Record inserts a new action at the top of the project's stack. Any
// pending redo actions for the same project (those that sit after the
// current cursor) are discarded, matching standard editor semantics.
func (s *Store) Record(ctx context.Context, a Action) (*Action, error) {
	if a.ID == "" {
		a.ID = uuid.NewString()
	}
	if a.Timestamp.IsZero() {
		a.Timestamp = time.Now().UTC()
	}
	beforeJSON, err := json.Marshal(a.Before)
	if err != nil {
		return nil, fmt.Errorf("marshal before: %w", err)
	}
	afterJSON, err := json.Marshal(a.After)
	if err != nil {
		return nil, fmt.Errorf("marshal after: %w", err)
	}

	tx, err := s.db.BeginTx(ctx, nil)
	if err != nil {
		return nil, err
	}
	defer tx.Rollback()

	// Find the current top cursor for the project.
	var top int
	row := tx.QueryRowContext(ctx,
		`SELECT COALESCE(MAX(cursor), 0) FROM history_actions WHERE project_id = ?`,
		a.ProjectID)
	if err := row.Scan(&top); err != nil {
		return nil, fmt.Errorf("scan top cursor: %w", err)
	}

	// Discard any pending redo entries (those with cursor > top).
	// In our linear model top IS the latest cursor; redo is empty
	// when the stack is at rest. We still purge anything beyond top
	// so the invariant holds even after partial undos.
	if _, err := tx.ExecContext(ctx,
		`DELETE FROM history_actions WHERE project_id = ? AND cursor > ?`,
		a.ProjectID, top); err != nil {
		return nil, fmt.Errorf("purge redo: %w", err)
	}

	a.Cursor = top + 1
	if _, err := tx.ExecContext(ctx, `
		INSERT INTO history_actions
		(id, project_id, action_type, target_id, before_json, after_json, timestamp, user_id, cursor)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
		a.ID, a.ProjectID, string(a.ActionType), a.TargetID,
		string(beforeJSON), string(afterJSON), a.Timestamp, a.UserID, a.Cursor,
	); err != nil {
		return nil, fmt.Errorf("insert action: %w", err)
	}

	if err := tx.Commit(); err != nil {
		return nil, err
	}
	return &a, nil
}

// List returns the project's full stack ordered by cursor descending
// (newest first). The caller is expected to split it into undo/redo
// relative to a cursor supplied by the client.
func (s *Store) List(ctx context.Context, projectID string) ([]Action, error) {
	rows, err := s.db.QueryContext(ctx, `
		SELECT id, project_id, action_type, target_id, before_json, after_json, timestamp, user_id, cursor
		FROM history_actions WHERE project_id = ? ORDER BY cursor DESC`, projectID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []Action
	for rows.Next() {
		var a Action
		var beforeRaw, afterRaw string
		var actionType string
		if err := rows.Scan(&a.ID, &a.ProjectID, &actionType, &a.TargetID,
			&beforeRaw, &afterRaw, &a.Timestamp, &a.UserID, &a.Cursor); err != nil {
			return nil, err
		}
		a.ActionType = ActionType(actionType)
		_ = json.Unmarshal([]byte(beforeRaw), &a.Before)
		if a.Before == nil {
			a.Before = map[string]interface{}{}
		}
		_ = json.Unmarshal([]byte(afterRaw), &a.After)
		if a.After == nil {
			a.After = map[string]interface{}{}
		}
		out = append(out, a)
	}
	return out, rows.Err()
}

// TopCursor returns the highest cursor for a project (0 when empty).
func (s *Store) TopCursor(ctx context.Context, projectID string) (int, error) {
	var top int
	row := s.db.QueryRowContext(ctx,
		`SELECT COALESCE(MAX(cursor), 0) FROM history_actions WHERE project_id = ?`,
		projectID)
	if err := row.Scan(&top); err != nil {
		return 0, err
	}
	return top, nil
}

// GetByCursor returns the action at the given cursor position.
func (s *Store) GetByCursor(ctx context.Context, projectID string, cursor int) (*Action, error) {
	row := s.db.QueryRowContext(ctx, `
		SELECT id, project_id, action_type, target_id, before_json, after_json, timestamp, user_id, cursor
		FROM history_actions WHERE project_id = ? AND cursor = ?`,
		projectID, cursor)
	var a Action
	var beforeRaw, afterRaw string
	var actionType string
	if err := row.Scan(&a.ID, &a.ProjectID, &actionType, &a.TargetID,
		&beforeRaw, &afterRaw, &a.Timestamp, &a.UserID, &a.Cursor); err != nil {
		if errors.Is(err, sql.ErrNoRows) {
			return nil, ErrNotFound
		}
		return nil, err
	}
	a.ActionType = ActionType(actionType)
	_ = json.Unmarshal([]byte(beforeRaw), &a.Before)
	if a.Before == nil {
		a.Before = map[string]interface{}{}
	}
	_ = json.Unmarshal([]byte(afterRaw), &a.After)
	if a.After == nil {
		a.After = map[string]interface{}{}
	}
	return &a, nil
}

// TruncateAfter removes every action with cursor > bound for the project.
// Used after applying an undo so that a subsequent new mutation can
// safely re-record (Record already purges, but TruncateAfter is also
// called from the redo path before a forward replay).
func (s *Store) TruncateAfter(ctx context.Context, projectID string, bound int) error {
	_, err := s.db.ExecContext(ctx,
		`DELETE FROM history_actions WHERE project_id = ? AND cursor > ?`,
		projectID, bound)
	return err
}

// Purge removes every action for a project. Useful when a project is
// deleted, so its history does not orphan.
func (s *Store) Purge(ctx context.Context, projectID string) error {
	_, err := s.db.ExecContext(ctx,
		`DELETE FROM history_actions WHERE project_id = ?`, projectID)
	return err
}
