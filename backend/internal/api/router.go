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
	if d.Node != nil && d.Connection != nil {
		tplH := NewWorkflowTemplatesHandler(d.Node, d.Connection)
		if d.History != nil {
			tplH.WithHistory(d.History)
		}
		projectHandler.MountApply(tplH.apply)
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
		r.Mount("/connections", NewConnectionHandler(d.Connection).Routes())
		r.Mount("/assets", NewAssetHandler(d.Asset).Routes())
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
		// P1-UX-fox: 47 built-in provider presets (image /
		// video / text) + per-project ai_settings_json CRUD.
		// The canvas composer (底部生成器) reads these to
		// populate the preset dropdown and the active
		// selection. Optional: gated on d.Presets so existing
		// deployments without the column continue to boot.
		if d.Presets != nil {
			r.Mount("/provider-presets", NewProviderPresetsHandler(d.Presets))
			// /api/v1/projects/{id}/ai-settings — chi's URL
			// param syntax on a sub-router. We mount the
			// handler at /projects/{id}/ai-settings so the
			// project id lands in r.URL.Query after
			// routeContext. The handler reads
			// ?project_id= explicitly (more obvious than
			// chi.URLParam), so the mount path is
			// /projects/{id}/ai-settings and the handler
			// uses chi.URLParam to find the id.
			r.Route("/projects/{id}/ai-settings", func(rr chi.Router) {
				hh := NewAISettingsHandler(d.Presets, d.Project)
				rr.Get("/", http.HandlerFunc(hh.ServeHTTP))
				rr.Put("/", http.HandlerFunc(hh.ServeHTTP))
			})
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
