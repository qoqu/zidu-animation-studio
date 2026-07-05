# verify_script_llm.py — 完整 script 节点 4 阶段流水线 E2E
# 验证: project.default_model_keys["llm"] = custom:llm:base64(json) → stage 0 真调 mock LLM
import json
import urllib.request
import urllib.parse
import urllib.error
import time
import sys
import io
import base64
import os

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

BACKEND = "http://localhost:8080"
MOCK_LLM = "http://localhost:8081"

def http(method, path, body=None):
    url = BACKEND + path
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode('utf-8')
        headers['Content-Type'] = 'application/json; charset=utf-8'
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
    n = step(n, "健康检查")
    h = http("GET", "/healthz")
    print(f"  backend ok={h}")

    n = step(n, "创建项目")
    p = http("POST", "/api/v1/projects/", {
        "title": "Script LLM E2E 2026-07-05",
        "description": "script 节点 4 阶段流水线真实 LLM 验证"
    })
    if not p:
        return
    pid = p['id']
    print(f"  pid={pid}")

    n = step(n, "创建 script 节点 (含 source_text)")
    n_script = http("POST", "/api/v1/nodes/", {
        "project_id": pid,
        "type": "script",
        "title": "小说原文",
        "metadata": {
            "source_text": "萧珩踏出玄冰宫。夜色如墨。星光如雪。"
        }
    })
    if not n_script:
        return
    nid = n_script['id']
    print(f"  script node id={nid}")

    n = step(n, "PATCH project 写 default_model_keys.llm = custom:llm:base64")
    cfg = {"api_url": f"{MOCK_LLM}/v1/chat/completions", "api_key": "sk-mock", "model": "mock-chat"}
    cfg_b64 = base64.b64encode(json.dumps(cfg, ensure_ascii=False).encode('utf-8')).decode('ascii')
    custom_key = f"custom:llm:{cfg_b64}"
    print(f"  custom:llm:base64 = {custom_key[:80]}...")
    patched = http("PATCH", f"/api/v1/projects/{pid}", {
        "default_model_keys": {"llm": custom_key}
    })
    if not patched:
        print("  FAIL PATCH")
        return
    stored = patched.get('default_model_keys', {}).get('llm', '')
    print(f"  ✅ 存储到 DB: ...{stored[-30:]}")

    n = step(n, "trigger generate on script node (4 阶段流水线)")
    body = {
        "model_key": "llm:mock:mock-chat",
        "prompt": "请按第N章切分小说",
        "params": {
            "api_preset": "custom-llm",
            "api_url": f"{MOCK_LLM}/v1/chat/completions",
            "api_key": "sk-mock",
            "model_id": "mock-chat",
            "request_mode": "llm_chat",
            "source_text": "萧珩踏出玄冰宫。夜色如墨。星光如雪。",
            "extra_json": json.dumps({"response_format": "json_object", "max_tokens": 4096, "temperature": 0.3}),
        }
    }
    g = http("POST", f"/api/v1/nodes/{nid}/generate", body)
    if not g:
        return
    tid = g.get('id') or g.get('task_id')
    print(f"  task id={tid}, state={g.get('state')}")

    n = step(n, "轮询 task")
    for i in range(60):
        time.sleep(2)
        t = http("GET", f"/api/v1/tasks/{tid}")
        if not t:
            continue
        state = t.get('state', '?')
        err = t.get('error', '')
        if err:
            err = err[:120]
        print(f"  poll {i+1}: state={state}, error={err}")
        if state in ('succeeded', 'failed', 'completed'):
            print(f"  最终: {state}")
            print(f'RAW TASK: {json.dumps(t, ensure_ascii=False)[:2000]}');
            if t.get('output'):
                out = t.get('output')
                if isinstance(out, dict):
                    keys = list(out.keys())[:10]
                    print(f"  output keys: {keys}")
                    if 'text' in out:
                        print(f"  output.text[:200]: {str(out['text'])[:200]}")
                    if 'data' in out:
                        d = out['data']
                        if isinstance(d, dict):
                            print(f"  output.data keys: {list(d.keys())[:10]}")
                            for k, v in d.items():
                                if isinstance(v, (list, dict)):
                                    print(f"    data.{k}: type={type(v).__name__} len={len(v) if hasattr(v,'__len__') else 'N/A'}")
                                    if isinstance(v, list) and len(v) > 0 and isinstance(v[0], dict):
                                        print(f"      item[0] keys: {list(v[0].keys())[:10]}")
                                        for kk, vv in v[0].items():
                                            print(f"        {kk} = {str(vv)[:80]}")
                                else:
                                    print(f"    data.{k} = {str(v)[:80]}")
                    if 'gate' in out or 'gate_result' in out or 'gateResult' in out:
                        gr = out.get('gate') or out.get('gate_result') or out.get('gateResult')
                        print(f"  GATE: {gr}")
            break

    n = step(n, "检查 mock LLM 是否收到请求")
    log_path = "scripts/.mock_llm.log"
    log = ""
    try:
        with open(log_path, 'r', encoding='utf-8') as f:
            log = f.read()
    except FileNotFoundError:
        pass
    if "POST /v1/chat/completions" in log:
        count = log.count("POST /v1/chat/completions")
        print(f"  ✅ mock LLM 收到 {count} 次 chat completions POST")
    else:
        print("  ❌ mock LLM 没收到请求")

if __name__ == "__main__":
    main()
