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
	// AISettings holds per-capability connection overrides:
	// API URL / API Key / Model / Request Mode / Quality / Ratio
	// / Extra JSON. When a setting is present it wins over the
	// global preset defaults and the node-level metadata.
	// Added 2026-07-14 to mirror 小狐狸画布 two-column AI
	// settings panel.
	AISettings map[string]AISettingEntry `json:"ai_settings"`
	CreatedAt  time.Time                  `json:"created_at"`
	UpdatedAt  time.Time                  `json:"updated_at"`
}

// AISettingEntry is one capability's connection config.
// All fields are optional — empty values fall through to the
// next layer (preset / node metadata / hardcoded default).
type AISettingEntry struct {
	// Mode is the capability ("llm" | "image" | "video" | "audio").
	// Locked for built-in presets; editable for user presets.
	Mode string `json:"mode,omitempty"`
	// RequestMode is the request flavour: "image_generation",
	// "video_task", "agnes_image_generation", "agnes_video_task",
	// "ai666_video_task", "llm_chat", "custom".
	RequestMode string `json:"request_mode,omitempty"`
	// UserModelName is the display name for user-created presets
	// (empty for built-in ones).
	UserModelName string `json:"user_model_name,omitempty"`
	// APIURL is the OpenAI-compatible endpoint. Required for
	// custom_http / preset-based calls.
	APIURL string `json:"api_url,omitempty"`
	// APIKey is the bearer token. Stored in plain text in
	// project row (we don't yet have project-level encryption).
	APIKey string `json:"api_key,omitempty"`
	// Model is the model id / endpoint id the provider forwards
	// in the request body.
	Model string `json:"model,omitempty"`
	// Quality holds size / quality string e.g. "1024x1024",
	// "720p", "2K". Provider-specific.
	Quality string `json:"quality,omitempty"`
	// Ratio is "1:1" / "16:9" / "9:16" etc. Empty = provider default.
	Ratio string `json:"ratio,omitempty"`
	// ExtraJSON is a raw JSON string merged into the request
	// body. Use to send provider-specific fields (e.g.
	// `{"watermark":false,"duration":5}` for Volcengine).
	ExtraJSON string `json:"extra_json,omitempty"`
	// SeedanceInputMode is the reference strategy for video
	// generation: "reference" (default) or "first_last".
	// Only used when RequestMode = "video_task".
	SeedanceInputMode string `json:"seedance_input_mode,omitempty"`
	// CustomCode is JS executed in the browser for fully custom
	// request flows. Empty for built-in / preset calls.
	CustomCode string `json:"custom_code,omitempty"`
	// PresetKey is the originating preset ("preset:key") or
	// real provider key ("type:vendor:model"). When set, the
	// entry is treated as a preset selection.
	PresetKey string `json:"preset_key,omitempty"`
}

// UnmarshalJSON accepts BOTH snake_case (canonical) and
// camelCase (legacy frontend) field names. snake_case wins on
// conflict so server-side writes always round-trip. New code
// should send snake_case; old camelCase payloads still work.
func (a *AISettingEntry) UnmarshalJSON(data []byte) error {
	type alias AISettingEntry
	var canon alias
	if err := json.Unmarshal(data, &canon); err != nil {
		return err
	}
	*a = AISettingEntry(canon)
	// camelCase fallback — only fill fields that canon left empty
	var raw map[string]json.RawMessage
	if err := json.Unmarshal(data, &raw); err != nil {
		return nil // already filled via canon path
	}
	caser := map[string]string{
		"requestMode":       "request_mode",
		"userModelName":     "user_model_name",
		"apiUrl":            "api_url",
		"apiKey":            "api_key",
		"extraJson":         "extra_json",
		"seedanceInputMode": "seedance_input_mode",
		"customCode":        "custom_code",
		"presetKey":         "preset_key",
	}
	if a.RequestMode == "" {
		if v, ok := raw["requestMode"]; ok {
			_ = json.Unmarshal(v, &a.RequestMode)
		}
	}
	if a.UserModelName == "" {
		if v, ok := raw["userModelName"]; ok {
			_ = json.Unmarshal(v, &a.UserModelName)
		}
	}
	if a.APIURL == "" {
		if v, ok := raw["apiUrl"]; ok {
			_ = json.Unmarshal(v, &a.APIURL)
		}
	}
	if a.APIKey == "" {
		if v, ok := raw["apiKey"]; ok {
			_ = json.Unmarshal(v, &a.APIKey)
		}
	}
	if a.ExtraJSON == "" {
		if v, ok := raw["extraJson"]; ok {
			_ = json.Unmarshal(v, &a.ExtraJSON)
		}
	}
	if a.SeedanceInputMode == "" {
		if v, ok := raw["seedanceInputMode"]; ok {
			_ = json.Unmarshal(v, &a.SeedanceInputMode)
		}
	}
	if a.CustomCode == "" {
		if v, ok := raw["customCode"]; ok {
			_ = json.Unmarshal(v, &a.CustomCode)
		}
	}
	if a.PresetKey == "" {
		if v, ok := raw["presetKey"]; ok {
			_ = json.Unmarshal(v, &a.PresetKey)
		}
	}
	_ = caser // reserved for future batch refactor
	return nil
}

