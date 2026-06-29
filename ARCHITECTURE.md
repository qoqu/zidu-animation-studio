# zidu-animation-studio v5.0 架构

> **一站式漫剧工具**：画布工作台 + 项目化资产 + 提示词工程 + 工作流引擎
> 后端：Go 1.22+ | 前端：Next.js 16 + React 19 + TypeScript 5.6+
> 存储：PostgreSQL 16 / SQLite (开发模式) + 文件系统
> 目标：3 周出 MVP，6 周出 v5.0.0 正式版

---

## 0. 三个项目的研究结论

| 项目 | 给 v5.0 的最大价值 | 不抄的边界 |
|------|-------------------|-----------|
| **Toonflow-app** | 11 套美术基底 × 7 资产类型 = 77 套结构化 prompt 模板；二维矩阵概念；8 维空间规范；4 道防线 | Markdown 文件结构、R/X 编号习惯、具体 prompt 措辞 |
| **infinite-canvas** | 画布节点 + 连线 + 撤销重做 + 批量生成根/子模式；OpenAI 兼容 API 接入点；4 类节点 metadata 模式 | 浏览器本地存储、Ant Design、4 类节点太粗 |
| **TapCanvas** | 项目化资产 + 多模型调度的"一条生产链"思路 | 商业版具体实现（仅借鉴概念） |

详细提取见 `docs/references/` 三份文档。

---

## 1. 系统全景图

```
┌────────────────────────────────────────────────────────────────────┐
│                          Next.js 前端 (web/)                       │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐     │
│  │  画布工作台   │  │  资产面板    │  │  助手对话（可关闭）   │     │
│  │ (Canvas)     │  │ (Assets)     │  │  (Assistant Chat)    │     │
│  └──────────────┘  └──────────────┘  └──────────────────────┘     │
│         │                  │                    │                  │
│         └──────────────────┼────────────────────┘                  │
│                            │                                       │
│              Zustand 状态 + TanStack Query 数据                   │
│                            │                                       │
│              fetch /api/v1/*  →  SSE EventSource                  │
└────────────────────────────┼───────────────────────────────────────┘
                             │ HTTP / SSE
┌────────────────────────────┼───────────────────────────────────────┐
│                            ▼                                       │
│                     Go 后端 (backend/)                              │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────────────┐     │
│  │ HTTP 路由     │  │ 工作流引擎   │  │  Provider 抽象层     │     │
│  │ (chi router) │  │ (14 Stage)   │  │  (image/video/llm/   │     │
│  │              │  │              │  │   audio)             │     │
│  └──────────────┘  └──────────────┘  └──────────────────────┘     │
│         │                  │                    │                  │
│         └──────────────────┼────────────────────┘                  │
│                            │                                       │
│              ┌─────────────┴─────────────┐                         │
│              ▼                           ▼                         │
│  ┌──────────────────────┐  ┌──────────────────────────────┐        │
│  │ 资产 + 2D 矩阵        │  │  持久化层                     │        │
│  │ (Asset/AssetMatrix)  │  │  (SQLite/PostgreSQL)         │        │
│  └──────────────────────┘  └──────────────────────────────┘        │
│                            │                                       │
│              文件系统: <project_root>/assets/<type>/<id>/v*.png   │
└────────────────────────────────────────────────────────────────────┘
                             │
                             │ HTTPS
                             ▼
┌────────────────────────────────────────────────────────────────────┐
│                    AI 平台 (DashScope / OpenAI / 火山方舟)         │
│  - 文生图:    POST /v1/images/generations                          │
│  - 图生图:    POST /v1/images/edits                                │
│  - 文本问答:  POST /v1/responses                                   │
│  - 视频生成:  POST /api/v1/services/aigc/video-generation/...      │
│  - 模型列表:  GET  /v1/models                                      │
└────────────────────────────────────────────────────────────────────┘
```

---

## 2. 后端目录结构

```
backend/
├── go.mod
├── go.sum
├── cmd/
│   └── server/
│       └── main.go                  # 启动入口
├── internal/
│   ├── api/                         # HTTP 路由 + handler
│   │   ├── router.go                # chi 路由注册
│   │   ├── project_handler.go       # 项目 CRUD
│   │   ├── node_handler.go          # 节点 CRUD + 连线
│   │   ├── asset_handler.go         # 资产 CRUD + 文件下载
│   │   ├── workflow_handler.go      # 工作流执行
│   │   └── assistant_handler.go     # 助手对话
│   ├── workflow/                    # 14 Stage 编排引擎
│   │   ├── stage.go                 # Stage 接口定义
│   │   ├── stage_0_script.go        # Stage 0 剧本
│   │   ├── stage_0_5_episode.go     # Stage 0.5 集级大纲
│   │   ├── stage_1_init.go          # Stage 1 项目初始化
│   │   ├── stage_2_assets.go        # Stage 2 资产清单
│   │   ├── stage_3_keyvisuals.go    # Stage 3 母图
│   │   ├── stage_4_storyboard.go    # Stage 4 故事板
│   │   ├── stage_5_shots.go         # Stage 5 镜头图
│   │   ├── stage_6_videos.go        # Stage 6 镜头视频
│   │   ├── stage_7_qa.go            # Stage 7 QA
│   │   ├── stage_8_subtitles.go     # Stage 8 字幕
│   │   ├── stage_9_concat.go        # Stage 9 拼接
│   │   ├── stage_10_render.go       # Stage 10 字幕烧入
│   │   ├── stage_11_final.go        # Stage 11 终稿
│   │   ├── stage_12_review.go       # Stage 12 数据复盘
│   │   └── gate.go                  # 门禁检查
│   ├── artmatrix/                   # 美术基底矩阵（Toonflow 借鉴）
│   │   ├── matrix.go                # 二维矩阵加载
│   │   ├── compile.go               # prompt 编译
│   │   ├── rule.go                  # R/X 规则检查
│   │   └── data/
│   │       └── art_skills_matrix.json   # 11 套 × 7 资产
│   ├── assets/                      # 资产 + 2D 矩阵 + 状态机
│   │   ├── asset.go                 # Asset struct
│   │   ├── store.go                 # 资产 CRUD
│   │   ├── statemachine.go          # draft/needs_user_review/approved/...
│   │   ├── version.go               # 版本管理
│   │   └── lock.go                  # 跨集继承锁
│   ├── providers/                   # AI Provider 抽象
│   │   ├── provider.go              # Provider 接口
│   │   ├── registry.go              # 注册中心
│   │   ├── image/
│   │   │   ├── image.go             # 文生图
│   │   │   └── i2i.go               # 图生图
│   │   ├── video/
│   │   │   └── video.go             # 视频生成
│   │   ├── llm/
│   │   │   └── llm.go               # 文本问答
│   │   └── audio/
│   │       └── audio.go             # 音频生成
│   ├── history/                     # 撤销重做
│   │   ├── action.go                # Action struct
│   │   └── stack.go                 # 撤销重做栈
│   ├── project/                     # 项目
│   │   ├── project.go               # Project struct
│   │   └── store.go                 # 项目 CRUD
│   ├── chat/                        # 助手对话
│   │   ├── session.go
│   │   └── message.go
│   ├── storage/                     # 持久化层
│   │   ├── sqlite.go                # SQLite (开发模式)
│   │   ├── postgres.go              # PostgreSQL (生产模式)
│   │   ├── migrate.go               # schema 迁移
│   │   └── filesystem.go            # 文件系统（资产文件）
│   └── config/
│       └── config.go                # 配置加载
├── data/
│   └── art_skills_matrix.json       # 美术基底矩阵
├── migrations/
│   └── 001_initial.sql              # schema
└── README.md
```

