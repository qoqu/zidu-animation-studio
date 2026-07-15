package main

import (
	"context"
	"errors"
	"log"
	"net/http"
	"os"
	"os/signal"
	"syscall"
	"time"

	"zidu-animation-studio-v5/backend/internal/api"
	"zidu-animation-studio-v5/backend/internal/asset"
	"zidu-animation-studio-v5/backend/internal/config"
	"zidu-animation-studio-v5/backend/internal/connection"
	"zidu-animation-studio-v5/backend/internal/history"
	"zidu-animation-studio-v5/backend/internal/node"
	"zidu-animation-studio-v5/backend/internal/project"
	"zidu-animation-studio-v5/backend/internal/storage"
	"zidu-animation-studio-v5/backend/internal/style"
	"zidu-animation-studio-v5/backend/internal/workflow"
	"zidu-animation-studio-v5/backend/internal/workflow/stages"
)

func main() {
	cfg := config.Load()
	log.Printf("zidu-animation-studio v5.0.0-dev starting")
	log.Printf("  data_dir:    %s", cfg.DataDir)
	log.Printf("  db_path:     %s", cfg.DBPath)
	log.Printf("  storage_dir: %s", cfg.StorageDir)
	log.Printf("  http_addr:   %s", cfg.HTTPAddr)

	store, err := storage.Open(cfg.DBPath)
	if err != nil {
		log.Fatalf("open storage: %v", err)
	}
	defer store.Close()

	systemStore := storage.NewSystemStore(store.DB())
	projectStore := project.NewStoreWithSystem(store.DB(), systemStore)
	nodeStore := node.NewStore(store.DB())
	connectionStore := connection.NewStore(store.DB())
	assetStore := asset.NewStore(store.DB())
	historyStore := history.NewStore(store.DB())
	styleStore := style.NewStore(store.DB())

	// Workflow engine: register B1 stages (0 / 0.5 / 1 / 2).
	// B2 will Register the remaining 10 here.
	workflowStore := workflow.NewStore(store.DB())
	workflowRegistry := workflow.NewRegistry()
	workflowRegistry.Register(stages.NewStage0Script())
	workflowRegistry.Register(stages.NewStage05EpisodePlan())
	workflowRegistry.Register(stages.NewStage1Init())
	workflowRegistry.Register(stages.NewStage2Assets())
	workflowRegistry.Register(stages.NewStage3aCharacter())
	workflowRegistry.Register(stages.NewStage3bScene())
	workflowRegistry.Register(stages.NewStage3cProp())
	workflowRegistry.Register(stages.NewStage4Storyboard())
	workflowRegistry.Register(stages.NewStage5Image())
	workflowRegistry.Register(stages.NewStage6Video())
	workflowRegistry.Register(stages.NewStage7QA())
	workflowRegistry.Register(stages.NewStage8Subtitles())
	workflowRegistry.Register(stages.NewStage9Concat())
	workflowRegistry.Register(stages.NewStage10Burn())
	workflowRegistry.Register(stages.NewStage11Final())
	workflowRegistry.Register(stages.NewStage12Review())
	log.Printf("workflow stages registered: %d (B2: 0-12 all registered, 5-12 skeleton)", len(workflowRegistry.List()))

	// Hydrate user-added style baselines into the in-memory
	// registry. Built-ins register at package init() time.
	if err := styleStore.Hydrate(); err != nil {
		log.Fatalf("hydrate style: %v", err)
	}
	log.Printf("style baselines loaded: %d total (13 builtin + %d user)",
		style.Default.Count(),
		style.Default.Count()-13)

	srv := &http.Server{
		Addr: cfg.HTTPAddr,
		Handler: api.NewRouter(api.Deps{
			Project:     projectStore,
			Node:        nodeStore,
			Connection:  connectionStore,
			Asset:       assetStore,
			History:     historyStore,
			Style:       styleStore,
			Workflow:    workflowStore,
			Registry:    workflowRegistry,
			StorageDir:  cfg.StorageDir,
			Presets:     store.Presets,
			System:      systemStore,
		}),
		ReadHeaderTimeout: 10 * time.Second,
	}

	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer stop()

	go func() {
		log.Printf("HTTP server listening on %s", cfg.HTTPAddr)
		if err := srv.ListenAndServe(); err != nil && !errors.Is(err, http.ErrServerClosed) {
			log.Fatalf("http server: %v", err)
		}
	}()

	<-ctx.Done()
	log.Printf("shutdown signal received")
	shutdownCtx, cancel := context.WithTimeout(context.Background(), 10*time.Second)
	defer cancel()
	if err := srv.Shutdown(shutdownCtx); err != nil {
		log.Printf("http shutdown: %v", err)
	}
	log.Printf("bye")
}
