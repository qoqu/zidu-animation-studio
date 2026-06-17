# DashScope wan2.7-i2v 视频生成参数记录

> ⚠️ **本文件已迁移到 [`docs/wan26-2-7-i2v-params.md`](wan26-2-7-i2v-params.md) (v1.1.8+)**
>
> 新文档合并了 wan2.6 和 wan2.7 两套参数对比，含完整决策矩阵 + 9 种失败路径。
> **本文件仅作 v1.1.7 摸底历史归档保留**，新工作请参考新文档。

---

> **目的**：把踩过的坑沉淀下来，下次重试不用再花 3 小时。
> **日期**：2026-06-17
> **测试者**：教员 Agent + 用户"自渡"
> **成功率**：0/8 → 6/6（添加 `OssResourceResolve` header 后一次跑通）

---

## 一句话总结

```
URL 4 段 + 异步 header + OSS 解析 header + input.media[0] = {url, type:first_frame}
```

8 个参数缺一不可。**最关键的是 `X-DashScope-OssResourceResolve: enable`** —— 没有它 OSS 私有文件 API 端读不到。

---

## 完整 8 个参数

| # | 项 | 值 | 作用 |
|---|---|---|---|
| 1 | URL 4 段 | `services/aigc/video-generation/video-synthesis` | 视频合成端点（不是 generation） |
| 2 | Header | `X-DashScope-Async: enable` | 走异步任务流（必须） |
| 3 | Header | `X-DashScope-OssResourceResolve: enable` | **API 端用 STS 自动签名读私有 OSS** |
| 4 | `input.media[0]` | `{"url": "oss://...", "type": "first_frame"}` | i2v 媒体引用 |
| 5 | `input.prompt` | 在 `input` 里 | 文本提示词 |
| 6 | `input.function` | `"video-synthesis"` | 模型 function 名 |
| 7 | `parameters` | `duration/resolution/ratio/seed` | 不含 prompt |
| 8 | `model` | `"wan2.7-i2v"` | 顶层，模型 ID |

### OSS URL 格式

```
oss://{key}            ← 正确（不带 bucket、不带 endpoint）
oss://{bucket}.{endpoint}/{key}    ← 错误（API 拒绝）
```

**SDK 内部用** `dashscope.utils.oss_utils.check_and_upload_local` 上传，**自动得到正确格式的 `oss://{key}`**。不要自己拼接 OSS URL。

---

## 完整请求示例

```python
import requests

# 1. 上传本地图片到 OSS 私有 bucket
from dashscope.utils.oss_utils import check_and_upload_local

is_upload, oss_url, _ = check_and_upload_local(
    model="wan2.7-i2v",
    content="/path/to/image.png",   # 绝对路径
    api_key=API_KEY,
)
# oss_url 形如: oss://dashscope-instant/e68d.../2026-06-17/.../image.png

# 2. 提交异步任务
body = {
    "model": "wan2.7-i2v",
    "input": {
        "media": [{"url": oss_url, "type": "first_frame"}],
        "prompt": "镜头从角色背后缓推向前,角色转头看向镜头,表情从疑惑转为微笑,保持角色面部特征和服装一致,16:9电影感构图",
        "function": "video-synthesis",
    },
    "parameters": {
        "duration": 5,        # 5 或 10 秒
        "resolution": "720P", # 只能 720P 或 1080P（不能 480P）
        "ratio": "16:9",      # 16:9 / 9:16 / 1:1
        "seed": 12345,        # 整数,可省
    },
}

response = requests.post(
    "https://dashscope.aliyuncs.com/api/v1/services/aigc/video-generation/video-synthesis",
    json=body,
    headers={
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json",
        "X-DashScope-Async": "enable",                # 必填
        "X-DashScope-OssResourceResolve": "enable",   # 必填(关键!)
    },
    timeout=30,
)

task_id = response.json()["output"]["task_id"]
```

### 3. 轮询

```python
import time

for _ in range(60):  # 最多 5 分钟
    r = requests.get(
        f"https://dashscope.aliyuncs.com/api/v1/tasks/{task_id}",
        headers={"Authorization": f"Bearer {API_KEY}"},
    )
    data = r.json()
    status = data["output"]["task_status"]
    if status == "SUCCEEDED":
        video_url = data["output"]["video_url"]  # 5 分钟有效的签名 URL
        break
    elif status in ("FAILED", "CANCELED"):
        raise RuntimeError(data)
    time.sleep(5)
```

---

## 失败路径全记录（避免再踩）

### 失败 1：同步调用被拒
```
错误：HTTP 403 AccessDenied "synchronous call not supported"
原因：`video-synthesis` 端点只支持异步
解决：加 Header `X-DashScope-Async: enable`
```

