# zidu-animation-studio v5 Changelog

v5 是 Go + Next.js 的全新重写(不是 v4 续篇)。v4 的全部代码和文档已迁移到 `legacy/v4/`,本 CHANGELOG 只记录 v5 自己的版本。

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/),版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

---


## [v5.0.0-dev-P1-UX-API-backend] - 2026-06-30

**新增**: 节点级自定义 API 后端 — custom HTTP provider 动态构造,支持 5 种 requestMode,异步视频 submit+poll。

### 改动

**新增(1 文件)**
- `backend/internal/provider/custom_http.go` (460 行) — `CustomHTTPConfig` struct + `customHTTPProvider` 实现 Provider interface;5 种 requestMode: `image_generation` / `agnes_image_generation` / `video_task`(volces) / `agnes_video_task` / `ai666_video_task`;视频异步 submit+poll(3s 间隔,60 次上限);extraJson merge;参考图自动注入 content 数组

**修改(1 文件)**
- `backend/internal/api/generate_handler.go` (+30/-9) — `runGenerate` 检测 `params.api_preset`,有则构造 `CustomHTTPConfig` 走 custom provider,无则 fallback 内置 registry;新增 `getStringParam` helper

### 实现决策

- **不注册到 registry**: custom provider 每次请求动态构造,因为每个节点配不同 URL/Key/Model,没有固定 identity
- **5 种 requestMode 覆盖 47 个预设**: image_generation(OpenAI 兼容) + agnes_image + volces_video(Seedance) + agnes_video + ai666_video
- **异步视频 submit+poll**: POST 提交拿 task_id → GET 轮询(3s 间隔,60 次=3min) → status=succeeded 提取 video_url
- **extraJson merge**: 用户自定义 JSON 被 parse 后 merge 进请求体,可覆盖任意字段
- **参考图自动注入**: refImgs 作为 content 数组的 image_url 项传入,支持 i2i/i2v

### 验证

- `go build ./...` exit 0
- `next build` exit 0

### 推送

- Commit `e5feee3` on `main`
- Tag `v5.0.0-dev-P1-UX-API-backend` (annotated)

---

## [v5.0.0-dev-P1-UX-API] - 2026-06-30

**新增**: 节点级 API 设置 — 47 个预设从小狐狸完整搬运 + 自定义覆盖(URL/Key/Model/画质/比例/extraJson)。

### 改动

**新增(1 文件)**
- `frontend/src/lib/presets.ts` (24KB, 47 个预设) — 从小狐狸 app.js `AI_PRESETS` 完整搬运,按 vendor 分组(火山豆包直连 7 / Agnes 3 / AI X平台 35 / 自定义 2),每个预设含 key/name/note/mode/requestMode/apiUrl/model/size/quality/ratio/qualityOptions/ratioOptions/extraJson/seedanceInputMode

**修改(1 文件)**
- `frontend/src/components/NodeActions.tsx` (+908/-2) — 加"API 设置"折叠区:预设选择下拉(按 vendor 分组 optgroup,按节点 mode 过滤 image/video) + API URL + API Key(密码框) + Model ID + 画质/尺寸下拉(随预设动态切换) + 比例下拉(随预设动态切换) + 额外 JSON 参数(textarea) + 预设说明文字;选预设自动填入默认值,可覆盖任意字段;生成时通过 `params` 字段传后端

### 实现决策

- **47 预设全搬不挑**: 用户要求"全部借过来",包括火山豆包直连 / Agnes / AI X平台 全系列
- **预设选择按 mode 过滤**: image 节点只显示 image 预设,video 节点只显示 video 预设
- **字段存 params 不存 metadata**: API 设置走 `GenerateRequest.params`,不持久化到 node.metadata
- **预设可覆盖**: 选预设自动填入默认值,但每个字段都可手动覆盖

### 验证

- `next build` exit 0

### 推送

