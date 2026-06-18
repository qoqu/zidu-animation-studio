#!/usr/bin/env python3
"""
orchestrator.py — Phase 3 治理层端到端 runner

把 9 步流程串起来，从一个空项目骨架跑到全链资产/提示/图齐备。
被 spec_generator 创建的项目通常只剩 project_spec.json，剩下 8 步全靠 orchestrator。

10 步流程（v1.1.8+ 加 Step 8 视频生成）:
  Step 1: validate_project            验证项目结构（不缺关键文件）
  Step 2: inherit_assets              跨集继承（spec.inherited_assets → 文件 + manifest）
  Step 3: compile_asset_manifest      从 source.md 生成 manifest
  Step 4: compile_*_prompts (5 个)     生成角色/场景/道具/故事板/分镜 prompt
  Step 5: prompt_gate_check           检查 prompt 合法性（占位符/景别/100字/资产引用）
  Step 6: unlock_provider_gate        解锁 provider（API key + smoke test）
  Step 7: stage7_batch_run            批量生成图（i2i/t2i + 三重熔断）
  Step 8: stage8_video_batch          批量生成视频 (wan2.7-i2v, 需 Step 7 有 approved shot)
  Step 9: validate_project            复检（生成后状态）
  Step 10: report                     汇总输出

设计：
  - 顺序执行，每步返回 exit code
  - 默认遇错即停（--keep-going 继续）
  - subprocess 调用现有脚本，不重写（保持脚本独立可调）
  - inherit_assets 走函数导入（这是新功能，没有现成脚本）
  - Step 8 视频生成依赖 Step 7 有 approved shot 资产，否则会 SKIP

用法：
  python orchestrator.py <project_dir>                跑全链（默认遇错即停）
  python orchestrator.py <project_dir> --keep-going   遇错继续
  python orchestrator.py <project_dir> --start-step 4 从 Step 4 开始
  python orchestrator.py <project_dir> --only-steps 1,2,3
  python orchestrator.py <project_dir> --no-inherit   跳过 Step 2
  python orchestrator.py <project_dir> --dry-run      只打印命令不执行
"""
from __future__ import annotations
import sys
from pathlib import Path
# 兼容 `python scripts/xxx.py` 模式：sys.path 第一项是脚本所在目录 scripts/，所以同目录 import 即可
sys.path.insert(0, str(Path(__file__).parent))
from common import setup_utf8_stdout  # GBK 保护 (PowerShell)

import argparse
import shlex
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

# 强制 stdout/stderr 用 UTF-8（避免 Windows GBK 控制台拼中文字符崩）
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json, rel_display, utc_now  # noqa: E402
from inherit_assets import inherit_all  # noqa: E402


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"


# ════════════════════════════════════════════════════════════════
# 9 步定义
# ════════════════════════════════════════════════════════════════

def _update_pipeline_state(project: Path, stage: str, gate_status: str = "passed") -> None:
    """更新 pipeline_state.json 的 current_stage"""
    state_path = project / "ctl" / "pipeline_state.json"
    if not state_path.exists():
        return
    try:
        state = read_json(state_path)
    except Exception:
        return
    state["current_stage"] = stage
    state["updated_at"] = utc_now()[:10]
    for gate in state.get("gates", {}).values():
        if gate.get("status") not in ("passed", "blocked"):
            continue
    write_json(state_path, state)


def _run_subprocess(cmd: list[str], dry_run: bool = False) -> tuple[int, str, str]:
    """运行外部命令，返回 (exit_code, stdout, stderr)"""
    if dry_run:
        print(f"  [DRY-RUN] {' '.join(shlex.quote(c) for c in cmd)}")
        return 0, "", ""
    # errors="replace" 避免子进程输出非 UTF-8 字符（Windows GBK 混输出）时崩
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return result.returncode, result.stdout or "", result.stderr or ""


# Step 1: validate_project
def step1_validate(project: Path, args) -> tuple[int, str]:
    cmd = [sys.executable, str(SCRIPTS / "validate_project.py"), str(project)]
    code, out, err = _run_subprocess(cmd, dry_run=args.dry_run)
    msg = out.strip() or err.strip()
    _update_pipeline_state(project, "stage_1_validated")
    return code, msg


# Step 2: inherit_assets (内嵌，不走 subprocess)
def step2_inherit(project: Path, args) -> tuple[int, str]:
    if args.no_inherit:
        return 0, "[跳过] --no-inherit"
    try:
        output_root = args.output_root or r"C:\Users\qoqu\zidu-animation"
        results = inherit_all(project, output_root=output_root, dry_run=args.dry_run)
        n_ok = sum(1 for r in results if r["status"] == "ok")
        n_skip = sum(1 for r in results if r["status"] == "skip")
        n_fail = sum(1 for r in results if r["status"] not in ("ok", "skip"))
        if n_fail > 0:
            return 2, f"[inherit] {n_ok} 成功，{n_skip} 跳过，{n_fail} 失败"
        _update_pipeline_state(project, "stage_2_inherited")
        return 0, f"[inherit] {n_ok} 成功，{n_skip} 跳过"
    except SystemExit as e:
        return 1, str(e)