**Go 包数预估**：~25 个包，~6000-8000 行代码（v5.0 MVP）。

---

## 3. 前端目录结构

```
frontend/
├── package.json
├── tsconfig.json
├── next.config.mjs
├── tailwind.config.ts
├── components.json                  # shadcn/ui 配置
├── app/                            # Next.js App Router
│   ├── layout.tsx                  # 根 layout
│   ├── page.tsx                    # 项目列表
│   ├── projects/
│   │   └── [id]/
│   │       └── page.tsx            # 画布工作台
│   ├── assets/
│   │   └── page.tsx                # 全局资产库
│   └── settings/
│       └── page.tsx                # Provider 配置
├── components/                     # 独立设计（不抄 infinite-canvas）
│   ├── ui/                         # shadcn/ui 组件
│   ├── canvas/
│   │   ├── Canvas.tsx              # 画布容器
│   │   ├── NodeRenderer.tsx        # 节点渲染器（11 类）
│   │   ├── ConnectionLayer.tsx     # 连线层
│   │   ├── Viewport.tsx            # 缩放/拖动
│   │   ├── MiniMap.tsx             # 小地图
│   │   ├── Toolbar.tsx             # 顶部工具栏
│   │   └── Background.tsx          # 背景（点阵/网格）
│   ├── nodes/                      # 11 类节点独立组件
│   │   ├── ScriptNode.tsx
│   │   ├── EpisodePlanNode.tsx
│   │   ├── StyleBaselineNode.tsx
│   │   ├── CharacterNode.tsx
│   │   ├── SceneNode.tsx
│   │   ├── PropNode.tsx
│   │   ├── StoryboardNode.tsx
│   │   ├── ImageNode.tsx
│   │   ├── VideoNode.tsx
│   │   ├── SubtitlesNode.tsx
│   │   └── ConcatenateNode.tsx
│   ├── assets/                     # 资产面板
│   │   ├── AssetPanel.tsx
│   │   └── VersionHistory.tsx
│   ├── assistant/                  # 助手对话
│   │   ├── ChatPanel.tsx
│   │   └── MessageList.tsx
│   └── shared/                     # 通用组件
│       ├── StatusBadge.tsx         # 门禁状态
│       ├── StageProgress.tsx       # 14 Stage 进度条
│       └── ImageUpload.tsx
├── lib/                            # 工具库
│   ├── api.ts                      # fetch 封装
│   ├── sse.ts                      # EventSource 封装
│   ├── store.ts                    # Zustand store
│   ├── types.ts                    # TypeScript types
│   └── hooks/
│       ├── useCanvas.ts
│       ├── useNodes.ts
│       └── useWorkflow.ts
├── styles/
│   └── globals.css                 # Tailwind base
└── public/
```

**前端包数预估**：~50 个组件，~3500-5000 行代码（v5.0 MVP）。

---

## 4. 核心数据模型（Go struct + JSON tag）

### 4.1 Project

```go
type Project struct {
    ID            string    `json:"id"`
    Title         string    `json:"title"`
    Description   string    `json:"description,omitempty"`
    SourceType    string    `json:"source_type"`           // "novel" | "original"
    SourceRef     string    `json:"source_ref,omitempty"`  // 小说文件路径 / ""
    StyleBaselineID string  `json:"style_baseline_id"`     // 默认美术基底
    RootDir       string    `json:"root_dir"`               // 项目目录（绝对路径）
    CreatedAt     time.Time `json:"created_at"`
    UpdatedAt     time.Time `json:"updated_at"`
}
```

### 4.2 Node（11 类通用）

