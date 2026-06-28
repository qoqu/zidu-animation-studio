# infinite-canvas 架构分析（v5.0 设计输入）

> 来源：D:\Desktop\infinite-canvas\
> 提取日期：2026-06-27
> 用途：v5.0 一站式漫剧工具的"画布前端"子系统设计输入
> 说明：本文档为研究笔记，记录 infinite-canvas 的核心数据模型、AI 接入点、节点体系。**v5.0 实现必须独立重写，不复制原文件**

---

## 1. 项目定位

infinite-canvas 是一个**面向图片创作的画布式 AI 工作台**：

- 核心：无限画布 + 节点拖拽 + 连线 + 撤销重做
- AI 能力：浏览器直连 OpenAI 兼容 API（文生图、图生图、参考图编辑、文本问答）
- 视频：OpenAI 风格 `/v1/videos` + 火山方舟 Agent Plan Seedance 2.0
- 存储：浏览器本地（localForage：IndexedDB 封装）
- 技术栈：Next.js 16 + React + TypeScript + Tailwind + Ant Design + Zustand + TanStack Query

**v5.0 借鉴点**：节点数据结构、撤销重做模型、批量生成的根+子节点模式、OpenAI 兼容 API 接入。

**v5.0 不借鉴**：浏览器本地存储（v5.0 后端用 SQLite/PostgreSQL）、Ant Design UI 库（v5.0 用 shadcn/ui 独立设计）。

---

## 2. 节点体系（infinite-canvas 4 类 → v5.0 11 类）

### 2.1 infinite-canvas 现状（4 类）

| 类型 | 用途 | 核心字段 |
|------|------|----------|
| `image` | 展示/生成图片 | `content` (blob URL) / `storageKey` / `naturalWidth/Height` |
| `text` | 提示词/草稿/AI 文本 | `content` / `fontSize` / `prompt` / `status` |
| `config` | 生成配置（模型/比例/数量） | `generationMode` / `model` / `size` / `count` / `inputOrder` |
| `video` | 展示/生成视频 | `content` (blob URL) / `storageKey` / `bytes` / `mimeType` |

**通用字段**（所有节点）：
- `id` / `type` / `title`
- `position: {x, y}`（画布世界坐标）
- `width` / `height`（画布世界坐标下的尺寸）
- `metadata: CanvasNodeMetadata`（业务状态）

### 2.2 v5.0 扩展（11 类）

针对漫剧 SOP 工作流，扩展为 11 类节点：

| 类型 | 用途 | 对应 SOP Stage |
|------|------|----------------|
| `script` | 剧本段落 | Stage 0（小说→剧本） |
| `episode_plan` | 集级大纲 | Stage 0.5 |
| `style_baseline` | 美术基底选择 | Stage 0.0（基底锁定） |
| `character` | 角色母图（4 视图） | Stage 3a |
| `scene` | 场景母图（主视图+俯视） | Stage 3b |
| `prop` | 道具母图（4 宫格） | Stage 3c |
| `storyboard` | 逐镜故事板 | Stage 4 |
| `image` | 镜头图（生图结果） | Stage 5 |
| `video` | 镜头视频（生视频结果） | Stage 6 |
| `subtitles` | 字幕文件 | Stage 10 |
| `concatenate` | 视频拼接/合成 | Stage 9 |

**v5.0 节点通用字段**（独立设计）：
```go
type Node struct {
    ID        string                 `json:"id"`
    Type      NodeType               `json:"type"`
    Title     string                 `json:"title"`
    Position  Position               `json:"position"`
    Size      Size                   `json:"size"`
    Metadata  map[string]interface{} `json:"metadata"`  // 业务字段
    CreatedAt time.Time              `json:"created_at"`
    UpdatedAt time.Time              `json:"updated_at"`
}
```

**与 infinite-canvas 关键差异**：
1. v5.0 用 Go struct + JSON tag，不用 TS type
2. v5.0 Metadata 是 `map[string]interface{}`（更灵活），不用 `CanvasNodeMetadata` 强类型
3. v5.0 节点类型 11 个（不是 4 个）

---

## 3. 连线体系

### 3.1 infinite-canvas 现状

```ts
type CanvasConnection = {
  id: string;
  fromNodeId: string;
  toNodeId: string;
};
```

**极简**：只存节点 ID，渲染时根据节点位置计算路径。

