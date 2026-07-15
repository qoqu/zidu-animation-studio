package storage

import (
	"database/sql"
	"fmt"
	"log"
	"strings"

	"zidu-animation-studio-v5/backend/internal/provider"

	_ "modernc.org/sqlite"
)

const schema = `
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL,
    source_ref TEXT NOT NULL DEFAULT '',
    style_baseline_id TEXT NOT NULL DEFAULT '',
    root_dir TEXT NOT NULL,
    default_model_keys_json TEXT NOT NULL DEFAULT '{}',
    ai_settings_json TEXT NOT NULL DEFAULT '{}',
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_projects_created ON projects(created_at);

CREATE TABLE IF NOT EXISTS nodes (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    type TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    position_x REAL NOT NULL DEFAULT 0,
    position_y REAL NOT NULL DEFAULT 0,
    width REAL NOT NULL DEFAULT 200,
    height REAL NOT NULL DEFAULT 100,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    model_key TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_nodes_project ON nodes(project_id);
CREATE INDEX IF NOT EXISTS idx_nodes_type ON nodes(type);

CREATE TABLE IF NOT EXISTS connections (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    from_node_id TEXT NOT NULL,
    from_port TEXT NOT NULL DEFAULT 'output',
    to_node_id TEXT NOT NULL,
    to_port TEXT NOT NULL DEFAULT 'input',
    connection_type TEXT NOT NULL DEFAULT 'data_flow',
    created_at TIMESTAMP NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (from_node_id) REFERENCES nodes(id) ON DELETE CASCADE,
    FOREIGN KEY (to_node_id) REFERENCES nodes(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_connections_project ON connections(project_id);

CREATE TABLE IF NOT EXISTS assets (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    node_id TEXT,
    type TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    state TEXT NOT NULL DEFAULT 'draft',
    storage_key TEXT NOT NULL,
    bytes INTEGER,
    mime_type TEXT,
    width INTEGER,
    height INTEGER,
    prompt TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    cost_rmb REAL NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (node_id) REFERENCES nodes(id) ON DELETE SET NULL,
    UNIQUE (project_id, asset_id, version)
);
CREATE INDEX IF NOT EXISTS idx_assets_project ON assets(project_id);
CREATE INDEX IF NOT EXISTS idx_assets_state ON assets(state);

CREATE TABLE IF NOT EXISTS history_actions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    before_json TEXT NOT NULL DEFAULT '{}',
    after_json TEXT NOT NULL DEFAULT '{}',
    timestamp TIMESTAMP NOT NULL,
    user_id TEXT NOT NULL DEFAULT '',
    cursor INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_history_project ON history_actions(project_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_history_cursor ON history_actions(project_id, cursor);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_project ON chat_sessions(project_id);

CREATE TABLE IF NOT EXISTS chat_messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT 'chat',
    text TEXT NOT NULL DEFAULT '',
    is_loading INTEGER NOT NULL DEFAULT 0,
    references_json TEXT NOT NULL DEFAULT '[]',
    images_json TEXT NOT NULL DEFAULT '[]',
    created_at TIMESTAMP NOT NULL,
    FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_chat_messages_session ON chat_messages(session_id, created_at);

CREATE TABLE IF NOT EXISTS provider_presets (
    key TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    mode TEXT NOT NULL,                 -- image | video | text
    request_mode TEXT NOT NULL,         -- image_generation | video_task | chat_completions | ...
    api_url TEXT NOT NULL DEFAULT '',
    model TEXT NOT NULL DEFAULT '',
    default_size TEXT NOT NULL DEFAULT '',
    default_extra_json TEXT NOT NULL DEFAULT '{}',
    is_builtin INTEGER NOT NULL DEFAULT 1,
    note TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMP NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_provider_presets_mode ON provider_presets(mode);

CREATE TABLE IF NOT EXISTS style_baselines (
    id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL DEFAULT '',
    family TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    prefix TEXT NOT NULL DEFAULT '',
    core_features_json TEXT NOT NULL DEFAULT '[]',
    negative_prompt TEXT NOT NULL DEFAULT '',
    scene_supplement TEXT NOT NULL DEFAULT '',
    genres_json TEXT NOT NULL DEFAULT '[]',
    origin TEXT NOT NULL DEFAULT 'user',
    created_at TIMESTAMP NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_style_family ON style_baselines(family);
CREATE INDEX IF NOT EXISTS idx_style_origin ON style_baselines(origin);

CREATE TABLE IF NOT EXISTS system_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL DEFAULT '{}',
    updated_at TIMESTAMP NOT NULL
);

CREATE TABLE IF NOT EXISTS workflow_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    stage_id TEXT NOT NULL,
    state TEXT NOT NULL DEFAULT 'pending',
    output_json TEXT NOT NULL DEFAULT '',
    gate_json TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    started_at TIMESTAMP NOT NULL,
    finished_at TIMESTAMP,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_workflow_runs_project ON workflow_runs(project_id);
CREATE INDEX IF NOT EXISTS idx_workflow_runs_stage ON workflow_runs(project_id, stage_id, started_at);
`

