#!/usr/bin/env python3
"""
compile_scene_prompts.py — 从 source.md + asset_manifest 生成场景提示词

对应 Stage 4 pre：场景母图生成前的 prompt 文本编译。
基于 prompts/scene_key_visual.md 模板填充。

场景描述比角色简单：source 里只有一句话（"雨夜快递站：窄门面..."），
需要在 prompt 模板里加默认的近/中/远景占位（模板已有变量，需要传入）。

用法：
  python compile_scene_prompts.py <project_dir> [--asset-id S01] [--out-dir PATH]

────────────────────────────────────────────────────────────
场景复杂度三档分级表（v4.0.24 / 自渡《漫剧场景提示词》三档法）
────────────────────────────────────────────────────────────
┌───────────┬──────────────────────┬───────────────────────┬─────────────────────┐
│ 档位       │ 流程                 │ 适用空间               │ yujian_yihuafei 例  │
├───────────┼──────────────────────┼───────────────────────┼─────────────────────┤
│ simple    │ 2 步正：基准图→九宫格  │ 1 区 1 视角（单间/小空间）│ 密室、单间石屋、     │
│           │ 跳过俯视图             │                       │ 洞府内室、密室闭关    │
├───────────┼──────────────────────┼───────────────────────┼─────────────────────┤
│ standard  │ 3 步正：基准图→俯视图   │ 多区同视角（中等复杂）  │ 祠堂、院落、论道台、 │
│ （默认）   │ →九宫格              │                       │ 中型场景、单一广场    │
├───────────┼──────────────────────┼───────────────────────┼─────────────────────┤
│ complex   │ 3 步反：俯视图→基准图   │ 多区多视角（大型复杂）  │ 广场、后山、街道、   │
│           │ →九宫格              │                       │ 多人调度、多镜头     │
└───────────┴──────────────────────┴───────────────────────┴─────────────────────┘

参数优先级：CLI --complexity > manifest.assets[].meta.complexity > 默认 standard

判别方法（自渡原话）：
- 简单空间：能在一张全景图内一眼看全，且只有 1 个核心活动区
- 中等空间：需要多区划分，但所有镜头角度保持平视/同视高
- 复杂空间：需要俯视+平视多视角切换，或同空间存在多个建筑/地块

调用示例：
  python compile_scene_prompts.py <project> --asset-id S01 --complexity complex
  python compile_scene_prompts.py <project> --complexity simple   # 全部场景走 2 步
  python compile_scene_prompts.py <project>                      # 默认 standard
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
)


def build_scene_prompt(
    source_parsed: dict,
    scene_asset: dict,
    project_style: str,
    visual_style: str,
    complexity: str = "standard",
) -> str:
    """构造单个场景提示词文本 v2.0

    v2.0 新增：场景叙事、六宫格细节面板、全景+俯视布局
    优先用 source structured 字段，回退到 description 抽取。

    v4.0.24 新增 complexity 参数（自渡《漫剧场景提示词》三档分级法）：
      - simple:   2 步流程，skip 俯视图，简化提示
      - standard: 3 步正流程，基准图+俯视图+六宫格（默认）
      - complex:  3 步反流程，先俯视图锁定空间再渲染基准图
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
        scene_source = "；".join(f"{k}：{v}" for k, v in structured.items())
    else:
        scene_source = source_ref

    core_subject_parts = [p for p in [building, objects] if p]
    core_subject = "，".join(core_subject_parts) if core_subject_parts else (
        source_ref.split("，")[0] if "，" in source_ref else source_ref
    )

    # ── v2.0 新增：场景叙事 ──
    scene_narrative = _build_scene_narrative(scene_name, structured, source_ref)

    # ── v2.0 新增：六宫格细节面板 ──
    detail_panels = _build_detail_panels(scene_name, structured, source_ref)

    fg, mg, bg = _infer_visual_layers(source_ref, structured)
    mood_lighting = _infer_mood_lighting(source_ref, visual_style, structured)

    # v4.0.24 complexity-aware 调整
    if complexity == "simple":
        # 2 步流程：跳过俯视图
        composition_override = "画面构图：左边一张全景图（16:9 主视角），右边六宫格 3×2 细节图。\n注意：本场景为简单空间，跳过俯视图布局，全景图直接展示空间全貌。"
    elif complexity == "complex":
        # 3 步反流程：强调先俯视图锁空间再渲染
        composition_override = "画面构图：左边俯视图（鸟瞰上帝视角，锁空间坐标）+ 全景图（基准主视角，基于俯视图坐标渲染），右边六宫格 3×2 细节图。\n注意：本场景为复杂空间，必须先通过俯视图锁定所有家具/墙体/门窗的相对位置坐标，再渲染基准全景图，确保镜头切换时空间结构不漂移。"
    else:
        # standard: 默认 3 步正
        composition_override = "画面构图：左边包含一张全景图和一张俯视图，右边六宫格3×2细节图，做序号和文字简单标注。"

    template = load_prompt_template("scene_key_visual.md")
    filled = fill_template(
        template,
        asset_id=scene_id,
        name=scene_name,
        source_ref=scene_source,
        core_subject=core_subject,
        scene_narrative=scene_narrative,
        detail_panels=detail_panels,
        foreground_details=fg,
        midground_details=mg,
        background_details=bg,
        mood_and_lighting=mood_lighting,
        style_and_rendering=project_style,
    )
    # 用 complexity 调整后的 composition 替换模板默认段
    filled = filled.replace(
        "画面构图：左边包含一张全景图和一张俯视图，右边六宫格3×2细节图，做序号和文字简单标注。",
        composition_override,
    )
    return filled


