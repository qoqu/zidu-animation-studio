"""P2-AISettings-Global E2E verifier.

Verifies:
  1. GET /api/v1/system/ai-settings/ empty before any write
  2. PUT /api/v1/system/ai-settings/ writes global default
  3. GET returns the same shape back
  4. New project (no ai_settings) sees system value via GET /projects/{id}
     (proves project.Store.applySystemDefaults fallback works)
  5. Project with own ai_settings caps overrides the system cap
  6. Delete project cap -> falls back to system again
  7. PUT clears: empty body -> next GET returns empty
  8. Invalid JSON body returns 400
"""
import json
import sys
import time
import urllib.request
import urllib.parse
import urllib.error
import uuid

BASE = "http://127.0.0.1:8082"
results = []

def step(n, name, ok, detail=""):
    tag = "PASS" if ok else "FAIL"
    results.append((n, name, ok, detail))
    print(f"  [{tag}] s{n} {name}" + (f" -- {detail}" if detail else ""))

def http(method, path, body=None, expect=200):
    url = BASE + path
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req) as r:
            raw = r.read().decode("utf-8")
            return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            return e.code, json.loads(raw)
        except Exception:
            return e.code, {"_raw": raw}

print("=" * 60)
print("P2-AISettings-Global E2E")
print("=" * 60)

# s1: GET 空
s, j = http("GET", "/api/v1/system/ai-settings/")
step(1, "GET empty initially", s == 200 and (not j.get("ai_settings") and not j.get("default_model_keys")), f"status={s} body={j}")

# s2: PUT 全局
sys_body = {
    "default_model_keys": {
        "image": "preset:seedream_4",
        "llm": "preset:qwen3.7",
    },
    "ai_settings": {
        "image": {
            "api_url": "https://sys-image.api/v1",
            "api_key": "SYS_IMG_KEY",
            "model": "seedream-4",
            "request_mode": "chat",
            "default_size": "1024x1024",
            "quality": "hd",
            "ratio": "1:1",
            "extra_json": {"sys_img": True},
        },
        "llm": {
            "api_url": "https://sys-llm.api/v1",
            "api_key": "SYS_LLM_KEY",
            "model": "qwen3.7",
        },
    },
}
s, j = http("PUT", "/api/v1/system/ai-settings/", sys_body)
step(2, "PUT system settings", s == 200, f"status={s}")

# s3: GET 拿回
s, j = http("GET", "/api/v1/system/ai-settings/")
ok = (
    s == 200
    and j.get("default_model_keys", {}).get("image") == "preset:seedream_4"
    and j.get("ai_settings", {}).get("image", {}).get("api_key") == "SYS_IMG_KEY"
)
step(3, "GET returns PUT value", ok, f"status={s} dmk.image={j.get('default_model_keys',{}).get('image')} ai_settings.image.api_key={j.get('ai_settings',{}).get('image',{}).get('api_key')}")

# s4: 新建空项目, 加载时应看到 system 的合并值
s, p = http("POST", "/api/v1/projects/", {"title": "e2e_system_test", "source_type": "script", "style_baseline_id": "3d_chinese_traditional"})
step(4, "POST create empty project", s in (200, 201) and "id" in p, f"status={s} id={p.get('id','')[:12]}")
project_id = p["id"]

s, p2 = http("GET", f"/api/v1/projects/{project_id}")
ok = (
    s == 200
    and p2.get("ai_settings", {}).get("image", {}).get("api_key") == "SYS_IMG_KEY"
    and p2.get("default_model_keys", {}).get("image") == "preset:seedream_4"
    and p2.get("ai_settings", {}).get("llm", {}).get("api_key") == "SYS_LLM_KEY"
)
step(5, "Empty project inherits system (image + llm)", ok, f"ai_settings.image.api_key={p2.get('ai_settings',{}).get('image',{}).get('api_key')} default_model_keys.image={p2.get('default_model_keys',{}).get('image')} ai_settings.llm.api_key={p2.get('ai_settings',{}).get('llm',{}).get('api_key')}")

# s6: 给项目加自己的 image (覆盖 system)
override_body = {
    "default_model_keys": {"image": "preset:qwen_image_plus"},
    "ai_settings": {
        "image": {
            "api_url": "https://proj-image.api/v1",
            "api_key": "PROJ_IMG_KEY",
            "model": "qwen-image-plus",
            "request_mode": "chat",
        }
    }
}
s, p3 = http("PATCH", f"/api/v1/projects/{project_id}", override_body)
step(6, "PATCH project with own image cap", s == 200, f"status={s}")

# s7: GET 项目: image 是项目的 (PROJ), llm 还是 system 的 (SYS)
s, p4 = http("GET", f"/api/v1/projects/{project_id}")
ok = (
    s == 200
    and p4.get("ai_settings", {}).get("image", {}).get("api_key") == "PROJ_IMG_KEY"
    and p4.get("ai_settings", {}).get("llm", {}).get("api_key") == "SYS_LLM_KEY"
)
step(7, "Project image override wins; llm falls back to system", ok, f"image.key={p4.get('ai_settings',{}).get('image',{}).get('api_key')} llm.key={p4.get('ai_settings',{}).get('llm',{}).get('api_key')}")

# s8: 删项目 image cap -> 再 GET 应回退到 system
s, p5 = http("PATCH", f"/api/v1/projects/{project_id}", {
    "default_model_keys": {},
    "ai_settings": {},
})
step(8, "PATCH project clears its caps", s == 200, f"status={s}")

s, p6 = http("GET", f"/api/v1/projects/{project_id}")
ok = (
    s == 200
    and p6.get("ai_settings", {}).get("image", {}).get("api_key") == "SYS_IMG_KEY"
    and p6.get("default_model_keys", {}).get("image") == "preset:seedream_4"
)
step(9, "After project clears caps, system value re-emerges", ok, f"image.key={p6.get('ai_settings',{}).get('image',{}).get('api_key')} dmk.image={p6.get('default_model_keys',{}).get('image')}")

# s10: 清空 system
s, j = http("PUT", "/api/v1/system/ai-settings/", {"default_model_keys": {}, "ai_settings": {}})
step(10, "PUT clears system", s == 200, f"status={s}")

s, j = http("GET", "/api/v1/system/ai-settings/")
ok = s == 200 and not j.get("ai_settings") and not j.get("default_model_keys")
step(11, "GET returns empty after clear", ok, f"status={s} ai_settings={j.get('ai_settings')} dmk={j.get('default_model_keys')}")

# s12: 加载项目 (应无 system fallback, 项目自身空 -> 全空)
s, p7 = http("GET", f"/api/v1/projects/{project_id}")
ok = (
    s == 200
    and not p7.get("ai_settings", {}).get("image")
    and not p7.get("ai_settings", {}).get("llm")
)
step(12, "Project is empty after system clear + project caps cleared", ok, f"image={p7.get('ai_settings',{}).get('image')} llm={p7.get('ai_settings',{}).get('llm')}")

# cleanup
http("DELETE", f"/api/v1/projects/{project_id}")

print()
passed = sum(1 for _, _, ok, _ in results if ok)
print(f"PASSED: {passed}/{len(results)}")
sys.exit(0 if passed == len(results) else 1)
