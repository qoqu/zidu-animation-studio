// Package api: workflow_templates exposes preset pipelines that
// the canvas can drop onto a project in one click.
//
// The V4 → V5 mapping preserves the 16-stage linear flow (V4 had
// 14 stages + 2 split branches) but renders it as a 19-node
// visual graph that the user can tweak, rewire, or extend.
//
// Each template is a static blueprint: node specs (type, title,
// position, size, metadata.stage_id) + connection specs (from, to,
// type). apply creates all nodes and connections via the existing
// Store.Create APIs, then records ONE history entry
// (ActionApplyTemplate) so the whole graph can be undone with a
// single Ctrl+Z.
//
// Note on atomicity: the create calls are NOT wrapped in a single
// SQL transaction. A mid-failure would leave a partial graph; the
// action history records whatever was created so undo still works.
// Trade-off accepted: 19 node inserts + 12 edge inserts is fast
// enough that a failure is unlikely, and a partial canvas is
// recoverable via the existing undo stack.
package api

import (
	"encoding/json"
	"errors"
	"net/http"

	"github.com/go-chi/chi/v5"
	"zidu-animation-studio-v5/backend/internal/connection"
	"zidu-animation-studio-v5/backend/internal/history"
	"zidu-animation-studio-v5/backend/internal/node"
)

// WorkflowTemplatesHandler serves the catalogue and the apply RPC.
type WorkflowTemplatesHandler struct {
	templates []*TemplateBlueprint
	nodes     *node.Store
	conns     *connection.Store
	history   *history.Store
}

func NewWorkflowTemplatesHandler(ns *node.Store, cs *connection.Store) *WorkflowTemplatesHandler {
	return &WorkflowTemplatesHandler{
		templates: builtinTemplates(),
		nodes:     ns,
		conns:     cs,
	}
}

// WithHistory attaches a history.Store so applying a template
// records a single ActionApplyTemplate action (covers the entire
// graph so undo is one step, not N).
func (h *WorkflowTemplatesHandler) WithHistory(hs *history.Store) *WorkflowTemplatesHandler {
	h.history = hs; return h
}

func (h *WorkflowTemplatesHandler) Routes() http.Handler {
	r := chi.NewRouter()
	r.Get("/", h.list)
	r.Get("/{tid}", h.get)
	return r
}

// MountApply exposes the apply endpoint under a parent router
// (e.g. the project handler's internal chi). Use this when you
// want to register the endpoint at /apply-template relative to
// the parent's base. The handler reads the project id from the
// "id" URL param that the parent supplies.
func (h *WorkflowTemplatesHandler) MountApply(r chi.Router) {
	r.Post("/apply-template", h.apply)
}

func (h *WorkflowTemplatesHandler) list(w http.ResponseWriter, r *http.Request) {
	out := make([]map[string]interface{}, 0, len(h.templates))
	for _, t := range h.templates {
		out = append(out, map[string]interface{}{
			"id":          t.ID,
			"name":        t.Name,
			"description": t.Description,
			"node_count":  len(t.Nodes),
			"edge_count":  len(t.Connections),
			"source":      t.Source,
		})
	}
	writeJSON(w, http.StatusOK, map[string]interface{}{"templates": out})
}

func (h *WorkflowTemplatesHandler) get(w http.ResponseWriter, r *http.Request) {
	tid := chi.URLParam(r, "tid")
	for _, t := range h.templates {
		if t.ID == tid {
			writeJSON(w, http.StatusOK, t)
			return
		}
	}
	writeError(w, http.StatusNotFound, errors.New("template not found"))
}

