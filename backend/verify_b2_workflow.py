import sys; sys.stdout.reconfigure(encoding="utf-8", errors="replace"); sys.stderr.reconfigure(encoding="utf-8", errors="replace")
"""B2 verify: Stage 0 → 0.5 → 1 → 2 → 3a → 3b → 3c → 4 端到端验证

13 步覆盖:
  Step 1:  healthz
  Step 2:  list stages (16 expected)
  Step 3:  create project
  Step 4:  Stage 0 fail without source_text
  Step 5:  Stage 0 with 4-chapter novel
  Step 6:  Stage 0.5 episode plans
  Step 7:  Stage 1 project_spec
  Step 8:  Stage 2 asset manifest (characters/scenes/props)
  Step 9:  Stage 3a character prompts
  Step 10: Stage 3b scene prompts
  Step 11: Stage 3c prop prompts
  Step 12: Stage 4 storyboard panels
  Step 13: workflow state has all runs
"""
import json
import sys
import urllib.request
import urllib.error
import urllib.parse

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
        with urllib.request.urlopen(req, timeout=120) as r:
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
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8080/healthz", timeout=5)
        must("healthz", r.status == 200, f"status={r.status}")
    except Exception as e:
        must("healthz", False, str(e))
        return

    print("=== Step 2: list stages (16 expected) ===")
    r = call("GET", "/workflow/stages")
    stages = r.get("stages", [])
    must("stages count == 16", len(stages) == 16, f"got {len(stages)}")
    stage_ids = {s["id"] for s in stages}
    for sid in ["stage_0", "stage_0_5", "stage_1", "stage_2",
                "stage_3a", "stage_3b", "stage_3c", "stage_4",
                "stage_5", "stage_6", "stage_7", "stage_8",
                "stage_9", "stage_10", "stage_11", "stage_12"]:
        must(f"has {sid}", sid in stage_ids)

    print("=== Step 3: create project ===")
    proj = call("POST", "/projects",
                {"title": "B2 verify", "description": "test", "source_type": "novel"},
                expect_status=201)
    pid = proj["id"]
    must("project created", pid is not None, f"id={pid}")

    print("=== Step 4: Stage 0 fail without source_text ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0", {}, expect_status=200)
    run = r["run"]
    must("stage_0 fail without source_text", run["state"] == "failed", f"state={run['state']}")

    print("=== Step 5: Stage 0 with 4-chapter novel ===")
    source_text = """第一章 落魄少年

萧珩本是玄冰宫外门弟子，三岁测出废灵根，从此受尽冷眼。他身穿灰色粗布长袍，腰间系着一根褪色的麻绳，脚踩破旧草鞋。

第二章 偶得传承

萧珩在山洞中发现一处密室，意外得到上古器道宗残卷。残卷泛黄，边缘焦黑，上面刻着密密麻麻的符文。石案上横陈一柄残剑，旁边搁着一面玉镜。

第三章 拜入器宗

伊莎贝拉夫人收萧珩为徒，开始在器道宗修炼。她是金发碧眼的中年女子，穿紫色长袍，戴水晶眼镜。器道宗广场宽阔，石柱高耸入云。

第四章 洞府被改

萧珩发现自己的洞府被改过，三道阵眼被改动了一道。洞府密室幽暗，墙壁上的符文发出微弱蓝光。留音玉简嗡嗡作响，记录着前人的警告。
"""
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0",
             {"params": {"source_text": source_text}}, expect_status=200)
    run = r["run"]
    must("stage_0 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    segs = out["data"]["segments"]
    must("stage_0 split into 4 episodes", len(segs) == 4, f"got {len(segs)}")
    gate = json.loads(run["gate_json"])
    must("stage_0 gate passed", gate["pass"], f"score={gate['score']}")

    print("=== Step 6: Stage 0.5 ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0_5", {}, expect_status=200)
    run = r["run"]
    must("stage_0_5 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    plans = out["data"]["episode_plans"]
    must("stage_0_5 produced 4 plans", len(plans) == 4, f"got {len(plans)}")

    print("=== Step 7: Stage 1 ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_1", {}, expect_status=200)
    run = r["run"]
    must("stage_1 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    spec = out["data"]["project_spec"]
    must("spec has 4 episodes", spec["total_episodes"] == 4, f"got {spec['total_episodes']}")

    print("=== Step 8: Stage 2 ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_2", {}, expect_status=200)
    run = r["run"]
    must("stage_2 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    manifest = out["data"]["asset_manifest"]
    chars = manifest.get("characters", [])
    scenes = manifest.get("scenes", [])
    props = manifest.get("props", [])
    must("stage_2 has characters", len(chars) > 0, f"got {len(chars)}")
    must("stage_2 has scenes", len(scenes) > 0, f"got {len(scenes)}")
    must("stage_2 has props", len(props) > 0, f"got {len(props)}")
    print(f"    characters: {[c.get('name','?') for c in chars]}")
    print(f"    scenes: {[s.get('name','?') for s in scenes]}")
    print(f"    props: {[p.get('name','?') for p in props]}")

    print("=== Step 9: Stage 3a character prompts ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_3a", {}, expect_status=200)
    run = r["run"]
    must("stage_3a succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    prompts = out["data"]["prompts"]
    must("stage_3a has prompts", len(prompts) > 0, f"got {len(prompts)}")
    if prompts:
        p0 = prompts[0]
        must("stage_3a prompt non-empty", len(p0.get("prompt", "")) > 50)
        must("stage_3a has negative", len(p0.get("negative", "")) > 10)
        must("stage_3a has baseline_id", p0.get("baseline_id", "") != "")
        must("stage_3a has asset_id", p0.get("asset_id", "") != "")
        print(f"    first prompt ({p0.get('asset_id','?')} / {p0.get('name','?')}): {p0.get('prompt','')[:120]}...")

    print("=== Step 10: Stage 3b scene prompts ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_3b", {}, expect_status=200)
    run = r["run"]
    must("stage_3b succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    prompts = out["data"]["prompts"]
    must("stage_3b has prompts", len(prompts) > 0, f"got {len(prompts)}")
    if prompts:
        p0 = prompts[0]
        must("stage_3b prompt non-empty", len(p0.get("prompt", "")) > 50)
        must("stage_3b has 'no people' in negative",
             "people" in p0.get("negative", "").lower() or "human" in p0.get("negative", "").lower())
        print(f"    first prompt ({p0.get('asset_id','?')} / {p0.get('name','?')}): {p0.get('prompt','')[:120]}...")

    print("=== Step 11: Stage 3c prop prompts ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_3c", {}, expect_status=200)
    run = r["run"]
    must("stage_3c succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    prompts = out["data"]["prompts"]
    must("stage_3c has prompts or zero (both valid)", prompts is not None, f"got {len(prompts) if prompts else 0}")
    if prompts:
        p0 = prompts[0]
        must("stage_3c prompt non-empty", len(p0.get("prompt", "")) > 50)
        print(f"    first prompt ({p0.get('asset_id','?')} / {p0.get('name','?')}): {p0.get('prompt','')[:120]}...")
    else:
        print("    (no props extracted — valid for short novel)")

    print("=== Step 12: Stage 4 storyboard ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_4", {}, expect_status=200)
    run = r["run"]
    must("stage_4 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    panels = out["data"]["panels"]
    must("stage_4 has panels", len(panels) > 0, f"got {len(panels)}")
    if panels:
        p0 = panels[0]
        must("stage_4 panel has shot_id", p0.get("shot_id", "") != "")
        must("stage_4 panel has action", len(p0.get("action", "")) > 5)
        must("stage_4 panel has shot_type", p0.get("shot_type", "") != "")
        must("stage_4 panel duration 2-5", 2 <= p0.get("duration", 0) <= 5)
        print(f"    total_shots={out['data']['total_shots']}")
        print(f"    per_episode={out['data']['per_episode']}")
        print(f"    first panel: {p0.get('shot_id','?')} / {p0.get('shot_type','?')} / {p0.get('action','')[:80]}")

    print("=== Step 13: workflow state ===")
    r = call("GET", f"/workflow/projects/{pid}/state")
    runs = r.get("runs", [])
    must("workflow state has runs", len(runs) > 0, f"got {len(runs)}")
    succeeded = [r for r in runs if r["state"] == "succeeded"]
    print(f"    total runs: {len(runs)}, succeeded: {len(succeeded)}")

    print("\n" + "=" * 60)
    if failures:
        print(f"{FAIL} {len(failures)} FAILURES:")
        for f in failures:
            print(f"  - {f}")
        sys.exit(1)
    else:
        print(f"{PASS} ALL STEPS PASSED")


if __name__ == "__main__":
    main()
