# zidu-animation-studio

AI 漫剧生产工具：从小说到分镜到视频，全流程可视化编辑器。

## 当前版本：v5.0.0-dev（无限画布节点编辑器）

**v5.0** 是全新产品形态——**无限画布节点编辑器**。抛弃 v4.0.x 的脚本管线，用**画布 + 节点 + 连线**的方式做漫剧生产。

### 快速开始

```bash
# 后端
cd backend
go build -o zidu-server.exe ./cmd/server
./zidu-server.exe   # 监听 :8080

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

### 已完成功能（C1-C5）

- [x] **C1**: Project CRUD + 路由切换
- [x] **C2**: Node CRUD (7 类节点) + 拖动 + pan/zoom
- [x] **C3**: 端口拖线 (3 类连线) + 贝塞尔曲线渲染 + 资产状态机
- [x] **C4**: 节点 resize + 复制/粘贴 + 键盘 Delete + 资产缩略图
- [x] **C5**: 撤销重做 (Ctrl+Z/Y) + 多选 (Shift+点击) + 批量删除

### 仓库结构

```
zidu-animation-studio/
├── backend/                # Go 后端 (chi + SQLite)
├── frontend/               # Next.js 前端 (画布)
├── docs/                   # 研究文档 (Toonflow, infinite-canvas)
├── ARCHITECTURE.md         # v5.0 完整架构设计
└── legacy/v4/              # v4.0.x 旧版 (Python 脚本管线, 22 scripts)
                            # 历史: 漫剧 14 Stage 管线 / 美术基底 / beat 标签
                            # 保留供 v5.0 借鉴
```

### 下一步（C6-C8）

- [ ] **C6**: 框选拖动 + 项目切换路由 + 11 套美术基底 seed
- [ ] **C7**: 节点右键菜单 + 资产生成面板
- [ ] **C8**: AI 助手 (接 DashScope SDK)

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
