#!/usr/bin/env python3
"""
novel_to_source.py — 小说→资产定义 桥梁脚本

三层资产管线中的第二层：
  Layer 1: 小说 → 素材提取 (adapt_novel → analysis_report)
  Layer 2: 小说 → 资产定义 (本脚本 → source.md)  ← 你现在在这里
  Layer 3: 剧本 → 生产过滤 (compile_asset_manifest → 仅本集资产)

本脚本读取小说原文，提取角色/场景/道具的结构化定义，
写入 source/source.md（与 compile_asset_manifest 兼容的格式）。

与 adapt_novel.py 的分工：
  adapt_novel.py 负责"剧情提取"——题材分析/冲突/爽点/钩子
  novel_to_source.py 负责"资产定义"——角色外貌/场景陈设/道具描述

需要环境变量 DASHSCOPE_API_KEY（阿里云百炼 API Key）。
"""
from __future__ import annotations
import argparse, json, os, re, sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import setup_utf8_stdout  # noqa: E402

setup_utf8_stdout()

DEFAULT_MODEL = "qwen3.7-plus"  # 2026-06-19 验证有额度；qwen3.5 系列 403 free tier，qwen3.7-plus 可用


def load_novel(novel_path: Path) -> str:
    """读取小说原文"""
    if not novel_path.exists():
        print(f"[FAIL] 小说文件不存在: {novel_path}")
        sys.exit(1)
    text = novel_path.read_text(encoding="utf-8")
    # 太长就截取前 30000 字（够提取资产定义了）
    if len(text) > 30000:
        print(f"[INFO] 小说过长 ({len(text)} 字)，截取前 30000 字用于资产提取")
        text = text[:30000]
    return text


def call_llm_for_extraction(novel_text: str, extract_type: str) -> dict[str, Any]:
    """调用 LLM 提取结构化资产定义

    extract_type: 'characters' | 'scenes' | 'props'
    返回 JSON 列表。
    """
    from openai import OpenAI

    prompts = {
        "characters": """你是一个小说→漫剧资产定义专家。
请从小说中提取所有主要角色（2-8个），输出 JSON 数组，每个元素包含：
  - asset_id: C01, C02, ... C99
  - name: 角色名
  - age: 年龄描述（如"18岁"、"60-70岁"）
  - occupation: 职业/身份
  - costume: 服装特征（详细到颜色和款式）
  - accessories: 配饰（如"玉佩"、"老花镜"）
  - personality: 性格关键词（2-4个）
  - visual_anchor: 视觉锚点（最显著的外貌特征，如"满头白发"）
  - description: 整体外貌描述（2-3句话）

注意：只提取有明确外形描写的角色。路人甲乙丙丁跳过。
相邻镜头需无大跳（不符合漫画相邻镜头连续性原则的跳过）。

输出纯 JSON，不要 markdown 包裹。""",

        "scenes": """你是一个小说→漫剧场景定义专家。
请从小说中提取所有主要场景（1-6个），输出 JSON 数组，每个元素包含：
  - asset_id: S01, S02, ... S99
  - name: 场景名
  - time: 时间（"白天"/"夜晚"/"黄昏"）
  - mood: 氛围关键词（2-3个）
  - key_elements: 核心视觉元素（数组，3-6个）
  - color_palette: 色调描述
  - description: 场景整体描述（2-3句话）

只提取剧情中具体描写的场景，抽象过渡场景跳过。

输出纯 JSON，不要 markdown 包裹。""",

        "props": """你是一个小说→漫剧道具定义专家。
请从小说中提取所有关键道具（1-5个），输出 JSON 数组，每个元素包含：
  - asset_id: P01, P02, ... P99
  - name: 道具名
  - owner: 归属角色
  - significance: 在剧情中的重要性描述
  - visual: 外观描述（颜色/形状/材质）
  - description: 整体描述（1-2句话）

只提取有明确外形描写且对剧情有推动作用的重要道具。背景装饰道具跳过。

输出纯 JSON，不要 markdown 包裹。""",
    }

    client = OpenAI(
        api_key=os.environ.get("DASHSCOPE_API_KEY", ""),
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )

    print(f"  ⏳ 提取 {extract_type}...", end="", flush=True)
    resp = client.chat.completions.create(
        model=DEFAULT_MODEL,
        messages=[
            {"role": "system", "content": prompts[extract_type]},
            {"role": "user", "content": f"小说内容：\n\n{novel_text[:25000]}"},
        ],
        temperature=0.3,
        response_format={"type": "json_object"},
    )
    print(f" done ({resp.usage.completion_tokens}/{resp.usage.total_tokens} tokens)" if resp.usage else " done")

    raw = resp.choices[0].message.content
    # 去掉可能的 markdown 包裹
    raw = re.sub(r'^```(?:json)?\n', '', raw.strip())
    raw = re.sub(r'\n```$', '', raw)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        print(f"  [WARN] LLM 返回非法 JSON，尝试修复...")
        # 如果返回的是数组而非对象，包一层
        raw_trimmed = raw.strip()
        if raw_trimmed.startswith('[') and raw_trimmed.endswith(']'):
            data = json.loads(raw_trimmed)
            return data if isinstance(data, list) else [data]
        print(f"  [FAIL] JSON 解析失败，返回空列表")
        return []

    # 归一化：如果是对象包含列表字段，抽取
    if isinstance(data, dict):
        for key in [extract_type, 'items', 'data', 'list', 'assets']:
            if key in data and isinstance(data[key], list):
                return data[key]
        # 纯 dict 对象，包成列表
        return [data]

    if isinstance(data, list):
        return data

    return []


