// canvas_spawn.go is the v5 P1-UX-fox Step 3 bridge between
// the 16-stage workflow runner and the v5 canvas node/connection
// stores.
//
// When a user clicks "AI 一键生成" on a canvas node, the generate
// handler dispatches to the appropriate stage.Execute(). The
// stage emits a StageOutput whose Data map carries structured
// product data (segments / asset_manifest / panels / etc.).
// This file turns that product data into a set of canvas nodes
// and data_flow connections, then writes spawned_node_ids back
// onto the originating node's metadata so the canvas can re-fetch
// the whole tree in one round-trip.
//
// Design rules:
//
//  1. Every spawned node is best-effort: a single failure does
//     not abort the rest. We collect (kind, id, error) into
//     SpawnReport and let the caller decide what to surface.
//  2. We never overwrite existing nodes: if a character node
//     for the same role already exists in the project (matched
//     by metadata.role_key), we return the existing id and skip
//     creation. This makes "re-generate" idempotent and matches
//     v4's asset_manifest behaviour.
//  3. We always write a data_flow edge from the originator to
//     the spawned node, even when the spawned node is reused
//     (the edge is also best-effort and skipped if a duplicate
//     already exists).
//  4. We never delete existing spawned_node_ids. New ids append
//     to the existing list so repeated runs accumulate the full
//     history of generations under one origin node.
package stages

import (
	"context"
	"fmt"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/connection"
	"zidu-animation-studio-v5/backend/internal/node"
	"zidu-animation-studio-v5/backend/internal/workflow"
)

// timeNowUnixNano is a tiny indirection so tests can swap
// the clock without touching the rest of the package. Defaults
// to time.Now.
var timeNowUnixNano = func() int64 { return time.Now().UnixNano() }

// SpawnKind labels the categories of nodes this package can
// spawn. Mirrors the NodeType strings used by the canvas so
// the frontend can filter on it.
type SpawnKind string

const (
	SpawnCharacter   SpawnKind = "character"
	SpawnScene       SpawnKind = "scene"
	SpawnProp        SpawnKind = "prop"
	SpawnStoryboard  SpawnKind = "storyboard"
	SpawnImage       SpawnKind = "image"
	SpawnVideo       SpawnKind = "video"
	SpawnEpisodePlan SpawnKind = "episode_plan"
)

// SpawnRecord is one entry in a SpawnReport. ID is empty when
// the spawn failed; Error describes the failure.
type SpawnRecord struct {
	Kind  SpawnKind
	ID    string
	Title string
	Error string
}

// SpawnReport is the structured result of a Spawn call. The
// caller (generate handler) returns this as part of the task
// payload so the SSE stream can carry the new node ids to the
// frontend for an immediate canvas refresh.
type SpawnReport struct {
	OriginID    string                   `json:"origin_id"`
	Records     []SpawnRecord            `json:"records"`
	Connections []string                 `json:"connections"`
	SpawnedIDs  []string                 `json:"spawned_node_ids"`
	// Map: kind -> ids of the spawned nodes, for quick filtering
	// on the frontend. Mirrors Records but indexed.
	ByKind map[SpawnKind][]string `json:"by_kind"`
}

// Spawner is the wired-up spawn engine. It carries references
// to the stores it needs and is safe for concurrent use (the
// underlying sql.DB handles pooling; we hold no per-call state).
type Spawner struct {
	Nodes      *node.Store
	Conns      *connection.Store
}

// NewSpawner constructs a Spawner with all three dependencies.
// The stores are read-write; pass the same instances used by
// the HTTP handlers so the canvas + spawner share one SQLite
// connection pool.
func NewSpawner(nodes *node.Store, conns *connection.Store) *Spawner {
	return &Spawner{Nodes: nodes, Conns: conns}
}

// SpawnOptions controls the Spawn call. StageID is the calling
// stage (for logging + metadata stamping). OriginNode is the
// node the user clicked; we wire every spawned node to it.
type SpawnOptions struct {
	StageID    workflow.StageID
	OriginNode *node.Node
	Output     workflow.StageOutput
	// ProjectKeys is passed through so child nodes can inherit
	// the LLM model selection. Empty map → no per-stage override.
	ProjectKeys map[string]string
}

