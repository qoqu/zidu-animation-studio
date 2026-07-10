# 节点 preset 展开 — custom_http 全链路打通 (2026-07-10)

## 目标
节点详情面板 LLM 下拉选 `preset:xxx` 形式 (49 个小狐狸预设之一) 后:
1. 自动把 8 字段 (api_preset/api_url/api_key/model_id/quality/ratio/extra_json/request_mode) 写到 node.metadata
2. 后端 runGenerate 入口把 metadata 8 字段 merge 到 params
3. params.api_preset 非空, 走 custom_http 路径
4. NewCustomHTTP 实际调 volces/agnes/ai666 API

## 数据流

```
UI 节点下拉: preset:seedream-5-0-lite
   ↓
page.tsx useEffect 写回 metadata (8 字段)
   ↓
NodeActions 点 "AI 一键生成" → Generate.start({ model_key: "preset:seedream-5-0-lite", params: undefined })
   ↓
后端 runGenerate (generate_handler.go:257):
   - 入口 merge: 把 n.Metadata[8 字段] 补到 params (如果 params 里没有)
   - preset:xxx 解析: 把 model_key 的 "preset:" 前缀剥掉, 设到 params.api_preset
   ↓
后端 L293 判断: params["api_preset"] = "seedream-5-0-lite" 非空
   ↓
走 NewCustomHTTP 路径, 构造 CustomHTTPConfig
   ↓
调 volces API: POST https://ark.cn-beijing.volces.com/api/v3/images/generations
```

## 文件改动
1. `backend/internal/api/generate_handler.go` (runGenerate 入口 L262 后新增 23 行)
   - 循环 9 个字段: api_preset / api_url / api_key / model_id / quality / ratio / extra_json / request_mode / seedance_input_mode
   - 如果 params 已有 skip, 否则从 n.Metadata 读 (string 类型 + 非空)
   - preset:xxx 解析: 从 n.Metadata["model_key"] 剥 "preset:" prefix → params["api_preset"]
2. `frontend/src/app/canvas/[id]/page.tsx` (L268 useEffect 改写, +18 行)
   - 写回时检查 value 是否 preset: 开头
   - 查 AI_PRESETS 找完整 8 字段
   - 一起写到 metadata (api_preset / api_url / api_key="" / model_id / quality / ratio / extra_json / request_mode)
   - api_key 留空, 用户在前端 API 弹窗手填 (跟小狐狸画布一致)

## E2E 验证 (_e2e_preset.py)

### 测试 1: PATCH 写 preset 8 字段
```
PATCH ok: model_key=preset:seedream-5-0-lite
  api_preset=seedream-5-0-lite
  api_url=https://ark.cn-beijing.volces.com/api/v3/images/generations
  model_id=doubao-seedream-5-0-lite
  request_mode=image_generation
```

### 测试 2: 触发 generate (无 api_key, 预期 fail)
```
generate start: task=c3f8e168 state=running
  [1] state=failed progress=0% err=provider: upstream error: status=401 body={"error":{"code":"AuthenticationError"
```

**正确结果**:
- task 启动 (state=running) → 不是 500 / 路径错误
- 实际调了 volces API (status=401 是 volces 返回的认证失败)
- 走的是 custom_http 路径, 不是 registry 默认

**如果 api_key 填了真实值, 应该返回图片 URL** (Volcengine Ark 文档: https://www.volcengine.com/docs/82379)

## 用户下一步
1. 浏览器: 进入画布 → 选 character 节点 → aside 选 preset:seedance-2-0 → 自动保存 metadata
2. 点 "AI 一键生成" → 调 Volcengine Ark 视频生成 API
3. 失败的 (无 key 401) → 在 aside LLM 区块的 apiKey 字段填真实 volces key → 再点生成

## 已知遗留
- API 弹窗在 NodeActions.tsx 浮动 bar 里有, 但没自动同步到 page.tsx aside 区块
  - 短期方案: 用户填 apiKey 走 NodeActions (浮动 bar 调出 API 弹窗)
  - 长期方案: 把 apiKey state 升到 page.tsx 跟 modelKey 一起管理, 节点级覆盖
- custom:llm: 路径 (NodeActions.saveToProject 走 project.default_model_keys) 不冲突, 跟 preset 走 node.metadata 是两个不同路径
- 后端 metadata 8 字段 merge 只在 runGenerate 入口 (L262 后), 不会影响 stage runner 路径 (L271-282 分支先 return)
  - stage runner 路径可能也要 merge, 但 stage runner 自己用 n.Metadata 没问题 (从代码看)

## 验证
- tsc 0 错
- go build 0 错
- HMR 编译干净 (489 modules)
- 后端 pid (新) :8082 健在 HTTP 200
- 前端 pid (新) :3000 健在
- E2E: 节点 preset 写回 + generate 启动 + 401 失败 (预期, 缺 api_key)