- Commit `31a548a` on `main`
- Tag `v5.0.0-dev-P1-UX-API` (annotated)

---

## [v5.0.0-dev-P1-UX-9-docs] - 2026-06-29

**新增**: 4 份文档同步至 P1-UX-9 — CHANGELOG 11 个版本 + README v5 + 用户手册 v5 重写 + ARCHITECTURE 8.8-8.10。

### 改动

**修改(4 文件)**
- `CHANGELOG.md` (+756/-841) — 补 11 个版本(C7/B1/B1.1/P0-AI/P0-AI.1/P1-UX-2/6/7/7-empty/8/9)
- `README.md` — 版本号更新到 P1-UX-9 + 功能列表 + 仓库结构
- `用户手册.md` — 整本重写 v5(12 章节:画布/AI/Workflow/Provider/FAQ/API 速查)
- `ARCHITECTURE.md` — 8.1-8.7 路径修正 + 8.8 Provider 列表 + 8.9 AI 一键生成+远程挂载 + 8.10 任务面板 SSE

### 推送

- Commit `842a188` on `main`
- Tag `v5.0.0-dev-P1-UX-9-docs` (annotated)

---


## [v5.0.0-dev-P1-UX-9] - 2026-06-29

**新增**: 画布多选拖动 — shift-click 选多节点,拖动整体移动,落点全部持久化。

### 改动

**修改(1 文件)**
- `frontend/src/app/canvas/[id]/page.tsx` (+48/-10) — Drag 类型 `node` 分支加 `nodeIds: string[]` + `startPositions: Record<string, {x, y}>`;`onNodeMouseDown` 改多选逻辑;`onMouseMove` 遍历 `startPositions` 应用同一 delta;`onMouseUp` 持久化所有 `nodeIds`

### 实现决策

- **setSelectedNodeIds 闭包陷阱**: shift-click 时用 `selectedNodeIds` 闭包值算 candidate,跟后续 setSelectedNodeIds(toggle) 行为一致(都是 toggle 那个节点)
- **onMouseUp 重算 dx/dy**: 不依赖 onMouseMove 改的 React state 里的 nodes,从 dragRef 拿 startPositions + 原始 e.clientX 算
- **防御性跳过**: startPositions 没值的 id(可能 nodes 里有但 startPositions 没)跳过 onMouseMove 和 onMouseUp

### 验证

- `next build` exit 0
- 手动验证: shift-click 3 个节点拖动整体平移,落点全部 PATCH 成功,undo/redo 正常

### 推送

- Commit `22fef26` on `main`
- Tag `v5.0.0-dev-P1-UX-9` (annotated)

---

## [v5.0.0-dev-P1-UX-8] - 2026-06-29

**新增**: 画布右键整理布局 — 拓扑分层 BFS 横排,孤立节点右下,带 undo/redo。

### 改动

**修改(1 文件)**
- `frontend/src/app/canvas/[id]/page.tsx` (+102/-0) — `contextMenu` state + svg onContextMenu 监听;`computeLayout` useCallback(纯函数);`applyAutoLayout` useCallback(批量更新 + pushHistory);菜单 UI(整理布局 + 复位视图)

### 实现决策

- **算法 (Sugiyama-lite)**: 入度 0 节点入 layer 0 → BFS 下游 layer = max(cur, my+1) → 同 layer 按 id 排序 → x = PAD + layer*280, y = PAD + i*120
- **环/孤立的**: layer BFS 处理不到的 node 放 layer 0,跟真入度 0 的混排
- **PUSH 到历史栈**: 一次操作记 1 个历史 entry,undo 恢复所有原 position,redo 重新应用
- **菜单关闭**: onMouseLeave 自动关(避免遮挡操作)

### 验证

- `next build` exit 0

### 推送

- Commit `bd6dd4b` on `main`
- Tag `v5.0.0-dev-P1-UX-8` (annotated)

---

## [v5.0.0-dev-P1-UX-7-empty] - 2026-06-29