### 3.2 v5.0 扩展

v5.0 连线需要支持**端口语义**（不只是节点）：

```go
type Connection struct {
    ID            string         `json:"id"`
    FromNodeID    string         `json:"from_node_id"`
    FromPort      string         `json:"from_port"`     // e.g. "image", "text", "metadata.style_baseline"
    ToNodeID      string         `json:"to_node_id"`
    ToPort        string         `json:"to_port"`
    ConnectionType ConnectionType `json:"connection_type"` // data_flow / control_flow / dependency
}
```

**为什么加端口**：v5.0 一个 `storyboard` 节点可能需要"角色图"+"场景图"+"道具图" 3 个上游输入。用端口语义更准确。

**为什么加 ConnectionType**：
- `data_flow`：数据流（角色图 → 镜头图）
- `control_flow`：控制流（Stage 0 完成后才能进 Stage 1）
- `dependency`：依赖（asset 节点 → 版本节点）

---

## 4. 撤销重做

### 4.1 infinite-canvas 模型

- 支持撤销/重做节点、连线、视口、背景和助手会话变化
- 实现细节未在文档中暴露（猜测用 Zustand `temporal` 中间件或自研 history stack）

### 4.2 v5.0 设计

```go
type HistoryAction struct {
    ID        string                 `json:"id"`
    ProjectID string                 `json:"project_id"`
    ActionType ActionType            `json:"action_type"`  // create_node / update_node / delete_node / create_connection / etc.
    Before    map[string]interface{} `json:"before"`
    After     map[string]interface{} `json:"after"`
    Timestamp time.Time              `json:"timestamp"`
    UserID    string                 `json:"user_id"`
}
```

**存储**：SQLite `history_actions` 表（按 project_id 索引）。

**撤销**：取最近一条 Action，apply `Before`，写入反向 Action。
**重做**：取最近一条 Undo Action，apply `After`。

**保留策略**：每个项目保留最近 1000 条（避免 SQLite 膨胀）。

---

## 5. AI API 接入（关键借鉴）

### 5.1 infinite-canvas 的"前台直连"模式

> 项目默认使用前台直连：前端使用浏览器本地配置的 Base URL、API Key 和 Model 直接请求 OpenAI 兼容接口，**不再通过项目服务端转发 AI 请求**。

**好处**：
- 部署简单（后端只服务，不代理）
- 用户自带 key 隔离（多租户无需后端配额管理）
- 切换模型零延迟

**坏处**：
- API Key 暴露在浏览器（v5.0 仍保留这个模式，但 **v5.0 同时支持后端代理模式**，让企业用户可以走后端）
- 速率限制、CORS 受限

### 5.2 v5.0 双模式

```go
type ProviderConfig struct {
    Mode      ProviderMode `json:"mode"`       // "frontend_direct" | "backend_proxy"
    BaseURL   string       `json:"base_url"`
    APIKey    string       `json:"api_key"`     // frontend_direct 模式时存 localStorage；backend_proxy 模式时存后端
    Model     string       `json:"model"`
    Timeout   int          `json:"timeout"`     // 秒
    MaxRetry  int          `json:"max_retry"`
}
```

**frontend_direct 模式**：浏览器 fetch OpenAI 兼容 API（默认）
**backend_proxy 模式**：前端调 Go 后端，后端代理调上游（企业/团队用）

### 5.3 infinite-canvas 支持的 4 类 AI 能力

| 能力 | 端点 | 用途 |
|------|------|------|
| 文生图 | `POST /v1/images/generations` | character/scene/prop/still 节点生图 |
| 图生图/参考图编辑 | `POST /v1/images/edits` | i2i 转换（多模态） |
| 文本问答 | `POST /v1/responses` | LLM 抽取/改写 prompt |
| 视频生成 | `POST /v1/videos` + `GET /v1/videos/{id}` | 镜头视频 |

### 5.4 v5.0 扩展（基于 DashScope）

v5.0 兼容 DashScope OpenAI 兼容端点：