```go
type NodeType string

const (
    NodeScript         NodeType = "script"
    NodeEpisodePlan    NodeType = "episode_plan"
    NodeStyleBaseline  NodeType = "style_baseline"
    NodeCharacter      NodeType = "character"
    NodeScene          NodeType = "scene"
    NodeProp           NodeType = "prop"
    NodeStoryboard     NodeType = "storyboard"
    NodeImage          NodeType = "image"
    NodeVideo          NodeType = "video"
    NodeSubtitles      NodeType = "subtitles"
    NodeConcatenate    NodeType = "concatenate"
)

type Node struct {
    ID        string                 `json:"id"`
    ProjectID string                 `json:"project_id"`
    Type      NodeType               `json:"type"`
    Title     string                 `json:"title"`
    Position  Position               `json:"position"`
    Size      Size                   `json:"size"`
    Metadata  map[string]interface{} `json:"metadata"`  // 业务字段
    CreatedAt time.Time              `json:"created_at"`
    UpdatedAt time.Time              `json:"updated_at"`
}

type Position struct {
    X float64 `json:"x"`
    Y float64 `json:"y"`
}

type Size struct {
    Width  float64 `json:"width"`
    Height float64 `json:"height"`
}
```

### 4.3 Connection（端口 + 类型）

```go
type ConnectionType string

const (
    ConnectionDataFlow   ConnectionType = "data_flow"     // 数据流
    ConnectionControlFlow ConnectionType = "control_flow"  // 控制流
    ConnectionDependency ConnectionType = "dependency"     // 依赖
)

type Connection struct {
    ID            string         `json:"id"`
    ProjectID     string         `json:"project_id"`
    FromNodeID    string         `json:"from_node_id"`
    FromPort      string         `json:"from_port"`     // e.g. "image", "text", "metadata.style_baseline"
    ToNodeID      string         `json:"to_node_id"`
    ToPort        string         `json:"to_port"`
    ConnectionType ConnectionType `json:"connection_type"`
    CreatedAt     time.Time      `json:"created_at"`
}
```

### 4.4 Asset（资产 + 状态机 + 版本）

```go
type AssetType string

const (
    AssetCharacter  AssetType = "character"
    AssetScene      AssetType = "scene"
    AssetProp       AssetType = "prop"
    AssetStoryboard AssetType = "storyboard"
    AssetImage      AssetType = "image"
    AssetVideo      AssetType = "video"
    AssetSubtitles  AssetType = "subtitles"
)

type AssetState string

const (
    StateDraft            AssetState = "draft"             // 刚生成，待用户审
    StateNeedsUserReview  AssetState = "needs_user_review" // 已自动 QA，等用户拍板
    StateApproved         AssetState = "approved"          // 用户批准
    StateRejected         AssetState = "rejected"          // 用户拒绝
    StateDeprecated       AssetState = "deprecated"        // 已被新版本替代
)

type Asset struct {
    ID          string                 `json:"id"`
    ProjectID   string                 `json:"project_id"`
    NodeID      string                 `json:"node_id"`       // 关联节点
    Type        AssetType              `json:"type"`
    AssetID     string                 `json:"asset_id"`      // 资产编号 e.g. C01, S01, P01
    Version     int                    `json:"version"`
    State       AssetState             `json:"state"`
    StorageKey  string                 `json:"storage_key"`   // 文件路径
    Bytes       int64                  `json:"bytes,omitempty"`
    MimeType    string                 `json:"mime_type,omitempty"`
    Width       int                    `json:"width,omitempty"`
    Height      int                    `json:"height,omitempty"`
    Prompt      string                 `json:"prompt,omitempty"`
    Model       string                 `json:"model,omitempty"`
    CostRMB     float64                `json:"cost_rmb,omitempty"`
    Metadata    map[string]interface{} `json:"metadata,omitempty"`
    CreatedAt   time.Time              `json:"created_at"`
    UpdatedAt   time.Time              `json:"updated_at"`
}
```

### 4.5 HistoryAction（撤销重做）

```go
type ActionType string

const (
    ActionCreateNode      ActionType = "create_node"
    ActionUpdateNode      ActionType = "update_node"
    ActionDeleteNode      ActionType = "delete_node"
    ActionCreateConnection ActionType = "create_connection"
    ActionDeleteConnection ActionType = "delete_connection"
    ActionUpdateAsset     ActionType = "update_asset"
    ActionUpdateState     ActionType = "update_state"
)

type HistoryAction struct {
    ID         string                 `json:"id"`
    ProjectID  string                 `json:"project_id"`
    ActionType ActionType             `json:"action_type"`
    TargetID   string                 `json:"target_id"`
    Before     map[string]interface{} `json:"before"`
    After      map[string]interface{} `json:"after"`
    Timestamp  time.Time              `json:"timestamp"`
    UserID     string                 `json:"user_id"`
}
```

---

## 5. 美术基底矩阵（核心差异化）

### 5.1 JSON 结构

```json
{
  "matrix_version": "5.0.0",
  "baselines": {
    "3d_chinese_traditional": {
      "id": "3d_chinese_traditional",
      "display_name": "3D 国风传统",
      "category": "3D",
      "subcategory": "国风",
      "color_palette": {
        "primary": ["#8B4513", "#A0522D", "#D2691E"],
        "accent": ["#FFD700", "#DC143C", "#191970"]
      },
      "mood_keywords": ["古典", "典雅", "温婉", "侠骨"],
      "render_specs": {
        "engine": "PBR",
        "lighting": "体积光 + 环境光遮蔽",
        "post_processing": ["景深虚化", "色散微痕", "暗角"]
      }
    },
    ...
  },
  "asset_types": ["character", "character_derivative", "prop", "prop_derivative", "scene", "scene_derivative", "storyboard_video"],
  "prompts": {
    "3d_chinese_traditional::character": {
      "principles": ["...", "..."],
      "constraints": {
        "facial": [...],
        "skin": {"male": [...], "female": [...]},
        ...
      },
      "view_definitions": [
        {"position": "左一", "name": "人像特写", "angle": "正面平视", "frame": "头顶至锁骨", "requirement": "...", "prompt_fragment": "..."},
        ...
      ],
      "template": "{性别}角色四视图设定图，3D渲染风格，...",
      "rules": {
        "required": [{"id": "R1", "rule": "必须为「素颜状态」", "check_prompt_fragment": "素颜"}],
        "forbidden": [{"id": "X1", "rule": "基础服装以外的任何服装/配饰/妆容", "check_prompt_fragment": "no jewelry, no makeup"}]
      }
    },
    ...
  }
}
```

