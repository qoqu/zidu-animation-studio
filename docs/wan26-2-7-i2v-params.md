# DashScope wan2.6 / wan2.7 i2v 视频生成参数完整记录

**编制时间**：2026-06-17
**适用版本**：v1.1.8+
**状态**：权威参数文档（取代 docs/wan27-i2v-params.md 历史记录）

> **重要更新**：本文档合并 wan2.6-i2v 和 wan2.7-i2v 两套参数。**首选 wan2.6-i2v**（稳定，HTTP 直调成熟）；**wan2.7-i2v 备用**（限流时用，曾稳跑过 4 视频）。
>
> **历史归档**：`docs/wan27-i2v-params.md` 保留为 v1.1.7 摸底记录（含 7 种失败路径），可参考但已不是最新。

---

## 一、模型决策矩阵

| 维度 | wan2.6-i2v | wan2.7-i2v |
|------|------------|------------|
| 模型 ID | `wan2.6-i2v` | `wan2.7-i2v` |
| 通道 | HTTP 同步（直调 `video-synthesis`） | HTTP 异步（`X-DashScope-Async: enable`） |
| 限流情况 | 稳定，未触发 403 | **限流严重**（连续拒收 6/6 shot 必出 403） |
| 输入 schema | `input.img_url` (单图) | `input.media[0]` 数组 + `type: first_frame` |
| `input.function` | 不传 | 必传 `"video-synthesis"` |
| OSS 私读取 | 必传 `OssResourceResolve` header | 必传 `OssResourceResolve` header |
| 速度 | ~50s/clip (5s 720P) | ~50s/clip (5s 720P) |
| 成本 | ¥0.70/clip | ¥0.70/clip |
| 状态 | **当前生产** | 限流缓解后备用 |
| 视频质量 | 同 wan2.7，5s 720P 16:9 | 同 wan2.6 |

**默认选择规则**：
1. 新项目首批视频 → **wan2.6-i2v**（稳定）
2. wan2.6 返回 403/限流 → 切换 wan2.7-i2v
3. 同一项目视频可混用（无一致性损失，同一厂商不同版本）

---

## 二、wan2.6-i2v 完整参数（HTTP 同步调用）

### 2.1 完整请求示例

```python
import requests
import dashscope

# 1. 上传首帧到 OSS 私有 bucket
result = dashscope.ImageSynthesis.call(
    model="qwen-vl-max",  # 或其他生成图模型
    prompt="...",
)
image_url = result.output.results[0].url  # SDK 自动上传 OSS

# 2. HTTP 同步调 video-synthesis
url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/video-generation/video-synthesis"
headers = {
    "Authorization": f"Bearer {DASHSCOPE_API_KEY}",
    "Content-Type": "application/json",
    "X-DashScope-Async": "enable",  # 必传：异步
    "X-DashScope-OssResourceResolve": "enable",  # 必传：让 API 读私有 OSS
}
data = {
    "model": "wan2.6-i2v",
    "input": {
        "img_url": image_url,  # 注意：单图字段，不是 media[]
        "prompt": "character walks forward, cinematic lighting",
    },
    "parameters": {
        "duration": 5,        # 5 或 10
        "resolution": "720P", # 720P 或 1080P
        "prompt_extend": True,  # 自动扩展 prompt
        # wan2.6 不支持 ratio / seed
    },
}
response = requests.post(url, headers=headers, json=data)
# 同步返回 task_id，轮询获取结果
```

### 2.2 关键参数说明

| 字段 | 值 | 说明 |
|------|-----|------|
| `model` | `"wan2.6-i2v"` | 必填 |
| `input.img_url` | OSS URL 或 HTTPS URL | **单图字段**，不是 `media[0]` |
| `input.prompt` | 文本 | 描述视频动作 |
| `parameters.duration` | 5 / 10 | 视频秒数 |
| `parameters.resolution` | `"720P"` / `"1080P"` | 分辨率 |
| `parameters.prompt_extend` | `True` | 自动扩写 prompt，**必传** |
| `parameters.ratio` | **不支持** | 写会报错 |
| `parameters.seed` | **不支持** | 写会报错 |
| Header: `X-DashScope-Async` | `enable` | 必传，启用异步轮询 |
| Header: `X-DashScope-OssResourceResolve` | `enable` | **必传**，否则 OSS 私文件 400 |

---

## 三、wan2.7-i2v 完整参数（HTTP 异步调用）

### 3.1 完整请求示例

