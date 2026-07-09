# P1-UX-LLM-CustomConfig 实施完成 — 2026-07-09 09:08

## 任务背景
- `nodeTypeToStageID` 8 类节点走 stage runner（已支持 custom:llm:），4 类（image/video/post/concatenate）走 direct provider
- direct provider 路径 `provider.Default().Get(modelKey)` 不识别 `custom:llm:` 前缀——per-node 持久化存了自定义 key 也没用
- 实施前 aside LLM 区块只有预注册下拉，缺 URL/Key/Model 输入
- 参考 `NodeActions.tsx saveToProject` 的 base64 序列化方案

## 改动两处

### 前端 `frontend/src/app/canvas/[id]/page.tsx`

加 5 个新 state（行 156 后）：
- `isCustomLLM` = `nodeModelKey.startsWith("custom:llm:")`
- `customLLMOpen` / `customApiUrl` / `customApiKey` / `customModel` / `customLLMErr`

LLM 区块（行 1031+）三态：
- **情形 A** 预注册：下拉末尾加 `<option value="__custom__">⚙️ 自定义 LLM...</option>`，选中 → customLLMOpen=true → 展开输入
- **情形 B** 已存 custom:llm:：显示 `nodeModelKey.slice(0,60)+"…"` 摘要 + 「清除并改回预注册模型」按钮
- 取消按钮 / 错误提示 / 保存按钮三段

保存逻辑：
```
cfg = {api_url, api_key, model} → JSON → btoa(unescape(encodeURIComponent(...)))
→ custom:llm:{b64} → setNodeModelKey → 500ms debounce useEffect 触发 Nodes.update
```

### 后端 `backend/internal/api/generate_handler.go`

入口 `runGenerate` 加 `custom:llm:` 前缀判断（行 311+）：
```go
} else if strings.HasPrefix(modelKey, "custom:llm:") {
    p = parseCustomLLMKeyLocal(modelKey)
    if p == nil {
        // 400 -> failed task
    }
}
```

文件末尾加 helper（`parseCustomLLMKeyLocal`）：
- SplitN `:` 三段，校验 `custom:llm:` 前缀
- base64 decode → JSON unmarshal 到 `struct{APIURL/APIKey/Model}`
- 任一缺失返回 nil
- 调 `provider.NewCustomHTTP`（TypeOverride=TypeLLM, RequestMode=llm_chat）
- 跟 `stages.parseCustomLLMKey` 等价，私有不导出就自己重写一份（避免改 export 触发包外连锁）

## 验证

go build exit 0，tsc --noEmit exit 0

端到端 HTTP 测（伪造 API key）：
```
POST /api/v1/projects → c9693a84
POST /api/v1/nodes (image 类型, metadata.model_key=custom:llm:base64(...)) → 204ce23e
POST /api/v1/nodes/204ce23e/generate → task e30b81fe running
6s 后 GET /api/v1/tasks/e30b81fe → state=failed
  error="provider: upstream error: status=401 body={"error":{...,"code":"invalid_api_key"}...}"
```

失败原因是真端点 401 拒绝假 key，**不是**「model lookup failed」或「custom:llm: 格式错误」。
链路完整：解析 → 构造 provider → 发 HTTP → 收到真端点响应。

## 关键发现
- 后端节点路由是 `/api/v1/nodes`（不是 `/projects/{id}/nodes`），`POST /` 用 `project_id` 字段
- PowerShell `Set-Content -Encoding utf8` 写 JSON 加 BOM → 后端 `json.Decode` 报 `invalid character 'ï'`，改用 `[System.IO.File]::WriteAllText(..., UTF8Encoding($false))`

## 后续
- 用户在 UI 上输入真实 API key 就能跑
- 错误提示要进一步打磨（401/404/500 不同文案）
- TS6133 警告 `filteredProviders`/`groupedByVendor` 仍是死代码，待清
- SSE 任务面板刷新（P0）还是没动
