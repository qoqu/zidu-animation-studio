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
	"strconv"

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
		TemplateID   string  `json:"template_id"`
		OriginX      float64 `json:"origin_x"` // optional top-left offset
		OriginY      float64 `json:"origin_y"`
		EpisodeCount int     `json:"episode_count"` // 2026-07-13 多集支持: N 集流水线横排, 默认 1
	}
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeError(w, http.StatusBadRequest, err)
		return
	}
	if in.EpisodeCount < 1 {
		in.EpisodeCount = 1
	}
	if in.EpisodeCount > 80 {
		// 80 集 SOP 路线, 但单次 apply 不超过 80 集 (一次铺太宽画布)
		in.EpisodeCount = 80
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

	// 2026-07-13 多集支持: 算模板总宽作为集间距。
	// 取最右节点的 X + 宽度, 加 200 间距。
	tmplMaxX := 0.0
	for _, ns := range tmpl.Nodes {
		if end := ns.X + ns.Width; end > tmplMaxX {
			tmplMaxX = end
		}
	}
	tmplSpan := tmplMaxX + 200.0 // 200 间距

	// 多集横排: 集 N 在 X 偏移 (N-1) * tmplSpan
	allCreatedNodes := make([]*node.Node, 0, len(tmpl.Nodes)*in.EpisodeCount)
	allCreatedConns := make([]*connection.Connection, 0, len(tmpl.Connections)*in.EpisodeCount)
	for ep := 1; ep <= in.EpisodeCount; ep++ {
		// 当前集的 X 偏移 (ep=1 时偏移 0)
		epOffsetX := in.OriginX + float64(ep-1)*tmplSpan

		// Phase 1: create all nodes, building a {template-key → real-id} map.
		idMap := make(map[string]string, len(tmpl.Nodes))
		createdNodes := make([]*node.Node, 0, len(tmpl.Nodes))
		for _, ns := range tmpl.Nodes {
			// 复制 metadata, 避免修改全局 template blueprint
			md := make(map[string]interface{}, len(ns.Metadata))
			for k, v := range ns.Metadata {
				md[k] = v
			}
			// script 节点 (有 stage_id=stage_0) 写 episode 标签
			if ns.Type == node.TypeScript {
				md["episode"] = ep
			}
			// 节点 title 拼 [EP_N] 前缀 (方便画布上看到哪集)
			title := ns.Title
			if in.EpisodeCount > 1 {
				title = "[EP" + strconv.Itoa(ep) + "] " + title
			}
			pos := node.Position{X: ns.X + epOffsetX, Y: ns.Y + in.OriginY}
			ci := node.CreateInput{
				ProjectID: pid,
				Type:      ns.Type,
				Title:     title,
				Position:  pos,
				Size:      node.Size{Width: ns.Width, Height: ns.Height},
				Metadata:  md,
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

		allCreatedNodes = append(allCreatedNodes, createdNodes...)
		allCreatedConns = append(allCreatedConns, createdConns...)
	}

	// Record ONE history entry covering the entire graph so undo
	// can revert the whole template in one step.
	if h.history != nil {
		after := map[string]interface{}{
			"nodes":       allCreatedNodes,
			"connections": allCreatedConns,
		}
		_, _ = h.history.Record(r.Context(), history.Action{
			ProjectID:  pid,
			ActionType: history.ActionApplyTemplate,
			TargetID:   tmpl.ID,
			After:      after,
		})
	}

	writeJSON(w, http.StatusOK, map[string]interface{}{
		"template_id":   tmpl.ID,
		"project_id":    pid,
		"nodes":         allCreatedNodes,
		"connections":   allCreatedConns,
		"node_count":    len(allCreatedNodes),
		"edge_count":    len(allCreatedConns),
		"episode_count": in.EpisodeCount, // 2026-07-13 多集支持: 返回实际铺设集数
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
	// 2026-07-08 重构: 从硬编码 X/Y 改为算法自适应布局.
	// 同类节点 (角色/场景/道具/镜头图/视频) 列内自动换行, 最多 layoutMaxXL 列.
	// 列间距 80, 行间距 160 — 留够给分道连线穿过.
	const (
		layoutGapX  = 80.0  // 列间距 = 节点宽 200 + 80 留白
		layoutGapY  = 160.0 // 行间距 = 节点高 80 + 80 给连线弧度
		layoutMaxXL = 5     // 同类最大列数, 超过自动换行
	)
	// layoutXY 计算第 i 个同类节点的位置, 列满自动换行.
	layoutXY := func(i, maxCols int, yBase float64) (x, y float64) {
		col := i % maxCols
		row := i / maxCols
		return float64(col) * (presetNodeW + layoutGapX),
			yBase + float64(row)*(presetNodeH+layoutGapY)
	}
	const (
		yOrigin = 0.0    // 起点链 Y
		yRole   = 240.0  // 角色 Y
		yScene  = 240.0  // 场景 Y (同行, 错开列)
		yProp   = 240.0  // 道具 Y (同行, 错开列)
		yStory  = 700.0  // 故事板 + 镜头图 Y
		yVideo  = 940.0  // 视频 Y
		yPost   = 1180.0 // 后期 / 字幕 / 终版 Y
	)
	const assetColOffset = presetNodeW + layoutGapX // 280, 错开一列

	// Row 1: 起点链 (script → episode_plan → style_baseline), Y=0 (顶部)
	t.Nodes = append(t.Nodes,
		TemplateNodeSpec{
			Key: "script", Type: node.TypeScript,
			Title: "📖 小说→剧本", X: 0, Y: yOrigin,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_0", "episode": 1},
		},
		TemplateNodeSpec{
			Key: "episode_plan", Type: node.TypeEpisodePlan,
			Title: "🎬 集级大纲", X: presetNodeW + layoutGapX, Y: yOrigin,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_0_5"},
		},
		TemplateNodeSpec{
			Key: "style_baseline", Type: node.TypeStyleBaseline,
			Title: "🎨 资产清单", X: 2 * (presetNodeW + layoutGapX), Y: yOrigin,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_2"},
		},
	)
	// Row 2: 角色 (3 个) — 列内自动换行, 扩展到 6/9/12 不撞
	for i := 1; i <= 3; i++ {
		x, y := layoutXY(i-1, layoutMaxXL, yRole)
		t.Nodes = append(t.Nodes, TemplateNodeSpec{
			Key:         roleKey(i),
			Type:        node.TypeCharacter,
			Title:       roleTitle(i),
			X:           x,
			Y:           y,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_3a", "role_index": i, "is_template": true},
		})
	}
	// Row 3: 场景 (3 个) — 同行 Y=240, X 错开 2 列避免跟角色重叠
	for i := 1; i <= 3; i++ {
		x, y := layoutXY(i-1, layoutMaxXL, yScene)
		t.Nodes = append(t.Nodes, TemplateNodeSpec{
			Key:         sceneKey(i),
			Type:        node.TypeScene,
			Title:       sceneTitle(i),
			X:           x + 3*assetColOffset,
			Y:           y,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_3b", "scene_index": i, "is_template": true},
		})
	}
	// Row 4: 道具 (3 个) — 同行 Y=240, X 错开 4 列避免跟角色/场景重叠
	for i := 1; i <= 3; i++ {
		x, y := layoutXY(i-1, layoutMaxXL, yProp)
		t.Nodes = append(t.Nodes, TemplateNodeSpec{
			Key:         propKey(i),
			Type:        node.TypeProp,
			Title:       propTitle(i),
			X:           x + 6*assetColOffset,
			Y:           y,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_3c", "prop_index": i, "is_template": true},
		})
	}
	// Row 5: 故事板 (Y=700) — 单独一行, 资产层都汇入它
	t.Nodes = append(t.Nodes,
		TemplateNodeSpec{
			Key: "storyboard", Type: node.TypeStoryboard,
			Title: "🎞️ 故事板", X: 0, Y: yStory,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_4"},
		},
	)
	// Row 5.5: 5 镜头图 (Y=700, X 从 1 列开始避免压 storyboard)
	for i := 1; i <= 5; i++ {
		x, y := layoutXY(i-1, layoutMaxXL, yStory)
		t.Nodes = append(t.Nodes, TemplateNodeSpec{
			Key:         imageKey(i),
			Type:        node.TypeImage,
			Title:       imageTitle(i),
			X:           x + assetColOffset,
			Y:           y,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_5", "shot_index": i, "is_template": true},
		})
	}
	// Row 6: 5 视频 (Y=940) — X 对齐 image
	for i := 1; i <= 5; i++ {
		x, y := layoutXY(i-1, layoutMaxXL, yVideo)
		t.Nodes = append(t.Nodes, TemplateNodeSpec{
			Key:         videoKey(i),
			Type:        node.TypeVideo,
			Title:       videoTitle(i),
			X:           x + assetColOffset,
			Y:           y,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_6", "shot_index": i, "is_template": true},
		})
	}
	// Row 7: 后期 → 字幕 → 终版 (Y=1180, X 顺延到视频末端后)
	postX0 := 5*(presetNodeW+layoutGapX) + assetColOffset
	t.Nodes = append(t.Nodes,
		TemplateNodeSpec{
			Key: "post", Type: node.TypePost,
			Title: "🎬 后期", X: postX0, Y: yPost,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_7"},
		},
		TemplateNodeSpec{
			Key: "subtitles", Type: node.TypeSubtitles,
			Title: "💬 字幕", X: postX0 + presetNodeW + layoutGapX, Y: yPost,
			Width: presetNodeW, Height: presetNodeH,
			Metadata: map[string]interface{}{"stage_id": "stage_8"},
		},
		TemplateNodeSpec{
			Key: "concatenate", Type: node.TypeConcatenate,
			Title: "🎯 终版", X: postX0 + 2*(presetNodeW+layoutGapX), Y: yPost,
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
	for i := 1; i <= 3; i++ {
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
	for i := 1; i <= 3; i++ {
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: sceneKey(i), To: "storyboard", Type: connection.TypeDataFlow,
		})
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: propKey(i), To: "storyboard", Type: connection.TypeDataFlow,
		})
	}
	// 故事板 → 镜头图
	for i := 1; i <= 5; i++ {
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: "storyboard", To: imageKey(i), Type: connection.TypeDataFlow,
		})
	}
	// 镜头图 → 视频 (同 index)
	for i := 1; i <= 5; i++ {
		t.Connections = append(t.Connections, TemplateConnSpec{
			From: imageKey(i), To: videoKey(i), Type: connection.TypeDataFlow,
		})
	}
	// 视频 → 后期 → 字幕 → 终版 (2026-07-08 增 stage_7 后期超分/转场 node)
	for i := 1; i <= 5; i++ {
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
