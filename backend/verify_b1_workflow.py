"""B1 workflow 端到端验证: 创建 project → 4 stage 串联跑 → 看 state"""
import json
import sys
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8080/api/v1"
PASS = "✅"
FAIL = "❌"
failures = []


def call(method, path, body=None, expect_status=200):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json; charset=utf-8"} if data else {},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            status = r.status
            raw = r.read()
    except urllib.error.HTTPError as e:
        status = e.code
        raw = e.read()
    text = raw.decode("utf-8", errors="replace")
    if status != expect_status:
        failures.append(f"{method} {path} expected {expect_status} got {status}: {text[:200]}")
        print(f"  {FAIL} {method} {path} -> {status} body: {text[:200]}")
        return None
    if not text:
        return {}
    try:
        return json.loads(text)
    except Exception:
        return text


def must(name, cond, detail=""):
    if cond:
        print(f"  {PASS} {name} {detail}")
    else:
        failures.append(name)
        print(f"  {FAIL} {name} {detail}")


def main():
    print("=== Step 1: healthz ===")
    r = urllib.request.urlopen("http://127.0.0.1:8080/healthz", timeout=5)
    must("healthz", r.status == 200, f"status={r.status}")

    print("=== Step 2: list stages (4 expected) ===")
    r = call("GET", "/workflow/stages")
    stages = r.get("stages", [])
    must("stages count == 4", len(stages) == 4, f"got {len(stages)}")
    stage_ids = {s["id"] for s in stages}
    must("has stage_0", "stage_0" in stage_ids)
    must("has stage_0_5", "stage_0_5" in stage_ids)
    must("has stage_1", "stage_1" in stage_ids)
    must("has stage_2", "stage_2" in stage_ids)

    print("=== Step 3: create project (201) ===")
    proj = call("POST", "/projects", {"title": "B1 verify", "description": "test", "source_type": "novel"}, expect_status=201)
    pid = proj["id"]
    must("project created", pid is not None, f"id={pid}")

    print("=== Step 4: run stage_0 (no source_text => fail) ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0", {}, expect_status=200)
    run = r["run"]
    must("stage_0 fail without source_text", run["state"] == "failed", f"state={run['state']}")
    must("error mentions source_text", "source_text" in run.get("error", ""))

    print("=== Step 5: run stage_0 (with multi-chapter source_text) ===")
    source_text = """第一章 落魄少年

萧珩本是玄冰宫外门弟子，三岁测出废灵根，从此受尽冷眼。

第二章 偶得传承

萧珩在山洞中发现一处密室，意外得到上古器道宗残卷。

第三章 拜入器宗

伊莎贝拉夫人收萧珩为徒，开始在器道宗修炼。

第四章 洞府被改

萧珩发现自己的洞府被改过，三道阵眼被改动了一道。洞中石案上横陈一柄残剑，旁边搁着一面玉镜，镜面映出幽冷光。
"""
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0",
             {"params": {"source_text": source_text}}, expect_status=200)
    run = r["run"]
    must("stage_0 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    must("stage_0 has segments", "segments" in out["data"])
    segs = out["data"]["segments"]
    must("stage_0 split into 4 episodes", len(segs) == 4, f"got {len(segs)}")
    gate = json.loads(run["gate_json"])
    must("stage_0 gate passed", gate["pass"], f"score={gate['score']}")
    must("stage_0 gate score 100", gate["score"] == 100, f"score={gate['score']}")

    print("=== Step 6: run stage_0_5 ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0_5", {}, expect_status=200)
    run = r["run"]
    must("stage_0_5 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    plans = out["data"]["episode_plans"]
    must("stage_0_5 produced 4 plans", len(plans) == 4)
    must("each plan has 3 beats", all(len(p["beats"]) == 3 for p in plans))
    gate = json.loads(run["gate_json"])
    must("stage_0_5 gate passed", gate["pass"], f"score={gate['score']}")

    print("=== Step 7: run stage_1 ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_1", {}, expect_status=200)
    run = r["run"]
    must("stage_1 succeeded", run["state"] == "succeeded")
    out = json.loads(run["output_json"])
    spec = out["data"]["project_spec"]
    must("spec has 4 episodes", spec["total_episodes"] == 4)
    must("spec budget 24 RMB", abs(spec["budget_rmb"] - 24.0) < 0.01, f"budget={spec['budget_rmb']}")
    must("spec has model_choices", "model_choices" in spec)
    must("spec has risk_level", spec["risk_level"] == "low", f"risk={spec['risk_level']}")
    gate = json.loads(run["gate_json"])
    must("stage_1 gate passed", gate["pass"], f"score={gate['score']}")

    print("=== Step 8: run stage_2 ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_2", {}, expect_status=200)
    run = r["run"]
    must("stage_2 succeeded", run["state"] == "succeeded")
    out = json.loads(run["output_json"])
    manifest = out["data"]["asset_manifest"]
    chars = manifest["characters"]
    must("manifest has characters", len(chars) > 0, f"{len(chars)} characters")
    must("characters have asset_id", all(c.get("asset_id", "").startswith("C") for c in chars))
    must("characters have name", all("name" in c for c in chars))
    must("manifest has scenes", len(manifest["scenes"]) > 0, f"{len(manifest['scenes'])} scenes")
    must("manifest has props", len(manifest["props"]) > 0, f"{len(manifest['props'])} props")
    must("manifest total_assets == sum", manifest["total_assets"] == len(chars) + len(manifest["scenes"]) + len(manifest["props"]))
    must("manifest has budget from spec", manifest.get("budget_rmb") == 24.0, f"budget={manifest.get('budget_rmb')}")
    gate = json.loads(run["gate_json"])
    must("stage_2 gate passed", gate["pass"], f"score={gate['score']}")

    print("=== Step 9: project state (5 runs: 1 fail + 4 success) ===")
    r = call("GET", f"/workflow/projects/{pid}/state")
    runs = r["runs"]
    must("state has 5 runs (1 fail + 4 success)", len(runs) == 5, f"got {len(runs)}")
    must("newest first (stage_2)", runs[0]["stage_id"] == "stage_2")
    must("all runs terminal", all(r["state"] in ("succeeded", "failed") for r in runs))

    print("=== Step 10: re-run stage_0 (verify another run record added) ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0",
             {"params": {"source_text": source_text}}, expect_status=200)
    must("re-run succeeded", r["run"]["state"] == "succeeded")
    r = call("GET", f"/workflow/projects/{pid}/state")
    must("state has 6 runs now", len(r["runs"]) == 6, f"got {len(r['runs'])}")
    stage0_runs = [r for r in r["runs"] if r["stage_id"] == "stage_0"]
    succeeded_stage0 = [r for r in stage0_runs if r["state"] == "succeeded"]
    must("2 successful stage_0 + 1 failed", len(succeeded_stage0) == 2 and len(stage0_runs) == 3, f"total={len(stage0_runs)} succ={len(succeeded_stage0)} states={[r['state'] for r in stage0_runs]}")

    print("=== Step 11: invalid stage id -> 404 ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_99", {}, expect_status=404)
    must("invalid stage -> 404", r is not None)

    print("=== Step 12: get run by id ===")
    state = call("GET", f"/workflow/projects/{pid}/state")
    rid = state["runs"][0]["id"]
    r = call("GET", f"/workflow/runs/{rid}")
    must("get run by id", r.get("id") == rid)

    print()
    if failures:
        print(f"❌ {len(failures)} FAILURES:")
        for f in failures:
            print(f"   - {f}")
        sys.exit(1)
    print(f"🎯 B1 workflow end-to-end: 12 步全过!")


if __name__ == "__main__":
    main()
