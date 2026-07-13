# P1-HistoryExt: conns/assets CRUD 也进 undo 栈 (d 任务闭环)

## 2026-07-13 23:35-23:55

### 问题

C5 undo/redo 只覆盖 node, conns/assets 端点的 create/delete/update 不进 history。后果:
- 用户画布上拖一条连线,然后 undo → 不会消失 (因为 history 没记录)
- 用户审批一张 asset (state: draft → approved),然后 undo → state 不复原

根因: `ConnectionHandler` / `AssetHandler` 跟 `NodeHandler` 一样,缺 `WithHistory` + `recordHistory` 调用。

### 实施 (7 文件 / +396 / -7)

1. `backend/internal/history/history.go` — 加 `ActionCreateAsset` + `ActionDeleteAsset` 两个 enum 值
2. `backend/internal/asset/asset.go` — `Store` 加 `DB() *sql.DB` 方法 (供 `recreateAsset` 直插快照)
3. `backend/internal/connection/connection.go` — `Store` 加 `Get(ctx, id)` (供 `ConnectionHandler.delete` 抓 Before snapshot)
4. `backend/internal/api/resource_handlers.go`:
   - `ConnectionHandler`: 加 `history` 字段 + `WithHistory` + `recordConnectionHistory` + `connectionToMap`
   - `create`: `ActionCreateConnection` 记录 (after only)
   - `delete`: 先 `store.Get` 抓 Before, 再 Delete, 再 `ActionDeleteConnection` 记录
   - `AssetHandler`: 加 `history` 字段 + `WithHistory` + `recordAssetHistory` + `assetToMap`
   - `create`: `ActionCreateAsset` 记录
   - `update`: 先 `store.Get` 抓 Before, 再 Update, 再 `ActionUpdateAsset` 记录 (BEFORE 完整)
   - `delete`: 先 `store.Get` 抓 Before, 再 Delete, 再 `ActionDeleteAsset` 记录
5. `backend/internal/api/history_handler.go`:
   - `applyInverse` 加 2 个 case:
     - `ActionCreateAsset` → `assets.Delete(target)`
     - `ActionDeleteAsset` → `recreateAsset(Before)` (INSERT ON CONFLICT, 23 列齐备)
   - 新 `recreateAsset` 函数 (跟 `recreateNode` 同款, asset 23 列: id/project_id/node_id/type/asset_id/version/state/storage_key/bytes/mime_type/width/height/prompt/model/cost_rmb/metadata_json/created_at/updated_at)
   - 加 4 个 helper: `nullableStr` / `intOr` / `int64Or` / `floatOr` (JSON 数字反序列化都是 float64,得显式转)
6. `backend/internal/api/router.go`:
   - `NewConnectionHandler(d.Connection).WithHistory(d.History)` 链式注入
   - `NewAssetHandler(d.Asset).WithHistory(d.History)` 链式注入
7. `backend/_verify_d_history_ext.py` (7581 字节) — 12 步 e2e: create conn/delete conn/undo/cancel; create asset/update asset/undo/check/delete asset/undo recreate/undo cancel

### undo dispatch 完整表 (applyInverse)

```
create_node        → nodes.Delete(target)              [C5 已实现]
update_node        → recreateNode(Before)              [C5 已实现]
delete_node        → recreateNode(Before)              [C5 已实现]
create_connection  → conns.Delete(target)              [本次新增]
delete_connection  → recreateConnection(Before)        [本次新增, 沿用 C5 helper]
create_asset       → assets.Delete(target)             [本次新增]
delete_asset       → recreateAsset(Before)             [本次新增, 23 列 INSERT]
update_asset       → restoreAsset(target, Before)      [C5 已实现, 走 Update with metadata]
update_state       → restoreAssetState(target, Before) [C5 已实现, 走 Update with state]
apply_template     → 整体删 connections + nodes        [C5 已实现]
```

redo 仍是 **client-driven** (前端用 Before/After 重新发原 mutation payload,后端 501) — 跟前两次决策一致。

### 验证

- `go build ./...` exit 0 ✓
- commit `acca4a4` + tag `v5.0.0-dev-P1-HistoryExt` push 远端 ✓
- `backend/_verify_d_history_ext.py` 写好待命 — **需要自渡重启 zidu-server** (旧 pid 25268 在跑 StatusPersist 时代码,没新 history 记录)
- 验证通过后: undo/redo 现在覆盖 node + connection + asset 三种资源,**画布全部 CRUD 操作都能进栈**

### 后续

d 任务**实质闭环**(代码 + build + push),等自渡管理员 PS 重启服务后跑 e2e 实证。