def write_source_md(project_dir: Path, proj_name: str,
                    characters: list[dict], scenes: list[dict], props: list[dict],
                    existing: str | None) -> tuple[str, list[str]]:
    """生成 source.md 内容，与现有内容合并

    返回 (新内容, 变更清单)
    """
    changes: list[str] = []

    # 角色定义
    char_lines: list[str] = []
    for c in characters:
        aid = c.get("asset_id", "CXX")
        name = c.get("name", "未知")
        desc = c.get("description", "")
        age = c.get("age", "")
        occ = c.get("occupation", "")
        costume = c.get("costume", "")
        acc = c.get("accessories", "")
        personality = c.get("personality", "")
        va = c.get("visual_anchor", "")
        structured = []
        if age: structured.append(f"    年龄: {age}")
        if occ: structured.append(f"    职业: {occ}")
        if costume: structured.append(f"    服装: {costume}")
        if acc: structured.append(f"    配饰: {acc}")
        if personality:
            p_str = personality if isinstance(personality, str) else ", ".join(personality)
            structured.append(f"    性格: {p_str}")
        if va: structured.append(f"    视觉锚点: {va}")
        if structured:
            char_lines.append(f"- {aid} {name}")
            char_lines.extend(structured)
            char_lines.append("")
        else:
            char_lines.append(f"- {aid} {name}：{desc}")
            char_lines.append("")
        changes.append(f"  角色: {aid} {name}")

    # 场景定义
    scene_lines: list[str] = []
    for s in scenes:
        aid = s.get("asset_id", "SXX")
        name = s.get("name", "未知")
        desc = s.get("description", "")
        time_ = s.get("time", "")
        mood = s.get("mood", "")
        elements = s.get("key_elements", [])
        cp = s.get("color_palette", "")
        structured = []
        if time_: structured.append(f"    时间: {time_}")
        if mood:
            m_str = mood if isinstance(mood, str) else ", ".join(mood)
            structured.append(f"    氛围: {m_str}")
        if elements:
            e_str = elements if isinstance(elements, str) else ", ".join(elements)
            structured.append(f"    核心元素: {e_str}")
        if cp: structured.append(f"    色调: {cp}")
        if structured:
            scene_lines.append(f"- {aid} {name}")
            scene_lines.extend(structured)
            scene_lines.append("")
        else:
            scene_lines.append(f"- {aid} {name}：{desc}")
            scene_lines.append("")
        changes.append(f"  场景: {aid} {name}")

    # 道具定义
    prop_lines: list[str] = []
    for p in props:
        aid = p.get("asset_id", "PXX")
        name = p.get("name", "未知")
        desc = p.get("description", "")
        owner = p.get("owner", "")
        significance = p.get("significance", "")
        visual = p.get("visual", "")
        structured = []
        if owner: structured.append(f"    归属: {owner}")
        if significance: structured.append(f"    作用: {significance}")
        if visual: structured.append(f"    外观: {visual}")
        if structured:
            prop_lines.append(f"- {aid} {name}")
            prop_lines.extend(structured)
            prop_lines.append("")
        else:
            prop_lines.append(f"- {aid} {name}：{desc}")
            prop_lines.append("")
        changes.append(f"  道具: {aid} {name}")

    # 拼接
    sections = []
    if proj_name:
        sections.append(f"# {proj_name}\n")
    sections.append("## 一句话故事\n（请根据分析报告填写）\n")
    sections.append("## 主要角色\n" + "\n".join(char_lines).strip())
    sections.append("## 主要场景\n" + "\n".join(scene_lines).strip())
    sections.append("## 关键道具\n" + "\n".join(prop_lines).strip())
    sections.append("## 剧情段落\n（请根据分析报告填写，每行一个段落，用 `- ` 开头）\n")
    sections.append("## 视觉风格\n（请根据分析报告填写风格方向）\n")

    return "\n".join(sections) + "\n", changes


