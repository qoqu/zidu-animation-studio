# LLM Dropdown 合并 vendor 分组 + 折叠 ai666 + custom 标灰 (2026-07-10 23:18-23:50)

## 痛点
之前 49 个 AI_PRESETS + 12 个 provider 全部展开在一个 native `<select>`, 
ai666 35 个一次性铺开:
- 滚动找具体 preset 难
- 找不到 vendor 边界
- custom-llm/image/video 3 个占位选项被误选
- native `<select>` 不能折叠, `<optgroup>` 不可点击

## 解决
替换 aside LLM 区块的 native `<select>` 为 **React 自写 dropdown**:
- 触发按钮: 显示当前选中 (vendor · model · cost 或 ⚡ vendor · preset_name)
- 展开下拉 div (maxHeight 400px + overflow scroll)
- **4 个 section + 1 个 custom 灰区**:
  1. **真实可调用** (12 个 provider) - 绿色标题
  2. **火山豆包直连** (volces 7 个) - 黄色标题
  3. **Agnes** (3 个) - 紫色标题
  4. **DashScope 预填** (1 个) - 蓝色标题
  5. **AI X 平台** (ai666 35 个) - **粉色标题 + 折叠 ▶/▼ 按钮**, 默认折叠
  6. **Custom** (3 个) - 灰色标题 + disabled 样式 (cursor: not-allowed)
- 末尾独立 "⚙️ 自定义 LLM..." 入口 (走 custom:llm:base64 路径)

## 关键代码

### State (新)
- `llmDropdownOpen: boolean` - 控制下拉开关
- `ai666Expanded: boolean` - 控制 ai666 section 折叠

### 当前选中文本逻辑
- real provider → `vendor · model (cost)`
- preset: → `⚡ vendor · preset.name`
- 未选 → `(未选)`

### 分组算法
```ts
const volcesList = presetList.filter(p => p.key.startsWith("seedream") || p.key.startsWith("seedance"));
const agnesList = presetList.filter(p => p.key.startsWith("agnes"));
const ai666List = presetList.filter(p => p.key.startsWith("ai666"));
const customList = presetList.filter(p => p.key.startsWith("custom"));
const dashscopeList = presetList.filter(p => p.key.startsWith("dashscope"));
```

### Custom 标灰
- 不响应 onClick (cursor: not-allowed)
- title="custom-* 是模板占位, 请用 [自定义 LLM] 入口"
- 灰色文字 (#525252) + 提示 "(灰色, 走自定义入口)"

### 节点切换
- useEffect 选中节点变化时关闭 dropdown + 折叠 ai666
- 防止切换节点后下拉还开着

## 验证
- tsc 0 错
- HMR 干净 (489 modules)
- 视觉:
  - 默认折叠: volces/agnes/dashscope 各 1-7 项直接展开, ai666 折叠显示 "▶ AI X 平台 (35)"
  - 点 ai666 标题 → 展开 35 个 preset 列表
  - 选 preset → 自动关闭 + 触发 inline apiKey 输入
  - 选真实 provider → 自动关闭 + 不触发 apiKey

## 已知遗留
- vendor 颜色用得乱 (绿/黄/紫/蓝/粉), 实际可统一灰色
- 没有 search 框 (但 35 个 ai666 默认折叠, 实际展开后滚动找)
- Custom 标灰只在 dropdown, 节点 LLM 已经选 custom:* 不会被清掉
- AISettings 端点死代码 (P1)
- SSE 任务面板刷新 (P0)