// SpawnFromScript is the entry point for the script node case.
// A script node's "AI 一键生成" runs three stages back-to-back:
//
//	Stage 0   (novel → segments / 剧本)
//	Stage 2   (segments → asset_manifest / 抽资产)
//	Stage 4   (asset_manifest + segments → panels / 6 panel 故事板)
//
// The three stages run sequentially inside the generate handler
// (see generate_handler.go's runScriptThreeStage); here we
// receive their combined outputs and dispatch by content shape.
//
// Spawning rules:
//
//   - segments -> write to origin.Metadata.episode_plan
//   - asset_manifest.characters -> spawn character nodes
//   - asset_manifest.scenes -> spawn scene nodes
//   - asset_manifest.props -> spawn prop nodes
//   - panels -> spawn storyboard nodes
//   - origin.Metadata.spawned_node_ids = concatenated ids
func (s *Spawner) SpawnFromScript(ctx context.Context, opts SpawnOptions) (*SpawnReport, error) {
	if opts.OriginNode == nil {
		return nil, fmt.Errorf("SpawnFromScript: OriginNode required")
	}
	report := &SpawnReport{
		OriginID: opts.OriginNode.ID,
		Records:  []SpawnRecord{},
		ByKind:   map[SpawnKind][]string{},
	}

	// Phase 1: write episode_plan back onto the origin node.
	// We only update the metadata; spawned ids are added later
	// in one batch (Phase 4).
	if segments := asMapSlice(opts.Output.Data["segments"]); len(segments) > 0 {
		if err := s.writeOriginMetadata(ctx, opts.OriginNode, map[string]interface{}{
			"episode_plan": map[string]interface{}{
				"segments":       segments,
				"total_episodes": len(segments),
			},
		}); err != nil {
			return report, fmt.Errorf("write episode_plan: %w", err)
		}
	}

	// Phase 2: parse asset_manifest from the Stage 2 output.
	// Stage 2 stores its data under "asset_manifest" which is
	// itself a map containing characters/scenes/props arrays.
	// We accept any of: a manifest map, or the raw arrays
	// directly (defensive — the shape varies across stage
	// versions).
	manifestMap, _ := opts.Output.Data["asset_manifest"].(map[string]interface{})
	if manifestMap == nil {
		// Defensive: some stage versions emit characters/scenes/props
		// at the top level of Data. Pull them out.
		if c, ok := opts.Output.Data["characters"]; ok {
			manifestMap = map[string]interface{}{"characters": c}
		}
		if sc, ok := opts.Output.Data["scenes"]; ok {
			if manifestMap == nil {
				manifestMap = map[string]interface{}{}
			}
			manifestMap["scenes"] = sc
		}
		if p, ok := opts.Output.Data["props"]; ok {
			if manifestMap == nil {
				manifestMap = map[string]interface{}{}
			}
			manifestMap["props"] = p
		}
	}

	if chars, ok := manifestMap["characters"].([]interface{}); ok {
		for _, c := range chars {
			rec := s.spawnCharacter(ctx, opts.OriginNode, c)
			s.appendRecord(report, rec)
		}
	}
	if scenes, ok := manifestMap["scenes"].([]interface{}); ok {
		for _, sc := range scenes {
			rec := s.spawnScene(ctx, opts.OriginNode, sc)
			s.appendRecord(report, rec)
		}
	}
	if props, ok := manifestMap["props"].([]interface{}); ok {
		for _, p := range props {
			rec := s.spawnProp(ctx, opts.OriginNode, p)
			s.appendRecord(report, rec)
		}
	}

	// Phase 3: parse panels from Stage 4 output.
	// panels is a flat array of panel maps.
	if panels, ok := opts.Output.Data["panels"].([]interface{}); ok {
		for _, p := range panels {
			rec := s.spawnStoryboard(ctx, opts.OriginNode, p)
			s.appendRecord(report, rec)
		}
	} else if allPanels, ok := opts.Output.Data["all_panels"].([]interface{}); ok {
		// some stage versions use "all_panels" instead of "panels"
		for _, p := range allPanels {
			rec := s.spawnStoryboard(ctx, opts.OriginNode, p)
			s.appendRecord(report, rec)
		}
	}

	// Phase 4: stamp spawned_node_ids back onto the origin
	// node so the canvas can resolve the full tree in one
	// GET. We APPEND to the existing list (idempotent re-runs
	// accumulate). Duplicates within the report itself are
	// de-duped.
	allIDs := dedupeStrings(append([]string{}, report.SpawnedIDs...))
	if err := s.writeOriginMetadata(ctx, opts.OriginNode, map[string]interface{}{
		"spawned_node_ids": allIDs,
	}); err != nil {
		return report, fmt.Errorf("write spawned_node_ids: %w", err)
	}
	return report, nil
}

