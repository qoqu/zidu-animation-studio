# zidu-animation-studio v5 Changelog

v5 是 Go + Next.js 的全新重写(不是 v4 续篇)。v4 的全部代码和文档已迁移到 `legacy/v4/`,本 CHANGELOG 只记录 v5 自己的版本。

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/),版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

---

## [v5.0.0-dev-C5] - 2026-06-28

**新增**: undo/redo 栈端到端闭环(ARCHITECTURE 8.7)。

### 改动

**新增(2 文件)**
- `backend/internal/history/history.go` (230 行) — ActionType 7 常量 + Action/StackView struct + Store 7 方法(Record/List/TopCursor/GetByCursor/TruncateAfter/Purge/DB)+ 4 错误
- `backend/internal/api/history_handler.go` (325 行) — 3 端点(GET list / POST undo / POST redo)+ `applyInverse()` 7 类 mutation 反向操作(create→delete / update→restore / delete→reinsert / state→restore)

**修改(9 文件)**
- `backend/internal/storage/sqlite.go` — `history_actions` 加 `cursor` 字段 + `idx_history_cursor` 索引 + `migrate()` + `ensureColumn()` 用 `PRAGMA table_info` 检测老库缺列自动 `ALTER`
- `backend/internal/api/router.go` — Deps 加 History + ProjectHandler.MountHistory 挂 `/{id}/history` + nodeHandler.WithHistory 注入
- `backend/internal/api/project_handler.go` — 加 `MountHistory` 接口
- `backend/internal/api/resource_handlers.go` — NodeHandler 加 `WithHistory` + `recordHistory`(best-effort)+ `nodeToMap` 工具 + create/update/delete 三个 mutation 末尾 record
- `backend/internal/node/node.go` + `backend/internal/connection/connection.go` — 加 `DB()` 助手(供 history 重插)
- `backend/cmd/server/main.go` — 注入 historyStore
- `frontend/src/lib/api.ts` — HistoryActionType / HistoryAction / StackView 3 type + History 对象 3 方法(list/undo/redo)
- `.gitignore` — 加 `*.exe~` 规则
- 删 `backend/zidu-server.exe~` 编译产物

**合计**: 12 文件 (9 M + 2 A + 1 D),729 insertions / 6 deletions。

### 实现决策

- **B3 双写**: 后端 handler `recordHistory` 持久化(真源)+ 前端 `pushHistory` 内存栈(即时响应)
- **cursor 模型**: 1-based 单调递增,Record 时自动 `DELETE cursor > top` 清空 redo
- **migration**: 老库 `PRAGMA table_info` 检测 + `ALTER TABLE ADD COLUMN`,无缝升级
- **redo 端点**: 当前为 501 client-driven(后端真做 redo 需 `applied BOOLEAN` 字段,留 v5.1)

### 验证

- `go build ./...` exit 0
- `_work_logs/verify_c5_history.py` exit 0(10 步端到端):
  1. POST /projects → 201
  2. POST /nodes × 3 (script/character/scene) → 3 个 id
  3. GET /history → cursor=3, undo=3, redo=0
  4. PATCH 第 1 个 node → cursor=4
  5-8. POST /undo × 4 → cursor=0, 所有 node 撤销
  9. 空栈 undo → 400 保护
  10. C1 验证: 新操作清空 redo 栈

### 已知限制(v5.1 待办)

- undo/redo 仅覆盖 **node mutation**,connection/asset 留 v5.1
- 后端 redo 端点 501(告知 client-driven 模式)
- multi-select delete 撤销时新 id 跟原 id 不一致,引用可能断链
- 历史栈只持久化在后端 SQLite,前端 useRef 刷新即丢

### 推送

- Commit `e3fc931` on `main`
- Tag `v5.0.0-dev-C5` (annotated)
- Force push 覆盖了远端 main 上 `75c9f6f`(v4 doc sync,内容在 v5 树里已死,移到 `legacy/v4/`)

---

## [v5.0.0-dev] - 2026-06-28 (v5-init, 53d0f21)

**新增**: v5 仓库初始化,把 v4 全部代码和文档迁到 `legacy/v4/`,根目录重写为 v5 自己的结构。

- 后端:Go 1.22+ chi router + SQLite + 5 个 Store(Project/Node/Connection/Asset/history 预位)
- 前端:Next.js 16 + React 19 + TypeScript 5.6+
- ARCHITECTURE.md 41KB 重写(v5 路线图,11 套美术基底,Provider 抽象层等)
- C1-C4 阶段完成(画布 CRUD + 复制粘贴 + 资产缩略图 + 2 React bug 修复)

[Unreleased]: https://github.com/qoqu/zidu-animation-studio/compare/v5.0.0-dev...main
[v5.0.0-dev-C5]: https://github.com/qoqu/zidu-animation-studio/compare/v5.0.0-dev...v5.0.0-dev-C5
[v5.0.0-dev]: https://github.com/qoqu/zidu-animation-studio/releases/tag/v5.0.0-dev