# Step 3: compile_asset_manifest
def step3_compile_manifest(project: Path, args) -> tuple[int, str]:
    cmd = [sys.executable, str(SCRIPTS / "compile_asset_manifest.py"), str(project)]
    code, out, err = _run_subprocess(cmd, dry_run=args.dry_run)
    msg = out.strip() or err.strip()
    _update_pipeline_state(project, "stage_3_manifest_compiled")
    return code, msg


# Step 4: 5 个 compile_*_prompts
def step4_compile_prompts(project: Path, args) -> tuple[int, str]:
    if not (project / "source" / "source.md").exists():
        return 1, "[跳过] source.md 不存在，跳过 prompt 编译"
    scripts = [
        "compile_character_prompts.py",
        "compile_scene_prompts.py",
        "compile_prop_prompts.py",
        "compile_storyboard.py",
        "compile_shot_prompts.py",
    ]
    all_output = []
    for script in scripts:
        # 默认开 --update-manifest，让 manifest versions 随 prompt 生成更新
        # （v2.1.0 隐藏 bug 修复：之前默认不开，导致 manifest versions 字段不更新）
        cmd = [sys.executable, str(SCRIPTS / script), str(project), "--update-manifest"]
        code, out, err = _run_subprocess(cmd, dry_run=args.dry_run)
        all_output.append(f"  [{script}] exit={code}")
        if out.strip():
            all_output.append("    " + out.strip().replace("\n", "\n    "))
        if code != 0 and not args.keep_going:
            return code, "\n".join(all_output)
    _update_pipeline_state(project, "stage_4_prompts_compiled")
    return 0, "\n".join(all_output)


# Step 5: prompt_gate_check
def step5_prompt_gate(project: Path, args) -> tuple[int, str]:
    cmd = [sys.executable, str(SCRIPTS / "prompt_gate_check.py"), str(project)]
    code, out, err = _run_subprocess(cmd, dry_run=args.dry_run)
    msg = out.strip() or err.strip()
    _update_pipeline_state(project, "stage_5_prompt_gated")
    return code, msg


# Step 6: unlock_provider_gate
def step6_unlock_provider(project: Path, args) -> tuple[int, str]:
    if args.no_unlock:
        return 0, "[跳过] --no-unlock"
    cmd = [sys.executable, str(SCRIPTS / "unlock_provider_gate.py"), str(project)]
    if args.force_unlock:
        cmd.append("--force")
    code, out, err = _run_subprocess(cmd, dry_run=args.dry_run)
    msg = out.strip() or err.strip()
    _update_pipeline_state(project, "stage_6_provider_unlocked")
    return code, msg


# Step 7: stage7_batch_run
def step7_batch_run(project: Path, args) -> tuple[int, str]:
    if args.no_generate:
        return 0, "[跳过] --no-generate"
    cmd = [sys.executable, str(SCRIPTS / "stage7_batch_run.py"), str(project)]
    if args.batch_size:
        cmd.extend(["--batch-size", str(args.batch_size)])
    if args.dry_run_gen:
        cmd.append("--dry-run")
    if args.gen_type:
        cmd.extend(["--type", args.gen_type])
    code, out, err = _run_subprocess(cmd, dry_run=args.dry_run)
    msg = out.strip() or err.strip()
    _update_pipeline_state(project, "stage_7_image_generated")
    return code, msg


# Step 8: stage8_video_batch (v1.1.8+)
def step8_video_batch(project: Path, args) -> tuple[int, str]:
    if args.no_video:
        return 0, "[跳过] --no-video"
    cmd = [sys.executable, str(SCRIPTS / "stage8_video_batch.py"), str(project)]
    if args.video_only:
        cmd.extend(["--only", args.video_only])
    if args.video_duration:
        cmd.extend(["--duration", str(args.video_duration)])
    if args.video_resolution:
        cmd.extend(["--resolution", args.video_resolution])
    if args.dry_run_video:
        cmd.append("--dry-run")
    code, out, err = _run_subprocess(cmd, dry_run=args.dry_run)
    msg = out.strip() or err.strip()
    _update_pipeline_state(project, "stage_8_video_generated")
    return code, msg


# Step 9: validate_project 复检
def step9_revalidate(project: Path, args) -> tuple[int, str]:
    cmd = [sys.executable, str(SCRIPTS / "validate_project.py"), str(project)]
    code, out, err = _run_subprocess(cmd, dry_run=args.dry_run)
    msg = out.strip() or err.strip()
    _update_pipeline_state(project, "stage_9_revalidated")
    return code, msg