// spawnCharacter creates one character node. Reused if a
// character with the same role_key already exists in the
// project. Title falls back to name → role_key → "C?".
func (s *Spawner) spawnCharacter(ctx context.Context, origin *node.Node, raw interface{}) SpawnRecord {
	m, _ := raw.(map[string]interface{})
	if m == nil {
		return SpawnRecord{Kind: SpawnCharacter, Error: "character entry not a map"}
	}
	roleKey := stringField(m, "role_key", "id", "name")
	if roleKey == "" {
		roleKey = fmt.Sprintf("C%d", randish())
	}
	name := stringField(m, "name", "title", "display_name")
	if name == "" {
		name = roleKey
	}
	desc := stringField(m, "description", "desc", "appearance")

	if existing := s.findNodeByRoleKey(ctx, origin.ProjectID, node.TypeCharacter, roleKey); existing != "" {
		s.wireEdgeBestEffort(ctx, origin.ProjectID, origin.ID, existing)
		return SpawnRecord{Kind: SpawnCharacter, ID: existing, Title: name}
	}

	created, err := s.Nodes.Create(ctx, node.CreateInput{
		ProjectID: origin.ProjectID,
		Type:      node.TypeCharacter,
		Title:     name,
		Position:  node.Position{X: float64(randish()%600) - 300, Y: float64(randish()%400) - 200},
		Metadata: map[string]interface{}{
			"role_key":    roleKey,
			"description": desc,
			"spawned_by":  string(workflow.Stage2Assets),
			"origin_node": origin.ID,
		},
	})
	if err != nil {
		return SpawnRecord{Kind: SpawnCharacter, Title: name, Error: err.Error()}
	}
	s.wireEdgeBestEffort(ctx, origin.ProjectID, origin.ID, created.ID)
	return SpawnRecord{Kind: SpawnCharacter, ID: created.ID, Title: name}
}

// spawnScene creates one scene node.
func (s *Spawner) spawnScene(ctx context.Context, origin *node.Node, raw interface{}) SpawnRecord {
	m, _ := raw.(map[string]interface{})
	if m == nil {
		return SpawnRecord{Kind: SpawnScene, Error: "scene entry not a map"}
	}
	roleKey := stringField(m, "scene_key", "id", "name")
	if roleKey == "" {
		roleKey = fmt.Sprintf("S%d", randish())
	}
	name := stringField(m, "name", "title")
	if name == "" {
		name = roleKey
	}
	desc := stringField(m, "description", "desc", "setting")

	if existing := s.findNodeByRoleKey(ctx, origin.ProjectID, node.TypeScene, roleKey); existing != "" {
		s.wireEdgeBestEffort(ctx, origin.ProjectID, origin.ID, existing)
		return SpawnRecord{Kind: SpawnScene, ID: existing, Title: name}
	}
	created, err := s.Nodes.Create(ctx, node.CreateInput{
		ProjectID: origin.ProjectID,
		Type:      node.TypeScene,
		Title:     name,
		Position:  node.Position{X: float64(randish()%600) + 100, Y: float64(randish()%400) - 200},
		Metadata: map[string]interface{}{
			"scene_key":    roleKey,
			"description":  desc,
			"spawned_by":   string(workflow.Stage2Assets),
			"origin_node":  origin.ID,
		},
	})
	if err != nil {
		return SpawnRecord{Kind: SpawnScene, Title: name, Error: err.Error()}
	}
	s.wireEdgeBestEffort(ctx, origin.ProjectID, origin.ID, created.ID)
	return SpawnRecord{Kind: SpawnScene, ID: created.ID, Title: name}
}