type Store struct {
	db *sql.DB
	// Presets is the v6 P1-UX-fox provider preset store.
	// Exposed for handler injection; nil is tolerated.
	Presets *provider.PresetStore
}

func Open(dbPath string) (*Store, error) {
	db, err := sql.Open("sqlite", dbPath+"?_pragma=journal_mode(WAL)&_pragma=busy_timeout(5000)&_pragma=foreign_keys(ON)")
	if err != nil {
		return nil, fmt.Errorf("open sqlite: %w", err)
	}
	if err := db.Ping(); err != nil {
		return nil, fmt.Errorf("ping sqlite: %w", err)
	}
	if _, err := db.Exec(schema); err != nil {
		return nil, fmt.Errorf("apply schema: %w", err)
	}
	if err := migrate(db); err != nil {
		return nil, fmt.Errorf("migrate: %w", err)
	}
	// v6 P1-UX-fox: seed the 47 built-in provider presets on
	// first boot. EnsureBuiltinSeeds is idempotent (INSERT OR
	// IGNORE) so it is safe to call every startup.
	presetStore := provider.NewPresetStore(db)
	if err := presetStore.EnsureBuiltinSeeds(); err != nil {
		return nil, fmt.Errorf("seed provider presets: %w", err)
	}
	return &Store{db: db, Presets: presetStore}, nil
}

// migrate applies idempotent ALTERs for any column that may be missing
// on an existing database file (the schema string only fires when the
// table itself does not exist). The C5 history stack added the
// `cursor` column after the v5-init tag, so we ensure it here.
// The C6 model_key routing added:
//   - projects.default_model_keys_json
//   - nodes.model_key
// (both nullable with sensible defaults; safe to add post-hoc).
func migrate(db *sql.DB) error {
	if err := ensureColumn(db, "history_actions", "cursor",
		"INTEGER NOT NULL DEFAULT 0"); err != nil {
		return err
	}
	if err := ensureColumn(db, "projects", "default_model_keys_json",
		"TEXT NOT NULL DEFAULT '{}'"); err != nil {
		return err
	}
	if err := ensureColumn(db, "projects", "ai_settings_json",
		"TEXT NOT NULL DEFAULT '{}'"); err != nil {
		return err
	}
	if err := ensureColumn(db, "nodes", "model_key",
		"TEXT NOT NULL DEFAULT ''"); err != nil {
		return err
	}
	// 2026-07-14 P2-AISettings-Revived: 恢复 ai_settings_json 列
	// (2026-07-11 误判为死代码, 2026-07-14 抄小狐狸画布两栏 AI
	// 设置面板重新启用: api_url/api_key/model/request_mode/
	// quality/ratio/extra_json/seedance_input_mode 全部走 project
	// 级 ai_settings_json, 给 generate_handler 优先读).
	return nil
}

func ensureColumn(db *sql.DB, table, column, decl string) error {
	rows, err := db.Query(fmt.Sprintf("PRAGMA table_info(%s)", table))
	if err != nil {
		return fmt.Errorf("pragma %s: %w", table, err)
	}
	defer rows.Close()
	for rows.Next() {
		var cid int
		var name, ctype string
		var notnull, pk int
		var dfltValue sql.NullString
		if err := rows.Scan(&cid, &name, &ctype, &notnull, &dfltValue, &pk); err != nil {
			return err
		}
		if name == column {
			return nil
		}
	}
	stmt := fmt.Sprintf("ALTER TABLE %s ADD COLUMN %s %s", table, column, decl)
	log.Printf("storage.migrate: %s", stmt)
	_, err = db.Exec(stmt)
	if err != nil && !strings.Contains(err.Error(), "duplicate column name") {
		return fmt.Errorf("alter %s add %s: %w", table, column, err)
	}
	return nil
}

func (s *Store) Close() error { return s.db.Close() }

func (s *Store) DB() *sql.DB { return s.db }