### 5.2 11 套基底（v5.0 完整覆盖）

| 编号 | ID | 名称 |
|------|-----|------|
| B1 | `2d_90s_japanese_anime` | 2D / 90年代日系动漫 |
| B2 | `2d_chinese_guofeng` | 2D / 国风 |
| B3 | `2d_flat_design` | 2D / 扁平设计 |
| B4 | `2d_mature_urban_romance` | 2D / 都市言情 |
| B5 | `3d_anime_render` | 3D / 动漫渲染 |
| B6 | `3d_chinese_traditional` | 3D / 国风传统 |
| B7 | `3d_clay_stopmotion` | 3D / 黏土定格 |
| B8 | `3d_guofeng_cyber` | 3D / 国风赛博 |
| B9 | `realpeople_ancient_chinese` | 真人 / 古装 |
| B10 | `realpeople_modern_city` | 真人 / 都市 |
| B11 | `realpeople_urban_modern` | 真人 / 现代都市 |

**矩阵规模**：11 套 × 7 资产类型 = **77 个独立 prompt 模板**。**所有模板由 v5.0 独立撰写**，**严禁复制 Toonflow 措辞**。

### 5.3 编译流程

```
输入: (baseline_id="3d_chinese_traditional", asset_type="character", params={性别:"女", 角色描述:"沈婉清，温柔..."})

Step 1: 加载 art_skills_matrix.json
Step 2: 查 prompts["3d_chinese_traditional::character"]
Step 3: 检查 rules.required（每条 check_prompt_fragment 必须出现在最终 prompt）
        → 缺哪条返回 422 + 错误信息
Step 4: 编译 view_definitions → 拼成 4 视图 prompt 段
Step 5: 替换 template 的 {占位符} → 拼成主 prompt
Step 6: 注入 rules.forbidden → 拼成 negative prompt
Step 7: 合并 → 完整 prompt 返回

输出: {
  "prompt": "女角色四视图设定图，3D渲染风格，...（完整 prompt 约 200-500 字）",
  "negative": "no jewelry, no makeup, ...",
  "view_count": 4,
  "rule_check": { "required_pass": ["R1", "R2", "R3", ...], "forbidden_injected": ["X1", "X2", ...] }
}
```

---

## 6. 14 Stage 工作流引擎

### 6.1 Stage 接口

```go
type Stage interface {
    ID() string                                                                  // e.g. "stage_0"
    DisplayName() string                                                         // e.g. "小说→剧本"
    Description() string
    Execute(ctx context.Context, input StageInput) (StageOutput, error)
    Gate(input StageInput, output StageOutput) (GateResult, error)                // 门禁
    EstimateCost(input StageInput) (float64, error)                              // 预估成本 (RMB)
    EstimatedDuration(input StageInput) (time.Duration, error)
}

type StageInput struct {
    ProjectID string
    Params    map[string]interface{}
    Upstream  map[string]interface{}  // 上游 Stage 输出
}

type StageOutput struct {
    Success bool
    Data    map[string]interface{}
    Artifacts []Artifact  // 产生的文件
}

type GateResult struct {
    Pass    bool
    Score   float64  // 0-100
    Details []GateCheck
}

type Artifact struct {
    Type AssetType
    ID   string
    Path string
}
```

### 6.2 14 Stage 清单（v4.0.x 平移）

| Stage | 名称 | 入口 | 主要产物 | 关键门禁 |
|-------|------|------|----------|----------|
| Stage 0 | 小说→剧本 | `script` 节点 | 剧本段落（无集数上限，metadata.episode 填编号） | 字数 / 视觉化密度 / 爽点密度 / 钩子密度 |
| Stage 0.5 | 集级大纲 | `episode_plan` 节点 | 每集 beat 骨架 | 独白比例 / 台词数 / 独角戏率 |
| Stage 1 | 项目初始化 | `project` 元数据 | project_spec.json | 预算 / 模型 / 评估 / 风险 |
| Stage 2 | 资产清单 | `style_baseline` 节点 | asset_manifest.json | 资产数 / 分类 / 状态机初始 |
| Stage 3a | 角色母图 | `character` 节点 | C01-C0N 母图 | 4 视图一致性 / 禁人/禁物 |
| Stage 3b | 场景母图 | `scene` 节点 | S01-S0N 母图 | 8 维空间规范 / 禁人 / 清洁度 |
| Stage 3c | 道具母图 | `prop` 节点 | P01-P0N 母图 | 4 宫格 / 禁人 / 禁手 / 纯道具 |
| Stage 4 | 逐镜故事板 | `storyboard` 节点 | 分镜面板（每集数量 metadata.panels 决定，无系统上限） | beat 标签 / 空镜率 |
| Stage 5 | 镜头图 | `image` 节点 | 30s 短剧 = 222 镜 | 视觉化 / 视觉一致性 |
| Stage 6 | 镜头视频 | `video` 节点 | 30s 短剧 = 222 段视频 | 时长对齐 / i2i 一致性 |
| Stage 7 | QA | 自动 | QA 报告 | 视觉一致性 / 音频同步 |
| Stage 8 | 字幕 | `subtitles` 节点 | srt 文件 | 字幕长度 / 时间轴 |
| Stage 9 | 拼接 | `concatenate` 节点 | master_30s.mp4 | 时长对齐 / 转场 |
| Stage 10 | 字幕烧入 | 自动 | 终稿 mp4 | 字幕位置 / 字体 |
| Stage 11 | 终稿 | 自动 | final.mp4 + 封面 | 整体 QA |
| Stage 12 | 数据复盘 | 自动 | 复盘报告 | 市场反馈回照 Stage 0 |

### 6.3 工作流执行模型