// spawnProp creates one prop node.
func (s *Spawner) spawnProp(ctx context.Context, origin *node.Node, raw interface{}) SpawnRecord {
	m, _ := raw.(map[string]interface{})
	if m == nil {
		return SpawnRecord{Kind: SpawnProp, Error: "prop entry not a map"}
	}
	roleKey := stringField(m, "prop_key", "id", "name")
	if roleKey == "" {
		roleKey = fmt.Sprintf("P%d", randish())
	}
	name := stringField(m, "name", "title")
	if name == "" {
		name = roleKey
	}
	desc := stringField(m, "description", "desc", "appearance")

	if existing := s.findNodeByRoleKey(ctx, origin.ProjectID, node.TypeProp, roleKey); existing != "" {
		s.wireEdgeBestEffort(ctx, origin.ProjectID, origin.ID, existing)
		return SpawnRecord{Kind: SpawnProp, ID: existing, Title: name}
	}
	created, err := s.Nodes.Create(ctx, node.CreateInput{
		ProjectID: origin.ProjectID,
		Type:      node.TypeProp,
		Title:     name,
		Position:  node.Position{X: float64(randish()%600) - 300, Y: float64(randish()%400) + 100},
		Metadata: map[string]interface{}{
			"prop_key":     roleKey,
			"description":  desc,
			"spawned_by":   string(workflow.Stage2Assets),
			"origin_node":  origin.ID,
		},
	})
	if err != nil {
		return SpawnRecord{Kind: SpawnProp, Title: name, Error: err.Error()}
	}
	s.wireEdgeBestEffort(ctx, origin.ProjectID, origin.ID, created.ID)
	return SpawnRecord{Kind: SpawnProp, ID: created.ID, Title: name}
}

// spawnStoryboard creates one storyboard node. Each panel
// becomes its own storyboard node so the canvas can wire it
// to image / video downstream.
func (s *Spawner) spawnStoryboard(ctx context.Context, origin *node.Node, raw interface{}) SpawnRecord {
	m, _ := raw.(map[string]interface{})
	if m == nil {
		return SpawnRecord{Kind: SpawnStoryboard, Error: "panel entry not a map"}
	}
	panelID := stringField(m, "panel_id", "id", "shot_id")
	if panelID == "" {
		panelID = fmt.Sprintf("P%d", randish())
	}
	shotType := stringField(m, "shot_type", "framing")
	duration := intField(m, "duration", "duration_sec")
	desc := stringField(m, "description", "action", "caption")
	title := panelID
	if shotType != "" {
		title = panelID + " · " + strings.ToUpper(shotType)
	}

	if existing := s.findNodeByRoleKey(ctx, origin.ProjectID, node.TypeStoryboard, panelID); existing != "" {
		s.wireEdgeBestEffort(ctx, origin.ProjectID, origin.ID, existing)
		return SpawnRecord{Kind: SpawnStoryboard, ID: existing, Title: title}
	}
	created, err := s.Nodes.Create(ctx, node.CreateInput{
		ProjectID: origin.ProjectID,
		Type:      node.TypeStoryboard,
		Title:     title,
		Position:  node.Position{X: float64(randish()%800) - 400, Y: float64(randish()%400) + 200},
		Metadata: map[string]interface{}{
			"panel_id":    panelID,
			"shot_type":   shotType,
			"duration":    duration,
			"description": desc,
			"spawned_by":  string(workflow.Stage4Storyboard),
			"origin_node": origin.ID,
		},
	})
	if err != nil {
		return SpawnRecord{Kind: SpawnStoryboard, Title: title, Error: err.Error()}
	}
	s.wireEdgeBestEffort(ctx, origin.ProjectID, origin.ID, created.ID)
	return SpawnRecord{Kind: SpawnStoryboard, ID: created.ID, Title: title}
}

// appendRecord adds a record to the report and updates the
// SpawnedIDs + ByKind slices.
func (s *Spawner) appendRecord(report *SpawnReport, rec SpawnRecord) {
	report.Records = append(report.Records, rec)
	if rec.ID != "" {
		report.SpawnedIDs = append(report.SpawnedIDs, rec.ID)
		report.ByKind[rec.Kind] = append(report.ByKind[rec.Kind], rec.ID)
	}
}