# Step 11: v3.0 视频拼接（6 段 → 30s 主视频）
def step11_video_concat(project: Path, args) -> tuple[int, str]:
    if args.no_video_concat:
        return 0, "[跳过] --no-video-concat"
    cmd = [sys.executable, str(SCRIPTS / "stage9_video_concat.py"), str(project)]
    if args.transition:
        cmd.extend(["--transition", str(args.transition)])
    code, out, err = _run_subprocess(cmd, dry_run=args.dry_run)
    msg = out.strip() or err.strip()
    _update_pipeline_state(project, "stage_9_video_concatenated")
    return code, msg


# Step 12: v3.0 质检① 跨镜相似度（SSIM）
def step12_clip_consistency(project: Path, args) -> tuple[int, str]:
    if args.no_qa:
        return 0, "[跳过] --no-qa"
    cmd = [
        sys.executable, str(SCRIPTS / "quality_check.py"),
        "--project-dir", str(project),
        "--check", "clip_consistency",
    ]
    if args.qa_threshold:
        cmd.extend(["--threshold", str(args.qa_threshold)])
    code, out, err = _run_subprocess(cmd, dry_run=args.dry_run)
    msg = out.strip() or err.strip()
    _update_pipeline_state(project, "stage_9_qa_checked")
    return code, msg


# Step 10: report
def step10_report(project: Path, args, step_results: list[dict]) -> tuple[int, str]:
    n_ok = sum(1 for r in step_results if r["code"] == 0)
    n_warn = sum(1 for r in step_results if r["code"] in (2,))
    n_fail = sum(1 for r in step_results if r["code"] not in (0, 2))
    lines = [
        "",
        "=" * 63,
        f"  Orchestrator 跑完 {len(step_results)} 步: {n_ok} 通过, {n_warn} 警告, {n_fail} 失败",
        "=" * 63,
    ]
    for r in step_results:
        icon = "[OK]" if r["code"] == 0 else ("[WARN]" if r["code"] == 2 else "[FAIL]")
        lines.append(f"  {icon} Step {r['step']}: {r['name']} (exit={r['code']}, {r['elapsed']:.1f}s)")
    lines.append("=" * 63)
    return (1 if n_fail > 0 else 0), "\n".join(lines)


# 步骤注册表
STEPS: list[dict] = [
    {"num": 1, "name": "validate_project", "fn": step1_validate, "desc": "验证项目结构"},
    {"num": 2, "name": "inherit_assets", "fn": step2_inherit, "desc": "跨集继承"},
    {"num": 3, "name": "compile_asset_manifest", "fn": step3_compile_manifest, "desc": "生成 manifest"},
    {"num": 4, "name": "compile_*_prompts", "fn": step4_compile_prompts, "desc": "编译 5 类 prompt"},
    {"num": 5, "name": "prompt_gate_check", "fn": step5_prompt_gate, "desc": "prompt 合法性检查"},
    {"num": 6, "name": "unlock_provider_gate", "fn": step6_unlock_provider, "desc": "解锁 provider"},
    {"num": 7, "name": "stage7_batch_run", "fn": step7_batch_run, "desc": "批量生成图"},
    {"num": 8, "name": "stage8_video_batch", "fn": step8_video_batch, "desc": "批量生成视频 (wan2.7-i2v)"},
    {"num": 9, "name": "validate_project (复检)", "fn": step9_revalidate, "desc": "复检"},
    {"num": 10, "name": "report", "fn": None, "desc": "汇总报告"},  # fn 单独处理
    {"num": 11, "name": "stage9_video_concat", "fn": step11_video_concat, "desc": "v3.0 视频拼接（6 段 → 30s 主视频）"},
    {"num": 12, "name": "quality_check_clip_consistency", "fn": step12_clip_consistency, "desc": "v3.0 质检① 跨镜相似度"},
]


# ════════════════════════════════════════════════════════════════
# 主流程
# ════════════════════════════════════════════════════════════════