def _build_scene_narrative(
    scene_name: str, structured: dict, source_ref: str,
) -> str:
    """构建场景叙事——这个场景在故事中的功能与情绪"""
    parts = []
    time_of_day = structured.get("时间", "")
    if time_of_day:
        parts.append(f"时间：{time_of_day}")
    atmosphere = structured.get("氛围", "")
    if atmosphere:
        parts.append(f"氛围：{atmosphere}")
    core_elements = structured.get("核心元素", "")
    if core_elements:
        parts.append(f"核心元素：{core_elements}")
    color_tone = structured.get("色调", "")
    if color_tone:
        parts.append(f"色调：{color_tone}")
    visual_anchor = structured.get("视觉锚点", "")
    if visual_anchor:
        parts.append(f"视觉锚点：{visual_anchor}")
    if not parts:
        parts.append(f"{scene_name}：{source_ref[:200] if source_ref else ''}")
    return "；".join(parts)


def _build_detail_panels(
    scene_name: str, structured: dict, source_ref: str,
) -> str:
    """构建六宫格细节面板（3×2）描述"""
    core_elements = structured.get("核心元素", "")
    color_tone = structured.get("色调", "")
    atmosphere = structured.get("氛围", "")
    time_of_day = structured.get("时间", "")

    # 从核心元素拆分出具体物件
    elements_list = [e.strip() for e in core_elements.replace("，", ",").split(",") if e.strip()] if core_elements else []

    panels = []
    # ① 主入口/建筑外观——用第一个元素或场景名
    if elements_list:
        panels.append(f"① 主建筑外观/入口：{elements_list[0]}，展示场景身份标识")
    else:
        panels.append(f"① 场景入口：{scene_name}的主要入口与身份标识")

    # ② 核心功能区域——用剩余元素
    if len(elements_list) > 1:
        panels.append(f"② 核心功能区域：{'、'.join(elements_list[1:])}，展示主要活动空间布局")
    elif core_elements:
        panels.append(f"② 核心功能区域：{core_elements}，展示主要活动空间布局")
    else:
        panels.append(f"② 核心活动区域：{scene_name}主要功能空间")

    # ③ 材质纹理细节
    panels.append("③ 材质纹理：墙壁、地面、建筑表面的材质与磨损细节，体现年代感与使用痕迹")

    # ④ 光影效果——用色调和时间
    light_parts = []
    if time_of_day:
        light_parts.append(time_of_day)
    if color_tone:
        light_parts.append(color_tone)
    if light_parts:
        panels.append(f"④ 光影效果：{'、'.join(light_parts)}在空间中的分布与氛围呈现")
    else:
        panels.append("④ 光影效果：自然光或人工光在场景中的分布")

    # ⑤ 环境氛围细节——用氛围词
    if atmosphere:
        panels.append(f"⑤ 环境氛围细节：体现{atmosphere}的环境元素与陈设")
    else:
        panels.append("⑤ 环境装饰：与场景氛围一致的环境元素")

    # ⑥ 远景/纵深
    panels.append("⑥ 远景纵深：场景向远处延伸的空间感与背景，大气透视")

    return "\n".join(panels)


