// store.go handles SQLite persistence for user-added style
// baselines. The 13 built-in rows are not stored; they live
// in style.go as Go constants and register at init() time.
//
// Hydrate() is called once at server startup to push any
// user rows into the in-memory Registry. Insert/Update/Delete
// mutate both the table and the Registry so the next request
// sees the change.
package style

import (
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"time"
)

// Store is the SQLite-backed persistence layer for user-added
// style baselines. It wraps a *sql.DB from the storage
// package; the actual schema lives in internal/storage.
type Store struct {
	db *sql.DB
}

func NewStore(db *sql.DB) *Store {
	return &Store{db: db}
}

// Hydrate reads all user rows from SQLite and Register()s
// them into the in-memory registry. Idempotent: safe to call
// multiple times (Register rejects duplicates). Built-in rows
// are skipped — they don't live in SQLite.
func (s *Store) Hydrate() error {
	rows, err := s.db.Query(`
		SELECT id, display_name, family, description, prefix,
		       core_features_json, negative_prompt, scene_supplement,
		       genres_json, origin, created_at
		FROM style_baselines
		WHERE origin = 'user'
	`)
	if err != nil {
		return fmt.Errorf("query style_baselines: %w", err)
	}
	defer rows.Close()
	for rows.Next() {
		var b Baseline
		var createdAt time.Time
		var coreJSON, genresJSON string
		if err := rows.Scan(&b.ID, &b.DisplayName, &b.Family, &b.Description, &b.Prefix,
			&coreJSON, &b.NegativePrompt, &b.SceneSupplement, &genresJSON, &b.Origin, &createdAt); err != nil {
			return fmt.Errorf("scan style_baseline: %w", err)
		}
		if err := json.Unmarshal([]byte(coreJSON), &b.CoreFeatures); err != nil {
			return fmt.Errorf("decode core_features for %q: %w", b.ID, err)
		}
		if err := json.Unmarshal([]byte(genresJSON), &b.Genres); err != nil {
			return fmt.Errorf("decode genres for %q: %w", b.ID, err)
		}
		b.CreatedAtUnixMs = createdAt.UnixMilli()
		// Re-register may fail (e.g. duplicate id with a
		// built-in); we surface the error so the operator
		// can clean up the conflicting row.
		if err := Default.Register(b); err != nil {
			return fmt.Errorf("hydrate register %q: %w", b.ID, err)
		}
	}
	return rows.Err()
}

// Insert persists a new user-added baseline. The Origin must
// be "user" (built-ins are not stored). Returns ErrDuplicate
// if the id is already taken.
func (s *Store) Insert(b Baseline) error {
	if b.Origin != "user" {
		return fmt.Errorf("style: Insert only accepts origin=user, got %q", b.Origin)
	}
	if b.CreatedAtUnixMs == 0 {
		b.CreatedAtUnixMs = time.Now().UnixMilli()
	}
	coreJSON, err := json.Marshal(b.CoreFeatures)
	if err != nil {
		return err
	}
	genresJSON, err := json.Marshal(b.Genres)
	if err != nil {
		return err
	}
	_, err = s.db.Exec(`
		INSERT INTO style_baselines
		    (id, display_name, family, description, prefix,
		     core_features_json, negative_prompt, scene_supplement,
		     genres_json, origin, created_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
	`, b.ID, b.DisplayName, b.Family, b.Description, b.Prefix,
		string(coreJSON), b.NegativePrompt, b.SceneSupplement,
		string(genresJSON), b.Origin, time.UnixMilli(b.CreatedAtUnixMs))
	if err != nil {
		if isDup(err) {
			return fmt.Errorf("%w: %q", ErrDuplicate, b.ID)
		}
		return err
	}
	return Default.Register(b)
}

// Delete removes a user-added baseline. Built-in rows are
// rejected (origin = "builtin" guard) so the registry can't
// be tampered with via the API.
func (s *Store) Delete(id string) error {
	// Read origin first so we know if the id is built-in.
	b, err := Default.Get(id)
	if err != nil {
		return err
	}
	if b.Origin != "user" {
		return fmt.Errorf("style: cannot delete built-in baseline %q (origin=%s)", id, b.Origin)
	}
	res, err := s.db.Exec(`DELETE FROM style_baselines WHERE id = ? AND origin = 'user'`, id)
	if err != nil {
		return err
	}
	affected, _ := res.RowsAffected()
	if affected == 0 {
		return fmt.Errorf("style: delete %q affected 0 rows", id)
	}
	// Remove from in-memory registry.
	return Default.Unregister(id)
}

// isDup detects SQLite UNIQUE constraint violation.
func isDup(err error) bool {
	if err == nil {
		return false
	}
	s := err.Error()
	return contains(s, "UNIQUE constraint failed") || contains(s, "constraint failed: UNIQUE")
}

func contains(s, sub string) bool {
	for i := 0; i+len(sub) <= len(s); i++ {
		if s[i:i+len(sub)] == sub {
			return true
		}
	}
	return false
}

// Sentinel error for "id already exists". Same as
// Registry's ErrDuplicate but exposed for callers that don't
// import the registry directly.
var ErrAlreadyExists = ErrDuplicate

// Guard against forgetting to import errors elsewhere.
var _ = errors.New