| v5.0 节点 | 调用端点 | DashScope 模型示例 |
|-----------|----------|-------------------|
| `character` `scene` `prop` `image` | `POST /v1/images/generations` | `qwen-image-plus` / `qwen-image-max` |
| `image` (i2i) | `POST /v1/images/edits` | `wan2.5-i2v-preview` / `qwen-image-edit` |
| `script` (LLM 抽取) | `POST /v1/responses` | `qwen3.7-max` / `qwen3.6-flash` |
| `video` | 异步任务（`POST /api/v1/services/aigc/video-generation/video-synthesis`） | `wan2.5-i2v-preview` / `wan2.2-i2v-flash` |

---

## 6. 批量生成 = 根 + 子节点模式（核心借鉴）

### 6.1 infinite-canvas 模式

批量生成多张图片时：
1. 创建一个**根节点**（`isBatchRoot: true`）
2. 创建 N 个**子节点**（`batchRootId` 指回根）
3. 子节点的图片是**实际生成结果**
4. 根节点的 `primaryImageId` 指向**主图**
5. 支持 `imageBatchExpanded` 折叠/展开

**v5.0 完全沿用这个模式**——但用 Go struct：

```go
type BatchGroup struct {
    RootNodeID       string   `json:"root_node_id"`
    ChildNodeIDs     []string `json:"child_node_ids"`
    PrimaryImageID   string   `json:"primary_image_id"`
    Expanded         bool     `json:"expanded"`
    BatchPrompt      string   `json:"batch_prompt"`
    BatchModel       string   `json:"batch_model"`
    BatchStartedAt   time.Time `json:"batch_started_at"`
    BatchCompletedAt *time.Time `json:"batch_completed_at,omitempty"`
}
```

**好处**：
- 12 张场景图 = 1 根 + 12 子，**画布上 1 个节点占位**（折叠态）
- 用户展开看到 12 张图，可选主图
- 任务状态在根节点统一管理（`BatchCompletedAt`）

---

## 7. 图片存储（infinite-canvas 的 `storageKey` 机制）

### 7.1 现状

- 图片 Blob 存 `image_files`（localForage）
- 节点只保存 `storageKey`（引用），不保存 base64
- 删除节点 → 引用清理 → `cleanupUnusedImages` 扫描全部 image_files → 删除未被引用的

### 7.2 v5.0 扩展

v5.0 存储分两层：

**PostgreSQL/SQLite 存元数据**：
```sql
CREATE TABLE assets (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    type TEXT NOT NULL,  -- character/scene/prop/image/video/subtitles
    version INT NOT NULL DEFAULT 1,
    state TEXT NOT NULL DEFAULT 'draft',  -- draft/needs_user_review/approved/rejected/deprecated
    storage_key TEXT NOT NULL,  -- 文件路径
    bytes BIGINT,
    mime_type TEXT,
    width INT,
    height INT,
    prompt TEXT,
    model TEXT,
    cost_rmb DECIMAL(10,4),
    metadata JSON,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL
);
```

**文件系统存实际文件**（不是 localForage）：
```
project_root/
  assets/
    character/
      C01/
        v001.png
        v002.png
        v003.png
    scene/
      S01/
        v001.png
    ...
```

**v5.0 不学** infinite-canvas 的 `blob:` URL 方案——v5.0 后端服务图片（`GET /api/v1/assets/{id}/file`），前端用 `http://` URL 引用。

---

## 8. 画布渲染（infinite-canvas 的视口/缩放/小地图）

### 8.1 infinite-canvas 现状

- 拖动画布
- 滚轮缩放（`viewport.k`）
- 缩放滑杆
- 重置视图
- 小地图定位
- 三种背景（点阵/网格线/空白）
- 浅色/深色主题

### 8.2 v5.0 沿用 + 扩展

**沿用**（独立实现）：
- 拖动画布 + 滚轮缩放
- 小地图（项目大型时必备）
- 撤销/重做
- 框选/多选/全选

**v5.0 新增**：
- **门禁可视化**：节点状态分绿（pass）/黄（warn）/红（fail），画布上色块标记
- **Stage 进度条**：右上角 14 Stage 进度（Stage 0/0.5/1/2/3/4/5/6/7/8/9/10/11/12）
- **资产版本树**：character 节点右键 → 看 5 个版本（v001-v005）的缩略图
- **画布缩略导航**：点击小地图跳到对应 Stage

---

## 9. infinite-canvas 不适合 v5.0 的部分

