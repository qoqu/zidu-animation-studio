package project

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/google/uuid"
)

var ErrNotFound = errors.New("project not found")

type Project struct {
	ID              string            `json:"id"`
	Title           string            `json:"title"`
	Description     string            `json:"description"`
	SourceType      string            `json:"source_type"`
	SourceRef       string            `json:"source_ref"`
	StyleBaselineID string            `json:"style_baseline_id"`
	RootDir         string            `json:"root_dir"`
	// DefaultModelKeys is the per-project model fallback. Keys are
	// capability class strings ("image", "video", "llm", "audio")
	// or capability names ("text2image", "i2i", "t2v", "chat") —
	// capability-class lookups are exact, capability-name lookups
	// fall through to the class. Values are provider keys
	// ("type:vendor:model", e.g. "image:dashscope:qwen-image-plus").
	// Consulted by provider.ResolveModelKey when a node has no
	// ModelKey of its own.
	DefaultModelKeys map[string]string `json:"default_model_keys"`
	CreatedAt        time.Time         `json:"created_at"`
	UpdatedAt        time.Time         `json:"updated_at"`
}

type CreateInput struct {
	Title            string            `json:"title"`
	Description      string            `json:"description"`
	SourceType       string            `json:"source_type"`
	SourceRef        string            `json:"source_ref"`
	StyleBaselineID  string            `json:"style_baseline_id"`
	DefaultModelKeys map[string]string `json:"default_model_keys"`
}

// UpdateInput is the partial update for a project. Today only
// DefaultModelKeys is mutable. Add *string / *map fields here
// when titles etc. become editable post-create.
type UpdateInput struct {
	DefaultModelKeys *map[string]string `json:"default_model_keys,omitempty"`
}

type Store struct {
	db *sql.DB
}

func NewStore(db *sql.DB) *Store { return &Store{db: db} }

func (s *Store) Create(ctx context.Context, in CreateInput) (*Project, error) {
	if in.Title == "" {
		return nil, errors.New("title is required")
	}
	if in.SourceType == "" {
		in.SourceType = "original"
	}
	if in.DefaultModelKeys == nil {
		in.DefaultModelKeys = map[string]string{}
	}
	dmJSON, _ := json.Marshal(in.DefaultModelKeys)
	now := time.Now().UTC()
	p := &Project{
		ID:              uuid.NewString(),
		Title:           in.Title,
		Description:     in.Description,
		SourceType:      in.SourceType,
		SourceRef:       in.SourceRef,
		StyleBaselineID: in.StyleBaselineID,
		RootDir:         fmt.Sprintf("./data/projects/%s", uuid.NewString()),
		DefaultModelKeys: in.DefaultModelKeys,
		CreatedAt:       now,
		UpdatedAt:       now,
	}
	_, err := s.db.ExecContext(ctx, `
		INSERT INTO projects (id, title, description, source_type, source_ref, style_baseline_id, root_dir, default_model_keys_json, created_at, updated_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
		p.ID, p.Title, p.Description, p.SourceType, p.SourceRef, p.StyleBaselineID, p.RootDir, string(dmJSON), p.CreatedAt, p.UpdatedAt)
	if err != nil {
		return nil, fmt.Errorf("insert project: %w", err)
	}
	return p, nil
}

func (s *Store) Get(ctx context.Context, id string) (*Project, error) {
	row := s.db.QueryRowContext(ctx, `
		SELECT id, title, description, source_type, source_ref, style_baseline_id, root_dir, default_model_keys_json, created_at, updated_at
		FROM projects WHERE id = ?`, id)
	var p Project
	var dmRaw string
	err := row.Scan(&p.ID, &p.Title, &p.Description, &p.SourceType, &p.SourceRef, &p.StyleBaselineID, &p.RootDir, &dmRaw, &p.CreatedAt, &p.UpdatedAt)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	_ = json.Unmarshal([]byte(dmRaw), &p.DefaultModelKeys)
	if p.DefaultModelKeys == nil {
		p.DefaultModelKeys = map[string]string{}
	}
	return &p, nil
}

func (s *Store) List(ctx context.Context) ([]*Project, error) {
	rows, err := s.db.QueryContext(ctx, `
		SELECT id, title, description, source_type, source_ref, style_baseline_id, root_dir, default_model_keys_json, created_at, updated_at
		FROM projects ORDER BY created_at DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []*Project
	for rows.Next() {
		var p Project
		var dmRaw string
		if err := rows.Scan(&p.ID, &p.Title, &p.Description, &p.SourceType, &p.SourceRef, &p.StyleBaselineID, &p.RootDir, &dmRaw, &p.CreatedAt, &p.UpdatedAt); err != nil {
			return nil, err
		}
		_ = json.Unmarshal([]byte(dmRaw), &p.DefaultModelKeys)
		if p.DefaultModelKeys == nil {
			p.DefaultModelKeys = map[string]string{}
		}
		out = append(out, &p)
	}
	return out, rows.Err()
}

func (s *Store) Delete(ctx context.Context, id string) error {
	res, err := s.db.ExecContext(ctx, `DELETE FROM projects WHERE id = ?`, id)
	if err != nil {
		return err
	}
	n, _ := res.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}

// Update applies a partial update. Today only DefaultModelKeys is
// supported; nil pointers are no-ops. The function returns the
// reloaded project (with the freshly stored JSON column decoded)
// so callers see exactly what was persisted.
func (s *Store) Update(ctx context.Context, id string, in UpdateInput) (*Project, error) {
	existing, err := s.Get(ctx, id)
	if err != nil {
		return nil, err
	}
	if in.DefaultModelKeys != nil {
		existing.DefaultModelKeys = *in.DefaultModelKeys
		if existing.DefaultModelKeys == nil {
			existing.DefaultModelKeys = map[string]string{}
		}
	}
	existing.UpdatedAt = time.Now().UTC()
	dmJSON, _ := json.Marshal(existing.DefaultModelKeys)
	_, err = s.db.ExecContext(ctx, `
		UPDATE projects SET default_model_keys_json=?, updated_at=?
		WHERE id=?`,
		string(dmJSON), existing.UpdatedAt, id)
	if err != nil {
		return nil, err
	}
	return existing, nil
}

// GetAISettingsBlob returns the raw ai_settings_json column
// for a project. Empty string is not an error (the project
// exists but has no settings yet). v6 P1-UX-fox: small thin
// wrapper so the API handler can read the canvas composer
// state without leaking the full Project struct.
func (s *Store) GetAISettingsBlob(ctx context.Context, id string) (string, error) {
	var blob sql.NullString
	err := s.db.QueryRowContext(ctx,
		`SELECT ai_settings_json FROM projects WHERE id=?`, id).Scan(&blob)
	if err != nil {
		return "", err
	}
	if !blob.Valid {
		return "", nil
	}
	return blob.String, nil
}

// SetAISettingsBlob overwrites the ai_settings_json column.
// Pass an empty string to clear. No size limit is enforced
// here; the schema migration set the column to TEXT.
func (s *Store) SetAISettingsBlob(ctx context.Context, id, blob string) error {
	_, err := s.db.ExecContext(ctx,
		`UPDATE projects SET ai_settings_json=?, updated_at=? WHERE id=?`,
		blob, time.Now().UTC(), id)
	return err
}