**两种执行模式**：

**A. 全自动模式**（用户一次性跑全链）：
```bash
POST /api/v1/projects/{id}/workflow/run
Body: { "from_stage": "stage_0", "to_stage": "stage_12" }
→ 后台异步执行 + SSE 推状态
```

**B. 节点驱动模式**（用户从画布触发）：
```
用户在画布双击 character 节点 → 弹窗显示 "立即生成"
→ 点确认 → POST /api/v1/nodes/{id}/generate
→ 异步执行该节点对应的 Stage
→ SSE 推进度 → 完成后自动更新节点 metadata
```

**画布与工作流关系**：
- **画布是 UI**（用户看节点/拖拽/连线的视图）
- **工作流是后端**（节点对应哪个 Stage 的执行）
- **每个节点 = 一个 Stage 实例**（不一定 1:1，但默认是）

---

## 7. Provider 抽象层

### 7.1 接口

```go
type Provider interface {
    Name() string
    Type() ProviderType  // image / video / llm / audio
    Capabilities() []Capability  // text2image / i2i / t2v / i2v / chat
    HealthCheck(ctx context.Context) error
    Close() error
}

// 通用请求/响应
type GenerationRequest struct {
    Model       string
    Prompt      string
    Negative    string
    Size        string
    Count       int
    ReferenceImages []string  // URLs or paths
    Extra       map[string]interface{}
}

type GenerationResponse struct {
    Outputs    []Output  // 图片 URL / 视频 URL / 文本
    CostRMB    float64
    DurationMs int64
    RawMeta    map[string]interface{}
}

type Output struct {
    URL       string
    Bytes     int64
    MimeType  string
    Width     int
    Height    int
    DurationSec int  // 视频
}
```

### 7.2 实现

**每个能力 = 一个 Provider**：
- `dashscope_image.go`（qwen-image-plus / qwen-image-max / qwen-image-2.0 等）
- `dashscope_video.go`（wan2.5-i2v-preview / wan2.2-i2v-flash 等）
- `dashscope_llm.go`（qwen3.7-max / qwen3.6-flash 等）
- `dashscope_audio.go`（CosyVoice 等）
- `openai_image.go`（GPT Image 1 / DALL-E 3）
- `volces_seedance.go`（Seedance 2.0）

**Provider Registry**：
```go
var registry = map[string]Provider{
    "dashscope:qwen-image-plus":     NewDashScopeImage("qwen-image-plus"),
    "dashscope:qwen-image-max":      NewDashScopeImage("qwen-image-max"),
    "dashscope:wan2.5-i2v-preview":  NewDashScopeVideo("wan2.5-i2v-preview"),
    "dashscope:qwen3.7-max":        NewDashScopeLLM("qwen3.7-max"),
    "openai:dall-e-3":               NewOpenAIImage("dall-e-3"),
    "volces:doubao-seedance-2.0":   NewVolcesSeedance(),
}
```

### 7.3 调用流程

```go
// 工作流 Stage 调用
func (s *Stage3a) Execute(ctx context.Context, input StageInput) (StageOutput, error) {
    // 1. 加载美术基底
    baseline, _ := artmatrix.LoadBaseline("3d_chinese_traditional")
    
    // 2. 编译 prompt
    compiled, _ := artmatrix.CompilePrompt(artmatrix.CompileInput{
        BaselineID: "3d_chinese_traditional",
        AssetType:  "character",
        Params: map[string]interface{}{
            "性别": "女",
            "角色描述": "沈婉清，温柔...",
        },
    })
    
    // 3. 调用 Provider
    provider, _ := registry.Get("dashscope:qwen-image-plus")
    resp, _ := provider.Generate(ctx, GenerationRequest{
        Model: "qwen-image-plus",
        Prompt: compiled.Prompt,
        Negative: compiled.Negative,
        Size: "1280x720",
        Count: 4,  // 4 视图
    })
    
    // 4. 写文件 + 入库
    for i, output := range resp.Outputs {
        storageKey := fmt.Sprintf("assets/character/C01/v%03d.png", i+1)
        storage.WriteFile(storageKey, output.URL)
        assets.Create(Asset{
            ID:         fmt.Sprintf("C01_v%03d", i+1),
            ProjectID:  input.ProjectID,
            Type:       AssetCharacter,
            AssetID:    "C01",
            Version:    i + 1,
            State:      StateDraft,
            StorageKey: storageKey,
            Prompt:     compiled.Prompt,
            Model:      "qwen-image-plus",
            CostRMB:    resp.CostRMB / float64(len(resp.Outputs)),
        })
    }
    
    return StageOutput{Success: true, Data: ...}, nil
}
```

---

## 8. HTTP API 设计（核心端点）

> v5 路由是平 mount,全部在 `/api/v1/*` 下,不在 `/projects/{id}/*` 嵌套。

### 8.1 Project

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/v1/projects` | 项目列表 |
| POST | `/api/v1/projects` | 创建项目 |
| GET | `/api/v1/projects/{id}` | 项目详情 |
| PATCH | `/api/v1/projects/{id}` | 更新项目 |
| DELETE | `/api/v1/projects/{id}` | 删除项目 |

### 8.2 Node

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/v1/nodes?project_id={pid}` | 节点列表 |
| POST | `/api/v1/nodes` | 创建节点 |
| GET | `/api/v1/nodes/{id}` | 节点详情 |
| PATCH | `/api/v1/nodes/{id}` | 更新节点 |
| DELETE | `/api/v1/nodes/{id}` | 删除节点 |
| POST | `/api/v1/nodes/{id}/generate` | 触发 AI 生成（P0-AI-1） |
| GET | `/api/v1/tasks/{id}` | 任务状态 |
| GET | `/api/v1/tasks/{id}/events` (SSE) | 任务事件流（P0-AI-4） |

