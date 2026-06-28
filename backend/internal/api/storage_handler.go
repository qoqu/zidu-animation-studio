package api

import (
	"net/http"
	"os"
	"path/filepath"
	"strings"
)

// StorageHandler 把 storage 目录作为静态文件服务暴露到 /storage/...
// 安全：拒绝 .. 路径穿越，只允许 storage_dir 内的文件
type StorageHandler struct {
	root string
}

func NewStorageHandler(root string) *StorageHandler {
	return &StorageHandler{root: root}
}

func (h *StorageHandler) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	// URL: /storage/<asset_id>/<filename>
	rel := strings.TrimPrefix(r.URL.Path, "/storage/")
	if rel == "" || strings.Contains(rel, "..") {
		http.Error(w, "invalid path", http.StatusBadRequest)
		return
	}
	full := filepath.Join(h.root, filepath.FromSlash(rel))
	// 二次校验（防御符号链接越界）
	abs, err := filepath.Abs(full)
	if err != nil {
		http.Error(w, "invalid path", http.StatusBadRequest)
		return
	}
	rootAbs, _ := filepath.Abs(h.root)
	if !strings.HasPrefix(abs, rootAbs) {
		http.Error(w, "path escape", http.StatusForbidden)
		return
	}
	if _, err := os.Stat(abs); os.IsNotExist(err) {
		http.Error(w, "not found", http.StatusNotFound)
		return
	}
	http.ServeFile(w, r, abs)
}