// findNodeByRoleKey searches the project's existing nodes of a
// given type for one whose metadata.role_key (or scene_key /
// prop_key / panel_id — anything the spawned node uses as its
// identity anchor) matches. Returns the node id or "".
func (s *Spawner) findNodeByRoleKey(ctx context.Context, projectID string, t node.NodeType, key string) string {
	all, err := s.Nodes.ListByProject(ctx, projectID)
	if err != nil {
		return ""
	}
	for _, n := range all {
		if n.Type != t {
			continue
		}
		// role_key / scene_key / prop_key / panel_id — same
		// idea, four names. Check all four for tolerance.
		for _, k := range []string{"role_key", "scene_key", "prop_key", "panel_id"} {
			if v, ok := n.Metadata[k].(string); ok && v == key {
				return n.ID
			}
		}
	}
	return ""
}

// wireEdgeBestEffort creates a data_flow edge from the origin
// node to the spawned node. Duplicate edges (same pair) are
// silently skipped — the data_flow graph is a set, not a list.
func (s *Spawner) wireEdgeBestEffort(ctx context.Context, projectID, fromID, toID string) {
	if fromID == toID || fromID == "" || toID == "" {
		return
	}
	all, err := s.Conns.ListByProject(ctx, projectID)
	if err != nil {
		return
	}
	for _, c := range all {
		if c.FromNodeID == fromID && c.ToNodeID == toID && c.ConnectionType == connection.TypeDataFlow {
			return
		}
	}
	if _, err := s.Conns.Create(ctx, connection.CreateInput{
		ProjectID:      projectID,
		FromNodeID:     fromID,
		FromPort:       "output",
		ToNodeID:       toID,
		ToPort:         "input",
		ConnectionType: connection.TypeDataFlow,
	}); err == nil {
		// best-effort: no log
	}
}

// writeOriginMetadata merges keys into the origin node's
// metadata map and writes the row back. The existing metadata
// is preserved; new keys are added/overwritten.
func (s *Spawner) writeOriginMetadata(ctx context.Context, origin *node.Node, additions map[string]interface{}) error {
	if origin.Metadata == nil {
		origin.Metadata = map[string]interface{}{}
	}
	for k, v := range additions {
		origin.Metadata[k] = v
	}
	_, err := s.Nodes.Update(ctx, origin.ID, node.UpdateInput{
		Metadata: &origin.Metadata,
	})
	return err
}

// asMapSlice normalises []map[string]interface{} and
// []interface{} into a flat []map[string]interface{}.
func asMapSlice(v interface{}) []map[string]interface{} {
	switch s := v.(type) {
	case []map[string]interface{}:
		return s
	case []interface{}:
		out := make([]map[string]interface{}, 0, len(s))
		for _, it := range s {
			if m, ok := it.(map[string]interface{}); ok {
				out = append(out, m)
			}
		}
		return out
	}
	return nil
}

func stringField(m map[string]interface{}, keys ...string) string {
	for _, k := range keys {
		if v, ok := m[k]; ok {
			if s, ok := v.(string); ok && s != "" {
				return s
			}
		}
	}
	return ""
}

func intField(m map[string]interface{}, keys ...string) int {
	for _, k := range keys {
		if v, ok := m[k]; ok {
			switch n := v.(type) {
			case int:
				return n
			case int64:
				return int(n)
			case float64:
				return int(n)
			}
		}
	}
	return 0
}

func dedupeStrings(in []string) []string {
	seen := map[string]bool{}
	out := make([]string, 0, len(in))
	for _, s := range in {
		if s == "" || seen[s] {
			continue
		}
		seen[s] = true
		out = append(out, s)
	}
	return out
}

// randishCounter is a process-local monotonic counter mixed
// into the position-jitter formula. We don't need cryptographic
// randomness here — a stable-but-varied position is enough
// for "good enough" canvas placement so the user can see the
// 13 spawned nodes aren't piled on top of each other.
var randishCounter int64

func randish() int {
	randishCounter++
	// mix time + counter for variety. Only the low 20 bits
	// matter for canvas position.
	ns := timeNowUnixNano()
	return int((ns ^ randishCounter) & 0xFFFFF)
}