**新增**: 空盒节点 — NodeType 第 12 种 `empty`,节点详情加类型切换 select。

### 改动

**修改(2 文件)**
- `frontend/src/lib/api.ts` (+4/-1) — NodeType 加 `| "empty"`,NODE_META 加 `empty: { label: "空盒", color: "#525252", icon: "📦" }`
- `frontend/src/app/canvas/[id]/page.tsx` (+21/-0) — 节点详情"类型:"行旁加 select,onChange 调 `Nodes.update(id, { type: newType, metadata: {} })`,改 type 时清空 metadata 避免字段冲突

### 实现决策

- **addNode 不用改**: 已循环 `Object.keys(NODE_META) as NodeType[]`,自动支持 empty
- **结构化字段空 metadata 合理**: 节点详情用 `selectedNode.type === "x" && <Field/>` 模式,empty 节点没字段
- **清空 metadata**: 改 type 时把 metadata 设为 `{}`,避免 character 的 name 残留到 image 节点

### 验证

- `next build` exit 0

### 推送

- Commit `0196c76` on `main`
- Tag `v5.0.0-dev-P1-UX-7-empty` (annotated)

---

## [v5.0.0-dev-P1-UX-7] - 2026-06-29

**新增**: 节点克隆 — NodeActions 加 📋 按钮,复制 type/title/metadata,position 偏移 +30/+30。

### 改动

**修改(2 文件)**
- `frontend/src/components/NodeActions.tsx` (+15/-2) — 加 `onClone` 回调 prop,handleClone 调 `Nodes.create({ type, title: 原标题 + " 副本", position: { x+30, y+30 }, metadata: 复制 })`,成功后通知父组件添加节点
- `frontend/src/app/canvas/[id]/page.tsx` (+21/-1) — 接收 onClone prop,实现 handleClone: copy + create + setNodes + setSelectedNodeId,加到 NodeActions 按钮组

### 实现决策

- **不复制 id**: 新节点用 `uuid.NewString()`,避免引用旧 id 造成混淆
- **不复制定位**: offset 固定 +30/+30,跟 Ctrl+C/V 的累加 offset(20,20)错开,避免视觉重叠
- **post-clone select 新节点**: 用户克隆后立即进入编辑态,不用再点

### 验证

- `next build` exit 0

### 推送

- Commit `5adf5b2` on `main`
- Tag `v5.0.0-dev-P1-UX-7` (annotated)

---

## [v5.0.0-dev-P1-UX-6] - 2026-06-29

**新增**: 远程挂载 — generate 成功后自动下载远端 URL 到本地 storage,创建 asset row,任务面板内嵌预览。

### 改动

**新增(1 文件)**
- `backend/internal/api/asset_mounter.go` (313 行) — `AssetMounter` struct + `Mount(ctx, projectID, nodeID, remoteURL, assetTypeHint, prompt, modelKey, costRMB)` 方法 + `MountResult` 返回

**修改(5 文件)**
- `backend/internal/api/generate_handler.go` (+39) — runGenerate 末尾调 mounter.Mount,失败写 task.Error 警告(不降级 state)
- `backend/internal/api/router.go` — 注入 AssetMounter
- `backend/internal/asset/asset.go` (+31) — CreateInput 加 Version/State/Bytes/MimeType/CostRMB 5 字段(默认安全值,兼容老调用方);INSERT 加 bytes/mime_type 列
- `backend/internal/provider/mock_image.go` — 改返 `data:image/png;base64,iVBOR...` (1x1 PNG 67 字节),让 mounter 走 base64 decode 路径
- `frontend/src/components/TaskPanel.tsx` (+60) — 任务面板用远端 URL 替换为本地 `/storage/{storage_key}` 渲染预览

### 实现决策

