package storage

import (
	"database/sql"
	"encoding/json"
	"errors"
	"time"
)

// SystemSetting is one row in system_settings: a single key
// with arbitrary JSON value. Used for global config that is
// not tied to any specific project (AI 接入设置, default
// model key mapping, etc.). Project-level config takes
// precedence on load (project.ai_settings ?? system.ai_settings).
type SystemSetting struct {
	Key       string
	ValueJSON string
	UpdatedAt time.Time
}

const SystemKeyAISettings = "ai_settings_global"

// SystemStore wraps system_settings CRUD.
type SystemStore struct {
	db *sql.DB
}

func NewSystemStore(db *sql.DB) *SystemStore {
	return &SystemStore{db: db}
}

// GetJSON returns the value JSON string for a key. Returns
// ("{}", nil) if the key does not exist; the caller can
// json.Unmarshal without a separate "found" check.
func (s *SystemStore) GetJSON(key string) (string, error) {
	var v string
	err := s.db.QueryRow(
		"SELECT value_json FROM system_settings WHERE key = ?", key,
	).Scan(&v)
	if errors.Is(err, sql.ErrNoRows) {
		return "{}", nil
	}
	if err != nil {
		return "", err
	}
	return v, nil
}

// Get returns the value as a parsed map. Empty map if key
// is missing or value is empty.
func (s *SystemStore) Get(key string) (map[string]any, error) {
	raw, err := s.GetJSON(key)
	if err != nil {
		return nil, err
	}
	if raw == "" || raw == "{}" {
		return map[string]any{}, nil
	}
	var out map[string]any
	if err := json.Unmarshal([]byte(raw), &out); err != nil {
		return nil, err
	}
	return out, nil
}

// SetJSON writes the value (raw JSON string) under key,
// upsert by primary key. The stored value is whatever the
// caller passes; validation is the caller's responsibility.
func (s *SystemStore) SetJSON(key, valueJSON string) error {
	_, err := s.db.Exec(`
		INSERT INTO system_settings (key, value_json, updated_at)
		VALUES (?, ?, ?)
		ON CONFLICT(key) DO UPDATE SET
			value_json = excluded.value_json,
			updated_at = excluded.updated_at
	`, key, valueJSON, time.Now().UTC())
	return err
}

// Delete removes a key. No-op if not present.
func (s *SystemStore) Delete(key string) error {
	_, err := s.db.Exec("DELETE FROM system_settings WHERE key = ?", key)
	return err
}