type CreateInput struct {
	Title            string                  `json:"title"`
	Description      string                  `json:"description"`
	SourceType       string                  `json:"source_type"`
	SourceRef        string                  `json:"source_ref"`
	StyleBaselineID  string                  `json:"style_baseline_id"`
	DefaultModelKeys map[string]string       `json:"default_model_keys"`
	AISettings       map[string]AISettingEntry `json:"ai_settings"`
}

// UpdateInput is the partial update for a project. Today only
// DefaultModelKeys and AISettings are mutable. Add *string /
// *map fields here when titles etc. become editable post-create.
type UpdateInput struct {
	DefaultModelKeys *map[string]string         `json:"default_model_keys,omitempty"`
	AISettings       *map[string]AISettingEntry `json:"ai_settings,omitempty"`
}

type Store struct {
	db     *sql.DB
	system SystemSettingsAccessor // optional: enables system-level default fallback in Get/List
}

// SystemSettingsAccessor is the minimal surface Store needs
// from the system_settings table. Defined as an interface to
// avoid an import cycle: storage.SystemStore satisfies it.
type SystemSettingsAccessor interface {
	Get(key string) (map[string]any, error)
}

// NewStore returns a Store without system-defaults fallback.
// Use NewStoreWithSystem to enable the global AI settings
// fallback (project.ai_settings ?? system.ai_settings_global).
func NewStore(db *sql.DB) *Store { return &Store{db: db} }

