# P1-UX-LLM-NodePanel 落地总结

**日期**：2026-07-08
**commit**：待封
**目的**：把 LLM 模型选择从浮动 bar 搬到节点详情面板（aside），浮动 bar 只读显示。

## 用户原始指示
"把 LLM 配置直接放到节点里去设置。"

## 落地内容

### 1. 前端 `frontend/src/app/canvas/[id]/page.tsx`
- 新增 imports: `Providers, ProviderInfo` from `@/lib/api`
- 新增 state: `providers: ProviderInfo[]`、`nodeModelKey: string`、`nodeModelKeyLoadedRef`
- 新增 3 个 useEffect:
  - mount 时 `Providers.list()` 拉所有 provider，存到 state
  - 节点切换时从 `selectedNode.metadata.model_key` 同步 nodeModelKey（不在 providers 列表里时按 type 选 first 匹配）
  - 500ms debounce 写回：调 `Nodes.update(nodeId, { metadata: { model_key: nodeModelKey } })` + 本地 setNodes 同步
- aside 内新增「LLM 配置」区块（位置：「改类型」之后 / 「结构化字段」之前）：
  - 标题 "LLM 配置 (P0-AI-1)" + select 下拉按 NODE_PROVIDER_CAP[type] 过滤
  - cost 提示（free/~¥X.XXX/张/5s）
  - 切换节点自动恢复 metadata.model_key
- 修 hooks 顺序：原 filteredNodeProviders useMemo 引用未声明的 selectedNode (TS2448)
  - 删 useMemo，2 个引用 selectedNode 的 useEffect 挪到 246 行 selectedNode 声明之后
  - aside 渲染时 inline filter
- 修 NODE_PROVIDER_CAP 缺 post/empty：补 `post: "video"` + `empty: "llm"`

### 2. 前端 `frontend/src/components/NodeActions.tsx`
- Props 加 `modelKey: string` 必填字段（父组件管理，浮动 bar 只读）
- export default 解构 `modelKey`
- 删 `const [providers, setProviders] = useState<ProviderInfo[]>([])` 改 `useState<ProviderInfo[]>([])` 占位
- 删 `loadedRef` + 加载 effect
- 删 `writeBackTimerRef` + 500ms debounce 写回 effect
- 删浮动 bar 顶部 LLM `<select>` 块（含 filteredProviders / groupedByVendor useMemo）
- 删 selectedProvider 仍然引用，cost 提示行 `{selectedProvider && ...}` 自然不渲染（providers 是空数组 → cost 信息在右侧 aside 展示）

## 验证
- **tsc --noEmit**: exit 0, 0 错
- **go build ./...**: exit 0（后端未动）
- **canvas HTTP**: GET /canvas/1f5c33e5 → 200 OK
- **next-server pid 1624**: 在 :3000 健康监听

## 已知问题
- cost 估算行（NodeActions 浮动 bar 内部）已自然不渲染，完整 LLM 信息在右侧 aside「LLM 配置」区
- 「保存到项目」按钮（NodeActions P1-UX-LLM-3）保留不动，父组件 LLM 写到 project.default_model_keys

## 修改文件 (uncommitted)
- M frontend/src/app/canvas/[id]/page.tsx (hooks 顺序 + NODE_PROVIDER_CAP 补全 + LLM 配置区)
- M frontend/src/components/NodeActions.tsx (props 接管 modelKey + 删 select)
