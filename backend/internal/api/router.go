package api

import (
	"net/http"

	"github.com/go-chi/chi/v5"
	"github.com/go-chi/chi/v5/middleware"
	"github.com/go-chi/cors"
	"zidu-animation-studio-v5/backend/internal/asset"
	"zidu-animation-studio-v5/backend/internal/connection"
	"zidu-animation-studio-v5/backend/internal/history"
	"zidu-animation-studio-v5/backend/internal/node"
	"zidu-animation-studio-v5/backend/internal/project"
	"zidu-animation-studio-v5/backend/internal/provider"
	"zidu-animation-studio-v5/backend/internal/style"
	"zidu-animation-studio-v5/backend/internal/storage"
	"zidu-animation-studio-v5/backend/internal/workflow"
)

type Deps struct {
	Project     *project.Store
	Node        *node.Store
	Connection  *connection.Store
	Asset       *asset.Store
	History     *history.Store
	Style       *style.Store
	Workflow    *workflow.Store
	Registry    *workflow.Registry
	StorageDir  string
	// Presets is the v6 P1-UX-fox provider preset store.
	// Optional: nil disables /api/v1/provider-presets.
	Presets *provider.PresetStore
	// System is the system-level (cross-project) AI settings
	// store. Powers GET/PUT /api/v1/system/ai_settings and
	// backs the project.ai_settings fallback merge.
	System *storage.SystemStore
}