def _infer_visual_layers(source_ref: str, structured: dict | None = None) -> tuple[str, str, str]:
    """从场景描述+结构化字段推断近/中/远景细节"""
    structured = structured or {}
    core_elements = structured.get("核心元素", "")
    atmosphere = structured.get("氛围", "")
    color_tone = structured.get("色调", "")
    scene_name = structured.get("名称", "")

    # 近景：从核心元素中提取最具辨识度的细节
    if core_elements:
        # 取核心元素的第一个逗号分隔项作为近景焦点
        first_element = core_elements.split(",")[0].split("，")[0].strip()
        fg = f"近景：{first_element}——场景最具辨识度的细节，需清晰可辨。"
    else:
        fg = "近景：场景身份特征细节（门牌、招牌、关键道具），需清晰可辨。"

    # 中景：核心活动空间，用氛围词修饰
    if core_elements:
        remaining = core_elements.split("，", 1)[1] if "，" in core_elements else core_elements
        mg = f"中景：{remaining}。" + (f"氛围体现{atmosphere}。" if atmosphere else "")
    else:
        mg = f"中景：主要活动空间{(f'，体现{atmosphere}') if atmosphere else ''}。"

    # 远景：根据场景类型推断纵深
    if any(kw in source_ref for kw in ["山", "峰", "崖", "巅"]):
        bg = "远景：连绵山脉与天际线，大气透视增强纵深感。"
    elif any(kw in source_ref for kw in ["广场", "广场", "高台"]):
        bg = "远景：广场纵深，人群轮廓与周围建筑围合感。"
    elif any(kw in source_ref for kw in ["洞府", "洞", "室", "屋", "内"]):
        bg = "远景：空间纵深，石壁/墙面延伸感，通往更深处的入口或通道。"
    elif any(kw in source_ref for kw in ["窗", "门", "外"]):
        bg = "远景：窗外/门外远景，自然或建筑环境延伸。"
    else:
        bg = "远景：场景环境纵深与背景延伸，大气透视。"

    if color_tone:
        bg += f"色调倾向：{color_tone}。"

    return fg, mg, bg


def _infer_mood_lighting(source_ref: str, visual_style: str, structured: dict | None = None) -> str:
    """从结构化字段+场景描述推断情绪与光线"""
    structured = structured or {}
    time_of_day = structured.get("时间", "")
    atmosphere = structured.get("氛围", "")
    color_tone = structured.get("色调", "")
    core_elements = structured.get("核心元素", "")

    parts = []

    # 时间
    if time_of_day:
        parts.append(f"- 时间：{time_of_day}。")
    elif "雨" in source_ref:
        parts.append("- 时间与天气：雨夜（湿润地面、水迹反光）。")
    elif "夜" in source_ref:
        parts.append("- 时间：夜晚。")
    else:
        parts.append("- 时间：按场景描述推断。")

    # 光源——从核心元素和色调推断
    light_keywords = {
        "炉火": "炉火暖橘色光源",
        "火": "火焰光源",
        "月光": "冷月光",
        "月": "冷月光",
        "灯": "灯光",
        "光": "发光元素光源",
    }
    light_sources = []
    for kw, desc in light_keywords.items():
        if kw in (core_elements + source_ref):
            light_sources.append(desc)
    if light_sources:
        parts.append(f"- 光源：{'、'.join(light_sources)}。")
    else:
        parts.append("- 光源：自然光 / 环境光。")

    # 色调
    if color_tone:
        parts.append(f"- 色调：{color_tone}。")

    # 氛围
    if atmosphere:
        parts.append(f"- 整体氛围：{atmosphere}。")
    elif visual_style:
        parts.append(f"- 整体氛围：{visual_style}。")

    # 光影行为——从核心元素推断
    if "碎" in core_elements or "反光" in core_elements:
        parts.append("- 光影行为：碎片反光、冷光折射增强戏剧感。")
    elif "炉火" in core_elements or "火星" in core_elements:
        parts.append("- 光影行为：炉火动态光影，火星四溅的体积光效果。")
    elif "窗" in core_elements or "月光" in core_elements:
        parts.append("- 光影行为：光透过窗纸/入口形成光柱，冷暖光交界。")
    else:
        parts.append("- 光影行为：光遵循物理逻辑（透射、反射、散射）。")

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
    parser.add_argument(
        "--complexity", choices=["simple", "standard", "complex"],
        default="standard",
        help="v4.0.24：场景复杂度分级（自渡《漫剧场景提示词》三档法）。simple=2 步/skip 俯视/小空间，standard=3 步正/默认，complex=3 步反/先俯视锁空间/多区多视角",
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
        # v4.0.24 优先级：CLI --complexity > manifest 标注 > 默认 standard
        scene_complexity = args.complexity
        if scene_complexity == "standard":
            meta_complexity = (sa.get("meta") or {}).get("complexity")
            if meta_complexity in ("simple", "standard", "complex"):
                scene_complexity = meta_complexity
        content = build_scene_prompt(
            source_parsed, sa, project_style, visual_style,
            complexity=scene_complexity,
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
