#!/usr/bin/env python3
"""验证 V4 预设工作流端到端:
1. 创建项目
2. apply-template (v4_full_pipeline) → 19 节点 + 26 边
3. 找 script 节点
4. POST /nodes/{script_id}/generate 带 source_text
5. 轮询 task 状态
"""
import sys, json, time, urllib.request, urllib.error

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

BASE = "http://localhost:8082/api/v1"

def http(method, path, body=None):
    url = BASE + path
    data = json.dumps(body).encode("utf-8") if body else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode("utf-8")
            return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8")
        try:
            return e.code, json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            return e.code, {"_raw": raw[:500]}

def main():
    print("=== V4 预设工作流端到端验证 ===")

    # Step 1: 创建项目
    print("\n[1] 创建项目...")
    code, resp = http("POST", "/projects", {"title": "preset_e2e_test"})
    print(f"  -> {code}: {resp.get('id', resp)}")
    assert code in (200, 201), f"创建项目失败: {code}"
    pid = resp["id"]
    print(f"  project_id: {pid}")

    # Step 2: apply-template
    print("\n[2] apply-template (v4_full_pipeline)...")
    code, resp = http("POST", f"/projects/{pid}/apply-template", {
        "template_id": "v4_full_pipeline",
        "origin_x": 0,
        "origin_y": 0,
    })
    print(f"  -> {code}")
    assert code == 200, f"apply-template 失败: {code}"
    nodes = resp.get("nodes", [])
    conns = resp.get("connections", [])
    print(f"  nodes: {len(nodes)}, connections: {len(conns)}")
    assert len(nodes) == 19, f"期望 19 节点, 实际 {len(nodes)}"
    assert len(conns) == 26, f"期望 26 边, 实际 {len(conns)}"

    # Step 3: 找 script 节点
    script_node = next((n for n in nodes if n["type"] == "script"), None)
    assert script_node, "没找到 script 节点!"
    print(f"\n[3] script 节点: {script_node['id']} (title={script_node['title']})")

    # Step 4: Generate.start 带 source_text
    print("\n[4] POST /nodes/{script_id}/generate...")
    source_text = "萧珩站在玄冰宫论道台上，手中握着留音玉简，目光如电扫过台下众人。他知道，今天这场辩论，不仅关乎器道宗的颜面，更关乎那洞府中隐藏了千年的秘密。柳如烟在人群中微微皱眉，她第一次见到这个来自边陲的年轻人，却莫名觉得他身上有种说不清的熟悉感。"
    code, resp = http("POST", f"/nodes/{script_node['id']}/generate", {
        "prompt": "",
        "params": {"source_text": source_text},
    })
    print(f"  -> {code}: {resp}")
    assert code == 200, f"generate 失败: {code}"
    task_id = resp.get("id")
    print(f"  task_id: {task_id}")

    # Step 5: 轮询 task
    print("\n[5] 轮询任务状态...")
    for i in range(30):
        time.sleep(2)
        code, resp = http("GET", f"/tasks/{task_id}")
        state = resp.get("state", "?")
        progress = resp.get("progress", 0)
        error = resp.get("error", "")
        print(f"  [{i+1}] state={state} progress={progress}% error={error[:80]}")
        if state in ("succeeded", "failed"):
            break

    # Step 6: 验证 spawn 的子节点
    print("\n[6] 检查画布上的节点...")
    code, resp = http("GET", f"/nodes?project_id={pid}")
    all_nodes = resp.get("nodes", [])
    print(f"  总节点数: {len(all_nodes)}")
    by_type = {}
    for n in all_nodes:
        by_type[n["type"]] = by_type.get(n["type"], 0) + 1
    print(f"  按类型: {by_type}")

    if state == "succeeded":
        print("\n✅ 端到端验证通过!")
    else:
        print(f"\n⚠ 任务最终状态: {state}")
        if error:
            print(f"  error: {error}")

    # 清理: 删除项目
    print("\n[7] 清理项目...")
    code, resp = http("DELETE", f"/projects/{pid}")
    print(f"  -> {code}")

if __name__ == "__main__":
    main()
