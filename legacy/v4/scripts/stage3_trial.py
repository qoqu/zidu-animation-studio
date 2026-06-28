"""stage3_trial.py — Stage 3 试生成（薄壳包装）

按方案 v2.0 (2.1 节)，包 stage7_batch_run.py 跑 character/scene/prop 资产试生成。
每个资产单独一次 batch（batch_size=1），输出 v001.png，标 needs_user_review。

用法：
  python scripts\stage3_trial.py <project_dir>
  python scripts\stage3_trial.py <project_dir> --type character
  python scripts\stage3_trial.py <project_dir> --dry-run
"""
import sys
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)
import subprocess
import argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_batch(project: Path, asset_type: str, args) -> int:
    """subprocess 调 stage7_batch_run.py 跑单 type 单批次"""
    cmd = [
        sys.executable,
        str(ROOT / "scripts" / "stage7_batch_run.py"),
        str(project),
        "--type", asset_type,
        "--batch-size", "1",
        "--max-batches", "1",
    ]
    if args.bypass_gate:
        cmd.append("--bypass-gate")
    if args.dry_run:
        cmd.extend(["--provider", "dry-run"])
    if args.provider != "auto":
        cmd.extend(["--provider", args.provider])

    print(f"\n=== stage3_trial: 跑 {asset_type} 资产试生成 ===")
    print(f"CMD: {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=str(ROOT))
    return result.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Stage 3 试生成（薄壳包装 stage7_batch_run.py）"
    )
    parser.add_argument("project", help="项目目录")
    parser.add_argument(
        "--type",
        choices=["character", "scene", "prop", "all"],
        default="all",
        help="资产类型（默认 all = character + scene + prop）",
    )
    parser.add_argument("--provider", default="auto", help="Provider")
    parser.add_argument("--bypass-gate", action="store_true", help="跳 provider_gate")
    parser.add_argument("--dry-run", action="store_true", help="dry-run 模式")
    args = parser.parse_args()

    project = Path(args.project).resolve()
    if not project.exists():
        print(f"FAIL 项目目录不存在: {project}")
        return 1

    types = ["character", "scene", "prop"] if args.type == "all" else [args.type]
    exit_code = 0
    for t in types:
        rc = run_batch(project, t, args)
        if rc != 0:
            print(f"WARN {t} 跑出非 0 退出码 {rc}，继续下一个类型")
            exit_code = rc

    print(f"\n=== stage3_trial 完成 (exit={exit_code}) ===")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
