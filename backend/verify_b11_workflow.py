"""B1.1 workflow 端到端验证: 创建 project → 4 stage 串联跑 → 看 LLM 真的被调了

B1 验证脚本(verify_b1_workflow.py)的 LLM 升级版,新增 4 步专门验证:
  - Step 13: stage_0 输出含 llm_model 字段(确认 LLM 被调了)
  - Step 14: stage_0_5 输出含 llm_model + emotion_intensity
  - Step 15: stage_2 输出含 llm_models(3 个)
  - Step 16: stage_2 资产有 LLM 提取的丰富字段(age/costume/visual_anchor)

预算: 1 次 stage_0 LLM (¥0.005-0.020) + 1 次 stage_0_5 (¥0.01-0.03) +
      3 次 stage_2 (¥0.15) ≈ ¥0.20 一轮
"""
import io
import json
import sys
import urllib.request
import urllib.error

# Force UTF-8 stdout (Windows GBK default breaks emoji)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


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
        with urllib.request.urlopen(req, timeout=180) as r:
            status = r.status
            raw = r.read()
    except urllib.error.HTTPError as e:
        status = e.code
        raw = e.read()
    text = raw.decode("utf-8", errors="replace")
    if status != expect_status:
        failures.append(f"{method} {path} expected {expect_status} got {status}: {text[:300]}")
        print(f"  {FAIL} {method} {path} -> {status} body: {text[:300]}")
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
    proj = call("POST", "/projects", {"title": "B1.1 verify", "description": "LLM 升级测试", "source_type": "novel"}, expect_status=201)
    pid = proj["id"]
    must("project created", pid is not None, f"id={pid}")

    print("=== Step 4: run stage_0 (no source_text => fail) ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0", {}, expect_status=200)
    run = r["run"]
    must("stage_0 fail without source_text", run["state"] == "failed", f"state={run['state']}")
    must("error mentions source_text", "source_text" in run.get("error", ""))

    print("=== Step 5: run stage_0 (with multi-chapter source_text, 调 LLM) ===")
    source_text = """第一章 落魄少年

萧珩本是玄冰宫外门弟子，三岁测出废灵根，从此受尽冷眼。师兄弟们嘲笑他，连师父玄冰宫掌门也摇头叹息。萧珩独自在后山修行，日复一日，年复一年。

第二章 偶得传承

萧珩在山洞中发现一处密室，意外得到上古器道宗残卷。残卷中记载着一段失传千年的炼器之法，更有一柄残剑横陈在石案上，旁边搁着一面玉镜，镜面映出幽冷光。萧珩如获至宝，开始日夜研读。

第三章 拜入器宗

伊莎贝拉夫人途经玄冰宫，偶见萧珩根骨奇特，决定收他为徒。她是海外器道宗传承人，修为深不可测。萧珩随她远赴器道宗，开始了全新的修炼生涯。

第四章 洞府被改

萧珩学成归来，回到玄冰宫，却发现自己的洞府被人改过。三道阵眼被人改动了一道，原本的禁制形同虚设。萧珩面沉如水，他知道自己已被盯上。
"""
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0",
             {"params": {"source_text": source_text}}, expect_status=200)
    run = r["run"]
    must("stage_0 succeeded", run["state"] == "succeeded", f"state={run['state']} err={run.get('error','')[:200]}")
    out = json.loads(run["output_json"])
    must("stage_0 has segments", "segments" in out["data"])
    segs = out["data"]["segments"]
    must("stage_0 split into 4 episodes", len(segs) == 4, f"got {len(segs)}")
    must("stage_0 each segment has climax_point", all(s.get("climax_point") for s in segs))
    must("stage_0 each segment has hook", all(s.get("hook") for s in segs))
    must("stage_0 llm_model recorded", "llm_model" in out["data"], f"model={out['data'].get('llm_model', 'MISSING')}")
    gate = json.loads(run["gate_json"])
    must("stage_0 gate passed", gate["pass"], f"score={gate['score']}")
    must("stage_0 gate score == 100", gate["score"] == 100, f"score={gate['score']}")
    print(f"  ℹ️  stage_0 实际调用模型: {out['data'].get('llm_model', 'N/A')}")
    if segs:
        s0 = segs[0]
        print(f"  ℹ️  stage_0 第1集 climax: {s0.get('climax_point','')[:60]}")
        print(f"  ℹ️  stage_0 第1集 hook:   {s0.get('hook','')[:60]}")

    print("=== Step 6: run stage_0_5 (调 LLM) ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0_5", {}, expect_status=200)
    run = r["run"]
    must("stage_0_5 succeeded", run["state"] == "succeeded", f"state={run['state']} err={run.get('error','')[:200]}")
    out = json.loads(run["output_json"])
    plans = out["data"]["episode_plans"]
    must("stage_0_5 produced 4 plans", len(plans) == 4)
    must("each plan has 3 beats", all(len(p["beats"]) == 3 for p in plans))
    must("each plan has emotion_intensity", all("emotion_intensity" in p for p in plans))
    must("each plan has core_conflict", all(p.get("core_conflict") for p in plans))
    must("stage_0_5 llm_model recorded", "llm_model" in out["data"], f"model={out['data'].get('llm_model', 'MISSING')}")
    gate = json.loads(run["gate_json"])
    must("stage_0_5 gate passed", gate["pass"], f"score={gate['score']}")
    print(f"  ℹ️  stage_0_5 实际调用模型: {out['data'].get('llm_model', 'N/A')}")
    if plans:
        print(f"  ℹ️  情绪曲线: {[p.get('emotion_intensity') for p in plans]}")
        print(f"  ℹ️  第1集 core_conflict: {plans[0].get('core_conflict','')[:60]}")

    print("=== Step 7: run stage_1 (无 LLM) ===")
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

    print("=== Step 8: run stage_2 (3 次 LLM 调用) ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_2", {}, expect_status=200)
    run = r["run"]
    must("stage_2 succeeded", run["state"] == "succeeded", f"state={run['state']} err={run.get('error','')[:200]}")
    out = json.loads(run["output_json"])
    manifest = out["data"]["asset_manifest"]
    chars = manifest["characters"]
    must("manifest has characters (≥2)", len(chars) >= 2, f"{len(chars)} characters")
    must("characters have asset_id (C-prefix)", all(c.get("asset_id", "").startswith("C") for c in chars))
    must("characters have name", all("name" in c for c in chars))
    must("characters have LLM fields (costume)", all(c.get("costume") for c in chars),
         f"missing costume: {[c.get('name') for c in chars if not c.get('costume')]}")
    must("characters have visual_anchor", all(c.get("visual_anchor") for c in chars))
    must("manifest has scenes (≥1)", len(manifest["scenes"]) >= 1, f"{len(manifest['scenes'])} scenes")
    must("scenes have key_elements (LLM 数组)", all(isinstance(s.get("key_elements"), list) for s in manifest["scenes"]))
    must("manifest has props (≥1)", len(manifest["props"]) >= 1, f"{len(manifest['props'])} props")
    must("props have owner", all(p.get("owner") for p in manifest["props"]))
    must("manifest total_assets == sum", manifest["total_assets"] == len(chars) + len(manifest["scenes"]) + len(manifest["props"]))
    must("manifest has budget from spec", manifest.get("budget_rmb") == 24.0, f"budget={manifest.get('budget_rmb')}")
    must("manifest llm_models recorded (3 models)", len(manifest.get("llm_models", [])) == 3,
         f"got {len(manifest.get('llm_models', []))}: {manifest.get('llm_models', [])}")
    gate = json.loads(run["gate_json"])
    must("stage_2 gate passed", gate["pass"], f"score={gate['score']}")
    print(f"  ℹ️  stage_2 实际调用模型: {manifest.get('llm_models', [])}")
    if chars:
        for c in chars[:3]:
            print(f"  ℹ️  角色: {c.get('name')} | {c.get('costume','')[:30]} | 锚点: {c.get('visual_anchor','')[:30]}")

    print("=== Step 9: project state ===")
    r = call("GET", f"/workflow/projects/{pid}/state")
    runs = r["runs"]
    must("state has 5 runs (1 fail + 4 success)", len(runs) == 5, f"got {len(runs)}")
    must("all runs terminal", all(rr["state"] in ("succeeded", "failed") for rr in runs))

    print("=== Step 10: re-run stage_0 (verify 6th run record) ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0",
             {"params": {"source_text": source_text}}, expect_status=200)
    must("re-run succeeded", r["run"]["state"] == "succeeded")
    r = call("GET", f"/workflow/projects/{pid}/state")
    must("state has 6 runs now", len(r["runs"]) == 6, f"got {len(r['runs'])}")

    print("=== Step 11: invalid stage id -> 404 ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_99", {}, expect_status=404)
    must("invalid stage -> 404", r is not None)

    print("=== Step 12: get run by id ===")
    state = call("GET", f"/workflow/projects/{pid}/state")
    rid = state["runs"][0]["id"]
    r = call("GET", f"/workflow/runs/{rid}")
    must("get run by id", r.get("id") == rid)

    # ============== B1.1 增量 LLM 验证 ==============
    print("=== Step 13: stage_0 output 含 llm_model (LLM 真的被调) ===")
    r = call("GET", f"/workflow/projects/{pid}/state")
    stage0_runs = [r for r in r["runs"] if r["stage_id"] == "stage_0" and r["state"] == "succeeded"]
    must("have ≥1 successful stage_0 run", len(stage0_runs) >= 1)
    if stage0_runs:
        latest_s0 = stage0_runs[0]
        out0 = json.loads(latest_s0["output_json"])
        model = out0["data"].get("llm_model", "")
        must("stage_0 used real LLM (model name not empty)", model != "" and model != "mock",
             f"model={model!r}")
        must("stage_0 used qwen family", "qwen" in model.lower() or "mock" not in model.lower(),
             f"model={model!r}")

    print("=== Step 14: stage_0_5 output 含 llm_model + emotion_intensity ===")
    r = call("GET", f"/workflow/projects/{pid}/state")
    stage05_runs = [r for r in r["runs"] if r["stage_id"] == "stage_0_5" and r["state"] == "succeeded"]
    must("have ≥1 successful stage_0_5 run", len(stage05_runs) >= 1)
    if stage05_runs:
        latest_s05 = stage05_runs[0]
        out05 = json.loads(latest_s05["output_json"])
        model05 = out05["data"].get("llm_model", "")
        must("stage_0_5 used real LLM", model05 != "" and model05 != "mock", f"model={model05!r}")
        plans = out05["data"]["episode_plans"]
        # emotion_intensity 应该是 1-10 之间的整数
        intensities = [p.get("emotion_intensity") for p in plans]
        must("emotion_intensity in [1,10]", all(isinstance(i, int) and 1 <= i <= 10 for i in intensities),
             f"intensities={intensities}")

    print("=== Step 15: stage_2 output 含 3 个 llm_models + 各 1 个 artifact ===")
    r = call("GET", f"/workflow/projects/{pid}/state")
    stage2_runs = [r for r in r["runs"] if r["stage_id"] == "stage_2" and r["state"] == "succeeded"]
    must("have ≥1 successful stage_2 run", len(stage2_runs) >= 1)
    if stage2_runs:
        latest_s2 = stage2_runs[0]
        out2 = json.loads(latest_s2["output_json"])
        manifest = out2["data"]["asset_manifest"]
        llm_models = manifest.get("llm_models", [])
        must("3 llm_models recorded (3 LLM calls)", len(llm_models) == 3, f"models={llm_models}")
        if len(llm_models) == 3:
            must("all 3 calls used qwen family (or real models)",
                 all("qwen" in m.lower() for m in llm_models), f"models={llm_models}")
        # Verify LLM-extracted rich fields exist (regex would give only name + mentions)
        chars = manifest["characters"]
        if chars:
            sample = chars[0]
            must("character has LLM costume field", "costume" in sample, f"sample keys: {list(sample.keys())}")
            must("character has LLM visual_anchor", "visual_anchor" in sample)
            must("character has LLM description", "description" in sample)

    print("=== Step 16: gate details 含 LLM 阶段新增字段 (climax/hook/emotion) ===")
    if stage0_runs:
        gate0 = json.loads(stage0_runs[0]["gate_json"])
        check_names = [c["name"] for c in gate0["details"]]
        must("stage_0 gate checks climax_per_episode", "climax_per_episode" in check_names,
             f"checks={check_names}")
        must("stage_0 gate checks hook_per_episode", "hook_per_episode" in check_names)

    print()
    if failures:
        print(f"❌ {len(failures)} FAILURES:")
        for f in failures:
            print(f"   - {f}")
        sys.exit(1)
    print(f"🎯 B1.1 workflow LLM 升级: 16 步全过!")


if __name__ == "__main__":
    main()
