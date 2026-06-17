#!/usr/bin/env python3
"""
inherit_assets.py — 跨集资产继承（Phase 3 治本）

读 project_spec.json 的 inherited_assets 字段，把 from_project 的资产复制到目标项目：
  1. approved image 文件（按 file 字段相对路径复制）
  2. prompt 文件（最新 prompt version）
  3. asset_manifest 中对应的 entry（添加为 auto_approved=True）

被 orchestrator.py 在 Step 2 调用，也可单独使用。

用法：
  python inherit_assets.py <project_dir> [--dry-run]
"""
from __future__ import annotations
from common import setup_utf8_stdout  # GBK 保护 (PowerShell) — 脚本在 scripts/，sys.path 第一项即 scripts/，同目录 import

import argparse
import shutil
import sys
from pathlib import Path

# 强制 stdout/stderr 用 UTF-8（避免 Windows GBK 控制台拼中文字符崩）
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json, rel_display, utc_now, ROOT as STUDIO_ROOT  # noqa: E402


def _resolve_source_project(from_slug: str, output_root: str) -> Path | None:
    r"""解析源项目路径，依次尝试：
    1. <output_root>/<from_slug>  (用户主项目目录，默认 C:\Users\qoqu\zidu-animation)
    2. <STUDIO_ROOT>/examples/<from_slug>  (git repo 内部 demo，跨环境fallback)
    """
    candidates = [
        Path(output_root) / from_slug,
        STUDIO_ROOT / "examples" / from_slug,
    ]
    for p in candidates:
        if p.exists() and (p / "ctl" / "asset_manifest.json").exists():
            return p
    return None


def _find_latest_approved_image(asset: dict) -> dict | None:
    """从 asset.versions[] 找最近一张 approved image version"""
    for v in reversed(asset.get("versions", [])):
        if v.get("type") == "image" and v.get("status") == "approved":
            f = (v.get("file") or "").lower()
            # 过滤 JSON 等伪 image
            if f.endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp")):
                return v
    return None


def _find_latest_prompt(asset: dict) -> dict | None:
    """从 asset.versions[] 找最近一个 prompt version"""
    for v in reversed(asset.get("versions", [])):
        if v.get("type") == "prompt":
            return v
    return None


