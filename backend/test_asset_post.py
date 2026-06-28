"""用 Python 直接 POST 验 v2"""
import urllib.request
import json

# 用 v1 测试项目 ID
import sqlite3
con = sqlite3.connect(r'D:\Desktop\zidu-animation-studio-v5\backend\data_v5\zidu.db')
cur = con.cursor()
pid = cur.execute("SELECT id FROM projects ORDER BY created_at DESC LIMIT 1").fetchone()[0]
print(f"project_id = {pid}")

# 用 character 节点
nid = cur.execute("SELECT id FROM nodes WHERE project_id=? AND type='character' ORDER BY created_at DESC LIMIT 1", (pid,)).fetchone()[0]
print(f"node_id = {nid}")

# POST v2
body = json.dumps({
    "project_id": pid,
    "node_id": nid,
    "type": "character",
    "asset_id": "C01",
    "version": 2,
    "state": "needs_user_review",
    "storage_key": "C01_v001.png",
    "prompt": "v2 test",
    "model": "qwen-image-plus",
    "mime_type": "image/png",
    "cost_rmb": 0.20,
}).encode("utf-8")
req = urllib.request.Request("http://127.0.0.1:8080/api/v1/assets", data=body, headers={"Content-Type": "application/json"})
try:
    with urllib.request.urlopen(req) as r:
        print(f"v2 status: {r.status}")
        print(r.read().decode("utf-8")[:200])
except urllib.error.HTTPError as e:
    print(f"v2 status: {e.code}")
    print(e.read().decode("utf-8"))
