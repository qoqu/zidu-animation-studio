package asset

import (
	"context"
	"database/sql"
	"encoding/json"
	"errors"
	"fmt"
	"time"

	"github.com/google/uuid"
)

var ErrNotFound = errors.New("asset not found")
var ErrInvalidType = errors.New("invalid asset type")
var ErrInvalidState = errors.New("invalid state transition")

type AssetType string

const (
	TypeCharacter  AssetType = "character"
	TypeScene      AssetType = "scene"
	TypeProp       AssetType = "prop"
	TypeStoryboard AssetType = "storyboard"
	TypeImage      AssetType = "image"
	TypeVideo      AssetType = "video"
	TypeSubtitles  AssetType = "subtitles"
)

var allTypes = map[AssetType]bool{
	TypeCharacter: true, TypeScene: true, TypeProp: true, TypeStoryboard: true,
	TypeImage: true, TypeVideo: true, TypeSubtitles: true,
}

func IsValid(t AssetType) bool { return allTypes[t] }

type AssetState string

const (
	StateDraft           AssetState = "draft"
	StateNeedsUserReview AssetState = "needs_user_review"
	StateApproved        AssetState = "approved"
	StateRejected        AssetState = "rejected"
	StateDeprecated      AssetState = "deprecated"
)

var allStates = map[AssetState]bool{
	StateDraft: true, StateNeedsUserReview: true, StateApproved: true,
	StateRejected: true, StateDeprecated: true,
}

func IsValidState(s AssetState) bool { return allStates[s] }

var allowedTransitions = map[AssetState]map[AssetState]bool{
	StateDraft:           {StateNeedsUserReview: true, StateApproved: true, StateRejected: true, StateDeprecated: true},
	StateNeedsUserReview: {StateApproved: true, StateRejected: true, StateDeprecated: true},
	StateApproved:        {StateDeprecated: true},
	StateRejected:        {StateDraft: true, StateDeprecated: true},
	StateDeprecated:      {},
}

func CanTransition(from, to AssetState) bool {
	m, ok := allowedTransitions[from]
	if !ok {
		return false
	}
	return m[to]
}

type Asset struct {
	ID         string                 `json:"id"`
	ProjectID  string                 `json:"project_id"`
	NodeID     string                 `json:"node_id,omitempty"`
	Type       AssetType              `json:"type"`
	AssetID    string                 `json:"asset_id"`
	Version    int                    `json:"version"`
	State      AssetState             `json:"state"`
	StorageKey string                 `json:"storage_key"`
	Bytes      int64                  `json:"bytes,omitempty"`
	MimeType   string                 `json:"mime_type,omitempty"`
	Width      int                    `json:"width,omitempty"`
	Height     int                    `json:"height,omitempty"`
	Prompt     string                 `json:"prompt,omitempty"`
	Model      string                 `json:"model,omitempty"`
	CostRMB    float64                `json:"cost_rmb,omitempty"`
	Metadata   map[string]interface{} `json:"metadata,omitempty"`
	CreatedAt  time.Time              `json:"created_at"`
	UpdatedAt  time.Time              `json:"updated_at"`
}

type CreateInput struct {
	ProjectID  string                 `json:"project_id"`
	NodeID     string                 `json:"node_id"`
	Type       AssetType              `json:"type"`
	AssetID    string                 `json:"asset_id"`
	StorageKey string                 `json:"storage_key"`
	Prompt     string                 `json:"prompt"`
	Model      string                 `json:"model"`
	Metadata   map[string]interface{} `json:"metadata"`
	// P1-UX-6: optional fields for the auto-mount flow.
	// Zero values fall back to safe defaults (Version=1,
	// State=draft, Bytes/MimeType/CostRMB=0/"") so existing
	// callers keep working without changes.
	Version  int        `json:"version,omitempty"`
	State    AssetState `json:"state,omitempty"`
	Bytes    int64      `json:"bytes,omitempty"`
	MimeType string      `json:"mime_type,omitempty"`
	CostRMB  float64    `json:"cost_rmb,omitempty"`
}

type UpdateInput struct {
	State    *AssetState             `json:"state,omitempty"`
	Metadata *map[string]interface{} `json:"metadata,omitempty"`
	Prompt   *string                 `json:"prompt,omitempty"`
}

type Store struct{ db *sql.DB }

func NewStore(db *sql.DB) *Store { return &Store{db: db} }

// DB 2026-07-13 P1-HistoryExt: 供 HistoryHandler recreateAsset 直插快照用.
func (s *Store) DB() *sql.DB { return s.db }