func NewRouter(d Deps) http.Handler {
	r := chi.NewRouter()

	r.Use(middleware.RequestID)
	r.Use(middleware.RealIP)
	r.Use(middleware.Logger)
	r.Use(middleware.Recoverer)
	r.Use(cors.Handler(cors.Options{
		AllowedOrigins:   []string{"*"},
		AllowedMethods:   []string{"GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"},
		AllowedHeaders:   []string{"Accept", "Authorization", "Content-Type"},
		AllowCredentials: false,
		MaxAge:           300,
	}))

	r.Get("/healthz", func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Type", "application/json; charset=utf-8")
		_, _ = w.Write([]byte(`{"status":"ok","version":"5.0.0-dev"}`))
	})

	// 静态文件服务：/storage/... 映射到 data_dir/storage/...
	if d.StorageDir != "" {
		r.Mount("/storage", NewStorageHandler(d.StorageDir))
	}

	// History handler is shared by ProjectHandler (mounted at /{id}/history).
	projectHandler := NewProjectHandler(d.Project)
	if d.History != nil {
		projectHandler.MountHistory(NewHistoryHandler(d.History, d.Node, d.Connection, d.Asset).Routes())
	}
	// P1-UX-fox Step 2: build the workflow-templates handler
	// up front and attach its apply RPC to the project handler
	// BEFORE we ask the project handler for its routes. chi
	// routers are immutable once built; Routes() snapshots the
	// current applyTpl into a fresh chi router and the snapshot
	// is final. So the order here is load-bearing:
	//   1. NewProjectHandler (no applyTpl)
	//   2. MountHistory (sets history)
	//   3. MountApply  (sets applyTpl)
	//   4. projectHandler.Routes()  <-- final
	// 2026-07-11 Commit 2: hoist user-template handler to
	// outer scope so both the up-front MountUserApply block
	// AND the catalog Route below can share the same in-memory
	// map. Without this, the up-front instance and the Route
	// instance would each have their own map and the user
	// would see "template not found" after creating one.
	var utHUpFront *UserWorkflowTemplatesHandler
	if d.Node != nil && d.Connection != nil {
		tplH := NewWorkflowTemplatesHandler(d.Node, d.Connection)
		if d.History != nil {
			tplH.WithHistory(d.History)
		}
		projectHandler.MountApply(tplH.apply)
		utHUpFront = NewUserWorkflowTemplatesHandler(d.Node, d.Connection)
		projectHandler.MountUserApply(utHUpFront.apply)
	}

	r.Route("/api/v1", func(r chi.Router) {
		r.Mount("/projects", projectHandler.Routes())
		nodeHandler := NewNodeHandler(d.Node)
		if d.History != nil {
			nodeHandler.WithHistory(d.History)
		}
		r.Mount("/nodes", nodeHandler.Routes())
		// P0-AI-1: AI 一键生成 — sibling route under /nodes
		// (lives outside NodeHandler to keep CRUD concerns
		// separate; reads from d.Node to resolve node id).
		// chi router requires http.HandlerFunc, not http.Handler,
		// so we wrap with toHandlerFunc.
		r.Post("/nodes/{id}/generate", toHandlerFunc(NewGenerateHandler(d.Node, d.Asset, d.Connection, d.Project, d.Registry, d.StorageDir)))
		r.Get("/tasks/{id}", toHandlerFunc(NewTaskGetHandler()))
		// P0-AI-4: SSE 事件流 (替换轮询)
		r.Get("/tasks/{id}/events", toHandlerFunc(NewTaskEventsHandler()))
		// P0-AI-1: AI 一键生成 (must mount under /nodes so the
		// /nodes/{id}/generate path resolves inside the same
		// sub-router; we do this via Method routing on the same
		// mount so the existing node CRUD keeps its own surface).
		// Simpler approach: register both as siblings.
		// 2026-07-13 P1-HistoryExt: conns/assets 也接进 history 链
		connHandler := NewConnectionHandler(d.Connection).WithHistory(d.History)
		assetHandler := NewAssetHandler(d.Asset).WithHistory(d.History)
		r.Mount("/connections", connHandler.Routes())
		r.Mount("/assets", assetHandler.Routes())
		// style baselines (art-matrix)
		styleHandler := NewStyleHandler(d.Style)
		styleHandler.RegisterRoutes(r)
		// 14-stage workflow (B1: 4 stages registered)
		if d.Workflow != nil && d.Registry != nil {
			wh := NewWorkflowHandler(d.Workflow, d.Registry, d.Project)
			r.Mount("/workflow", wh.Routes())
		}
		// P0-AI-5: provider list (model picker source)
		r.Get("/providers", toHandlerFunc(NewProviderHandler()))
		// P2-AISettings-Revived: provider connection test
		// ("测试请求" button on the AI settings modal). Always
		// returns 200 with { ok, latency_ms, status, error }
		// in the body so the client can render a one-line
		// success / failure summary.
		r.Post("/providers/test", toHandlerFunc(NewProviderTestHandler()))
		// P1-UX-fox: 47 built-in provider presets (image /
		// video / text). The canvas composer (底部生成器)
		// reads these to populate the preset dropdown and
		// the active selection. Optional: gated on d.Presets
		// so existing deployments without the column continue
		// to boot.
		//
		// 2026-07-11 P1-AISettings-Removed: 删除 per-project
		// ai_settings_json CRUD (/projects/{id}/ai-settings).
		// 前端从未 PUT, 3 个项目 ai_settings_json 全是 {}, 死代码.
		if d.Presets != nil {
			r.Mount("/provider-presets", NewProviderPresetsHandler(d.Presets))
		}
		// P1-UX-fox Step 2: workflow templates (preset
		// pipelines). GET /workflow-templates lists available
		// blueprints. The apply-template POST is mounted via
		// the project handler (see the up-front MountApply
		// call above) so it shares the /{id}/* sub-trie with
		// /{id}/history.
		if d.Node != nil && d.Connection != nil {
			// Build a fresh handler for the catalogue route
			// only — apply is attached above. We rebuild here
			// instead of reusing the tplH from the up-front
			// block because we want to avoid creating a
			// second apply RPC. Routes() on a fresh handler
			// is cheap.
			catH := NewWorkflowTemplatesHandler(d.Node, d.Connection)
			r.Mount("/workflow-templates", catH.Routes())
		}
		// 2026-07-11 Commit 2: user-saved workflow templates
		// (in-memory, SQLite 持久化 v5.1 再接). List / Get /
		// Create / Delete 四端点 + apply RPC 挂在 project
		// 之下 (参见 up-front MountUserApply 块).
		// 复用 up-front 的 utHUpFront 实例, 避免两套内存
		// 状态不一致. apply 端点不重复暴露 (在 /projects/
		// {id}/user-workflow-templates/{tid}/apply).
		if d.Node != nil && d.Connection != nil {
			r.Mount("/user-workflow-templates", utHUpFront.Routes())
		}
		// 2026-07-14 P2-AISettings-Global: 系统级 AI 设置
		// (跨项目默认)。GET / PUT /api/v1/system/ai_settings。
		// project.Store.Get / List 在加载时自动合并 system 值
		// (项目级覆盖, 系统级兜底), 所以生成器调用 loadProjectKeys
		// 时不必感知系统层。
		if d.System != nil {
			r.Mount("/system/ai-settings", NewSystemSettingsHandler(d.System).Routes())
		}
	})

	return r
}

// toHandlerFunc adapts an http.Handler to http.HandlerFunc.
// chi's r.Post / r.Get take http.HandlerFunc, not http.Handler,
// so handlers returned by NewXxxHandler() need this 1-line
// adapter. P0-AI-1 / P0-AI-5 use this for the new endpoints.
func toHandlerFunc(h http.Handler) http.HandlerFunc {
	if h == nil {
		return func(w http.ResponseWriter, r *http.Request) {
			http.Error(w, "handler not configured", http.StatusNotImplemented)
		}
	}
	return h.ServeHTTP
}