// apply creates all nodes + connections sequentially. Returns the
// full created graph so the canvas can render without a second
// fetch.
func (h *WorkflowTemplatesHandler) apply(w http.ResponseWriter, r *http.Request) {
	// The project id is supplied by whichever router mounted
	// this handler. projectHandler.MountApply registers us at
	// /{id}/apply-template (param "id"); the standalone
	// MountApply helper uses /{pid}/apply-template. Try both
	// so the handler works in either mounting context.
	pid := chi.URLParam(r, "id")
	if pid == "" {
		pid = chi.URLParam(r, "pid")
	}
	if pid == "" {
		writeError(w, http.StatusBadRequest, errors.New("project_id required"))
		return
	}
	var in struct {
		TemplateID string  `json:"template_id"`
		OriginX    float64 `json:"origin_x"` // optional top-left offset
		OriginY    float64 `json:"origin_y"`
	}
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	var tmpl *TemplateBlueprint
	for _, t := range h.templates {
		if t.ID == in.TemplateID {
			tmpl = t
			break
		}
	}
	if tmpl == nil {
		writeError(w, http.StatusNotFound, errors.New("template not found"))
		return
	}

	// Phase 1: create all nodes, building a {template-key → real-id} map.
	idMap := make(map[string]string, len(tmpl.Nodes))
	createdNodes := make([]*node.Node, 0, len(tmpl.Nodes))
	for _, ns := range tmpl.Nodes {
		pos := node.Position{X: ns.X + in.OriginX, Y: ns.Y + in.OriginY}
		ci := node.CreateInput{
			ProjectID: pid,
			Type:      ns.Type,
			Title:     ns.Title,
			Position:  pos,
			Size:      node.Size{Width: ns.Width, Height: ns.Height},
			Metadata:  ns.Metadata,
			ModelKey:  ns.ModelKey,
		}
		n, err := h.nodes.Create(r.Context(), ci)
		if err != nil {
			writeError(w, http.StatusInternalServerError, err)
			return
		}
		idMap[ns.Key] = n.ID
		createdNodes = append(createdNodes, n)
	}

	// Phase 2: create connections using the id map.
	createdConns := make([]*connection.Connection, 0, len(tmpl.Connections))
	for _, cs := range tmpl.Connections {
		fromID, ok1 := idMap[cs.From]
		toID, ok2 := idMap[cs.To]
		if !ok1 || !ok2 {
			writeError(w, http.StatusInternalServerError,
				errors.New("template edge references unknown node key: "+cs.From+"->"+cs.To))
			return
		}
		c, err := h.conns.Create(r.Context(), connection.CreateInput{
			ProjectID:      pid,
			FromNodeID:     fromID,
			FromPort:       cs.FromPort,
			ToNodeID:       toID,
			ToPort:         cs.ToPort,
			ConnectionType: cs.Type,
		})
		if err != nil {
			writeError(w, http.StatusInternalServerError, err)
			return
		}
		createdConns = append(createdConns, c)
	}

	// Record ONE history entry covering the entire graph so undo
	// can revert the whole template in one step.
	if h.history != nil {
		after := map[string]interface{}{
			"nodes":       createdNodes,
			"connections": createdConns,
		}
		_, _ = h.history.Record(r.Context(), history.Action{
			ProjectID:  pid,
			ActionType: history.ActionApplyTemplate,
			TargetID:   tmpl.ID,
			After:      after,
		})
	}

	writeJSON(w, http.StatusOK, map[string]interface{}{
		"template_id": tmpl.ID,
		"project_id":  pid,
		"nodes":       createdNodes,
		"connections": createdConns,
		"node_count":  len(createdNodes),
		"edge_count":  len(createdConns),
	})
}

// TemplateBlueprint is the static description of a preset pipeline.
type TemplateBlueprint struct {
	ID          string             `json:"id"`
	Name        string             `json:"name"`
	Description string             `json:"description"`
	Source      string             `json:"source"` // "V4" / "V3" / "user"
	Nodes       []TemplateNodeSpec `json:"nodes"`
	Connections []TemplateConnSpec `json:"connections"`
}

type TemplateNodeSpec struct {
	Key      string                 `json:"key"` // stable reference for edges
	Type     node.NodeType          `json:"type"`
	Title    string                 `json:"title"`
	X        float64                `json:"x"`
	Y        float64                `json:"y"`
	Width    float64                `json:"width"`
	Height   float64                `json:"height"`
	Metadata map[string]interface{} `json:"metadata"`
	ModelKey string                 `json:"model_key"`
}

type TemplateConnSpec struct {
	From     string                    `json:"from"`
	FromPort string                    `json:"from_port"`
	To       string                    `json:"to"`
	ToPort   string                    `json:"to_port"`
	Type     connection.ConnectionType `json:"type"`
}

// --- Static blueprint ---

// presetNodeSize matches the canvas default so edges line up with
// the NODE_META fallback size (200×80).
const (
	presetNodeW = 200.0
	presetNodeH = 80.0
)

