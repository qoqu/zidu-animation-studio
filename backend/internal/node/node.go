package node

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/google/uuid"
)

var ErrNotFound = errors.New("node not found")
var ErrInvalidType = errors.New("invalid node type")

type NodeType string

const (
	// TypeScript = 剧本段落（每集一个节点；集数无上限，metadata.episode 填编号）
	TypeScript        NodeType = "script"
	// TypeEpisodePlan = 集级大纲（beat 骨架；与 script 节点一一对应或一对多）
	TypeEpisodePlan   NodeType = "episode_plan"
	TypeStyleBaseline NodeType = "style_baseline"
	TypeCharacter     NodeType = "character"
	TypeScene         NodeType = "scene"
	TypeProp          NodeType = "prop"
	TypeStoryboard    NodeType = "storyboard"
	TypeImage         NodeType = "image"
	TypeVideo         NodeType = "video"
	TypeSubtitles     NodeType = "subtitles"
	TypeConcatenate   NodeType = "concatenate"
	// TypePost = 后期 (stage_7: 超分/转场) - 2026-07-08 P1-UX-stage7
	TypePost NodeType = "post"
)

var allTypes = map[NodeType]bool{
	TypeScript: true, TypeEpisodePlan: true, TypeStyleBaseline: true,
	TypeCharacter: true, TypeScene: true, TypeProp: true, TypeStoryboard: true,
	TypeImage: true, TypeVideo: true, TypeSubtitles: true, TypeConcatenate: true, TypePost: true,
}

func IsValid(t NodeType) bool { return allTypes[t] }

type Position struct {
	X float64 `json:"x"`
	Y float64 `json:"y"`
}

type Size struct {
	Width  float64 `json:"width"`
	Height float64 `json:"height"`
}

type Node struct {
	ID        string                 `json:"id"`
	ProjectID string                 `json:"project_id"`
	Type      NodeType               `json:"type"`
	Title     string                 `json:"title"`
	Position  Position               `json:"position"`
	Size      Size                   `json:"size"`
	Metadata  map[string]interface{} `json:"metadata"`
	// ModelKey is the optional per-node provider override. Empty
	// string means "use project/stage/global fallback" (see
	// provider.ResolveModelKey). Format: "type:vendor:model",
	// e.g. "image:dashscope:qwen-image-plus". NodeType
	// determines which fallback layer is consulted when ModelKey
	// is empty (e.g. a character node falls back to the
	// project's "image" default, a script node to the "llm"
	// default).
	ModelKey  string                 `json:"model_key"`
	CreatedAt time.Time              `json:"created_at"`
	UpdatedAt time.Time              `json:"updated_at"`
}

type CreateInput struct {
	ProjectID string                 `json:"project_id"`
	Type      NodeType               `json:"type"`
	Title     string                 `json:"title"`
	Position  Position               `json:"position"`
	Size      Size                   `json:"size"`
	Metadata  map[string]interface{} `json:"metadata"`
	ModelKey  string                 `json:"model_key"`
}

type UpdateInput struct {
	Title    *string                 `json:"title,omitempty"`
	Position *Position               `json:"position,omitempty"`
	Size     *Size                   `json:"size,omitempty"`
	Metadata *map[string]interface{} `json:"metadata,omitempty"`
	// ModelKey is a *string so callers can explicitly clear it
	// (pass "") or set a new value. Use a separate field rather
	// than a sentinel value inside Metadata so the JSON API
	// stays clean ("model_key": "image:dashscope:qwen-image-plus"
	// vs "model_key": null).
	ModelKey *string                 `json:"model_key,omitempty"`
}

type Store struct{ db *sql.DB }

func NewStore(db *sql.DB) *Store { return &Store{db: db} }

// DB exposes the underlying handle for callers that need to run raw
// SQL outside the Store's CRUD surface (e.g. the history package
// re-inserting a tombstoned node). Use sparingly; prefer adding a
// Store method when the query is reusable.
func (s *Store) DB() *sql.DB { return s.db }

