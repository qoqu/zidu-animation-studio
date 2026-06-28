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

	r.Route("/api/v1", func(r chi.Router) {
		r.Mount("/projects", projectHandler.Routes())
		nodeHandler := NewNodeHandler(d.Node)
		if d.History != nil {
			nodeHandler.WithHistory(d.History)
		}
		r.Mount("/nodes", nodeHandler.Routes())
		r.Mount("/connections", NewConnectionHandler(d.Connection).Routes())
		r.Mount("/assets", NewAssetHandler(d.Asset).Routes())
		// style baselines (art-matrix)
		styleHandler := NewStyleHandler(d.Style)
		styleHandler.RegisterRoutes(r)
		// 14-stage workflow (B1: 4 stages registered)
		if d.Workflow != nil && d.Registry != nil {
			wh := NewWorkflowHandler(d.Workflow, d.Registry)
			r.Mount("/workflow", wh.Routes())
		}
	})

	return r
}