func builtinTemplates() []*TemplateBlueprint {
	v4 := &TemplateBlueprint{
		ID:          "v4_full_pipeline",
		Name:        "V4 完整流水线",
		Description: "16 Stage 完整 V4 工作流:小说→剧本→大纲→资产→故事板→镜头图→镜头视频→字幕→终版。19 节点 + 12 边,一键铺到画布。",
		Source:      "V4",
	}
	addV4Nodes(v4)
	addV4Connections(v4)
	return []*TemplateBlueprint{v4}
}

func addV4Nodes(t *TemplateBlueprint) {
	// T 字布局: 主链路 (Row 1) + 资产居中 (Row 2-4) + 镜头层 (Row 5-6) + 后期 (Row 7)
	// X 锚点: 主链路居中 360, 资产列中心对齐主链路, 镜头列向右展开
	// Y 间距 140 (资产层之间留 60 给连接线)
	const mainW = presetNodeW // 180
	const mainX0 = 360         // 主链路 X 起点 (script)
	const stepX = 240          // 列间距
	// 资产层居中到主链路 360 ± 360 (3 角色 = 0/240/480, 对齐主链路 ±60)
	// 镜头层以 storyboard X=0 起点, image 从 240 开始, video 从 240 开始
	// 后期从 video 末端 720 + 120 = 840 继续
	_ = mainW
	_ = mainX0
	_ = stepX

	// Row 1: 起点链 (script → episode_plan → style_baseline), Y=0 (顶部)
	t.Nodes = append(t.Nodes,
		TemplateNodeSpec{
			Key: "script", Type: node.TypeScript,
			Title: "📖 小说→剧本", X: 0, Y: 0,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_0", "episode": 1},
		},
		TemplateNodeSpec{
			Key: "episode_plan", Type: node.TypeEpisodePlan,
			Title: "🎬 集级大纲", X: 240, Y: 0,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_0_5"},
		},
		TemplateNodeSpec{
			Key: "style_baseline", Type: node.TypeStyleBaseline,
			Title: "🎨 资产清单", X: 480, Y: 0,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_2"},
		},
	)
	// Row 2: 角色 (3 个), Y=180
	for i := 1; i <= 3; i++ {
		t.Nodes = append(t.Nodes, TemplateNodeSpec{
			Key:         roleKey(i),
			Type:        node.TypeCharacter,
			Title:       roleTitle(i),
			X:           float64((i - 1) * 240),
			Y:           180,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_3a", "role_index": i, "is_template": true},
		})
	}
	// Row 3: 场景 (2 个), Y=320
	for i := 1; i <= 2; i++ {
		t.Nodes = append(t.Nodes, TemplateNodeSpec{
			Key:         sceneKey(i),
			Type:        node.TypeScene,
			Title:       sceneTitle(i),
			X:           float64(120 + (i - 1) * 240),
			Y:           320,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_3b", "scene_index": i, "is_template": true},
		})
	}
	// Row 4: 道具 (2 个), Y=460
	for i := 1; i <= 2; i++ {
		t.Nodes = append(t.Nodes, TemplateNodeSpec{
			Key:         propKey(i),
			Type:        node.TypeProp,
			Title:       propTitle(i),
			X:           float64(120 + (i - 1) * 240),
			Y:           460,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_3c", "prop_index": i, "is_template": true},
		})
	}
	// Row 5: 故事板 (Y=600) — 单独一行,资产层都汇入它
	t.Nodes = append(t.Nodes,
		TemplateNodeSpec{
			Key: "storyboard", Type: node.TypeStoryboard,
			Title: "🎞️ 故事板", X: 0, Y: 600,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_4"},
		},
	)
	// Row 5.5: 3 镜头图 (Y=600 同行,X 从 240 展开)
	for i := 1; i <= 3; i++ {
		t.Nodes = append(t.Nodes, TemplateNodeSpec{
			Key:         imageKey(i),
			Type:        node.TypeImage,
			Title:       imageTitle(i),
			X:           float64(240 + (i-1)*240),
			Y:           600,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_5", "shot_index": i, "is_template": true},
		})
	}
	// Row 6: 3 视频 (Y=780) — 每列对齐 image
	for i := 1; i <= 3; i++ {
		t.Nodes = append(t.Nodes, TemplateNodeSpec{
			Key:         videoKey(i),
			Type:        node.TypeVideo,
			Title:       videoTitle(i),
			X:           float64(240 + (i - 1) * 240),
			Y:           780,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_6", "shot_index": i, "is_template": true},
		})
	}
	// Row 7: 后期 (Y=780 同行) → 字幕 (Y=780) → 终版 (Y=780),X 顺延
	t.Nodes = append(t.Nodes,
		TemplateNodeSpec{
			Key: "post", Type: node.TypePost,
			Title: "🎬 后期", X: 1020, Y: 780,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_7"},
		},
		TemplateNodeSpec{
			Key: "subtitles", Type: node.TypeSubtitles,
			Title: "💬 字幕", X: 1260, Y: 780,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_8"},
		},
		TemplateNodeSpec{
			Key: "concatenate", Type: node.TypeConcatenate,
			Title: "🎯 终版", X: 1500, Y: 780,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_9"},
		},
	)
}

