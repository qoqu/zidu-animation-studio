package provider

import (
	"database/sql"
	"fmt"
	"time"
)

// Preset is a row in provider_presets. Each row represents a
// pre-configured AI provider (image / video / text) that the
// canvas composer can pick from a dropdown. v5 ships with 47
// built-ins mirroring 小狐狸画布 v64 AI_PRESETS; users can also
// add custom presets via POST /api/v1/provider-presets (the
// custom-image / custom-video slots are reserved for this).
//
// The preset key is the stable identifier the client uses to
// reference the preset in aiSettings.modelSettings[key] and
// aiSettings.lastXxxPresetKey. Renaming the key breaks
// persisted user state, so it is not user-editable post-insert.
type Preset struct {
	Key              string    `json:"key"`
	Name             string    `json:"name"`
	Mode             string    `json:"mode"`              // image | video | text
	RequestMode      string    `json:"request_mode"`      // image_generation | video_task | chat_completions | agnes_image_generation | agnes_video_task | ai666_video_task | custom
	APIURL           string    `json:"api_url"`
	Model            string    `json:"model"`
	DefaultSize      string    `json:"default_size"`
	DefaultExtraJSON string    `json:"default_extra_json"`
	IsBuiltin        bool      `json:"is_builtin"`
	Note             string    `json:"note"`
	CreatedAt        time.Time `json:"created_at"`
}

// PresetSeed is the bootstrap shape (no DB-generated fields).
// Mirrors the generated `builtinPresets` table in
// provider_presets_seeds.go.
type PresetSeed struct {
	Key              string
	Name             string
	Mode             string
	RequestMode      string
	APIURL           string
	Model            string
	DefaultSize      string
	DefaultExtraJSON string
	Note             string
}

// PresetStore is the data layer for provider_presets. Lives in
// the storage package conceptually but is colocated with the
// provider package so the resolver + composer can both import
// the same types without circular deps.
type PresetStore struct{ db *sql.DB }

// NewPresetStore wires a PresetStore to an open database.
func NewPresetStore(db *sql.DB) *PresetStore { return &PresetStore{db: db} }

// EnsureBuiltinSeeds inserts any preset from builtinPresets
// that does not already exist in the table. Idempotent: a
// second call is a no-op. Called once at server startup after
// migrations.
func (s *PresetStore) EnsureBuiltinSeeds() error {
	if s == nil || s.db == nil {
		return fmt.Errorf("PresetStore: nil db")
	}
	// Bulk INSERT OR IGNORE is faster than per-row existence
	// check + insert; the table's PRIMARY KEY (key) makes it
	// safe to retry.
	stmt, err := s.db.Prepare(`INSERT OR IGNORE INTO provider_presets
		(key, name, mode, request_mode, api_url, model,
		 default_size, default_extra_json, is_builtin, note, created_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)`)
	if err != nil {
		return fmt.Errorf("prepare seed: %w", err)
	}
	defer stmt.Close()
	now := time.Now().UTC()
	for _, p := range builtinPresets {
		if _, err := stmt.Exec(
			p.Key, p.Name, p.Mode, p.RequestMode, p.APIURL,
			p.Model, p.DefaultSize, p.DefaultExtraJSON, p.Note, now,
		); err != nil {
			return fmt.Errorf("seed %s: %w", p.Key, err)
		}
	}
	return nil
}

// ListByMode returns all presets matching the given mode,
// builtin first then user-added. mode is the case-sensitive
// capability string ("image", "video", "text"). Empty mode
// returns everything.
func (s *PresetStore) ListByMode(mode string) ([]Preset, error) {
	rows, err := s.db.Query(`SELECT key, name, mode, request_mode, api_url, model,
		default_size, default_extra_json, is_builtin, note, created_at
		FROM provider_presets
		WHERE (? = '' OR mode = ?)
		ORDER BY is_builtin DESC, mode, name`, mode, mode)
	if err != nil {
		return nil, fmt.Errorf("list presets: %w", err)
	}
	defer rows.Close()
	var out []Preset
	for rows.Next() {
		var p Preset
		var isBuiltin int
		if err := rows.Scan(&p.Key, &p.Name, &p.Mode, &p.RequestMode, &p.APIURL,
			&p.Model, &p.DefaultSize, &p.DefaultExtraJSON,
			&isBuiltin, &p.Note, &p.CreatedAt); err != nil {
			return nil, err
		}
		p.IsBuiltin = isBuiltin != 0
		out = append(out, p)
	}
	return out, rows.Err()
}

// GetByKey returns a single preset or sql.ErrNoRows.
func (s *PresetStore) GetByKey(key string) (Preset, error) {
	var p Preset
	var isBuiltin int
	err := s.db.QueryRow(`SELECT key, name, mode, request_mode, api_url, model,
		default_size, default_extra_json, is_builtin, note, created_at
		FROM provider_presets WHERE key = ?`, key).Scan(
		&p.Key, &p.Name, &p.Mode, &p.RequestMode, &p.APIURL,
		&p.Model, &p.DefaultSize, &p.DefaultExtraJSON,
		&isBuiltin, &p.Note, &p.CreatedAt)
	if err != nil {
		return p, err
	}
	p.IsBuiltin = isBuiltin != 0
	return p, nil
}

// CreateCustomPreset inserts a user-added preset (is_builtin=0).
// key is generated server-side as "user-<timestamp>-<rand>" to
// avoid clobbering builtins. Returns the new key.
func (s *PresetStore) CreateCustomPreset(in Preset) (string, error) {
	if in.Name == "" {
		return "", fmt.Errorf("name required")
	}
	if in.Mode != "image" && in.Mode != "video" && in.Mode != "text" {
		return "", fmt.Errorf("mode must be image|video|text")
	}
	key := fmt.Sprintf("user-%d", time.Now().UnixNano())
	if in.DefaultExtraJSON == "" {
		in.DefaultExtraJSON = "{}"
	}
	_, err := s.db.Exec(`INSERT INTO provider_presets
		(key, name, mode, request_mode, api_url, model,
		 default_size, default_extra_json, is_builtin, note, created_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?)`,
		key, in.Name, in.Mode, "custom", in.APIURL, in.Model,
		in.DefaultSize, in.DefaultExtraJSON, in.Note, time.Now().UTC())
	if err != nil {
		return "", fmt.Errorf("insert custom: %w", err)
	}
	return key, nil
}