### 8.3 Connection

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/v1/connections?project_id={pid}` | 连线列表 |
| POST | `/api/v1/connections` | 创建连线 |
| PATCH | `/api/v1/connections/{id}` | 更新连线 |
| DELETE | `/api/v1/connections/{id}` | 删除连线 |

### 8.4 Asset

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/v1/assets?project_id={pid}` | 资产列表 |
| POST | `/api/v1/assets` | 创建资产 |
| GET | `/api/v1/assets/{id}` | 资产详情 |
| PATCH | `/api/v1/assets/{id}` | 更新资产（含状态机） |
| GET | `/api/v1/assets/{id}/file` | 下载资产文件 |
| POST | `/api/v1/assets/{id}/regenerate` | 重新生成（v+1） |

> 注: `/approve` `/reject` 端点 v5 暂未独立,通过 `PATCH /assets/{id}` 传 `state` 字段实现。

### 8.5 Workflow (B1 / B1.1 落地)

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/v1/workflow/stages` | 列出已注册 stage（4 个: stage_0/0.5/1/2） |
| GET | `/api/v1/workflow/projects/{id}/state` | 项目 workflow 状态 |
| POST | `/api/v1/workflow/projects/{id}/stages/{sid}` | 跑单个 stage，body `{"params": {...}}` |
| GET | `/api/v1/workflow/runs/{rid}` | 查 run 详情（含 output_json / gate_json） |

> 4 stage 串联: Stage 0 (切章+钩子+climax, LLM) → Stage 0.5 (分集+情绪曲线, LLM) → Stage 1 (project_spec) → Stage 2 (资产清单, LLM)。B2 后续 stage 3a-12 待补。

### 8.6 Assistant（v5.1 待实现）

> v5 暂未实现 Assistant / Chat 模块。预计 v5.1 加。

### 8.7 History（撤销重做）

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/v1/projects/{id}/history` | 撤销栈 |
| POST | `/api/v1/projects/{id}/history/undo` | 撤销 |
| POST | `/api/v1/projects/{id}/history/redo` | 重做 |

> C5 undo/redo 仅覆盖 node mutation。connection/asset 状态变更不在历史栈,留 v5.1。

### 8.8 Provider 列表（P0-AI-5）

| 方法 | 路径 | 用途 |
|------|------|------|
| GET | `/api/v1/providers` | 已注册 provider 列表（含 type/vendor/model/cost_rmb/cost_unit） |

返回示例:

```json
{
  "providers": [
    {"key": "image:dashscope:qwen-image-plus", "type": "image", "vendor": "dashscope", "model": "qwen-image-plus", "cost_rmb": 0.20, "cost_unit": "per_image"},
    {"key": "video:dashscope:wan2.2-i2v-flash", "type": "video", "vendor": "dashscope", "model": "wan2.2-i2v-flash", "cost_rmb": 0.70, "cost_unit": "per_5s_video"},
    {"key": "llm:dashscope:qwen3.7-plus", "type": "llm", "vendor": "dashscope", "model": "qwen3.7-plus", "cost_rmb": 0.002, "cost_unit": "per_1k_input"}
  ]
}
```

前端 NodeActions 用此列表填充模型下拉,按 vendor 分组 + optgroup 渲染。

### 8.9 AI 一键生成 + 远程挂载（P0-AI-1 + P1-UX-6）

完整链路:

1. `POST /api/v1/nodes/{id}/generate` body `{"model_key": "image:dashscope:qwen-image-plus", "prompt": "...", "reference_mode": "auto"}`
2. handler 启动 goroutine 调 `provider.Generate()`
3. provider 返 `GenerationResponse` (含 `Outputs[0].URL` 远端 URL)
4. handler 调 `AssetMounter.Mount(ctx, projectID, nodeID, remoteURL, assetTypeHint, prompt, modelKey, costRMB)`
5. mounter 判断 URL scheme:
   - `data:` URI → `base64.StdEncoding.DecodeString` 写到本地
   - `http(s)://` → `http.Client.Get` 写到本地
6. mounter 创 `Asset` row + `StorageKey` = `{storageDir}/{project_id}/{node_id}/image_YYYYMMDD_HHMMSS_HASH.ext`
7. handler 把远端 URL 替换为本地 `/storage/{storage_key}`,写回 task
8. 前端 TaskPanel 通过 SSE 收 `task.output_url` 变更,内嵌预览

**失败降级**: mount 失败 → task.Error 写警告,state 仍 succeeded,远端 URL 保留。

### 8.10 任务面板 SSE 协议（P0-AI-4）

- 端点: `GET /api/v1/tasks/{id}/events`
- 响应: `text/event-stream`
- 事件类型:
  - `state` — task 状态变更 (pending / running / succeeded / failed)
  - `progress` — 进度 0-100
  - `output` — 远端 / 本地 URL 更新
  - `cost` — 实时成本

broker (`backend/internal/api/broker.go`) 是 in-process pub/sub,所有 SSE 客户端订阅同一个 task channel。

前端 TaskPanel 用 `EventSource` 订阅,断线自动重连 (浏览器默认行为)。

### 8.11 节点级自定义 API（P1-UX-API + P1-UX-API-backend）

每个节点可以独立配置 API 连接参数,不走内置 registry,而是动态构造 custom HTTP provider。

**前端**:
- `frontend/src/lib/presets.ts` (24KB, 47 个预设) — 从小狐狸 app.js `AI_PRESETS` 完整搬运,按 vendor 分组(火山豆包直连 7 / Agnes 3 / AI X平台 35 / 自定义 2)
- `NodeActions.tsx` "API 设置"折叠区: 预设选择下拉 + API URL + API Key + Model ID + 画质/比例下拉 + extraJson textarea
- 选预设自动填默认值,可覆盖任意字段;生成时通过 `GenerateRequest.params` 字段传后端