// NewStoreWithSystem wires the system-settings fallback into
// Get/List so callers always see the merged view.
func NewStoreWithSystem(db *sql.DB, sys SystemSettingsAccessor) *Store {
	return &Store{db: db, system: sys}
}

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
	if in.AISettings == nil {
		in.AISettings = map[string]AISettingEntry{}
	}
	dmJSON, _ := json.Marshal(in.DefaultModelKeys)
	aiJSON, _ := json.Marshal(in.AISettings)
	now := time.Now().UTC()
	p := &Project{
		ID:               uuid.NewString(),
		Title:            in.Title,
		Description:      in.Description,
		SourceType:       in.SourceType,
		SourceRef:        in.SourceRef,
		StyleBaselineID:  in.StyleBaselineID,
		RootDir:          fmt.Sprintf("./data/projects/%s", uuid.NewString()),
		DefaultModelKeys: in.DefaultModelKeys,
		AISettings:       in.AISettings,
		CreatedAt:        now,
		UpdatedAt:        now,
	}
	_, err := s.db.ExecContext(ctx, `
		INSERT INTO projects (id, title, description, source_type, source_ref, style_baseline_id, root_dir, default_model_keys_json, ai_settings_json, created_at, updated_at)
		VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
		p.ID, p.Title, p.Description, p.SourceType, p.SourceRef, p.StyleBaselineID, p.RootDir, string(dmJSON), string(aiJSON), p.CreatedAt, p.UpdatedAt)
	if err != nil {
		return nil, fmt.Errorf("insert project: %w", err)
	}
	return p, nil
}

func (s *Store) Get(ctx context.Context, id string) (*Project, error) {
	row := s.db.QueryRowContext(ctx, `
		SELECT id, title, description, source_type, source_ref, style_baseline_id, root_dir, default_model_keys_json, ai_settings_json, created_at, updated_at
		FROM projects WHERE id = ?`, id)
	var p Project
	var dmRaw string
	var aiRaw string
	err := row.Scan(&p.ID, &p.Title, &p.Description, &p.SourceType, &p.SourceRef, &p.StyleBaselineID, &p.RootDir, &dmRaw, &aiRaw, &p.CreatedAt, &p.UpdatedAt)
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
	_ = json.Unmarshal([]byte(aiRaw), &p.AISettings)
	if p.AISettings == nil {
		p.AISettings = map[string]AISettingEntry{}
	}
	if s.system != nil {
		s.applySystemDefaults(&p)
	}
	return &p, nil
}

// applySystemDefaults merges system_settings_global into a
// project. Project-level values win; system fills any missing
// capability slot for default_model_keys and ai_settings.
//
// This runs in Get/List so callers always see the effective
// view without having to know about the system layer.
func (s *Store) applySystemDefaults(p *Project) {
	sysRaw, err := s.system.Get("ai_settings_global")
	if err != nil || len(sysRaw) == 0 {
		return
	}
	// default_model_keys: project wins; system fills missing keys
	if sysDM, ok := sysRaw["default_model_keys"].(map[string]any); ok {
		if p.DefaultModelKeys == nil {
			p.DefaultModelKeys = map[string]string{}
		}
		for k, v := range sysDM {
			if _, exists := p.DefaultModelKeys[k]; !exists {
				if s, ok := v.(string); ok {
					p.DefaultModelKeys[k] = s
				}
			}
		}
	}
	// ai_settings: project wins; system fills missing caps
	if sysAI, ok := sysRaw["ai_settings"].(map[string]any); ok {
		if p.AISettings == nil {
			p.AISettings = map[string]AISettingEntry{}
		}
		for cap, raw := range sysAI {
			if _, exists := p.AISettings[cap]; exists {
				continue
			}
			entry := decodeAISettingEntry(raw)
			if entry != nil {
				p.AISettings[cap] = *entry
			}
		}
	}
}

// decodeAISettingEntry coerces a map[string]any (from
// system_settings JSON) into an AISettingEntry. Returns nil
// if the value is not a usable object.
//
// Special-case: extra_json is a string in the canonical
// AISettingEntry shape, but raw JSON from the system_settings
// table may hold a map (e.g. {"sys_img": true}) instead.
// json.Marshal-of-map + json.Unmarshal-into-string fails with
// "json: cannot unmarshal object into Go value of type string"
// and would silently drop the cap. Normalize to a string here
// so the merge is robust against either input form.
func decodeAISettingEntry(raw any) *AISettingEntry {
	m, ok := raw.(map[string]any)
	if !ok {
		return nil
	}
	if v, present := m["extra_json"]; present {
		switch e := v.(type) {
		case string:
			// canonical form, leave as-is
		case map[string]any:
			b, _ := json.Marshal(e)
			m["extra_json"] = string(b)
		case nil:
			delete(m, "extra_json")
		default:
			b, _ := json.Marshal(e)
			m["extra_json"] = string(b)
		}
	}
	b, _ := json.Marshal(m)
	var e AISettingEntry
	if err := json.Unmarshal(b, &e); err != nil {
		return nil
	}
	return &e
}

func (s *Store) List(ctx context.Context) ([]*Project, error) {
	rows, err := s.db.QueryContext(ctx, `
		SELECT id, title, description, source_type, source_ref, style_baseline_id, root_dir, default_model_keys_json, ai_settings_json, created_at, updated_at
		FROM projects ORDER BY created_at DESC`)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []*Project
	for rows.Next() {
		var p Project
		var dmRaw string
		var aiRaw string
		if err := rows.Scan(&p.ID, &p.Title, &p.Description, &p.SourceType, &p.SourceRef, &p.StyleBaselineID, &p.RootDir, &dmRaw, &aiRaw, &p.CreatedAt, &p.UpdatedAt); err != nil {
			return nil, err
		}
		_ = json.Unmarshal([]byte(dmRaw), &p.DefaultModelKeys)
		if p.DefaultModelKeys == nil {
			p.DefaultModelKeys = map[string]string{}
		}
		_ = json.Unmarshal([]byte(aiRaw), &p.AISettings)
		if p.AISettings == nil {
			p.AISettings = map[string]AISettingEntry{}
		}
		if s.system != nil {
			s.applySystemDefaults(&p)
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

// Update applies a partial update. Today only DefaultModelKeys
// and AISettings are supported. nil pointers are no-ops; non-nil
// maps are merged per-key into the existing project state
// (PATCH semantics, not PUT). This matters because the loaded
// existing may already have system-default values merged in —
// we must save the **raw** stored JSON, not the merged view.
//
// Step-by-step:
//   1. Load raw row via getRaw (bypasses applySystemDefaults).
//   2. Merge in.DefaultModelKeys per-key (skip-nil / nil-value
//      deletes the key; non-nil overwrites).
//   3. Merge in.AISettings per-cap (same semantics).
//   4. Persist merged result.
//   5. Return the merged-with-system view (what the caller
//      expects: their PATCH + system fallbacks).
func (s *Store) Update(ctx context.Context, id string, in UpdateInput) (*Project, error) {
	existing, err := s.getRaw(ctx, id)
	if err != nil {
		return nil, err
	}
	if in.DefaultModelKeys != nil {
		if existing.DefaultModelKeys == nil {
			existing.DefaultModelKeys = map[string]string{}
		}
		// Empty map in PATCH body means "clear ALL keys".
		// Without this branch the for-range below is a no-op
		// and the existing keys survive.
		if len(*in.DefaultModelKeys) == 0 {
			existing.DefaultModelKeys = map[string]string{}
		} else {
			for k, v := range *in.DefaultModelKeys {
				if v == "" {
					delete(existing.DefaultModelKeys, k)
				} else {
					existing.DefaultModelKeys[k] = v
				}
			}
		}
	}
	if in.AISettings != nil {
		if existing.AISettings == nil {
			existing.AISettings = map[string]AISettingEntry{}
		}
		// Empty map in PATCH body means "clear ALL caps" (used
		// by the "恢复全局默认" button in ModelSettingsModal).
		// Without this branch the for-range below is a no-op
		// and the existing caps survive.
		if len(*in.AISettings) == 0 {
			existing.AISettings = map[string]AISettingEntry{}
		} else {
			for cap, entry := range *in.AISettings {
				// 空对象表示删除该 cap (恢复为 system 默认).
				if entry.APIKey == "" && entry.APIURL == "" && entry.Model == "" && entry.RequestMode == "" {
					delete(existing.AISettings, cap)
				} else {
					existing.AISettings[cap] = entry
				}
			}
		}
	}
	existing.UpdatedAt = time.Now().UTC()
	dmJSON, _ := json.Marshal(existing.DefaultModelKeys)
	aiJSON, _ := json.Marshal(existing.AISettings)
	_, err = s.db.ExecContext(ctx, `
		UPDATE projects SET default_model_keys_json=?, ai_settings_json=?, updated_at=?
		WHERE id=?`,
		string(dmJSON), string(aiJSON), existing.UpdatedAt, id)
	if err != nil {
		return nil, err
	}
	// Return the merged-with-system view so the caller sees
	// their PATCH + system fallbacks (consistent with Get).
	if s.system != nil {
		s.applySystemDefaults(existing)
	}
	return existing, nil
}

// getRaw loads a project WITHOUT applying system-level
// fallbacks. Used by Update to read the true stored state, so
// the round-trip PATCH→Get never destroys system merges by
// re-saving the merged view as the canonical row.
func (s *Store) getRaw(ctx context.Context, id string) (*Project, error) {
	row := s.db.QueryRowContext(ctx, `
		SELECT id, title, description, source_type, source_ref, style_baseline_id, root_dir, default_model_keys_json, ai_settings_json, created_at, updated_at
		FROM projects WHERE id = ?`, id)
	var p Project
	var dmRaw string
	var aiRaw string
	err := row.Scan(&p.ID, &p.Title, &p.Description, &p.SourceType, &p.SourceRef, &p.StyleBaselineID, &p.RootDir, &dmRaw, &aiRaw, &p.CreatedAt, &p.UpdatedAt)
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
	_ = json.Unmarshal([]byte(aiRaw), &p.AISettings)
	if p.AISettings == nil {
		p.AISettings = map[string]AISettingEntry{}
	}
	return &p, nil
}