def inherit_one_asset(
    target_project: Path,
    spec: dict,
    inherit_entry: dict,
    output_root: str,
    dry_run: bool = False,
) -> dict:
    """处理单个 inherited_assets 条目

    参数:
        target_project: 目标项目根目录
        spec: 目标项目的 project_spec.json 内容
        inherit_entry: inherited_assets 中的一条
            {asset_type, asset_id, from_project, from_asset_id,
             inherit_image, inherit_prompt, auto_approved}
        output_root: 项目输出根目录（用于找 from_project 目录）
        dry_run: 仅打印不复制

    返回:
        {inherited_id, status, copied_files, manifest_added}
    """
    from_project_slug = inherit_entry["from_project"]
    from_asset_id = inherit_entry["from_asset_id"]
    target_asset_id = inherit_entry["asset_id"]
    target_type = inherit_entry["asset_type"]

    # 1. 找源项目目录
    from_project_dir = _resolve_source_project(from_project_slug, output_root)
    if from_project_dir is None:
        return {
            "inherited_id": target_asset_id,
            "status": "skip",
            "reason": f"源项目不存在: {output_root}/{from_project_slug} 或 {STUDIO_ROOT}/examples/{from_project_slug}",
        }

    # 2. 读源 manifest
    from_manifest_path = from_project_dir / "ctl" / "asset_manifest.json"
    if not from_manifest_path.exists():
        return {
            "inherited_id": target_asset_id,
            "status": "skip",
            "reason": f"源 manifest 不存在: {from_manifest_path}",
        }
    from_manifest = read_json(from_manifest_path)

    # 3. 找源 asset entry
    from_asset = None
    for a in from_manifest.get("assets", []):
        if a.get("asset_id") == from_asset_id:
            from_asset = a
            break
    if from_asset is None:
        return {
            "inherited_id": target_asset_id,
            "status": "skip",
            "reason": f"源项目无资产: {from_asset_id}",
        }

    # 4. 找 image / prompt versions
    image_version = _find_latest_approved_image(from_asset) if inherit_entry.get("inherit_image", True) else None
    prompt_version = _find_latest_prompt(from_asset) if inherit_entry.get("inherit_prompt", True) else None

    # 5. 构造 target asset entry（先复制 entry，后续覆盖 file 字段）
    new_entry = {
        "asset_id": target_asset_id,
        "type": target_type,
        "name": from_asset.get("name", target_asset_id),
        "status": "approved" if inherit_entry.get("auto_approved", True) else "needs_user_review",
        "source_ref": f"inherited:{from_project_slug}:{from_asset_id}",
        "versions": [],
    }
    # 保留源 metadata
    if from_asset.get("metadata"):
        new_entry["metadata"] = dict(from_asset["metadata"])

    copied_files: list[str] = []
    new_versions: list[dict] = []

    # 6. 复制 image（如有）
    if image_version:
        rel_file = image_version["file"]
        # file 字段可能是源项目相对，也可能是 ROOT 相对
        src1 = from_project_dir / rel_file
        src2 = from_project_dir.parent.parent / rel_file  # ROOT 相对猜测
        src = src1 if src1.exists() else (src2 if src2.exists() else None)
        if src is None:
            return {
                "inherited_id": target_asset_id,
                "status": "skip",
                "reason": f"源 image 文件不存在: {rel_file}",
            }

        # 目标路径：本项目 assets/<type>/<id>/<basename>
        type_dir_map = {
            "character": "character",
            "scene": "scene",
            "prop": "prop",
            "storyboard": "storyboard",
            "shot": "shot",
        }
        type_dir = type_dir_map.get(target_type, "other")
        # 文件名（继承源文件名）
        dst_rel = f"assets/{type_dir}/{target_asset_id}/{Path(rel_file).name}"
        dst = target_project / dst_rel

        if not dry_run:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

        copied_files.append(str(src))
        new_versions.append({
            "version_id": "v001",
            "file": dst_rel,
            "type": "image",
            "status": "approved" if inherit_entry.get("auto_approved", True) else "needs_user_review",
            "created_at": utc_now(),
            "is_i2i": image_version.get("is_i2i", False),
            "notes": f"Inherited from {from_project_slug}:{from_asset_id} ({image_version.get('version_id', '?')})",
            "approved_at": utc_now() if inherit_entry.get("auto_approved", True) else None,
            "inherited_from": {
                "project": from_project_slug,
                "asset_id": from_asset_id,
                "version_id": image_version.get("version_id", "?"),
            },
        })

    # 7. 复制 prompt（如有）
    if prompt_version:
        rel_file = prompt_version["file"]
        src1 = from_project_dir / rel_file
        src2 = from_project_dir.parent.parent / rel_file
        src = src1 if src1.exists() else (src2 if src2.exists() else None)
        if src is not None:
            type_dir_map = {
                "character": "character",
                "scene": "scene",
                "prop": "prop",
                "storyboard": "storyboard",
                "shot": "shot",
            }
            # prompt 路径：本项目 prompts/formal_prompts/<id>_<basename_no_dir>
            # 简化：直接用源文件名（去目录）
            dst_rel = f"prompts/formal_prompts/{target_asset_id}_{Path(rel_file).name}"
            # 避免文件名重复：identity_sheet.md 改成 <id>_identity_sheet.md
            # 智能重命名：去掉源 id 前缀，保留后缀
            src_basename = Path(rel_file).name
            # 如果文件名以 from_asset_id 开头，去掉前 from_asset_id 部分
            if src_basename.startswith(f"{from_asset_id}_"):
                new_basename = f"{target_asset_id}_{src_basename[len(from_asset_id)+1:]}"
            else:
                new_basename = f"{target_asset_id}_{src_basename}"
            dst_rel = f"prompts/formal_prompts/{new_basename}"
            dst = target_project / dst_rel

            if not dry_run:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

            copied_files.append(str(src))
            new_versions.append({
                "version_id": "v001",
                "file": dst_rel,
                "type": "prompt",
                "status": "approved" if inherit_entry.get("auto_approved", True) else "needs_user_review",
                "created_at": utc_now(),
                "notes": f"Inherited from {from_project_slug}:{from_asset_id} ({prompt_version.get('version_id', '?')})",
                "inherited_from": {
                    "project": from_project_slug,
                    "asset_id": from_asset_id,
                    "version_id": prompt_version.get("version_id", "?"),
                },
            })

    new_entry["versions"] = new_versions

    # 8. 添加到本项目 manifest
    target_manifest_path = target_project / "ctl" / "asset_manifest.json"
    if target_manifest_path.exists() and not dry_run:
        target_manifest = read_json(target_manifest_path)
    else:
        target_manifest = {"schema_version": "1.1.0", "assets": []}

    # 检查是否已存在（避免重复）
    existing_ids = {a.get("asset_id") for a in target_manifest.get("assets", [])}
    if target_asset_id in existing_ids:
        # 覆盖：保留新 entry（用户已 approve 跨集继承）
        target_manifest["assets"] = [
            a for a in target_manifest.get("assets", [])
            if a.get("asset_id") != target_asset_id
        ]

    target_manifest.setdefault("assets", []).append(new_entry)
    if not dry_run:
        write_json(target_manifest_path, target_manifest)

    return {
        "inherited_id": target_asset_id,
        "status": "ok",
        "copied_files": copied_files,
        "manifest_added": True,
    }