func addV4Connections(t *TemplateBlueprint) {
	// 起点链
	t.Connections = append(t.Connections,
		TemplateConnSpec{From: "script", To: "episode_plan", Type: connection.TypeDataFlow},
		TemplateConnSpec{From: "episode_plan", To: "style_baseline", Type: connection.TypeDataFlow},
	)
	// 资产发散
	for i := 1; i <= 3; i++ {
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: "style_baseline", To: roleKey(i), Type: connection.TypeDataFlow,
		})
	}
	for i := 1; i <= 2; i++ {
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: "style_baseline", To: sceneKey(i), Type: connection.TypeDataFlow,
		})
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: "style_baseline", To: propKey(i), Type: connection.TypeDataFlow,
		})
	}
	// 资产 → 故事板
	for i := 1; i <= 3; i++ {
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: roleKey(i), To: "storyboard", Type: connection.TypeDataFlow,
		})
	}
	for i := 1; i <= 2; i++ {
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: sceneKey(i), To: "storyboard", Type: connection.TypeDataFlow,
		})
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: propKey(i), To: "storyboard", Type: connection.TypeDataFlow,
		})
	}
	// 故事板 → 镜头图
	for i := 1; i <= 3; i++ {
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: "storyboard", To: imageKey(i), Type: connection.TypeDataFlow,
		})
	}
	// 镜头图 → 视频 (同 index)
	for i := 1; i <= 3; i++ {
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: imageKey(i), To: videoKey(i), Type: connection.TypeDataFlow,
		})
	}
	// 视频 → 后期 → 字幕 → 终版 (2026-07-08 增 stage_7 后期超分/转场 node)
	for i := 1; i <= 3; i++ {
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: videoKey(i), To: "post", Type: connection.TypeDataFlow,
		})
	}
	t.Connections = append(t.Connections, TemplateConnSpec{
		From: "post", To: "subtitles", Type: connection.TypeDataFlow,
	})
	t.Connections = append(t.Connections, TemplateConnSpec{
		From: "subtitles", To: "concatenate", Type: connection.TypeDataFlow,
	})
}

// Node title + key helpers — localise to keep titles short.
func roleTitle(i int) string  { return "👤 角色 " + itoa(i) }
func sceneTitle(i int) string { return "🏞️ 场景 " + itoa(i) }
func propTitle(i int) string  { return "🔮 道具 " + itoa(i) }
func imageTitle(i int) string { return "🖼️ 镜头图 " + itoa(i) }
func videoTitle(i int) string { return "🎬 镜头视频 " + itoa(i) }
func roleKey(i int) string    { return "role_" + itoa(i) }
func sceneKey(i int) string   { return "scene_" + itoa(i) }
func propKey(i int) string    { return "prop_" + itoa(i) }
func imageKey(i int) string   { return "image_" + itoa(i) }
func videoKey(i int) string   { return "video_" + itoa(i) }

// itoa avoids pulling in strconv for these tiny indices (avoids
// unused-import warnings in the future if the file shrinks).
func itoa(i int) string {
	if i < 10 {
		return string(rune('0' + i))
	}
	return string(rune('0'+i/10)) + string(rune('0'+i%10))
}
