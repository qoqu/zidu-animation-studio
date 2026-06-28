import json, urllib.request, sys, uuid

BASE = "http://localhost:8080/api/v1"

def http(method, path, body=None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method,
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req) as r:
            raw = r.read().decode("utf-8")
            return r.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))

def step(label, status, expected, body):
    ok = status == expected
    mark = "OK " if ok else "FAIL"
    print(f"[{mark}] {label}: status={status} (expect {expected})")
    if not ok or "--verbose" in sys.argv:
        print(f"      body: {json.dumps(body, ensure_ascii=False, indent=2)[:600]}")
    return ok

print("=== v5.0 端到端: Project → Node → Connection → Asset → 状态机 ===\n")

# 1. Project
status, p = http("POST", "/projects", {
    "title": "重生后我成了前夫的后妈",
    "description": "v5.0 端到端测试",
    "source_type": "novel",
    "source_ref": "qingchun_fuhou_fuhou/原著.txt",
    "style_baseline_id": "3d_chinese_traditional"
})
ok1 = step("1) POST /projects", status, 201, p)
PID = p["id"]
print(f"      -> project_id = {PID}\n")

# 2. 3 个 Node: style_baseline, script, character
status, n1 = http("POST", "/nodes", {
    "project_id": PID, "type": "style_baseline",
    "title": "美术基底: 3D 国风传统", "position": {"x": 100, "y": 100}, "size": {"width": 220, "height": 100}
})
ok2 = step("2a) POST /nodes (style_baseline)", status, 201, n1)
N1 = n1["id"]

status, n2 = http("POST", "/nodes", {
    "project_id": PID, "type": "script",
    "title": "EP01 断情决裂", "position": {"x": 400, "y": 100}, "size": {"width": 200, "height": 100}
})
ok3 = step("2b) POST /nodes (script)", status, 201, n2)
N2 = n2["id"]

status, n3 = http("POST", "/nodes", {
    "project_id": PID, "type": "character",
    "title": "C01 林晓琳", "position": {"x": 700, "y": 100}, "size": {"width": 200, "height": 100},
    "metadata": {"role": "女主", "baseline_locked": "3d_chinese_traditional"}
})
ok4 = step("2c) POST /nodes (character)", status, 201, n3)
N3 = n3["id"]

# 2d. 错类型
status, n_err = http("POST", "/nodes", {"project_id": PID, "type": "invalid_type", "title": "x"})
ok_err = step("2d) POST /nodes (invalid type 应 400)", status, 400, n_err)

# 3. 2 个 Connection
status, c1 = http("POST", "/connections", {
    "project_id": PID, "from_node_id": N1, "to_node_id": N2,
    "from_port": "style_baseline", "to_port": "input",
    "connection_type": "data_flow"
})
ok5 = step("3a) POST /connections (style → script)", status, 201, c1)
C1 = c1["id"]

status, c2 = http("POST", "/connections", {
    "project_id": PID, "from_node_id": N2, "to_node_id": N3,
    "connection_type": "dependency"
})
ok6 = step("3b) POST /connections (script → character)", status, 201, c2)
C2 = c2["id"]

# 3c. 自环错
status, c_err = http("POST", "/connections", {
    "project_id": PID, "from_node_id": N1, "to_node_id": N1, "connection_type": "data_flow"
})
ok_cerr = step("3c) POST /connections (自环 应 400)", status, 400, c_err)

# 4. 2 个 Asset
status, a1 = http("POST", "/assets", {
    "project_id": PID, "node_id": N3, "type": "character",
    "asset_id": "C01",
    "storage_key": "assets/character/C01/v001.png",
    "prompt": "女角色四视图设定图，3D渲染风格...",
    "model": "qwen-image-plus"
})
ok7 = step("4a) POST /assets (character v001)", status, 201, a1)
A1 = a1["id"]

status, a2 = http("POST", "/assets", {
    "project_id": PID, "type": "scene", "asset_id": "S01",
    "storage_key": "assets/scene/S01/v001.png",
    "prompt": "沈家别墅后院 16:9 全景图",
    "model": "qwen-image-plus"
})
ok8 = step("4b) POST /assets (scene v001)", status, 201, a2)
A2 = a2["id"]

# 5. 状态机测试
# 5a. draft → needs_user_review (合法)
status, st1 = http("PATCH", f"/assets/{A1}", {"state": "needs_user_review"})
ok9 = step("5a) PATCH /assets state draft→needs_user_review", status, 200, st1)

# 5b. needs_user_review → approved (合法)
status, st2 = http("PATCH", f"/assets/{A1}", {"state": "approved"})
ok10 = step("5b) PATCH /assets state needs_user_review→approved", status, 200, st2)

# 5c. approved → draft (非法)
status, st3 = http("PATCH", f"/assets/{A1}", {"state": "draft"})
ok11 = step("5c) PATCH /assets state approved→draft (应 400)", status, 400, st3)

# 5d. 状态机 A2 draft → approved 直接 (合法)
status, st4 = http("PATCH", f"/assets/{A2}", {"state": "approved"})
ok12 = step("5d) PATCH /assets state draft→approved (合法)", status, 200, st4)

# 6. 列表
status, lst = http("GET", f"/nodes?project_id={PID}")
ok13 = step("6a) GET /projects/{id}/nodes (列表)", status, 200, lst)
print(f"      -> {len(lst.get('nodes', []))} nodes")

status, conn_lst = http("GET", f"/connections?project_id={PID}")
ok14 = step("6b) GET /projects/{id}/connections (列表)", status, 200, conn_lst)
print(f"      -> {len(conn_lst.get('connections', []))} connections")

status, asset_lst = http("GET", f"/assets?project_id={PID}")
ok15 = step("6c) GET /projects/{id}/assets (列表)", status, 200, asset_lst)
print(f"      -> {len(asset_lst.get('assets', []))} assets")

# 7. 版本查询
status, ver_lst = http("GET", f"/assets?project_id={PID}&asset_id=C01")
ok16 = step("7) GET /projects/{id}/assets?asset_id=C01 (版本)", status, 200, ver_lst)
print(f"      -> C01 共有 {len(ver_lst.get('assets', []))} 个版本")

# 8. 删除测试
status, _ = http("DELETE", f"/nodes/{N1}")
ok17 = step("8a) DELETE /nodes/{id}", status, 204, None)
# N1 删了 → C1 关联该节点的外键应级联删
status, conn_after = http("GET", f"/connections?project_id={PID}")
ok18 = step("8b) DELETE 后 connections 级联", status, 200, conn_after)
remaining = [c for c in conn_after.get('connections', []) if c['from_node_id'] == N1 or c['to_node_id'] == N1]
print(f"      -> 仍含 N1 关联的 connection: {len(remaining)} (期望 0)")

# 9. 清理
status, _ = http("DELETE", f"/projects/{PID}")
ok19 = step("9) DELETE /projects/{id} (级联清理)", status, 204, None)

all_ok = all([ok1, ok2, ok3, ok4, ok_err, ok5, ok6, ok_cerr, ok7, ok8, ok9, ok10, ok11, ok12, ok13, ok14, ok15, ok16, ok17, ok18, ok19])
print(f"\n=== {'ALL OK' if all_ok else 'SOME FAILED'} === ({sum([ok1,ok2,ok3,ok4,ok_err,ok5,ok6,ok_cerr,ok7,ok8,ok9,ok10,ok11,ok12,ok13,ok14,ok15,ok16,ok17,ok18,ok19])}/21 passed)")
sys.exit(0 if all_ok else 1)
