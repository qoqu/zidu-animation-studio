import sys; sys.stdout.reconfigure(encoding="utf-8", errors="replace"); sys.stderr.reconfigure(encoding="utf-8", errors="replace")
"""B4 verify: Stage 0 → 0.5 → 1 → 2 → 3a → 3b → 3c → 4 → 5(image) → 6(video) → 7(QA) → 8(subtitles) 端到端验证

18 步覆盖全 LLM + 生成链:
  Step 1:  healthz
  Step 2:  list stages (16 expected)
  Step 3:  create project
  Step 4:  Stage 0 fail without source_text
  Step 5:  Stage 0 with 4-chapter novel
  Step 6:  Stage 0.5 episode plans
  Step 7:  Stage 1 project_spec
  Step 8:  Stage 2 asset manifest
  Step 9:  Stage 3a character prompts
  Step 10: Stage 3b scene prompts
  Step 11: Stage 3c prop prompts
  Step 12: Stage 4 storyboard panels
  Step 13: Stage 5 image generation (mock provider)
  Step 14: Stage 6 video generation (mock provider)
  Step 15: Stage 7 QA checks
  Step 16: Stage 8 subtitles
  Step 17: workflow state has all runs
  Step 18: verify Stage 5/6 data integrity
"""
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
        with urllib.request.urlopen(req, timeout=300) as r:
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

    print("=== Step 3: create project ===")
    proj = call("POST", "/projects",
                {"title": "B4 verify", "description": "test", "source_type": "novel"},
                expect_status=201)
    pid = proj["id"]
    must("project created", pid is not None, f"id={pid}")

    print("=== Step 4: Stage 0 fail without source_text ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0", {}, expect_status=200)
    run = r["run"]
    must("stage_0 fail without source_text", run["state"] == "failed", f"state={run['state']}")

    print("=== Step 5: Stage 0 with 4-chapter novel ===")
    source_text = """第一章 落魄少年

萧珩本是玄冰宫外门弟子，三岁测出废灵根，从此受尽冷眼。他身穿灰色粗布长袍，腰间系着一根褪色的麻绳。

第二章 偶得传承

萧珩在山洞中发现一处密室，意外得到上古器道宗残卷。残卷泛黄，边缘焦黑，上面刻着密密麻麻的符文。

第三章 拜入器宗

伊莎贝拉夫人收萧珩为徒，开始在器道宗修炼。她是金发碧眼的中年女子，穿紫色长袍，戴水晶眼镜。

第四章 洞府被改

萧珩发现自己的洞府被改过，三道阵眼被改动了一道。洞府密室幽暗，墙壁上的符文发出微弱蓝光。
"""
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0",
             {"params": {"source_text": source_text}}, expect_status=200)
    run = r["run"]
    must("stage_0 succeeded", run["state"] == "succeeded", f"state={run['state']}")

    print("=== Step 6: Stage 0.5 ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_0_5", {}, expect_status=200)
    run = r["run"]
    must("stage_0_5 succeeded", run["state"] == "succeeded", f"state={run['state']}")

    print("=== Step 7: Stage 1 ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_1", {}, expect_status=200)
    run = r["run"]
    must("stage_1 succeeded", run["state"] == "succeeded", f"state={run['state']}")

    print("=== Step 8: Stage 2 ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_2", {}, expect_status=200)
    run = r["run"]
    must("stage_2 succeeded", run["state"] == "succeeded", f"state={run['state']}")

    print("=== Step 9: Stage 3a ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_3a", {}, expect_status=200)
    run = r["run"]
    must("stage_3a succeeded", run["state"] == "succeeded", f"state={run['state']}")

    print("=== Step 10: Stage 3b ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_3b", {}, expect_status=200)
    run = r["run"]
    must("stage_3b succeeded", run["state"] == "succeeded", f"state={run['state']}")

    print("=== Step 11: Stage 3c ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_3c", {}, expect_status=200)
    run = r["run"]
    must("stage_3c succeeded", run["state"] == "succeeded", f"state={run['state']}")

    print("=== Step 12: Stage 4 storyboard ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_4", {}, expect_status=200)
    run = r["run"]
    must("stage_4 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    panels = out["data"]["panels"]
    must("stage_4 has panels", len(panels) > 0, f"got {len(panels)}")
    print(f"    total_shots={out['data']['total_shots']}")

    print("=== Step 13: Stage 5 image generation (NEW) ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_5",
             {"params": {"model_key": "image:mock:mock-t2i"}}, expect_status=200)
    run = r["run"]
    must("stage_5 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    data = out["data"]
    images = data.get("images", [])
    must("stage_5 has images", len(images) > 0, f"got {len(images)}")
    must("stage_5 total matches", data.get("total", 0) == len(images), f"{data.get('total')} vs {len(images)}")
    succeeded = data.get("succeeded", 0)
    failed = data.get("failed", 0)
    total_cost = data.get("total_cost_rmb", 0)
    print(f"    images: {len(images)}, succeeded: {succeeded}, failed: {failed}, cost: ¥{total_cost}")
    if images:
        img0 = images[0]
        must("stage_5 first image has shot_id", img0.get("shot_id", "") != "", f"shot_id={img0.get('shot_id','')}")
        must("stage_5 first image has url", img0.get("url", "") != "", f"url={img0.get('url','')[:50]}")
        must("stage_5 first image has model", img0.get("model", "") != "", f"model={img0.get('model','')}")
        must("stage_5 first image has status", img0.get("status") == "succeeded", f"status={img0.get('status')}")
        must("stage_5 first image has prompt", len(img0.get("prompt", "")) > 0, f"prompt length={len(img0.get('prompt',''))}")
        print(f"    first image: {img0.get('shot_id')} / {img0.get('model')} / {img0.get('status')}")

    print("=== Step 14: Stage 6 video generation (NEW) ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_6",
             {"params": {"model_key": "video:mock:mock-t2v"}}, expect_status=200)
    run = r["run"]
    must("stage_6 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    data = out["data"]
    videos = data.get("videos", [])
    must("stage_6 has videos", len(videos) > 0, f"got {len(videos)}")
    must("stage_6 total matches", data.get("total", 0) == len(videos), f"{data.get('total')} vs {len(videos)}")
    succeeded = data.get("succeeded", 0)
    failed = data.get("failed", 0)
    total_cost = data.get("total_cost_rmb", 0)
    mode = data.get("mode", "?")
    print(f"    videos: {len(videos)}, succeeded: {succeeded}, failed: {failed}, cost: ¥{total_cost}, mode: {mode}")
    if videos:
        vid0 = videos[0]
        must("stage_6 first video has shot_id", vid0.get("shot_id", "") != "", f"shot_id={vid0.get('shot_id','')}")
        must("stage_6 first video has url", vid0.get("url", "") != "", f"url={vid0.get('url','')[:50]}")
        must("stage_6 first video has model", vid0.get("model", "") != "", f"model={vid0.get('model','')}")
        must("stage_6 first video has status", vid0.get("status") == "succeeded", f"status={vid0.get('status')}")
        must("stage_6 first video has duration_seconds", vid0.get("duration_seconds", 0) > 0, f"dur={vid0.get('duration_seconds')}")
        must("stage_6 first video has prompt", len(vid0.get("prompt", "")) > 0, f"prompt length={len(vid0.get('prompt',''))}")
        # Check image_url is set (i2v mode)
        if mode == "i2v":
            must("stage_6 first video has image_url", vid0.get("image_url", "") != "", f"image_url={vid0.get('image_url','')[:50]}")
        print(f"    first video: {vid0.get('shot_id')} / {vid0.get('model')} / {vid0.get('status')} / dur={vid0.get('duration_seconds')}s")

    print("=== Step 15: Stage 7 QA ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_7", {}, expect_status=200)
    run = r["run"]
    must("stage_7 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    data = out["data"]
    score = data.get("total_score", 0)
    checks = data.get("checks", [])
    print(f"    QA score: {score}/100, checks: {len(checks)}")

    print("=== Step 16: Stage 8 subtitles ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_8", {}, expect_status=200)
    run = r["run"]
    must("stage_8 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    data = out["data"]
    subtitles = data.get("subtitles", [])
    must("stage_8 has subtitles", len(subtitles) > 0, f"got {len(subtitles)}")
    print(f"    subtitles: {len(subtitles)}")

    print("=== Step 17: workflow state ===")
    r = call("GET", f"/workflow/projects/{pid}/state")
    runs = r.get("runs", [])
    must("workflow state has runs", len(runs) > 0, f"got {len(runs)}")
    succeeded = [r for r in runs if r["state"] == "succeeded"]
    failed = [r for r in runs if r["state"] == "failed"]
    print(f"    total runs: {len(runs)}, succeeded: {len(succeeded)}, failed: {len(failed)}")
    # Should have 13 runs: 12 stages (0-8) + 1 failed (stage_0 negative test)
    # Actually: stage_0 negative + stage_0 positive + 0.5 + 1 + 2 + 3a + 3b + 3c + 4 + 5 + 6 + 7 + 8 = 13
    must("has 13+ runs", len(runs) >= 13, f"got {len(runs)}")

    print("=== Step 18: Stage 5/6 data integrity ===")
    # Cross-check: every panel should have an image and a video
    stage4_out = None
    stage5_out = None
    stage6_out = None
    for r in runs:
        if r["stage_id"] == "stage_4" and r["state"] == "succeeded":
            stage4_out = json.loads(r["output_json"])
        if r["stage_id"] == "stage_5" and r["state"] == "succeeded":
            stage5_out = json.loads(r["output_json"])
        if r["stage_id"] == "stage_6" and r["state"] == "succeeded":
            stage6_out = json.loads(r["output_json"])
    if stage4_out and stage5_out:
        panel_count = len(stage4_out["data"]["panels"])
        image_count = stage5_out["data"]["total"]
        must("image count matches panel count", image_count == panel_count, f"panels={panel_count} images={image_count}")
    if stage5_out and stage6_out:
        image_count = stage5_out["data"]["total"]
        video_count = stage6_out["data"]["total"]
        must("video count matches image count", video_count == image_count, f"images={image_count} videos={video_count}")
    if stage5_out and stage6_out:
        mode = stage6_out["data"].get("mode", "")
        if mode == "i2v":
            videos = stage6_out["data"]["videos"]
            with_image = sum(1 for v in videos if v.get("image_url", "") != "")
            must("all videos have image_url in i2v mode", with_image == len(videos), f"{with_image}/{len(videos)}")

    print("=== Step 19: Stage 9 concat ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_9", {}, expect_status=200)
    run = r["run"]
    must("stage_9 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    data = out["data"]
    masters = data.get("masters", [])
    must("stage_9 has masters", len(masters) > 0, f"got {len(masters)}")
    total_shots = data.get("total_shots", 0)
    must("stage_9 has shots", total_shots > 0, f"total_shots={total_shots}")
    print(f"    masters: {len(masters)}, total_shots: {total_shots}")

    print("=== Step 20: Stage 10 burn ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_10", {}, expect_status=200)
    run = r["run"]
    must("stage_10 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    data = out["data"]
    results = data.get("results", [])
    must("stage_10 has results", len(results) > 0, f"got {len(results)}")
    total_burned = data.get("total_burned", 0)
    must("stage_10 has burned subtitles", total_burned > 0, f"total_burned={total_burned}")
    print(f"    burned: {len(results)} episodes, {total_burned} subtitles")

    print("=== Step 21: Stage 11 final ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_11", {}, expect_status=200)
    run = r["run"]
    must("stage_11 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    data = out["data"]
    deliverables = data.get("deliverables", [])
    must("stage_11 has deliverables", len(deliverables) > 0, f"got {len(deliverables)}")
    total_artifacts = data.get("total_artifacts", 0)
    must("stage_11 has artifacts", total_artifacts > 0, f"total_artifacts={total_artifacts}")
    manifest = data.get("manifest", {})
    must("stage_11 has manifest", manifest is not None, "manifest present")
    print(f"    deliverables: {len(deliverables)}, artifacts: {total_artifacts}")

    print("=== Step 22: Stage 12 review ===")
    r = call("POST", f"/workflow/projects/{pid}/stages/stage_12", {}, expect_status=200)
    run = r["run"]
    must("stage_12 succeeded", run["state"] == "succeeded", f"state={run['state']}")
    out = json.loads(run["output_json"])
    data = out["data"]
    report = data.get("report", {})
    must("stage_12 has report", report is not None, "report present")
    total_cost = data.get("total_cost", 0)
    must("stage_12 has cost", total_cost >= 0, f"total_cost={total_cost}")
    print(f"    report: present, total_cost: ¥{total_cost:.2f}")

    print("=== Step 23: final workflow state ===")
    r = call("GET", f"/workflow/projects/{pid}/state")
    runs = r.get("runs", [])
    succeeded = [r for r in runs if r["state"] == "succeeded"]
    failed = [r for r in runs if r["state"] == "failed"]
    print(f"    total runs: {len(runs)}, succeeded: {len(succeeded)}, failed: {len(failed)}")
    # 16 stages + 1 negative test = 17 runs, 16 succeeded, 1 failed
    must("has 17+ runs", len(runs) >= 17, f"got {len(runs)}")
    must("at least 16 succeeded", len(succeeded) >= 16, f"succeeded={len(succeeded)}")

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