**后端**:
- `backend/internal/provider/custom_http.go` (460 行) — `CustomHTTPConfig` struct + `customHTTPProvider` 实现 Provider interface
- `generate_handler.go` `runGenerate` 检测 `params.api_preset`,有则构造 `CustomHTTPConfig` 走 custom provider,无则 fallback 内置 registry
- **不注册到 registry**: 每次请求动态构造,因为每个节点配不同 URL/Key/Model

**5 种 requestMode**:

| Mode | 请求格式 | 响应解析 | 用途 |
|---|---|---|---|
| `image_generation` | POST `/v1/images/generations` (OpenAI 兼容) | `data[].url` 或 `data[].b64_json` | Seedream/GPT Image/DALL-E/Grok Image 等 |
| `agnes_image_generation` | 同上 + extra_body wrapper | 同上 | Agnes Image 2.0/2.1 Flash |
| `video_task` (volces) | POST `/api/v3/contents/generations/tasks` content 数组 + seedance_input_mode | submit 拿 task_id → poll GET `/tasks/{id}` 3s 间隔 | Seedance 1.5 Pro/2.0/2.0 Fast |
| `agnes_video_task` | POST `/v1/videos` content 数组 | submit 拿 task_id → poll GET `/{id}` | Agnes Video V2.0 |
| `ai666_video_task` | POST `/v1/videos` content + metadata | submit 拿 task_id → poll GET `/{id}` | Sora 2/Veo 3.1/Grok Video/Wan/Vidu/Kling 等 |

**异步视频 submit+poll**:
- POST 提交 → 提取 task_id (`id` / `task_id` / `data.id`)
- GET 轮询(3s 间隔,60 次=3min 超时)
- status=succeeded → 提取 video_url (`video_url` / `output_url` / `url` / `download_url`)
- status=failed → 返回错误

**extraJson merge**: 用户在 textarea 里写的 JSON 被 parse 后 merge 进请求体,可覆盖任意字段(如 `watermark` / `duration` / `response_format` 等)

**参考图自动注入**: `refAssets` 解析为本地 `/storage/` URL 后,作为 content 数组的 `image_url` 项传入,支持 i2i/i2v

---

## 9. 存储 Schema（SQLite / PostgreSQL 通用）

```sql
-- 项目
CREATE TABLE projects (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT,
    source_type TEXT NOT NULL,
    source_ref TEXT,
    style_baseline_id TEXT NOT NULL,
    root_dir TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL
);

-- 节点
CREATE TABLE nodes (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    type TEXT NOT NULL,
    title TEXT NOT NULL,
    position_x REAL NOT NULL,
    position_y REAL NOT NULL,
    width REAL NOT NULL DEFAULT 200,
    height REAL NOT NULL DEFAULT 100,
    metadata JSON NOT NULL DEFAULT '{}',
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE INDEX idx_nodes_project ON nodes(project_id);

-- 连线
CREATE TABLE connections (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    from_node_id TEXT NOT NULL,
    from_port TEXT NOT NULL DEFAULT 'output',
    to_node_id TEXT NOT NULL,
    to_port TEXT NOT NULL DEFAULT 'input',
    connection_type TEXT NOT NULL DEFAULT 'data_flow',
    created_at TIMESTAMP NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (from_node_id) REFERENCES nodes(id) ON DELETE CASCADE,
    FOREIGN KEY (to_node_id) REFERENCES nodes(id) ON DELETE CASCADE
);

-- 资产
CREATE TABLE assets (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    node_id TEXT,
    type TEXT NOT NULL,
    asset_id TEXT NOT NULL,
    version INT NOT NULL DEFAULT 1,
    state TEXT NOT NULL DEFAULT 'draft',
    storage_key TEXT NOT NULL,
    bytes BIGINT,
    mime_type TEXT,
    width INT,
    height INT,
    prompt TEXT,
    model TEXT,
    cost_rmb DECIMAL(10,4),
    metadata JSON NOT NULL DEFAULT '{}',
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
    FOREIGN KEY (node_id) REFERENCES nodes(id) ON DELETE SET NULL,
    UNIQUE (project_id, asset_id, version)
);
CREATE INDEX idx_assets_project ON assets(project_id);
CREATE INDEX idx_assets_state ON assets(state);

-- 撤销重做
CREATE TABLE history_actions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    action_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    before JSON NOT NULL,
    after JSON NOT NULL,
    timestamp TIMESTAMP NOT NULL,
    user_id TEXT,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);
CREATE INDEX idx_history_project ON history_actions(project_id, timestamp);

-- 助手会话
CREATE TABLE chat_sessions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    title TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL,
    updated_at TIMESTAMP NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE chat_messages (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    mode TEXT NOT NULL,
    text TEXT NOT NULL,
    is_loading BOOLEAN DEFAULT FALSE,
    references_data JSON,
    images JSON,
    created_at TIMESTAMP NOT NULL,
    FOREIGN KEY (session_id) REFERENCES chat_sessions(id) ON DELETE CASCADE
);

-- 工作流执行记录
CREATE TABLE workflow_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL,
    from_stage TEXT NOT NULL,
    to_stage TEXT NOT NULL,
    status TEXT NOT NULL,  -- queued/running/completed/failed
    started_at TIMESTAMP,
    completed_at TIMESTAMP,
    total_cost_rmb DECIMAL(10,4) DEFAULT 0,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);
```

---

## 10. v5.0 与 v4.0.x 关系

**v4.0.x 状态**：
- 14 Stage 编排（Python 脚本）
- Stage 0 铁律版 SOP
- 11 套美术基底（散在 6 文档）
- 25-77 张资产母图（已部分生成）
- 8 个项目（qingchun_fuhou_fuhou 等）

**v5.0 关系**：
- **不重写 v4.0.x 的 Python 脚本**——保留作为参考
- **不重写 v4.0.x 已生成的资产**——保留 + 导入
- **不重写 v4.0.x 的 SOP 文档**——转为 Go workflow 引擎的 Stage 配置

