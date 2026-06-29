// asset_mounter.go is P1-UX-6 "杩滅▼鎸傝浇" 鈥?after a generation
// task succeeds, this downloads the remote URL (DashScope
// temporary URL) to local storage and creates an Asset row
// linked to the source node. The canvas can then render the
// thumbnail directly from /storage/{storage_key}.
//
// Design choices:
//   - Auto-triggered (P1-UX-6-A): runGenerate calls Mount at
//     the end of a successful run; no separate user-facing
//     endpoint, no frontend "download or not" dialog.
//   - Best-effort: if the download fails, the task stays
//     "succeeded" and the remote URL is preserved (P1-UX-6-D);
//     we only set a warning in task.Error to surface the issue.
//   - Versioned: re-running on the same node bumps the
//     version counter (assets.UNIQUE on (project_id, asset_id, version))
//     so the canvas can show "v3" overlays if it wants.
//   - Only image/video types mount: text/llm nodes (script /
//     episode_plan / subtitles) get no asset 鈥?they will be
//     handled by B2 in a separate flow.
package api

import (
	"context"
	"crypto/sha1"
	"encoding/base64"
	"encoding/hex"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"

	"zidu-animation-studio-v5/backend/internal/asset"
	"zidu-animation-studio-v5/backend/internal/node"
)

// AssetMounter downloads remote URLs into local storage and
// creates the corresponding Asset row. It is package-level
// stateful (knows storage root + asset store) but otherwise
// stateless 鈥?safe to call from goroutines (the asset store
// is concurrency-safe, the file write uses a temp-then-rename
// pattern so two callers writing the same destination would
// see no partial files).
type AssetMounter struct {
	storageDir string  // backend/data/storage
	store      *asset.Store
	httpClient *http.Client
}

func NewAssetMounter(storageDir string, store *asset.Store) *AssetMounter {
	return &AssetMounter{
		storageDir: storageDir,
		store:      store,
		httpClient: &http.Client{Timeout: 5 * time.Minute},
	}
}

// MountResult is what Mount returns to the caller (runGenerate
// uses it to update the task.OutputAssetID and replace the
// remote URL with the local one).
type MountResult struct {
	AssetID    string  // assets.id (UUID)
	StorageKey string  // relative to storageDir, e.g. "{pid}/{nid}/{filename}"
	Bytes      int64
	MimeType   string
}

// Mount downloads remoteURL into the project's storage subtree
// and inserts an Asset row. Errors are returned to the caller
// for logging; the runGenerate caller decides whether to
// surface them on the task (we choose "warning, not fail").
//
// assetTypeHint comes from the node type 鈫?asset type mapping
// (image / video). We use it as the default; the caller can
// override in a future revision if needed.
func (m *AssetMounter) Mount(ctx context.Context, projectID, nodeID, remoteURL, assetTypeHint, prompt, modelKey string, costRMB float64) (*MountResult, error) {
	if remoteURL == "" {
		return nil, fmt.Errorf("empty remote url")
	}
	if projectID == "" || nodeID == "" {
		return nil, fmt.Errorf("projectID / nodeID required")
	}

	// 1a. If the URL is a data: URI (used by mock providers
	// and certain inline embeds), decode it directly rather
	// than going through http.Client (which would fail on
	// non-http schemes like "data:" or "mock://").
	var (
		body     io.ReadCloser
		mimeType string
	)
	if strings.HasPrefix(remoteURL, "data:") {
		b, mt, err := decodeDataURI(remoteURL)
		if err != nil {
			return nil, fmt.Errorf("decode data uri: %w", err)
		}
		body = io.NopCloser(strings.NewReader(b))
		mimeType = mt
	} else {
		req, err := http.NewRequestWithContext(ctx, http.MethodGet, remoteURL, nil)
		if err != nil {
			return nil, fmt.Errorf("build request: %w", err)
		}
		resp, err := m.httpClient.Do(req)
		if err != nil {
			return nil, fmt.Errorf("http get: %w", err)
		}
		defer resp.Body.Close()
		if resp.StatusCode < 200 || resp.StatusCode >= 300 {
			return nil, fmt.Errorf("http status %d", resp.StatusCode)
		}
		body = resp.Body
		mimeType = resp.Header.Get("Content-Type")
	}

	// 2. Resolve filename + extension
	ext := extFromMime(mimeType)
	now := time.Now().UTC()
	filename := fmt.Sprintf("%s_%s_%s%s",
		sanitizeNodeType(assetTypeHint),
		now.Format("20060102_150405"),
		shortHash(remoteURL),
		ext,
	)

	// 3. Ensure target directory exists
	relDir := filepath.Join(projectID, nodeID)
	fullDir := filepath.Join(m.storageDir, relDir)
	if err := os.MkdirAll(fullDir, 0o755); err != nil {
		return nil, fmt.Errorf("mkdir %s: %w", fullDir, err)
	}
	fullPath := filepath.Join(fullDir, filename)

	// 4. Stream download to a temp file, then rename (atomic
	// from the perspective of /storage/{key} readers).
	tmp, err := os.CreateTemp(fullDir, ".tmp-*")
	if err != nil {
		return nil, fmt.Errorf("create tmp: %w", err)
	}
	tmpPath := tmp.Name()
	defer func() {
		// best-effort cleanup if we never renamed
		_ = os.Remove(tmpPath)
	}()
	bytes, err := io.Copy(tmp, body)
	if err != nil {
		tmp.Close()
		return nil, fmt.Errorf("write file: %w", err)
	}
	if err := tmp.Close(); err != nil {
		return nil, fmt.Errorf("close tmp: %w", err)
	}
	if err := os.Rename(tmpPath, fullPath); err != nil {
		return nil, fmt.Errorf("rename: %w", err)
	}

	// 5. Build the storage_key (relative to storageDir)
	storageKey := filepath.ToSlash(filepath.Join(relDir, filename))

	// 6. Compute the asset_id (stable per remoteURL so reruns
	// of the same source bump version rather than creating a
	// new row). SHA1 first 8 hex chars is plenty.
	assetID := "gen_" + shortHash(remoteURL)

	// 7. Determine next version (asset_id is unique per
	// project_id+asset_id, so we read the existing max version)
	nextVersion, err := m.nextVersion(ctx, projectID, assetID)
	if err != nil {
		return nil, fmt.Errorf("next version: %w", err)
	}

	// 8. INSERT the asset row
	created, err := m.store.Create(ctx, asset.CreateInput{
		ProjectID:  projectID,
		NodeID:     nodeID,
		Type:       asset.AssetType(assetTypeHint),
		AssetID:    assetID,
		Version:    nextVersion,
		State:      asset.StateDraft,
		StorageKey: storageKey,
		Bytes:      bytes,
		MimeType:   mimeType,
		Prompt:     prompt,
		Model:      modelKey,
		CostRMB:    costRMB,
	})
	if err != nil {
		return nil, fmt.Errorf("create asset: %w", err)
	}

	return &MountResult{
		AssetID:    created.ID,
		StorageKey: storageKey,
		Bytes:      bytes,
		MimeType:   mimeType,
	}, nil
}

