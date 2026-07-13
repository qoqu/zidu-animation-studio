package connection

import (
	"context"
	"database/sql"
	"errors"
	"fmt"
	"time"

	"github.com/google/uuid"
)

var ErrNotFound = errors.New("connection not found")
var ErrInvalidType = errors.New("invalid connection type")

type ConnectionType string

const (
	TypeDataFlow    ConnectionType = "data_flow"
	TypeControlFlow ConnectionType = "control_flow"
	TypeDependency  ConnectionType = "dependency"
)

var allTypes = map[ConnectionType]bool{
	TypeDataFlow: true, TypeControlFlow: true, TypeDependency: true,
}

func IsValid(t ConnectionType) bool { return allTypes[t] }

type Connection struct {
	ID             string         `json:"id"`
	ProjectID      string         `json:"project_id"`
	FromNodeID     string         `json:"from_node_id"`
	FromPort       string         `json:"from_port"`
	ToNodeID       string         `json:"to_node_id"`
	ToPort         string         `json:"to_port"`
	ConnectionType ConnectionType `json:"connection_type"`
	CreatedAt      time.Time      `json:"created_at"`
}

type CreateInput struct {
	ProjectID      string         `json:"project_id"`
	FromNodeID     string         `json:"from_node_id"`
	FromPort       string         `json:"from_port"`
	ToNodeID       string         `json:"to_node_id"`
	ToPort         string         `json:"to_port"`
	ConnectionType ConnectionType `json:"connection_type"`
}

type Store struct{ db *sql.DB }

func NewStore(db *sql.DB) *Store { return &Store{db: db} }

// DB exposes the underlying handle for callers that need to run raw
// SQL outside the Store's CRUD surface (e.g. the history package
// re-inserting a tombstoned connection).
func (s *Store) DB() *sql.DB { return s.db }

func (s *Store) Create(ctx context.Context, in CreateInput) (*Connection, error) {
	if !IsValid(in.ConnectionType) {
		return nil, fmt.Errorf("%w: %q", ErrInvalidType, in.ConnectionType)
	}
	if in.FromPort == "" {
		in.FromPort = "output"
	}
	if in.ToPort == "" {
		in.ToPort = "input"
	}
	if in.FromNodeID == in.ToNodeID {
		return nil, errors.New("cannot connect node to itself")
	}
	c := &Connection{
		ID: uuid.NewString(), ProjectID: in.ProjectID,
		FromNodeID: in.FromNodeID, FromPort: in.FromPort,
		ToNodeID: in.ToNodeID, ToPort: in.ToPort,
		ConnectionType: in.ConnectionType, CreatedAt: time.Now().UTC(),
	}
	_, err := s.db.ExecContext(ctx, `
		INSERT INTO connections (id, project_id, from_node_id, from_port, to_node_id, to_port, connection_type, created_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?)`,
		c.ID, c.ProjectID, c.FromNodeID, c.FromPort, c.ToNodeID, c.ToPort, c.ConnectionType, c.CreatedAt)
	if err != nil {
		return nil, fmt.Errorf("insert connection: %w", err)
	}
	return c, nil
}

// Get 2026-07-13 P1-HistoryExt: 供 HistoryHandler undo 前抓 Before snapshot 用.
// 找不到返 ErrNotFound.
func (s *Store) Get(ctx context.Context, id string) (*Connection, error) {
	row := s.db.QueryRowContext(ctx, `
		SELECT id, project_id, from_node_id, from_port, to_node_id, to_port, connection_type, created_at
		FROM connections WHERE id = ?`, id)
	c := &Connection{}
	err := row.Scan(&c.ID, &c.ProjectID, &c.FromNodeID, &c.FromPort, &c.ToNodeID, &c.ToPort, &c.ConnectionType, &c.CreatedAt)
	if err == sql.ErrNoRows {
		return nil, ErrNotFound
	}
	if err != nil {
		return nil, fmt.Errorf("get connection: %w", err)
	}
	return c, nil
}

func (s *Store) ListByProject(ctx context.Context, projectID string) ([]*Connection, error) {
	rows, err := s.db.QueryContext(ctx, `
		SELECT id, project_id, from_node_id, from_port, to_node_id, to_port, connection_type, created_at
		FROM connections WHERE project_id = ? ORDER BY created_at ASC`, projectID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []*Connection
	for rows.Next() {
		var c Connection
		if err := rows.Scan(&c.ID, &c.ProjectID, &c.FromNodeID, &c.FromPort,
			&c.ToNodeID, &c.ToPort, &c.ConnectionType, &c.CreatedAt); err != nil {
			return nil, err
		}
		out = append(out, &c)
	}
	return out, rows.Err()
}

func (s *Store) Delete(ctx context.Context, id string) error {
	res, err := s.db.ExecContext(ctx, `DELETE FROM connections WHERE id=?`, id)
	if err != nil {
		return err
	}
	n, _ := res.RowsAffected()
	if n == 0 {
		return ErrNotFound
	}
	return nil
}
