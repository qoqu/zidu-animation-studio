# 国内大厂 + 聚合 LLM + Anthropic 兼容 (2026-07-11 00:08-00:15)

## 痛点
之前 ModelSettingsModal LLM 区块只有 6 个模型: 4 DashScope (后端 init 注册的真实 provider) + 1 mock-chat + 1 dashscope-llm 预设。
国内大厂 (智谱/豆包/Kimi/DeepSeek) 跟主流聚合 (硅基流动/OpenRouter) 都没有, 全部要走 OpenAI 兼容 (国内 99% LLM 都开 OpenAI 兼容端点)。
自定义 LLM 入口只支持 OpenAI 兼容 chat completions, 用户若要 Claude / Anthropic 中转还要自己写代码。

## 解决

### 1. presets.ts 加 6 个 LLM preset (OpenAI 兼容 chat completions)
- **zhipu-glm** 智谱 GLM-4 Plus (https://open.bigmodel.cn/api/paas/v4/chat/completions)
- **kimi** 月之暗面 Kimi 128k (https://api.moonshot.cn/v1/chat/completions)
- **deepseek** DeepSeek Chat (https://api.deepseek.com/v1/chat/completions)
- **doubao-llm** 豆包 Pro 32k (https://ark.cn-beijing.volces.com/api/v3/chat/completions) (归 vendor "volces" 容器)
- **siliconflow** 硅基流动 Qwen2.5-72B (https://api.siliconflow.cn/v1/chat/completions)
- **openrouter** OpenRouter Claude 3.5 (https://openrouter.ai/api/v1/chat/completions)
全部 mode: "llm", requestMode: "llm_chat", 用户填 Key 即用

### 2. presets.ts 加 1 个新 requestMode: llm_anthropic
- **custom-anthropic** 自定义 Anthropic Claude (https://api.anthropic.com/v1/messages)
- mode: "llm", requestMode: "llm_anthropic"
- 后端 custom_http.go 加 doLLMAnthropic 函数

### 3. 后端 custom_http.go 加 Anthropic 协议实现
关键差异 (跟 OpenAI chat completions):
- Header: `x-api-key: <key>` (非 `Authorization: Bearer`)
- Header: `anthropic-version: 2023-06-01`
- Body: `system` 是顶级字段, 不在 messages 数组里
- Body: `max_tokens` 必填 (Anthropic 拒绝没 max_tokens 的请求, 默认 4096)
- Response: `content[0].text` (非 `choices[0].message.content`)
- Usage: `input_tokens` + `output_tokens` (非 `total_tokens`)

### 4. ModelSettingsModal UI
- VENDOR_LABEL 加 6 个 vendor 标签 (zhipu/moonshot/deepseek/doubao/siliconflow/openrouter/anthropic)
- presetVendor 映射加新 prefix (zhipu-/kimi-/moonshot-/deepseek-/siliconflow-/openrouter-/anthropic-)
- 弹窗 LLM section 自动按 vendor 分组显示

## 验证
- tsc 0 错
- go build 0 错 (中途 EOF bug 修一次: GenerationResponse{...}, nil 缺闭合 `}`)
- HMR 干净 (489 modules)
- 后端重启 pid 新: 服务健在 :8082 healthz 200
- 前端 /canvas/[id] 编译干净
- commit e677fb3 字节真确 (UTF-8 验证: 国/内/大/厂/聚/合/容 全在)

## 已知遗留
- 6 个 LLM 默认 apiUrl/model 是预填的, 用户**必须**填 Key 才能用, 跟 dashscope-llm 一样
- 百度文心 ERNIE 不走 OpenAI 兼容 (用自研 RPC 协议), 没加. 用户需要的话单独加
- Anthropic 兼容只支持 text input (没支持多模态 image/PDF)
- OpenRouter preset 默认 model 是 `anthropic/claude-3.5-sonnet`, 用户可改成 `openai/gpt-4o` / `google/gemini-pro-1.5` 等任意 OpenRouter 支持的模型
- 硅基流动默认 `Qwen/Qwen2.5-72B-Instruct`, 用户可换 `deepseek-ai/DeepSeek-V2.5` / `meta-llama/Meta-Llama-3.1-70B-Instruct` 等
- VENDOR_LABEL 里 `doubao: "字节豆包 LLM"` 暂未使用 (doubao-llm 归 volces 容器, 跟 seedream/seedance 一致)

## 现状
- 6 个新 commit 全部未 push: aaf9d83 / 0394ec4 / 1ce770f / b3b155c / df8a3b6 / e677fb3
- 工作树: clean (除 server.out/err 日志)
- 用户下一步: 浏览器刷新 LLM 设置弹窗看新模型, 觉得 OK 推 6 个 commit
