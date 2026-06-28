#!/usr/bin/env python3
"""apply_style_baseline_prefix.py — 按文件类型注入对应美术基底 prefix v4.0.23

A 方案治本：拆分 role_prefix（角色图用）和 scene_prefix（场景图用）。
v4.0.22 之前所有 prompt 都注入同一个 prefix（第一词"定妆人像"），
导致场景图被强制画人物身份板。本脚本根据文件名前缀（C0*/S0*/P0*/SB*/SH*）
自动选择 role_prefix / scene_prefix / prop_prefix。

用法:
  python scripts/apply_style_baseline_prefix.py --project <项目路径> [--dry-run]
  python scripts/apply_style_baseline_prefix.py --project <项目路径> --baseline realistic_costume_drama
"""
import sys, os, json, argparse, re
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
BASELINES_FILE = STUDIO_ROOT / "prompts" / "_style_baselines" / "style_baselines.json"


def load_baselines():
    with open(BASELINES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def detect_asset_type(stem: str) -> str:
    """根据文件名前缀判定资产类型"""
    if stem.startswith("C"):
        return "character"
    elif stem.startswith("S") and not stem.startswith("SB") and not stem.startswith("SH"):
        return "scene"
    elif stem.startswith("P"):
        return "prop"
    elif stem.startswith("SB"):
        return "storyboard"
    elif stem.startswith("SH"):
        return "shot"
    return "generic"


def pick_prefix(baseline: dict, asset_type: str) -> str:
    """根据资产类型选 prefix；优先用专用字段，回退到 prefix"""
    if asset_type == "character" and "role_prefix" in baseline:
        return baseline["role_prefix"]
    if asset_type == "scene" and "scene_prefix" in baseline:
        return baseline["scene_prefix"]
    if asset_type == "prop" and "prop_prefix" in baseline:
        return baseline["prop_prefix"]
    return baseline["prefix"]


def replace_prefix_in_file(file_path: Path, new_prefix: str, baseline_name: str, asset_type: str, dry_run: bool = False) -> tuple[bool, str]:
    """把 【美术基底前缀】 段的 body 替换为 new_prefix。

    文件结构（v4.0.22 注入后）:
      【美术基底前缀】
      <prefix 文本（一行或一段）>
      <空行>
      【场景适配补充关键词】（仅场景图追加）  ← 仅 scene
      <scene_supplement 文本>                    ← 仅 scene
      <空行>
      【全局统一后缀】
      ...
    """
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    # 找到【美术基底前缀】到【全局统一后缀】之间的范围
    pattern = re.compile(
        r"(【美术基底前缀】\n)(.*?)(\n\n【全局统一后缀】)",
        re.DOTALL,
    )
    m = pattern.search(content)
    if not m:
        return False, f"未找到 【美术基底前缀】 段"

    old_body = m.group(2).strip()

    if asset_type == "scene":
        new_body = f"{new_prefix}\n\n【场景适配补充关键词】（仅场景图追加）"
    else:
        new_body = new_prefix

    new_content = content[: m.start(2)] + new_body + content[m.end(2):]

    if dry_run:
        return True, f"[DRY-RUN] {old_body[:40]}... → {new_prefix[:40]}..."

    with open(file_path, "w", encoding="utf-8") as f:
        f.write(new_content)
    return True, f"OK: {old_body[:40]}... → {new_prefix[:40]}..."


def main():
    parser = argparse.ArgumentParser(description="按文件类型注入美术基底 prefix v4.0.23")
    parser.add_argument("--project", required=True, help="项目根目录")
    parser.add_argument("--baseline", default="realistic_costume_drama", help="基底 ID")
    parser.add_argument("--dry-run", action="store_true", help="只打印不写文件")
    parser.add_argument("--type", choices=["auto", "character", "scene", "prop", "storyboard", "shot"],
                        default="auto", help="强制指定资产类型（默认自动判定）")
    args = parser.parse_args()

    data = load_baselines()
    if args.baseline not in data["baselines"]:
        print(f"ERROR: 基底 {args.baseline} 不存在")
        sys.exit(1)
    baseline = data["baselines"][args.baseline]

    project_path = Path(args.project)
    prompts_dirs = [
        project_path / "prompts" / "formal_prompts",
        project_path / "prompts" / "character_prompts",
        project_path / "prompts" / "scene_prompts",
    ]

    prompt_files = []
    for d in prompts_dirs:
        if d.exists():
            prompt_files.extend(d.glob("*.md"))
    # 排除 SB* 和 SH*（故事板/分镜文件不注入 prefix，由 shot pipeline 单独处理）
    prompt_files = [f for f in prompt_files if not f.stem.startswith("SB") and not f.stem.startswith("SH")]

    if not prompt_files:
        print(f"WARN: {project_path} 下没有 prompt 文件")
        return

    print(f"项目: {project_path}")
    print(f"基底: {args.baseline} ({baseline['name']})")
    print(f"扫描: {len(prompt_files)} 个 prompt 文件（含 {sum(1 for f in prompt_files if detect_asset_type(f.stem) == 'character')} 角色 / {sum(1 for f in prompt_files if detect_asset_type(f.stem) == 'scene')} 场景 / {sum(1 for f in prompt_files if detect_asset_type(f.stem) == 'prop')} 道具）")
    print()

    pass_count = 0
    fail_count = 0
    for pf in sorted(prompt_files, key=lambda x: x.stem):
        asset_type = args.type if args.type != "auto" else detect_asset_type(pf.stem)
        new_prefix = pick_prefix(baseline, asset_type)
        ok, msg = replace_prefix_in_file(pf, new_prefix, baseline["name"], asset_type, dry_run=args.dry_run)
        marker = "  PASS" if ok else "  FAIL"
        if not ok:
            marker = "  SKIP"
        print(f"{marker} {pf.name:30s} [{asset_type:10s}] {msg}")
        if ok:
            pass_count += 1
        else:
            fail_count += 1

    print()
    print(f"=== 结果 ===")
    print(f"PASS/SKIP: {pass_count}")
    print(f"FAIL:      {fail_count}")
    if fail_count > 0 and not args.dry_run:
        sys.exit(1)


if __name__ == "__main__":
    main()
