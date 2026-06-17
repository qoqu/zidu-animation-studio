#!/usr/bin/env python3
"""
compile_asset_manifest.py — 从 source.md 生成 ctl/asset_manifest.json

对应 Stage 2：在 Stage 0（剧本）完成后、Stage 3（角色母图）前使用。

行为：
  1. 解析 source.md，提取角色/场景/道具/剧情段落
  2. 生成 ctl/asset_manifest.json（每个资产一条记录）
  3. 保留现有已 approved 资产的状态和版本记录
  4. 自动添加 SB01 故事板占位（draft 状态）

用法：
  python compile_asset_manifest.py <project_dir> [--source PATH] [--out PATH] [--force]
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import sys
from pathlib import Path

# 允许 scripts/ 同级目录互相 import
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json, rel_display, utc_now, VALID_STATUSES  # noqa: E402
from compile_common import parse_source_md  # noqa: E402


def make_asset(
    asset_id: str,
    asset_type: str,
    name: str,
    source_ref: str,
    status: str = "draft",
    metadata: dict | None = None,
) -> dict:
    """构造一个 asset_manifest 条目"""
    asset = {
        "asset_id": asset_id,
        "type": asset_type,
        "name": name,
        "status": status,
        "source_ref": source_ref,
        "versions": [],
    }
    if metadata:
        asset["metadata"] = metadata
    return asset


def build_manifest_from_source(
    source_path: Path,
    project_root: Path,
) -> dict:
    """从 source.md 解析并构造 manifest"""
    parsed = parse_source_md(source_path)
    source_rel = rel_display(source_path)
    assets: list[dict] = []

    # 角色（含 structured 4 维度作为 metadata）
    for c in parsed["characters"]:
        metadata = {}
        if c.get("structured"):
            # structured 字段为 4 维度（年龄/职业/服装/性格/视觉锚点）
            metadata = dict(c["structured"])
        assets.append(make_asset(
            c["asset_id"], "character", c["name"],
            f"{source_rel}#主要角色",
            metadata=metadata or None,
        ))

    # 场景
    for s in parsed["scenes"]:
        metadata = {}
        if s.get("structured"):
            metadata = dict(s["structured"])
        assets.append(make_asset(
            s["asset_id"], "scene", s["name"],
            f"{source_rel}#主要场景",
            metadata=metadata or None,
        ))

    # 道具
    for p in parsed["props"]:
        metadata = {}
        if p.get("structured"):
            metadata = dict(p["structured"])
        assets.append(make_asset(
            p["asset_id"], "prop", p["name"],
            f"{source_rel}#关键道具",
            metadata=metadata or None,
        ))

    # 故事板（占位：每集一个 SB01）
    plot_count = len(parsed.get("plot", []))
    sb_name = f"六格故事板（{plot_count} 个剧情段落）" if plot_count else "六格故事板"
    assets.append(make_asset(
        "SB01", "storyboard", sb_name,
        f"{source_rel}#剧情段落",
    ))

    return {
        "schema_version": "1.1.0",
        "generated_at": utc_now(),
        "source_file": source_rel,
        "plot_count": plot_count,
        "assets": assets,
    }


def merge_with_existing(new_manifest: dict, existing: dict | None) -> dict:
    """保留现有 manifest 中已 approved 资产的状态和版本

    Phase 3 增强：保留 existing 中 status=approved 但 new 中没有的资产。
    动机：inherit_assets 跨集继承写入的资产（如 demo_ep04 继承 demo_ep01 的 C01），
    如果 source.md 重建时不包含该资产，不能被覆盖丢失。
    """
    if not existing:
        return new_manifest

    existing_by_id: dict[str, dict] = {
        a["asset_id"]: a for a in existing.get("assets", [])
        if a.get("asset_id")
    }
    new_ids = {a["asset_id"] for a in new_manifest["assets"]}

    for asset in new_manifest["assets"]:
        aid = asset["asset_id"]
        if aid in existing_by_id:
            ea = existing_by_id[aid]
            old_status = ea.get("status")
            if old_status in VALID_STATUSES:
                asset["status"] = old_status
            asset["versions"] = ea.get("versions", [])
            # 保留 source_ref 覆盖
            if ea.get("source_ref"):
                asset["source_ref"] = ea["source_ref"]

    # 追加 existing 中 approved 但 new 没有的资产（inherit 保护）
    for aid, ea in existing_by_id.items():
        if aid in new_ids:
            continue
        if ea.get("status") != "approved":
            continue
        # 保留 inherit / approved 资产
        new_manifest["assets"].append(ea)

    return new_manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="从 source.md 编译 ctl/asset_manifest.json"
    )
    parser.add_argument("project", help="项目目录路径")
    parser.add_argument("--source", help="源文件路径（默认 source/source.md）")
    parser.add_argument("--out", help="输出路径（默认 ctl/asset_manifest.json）")
    parser.add_argument(
        "--force", action="store_true",
        help="忽略现有 manifest（不保留 approved 状态）"
    )
    args = parser.parse_args()

    project = Path(args.project).resolve()
    if not project.exists():
        print(f"FAIL 项目目录不存在：{project}")
        return 1

    source = Path(args.source) if args.source else project / "source" / "source.md"
    if not source.exists():
        print(f"FAIL 源文件不存在：{source}")
        return 1

    out = Path(args.out) if args.out else project / "ctl" / "asset_manifest.json"

    # 加载现有 manifest（如果存在）
    existing = None
    if out.exists() and not args.force:
        try:
            existing = read_json(out)
        except Exception as e:
            print(f"WARN 读取现有 manifest 失败：{e}")

    # 构造新 manifest
    new_manifest = build_manifest_from_source(source, project)
    new_manifest = merge_with_existing(new_manifest, existing)

    write_json(out, new_manifest)
    print(f"OK 生成 {rel_display(out)}：{len(new_manifest['assets'])} 个资产")
    for a in new_manifest["assets"]:
        print(f"  - {a['asset_id']:6s} {a['type']:10s} {a['status']:18s} {a['name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
