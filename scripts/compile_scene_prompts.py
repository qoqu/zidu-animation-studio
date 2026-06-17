#!/usr/bin/env python3
"""
compile_scene_prompts.py — 从 source.md + asset_manifest 生成场景提示词

对应 Stage 4 pre：场景母图生成前的 prompt 文本编译。
基于 prompts/scene_key_visual.md 模板填充。

场景描述比角色简单：source 里只有一句话（"雨夜快递站：窄门面..."），
需要在 prompt 模板里加默认的近/中/远景占位（模板已有变量，需要传入）。

用法：
  python compile_scene_prompts.py <project_dir> [--asset-id S01] [--out-dir PATH]
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json, rel_display, utc_now  # noqa: E402
from compile_common import (  # noqa: E402
    parse_source_md,
    load_prompt_template,
    fill_template,
    scene_prompt_path,
    extract_character_names,
)


def build_scene_prompt(
    source_parsed: dict,
    scene_asset: dict,
    project_style: str,
    visual_style: str,
) -> str:
    """构造单个场景提示词文本

    选项 A+B 落地：优先用 source structured 字段（多行格式），
    回退到 description 文本 + extract_scene_dimensions 抽取。
    """
    scene_id = scene_asset["asset_id"]
    scene_name = scene_asset["name"]

    scene_info = next(
        (s for s in source_parsed["scenes"] if s["asset_id"] == scene_id),
        None,
    )
    if not scene_info:
        source_ref = scene_name
        structured = {}
    else:
        source_ref = scene_info.get("description", scene_name)
        structured = scene_info.get("structured", {})

    # 优先用结构化字段
    building = structured.get("建筑", "")
    objects_parts = []
    if structured.get("内部元素"):
        objects_parts.append(structured["内部元素"])
    if structured.get("道具"):
        objects_parts.append(structured["道具"])
    objects = "；".join(objects_parts)
    lighting = structured.get("灯光", "")
    atmosphere = structured.get("氛围", "")
    visual_anchor = structured.get("视觉锚点", "")

    # 回退：单行 description → 维度抽取
    if not building or not objects or not lighting or not atmosphere:
        from compile_common import extract_scene_dimensions
        dims = extract_scene_dimensions(source_ref)
        building = building or dims.get("building", "")
        objects = objects or dims.get("objects", "")
        lighting = lighting or dims.get("lighting", "")
        atmosphere = atmosphere or dims.get("atmosphere", "")
        visual_anchor = visual_anchor or dims.get("visual_anchor", source_ref)

    # 组装「场景来源」和「核心主体」为不同内容
    if structured:
        # 多行格式：场景来源 = 所有 structured 拼合；核心主体 = 建筑 + 内部元素
        scene_source = "；".join(f"{k}：{v}" for k, v in structured.items())
    else:
        scene_source = source_ref

    core_subject_parts = [p for p in [building, objects] if p]
    core_subject = "，".join(core_subject_parts) if core_subject_parts else (
        source_ref.split("，")[0] if "，" in source_ref else source_ref
    )

    integrated_board_layout = _infer_integrated_layout(source_ref, source_parsed)
    fg, mg, bg = _infer_visual_layers(source_ref)
    mood_lighting = _infer_mood_lighting(source_ref, visual_style)

    template = load_prompt_template("scene_key_visual.md")
    return fill_template(
        template,
        asset_id=scene_id,
        name=scene_name,
        source_ref=scene_source,
        core_subject=core_subject,
        integrated_board_layout=integrated_board_layout,
        foreground_details=fg,
        midground_details=mg,
        background_details=bg,
        mood_and_lighting=mood_lighting,
        style_and_rendering=project_style,
    )


def _infer_integrated_layout(source_ref: str, source_parsed: dict) -> str:
    """推断综合场景母图的排版描述"""
    char_names = extract_character_names(source_parsed)
    has_chars = any(c in source_ref for c in char_names)
    is_complex = any(kw in source_ref for kw in ["建筑", "屋", "房", "街", "店", "市", "广场", "站"])

    parts = []
    if is_complex:
        parts.append("- 主场景大图：16:9 空间基准，覆盖场景核心结构。")
        parts.append("- 多机位小图：入口、内景、俯瞰、侧向回望（按场景选 2-3 个）。")
        parts.append("- 建筑/地貌细节：屋顶、门窗、台阶、关键结构。")
    else:
        parts.append("- 主场景大图：16:9 空间基准。")
        parts.append("- 关键细节特写：场景特征元素。")

    parts.append("- 材质色彩：主材质、辅材质、主色、光色、雾色。")
    parts.append("- 植物/环境季节：符合场景描述的状态。")
    parts.append("- 光影气氛：符合情绪与时间。")
    if has_chars:
        parts.append("- 角色活动位：场景中可能出现的角色位置（不画角色，仅留位置）。")

    return "\n".join(parts)


def _infer_visual_layers(source_ref: str) -> tuple[str, str, str]:
    """从场景描述推断近/中/远景细节（启发式）"""
    fg = "近景：场景身份特征细节（门牌、招牌、关键道具）。"
    mg = "中景：主要活动空间，符合场景描述。"

    if any(kw in source_ref for kw in ["雨", "夜", "灯", "霓虹"]):
        bg = "远景：城市轮廓 / 自然环境，雨夜光晕与反射。"
    elif any(kw in source_ref for kw in ["山", "林", "野", "海"]):
        bg = "远景：自然地貌延伸，天际线与大气透视。"
    elif any(kw in source_ref for kw in ["屋", "房", "店", "室", "内"]):
        bg = "远景：建筑纵深，墙面、走廊延伸感。"
    else:
        bg = "远景：场景环境纵深与背景延伸。"

    return fg, mg, bg


def _infer_mood_lighting(source_ref: str, visual_style: str) -> str:
    """推断情绪与光线描述"""
    parts = []
    if "雨" in source_ref:
        parts.append("- 时间与天气：雨夜（湿润地面、水迹反光）。")
    elif "夜" in source_ref:
        parts.append("- 时间：夜晚。")
    elif "日" in source_ref or "午" in source_ref:
        parts.append("- 时间：白天。")
    else:
        parts.append("- 时间：按场景描述推断。")

    if "灯" in source_ref or "霓虹" in source_ref:
        parts.append("- 光源：人工光（冷白灯或霓虹）。")
    else:
        parts.append("- 光源：自然光 / 环境光。")

    if visual_style:
        parts.append(f"- 整体氛围：{visual_style}。")

    return "\n".join(parts)


def update_manifest_with_prompt(
    manifest: dict,
    scene_id: str,
    prompt_file_rel: str,
) -> None:
    """在 manifest 中登记新生成的 prompt 版本"""
    for asset in manifest.get("assets", []):
        if asset["asset_id"] == scene_id:
            versions = asset.setdefault("versions", [])
            existing_v001 = next(
                (v for v in versions if v.get("version_id") == "v001"),
                None,
            )
            if existing_v001:
                new_version_id = f"v{len(versions) + 1:03d}"
            else:
                new_version_id = "v001"
            versions.append({
                "version_id": new_version_id,
                "file": prompt_file_rel,
                "type": "prompt",
                "status": "needs_user_review",
                "created_at": utc_now(),
                "notes": "Generated by compile_scene_prompts.py",
            })
            if asset.get("status") == "draft":
                asset["status"] = "needs_user_review"
            return


def main() -> int:
    parser = argparse.ArgumentParser(
        description="从 source.md + asset_manifest 生成场景提示词"
    )
    parser.add_argument("project", help="项目目录路径")
    parser.add_argument("--asset-id", help="指定场景 asset_id（默认全部）")
    parser.add_argument(
        "--out-dir",
        help="输出目录（默认 prompts/formal_prompts/）",
    )
    parser.add_argument(
        "--update-manifest", action="store_true",
        help="在 asset_manifest.json 中登记生成的 prompt",
    )
    args = parser.parse_args()

    project = Path(args.project).resolve()
    if not project.exists():
        print(f"FAIL 项目目录不存在：{project}")
        return 1

    source = project / "source" / "source.md"
    if not source.exists():
        print(f"FAIL 源文件不存在：{source}")
        return 1

    manifest_path = project / "ctl" / "asset_manifest.json"
    if not manifest_path.exists():
        print(f"FAIL asset_manifest.json 不存在，请先运行 compile_asset_manifest.py")
        return 1
    manifest = read_json(manifest_path)

    spec = read_json(project / "ctl" / "project_spec.json")
    project_style = spec.get("style", {}).get("visual", "")
    visual_style = spec.get("style", {}).get("color", "")

    scene_assets = [a for a in manifest["assets"] if a["type"] == "scene"]
    if args.asset_id:
        scene_assets = [a for a in scene_assets if a["asset_id"] == args.asset_id]
        if not scene_assets:
            print(f"FAIL 找不到场景：{args.asset_id}")
            return 1

    out_dir = Path(args.out_dir) if args.out_dir else project / "prompts" / "formal_prompts"
    out_dir.mkdir(parents=True, exist_ok=True)

    source_parsed = parse_source_md(source)
    generated_count = 0
    for sa in scene_assets:
        content = build_scene_prompt(
            source_parsed, sa, project_style, visual_style,
        )
        out_path = out_dir / scene_prompt_path(project, sa["asset_id"]).name
        out_path.write_text(content, encoding="utf-8")
        print(f"OK {sa['asset_id']} ({sa['name']}) → {rel_display(out_path)}")
        if args.update_manifest:
            update_manifest_with_prompt(
                manifest, sa["asset_id"], rel_display(out_path),
            )
        generated_count += 1

    if args.update_manifest:
        write_json(manifest_path, manifest)
        print(f"OK 更新 {rel_display(manifest_path)}")

    print(f"完成：生成 {generated_count} 个场景提示词")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