| infinite-canvas 限制 | v5.0 改造 |
|---------------------|-----------|
| 浏览器本地存储（localForage）| **PostgreSQL + 文件系统**（支持团队协作） |
| 4 类节点太粗 | **11 类节点**（适配 SOP Stage） |
| 节点连线无端口语义 | **端口 + ConnectionType**（数据流/控制流/依赖） |
| 助手会话在画布项目内 | **v5.0 独立 chat_session 表**（可跨项目） |
| 4 道 X 规则只有 negative | **v5.0 加 R 必守规则的运行时检查**（编译时验证） |
| 无资产版本管理 | **v5.0 完整版本机**（draft/needs_user_review/approved/rejected/deprecated） |
| 无 SOP 编排 | **v5.0 14 Stage 编排**（工作流引擎） |
| Ant Design UI | **shadcn/ui**（更现代 + 独立） |

---

## 10. v5.0 前端技术栈独立决策

**借鉴 infinite-canvas**：
- Next.js 16 + React + TypeScript（必要）
- Tailwind CSS（必要）
- Zustand（状态管理）
- TanStack Query（数据获取）

**不抄 infinite-canvas**：
- Ant Design → **shadcn/ui**（独立设计，组件按需复制源码）
- localForage → **PostgreSQL + 文件系统**（后端服务）
- OpenAI 兼容直连 → **v5.0 双模式**（frontend_direct + backend_proxy）

**v5.0 完全独立设计**：
- 画布引擎（infinite-canvas 用了某个开源画布库，v5.0 自己选：**react-flow** 或 **自研 SVG 引擎**）
- 节点 UI 组件（11 类节点，每类独立设计）
- 撤销重做（自研 history stack + 持久化到后端）
- 助手对话（v5.0 独立 chat panel + 跨项目会话）

---

## 11. 端到端集成（v5.0 完整数据流）

```
用户操作                                  后端处理                              AI 平台
─────────────────────────────────────────────────────────────────────────
1. 打开画布                ───→ GET /api/v1/projects/{id}          ──→ 返回 CanvasProject JSON
                                                │
2. 创建 script 节点        ───→ POST /api/v1/nodes                 ──→ SQLite insert
                                                │
3. 关联 style_baseline     ───→ POST /api/v1/connections          ──→ SQLite insert
   节点 + script 节点             (data_flow)
                                                │
4. script 节点调 LLM 改写  ───→ POST /api/v1/nodes/{id}/llm-call  ──→ DashScope /v1/responses
                                                │                            (qwen3.7-max)
                                                │
5. 改写结果回流            ───→ PATCH /api/v1/nodes/{id}          ──→ SQLite update
                                                │
6. 创建 character 节点     ───→ POST /api/v1/nodes                 ──→ SQLite insert
   关联 script (prompt)
                                                │
7. character 节点生图      ───→ POST /api/v1/nodes/{id}/generate  ──→ DashScope /v1/images/generations
                                                                 ──→ (qwen-image-plus)
                                                │
8. 异步等待 + 流式更新     ───→ SSE /api/v1/nodes/{id}/events     ──→ 浏览器接收进度
                                                                 ──→ （状态：queued/processing/done/failed）
                                                │
9. 图片写文件 + 记录入库   ───→ POST /api/v1/assets                ──→ 写文件 + SQLite insert
                                                │
10. 创建 batch 根 + 子图   ───→ POST /api/v1/nodes/batch           ──→ 1 根 + N 子图节点
                                                                 ──→ 触发 12 张并行生图
                                                │
11. 用户选中 1 张主图      ───→ PATCH /api/v1/batch_groups/{id}   ──→ SQLite update primary_image_id
                                                │
12. 撤销删除某节点         ───→ POST /api/v1/history/undo         ──→ 取最近 Action apply Before
                                                                 ──→ 写反向 Action
```

**关键设计**：
- **后端是单一事实源**（画布状态完全在 PostgreSQL/SQLite）
- **AI 调用走 Go HTTP 客户端**（不直连浏览器）
- **异步任务用 SSE 流式推状态**（不轮询）
- **撤销重做是后端操作**（不是前端 Zustand）

---

## 12. 阶段 0/1 交付物清单

✅ **toonflow_extracted.md**（9.8KB，已交付）
✅ **infinite_canvas_arch.md**（本文件，~12KB）
⏳ **tapcanvas_concept.md**（明天写，~5KB）

⏳ **ARCHITECTURE.md**（v5.0 整体架构，今天写完）