def _parse_step_list(s: str) -> set[int]:
    """解析 '1,2,3' 或 '4' 或 '4-7' 格式"""
    result = set()
    for part in s.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            result.update(range(int(a), int(b) + 1))
        else:
            result.add(int(part))
    return result


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Phase 3 治理层端到端 runner（9 步流程）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  %(prog)s C:/Users/qoqu/zidu-animation/demo_ep04
  %(prog)s ./demo_ep04 --keep-going
  %(prog)s ./demo_ep04 --only-steps 1,2,3
  %(prog)s ./demo_ep04 --no-generate   # 跑到 Step 6 为止
  %(prog)s ./demo_ep04 --dry-run        # 只打印命令
        """,
    )
    parser.add_argument("project", help="目标项目目录路径")
    parser.add_argument("--output-root", default=r"C:\Users\qoqu\zidu-animation",
                        help="项目输出根目录（用于找 from_project 目录）")
    parser.add_argument("--start-step", type=int, default=1, help="从第几步开始（默认 1）")
    parser.add_argument("--only-steps", help="只跑指定步骤，例 '1,2,3' 或 '4-7'")
    parser.add_argument("--keep-going", action="store_true", help="遇错继续，不中断")
    parser.add_argument("--no-inherit", action="store_true", help="跳过 Step 2 跨集继承")
    parser.add_argument("--no-unlock", action="store_true", help="跳过 Step 6 解锁 provider")
    parser.add_argument("--no-generate", action="store_true", help="跳过 Step 7 批量生成（跑到 Step 6 为止）")
    parser.add_argument("--no-video", action="store_true", help="跳过 Step 8 视频生成（跑到 Step 7 为止）")
    parser.add_argument("--no-video-concat", action="store_true", help="跳过 Step 11 视频拼接（v3.0）")
    parser.add_argument("--no-qa", action="store_true", help="跳过 Step 12 质检（v3.0）")
    parser.add_argument("--transition", type=float, default=0.0, help="Step 11 拼接转场秒数（默认 0）")
    parser.add_argument("--qa-threshold", type=float, default=0.7, help="Step 12 跨镜相似度 WARN 阈值（默认 0.7）")
    parser.add_argument("--force-unlock", action="store_true", help="unlock provider 时跳过 API key 检查")
    parser.add_argument("--batch-size", type=int, help="stage7_batch_run 批大小")
    parser.add_argument("--gen-type", help="stage7_batch_run 类型过滤 (character/scene/prop/storyboard/shot)")
    parser.add_argument("--video-only", help="stage8_video_batch 限定 shot (逗号分隔, 如 SH01_01,SH02_01)")
    parser.add_argument("--video-duration", type=int, default=5, help="stage8_video_batch 视频时长 (5 或 10)")
    parser.add_argument("--video-resolution", default="720P", help="stage8_video_batch 分辨率 (720P 或 1080P)")
    parser.add_argument("--dry-run-video", action="store_true", help="stage8_video_batch dry-run 模式")
    parser.add_argument("--dry-run-gen", action="store_true", help="stage7_batch_run 用 dry_run 模式")
    parser.add_argument("--dry-run", action="store_true", help="只打印命令不执行")

    args = parser.parse_args()
    project = Path(args.project).resolve()
    if not project.exists():
        print(f"FAIL 项目目录不存在：{project}")
        return 1

    # 计算要跑的步骤
    if args.only_steps:
        steps_to_run = _parse_step_list(args.only_steps)
    else:
        steps_to_run = set(range(args.start_step, len(STEPS) + 1))

    # 显式 disable 的步骤移除
    if args.no_inherit:
        steps_to_run.discard(2)
    if args.no_unlock:
        steps_to_run.discard(6)
    if args.no_generate:
        steps_to_run.discard(7)
    if args.no_video:
        steps_to_run.discard(8)
    if args.no_video_concat:
        steps_to_run.discard(11)
    if args.no_qa:
        steps_to_run.discard(12)

    print(f"[orchestrator] 项目: {rel_display(project)}")
    print(f"[orchestrator] 计划步骤: {sorted(steps_to_run)}")
    if args.dry_run:
        print(f"[orchestrator] DRY-RUN 模式：只打印不执行")
    print()

    # 跑步骤
    step_results: list[dict] = []
    for step_def in STEPS:
        num = step_def["num"]
        if num not in steps_to_run:
            continue

        name = step_def["name"]
        fn = step_def["fn"]
        desc = step_def["desc"]
        print(f"── Step {num}: {name} ({desc}) ──")

        t0 = time.time()
        if num == 10:
            # report 单独处理（需 step_results）
            code, msg = step10_report(project, args, step_results)
        else:
            code, msg = fn(project, args)
        elapsed = time.time() - t0

        # 输出（每步最多 12 行）
        if msg:
            for line in msg.splitlines()[:12]:
                print(f"  {line}")
            if len(msg.splitlines()) > 12:
                print(f"  ... ({len(msg.splitlines()) - 12} more lines)")

        step_results.append({
            "step": num,
            "name": name,
            "code": code,
            "elapsed": elapsed,
        })

        if code not in (0, 2):
            print(f"  [FAIL] 失败 (exit={code})")
            if not args.keep_going:
                print(f"\n[orchestrator] 中断（用 --keep-going 继续）")
                return code
        elif code == 2:
            print(f"  [WARN] 警告 (exit=2)")
        else:
            print(f"  [OK] 通过 ({elapsed:.1f}s)")
        print()

    n_fail = sum(1 for r in step_results if r["code"] not in (0, 2))
    return 1 if n_fail > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
