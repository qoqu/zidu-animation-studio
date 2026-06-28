package config

import (
	"os"
	"path/filepath"
)

type Config struct {
	HTTPAddr   string
	DataDir    string
	DBPath     string
	StorageDir string
}

func Load() *Config {
	dataDir := getenv("ZIDU_DATA_DIR", "./data")
	cfg := &Config{
		HTTPAddr:   getenv("ZIDU_HTTP_ADDR", ":8080"),
		DataDir:    dataDir,
		DBPath:     filepath.Join(dataDir, "zidu.db"),
		StorageDir: filepath.Join(dataDir, "storage"),
	}
	_ = os.MkdirAll(cfg.StorageDir, 0o755)
	return cfg
}

func getenv(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}
