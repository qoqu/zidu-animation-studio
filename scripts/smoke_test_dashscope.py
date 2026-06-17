# smoke_test_dashscope.py — 测试百炼 API 是否可用（qwen-image-plus）
import json
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)
import os
import ssl
import urllib.request
import sys

API_KEY = os.environ.get("DASHSCOPE_API_KEY")
if not API_KEY:
    API_KEY = os.environ.get("OPENAI_API_KEY")
if not API_KEY:
    print("ERROR: DASHSCOPE_API_KEY 环境变量未设置")
    print("请设置: $env:DASHSCOPE_API_KEY='sk-xxx'")
    sys.exit(1)

MODEL = "qwen-image-plus-2026-01-09"
URL = "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation"

# qwen-image-plus 仅支持固定尺寸: 1664*928 (16:9), 1472*1104 (4:3),
# 1328*1328 (1:1), 1104*1472 (3:4), 928*1664 (9:16)
SIZE = "1664*928"  # 默认 16:9

print(f"model: {MODEL}")
print(f"url: {URL}")
print(f"size: {SIZE}")

payload = {
    "model": MODEL,
    "input": {
        "messages": [
            {
                "role": "user",
                "content": [
                    {"text": "A simple red circle on white background"}
                ]
            }
        ]
    },
    "parameters": {
        "size": SIZE
    }
}

data = json.dumps(payload).encode("utf-8")
ctx = ssl._create_unverified_context()
req = urllib.request.Request(
    URL,
    data=data,
    headers={
        "Authorization": f"Bearer {API_KEY}",
        "Content-Type": "application/json"
    },
    method="POST"
)

try:
    with urllib.request.urlopen(req, timeout=120, context=ctx) as resp:
        body = json.loads(resp.read())
        choices = body.get("output", {}).get("choices", [])
        if choices:
            content = choices[0].get("message", {}).get("content", [])
            for item in content:
                if "image" in item:
                    img_url = item["image"]
                    print(f"OK - Image URL (first 80): {img_url[:80]}")
                    sys.exit(0)
            print(f"WARN - no image in response: {json.dumps(body, ensure_ascii=False)[:200]}")
        else:
            print(f"WARN - no choices: {json.dumps(body, ensure_ascii=False)[:200]}")
        sys.exit(1)
except urllib.request.HTTPError as e:
    err = e.read().decode("utf-8", errors="replace")[:400]
    print(f"HTTP {e.code}: {err}")
    sys.exit(1)
except Exception as e:
    print(f"ERROR: {type(e).__name__}: {e}")
    sys.exit(1)