def main():
    ap = argparse.ArgumentParser(
        description="小说→资产定义 桥梁：从小说提取角色/场景/道具定义，写入 source.md"
    )
    ap.add_argument("novel", help="小说文件路径 (.txt 或 .md)")
    ap.add_argument("--project", default=".", help="项目目录（默认当前目录）")
    ap.add_argument("--name", default="", help="项目名称（默认取项目目录名）")
    # 验证模型在 BailianModels 已验证清单里
    from common import is_bailian_model, BailianModels
    if not is_bailian_model(DEFAULT_MODEL):
        print(f"[FAIL] DEFAULT_MODEL '{DEFAULT_MODEL}' 不在已验证的 BailianModels 清单里")
        sys.exit(1)
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"LLM 模型（默认 {DEFAULT_MODEL}，必须从 common.BailianModels type=chat 选）")
    ap.add_argument("--section", choices=["characters", "scenes", "props", "all"],
                    default="all", help="只提取指定部分")
    args = ap.parse_args()

    project_dir = Path(args.project).resolve()
    novel_path = Path(args.novel).resolve()
    proj_name = args.name or project_dir.name

    # ---- 读取小说 ----
    print(f"[1/4] 读取小说: {novel_path}")
    novel_text = load_novel(novel_path)

    # ---- 检查 API Key ----
    if not os.environ.get("DASHSCOPE_API_KEY"):
        print("[FAIL] 需要设置 DASHSCOPE_API_KEY 环境变量")
        sys.exit(1)

    # ---- LLM 提取 ----
    sections = args.section.split(",") if args.section != "all" else ["characters", "scenes", "props"]
    if args.section == "all":
        sections = ["characters", "scenes", "props"]

    print(f"[2/4] LLM 提取资产定义（模型: {args.model}）")
    characters: list[dict] = []
    scenes: list[dict] = []
    props_list: list[dict] = []

    if "characters" in sections or args.section == "all":
        characters = call_llm_for_extraction(novel_text, "characters")
        print(f"       → 提取到 {len(characters)} 个角色")
    if "scenes" in sections or args.section == "all":
        scenes = call_llm_for_extraction(novel_text, "scenes")
        print(f"       → 提取到 {len(scenes)} 个场景")
    if "props" in sections or args.section == "all":
        props_list = call_llm_for_extraction(novel_text, "props")
        print(f"       → 提取到 {len(props_list)} 个道具")

    # ---- 生成 source.md ----
    print(f"[3/4] 生成 source.md")

    # 检查现有 source.md
    source_dir = project_dir / "source"
    source_path = source_dir / "source.md"
    existing = None
    if source_path.exists():
        existing = source_path.read_text(encoding="utf-8")
        print(f"      发现已有 source.md，将进行合并")

    content, changes = write_source_md(
        project_dir, proj_name, characters, scenes, props_list, existing
    )

    # ---- 写入 ----
    source_dir.mkdir(parents=True, exist_ok=True)
    source_path.write_text(content, encoding="utf-8")

    print(f"[4/4] 写入完成: {source_path}")
    print(f"\n变更清单 ({len(changes)} 项):")
    for c in changes:
        print(f"  {c}")

    # 适配 novel 目录复制
    novel_dest = source_dir / "original_novel.md"
    if novel_path.suffix in (".txt", ".md") and not novel_dest.exists():
        novel_text_full = novel_path.read_text(encoding="utf-8")
        novel_dest.write_text(novel_text_full, encoding="utf-8")
        print(f"\n[INFO] 小说原文已复制到: {novel_dest}（供 Stage 0.1 素材提取使用）")

    print(f"\n下一步建议:")
    print(f"  1. 检查 {source_path} 的定义是否准确")
    print(f"  2. 填写 ## 一句话故事 / 剧情段落 / 视觉风格 三节（从 adapt_novel 分析报告取）")
    print(f"  3. 运行 python scripts/compile_asset_manifest.py {project_dir}")


if __name__ == "__main__":
    main()
