#!/usr/bin/env python3
"""
compile_character_prompts.py — 从 source.md + asset_manifest 生成角色提示词

对应 Stage 3 pre：角色母图生成前的 prompt 文本编译。
基于 prompts/character_identity_sheet.md 模板填充。

用法：
  python compile_character_prompts.py <project_dir> [--asset-id C01] [--out-dir PATH]
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, rel_display, utc_now  # noqa: E402
from compile_common import (  # noqa: E402
    parse_source_md,
    load_prompt_template,
    fill_template,
    character_prompt_path,
    load_style_baseline_kwargs,  # v4.0.32 美术基底注入
)


def build_character_prompt(
    source_parsed: dict,
    char_asset: dict,
    project_style: str,
    visual_style: str,
    all_char_assets: list | None = None,
    project_dir: str | Path | None = None,
) -> str:
    """构造单个角色提示词文本 v2.0

    v2.0 新增：DNA因果链、玄幻专用补全、角色差异化检查
    优先用 source structured 字段，回退到 description 抽取。
    """
    char_id = char_asset["asset_id"]
    char_name = char_asset["name"]

    char_info = next(
        (c for c in source_parsed["characters"] if c["asset_id"] == char_id),
        None,
    )
    if not char_info:
        from_source = f"{char_name}（无详细描述）"
        structured = {}
    else:
        from_source = char_info.get("description", "")
        structured = char_info.get("structured", {})

    # 优先用结构化字段
    age = structured.get("年龄", "")
    role = structured.get("职业", "")
    clothing_parts = []
    if structured.get("服装"):
        clothing_parts.append(structured["服装"])
    if structured.get("配饰"):
        clothing_parts.append(structured["配饰"])
    clothing = "；".join(clothing_parts)
    personality = structured.get("性格", "")
    visual_anchor = structured.get("视觉锚点", "")

    # 回退：单行 description → 维度抽取
    if not age or not clothing or not personality or not visual_anchor:
        from compile_common import extract_character_dimensions
        dims = extract_character_dimensions(from_source)
        age = age or dims.get("age", "")
        role = role or dims.get("role", "")
        clothing = clothing or dims.get("clothing", "")
        personality = personality or dims.get("personality", "")
        visual_anchor = visual_anchor or dims.get("visual_anchor", from_source)

    # 兑底
    if not age:
        age = f"{char_name}（年龄未说明）"
    if not clothing:
        clothing = f"{char_name}（服装未说明）"
    if not visual_anchor:
        visual_anchor = from_source or char_name

    # 年龄/身份 = "年龄 + 职业" 组合
    age_role = f"{age}，{role}" if role else age

    # ── v2.0 新增：DNA 因果链 ──
    character_dna = _build_character_dna(char_name, structured, from_source)

    # ── v2.0 新增：视觉 DNA 各维度 ──
    visual_symbol = structured.get("视觉符号", _infer_visual_symbol(char_name, from_source))
    hair_style = structured.get("发型", _infer_hair_style(char_name, structured))
    clothing_state = structured.get("服装状态", _infer_clothing_state(structured, from_source))
    accessories = structured.get("配饰", structured.get("视觉锚点", ""))
    body_features = structured.get("身体特征", _infer_body_features(char_name, from_source))
    facial_features = structured.get("面部特征", _infer_facial_features(char_name, structured, from_source))
    aura_keywords = personality or age_role

    # ── v2.0 新增：玄幻专用补全 ──
    xianxia_supplement = _build_xianxia_supplement(structured, from_source)

    # ── v2.0 新增：角色差异化检查 ──
    differentiation_check = _build_differentiation_check(
        char_id, char_name, all_char_assets or [], source_parsed,
    )

    # ── v2.0 新增：整合角色描述 ──
    integrated_character_description = _build_integrated_description(
        char_name, age_role, personality, clothing, visual_anchor,
        visual_symbol, hair_style, clothing_state, accessories,
        body_features, facial_features, aura_keywords,
    )

    template = load_prompt_template("character_identity_sheet.md")
    return fill_template(
        template,
        asset_id=char_id,
        name=char_name,
        age_and_identity=age_role,
        personality=personality or age_role,
        clothing=clothing,
        visual_anchor=visual_anchor,
        character_dna=character_dna,
        visual_symbol=visual_symbol,
        hair_style=hair_style,
        clothing_state=clothing_state,
        accessories=accessories,
        body_features=body_features,
        facial_features=facial_features,
        aura_keywords=aura_keywords,
        xianxia_supplement=xianxia_supplement,
        differentiation_check=differentiation_check,
        integrated_character_description=integrated_character_description,
        project_style=f"{project_style}；视觉风格：{visual_style}",
        **load_style_baseline_kwargs(project_dir, "character") if project_dir else {},
    )


def _build_character_dna(
    name: str, structured: dict, from_source: str,
) -> str:
    """从结构化字段+原文构建角色DNA因果链：经历→性格→视觉"""
    parts = []
    # 核心欲望
    desire = structured.get("核心欲望", structured.get("欲望", ""))
    if desire:
        parts.append(f"核心欲望：{desire}")
    # 最大恐惧
    fear = structured.get("最大恐惧", structured.get("恐惧", ""))
    if fear:
        parts.append(f"最大恐惧：{fear}")
    # 人生经历
    experience = structured.get("人生经历", structured.get("经历", ""))
    if experience:
        parts.append(f"人生经历：{experience}")
    # 行为习惯
    habits = structured.get("行为习惯", structured.get("习惯", ""))
    if habits:
        parts.append(f"行为习惯：{habits}")
    # 成长环境
    background = structured.get("成长环境", structured.get("背景", ""))
    if background:
        parts.append(f"成长环境：{background}")
    # 社会阶层
    social_class = structured.get("社会阶层", "")
    if social_class:
        parts.append(f"社会阶层：{social_class}")

    if not parts:
        # 回退：从 from_source 提取关键信息
        parts.append(f"人物背景：{from_source[:300] if from_source else name}")

    return "\n".join(parts)


def _infer_visual_symbol(name: str, from_source: str) -> str:
    """推断视觉符号——角色最具辨识度的物品"""
    # 从原文找关键词
    symbols = []
    for kw in ["玉简", "令牌", "剑", "刀", "笛", "佩", "簪", "护腕", "耳坠", "怀表", "钥匙"]:
        if kw in from_source:
            symbols.append(kw)
    if symbols:
        return f"{name}的视觉符号：{'、'.join(symbols)}（来源：小说原文提及）"
    return f"{name}的视觉符号：根据角色身份推导，需有来源故事"


def _infer_hair_style(name: str, structured: dict) -> str:
    """推断发型——来源于生活状态、职业、身份"""
    hair = structured.get("发型", "")
    if hair:
        return hair
    role = structured.get("职业", "")
    if "弟子" in role or "外门" in role:
        return f"{name}发型：修仙宗门弟子常见束发，简朴整洁，体现身份"
    if "长老" in role or "掌门" in role:
        return f"{name}发型：长者束发或散发，气质沉稳"
    return f"{name}发型：符合角色身份与生活状态"


def _infer_clothing_state(structured: dict, from_source: str) -> str:
    """推断服装状态——体现经济条件、身份地位、当前处境"""
    clothing = structured.get("服装", "")
    if clothing:
        # 检查是否有磨损/旧/破等关键词
        wear_keywords = ["磨损", "旧", "破", "战损", "褪色", "补丁", "褶皱"]
        has_wear = any(kw in clothing for kw in wear_keywords)
        if has_wear:
            return f"{clothing}（体现经济条件与当前处境）"
        return f"{clothing}（体现身份地位）"
    return "服装状态：根据角色经济条件与身份推导"


def _infer_body_features(name: str, from_source: str) -> str:
    """推断身体特征——伤痕、肤色、职业痕迹、训练痕迹、体态"""
    features = []
    if "伤" in from_source or "疤" in from_source:
        features.append("可见伤痕（来源：小说原文提及）")
    if "黑" in from_source or "苍白" in from_source:
        features.append("肤色特征（来源：小说原文提及）")
    if not features:
        features.append(f"{name}身体特征：根据角色训练与经历推导")
    return "；".join(features)


def _infer_facial_features(
    name: str, structured: dict, from_source: str,
) -> str:
    """推断面部特征——脸型、眼型、唇形、眉骨、皮肤状态、年龄感、疲惫感"""
    parts = []
    # 从 structured 提取
    face = structured.get("面部特征", structured.get("面容", ""))
    if face:
        parts.append(face)
    # 从原文关键词补充
    if "疲惫" in from_source or "憔悴" in from_source:
        parts.append("疲惫感（来源：小说原文描述）")
    if "少年" in from_source:
        parts.append("少年感")
    if not parts:
        parts.append(f"{name}面部特征：强调脸型结构与年龄感，拒绝模板脸")
    return "；".join(parts)


def _build_xianxia_supplement(structured: dict, from_source: str) -> str:
    """玄幻角色专用补全——修炼体系、血脉、图腾、能量纹路"""
    parts = []
    cultivation = structured.get("修炼体系", structured.get("修为", ""))
    if cultivation:
        parts.append(f"修炼体系：{cultivation}")
    bloodline = structured.get("血脉", "")
    if bloodline:
        parts.append(f"血脉特征：{bloodline}")
    power_source = structured.get("力量来源", "")
    if power_source:
        parts.append(f"力量来源：{power_source}")
    battle_style = structured.get("战斗风格", "")
    if battle_style:
        parts.append(f"战斗风格：{battle_style}")
    totem = structured.get("图腾", structured.get("纹样", ""))
    if totem:
        parts.append(f"图腾/纹样系统：{totem}")
    energy = structured.get("能量纹路", "")
    if energy:
        parts.append(f"能量纹路：{energy}")

    if not parts:
        # 从原文推断修仙题材特征
        xianxia_keywords = ["器道", "炼器", "阵法", "灵力", "修仙", "宗门", "丹药", "玉简"]
        matched = [kw for kw in xianxia_keywords if kw in from_source]
        if matched:
            parts.append(f"修仙体系特征：涉及{'、'.join(matched)}，需影视化设计战甲/武器/饰品/配色")
            parts.append("禁止直接参考动漫，必须重新影视化设计")
        else:
            parts.append("（本角色非玄幻题材，跳过此阶段）")

    return "\n".join(parts)


def _build_differentiation_check(
    char_id: str,
    char_name: str,
    all_char_assets: list,
    source_parsed: dict,
) -> str:
    """角色差异化检查——确保每个角色拥有独立视觉识别度"""
    if not all_char_assets:
        return f"（仅有单角色，跳过差异化检查）"

    other_chars = [a for a in all_char_assets if a["asset_id"] != char_id]
    if not other_chars:
        return f"（仅有单角色，跳过差异化检查）"

    parts = [f"当前角色：{char_name}（{char_id}）"]
    parts.append("需对比的其他角色：")
    for other in other_chars:
        other_name = other.get("name", "")
        other_id = other.get("asset_id", "")
        other_info = next(
            (c for c in source_parsed.get("characters", []) if c.get("asset_id") == other_id),
            None,
        )
        other_desc = ""
        if other_info:
            other_struct = other_info.get("structured", {})
            other_desc = other_struct.get("视觉锚点", other_info.get("description", ""))[:80]
        parts.append(f"  - {other_name}（{other_id}）：{other_desc}")

    parts.append("检查项：发型、视觉符号、服装风格、身体特征、气质关键词、核心配饰")
    parts.append("如果与上述任何角色重复，必须主动重新设计，确保独立视觉识别度。")

    return "\n".join(parts)


def _build_integrated_description(
    name: str,
    age_role: str,
    personality: str,
    clothing: str,
    visual_anchor: str,
    visual_symbol: str,
    hair_style: str,
    clothing_state: str,
    accessories: str,
    body_features: str,
    facial_features: str,
    aura_keywords: str,
) -> str:
    """整合所有视觉DNA维度为一段完整角色描述"""
    parts = []
    parts.append(f"{name}，{age_role}。")
    if personality:
        parts.append(f"气质：{personality}。")
    if facial_features:
        parts.append(f"面部：{facial_features}。")
    if hair_style:
        parts.append(f"发型：{hair_style}。")
    if clothing_state:
        parts.append(f"服装：{clothing_state}。")
    if body_features:
        parts.append(f"身体：{body_features}。")
    if visual_symbol:
        parts.append(f"视觉符号：{visual_symbol}。")
    if accessories:
        parts.append(f"配饰：{accessories}。")
    if visual_anchor:
        parts.append(f"视觉锚点：{visual_anchor}。")
    return " ".join(parts)


def update_manifest_with_prompt(
    manifest: dict,
    char_id: str,
    prompt_file_rel: str,
) -> None:
    """在 manifest 中登记新生成的 prompt 版本"""
    for asset in manifest.get("assets", []):
        if asset["asset_id"] == char_id:
            versions = asset.setdefault("versions", [])
            # 检查是否已有 v001
            existing_v001 = next(
                (v for v in versions if v.get("version_id") == "v001"),
                None,
            )
            if existing_v001:
                # 升级为 v002
                new_version_id = f"v{len(versions) + 1:03d}"
            else:
                new_version_id = "v001"
            versions.append({
                "version_id": new_version_id,
                "file": prompt_file_rel,
                "type": "prompt",
                "status": "needs_user_review",
                "created_at": utc_now(),
                "notes": "Generated by compile_character_prompts.py",
            })
            # status 改为 needs_user_review（除非已经 approved）
            if asset.get("status") == "draft":
                asset["status"] = "needs_user_review"
            return


def main() -> int:
    parser = argparse.ArgumentParser(
        description="从 source.md + asset_manifest 生成角色提示词"
    )
    parser.add_argument("project", help="项目目录路径")
    parser.add_argument("--asset-id", help="指定角色 asset_id（默认全部）")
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

    char_assets = [a for a in manifest["assets"] if a["type"] == "character"]
    if args.asset_id:
        char_assets = [a for a in char_assets if a["asset_id"] == args.asset_id]
        if not char_assets:
            print(f"FAIL 找不到角色：{args.asset_id}")
            return 1

    out_dir = Path(args.out_dir) if args.out_dir else project / "prompts" / "formal_prompts"
    out_dir.mkdir(parents=True, exist_ok=True)

    source_parsed = parse_source_md(source)
    generated_count = 0
    for ca in char_assets:
        content = build_character_prompt(
            source_parsed, ca, project_style, visual_style,
            all_char_assets=char_assets,
            project_dir=project,
        )
        out_path = out_dir / character_prompt_path(project, ca["asset_id"]).name
        out_path.write_text(content, encoding="utf-8")
        print(f"OK {ca['asset_id']} ({ca['name']}) → {rel_display(out_path)}")
        if args.update_manifest:
            update_manifest_with_prompt(
                manifest, ca["asset_id"], rel_display(out_path),
            )
        generated_count += 1

    if args.update_manifest:
        from common import write_json
        write_json(manifest_path, manifest)
        print(f"OK 更新 {rel_display(manifest_path)}")

    print(f"完成：生成 {generated_count} 个角色提示词")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
