"""
2026-07-13 P1-HistoryExt: 验证 conns/assets 也进 undo 栈.

测试矩阵:
  C1: 创建 connection → 记录 create_connection
  C2: 删除 connection → 记录 delete_connection
  C3: undo C2 → 复原 (recreateConnection)
  C4: redo C2 → 重新删除 (client-driven, 这里只验 cursor)

  A1: 创建 asset → 记录 create_asset
  A2: 更新 asset (state: draft→approved) → 记录 update_asset
  A3: undo A2 → state 复原
  A4: 删除 asset → 记录 delete_asset
  A5: undo A4 → asset 复原 (recreateAsset)
  A6: undo A1 → asset 消失

通过标准: history 栈正确反映每一步, undo/redo 之后数据库 state 与预期一致.
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8082"


def http(method, path, body=None, expect=None):
    url = f"{BASE}{urllib.parse.quote(path, safe=':/?&=')}"
    headers = {"Content-Type": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read()
            code = resp.status
    except urllib.error.HTTPError as e:
        raw = e.read()
        code = e.code
    if not raw:
        return code, {}
    try:
        return code, json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError:
        return code, {"_raw": raw.decode("utf-8", errors="replace")[:200]}


def step(n, name):
    print(f"\n=== Step {n}: {name} ===", flush=True)


def assert_eq(got, want, label):
    ok = got == want
    icon = "✓" if ok else "✗"
    print(f"  {icon} {label}: got={got!r} want={want!r}", flush=True)
    if not ok:
        global FAILED
        FAILED += 1


def assert_in(needle, hay, label):
    ok = needle in hay
    icon = "✓" if ok else "✗"
    print(f"  {icon} {label}: {needle!r} {'in' if ok else 'NOT in'} {str(hay)[:120]!r}", flush=True)
    if not ok:
        global FAILED
        FAILED += 1


FAILED = 0


def main():
    # ---- 准备: 新建项目 + 1 个源节点 (连线需要两端 node) ----
    step(0, "setup: project + 1 source node")
    _, proj = http("POST", "/api/v1/projects", {
        "title": f"d-history-ext-{int(time.time())}",
        "name": f"d-history-ext-{int(time.time())}",
        "origin_type": "manual",
    })
    pid = proj.get("id") or proj.get("project", {}).get("id")
    assert_in(pid or "", str(proj), "project id present")
    if not pid:
        print("FATAL: cannot create project", flush=True)
        return 1

    _, nodeA = http("POST", f"/api/v1/nodes?project_id={pid}", {
        "project_id": pid, "type": "character", "title": "srcA",
        "position": {"x": 0, "y": 0}, "size": {"width": 200, "height": 100},
    })
    _, nodeB = http("POST", f"/api/v1/nodes?project_id={pid}", {
        "project_id": pid, "type": "character", "title": "srcB",
        "position": {"x": 280, "y": 0}, "size": {"width": 200, "height": 100},
    })
    srcA = nodeA.get("id") or nodeA.get("node", {}).get("id")
    srcB = nodeB.get("id") or nodeB.get("node", {}).get("id")
    print(f"  srcA={srcA} srcB={srcB}", flush=True)

    # ---- C1: 创建 connection ----
    step("C1", "create connection → expect ActionCreateConnection in history")
    _, conn = http("POST", "/api/v1/connections", {
        "project_id": pid, "from_node_id": srcA, "to_node_id": srcB,
        "from_port": "output", "to_port": "input", "connection_type": "data_flow",
    })
    cid = conn.get("id") or conn.get("connection", {}).get("id")
    print(f"  conn id={cid}", flush=True)

    _, h_view = http("GET", f"/api/v1/projects/{pid}/history")
    actions = h_view.get("undo", h_view.get("stack", []))
    types = [a.get("action_type") for a in actions]
    print(f"  history types (newest first): {types}", flush=True)
    assert_in("create_connection", types, "create_connection recorded")

    # ---- C2: 删除 connection ----
    step("C2", "delete connection → expect ActionDeleteConnection in history")
    code, _ = http("DELETE", f"/api/v1/connections/{cid}")
    assert_eq(code, 204, "DELETE connection 204")

    _, h_view = http("GET", f"/api/v1/projects/{pid}/history")
    types = [a.get("action_type") for a in h_view.get("undo", h_view.get("stack", []))]
    print(f"  history types: {types}", flush=True)
    assert_eq(types[0], "delete_connection", "delete_connection is top")

    # ---- C3: undo C2 → 复原 conn ----
    step("C3", "undo → expect connection recreated")
    _, und = http("POST", f"/api/v1/projects/{pid}/history/undo")
    print(f"  undo response keys: {list(und.keys())[:8]}", flush=True)
    _, check = http("GET", f"/api/v1/connections?project_id={pid}")
    ids = [c.get("id") for c in check.get("connections", [])]
    assert_in(cid, ids, "recreated connection present")

    # ---- A1: 创建 asset ----
    step("A1", "create asset → expect ActionCreateAsset in history")
    _, ast = http("POST", "/api/v1/assets", {
        "project_id": pid, "node_id": srcA, "type": "image", "asset_id": f"a-{int(time.time())}",
        "storage_key": f"assets/test/{cid}.png", "prompt": "p", "model": "m",
    })
    aid = ast.get("id") or ast.get("asset", {}).get("id")
    print(f"  asset id={aid}", flush=True)

    _, h_view = http("GET", f"/api/v1/projects/{pid}/history")
    types = [a.get("action_type") for a in h_view.get("undo", h_view.get("stack", []))]
    print(f"  history types: {types}", flush=True)
    assert_in("create_asset", types, "create_asset recorded")

    # ---- A2: 更新 asset (state: draft → approved) ----
    step("A2", "update asset state → expect ActionUpdateAsset in history")
    _, upd = http("PATCH", f"/api/v1/assets/{aid}", {
        "state": "approved",
    })
    print(f"  new state={upd.get('state')}", flush=True)

    _, h_view = http("GET", f"/api/v1/projects/{pid}/history")
    types = [a.get("action_type") for a in h_view.get("undo", h_view.get("stack", []))]
    print(f"  history types: {types}", flush=True)
    assert_eq(types[0], "update_asset", "update_asset is top")

    # ---- A3: undo A2 → state 回到 draft ----
    step("A3", "undo update_asset → state 回到 draft")
    _, und = http("POST", f"/api/v1/projects/{pid}/history/undo")
    print(f"  undo response keys: {list(und.keys())[:8]}", flush=True)
    _, check = http("GET", f"/api/v1/assets/{aid}")
    assert_eq(check.get("state"), "draft", "state restored to draft")

    # ---- A4: 删除 asset ----
    step("A4", "delete asset → expect ActionDeleteAsset in history")
    code, _ = http("DELETE", f"/api/v1/assets/{aid}")
    assert_eq(code, 204, "DELETE asset 204")

    _, h_view = http("GET", f"/api/v1/projects/{pid}/history")
    types = [a.get("action_type") for a in h_view.get("undo", h_view.get("stack", []))]
    print(f"  history types: {types}", flush=True)
    assert_eq(types[0], "delete_asset", "delete_asset is top")

    # ---- A5: undo A4 → asset 复原 ----
    step("A5", "undo delete_asset → asset 复原 (recreateAsset)")
    _, und = http("POST", f"/api/v1/projects/{pid}/history/undo")
    print(f"  undo response keys: {list(und.keys())[:8]}", flush=True)
    _, check = http("GET", f"/api/v1/assets/{aid}")
    assert_eq(check.get("id"), aid, "asset id matches")
    assert_eq(check.get("project_id"), pid, "asset project_id matches")

    # ---- A6: undo A1 → asset 消失 ----
    step("A6", "undo create_asset → asset 消失")
    _, und = http("POST", f"/api/v1/projects/{pid}/history/undo")
    code, _ = http("GET", f"/api/v1/assets/{aid}")
    assert_eq(code, 404, "asset gone (404)")

    # ---- 收尾 ----
    print(f"\n=== 总结 ===\nFAILED = {FAILED}", flush=True)
    return 0 if FAILED == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