def inherit_all(
    target_project: Path,
    output_root: str = r"C:\Users\qoqu\zidu-animation",
    dry_run: bool = False,
) -> list[dict]:
    """处理所有 inherited_assets 条目"""
    spec_path = target_project / "ctl" / "project_spec.json"
    if not spec_path.exists():
        raise SystemExit(f"project_spec.json 不存在: {spec_path}")

    spec = read_json(spec_path)
    inherit_list = spec.get("inherited_assets", [])

    if not inherit_list:
        print(f"[inherit] {target_project.name} 无跨集继承声明")
        return []

    print(f"[inherit] 处理 {len(inherit_list)} 个跨集继承条目")
    results = []
    for entry in inherit_list:
        result = inherit_one_asset(target_project, spec, entry, output_root, dry_run=dry_run)
        status_icon = "[OK]" if result["status"] == "ok" else "[SKIP]"
        reason = ""
        if result.get("reason"):
            reason = f"  原因: {result['reason']}"
        print(f"  {status_icon} {entry['asset_type']}:{entry['asset_id']} "
              f"<- {entry['from_project']}:{entry['from_asset_id']} "
              f"({result['status']}){reason}")
        results.append(result)

    n_ok = sum(1 for r in results if r["status"] == "ok")
    n_skip = sum(1 for r in results if r["status"] == "skip")
    print(f"[inherit] 完成: {n_ok} 成功, {n_skip} 跳过")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(
        description="跨集资产继承（Phase 3 治本）"
    )
    parser.add_argument("project", help="目标项目目录路径")
    parser.add_argument("--output-root",
                        default=r"C:\Users\qoqu\zidu-animation",
                        help="项目输出根目录（用于找 from_project 目录）")
    parser.add_argument("--dry-run", action="store_true", help="只打印不复制")
    args = parser.parse_args()

    project = Path(args.project).resolve()
    if not project.exists():
        print(f"FAIL 项目目录不存在：{project}")
        return 1

    results = inherit_all(project, args.output_root, dry_run=args.dry_run)
    n_fail = sum(1 for r in results if r["status"] not in ("ok", "skip"))
    return 0 if n_fail == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
