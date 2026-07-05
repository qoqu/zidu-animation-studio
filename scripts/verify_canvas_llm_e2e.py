# verify_canvas_llm_e2e.py — 模拟自渡画布"AI 一键生成"操作
# 直接 HTTP 调 v5 backend, 验证前端 1 选 preset + 4 字段 路径走通
# 后端 custom_http.doLLMChat 真发到 mock LLM
import json
import urllib.request
import urllib.parse
import urllib.error
import time
import sys
import io
import os

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

BACKEND = "http://localhost:8080"
MOCK_LLM = "http://localhost:8081"

def http(method, path, body=None, expect_json=True):
    url = BACKEND + path
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers['Content-Type'] = 'application/json; charset=utf-8'
    # 路径含中文用 quote
    quoted = path
    for seg in quoted.split('/'):
        if seg and not seg.startswith('{') and not seg.isascii():
            quoted = quoted.replace(seg, urllib.parse.quote(seg, safe=''))
    url = BACKEND + quoted
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            if not raw:
                return {}
            return json.loads(raw.decode('utf-8'))
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', errors='replace')
        print(f"  HTTP {e.code}: {body[:300]}")
        return None
    except Exception as e:
        print(f"  ERR: {e}")
        return None

def step(n, msg):
    print(f"\n=== Step {n}: {msg} ===")
    return n + 1

def main():
    n = 1
    n = step(n, "Health check")
    h = http("GET", "/healthz")
    print(f"  backend ok={h}")
    h2 = http("GET", "http://localhost:8081/healthz", )
    # 测 mock LLM
    import urllib.request as ur
    try:
        with ur.urlopen("http://localhost:8081/healthz", timeout=3) as r:
            print(f"  mock-llm ok={r.read().decode()}")
    except Exception as e:
        print(f"  mock-llm err: {e}")
        return

    n = step(n, "创建项目 (模拟自渡在画布新建项目)")
    p = http("POST", "/api/v1/projects/", {
        "title": "LLM E2E Test 2026-07-05",
        "description": "验证 custom_http LLM 路径"
    })
    if not p:
        print("  FAIL: 项目创建失败")
        return
    pid = p['id']
    print(f"  pid={pid}")

    n = step(n, "创建 episode_plan 节点 (LLM 节点, 走 custom_http 路径)")
    # script 节点走 4 阶段流水线 (忽略 api_preset); episode_plan 是纯 LLM
    n_script = http("POST", "/api/v1/nodes/", {
        "project_id": pid,
        "type": "episode_plan",
        "title": "剧本大纲",
        "metadata": {}
    })
    if not n_script:
        print("  FAIL: 节点创建失败")
        return
    nid = n_script['id']
    print(f"  episode_plan node id={nid}")

    n = step(n, "触发 generate — 用 custom-llm preset 模拟前端 handleGenerate")
    # 前端 handleGenerate 拼的 baseParams 完整传
    # **关键: 先 PATCH project 写 default_model_keys, workflow runner 才会读**
    import base64
    cfg_json = json.dumps({"api_url": f"{MOCK_LLM}/v1/chat/completions", "api_key": "sk-mock", "model": "mock-chat"})
    cfg_b64 = base64.b64encode(cfg_json.encode('utf-8')).decode('ascii')
    custom_llm_key = f"custom:llm:{cfg_b64}"
    print(f"  序列化 custom:llm:base64({cfg_json}) = {custom_llm_key[:80]}...")
    patch_body = {"default_model_keys": {"llm": custom_llm_key}}
    patched = http("PATCH", f"/api/v1/projects/{pid}", patch_body)
    if not patched:
        print("  FAIL: PATCH project 失败")
        return
    print(f"  ✅ project.default_model_keys.llm = {patched.get('default_model_keys', {}).get('llm', '')[:80]}...")
    body = {
        "model_key": "llm:mock:mock-chat",
        "prompt": "请写一段玄幻小说大纲,主角修仙",
        "params": {
            "api_preset": "custom-llm",
            "api_url": f"{MOCK_LLM}/v1/chat/completions",
            "api_key": "sk-mock",
            "model_id": "mock-chat",
            "request_mode": "llm_chat",
            "extra_json": json.dumps({"response_format": "json_object", "max_tokens": 4096, "temperature": 0.3}),
            "quality": "",
            "ratio": "",
        }
    }
    g = http("POST", f"/api/v1/nodes/{nid}/generate", body)
    if not g:
        print("  FAIL: generate 调用失败")
        return
    tid = g.get('id') or g.get('task_id') or g.get('task', {}).get('id')
    print(f"  task id={tid}")
    print(f"  task state={g.get('state')}")

    n = step(n, "轮询 task 完成")
    if tid:
        for i in range(30):
            time.sleep(2)
            t = http("GET", f"/api/v1/tasks/{tid}")
            if not t:
                continue
            state = t.get('state', '?')
            print(f"  poll {i+1}: state={state}, error={t.get('error','')[:80] if t.get('error') else ''}")
            if state in ('succeeded', 'failed', 'completed'):
                print(f"  最终状态: {state}")
                if t.get('output'):
                    out = t.get('output')
                    if isinstance(out, dict):
                        print(f"  output keys: {list(out.keys())[:10]}")
                        if 'text' in out:
                            print(f"  output.text 前 200: {str(out.get('text',''))[:200]}")
                break

    n = step(n, "检查 mock LLM 收到请求")
    log = ""
    log_path = "scripts/.mock_llm.log"
    try:
        with open(log_path, 'r', encoding='utf-8') as f:
            log = f.read()
    except FileNotFoundError:
        print(f"  log 文件不存在: {log_path}")
    if "POST /v1/chat/completions" in log:
        print("  ✅ mock LLM 收到 chat completions POST")
    else:
        print("  ❌ mock LLM 没收到请求")
        print(f"  完整 log:\n{log}")

if __name__ == "__main__":
    main()