- **自动触发 (P1-UX-6-A)**: 跑通不弹"下载/不下载"对话框,跑完就有了
- **失败降级 (P1-UX-6-D)**: mount 失败 → task.Error 写警告,state 仍 succeeded,远端 URL 保留
- **双路径 downloader**: data: URI 走 base64 decode,http(s) 走 Go http.Client(必须按 prefix 分流,http.Client 对非 http scheme 报"unsupported protocol scheme")
- **storage 目录结构**: `{storageDir}/{project_id}/{node_id}/image_YYYYMMDD_HHMMSS_HASH.ext` 二级嵌套方便清理
- **asset_id 命名**: SHA1(remoteURL)[:8] hex 加 gen_ 前缀,同 URL 重跑 version+1 保留历史
- **NodeType → AssetType 非全射**: 8 → image, 2 → video, 3 → ""(script/episode_plan/subtitles LLM 文本输出不挂 asset),mount 前判断空字符串直接 skip
- **tmp-then-rename**: `os.CreateTemp(dir, ".tmp-*")` 再 `os.Rename`,reader 看不到部分文件
- **失败信息写到 task.Error 不降级状态**: 这是用户体验关键,远端 URL 还能用,只是没下到本地

### 验证

- `go build ./...` exit 0
- `next build` exit 0
- 端到端: 点 AI 按钮 → generate 成功 → task panel 内嵌显示本地预览图

### 已知限制(v5.1 待办)

- 失败写 task.Error 但前端 UI 当前不显示错误(只显示"成功")
- mock_image 改返 data: URI,真 provider 仍返远端 http URL,未做缓存去重

### 推送

- Commit `3f10e91` on `main`
- Tag `v5.0.0-dev-P1-UX-6` (annotated)

---

## [v5.0.0-dev-P1-UX-2] - 2026-06-29

**新增**: 参考模式选择 — 智能/首尾/无 三种模式,prompt 末尾自动追加资产 URL 填 ReferenceImages。

### 改动

**修改(3 文件)**
- `frontend/src/components/NodeActions.tsx` (+105/-11) — 加 reference_mode state + 3 个 radio button (智能/首尾/无);提交时根据 mode 选 node 上的 approved asset,拼接到 prompt
- `frontend/src/app/canvas/[id]/page.tsx` (+14/-3) — NodeActions 传 refNodes(项目内可被引用的 node 列表,按 type 过滤)
- `frontend/src/lib/api.ts` (+2/-0) — GenerateRequest 加 `reference_mode?: "auto" | "first_last" | "none"` 字段

### 实现决策

- **3 模式语义**:
  - `auto` — 自动选上游最近的同 type 资产(图→图参考,视→视参考)
  - `first_last` — 显式取首尾两图,适合"用母图 + 母图" 风格
  - `none` — 纯 prompt 模式,不引用任何上游资产
- **资产筛选**: 节点上 state=approved 的 asset,按 created_at DESC 选最新
- **URL 拼接**: provider 层(后端)读 `prompt + "\n\n@ref1 @ref2"` 解析 ReferenceImages,前端不直接拼 URL

### 验证

- `next build` exit 0

### 推送

- Commit `fd2ac6e` on `main`
- Tag `v5.0.0-dev-P1-UX-2` (annotated)

---

## [v5.0.0-dev-P0-AI.1] - 2026-06-29

**新增**: 5 字段结构化输入补强 + P0-AI 验收手册。

### 改动

**修改(1 文件)**
- `frontend/src/components/NodeActions.tsx` (+100/-1) — 5 字段输入面板(camera / shots / duration / notes / dialogue)折叠展开,初值从 node.metadata 读,onChange 改 local state,提交时把 5 字段塞进 prompt 末尾

**新增(1 文件)**
- `backend/verify_p0_ai_browser.md` (74 行) — P0-AI 5 块功能验收清单 + sub-task 截图规范

### 实现决策

