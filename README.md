# zidu-animation-studio

AI 漫剧生产工具：从小说到分镜到视频，全流程可视化编辑器。

## 当前版本：v5.0.0-dev-P1-UX-API-backend（节点级自定义 API）

**v5.0** 是全新产品形态——**无限画布节点编辑器**。抛弃 v4.0.x 的脚本管线，用**画布 + 节点 + 连线**的方式做漫剧生产。v5.0 在画布上提供 AI 一键生成 + 任务面板 + 模型选择 + 资产引用 + undo/redo + 远程挂载 + 多选拖动 + 自动布局 + **节点级自定义 API（47 个预设全量搬运，支持火山豆包/Agnes/AI X平台等 5 种 requestMode）**等完整 UX。

### 快速开始

```bash
# 后端
cd backend
go build -o zidu-server.exe ./cmd/server
./zidu-server.exe   # 监听 :8080 (默认)

# 前端
cd frontend
npm install
npm run dev         # 监听 :3000

# 打开浏览器
open http://localhost:3000
```

### 架构

- **后端**: Go + chi 路由 + SQLite (WAL 模式) + 静态文件 storage
- **前端**: Next.js 14 (App Router) + React 18 + TypeScript + SVG 画布
- **数据模型**: Project → Node → Connection → Asset (4 层)
- **资产状态机**: draft → needs_user_review → approved / rejected → deprecated
- **工作流引擎**: 14 Stage pipeline (B1 实现前 4 stage, B1.1 接 LLM)
- **Provider 抽象**: 4 层 model routing (node → project → stage → registry fallback)
- **远端挂载**: 生成成功后自动下载远端 URL 到本地 + 创建 asset row

### 已完成功能

#### 画布核心 (C1-C5)

- [x] **C1**: Project CRUD + 路由切换
- [x] **C2**: Node CRUD (12 类节点) + 拖动 + pan/zoom
- [x] **C3**: 端口拖线 (3 类连线) + 贝塞尔曲线渲染 + 资产状态机
- [x] **C4**: 节点 resize + 复制/粘贴 + 键盘 Delete + 资产缩略图
- [x] **C5**: 撤销重做 (Ctrl+Z/Y) + 多选 (Shift+点击) + 批量删除

#### Workflow 引擎 (B1 + B1.1)

- [x] **B1**: 14 Stage 框架 + 4 stage 落地 + 4 HTTP 端点 + SQLite 持久化
- [x] **B1.1**: Stage 0/0.5/2 接 qwen3.7-plus + 7 级降级链 + JSON round-trip 修复

#### 美术基底 (C7)

- [x] **C7**: art-matrix 13 baselines × 7 资产 = 91 套 prompt 模板 + DashScope provider

#### 画布 AI UX (P0-AI / P1-UX-2/6/7/7-empty/8/9)

- [x] **P0-AI-1**: AI 一键生成按钮(节点上点一下调后端)
- [x] **P0-AI-2**: 5 字段结构化输入(camera / shots / duration / notes / dialogue)
- [x] **P0-AI-3**: @图N 引用(可视化编号 + 引用列表)
- [x] **P0-AI-4**: AI 任务面板(SSE 实时进度 + 内嵌预览)
- [x] **P0-AI-5**: 模型选择器(按 vendor 分组 + 成本估算)
- [x] **P1-UX-2**: 参考模式选择(智能/首尾/无 三模式)
- [x] **P1-UX-6**: 远程挂载(自动下载远端 URL 到本地 + asset row)
- [x] **P1-UX-7**: 节点克隆(节点详情加 📋 按钮)
- [x] **P1-UX-7-empty**: 空盒节点(第 12 种 NodeType, 节点详情加 type 切换)
- [x] **P1-UX-8**: 右键整理布局(拓扑分层 BFS)
- [x] **P1-UX-9**: 多选拖动(shift-click 选多节点整体平移)
- [x] **P1-UX-API**: 节点级 API 设置(47 个预设: 火山豆包/Agnes/AI X平台, 自定义 URL/Key/Model/画质/比例/extraJson)
- [x] **P1-UX-API-backend**: custom HTTP provider 后端(5 种 requestMode, 异步视频 submit+poll, per-node 动态构造)

### 仓库结构

```
zidu-animation-studio/
├── backend/                # Go 后端 (chi + SQLite)
│   ├── internal/api/       # HTTP 处理器 (broker / generate / provider / workflow)
│   ├── internal/workflow/  # 14 Stage pipeline (B1: 4 stage 落地)
│   ├── internal/provider/  # Provider 抽象 + DashScope/Mock 实现
│   ├── internal/asset/     # Asset struct + store
│   ├── internal/history/   # undo/redo (C5)
│   ├── internal/style/     # 美术基底 (C7)
│   └── verify_*.py         # 端到端验证脚本
├── frontend/               # Next.js 前端 (画布)
│   ├── src/app/canvas/[id] # 画布主页面
│   └── src/components/     # NodeActions / TaskPanel (P0-AI) + API 设置 (P1-UX-API)
│   └── src/lib/presets.ts # 47 个 AI 预设 (P1-UX-API)
├── docs/                   # 研究文档 (Toonflow, infinite-canvas)
├── ARCHITECTURE.md         # v5.0 完整架构设计
├── CHANGELOG.md            # v5 各版本变动记录
├── 用户手册.md             # 面向最终用户的使用手册
└── legacy/v4/              # v4.0.x 旧版 (Python 脚本管线, 22 scripts)
                            # 历史: 漫剧 14 Stage 管线 / 美术基底 / beat 标签
                            # 保留供 v5.0 借鉴
```

### 下一步（B2 = 14 Stage 后续）

- [ ] **B2-Stage3a-3c**: 角色 / 场景 / 道具 资产 stage(LLM 抽维度 + 提示词编译)
- [ ] **B2-Stage4-7**: 故事板 / 镜头图 / 镜头视频 / QA
- [ ] **B2-Stage8-12**: 字幕 / 视频拼接 / 字幕烧入 / 终稿 / 数据复盘

## 历史版本

### v4.0.x（Python 脚本管线，已停止开发）

14 Stage 流程，43 scripts，21 道门禁，美术基底 + LLM 补全 + beat 标签。

详见 `legacy/v4/README.md`。

## 致谢

- Toonflow: 美术基底 + art_skills 体系
- infinite-canvas: 节点编辑器架构
- 阿里云百炼 DashScope: qwen-image / wan2.x 模型

## 许可

MIT
