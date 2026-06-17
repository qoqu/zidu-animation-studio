#!/usr/bin/env python3
"""
review_dashboard.py — Review Gate 交互界面（决策 5 落地：手动确认）

功能：
  --list               列出所有待 review 的资产
  --show ASSET         显示某资产详情（最新 image version + 状态）
  --approve AID VID    批准指定版本的图片，更新 manifest.status = approved
  --reject AID VID     拒绝指定版本，标记下次 batch 重做
  --open AID           用系统默认程序打开图片（决策 5 快速确认）
  --interactive        交互模式：依次 review 待 review 的资产

review 记录写到 ctl/reviews/{review_id}.json（符合 review.schema.json）
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json, rel_display, utc_now  # noqa: E402


# ════════════════════════════════════════════════════════════════
# 数据访问
# ════════════════════════════════════════════════════════════════

def get_manifest(project: Path) -> dict:
    return read_json(project / "ctl" / "asset_manifest.json")


def find_asset(manifest: dict, asset_id: str) -> dict | None:
    return next((a for a in manifest.get("assets", []) if a["asset_id"] == asset_id), None)


def get_latest_image_version(asset: dict) -> dict | None:
    images = [v for v in asset.get("versions", []) if v.get("type") == "image"]
    return images[-1] if images else None


def get_image_path(project: Path, asset: dict, version: dict) -> Path:
    rel = version.get("file", "")
    if not rel:
        raise FileNotFoundError(f"version {version.get('version_id')} 无 file 字段")
    # 兼容两种基准
    cand1 = project / rel
    if cand1.exists():
        return cand1
    from common import ROOT
    cand2 = ROOT / rel
    if cand2.exists():
        return cand2
    raise FileNotFoundError(f"找不到图片：{rel}")


def list_pending(project: Path) -> list[dict]:
    """列出所有需要 review 的资产（needs_user_review 状态）"""
    manifest = get_manifest(project)
    pending = []
    for asset in manifest.get("assets", []):
        latest = get_latest_image_version(asset)
        if not latest:
            continue
        if latest.get("status") != "needs_user_review":
            continue
        if asset.get("status") != "needs_user_review":
            continue
        pending.append({
            "asset_id": asset["asset_id"],
            "name": asset["name"],
            "type": asset["type"],
            "version_id": latest.get("version_id"),
            "image_path": latest.get("file"),
            "is_i2i": latest.get("is_i2i", False),
            "created_at": latest.get("created_at"),
        })
    return pending


# ════════════════════════════════════════════════════════════════
# Review 记录
# ════════════════════════════════════════════════════════════════

def write_review_file(project: Path, review: dict) -> Path:
    reviews_dir = project / "ctl" / "reviews"
    reviews_dir.mkdir(parents=True, exist_ok=True)
    path = reviews_dir / f"{review['review_id']}.json"
    write_json(path, review)
    return path


def make_review(
    asset_id: str, version_id: str, status: str,
    issues: list[str], reviewer: str = "user",
) -> dict:
    review_id = f"rev_{asset_id}_{version_id}_{utc_now().replace(':', '').replace('-', '').replace('Z', '')}"
    return {
        "schema_version": "1.0.0",
        "review_id": review_id,
        "asset_id": asset_id,
        "asset_version": version_id,
        "status": status,
        "checked_items": ["门禁自检", "视觉一致性", "剧本一致性"],
        "issues": issues,
        "reviewer": reviewer,
        "reviewed_at": utc_now(),
    }


# ════════════════════════════════════════════════════════════════
# 操作
# ════════════════════════════════════════════════════════════════

def cmd_list(project: Path) -> int:
    pending = list_pending(project)
    if not pending:
        print("OK 无待 review 资产")
        return 0
    print(f"待 review 资产：{len(pending)} 个\n")
    print(f"{'asset_id':<8} {'name':<12} {'type':<11} {'version':<8} {'i2i':<5} image")
    print("─" * 100)
    for p in pending:
        i2i_mark = "✓" if p["is_i2i"] else ""
        print(
            f"{p['asset_id']:<8} {p['name']:<12} {p['type']:<11} "
            f"{p['version_id']:<8} {i2i_mark:<5} {p['image_path']}"
        )
    return 0


def cmd_show(project: Path, asset_id: str) -> int:
    manifest = get_manifest(project)
    asset = find_asset(manifest, asset_id)
    if not asset:
        print(f"FAIL 资产 {asset_id} 不存在")
        return 1
    latest = get_latest_image_version(asset)
    if not latest:
        print(f"FAIL 资产 {asset_id} 还没有 image version")
        return 1
    print(f"资产：{asset_id} {asset['name']} ({asset['type']})")
    print(f"  状态：{asset['status']}")
    print(f"  最新 image version：{latest.get('version_id')}")
    print(f"  状态：{latest.get('status')}")
    print(f"  i2i：{latest.get('is_i2i', False)}")
    try:
        img = get_image_path(project, asset, latest)
        size = img.stat().st_size
        print(f"  文件：{img} ({size} 字节)")
    except FileNotFoundError as e:
        print(f"  警告：{e}")
    return 0


def cmd_open(project: Path, asset_id: str) -> int:
    manifest = get_manifest(project)
    asset = find_asset(manifest, asset_id)
    if not asset:
        print(f"FAIL 资产 {asset_id} 不存在")
        return 1
    latest = get_latest_image_version(asset)
    if not latest:
        print(f"FAIL 资产 {asset_id} 没有 image version")
        return 1
    try:
        img = get_image_path(project, asset, latest)
    except FileNotFoundError as e:
        print(f"FAIL {e}")
        return 1
    print(f"打开：{img}")
    # Windows: 用 Start-Process
    if sys.platform == "win32":
        os.startfile(str(img))  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.run(["open", str(img)])
    else:
        subprocess.run(["xdg-open", str(img)])
    return 0


def cmd_approve(project: Path, asset_id: str, version_id: str | None) -> int:
    manifest_path = project / "ctl" / "asset_manifest.json"
    manifest = get_manifest(project)
    asset = find_asset(manifest, asset_id)
    if not asset:
        print(f"FAIL 资产 {asset_id} 不存在")
        return 1

    # 找 version
    if version_id:
        version = next(
            (v for v in asset.get("versions", []) if v.get("version_id") == version_id),
            None,
        )
    else:
        version = get_latest_image_version(asset)
        version_id = version.get("version_id") if version else None

    if not version:
        print(f"FAIL 资产 {asset_id} version {version_id} 不存在")
        return 1
    if version.get("type") != "image":
        print(f"FAIL version {version_id} 不是 image 类型")
        return 1

    # 标记 version
    version["status"] = "approved"
    version["approved_at"] = utc_now()
    # 升级 asset 状态
    asset["status"] = "approved"
    write_json(manifest_path, manifest)

    # 写 review 记录
    review = make_review(asset_id, version_id, "approved", issues=[])
    write_review_file(project, review)
    print(f"OK 批准 {asset_id} {version_id}")
    print(f"  manifest.status → approved")
    print(f"  review → ctl/reviews/{review['review_id']}.json")
    return 0


def cmd_reject(project: Path, asset_id: str, version_id: str | None, reason: str) -> int:
    manifest_path = project / "ctl" / "asset_manifest.json"
    manifest = get_manifest(project)
    asset = find_asset(manifest, asset_id)
    if not asset:
        print(f"FAIL 资产 {asset_id} 不存在")
        return 1

    if version_id:
        version = next(
            (v for v in asset.get("versions", []) if v.get("version_id") == version_id),
            None,
        )
    else:
        version = get_latest_image_version(asset)
        version_id = version.get("version_id") if version else None

    if not version:
        print(f"FAIL 资产 {asset_id} version {version_id} 不存在")
        return 1
    if version.get("type") != "image":
        print(f"FAIL version {version_id} 不是 image 类型")
        return 1

    # 标记 version
    version["status"] = "rejected"
    version["rejected_at"] = utc_now()
    version["rejection_reason"] = reason
    # asset.status 保持原状态（仍 needs_user_review，下次 batch 重新生成）
    write_json(manifest_path, manifest)

    # 写 review 记录
    review = make_review(asset_id, version_id, "rejected", issues=[reason])
    write_review_file(project, review)
    print(f"OK 拒绝 {asset_id} {version_id}：{reason}")
    print(f"  资产状态保持 {asset['status']}（下次 batch 自动重做）")
    return 0


def cmd_interactive(project: Path) -> int:
    pending = list_pending(project)
    if not pending:
        print("OK 无待 review 资产")
        return 0
    print(f"待 review：{len(pending)} 个\n")
    for i, p in enumerate(pending, 1):
        print(f"\n[{i}/{len(pending)}] {p['asset_id']} {p['name']} ({p['type']})")
        print(f"  版本：{p['version_id']} | i2i={p['is_i2i']}")
        print(f"  文件：{p['image_path']}")
        # 自动打开
        try:
            img = get_image_path(project, {"versions": []}, {"file": p["image_path"], "type": "image"})
            print(f"  → 自动打开图片")
            if sys.platform == "win32":
                os.startfile(str(img))  # type: ignore[attr-defined]
        except FileNotFoundError:
            print(f"  ⚠️ 找不到图片文件")

        while True:
            choice = input("  决策 [a=approve / r=reject / s=skip / q=quit]: ").strip().lower()
            if choice == "a":
                cmd_approve(project, p["asset_id"], p["version_id"])
                break
            elif choice == "r":
                reason = input("    拒绝原因：").strip() or "未说明"
                cmd_reject(project, p["asset_id"], p["version_id"], reason)
                break
            elif choice == "s":
                print("  → 跳过")
                break
            elif choice == "q":
                print("退出 review")
                return 0
            else:
                print("  无效输入")
    print(f"\n完成 review {len(pending)} 个资产")
    return 0


# ════════════════════════════════════════════════════════════════
# CLI
# ════════════════════════════════════════════════════════════════

def main() -> int:
    parser = argparse.ArgumentParser(description="Review Gate 交互界面")
    parser.add_argument("project", help="项目目录")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--list", action="store_true", help="列出待 review 资产")
    group.add_argument("--show", metavar="ASSET", help="显示资产详情")
    group.add_argument("--open", metavar="ASSET", help="打开资产图片")
    group.add_argument("--approve", nargs="+", metavar=("AID", "VID"),
                       help="批准指定资产版本（VID 可选，默认最新）")
    group.add_argument("--reject", nargs="+", metavar=("AID", "VID"),
                       help="拒绝指定资产版本")
    group.add_argument("--interactive", action="store_true", help="交互模式")
    args = parser.parse_args()

    project = Path(args.project).resolve()
    if not project.exists():
        print(f"FAIL 项目目录不存在：{project}")
        return 1

    if args.list:
        return cmd_list(project)
    if args.show:
        return cmd_show(project, args.show)
    if args.open:
        return cmd_open(project, args.open)
    if args.approve:
        aid = args.approve[0]
        vid = args.approve[1] if len(args.approve) > 1 else None
        return cmd_approve(project, aid, vid)
    if args.reject:
        aid = args.reject[0]
        vid = args.reject[1] if len(args.reject) > 1 else None
        reason = input("拒绝原因：").strip() if sys.stdin.isatty() else "未说明"
        if not reason:
            reason = "未说明"
        return cmd_reject(project, aid, vid, reason)
    if args.interactive:
        return cmd_interactive(project)

    parser.print_help()
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