```python
# 异步提交 + 轮询
url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/video-generation/video-synthesis"
headers = {
    "Authorization": f"Bearer {DASHSCOPE_API_KEY}",
    "Content-Type": "application/json",
    "X-DashScope-Async": "enable",  # 异步轮询
    "X-DashScope-OssResourceResolve": "enable",  # 必传
}
data = {
    "model": "wan2.7-i2v",
    "input": {
        "media": [
            {
                "url": image_url,  # oss:// 格式
                "type": "first_frame",
            }
        ],
        "prompt": "...",
        "function": "video-synthesis",  # 必传
    },
    "parameters": {
        "duration": 5,
        "resolution": "720P",
        "ratio": "16:9",       # wan2.7 支持
        # wan2.7 不支持 seed
    },
}
response = requests.post(url, headers=headers, json=data)
# 返回 task_id，需要轮询 /tasks/{task_id} 获取结果
```

### 3.2 关键差异

| 字段 | wan2.7 vs wan2.6 |
|------|------------------|
| `input` | `media[0]` 数组 vs `img_url` 单字段 |
| `input.function` | 必传 vs 不传 |
| `parameters.ratio` | 支持 vs 不支持 |
| `parameters.seed` | 不支持 vs 不支持 |
| `parameters.prompt_extend` | 不需要 vs 必传 |
| 限流 | 严重 vs 稳定 |
| 提交模式 | 异步 + 轮询 | 异步 header + 同步返回 task_id |

---

## 四、共享陷阱（两个模型都遇到）

### 4.1 OSS 私有文件 400
**症状**：API 返回 `400` 或 `File not accessible`
**根因**：SDK 上传 OSS 默认 `ACL=private`，API 不主动签名
**解决**：加 header `X-DashScope-OssResourceResolve: enable`（让 API 自动用 STS 签名读）

### 4.2 同步调 video-synthesis 直接 403
**症状**：`POST /video-synthesis` 同步返回 403
**根因**：同步调用不支持异步任务
**解决**：加 header `X-DashScope-Async: enable`

### 4.3 SDK 不支持 wan2.7-i2v 的 `input.media` schema
**症状**：用 SDK `VideoSynthesis.async_call` 返回 `Field required: input.media`
**根因**：SDK 1.25.21 / 1.22 用的是 wanx2.1 时代的 `input.img_url` schema
**解决**：直接 HTTP 调，**不要用 SDK**

---

## 五、失败路径全记录（v1.1.7 摸底 7 种 + v1.1.8 新增 2 种）

| 失败 # | 现象 | 根因 | 解决 |
|--------|------|------|------|
| 1 | 同步 POST 400 | schema 不认 `input.img_url` for wan2.7 | 改 `input.media[0]` |
| 2 | SDK 400 `Field required: input.media` | SDK 不认 wan2.7 schema | HTTP 直调 |
| 3 | media 字段类型错 | `type` 不在枚举 | 用 `"first_frame"` |
| 4 | OSS 私文件读不到 | 缺 `OssResourceResolve` header | 加 header |
| 5 | resolution 400 | 不在 `720P`/`1080P` | 改正确值 |
| 6 | URL 格式错 | `https://bucket.oss...` 不认 | 用 `oss://{key}` |
| 7 | parameters 漏 prompt | wan2.7 必填 | 加 `prompt` |
| 8 | wan2.7 6/6 视频 403 限流 | 模型层 rate limit | 换 wan2.6 + 新 key |
| 9 | wan2.6 缺 `prompt_extend` | 必填 | 加 `prompt_extend: true` |

---

## 六、性能与成本

| 指标 | 值 |
|------|-----|
| 单 clip 耗时 | 40-55s（5s 720P） |
| 单 clip 成本 | ¥0.70 |
| 6 shot 总耗时 | 245-300s（~5 分钟） |
| 6 shot 总成本 | ~¥4.20 |
| 失败成本 | ¥0.00（提交前 400/403 不计费） |

---

## 七、最佳实践

1. **首选 wan2.6-i2v**（限流稳）
2. **不要用 SDK**（schema 不匹配）
3. **HTTP 直调** + `X-DashScope-Async: enable` + `X-DashScope-OssResourceResolve: enable`
4. **OSS URL 用 `oss://{key}` 格式**（不要含 bucket/endpoint）
5. **轮询 task_id**（每 5s 查一次，最多查 60 次）
6. **混用模型无一致性损失**（同厂商同代际）
7. **失败立即熔断**（403 限流别死磕，换 key + 换模型）

---

**v1.1.8 文档完成时间**：2026-06-17 13:30
**作者**：教员
**下次更新**：i2v 模型升级时