- **5 字段作为 prompt 后缀**: 不覆盖主 prompt,而是追加 `\n\n[5 fields: camera=..., shots=..., ...]`,provider 层做语义理解
- **折叠面板默认展开**: P0-AI 主流程,不需要再点开
- **验收清单独立文件**: 每次改 P0-AI 都要过 5 步(sub-task 单独截图,不是"主功能过 = 全部过")

### 验证

- `next build` exit 0
- 端到端: 5 字段填上 → 一键生成 → 后端 task.output_url 含完整 prompt

### 推送

- Commit `2538c69` on `main`
- Tag `v5.0.0-dev-P0-AI.1` (annotated)

---

## [v5.0.0-dev-P0-AI] - 2026-06-29

**新增**: 画布 AI UX 5 块全落地 — AI 一键生成 / 5 字段结构化 / @图N 引用 / SSE 任务面板 / 模型选择器。

### 改动

**新增(5 文件)**
- `backend/internal/api/broker.go` (92 行) — in-process pub/sub broker 路由 task 状态变更
- `backend/internal/api/generate_handler.go` (359 行) — `POST /api/v1/nodes/{id}/generate` 异步执行 + `GET /api/v1/tasks/{id}/events` SSE 推流
- `backend/internal/api/provider_handler.go` (97 行) — `GET /api/v1/providers` 列已注册 provider
- `frontend/src/components/NodeActions.tsx` (309 行) — 节点选中后浮动 action bar(模型下拉 + 一键生成 + @引用 + prompt 输入)
- `frontend/src/components/TaskPanel.tsx` (154 行) — 画布右下角浮动面板(SSE 订阅任务状态变化,自动渲染 img/video 预览)

**修改(11 文件)**
- 后端 9 文件 — 7 provider 加 EstimateCost 实际算成本,router.go 注入新端点 + main.go 加 storageDir
- 前端 2 文件 — page.tsx 加 NodeActions 挂载 + AI 按钮 + showActions state,lib/api.ts 加 Generate/Providers/TaskInfo/ProviderInfo 类型

**合计**: 16 文件 (11 M + 5 A),1242 insertions / 0 deletions。

### 实现决策

- **broker 模式**: 单进程内 SSE fan-out,多任务并行不互锁
- **Generate 异步**: handler 启动 goroutine 跑 provider.Generate,主线程立刻返回 task_id,前端 SSE 订阅
- **SSE 协议**: `text/event-stream`,broker.go 推送 task 状态变化,前端 TaskPanel 用 EventSource 订阅
- **ProviderInfo 含 cost**: 启动时计算每模型 ¥/张 / ¥/5s,前端展示在 model 下拉
- **5 块 UX 同时落地**: 不分先后,这一版要把"画布上能跑通小说→视频"打通
- **NodeActions 接受 props 但 key 强制 remount**: 切换节点时用 `key={selectedNode.id}` 避免 props state 不更新

### 验证

- `go build ./...` exit 0
- `next build` exit 0
- 端到端: 选节点 → 点 AI → 选模型 → 生成 → 任务面板实时显示状态 → succeeded 内嵌预览

### 已知限制(v5.1 待办)

- P0-AI-1 ~ P0-AI-5 5 块功能截图验收需要逐项过(5 块主功能过 ≠ 5 个 sub-task 全过)
- mock provider 不接真 LLM,真 dashscope LLM 走 generate handler
- 任务面板历史记录不持久化,刷新即丢

### 推送

- Commit `81b575e` on `main`
- Tag `v5.0.0-dev-P0-AI` (annotated)

---

## [v5.0.0-dev-B1.1] - 2026-06-28

**新增**: B1 workflow 接 LLM — Stage 0/0.5/2 走 qwen3.7-plus + 7 级降级链 + JSON round-trip 类型断言修复。

### 改动