func (s *Store) Create(ctx context.Context, in CreateInput) (*Asset, error) {
	if !IsValid(in.Type) {
		return nil, fmt.Errorf("%w: %q", ErrInvalidType, in.Type)
	}
	if in.AssetID == "" {
		return nil, errors.New("asset_id required")
	}
	if in.StorageKey == "" {
		return nil, errors.New("storage_key required")
	}
	if in.Metadata == nil {
		in.Metadata = map[string]interface{}{}
	}
	// P1-UX-6: apply safe defaults for new optional fields
	// (Version / State / Bytes / MimeType / CostRMB) when
	// the caller leaves them at zero value.
	version := in.Version
	if version <= 0 {
		version = 1
	}
	state := in.State
	if state == "" {
		state = StateDraft
	}
	metaJSON, _ := json.Marshal(in.Metadata)
	now := time.Now().UTC()
	a := &Asset{
		ID: uuid.NewString(), ProjectID: in.ProjectID, NodeID: in.NodeID,
		Type: in.Type, AssetID: in.AssetID, Version: version, State: state,
		StorageKey: in.StorageKey, Prompt: in.Prompt, Model: in.Model,
		Bytes:    in.Bytes,
		MimeType: in.MimeType,
		CostRMB:  in.CostRMB,
		Metadata: in.Metadata, CreatedAt: now, UpdatedAt: now,
	}
	_, err := s.db.ExecContext(ctx, `
		INSERT INTO assets (id, project_id, node_id, type, asset_id, version, state, storage_key, bytes, mime_type, prompt, model, cost_rmb, metadata_json, created_at, updated_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
		a.ID, a.ProjectID, nullString(a.NodeID), a.Type, a.AssetID, a.Version, a.State,
		a.StorageKey, a.Bytes, nullString(a.MimeType), a.Prompt, a.Model, a.CostRMB, string(metaJSON), a.CreatedAt, a.UpdatedAt)
	if err != nil {
		return nil, fmt.Errorf("insert asset: %w", err)
	}
	return a, nil
}

func (s *Store) Get(ctx context.Context, id string) (*Asset, error) {
	row := s.db.QueryRowContext(ctx, `
		SELECT id, project_id, COALESCE(node_id, ''), type, asset_id, version, state, storage_key,
		       COALESCE(bytes, 0), COALESCE(mime_type, ''), COALESCE(width, 0), COALESCE(height, 0),
		       COALESCE(prompt, ''), COALESCE(model, ''), COALESCE(cost_rmb, 0), metadata_json, created_at, updated_at
		FROM assets WHERE id = ?`, id)
	return scanAsset(row)
}

func (s *Store) ListByProject(ctx context.Context, projectID string) ([]*Asset, error) {
	rows, err := s.db.QueryContext(ctx, `
		SELECT id, project_id, COALESCE(node_id, ''), type, asset_id, version, state, storage_key,
		       COALESCE(bytes, 0), COALESCE(mime_type, ''), COALESCE(width, 0), COALESCE(height, 0),
		       COALESCE(prompt, ''), COALESCE(model, ''), COALESCE(cost_rmb, 0), metadata_json, created_at, updated_at
		FROM assets WHERE project_id = ? ORDER BY created_at ASC`, projectID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []*Asset
	for rows.Next() {
		a, err := scanAsset(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, a)
	}
	return out, rows.Err()
}

func (s *Store) ListByAssetID(ctx context.Context, projectID, assetID string) ([]*Asset, error) {
	rows, err := s.db.QueryContext(ctx, `
		SELECT id, project_id, COALESCE(node_id, ''), type, asset_id, version, state, storage_key,
		       COALESCE(bytes, 0), COALESCE(mime_type, ''), COALESCE(width, 0), COALESCE(height, 0),
		       COALESCE(prompt, ''), COALESCE(model, ''), COALESCE(cost_rmb, 0), metadata_json, created_at, updated_at
		FROM assets WHERE project_id = ? AND asset_id = ? ORDER BY version ASC`, projectID, assetID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []*Asset
	for rows.Next() {
		a, err := scanAsset(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, a)
	}
	return out, rows.Err()
}

func (s *Store) Update(ctx context.Context, id string, in UpdateInput) (*Asset, error) {
	existing, err := s.Get(ctx, id)
	if err != nil {
		return nil, err
	}
	if in.State != nil {
		if !IsValidState(*in.State) {
			return nil, fmt.Errorf("%w: %q", ErrInvalidState, *in.State)
		}
		if existing.State != *in.State && !CanTransition(existing.State, *in.State) {
			return nil, fmt.Errorf("%w: %s -> %s", ErrInvalidState, existing.State, *in.State)
		}
		existing.State = *in.State
	}
	if in.Prompt != nil {
		existing.Prompt = *in.Prompt
	}
	if in.Metadata != nil {
		existing.Metadata = *in.Metadata
	}
	existing.UpdatedAt = time.Now().UTC()
	metaJSON, _ := json.Marshal(existing.Metadata)
	_, err = s.db.ExecContext(ctx, `
		UPDATE assets SET state=?, prompt=?, metadata_json=?, updated_at=?
		WHERE id=?`,
		existing.State, existing.Prompt, string(metaJSON), existing.UpdatedAt, id)
	if err != nil {
		return nil, err
	}
	return existing, nil
}

func (s *Store) Delete(ctx context.Context, id string) error {
	res, err := s.db.ExecContext(ctx, `DELETE FROM assets WHERE id=?`, id)
	if err != nil {
		return err
	}
	n, _ := res.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}

type scanner interface{ Scan(dest ...interface{}) error }

func scanAsset(s scanner) (*Asset, error) {
	var a Asset
	var metaRaw string
	err := s.Scan(&a.ID, &a.ProjectID, &a.NodeID, &a.Type, &a.AssetID, &a.Version, &a.State,
		&a.StorageKey, &a.Bytes, &a.MimeType, &a.Width, &a.Height,
		&a.Prompt, &a.Model, &a.CostRMB, &metaRaw, &a.CreatedAt, &a.UpdatedAt)
	if errors.Is(err, sql.ErrNoRows) {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, err
	}
	_ = json.Unmarshal([]byte(metaRaw), &a.Metadata)
	if a.Metadata == nil {
		a.Metadata = map[string]interface{}{}
	}
	return &a, nil
}

func nullString(s string) interface{} {
	if s == "" {
		return nil
	}
	return s
}