func (s *Store) Create(ctx context.Context, in CreateInput) (*Node, error) {
	if !IsValid(in.Type) {
		return nil, fmt.Errorf("%w: %q", ErrInvalidType, in.Type)
	}
	if in.Title == "" {
		in.Title = string(in.Type)
	}
	if in.Size.Width == 0 {
		in.Size.Width = 200
	}
	if in.Size.Height == 0 {
		in.Size.Height = 100
	}
	if in.Metadata == nil {
		in.Metadata = map[string]interface{}{}
	}
	metaJSON, _ := json.Marshal(in.Metadata)
	now := time.Now().UTC()
	n := &Node{
		ID: uuid.NewString(), ProjectID: in.ProjectID, Type: in.Type,
		Title: in.Title, Position: in.Position, Size: in.Size,
		Metadata: in.Metadata, ModelKey: in.ModelKey,
		CreatedAt: now, UpdatedAt: now,
	}
	_, err := s.db.ExecContext(ctx, `
		INSERT INTO nodes (id, project_id, type, title, position_x, position_y, width, height, metadata_json, model_key, created_at, updated_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
		n.ID, n.ProjectID, n.Type, n.Title, n.Position.X, n.Position.Y,
		n.Size.Width, n.Size.Height, string(metaJSON), n.ModelKey, n.CreatedAt, n.UpdatedAt)
	if err != nil {
		return nil, fmt.Errorf("insert node: %w", err)
	}
	return n, nil
}

func (s *Store) Get(ctx context.Context, id string) (*Node, error) {
	row := s.db.QueryRowContext(ctx, `
		SELECT id, project_id, type, title, position_x, position_y, width, height, metadata_json, model_key, created_at, updated_at
		FROM nodes WHERE id = ?`, id)
	return scanNode(row)
}

func (s *Store) ListByProject(ctx context.Context, projectID string) ([]*Node, error) {
	rows, err := s.db.QueryContext(ctx, `
		SELECT id, project_id, type, title, position_x, position_y, width, height, metadata_json, model_key, created_at, updated_at
		FROM nodes WHERE project_id = ? ORDER BY created_at ASC`, projectID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []*Node
	for rows.Next() {
		n, err := scanNode(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, n)
	}
	return out, rows.Err()
}

func (s *Store) Update(ctx context.Context, id string, in UpdateInput) (*Node, error) {
	existing, err := s.Get(ctx, id)
	if err != nil {
		return nil, err
	}
	if in.Title != nil {
		existing.Title = *in.Title
	}
	if in.Position != nil {
		existing.Position = *in.Position
	}
	if in.Size != nil {
		existing.Size = *in.Size
	}
	if in.Metadata != nil {
		existing.Metadata = *in.Metadata
	}
	if in.ModelKey != nil {
		existing.ModelKey = *in.ModelKey
	}
	existing.UpdatedAt = time.Now().UTC()
	metaJSON, _ := json.Marshal(existing.Metadata)
	_, err = s.db.ExecContext(ctx, `
		UPDATE nodes SET title=?, position_x=?, position_y=?, width=?, height=?, metadata_json=?, model_key=?, updated_at=?
		WHERE id=?`,
		existing.Title, existing.Position.X, existing.Position.Y,
		existing.Size.Width, existing.Size.Height, string(metaJSON), existing.ModelKey, existing.UpdatedAt, id)
	if err != nil {
		return nil, err
	}
	return existing, nil
}

func (s *Store) Delete(ctx context.Context, id string) error {
	res, err := s.db.ExecContext(ctx, `DELETE FROM nodes WHERE id=?`, id)
	if err != nil {
		return err
	}
	n, _ := res.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}

type scanner interface {
	Scan(dest ...interface{}) error
}

func scanNode(s scanner) (*Node, error) {
	var n Node
	var metaRaw string
	err := s.Scan(&n.ID, &n.ProjectID, &n.Type, &n.Title,
		&n.Position.X, &n.Position.Y, &n.Size.Width, &n.Size.Height,
		&metaRaw, &n.ModelKey, &n.CreatedAt, &n.UpdatedAt)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	_ = json.Unmarshal([]byte(metaRaw), &n.Metadata)
	if n.Metadata == nil {
		n.Metadata = map[string]interface{}{}
	}
	return &n, nil
}
