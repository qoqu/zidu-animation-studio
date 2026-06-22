#!/usr/bin/env python3
"""style_baseline.py — 美术基底 CLI 工具 v4.0.23

命令:
  list                              列出 13 套基底
  show <baseline_id>                显示某套基底详情
  validate --project <path>         自检项目所有 prompt 是否含所选基底
  apply --project <path> --baseline <id> --file <path> [--type scene|character|prop|storyboard|shot]
                                    注入基底前缀到指定 prompt 文件（v4.0.23：按类型选 role_prefix/scene_prefix）

参考:
  - prompts/_style_baselines/style_baselines.json
  - references/visual_style_unification_strategy.md
  - references/visual_style_baselines.md
"""
import sys, os, json, argparse
from pathlib import Path

STUDIO_ROOT = Path(__file__).resolve().parent.parent
BASELINES_FILE = STUDIO_ROOT / "prompts" / "_style_baselines" / "style_baselines.json"

def load_baselines():
    with open(BASELINES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def cmd_list(args):
    data = load_baselines()
    print("=" * 70)
    print(f"13 套美术基底 (schema {data['schema_version']}, v{data['metadata']['version']})")
    print("=" * 70)
    for cat in data["categories"]:
        print(f"\n【{cat['name']}】")
        for bid in cat["baselines"]:
            b = data["baselines"][bid]
            print(f"  {bid:30s} | {b['name']:30s} | 适用: {', '.join(b['suitable_genres'][:3])}")
    print()

def cmd_show(args):
    data = load_baselines()
    bid = args.baseline_id
    if bid not in data["baselines"]:
        print(f"ERROR: 基底 {bid} 不存在。可用: {', '.join(data['baselines'].keys())}")
        sys.exit(1)
    b = data["baselines"][bid]
    print("=" * 70)
    print(f"基底 ID: {b['id']}")
    print(f"名称: {b['name']}")
    print(f"分类: {b['category']}")
    print(f"风格定位: {b['style_positioning']}")
    print(f"\n--- prefix ---")
    print(b["prefix"])
    print(f"\n--- negative ---")
    print(b["negative"])
    print(f"\n--- scene_supplement（仅场景图）---")
    print(b["scene_supplement"])
    print(f"\n--- core_features ---")
    for k, v in b["core_features"].items():
        print(f"  {k}: {v}")
    print(f"\n--- 适用题材 ---")
    print(", ".join(b["suitable_genres"]))
    print(f"\n--- parameters ---")
    for k, v in b["parameters"].items():
        print(f"  {k}: {v}")
    print(f"\n--- global_suffix (所有基底共用) ---")
    print(data["global_suffix"])
    print("=" * 70)

def detect_asset_type(stem: str) -> str:
    """根据文件名前缀判定资产类型（v4.0.23）"""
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
    """根据资产类型选 prefix；优先用专用字段，回退到 prefix（v4.0.23）"""
    if asset_type == "character" and "role_prefix" in baseline:
        return baseline["role_prefix"]
    if asset_type == "scene" and "scene_prefix" in baseline:
        return baseline["scene_prefix"]
    if asset_type == "prop" and "prop_prefix" in baseline:
        return baseline["prop_prefix"]
    return baseline["prefix"]


def cmd_validate(args):
    data = load_baselines()
    project_path = Path(args.project)
    spec_file = project_path / "ctl" / "project_spec.json"
    if not spec_file.exists():
        print(f"ERROR: 项目 {project_path} 没有 ctl/project_spec.json")
        sys.exit(1)
    with open(spec_file, "r", encoding="utf-8") as f:
        spec = json.load(f)
    baseline_id = spec.get("style_baseline")
    if not baseline_id:
        print(f"ERROR: project_spec.json 没有 style_baseline 字段")
        sys.exit(1)
    if baseline_id not in data["baselines"]:
        print(f"ERROR: 选定基底 {baseline_id} 不在 13 套中")
        sys.exit(1)
    b = data["baselines"][baseline_id]

    print(f"项目: {project_path}")
    print(f"选定基底: {baseline_id} ({b['name']})")
    print(f"指纹策略: v4.0.23 按文件类型选 role_prefix/scene_prefix")
    print()

    # 扫描所有 prompt 文件
    prompts_dirs = [
        project_path / "prompts" / "formal_prompts",
        project_path / "prompts" / "character_prompts",
        project_path / "prompts" / "scene_prompts",
    ]
    prompt_files = []
    for d in prompts_dirs:
        if d.exists():
            prompt_files.extend(d.glob("*.md"))
    # 排除 SB*（Stage 4 故事板文件，不是 prompt 文件）
    prompt_files = [f for f in prompt_files if not f.stem.startswith("SB")]
    if not prompt_files:
        print("WARN: 未找到任何 prompt 文件")
        return

    pass_count = 0
    fail_count = 0
    for pf in prompt_files:
        with open(pf, "r", encoding="utf-8") as f:
            content = f.read()
        asset_type = detect_asset_type(pf.stem)
        prefix = pick_prefix(b, asset_type)
        prefix_keyword = prefix[:30]  # 用前 30 字作为指纹
        if prefix_keyword in content:
            print(f"  PASS {pf.name:30s} [{asset_type:10s}]")
            pass_count += 1
        else:
            print(f"  FAIL {pf.name:30s} [{asset_type:10s}] - 缺少基底前缀 ({prefix_keyword}...)")
            fail_count += 1

    print(f"\n=== 验证结果 ===")
    print(f"PASS: {pass_count}")
    print(f"FAIL: {fail_count}")
    print(f"TOTAL: {len(prompt_files)}")
    if fail_count > 0:
        sys.exit(1)

def cmd_apply(args):
    data = load_baselines()
    project_path = Path(args.project)
    baseline_id = args.baseline
    file_path = Path(args.file)
    asset_type = args.type or "auto"

    if baseline_id not in data["baselines"]:
        print(f"ERROR: 基底 {baseline_id} 不存在")
        sys.exit(1)
    b = data["baselines"][baseline_id]

    if not file_path.exists():
        print(f"ERROR: 文件 {file_path} 不存在")
        sys.exit(1)

    # 读取现有内容
    with open(file_path, "r", encoding="utf-8") as f:
        content = f.read()

    # 自动判定类型
    if asset_type == "auto":
        asset_type = detect_asset_type(file_path.stem)

    # 构造新前缀（v4.0.23：按文件类型选 role_prefix/scene_prefix）
    base_prefix = pick_prefix(b, asset_type)
    if asset_type == "scene":
        new_prefix = f"{base_prefix}，{b['scene_supplement']}，{data['global_suffix']}"
    else:
        new_prefix = f"{base_prefix}，{data['global_suffix']}"

    # 替换 prompt 文件的 prompt 段（从 "# Prompt" 标题后开始）
    # 假设文件结构: 标题 → 概述 → ## Prompt → 大段文本
    marker = "## Prompt"
    if marker in content:
        parts = content.split(marker, 1)
        # 保留 prompt 段后可能存在的 negative 段
        prompt_section = parts[1].lstrip("\n")
        new_prompt_section = f"\n{new_prefix}\n\n{prompt_section}"
        new_content = parts[0] + marker + new_prompt_section

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(new_content)
        print(f"OK: 注入基底 {baseline_id} ({asset_type}) 到 {file_path.name}")
    else:
        print(f"WARN: {file_path.name} 没有 '## Prompt' 段，未注入")
        sys.exit(1)

    # 同时更新 project_spec.json
    spec_file = project_path / "ctl" / "project_spec.json"
    if spec_file.exists():
        with open(spec_file, "r", encoding="utf-8") as f:
            spec = json.load(f)
        spec["style_baseline"] = baseline_id
        with open(spec_file, "w", encoding="utf-8") as f:
            json.dump(spec, f, ensure_ascii=False, indent=2)
        print(f"OK: 更新 {spec_file} style_baseline={baseline_id}")

def main():
    parser = argparse.ArgumentParser(description="美术基底 CLI v4.0.23")
    subparsers = parser.add_subparsers(dest="command", help="子命令")

    p_list = subparsers.add_parser("list", help="列出 13 套基底")
    p_list.set_defaults(func=cmd_list)

    p_show = subparsers.add_parser("show", help="显示某套基底详情")
    p_show.add_argument("baseline_id", help="基底 ID")
    p_show.set_defaults(func=cmd_show)

    p_validate = subparsers.add_parser("validate", help="自检项目所有 prompt")
    p_validate.add_argument("--project", required=True, help="项目根目录路径")
    p_validate.set_defaults(func=cmd_validate)

    p_apply = subparsers.add_parser("apply", help="注入基底前缀到指定文件")
    p_apply.add_argument("--project", required=True, help="项目根目录路径")
    p_apply.add_argument("--baseline", required=True, help="基底 ID")
    p_apply.add_argument("--file", required=True, help="prompt 文件路径")
    p_apply.add_argument("--type", choices=["auto", "character", "scene", "prop", "storyboard", "shot", "generic"],
                         default="auto", help="资产类型（默认自动判定）")
    p_apply.set_defaults(func=cmd_apply)

    args = parser.parse_args()
    if not args.command:
        parser.print_help()
        sys.exit(1)
    args.func(args)

if __name__ == "__main__":
    main()
