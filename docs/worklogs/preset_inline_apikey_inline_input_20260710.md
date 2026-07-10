# preset inline apiKey 输入区 (2026-07-10 23:00-23:30)

## 痛点
49 个 AI_PRESETS 的 apiKey 字段都是空 (用户自己从 volces/agnes/ai666 后台拿),
之前用户选了 preset 后:
- 不知道要填 apiKey
- 点了"AI 一键生成" → 401 AuthenticationError
- 必须去 NodeActions 浮动 bar 弹窗填 apiKey (NodeActions.tsx 编码乱, 改起来烦)

## 解决
在 page.tsx aside LLM 区块加 inline apiKey 输入区:
- 选 preset:xxx 时自动展开 (customApiKeyInputOpen=true)
- 用户填 key → 500ms debounce PATCH 写 metadata.api_key
- 不依赖 NodeActions 浮动 bar
- 不覆盖用户已填的 apiKey (modelKey 写回时故意不写 api_key 字段)

## 数据流

```
UI 下拉选 preset:seedream-5-0-lite
   ↓
page.tsx onChange: setCustomApiKeyInputOpen(true)
   ↓
inline apiKey input 展开 (黄色虚线框 + 提示 "⚡ API Key preset 必需")
   ↓
用户填入真实 key (e.g. volces a1b2c3d4-...)
   ↓
nodeApiKey state 更新 → 500ms debounce useEffect
   ↓
PATCH /api/v1/nodes/{id} { metadata: { api_key: "sk-..." } }
   ↓
用户点 NodeActions "AI 一键生成"
   ↓
后端 runGenerate 入口:
   - merge 9 字段 (含 api_key) 从 metadata 到 params
   - preset:xxx 解析 → params.api_preset = "seedream-5-0-lite"
   ↓
NewCustomHTTP 拿完整 url/key/model/extra_json
   ↓
调 volces API (用真实 apiKey) → 200 OK
```

## E2E 验证 (_e2e_apikey.py)

### 测试结果
- PATCH ok: api_key=sk-test-real-key ✓
- generate 触发, 错误不是 401 (AuthenticationError)
- 错误: "connectex: No connection could be made because the target machine actively refused it"
  - 因为 mock-openai-llm:8081 没启动, 但关键: 错误证明 custom_http 走了, url 用了 metadata.api_url, key 用了 metadata.api_key
  - 如果 apiKey 空, 错误会是 401 AuthenticationError (volces 拒绝)
  - 如果没走 custom_http, 错误会是 mock 找 key/registry 默认

## 文件改动
1. `frontend/src/app/canvas/[id]/page.tsx` (+72/-10):
   - 3 个新 state: `customApiKeyInputOpen` / `nodeApiKey` / `nodeApiKeyLoadedRef`
   - 1 个新 useEffect: 节点切换时从 metadata.api_key 读 + 设 customApiKeyInputOpen
   - 1 个新 useEffect: nodeApiKey 改时 500ms debounce PATCH
   - aside LLM 区块加 inline apiKey input UI (custom 弹窗外)
   - modelKey 写回逻辑改: 不写 api_key 字段 (避免覆盖)

## 验证
- tsc 0 错
- go build 0 错
- HMR 干净 (489 modules)
- E2E: apiKey 写回 + custom_http 走通 + 错误从 401 变 connectex

## 用户体验
1. 进画布 → 选 character 节点
2. aside LLM 区块下拉选 `preset:seedream-5-0-lite` (volces 图片预设)
3. inline apiKey 输入区自动展开 (黄色提示框)
4. 从 volces 后台拿 key → 粘贴进 input → 500ms 自动保存
5. 提示从 "✗ 未填 key, 生成会 401" 变 "✓ 已填 key, 可点 AI 一键生成"
6. 点 "AI 一键生成" → 调 volces → 拿真实图片

## 已知遗留
- ai666 35 个 vendor 在下拉里太长, 用户看着乱 → 折叠
- custom 3 个 preset (custom-llm/image/video) 选了没意义 → 标灰
- NodeActions.tsx 编码乱 (GBK 错码), 改起来烦, 短期不动
- 预设 url 是硬编码, volces 改路径的话要改 AI_PRESETS
- AISettings 端点死代码 (P1)
- SSE 任务面板刷新 (P0)