// nextVersion reads the max version for an asset_id within a
// project, returning 1 if none exists. The asset store doesn't
// expose this query directly, so we use ListByAssetID.
func (m *AssetMounter) nextVersion(ctx context.Context, projectID, assetID string) (int, error) {
	existing, err := m.store.ListByAssetID(ctx, projectID, assetID)
	if err != nil {
		return 0, err
	}
	max := 0
	for _, a := range existing {
		if a.Version > max {
			max = a.Version
		}
	}
	return max + 1, nil
}

// shortHash returns the first 8 hex chars of SHA1(s).
func shortHash(s string) string {
	h := sha1.Sum([]byte(s))
	return hex.EncodeToString(h[:])[:8]
}

// decodeDataURI parses a "data:<mime>;base64,<payload>" URI and
// returns the decoded bytes + the mime type. The base64 branch
// is the only one we support today (matches the format the
// mock provider uses); URL-encoded data URIs are rejected
// because no production provider emits them.
func decodeDataURI(s string) (string, string, error) {
	const prefix = "data:"
	if !strings.HasPrefix(s, prefix) {
		return "", "", fmt.Errorf("not a data uri")
	}
	rest := s[len(prefix):]
	comma := strings.IndexByte(rest, ',')
	if comma < 0 {
		return "", "", fmt.Errorf("missing comma in data uri")
	}
	header := rest[:comma]
	payload := rest[comma+1:]
	// header is "image/png;base64" or "image/png"
	isBase64 := strings.HasSuffix(header, ";base64")
	mime := header
	if isBase64 {
		mime = strings.TrimSuffix(header, ";base64")
	}
	if !isBase64 {
		return "", "", fmt.Errorf("only base64 data uris supported (got header %q)", header)
	}
	decoded, err := base64.StdEncoding.DecodeString(payload)
	if err != nil {
		return "", "", fmt.Errorf("base64 decode: %w", err)
	}
	return string(decoded), mime, nil
}

// extFromMime maps a Content-Type to a file extension. Defaults
// to ".bin" for unknown types 鈥?better than a wrong extension.
func extFromMime(mt string) string {
	mt = strings.ToLower(strings.TrimSpace(mt))
	// strip parameters (e.g. "image/jpeg; charset=utf-8")
	if i := strings.IndexByte(mt, ';'); i >= 0 {
		mt = mt[:i]
	}
	mt = strings.TrimSpace(mt)
	switch mt {
	case "image/jpeg", "image/jpg":
		return ".jpg"
	case "image/png":
		return ".png"
	case "image/webp":
		return ".webp"
	case "image/gif":
		return ".gif"
	case "video/mp4":
		return ".mp4"
	case "video/webm":
		return ".webm"
	case "video/quicktime":
		return ".mov"
	}
	return ".bin"
}

// sanitizeNodeType makes a safe filename prefix out of a node
// type. AssetType values are already lowercase + safe
// (image/video/...) but we belt-and-suspenders for any future
// type that sneaks in a slash.
func sanitizeNodeType(s string) string {
	s = strings.ToLower(strings.TrimSpace(s))
	s = strings.ReplaceAll(s, "/", "_")
	s = strings.ReplaceAll(s, "..", "_")
	if s == "" {
		return "asset"
	}
	return s
}

// nodeTypeToAssetType maps the NodeType that generated this
// output to the AssetType we should record. Text/LLM-only
// nodes (script / episode_plan / subtitles) return "" to
// signal "skip mount entirely" 鈥?the caller is expected to
// check the empty return and not call Mount in that case.
func nodeTypeToAssetType(nt node.NodeType) string {
	switch nt {
	case node.TypeImage, node.TypeCharacter, node.TypeScene,
		node.TypeProp, node.TypeStoryboard, node.TypeStyleBaseline:
		return string(asset.TypeImage)
	case node.TypeVideo, node.TypeConcatenate:
		return string(asset.TypeVideo)
	}
	return ""
}
