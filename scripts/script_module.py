#!/usr/bin/env python3
"""
剧本生成子模块 - 独立运行
功能：从小说到完整剧本，不依赖视频生成流程
输出：对齐全流程项目骨架，产物直接可接 Stage 1-9
使用：python scripts/script_module.py --novel <path> --slug <项目名> --title <标题>
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "PROJECT_TEMPLATE"


def _child_env():
    return {**os.environ, 'PYTHONIOENCODING': 'utf-8'}


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', env=_child_env())


def create_project(slug: str, title: str, output_root: Path) -> Path:
    """拷贝项目骨架 + 写入 project_spec.json"""
    project_dir = output_root / slug
    if project_dir.exists():
        print(f"[警告] 项目目录已存在，将复用: {project_dir}")
    else:
        shutil.copytree(TEMPLATE, project_dir)
        print(f"[创建] 项目骨架: {project_dir}")

    spec_path = project_dir / "ctl" / "project_spec.json"
    if spec_path.exists():
        with open(spec_path, "r", encoding="utf-8") as f:
            spec = json.load(f)
    else:
        spec = {}
    spec["project_id"] = slug
    spec["title"] = title
    with open(spec_path, "w", encoding="utf-8") as f:
        json.dump(spec, f, ensure_ascii=False, indent=2)
    print(f"[写入] project_spec.json: {spec_path}")

    return project_dir


def run_adapt_novel(novel_path: str, source_dir: Path) -> Path:
    """小说分析 → source/analysis_report.md + source/character_profiles.md"""
    script = Path(__file__).parent / "adapt_novel.py"
    source_dir.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, str(script), novel_path, "--output-dir", str(source_dir)]
    print("[运行] 小说分析...")
    r = _run(cmd)
    print(r.stdout)
    if r.returncode != 0:
        print(f"[FAIL] {r.stderr}")
        raise SystemExit(1)
    return source_dir / "analysis_report.md"


def run_plan_episodes(analysis_path: Path, characters_path: Path, source_dir: Path, episodes: int = 80) -> Path:
    """分集规划 → source/episode_plan.md"""
    script = Path(__file__).parent / "plan_episodes.py"
    source_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, str(script),
        "--analysis", str(analysis_path),
        "--characters", str(characters_path),
        "--episodes", str(episodes),
        "--output-dir", str(source_dir)
    ]
    print("[运行] 分集规划...")
    r = _run(cmd)
    print(r.stdout)
    if r.returncode != 0:
        print(f"[FAIL] {r.stderr}")
        raise SystemExit(1)
    return source_dir / "episode_plan.md"


def run_write_episode(plan_path: Path, characters_path: Path, episode: int, episodes_dir: Path):
    """单集模板生成 → episodes/第NN集.md"""
    script = Path(__file__).parent / "write_episode.py"
    episodes_dir.mkdir(parents=True, exist_ok=True)
    cmd = [
        sys.executable, str(script),
        "--plan", str(plan_path),
        "--characters", str(characters_path),
        "--episode", str(episode),
        "--output-dir", str(episodes_dir)
    ]
    print(f"[运行] 生成第{episode}集模板...")
    r = _run(cmd)
    if r.returncode != 0:
        print(f"[FAIL] 第{episode}集: {r.stderr}")
    else:
        print(f"[OK] 第{episode}集")
    return r.returncode == 0


def run_unified_check(episode_path: Path):
    """统一校验（委托 check_episode.py）"""
    checker = Path(__file__).parent / "check_episode.py"
    cmd = [sys.executable, str(checker), str(episode_path)]
    print("[运行] 统一校验...")
    r = _run(cmd)
    print(r.stdout)
    return r.returncode == 0


def main():
    parser = argparse.ArgumentParser(
        description="剧本生成子模块 - 从小说到完整剧本（输出对齐全流程项目骨架）"
    )
    parser.add_argument("--novel", required=True, help="小说文件路径 (.txt)")
    parser.add_argument("--slug", required=True, help="项目短名（字母+连字符，如 rebirth-stepmom）")
    parser.add_argument("--title", required=True, help="项目中文标题（如 重生后我成了前夫的后妈）")
    parser.add_argument("--episodes", type=int, default=80, help="总集数 (默认80)")
    parser.add_argument("--output-root", default=None, help="项目根目录 (默认: workspace/projects)")
    parser.add_argument("--check", action="store_true", help="生成后运行统一校验（仅首集）")

    args = parser.parse_args()

    # 确定输出根目录
    if args.output_root:
        output_root = Path(args.output_root)
    else:
        # 默认统一到 workspace 根目录下的 projects/
        output_root = ROOT.parent.parent / "projects"

    output_root.mkdir(parents=True, exist_ok=True)

    print(f"[启动] 剧本生成子模块")
    print(f"[输入] 小说: {args.novel}")
    print(f"[项目] slug={args.slug}, title={args.title}")
    print(f"[输出] 根目录: {output_root}")
    print(f"[数据] 计划集数: {args.episodes}")
    print()

    # Step 0: 创建项目骨架
    project_dir = create_project(args.slug, args.title, output_root)
    source_dir = project_dir / "source"
    episodes_dir = project_dir / "episodes"

    # Step 1: 小说分析
    analysis_path = run_adapt_novel(args.novel, source_dir)

    # Step 2: 分集规划
    characters_path = source_dir / "character_profiles.md"
    plan_path = run_plan_episodes(analysis_path, characters_path, source_dir, args.episodes)

    # Step 3: 首集模板
    run_write_episode(plan_path, characters_path, 1, episodes_dir)

    # Step 4: 统一校验（可选）
    if args.check:
        ep1 = episodes_dir / "第01集.md"
        if ep1.exists():
            run_unified_check(ep1)

    # 写项目调度文件
    schedule_path = source_dir / "project_schedule.md"
    schedule_path.write_text(
        f"# {args.title} - 项目调度\n\n"
        f"- slug: {args.slug}\n"
        f"- 总集数: {args.episodes}\n"
        f"- 项目目录: {project_dir}\n"
        f"- 状态: 剧本生成阶段完成\n",
        encoding="utf-8"
    )

    print()
    print("[OK] 剧本生成完成！")
    print(f"[项目] 目录: {project_dir}")
    print(f"[文件] 分析报告: {analysis_path}")
    print(f"[文件] 角色档案: {characters_path}")
    print(f"[文件] 分集规划: {plan_path}")
    print(f"[文件] 首集模板: {episodes_dir / '第01集.md'}")
    print()
    print("[目录结构]（已对齐全流程项目骨架）:")
    print(f"  {args.slug}/")
    print(f"    source/       ← 分析报告 + 角色档案 + 分集规划")
    print(f"    episodes/     ← 单集剧本")
    print(f"    ctl/          ← 项目配置 + 状态")
    print(f"    assets/       ← 角色/场景/道具/分镜母图（待填充）")
    print(f"    prompts/      ← 出图/视频 Prompt（待填充）")
    print(f"    output/       ← 渲染输出")
    print(f"    reviews/      ← 审查记录")
    print()
    print("[提示]")
    print("- 使用 --check 参数运行统一校验")
    print("- 编辑 episodes/ 下的模板填充每集正文")
    print("- 完成后可直接进入 Stage 1（场景母图）继续全流程")


if __name__ == "__main__":
    main()