### 失败 2：SDK 老 schema
```
错误：InvalidParameter "Field required: input.media"
原因：SDK 1.25.21 发送的是 `input.img_url`（wanx2.1 老 schema）
      新模型 wan2.7-i2v 不认
解决：HTTP 直调，手工构造 `input.media[0]`
```

### 失败 3：media 字段名错
```
错误：InvalidParameter "Field required: input.media.0.url & type"
原因：试了 7 种 media key：`image / url / file / data / media_url / image_url / oss_url`
解决：必须用 `url` + `type`
```

### 失败 4：type 枚举值错
```
错误：InvalidParameter "Input should be 'first_frame'"
原因：试了 `image` 错
解决：枚举值是 `first_frame`（不是 `image`、不是 `first`、不是 `keyframe`）
```

### 失败 5：OSS 私有文件读不到
```
错误：Failed to download oss://... (x_oss_object_acl: private)
原因：API 端 fetch 私有 OSS 文件被 ACL 拦截
解决：加 Header `X-DashScope-OssResourceResolve: enable`
      这个 header 让 API 端内部用 STS 凭证自动签名读私有对象
```

### 失败 6：resolution 必须是 720P/1080P
```
错误：Input should be '1080P' or '720P': parameters.resolution
原因：填了 `480P`
解决：wan2.7-i2v 只支持 720P 和 1080P
```

### 失败 7：URL 段数错
```
错误：InvalidParameter "task can not be null"
原因：URL 用 3 段 `services/aigc/video-generation`，缺最后一段
解决：用 4 段 `services/aigc/video-generation/video-synthesis`
```

### 失败 8：parameters 里加 prompt
```
错误：参数解析错误或模型忽略 prompt
原因：把 prompt 放在 `parameters` 而不是 `input`
解决：prompt 必须在 `input` 里
```

---

## 完整成功 JSON（实测 2026-06-17 10:07）

### 请求
```json
{
  "model": "wan2.7-i2v",
  "input": {
    "media": [
      {
        "url": "oss://dashscope-instant/e68d4835ca4e167af31182e3efe2b073/2026-06-17/ae87d4f6-2f22-9290-a449-da65f9b652d4/visual_v003.png",
        "type": "first_frame"
      }
    ],
    "prompt": "镜头从角色背后缓推向前,角色转头看向镜头,表情从疑惑转为微笑,光线从背光转为正面柔光,保持角色面部特征和服装一致,电影感运镜,16:9构图",
    "function": "video-synthesis"
  },
  "parameters": {
    "duration": 5,
    "resolution": "720P",
    "ratio": "16:9",
    "seed": 12345
  }
}
```

### Headers
```
Authorization: Bearer sk-xxx
Content-Type: application/json
X-DashScope-Async: enable
X-DashScope-OssResourceResolve: enable
```

### 响应
```json
{
  "output": {
    "task_id": "2f25b285-2a4c-4da4-8c83-c7db1216cdbb",
    "task_status": "SUCCEEDED",
    "video_url": "https://dashscope-a717.oss-accelerate.aliyuncs.com/1d/ac/20260617/773ecfda/.../32692728-metadata_user_xxx.mp4?Expires=1781748463&Signature=...",
    "submit_time": "2026-06-17 10:07:08.686",
    "end_time": "2026-06-17 10:07:44.556"
  },
  "usage": {
    "duration": 5,
    "video_count": 1,
    "SR": 720
  }
}
```

---

## 性能与成本

- **生成时长**：~36 秒（5s 720P）
- **成本**：¥0.70 / clip
- **轮询频率**：每 5 秒一次
- **典型成功等待**：3-6 次轮询（15-30 秒）

---

## 重要心得

1. **SDK dashscope>=1.25.21** 才能找到 `wan2.7-i2v` 模型常量（**实测 SDK 仍不直接支持**，需 HTTP 直调）
2. **永远用 `check_and_upload_local`** 上传，**不要自己拼 OSS URL**
3. **`OssResourceResolve: enable` 是隐藏开关**——SDK 内部默认加（`video_synthesis.py` L347），HTTP 直调时必须手动加
4. **不需要图床**：OSS 私有 + Resolve header 是最快最稳的方案，**比公网图床（catbox/0x0.st/transfer.sh/file.io）都稳**
5. **video_url 5 分钟有效**：下载到本地后再处理

---

## 一行化命令

```python
# 一键生成
from scripts.video_provider import VideoProvider
v = VideoProvider()
result = v.generate(
    image_path="assets/shot/SH01_01/visual_v003.png",
    prompt="你的运镜描述 + 保持角色外观 + 16:9电影感",
    duration=5, resolution="720P", ratio="16:9", seed=12345,
)
print(result["output"]["video_url"])
```

`scripts/video_provider.py` 是生产级封装，已在 6 个 shot 上验证（6/6 成功）。