**v5.0 改造 v4.0.x 的部分**：
- ✅ Python 脚本 → Go 实现（保留 v4.0.33 治本 P01/S01 经验）
- ✅ 散落的 13 套基底 → 统一 art_skills_matrix.json
- ✅ Stage 0 11 条规则 → Go 规则引擎（可测试 + 可视化）
- ✅ 命令行 workflow → HTTP API + 画布前端

**v5.0 全新部分**：
- ✅ 画布工作台（11 类节点 + 端口连线 + 撤销重做）
- ✅ Provider 抽象层（4 类能力 × 多家厂商）
- ✅ 项目化资产管理（状态机 + 版本 + 跨集继承）
- ✅ 助手对话（独立 chat_session + 跨项目）
- ✅ 数据复盘 Stage 12（市场反馈回照 Stage 0）

---

## 11. MVP 路线（3 周）

### Week 1：后端核心（5 天）
- Day 1: 项目结构 + Go modules + chi 路由 + SQLite 初始化
- Day 2: Project CRUD + Node CRUD + Connection CRUD
- Day 3: Asset CRUD + 状态机 + 版本管理
- Day 4: ArtMatrix 加载 + 编译 + 规则检查（1 套基底 1 个资产类型 跑通）
- Day 5: Provider 接口 + DashScope image/llm 实现

### Week 2：后端完整 + 前端骨架（5 天）
- Day 1: 14 Stage 编排（实现 Stage 0/0.5/1/2 四个非 AI Stage）
- Day 2: 14 Stage 编排（实现 Stage 3a/b/c 三个 AI Stage + DashScope video）
- Day 3: 14 Stage 编排（实现 Stage 4/5/6 三个 AI Stage）
- Day 4: 14 Stage 编排（实现 Stage 7-12 后期 Stage）
- Day 5: Next.js 项目初始化 + shadcn/ui + 画布 SVG 引擎（自研，不抄 infinite-canvas）

### Week 3：前端 + 集成（5 天）
- Day 1: 11 类节点组件（独立设计 + shadcn/ui 包装）
- Day 2: 连线 + 缩放 + 撤销重做 + 小地图
- Day 3: 资产面板 + 助手对话 + 状态机 UI
- Day 4: 端到端：qingchun_fuhou_fuhou 完整跑 Stage 0-0.6
- Day 5: bug 修复 + 文档 + 打包

### Week 4-6：v5.0.0 正式版
- 实现剩余 P2 项（多用户协作、PostgreSQL、生产模式部署）
- 11 套基底 × 7 资产 = 77 个 prompt 模板全部独立撰写
- 端到端真实项目跑通（30s 短剧）
- 写用户手册 + API 文档 + 开发者文档

---

## 12. 不抄代码的边界（重写铁律）

**v5.0 不复制**：
- ❌ Toonflow 的任何 Markdown 文件
- ❌ infinite-canvas 的任何 .ts/.tsx 文件
- ❌ v4.0.x 的任何 .py 文件
- ❌ 任何具体的中文 prompt 措辞
- ❌ 任何代码注释（重新写）

**v5.0 借鉴设计模式**（不抄代码）：
- ✅ 二维矩阵概念（行=基底，列=资产）→ 用 JSON 实现
- ✅ 节点 metadata 通用字段模式 → 用 Go struct 实现
- ✅ 批量生成根+子模式 → 用 BatchGroup struct
- ✅ OpenAI 兼容 API 接入点 → 用 Go HTTP 客户端
- ✅ 端口 + 连线类型语义 → 用 Connection struct
- ✅ 8 维空间规范字段 → 用 SceneSpaceSpec struct
- ✅ 4 道防线 R/X 规则 → 用 Rule struct
- ✅ 6 类道具分类 → 用 PropCategory enum

**v5.0 完全独立**：
- ✅ 所有 Go 代码（包名/函数名/struct 名/字段名）
- ✅ 所有 TypeScript 代码（组件名/类型名/函数名）
- ✅ 所有 prompt 模板字段
- ✅ 所有 R/X 规则编号
- ✅ 所有业务术语（用 v5.0 自己的命名体系）

---

## 13. 风险与对策

| 风险 | 影响 | 对策 |
|------|------|------|
| 3 周 MVP 时间紧 | 关键功能可能延期 | **Day 1 就出可跑骨架**，每周交付可演示版本 |
| 11 套基底 × 7 资产 = 77 个 prompt 模板工作量巨大 | MVP 阶段做不完 | **MVP 只做 1 套（3D 国风）** + 3 资产（character/scene/prop）= 3 个模板；剩余 74 个 v5.0 正式版补 |
| Go 替换 Python 生态损失 | LLM SDK、Pillow、cv2 都要重写 | **只调 HTTP API**（OpenAI 兼容），不依赖任何 SDK；图片处理用 Go 标准库 image |
| 画布前端自研工作量大 | 节点拖拽/连线/撤销重做要写很多 | **先用 react-flow 快速出 MVP**（v5.0 正式版再自研 SVG 引擎）|
| 用户从 v4.0.x 迁移数据成本 | 已生成的资产需要导入 | **v5.0 写 v4-to-v5 importer**（读 v4.0.x 的 manifest + asset 文件，导入 v5.0 数据库）|
| 实时协作功能 P2 项 | 不在 MVP 范围 | v5.0.1 加 |

---

## 14. 阶段 0/1 交付物

✅ `docs/references/toonflow_extracted.md`（9.8KB，11 套基底 + 7 资产提取）
✅ `docs/references/infinite_canvas_arch.md`（12KB，节点 + 连线 + 撤销重做 + 批量）
⏳ `docs/references/tapcanvas_concept.md`（明天写，5KB）
✅ `ARCHITECTURE.md`（本文件，~30KB）

---

**下一步**：阶段 2 启动——**先写 Go 后端骨架**（main.go + chi 路由 + SQLite 初始化 + Project CRUD），跑通后立刻给你看。