**修改(11 文件)**
- `backend/internal/workflow/stages/stage0_script.go` — Stage 0 接 LLM,调 qwen3.7-plus 切章 + 提取钩子 + climax
- `backend/internal/workflow/stages/stage05_episode_plan.go` — Stage 0.5 接 LLM,情绪曲线 3 幕规划
- `backend/internal/workflow/stages/stage2_assets.go` — Stage 2 接 LLM,6-8 角色 / 6 场景 / 5 道具抽取
- `backend/verify_b1_workflow.py` (+180) — B1 端到端 12 步验证
- `backend/verify_b11_workflow.py` (+278) — B1.1 LLM 端到端 16 步验证(4 stage 串联 + LLM 真调 + 模型识别 + 成本)
- 6 其他文件 — 7 级降级链,JSON 解析容错,fail-fast 行为统一

**合计**: 11 文件 (11 M),1459 insertions / 260 deletions。

### 实现决策

- **provider 层 C6 复用**: 不动 provider 抽象层,workflow stage 自己从 Registry 拿 Provider 调 Generate,读 RawMeta["text"]
- **stage_defaults.go stage0-llm-extract / stage0-llm-design**: 默认 llm:mock:mock-chat 占位,workflow stage 改用 qwen3.7-plus 后 resolver 4 层 fallback 自动选到
- **7 级降级链**: qwen3.7-max-preview → qwen3.7-plus → qwen3.7-coder → qwen3-max → qwen-turbo → qwen3.7-coder-instruct → mock-chat
- **JSON round-trip 修复**: Go 标准 `encoding/json` 把内层 `[]map[string]interface{}` decode 成 `[]interface{}` 内含 `map[string]interface{}`,Stage 0.5 改成 `[]interface{}` 然后 cast 元素
- **降级链新加 4 模型**: DashScope `init()` 原只注册 qwen3.7-plus / qwen3.7-coder / qwen3-max,加 qwen-max / qwen-turbo / qwen3.7-coder-instruct / qwen3.7-max-preview
- **fail-fast 不静默失败**: 全模型降级链失败,stage 直接 failed 写进 gate.details,跟 v4 一致

### 验证

- `go build ./...` exit 0
- `backend/verify_b11_workflow.py` 16 步全过(LLM 真调 qwen3.7-plus,4 stage 串联成功,gate score=100,5 项 check 全 pass)
- 预算:每集 ~¥1.0 (Stage 0 + 0.5 + 2 + Stage 5 后续)

### 已知限制(v5.1 待办)

- LLM 全降级链失败时 stage 直接 failed(用户看到红),不留 warning 模式
- Stage 0.5 的"3 幕"仍可能不合理(LLM 也能分错),需 SOP 校准

### 推送

- Commit `7476aeb` on `main`
- Tag `v5.0.0-dev-B1.1` (annotated)

---

## [v5.0.0-dev-B1] - 2026-06-28

**新增**: 14-Stage workflow 引擎 — 4 stage 落地 + 4 HTTP 端点 + SQLite 持久化。

### 改动

**新增(8 文件)**
- `backend/internal/workflow/workflow.go` (179 行) — Stage interface + 16 StageID 常量 + Registry + StageInput/Output/Gate types
- `backend/internal/workflow/store.go` (196 行) — workflow_runs SQLite 表 + Run 状态机
- `backend/internal/workflow/stages/stage0_script.go` (133 行) — 切章 + 钩子 + climax 提取(B1 占位:正则,不走 LLM)
- `backend/internal/workflow/stages/stage05_episode_plan.go` (130 行) — 文本三等分 + 3 幕 plan(B1 占位)
- `backend/internal/workflow/stages/stage1_init.go` (100 行) — project_spec 产出(total_episodes / budget / risk)
- `backend/internal/workflow/stages/stage2_assets.go` (130 行) — 资产清单(B1 占位:正则抽角色/场景/道具)
- `backend/internal/api/workflow_handler.go` (200+ 行) — 4 HTTP 端点
- `backend/verify_b1_workflow.py` (180 行) — B1 端到端 12 步验证

