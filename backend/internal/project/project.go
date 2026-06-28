package project

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"time"

	"github.com/google/uuid"
)

var ErrNotFound = errors.New("project not found")

type Project struct {
	ID              string    `json:"id"`
	Title           string    `json:"title"`
	Description     string    `json:"description"`
	SourceType      string    `json:"source_type"`
	SourceRef       string    `json:"source_ref"`
	StyleBaselineID string    `json:"style_baseline_id"`
	RootDir         string    `json:"root_dir"`
	CreatedAt       time.Time `json:"created_at"`
	UpdatedAt       time.Time `json:"updated_at"`
}

type CreateInput struct {
	Title           string `json:"title"`
	Description     string `json:"description"`
	SourceType      string `json:"source_type"`
	SourceRef       string `json:"source_ref"`
	StyleBaselineID string `json:"style_baseline_id"`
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
	now := time.Now().UTC()
	p := &Project{
		ID:              uuid.NewString(),
		Title:           in.Title,
		Description:     in.Description,
		SourceType:      in.SourceType,
		SourceRef:       in.SourceRef,
		StyleBaselineID: in.StyleBaselineID,
		RootDir:         fmt.Sprintf("./data/projects/%s", uuid.NewString()),
		CreatedAt:       now,
		UpdatedAt:       now,
	}
	_, err := s.db.ExecContext(ctx, `
		INSERT INTO projects (id, title, description, source_type, source_ref, style_baseline_id, root_dir, created_at, updated_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)`,
		p.ID, p.Title, p.Description, p.SourceType, p.SourceRef, p.StyleBaselineID, p.RootDir, p.CreatedAt, p.UpdatedAt)
	if err != nil {
		return nil, fmt.Errorf("insert project: %w", err)
	}
	return p, nil
}

func (s *Store) Get(ctx context.Context, id string) (*Project, error) {
	row := s.db.QueryRowContext(ctx, `
		SELECT id, title, description, source_type, source_ref, style_baseline_id, root_dir, created_at, updated_at
		FROM projects WHERE id = ?`, id)
	var p Project
	err := row.Scan(&p.ID, &p.Title, &p.Description, &p.SourceType, &p.SourceRef, &p.StyleBaselineID, &p.RootDir, &p.CreatedAt, &p.UpdatedAt)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	return &p, nil
}

func (s *Store) List(ctx context.Context) ([]*Project, error) {
	rows, err := s.db.QueryContext(ctx, `
		SELECT id, title, description, source_type, source_ref, style_baseline_id, root_dir, created_at, updated_at
		FROM projects ORDER BY created_at DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []*Project
	for rows.Next() {
		var p Project
		if err := rows.Scan(&p.ID, &p.Title, &p.Description, &p.SourceType, &p.SourceRef, &p.StyleBaselineID, &p.RootDir, &p.CreatedAt, &p.UpdatedAt); err != nil {
			return nil, err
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