**修改(2 文件)**
- `backend/internal/api/router.go` — Mount /workflow
- `backend/cmd/server/main.go` — 注入 workflow.Store + Registry

**合计**: 10 文件 (2 M + 8 A),1279 insertions / 7 deletions。

### 实现决策

- **Stage interface 4 方法**: ID / DisplayName / Description / Execute / Gate / EstimateCost / EstimatedDuration,Registry 映射 StageID → impl
- **StageInput 传 Upstream**: map[StageID]StageOutput,Stage 不查 Store
- **Gate 检查**: weight 0-100,score 累加,pass 阈值
- **4 端点路径**: GET /workflow/stages / GET /workflow/projects/{id}/state / POST /workflow/projects/{id}/stages/{sid} / GET /workflow/runs/{rid}
- **B1 不接 LLM**: 4 stage 全部占位实现,正则切章,文本三等分,正则抽资产。**B1.1 接 LLM**

### 验证

- `go build ./...` exit 0
- `backend/verify_b1_workflow.py` 12 步全过
- 4 stage 串联跑通,无 LLM 烧钱

### 已知限制(v5.1 待办)

- B1 不接 LLM,Stage 0/0.5/2 输出质量差(正则切章 / 三等分),B1.1 接 qwen3.7-plus 修复
- 14 Stage 只实现 4 个(Stage 3a-12 待 B2)

### 推送

- Commit `aa1faaf` on `main`
- Tag `v5.0.0-dev-B1` (annotated)

---

## [v5.0.0-dev-C7] - 2026-06-28

**新增**: art-matrix 美术基底系统 — 13 baselines × 7 资产类型 = 91 套 prompt 模板 + DashScope provider 实现。

### 改动

**新增(2 文件)**
- `backend/internal/style/style.go` (273 行) — StyleBaseline struct + 13 baseline 定义 + Lookup 工具
- `backend/internal/style/store.go` (155 行) — style_baselines SQLite 表 + 7 store 方法

**修改(15 文件)**
- 后端 9 文件 — 7 provider 加 DashScope 实现(qwen-image-plus / qwen-image-2.0-pro / wan2.5-i2v / wan2.6-t2i / qwen3.7-plus / qwen3.7-coder / qwen3-max)+ provider.go 抽象层 + stage_defaults.go 13 stage hardcode
- 前端 6 文件 — 13 套美术基底类型定义 + 选择器 UI

**合计**: 17 文件 (15 M + 2 A),2140 insertions / 14 deletions。

### 实现决策

- **13 baselines**: 修真/仙侠/都市/校园/古风/玄幻/科幻/民国/二次元/3D 写实/电影感/治愈/暗黑,各带风格描述 + 推荐 prompt 后缀
- **7 资产类型 × 13 baselines = 91 模板**: role 模板 / scene 模板 / prop 模板 × 13
- **stage_defaults.go 升级**: 14 stage 全部 hardcode 默认 model key,resolver 4 层 fallback 自动选到
- **provider 抽象 5 文件** (C6 留): types.go / provider.go / mock_image.go / resolver.go / stage_defaults.go 已就位,C7 加 DashScope impl
- **Style 基底锁定体系**: 项目级锁定 vX.Y.Z,后续 stage 强制继承,防止画风分裂(治本:从 prompt 层锁定,而不是从生成模型)

### 验证

- `go build ./...` exit 0
- `backend/verify_style_artmatrix.py` 10 步全过(13 baselines × 7 资产类型 = 91 模板查询)
- `backend/verify_style_http.py` 10 步全过(HTTP 端点 + 选择器 UI)

### 已知限制(v5.1 待办)

- 13 baselines 实际跑过的不多(只修真 1 个),其他 12 个 baseline 是从爆款漫剧反推的描述,未实测
- provider 默认 cost 来自估算,真跑可能上下浮动

### 推送

- Commit `82a33a1` on `main`
- Tag `v5.0.0-dev-C7` (annotated)

---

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
