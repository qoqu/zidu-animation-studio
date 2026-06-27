#!/usr/bin/env python3
"""
compile_prop_prompts.py — 从 source.md 生成道具 prompt
兼容老格式（单行自由文本）和新格式（结构化多行）。

用法：python compile_prop_prompts.py <project_path>
例：python compile_prop_prompts.py examples/demo_ep01
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json, utc_now  # noqa: E402
from compile_common import (  # noqa: E402
    parse_source_md,
    make_prop_id,
    load_prompt_template,
    fill_template,
    load_style_baseline_kwargs,  # v4.0.32 美术基底注入
)


def _extract_prop_dimensions(description: str, name: str) -> dict:
    """
    从道具 description 抽取 4 个维度：material / shape / visual_anchor / environment
    支持老格式（关键词匹配）和新格式（结构化冒号分隔）。
    """
    import re

    dims = {
        "material": "",
        "shape": "",
        "visual_anchor": "",
        "environment": "",
    }

    # 新格式：按冒号拆字段
    structured = {}
    for line in description.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"^([\u4e00-\u9fa5A-Za-z]+)\s*[::]\s*(.+)$", line)
        if m:
            structured[m.group(1).strip()] = m.group(2).strip()

    if structured:
        # 新格式：直接映射
        dims["material"] = (
            structured.get("材质")
            or structured.get("材质色泽")
            or structured.get("材料")
            or ""
        )
        dims["shape"] = (
            structured.get("造型")
            or structured.get("造型与状态")
            or structured.get("形态")
            or ""
        )
        dims["visual_anchor"] = (
            structured.get("视觉锚点")
            or structured.get("特征")
            or structured.get("细节")
            or ""
        )
        dims["environment"] = (
            structured.get("环境")
            or structured.get("环境与光影")
            or ""
        )

        # 任一维度空则回退到老格式关键词
        if not all(dims.values()):
            fallback = _extract_prop_dimensions_old(description, name)
            for k, v in fallback.items():
                if not dims[k]:
                    dims[k] = v
    else:
        dims = _extract_prop_dimensions_old(description, name)

    return dims


def _extract_prop_dimensions_old(description: str, name: str) -> dict:
    """老格式：从单行自由文本中按关键词抽取维度。"""
    import re

    dims = {
        "material": "",
        "shape": "",
        "visual_anchor": "",
        "environment": "",
    }

    desc = description.strip()
    parts = re.split(r"[，,。；;]", desc)
    parts = [p.strip() for p in parts if p.strip()]

    material_keys = ["木", "金属", "铁", "铜", "银", "金", "皮", "布", "纸", "塑料", "玻璃", "瓷", "竹", "玉", "石"]
    shape_keys = ["盒", "箱", "箱", "袋", "瓶", "罐", "照片", "相", "书", "信", "钥匙", "表", "链", "环", "盘", "盒"]
    anchor_keys = ["磨秃", "划痕", "破损", "泛黄", "折痕", "字", "文字", "刻", "手", "链", "链子", "链纹", "表", "链子", "怀表"]

    for p in parts:
        if any(k in p for k in material_keys) and not dims["material"]:
            dims["material"] = p
        elif any(k in p for k in shape_keys) and not dims["shape"]:
            dims["shape"] = p
        elif any(k in p for k in anchor_keys) and not dims["visual_anchor"]:
            dims["visual_anchor"] = p

    # 兜底：把整个 desc 拆开
    if not dims["material"]:
        dims["material"] = parts[0] if parts else desc
    if not dims["shape"]:
        dims["shape"] = name
    if not dims["visual_anchor"]:
        dims["visual_anchor"] = "、".join(parts[1:3]) if len(parts) >= 3 else desc
    if not dims["environment"]:
        dims["environment"] = "中性灰背景，单光源柔光，主体居中"

    return dims


# v4.0.32: LLM 抽取 4 维度（治本：不被 source.md 描述格式限制）
def _extract_prop_dimensions_llm(description: str, name: str, project_dir: str | Path | None = None) -> dict:
    """
    用 LLM 从 source 外观描述中抽取 4 个维度（material / shape / visual_anchor / environment）。
    fallback：LLM 不可用 → 调老格式关键词匹配 → 兑底默认值。
    """
    import json
    import os
    import re

    dims = {
        "material": "",
        "shape": "",
        "visual_anchor": "",
        "environment": "",
    }

    api_key = os.environ.get("DASHSCOPE_API_KEY", "")
    if not api_key:
        # 无 API key → fallback 老格式
        return _extract_prop_dimensions_old(description, name)

    system = (
        "你是一个动漫道具描述抽取助手。根据用户提供的“道具名称”和“外观描述”，"
        "抽取并输出 4 个维度：material（材质色泽）、shape（造型与状态）、visual_anchor（视觉锚点，必须可识别）、environment（环境与光影）。"
        "输出必须是合法 JSON，键名固定为 material / shape / visual_anchor / environment，值为中文短句。慎防遗漏信息（如“散发着刺鼻麝香气味的荷包” → 材质“锦缎＋参股药末气味”、锚点“荷包收口抽绳与蝴蝶兰花纹”）。"
    )
    user_prompt = (
        f"道具名称：{name}\n"
        f"外观描述：{description}\n\n"
        "输出 JSON："
    )

    try:
        from openai import OpenAI
        client = OpenAI(
            api_key=api_key,
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
        )
        resp = client.chat.completions.create(
            model="qwen3.7-plus-2026-05-26",
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user_prompt},
            ],
            temperature=0.3,
            max_tokens=500,
        )
        content = resp.choices[0].message.content.strip()
        # 去掉可能的 ```json ... ``` 包装
        content = re.sub(r"^```(?:json)?\s*", "", content)
        content = re.sub(r"\s*```$", "", content)
        parsed = json.loads(content)
        for k in dims:
            v = parsed.get(k, "").strip()
            if v:
                dims[k] = v
        # 任一维度空 → 兑老格式填充
        if not all(dims.values()):
            fallback = _extract_prop_dimensions_old(description, name)
            for k in dims:
                if not dims[k]:
                    dims[k] = fallback[k]
    except Exception as e:
        print(f"WARN LLM 抽取道具维度失败，兑底老格式：{e}")
        return _extract_prop_dimensions_old(description, name)

    return dims


def build_prop_prompt(asset: dict, source: dict, project_dir: str | Path | None = None) -> str:
    """从 source 数据生成单个道具 prompt。"""
    asset_id = asset["asset_id"]
    name = asset["name"]
    # source["props"] 是 list[dict]: [{'asset_id', 'name', 'description', ...}]
    prop_entry = next((p for p in source.get("props", []) if p.get("asset_id") == asset_id), None)
    description = prop_entry.get("description", "") if prop_entry else ""

    if not description:
        return f"# {asset_id} {name}\n\n（缺少 source 描述）\n"

    dims = _extract_prop_dimensions_llm(description, name, project_dir)

    template = load_prompt_template("prop_key_visual.md")
    prompt = fill_template(
        template,
        asset_id=asset_id,
        name=name,
        source_ref=f"source/source.md#{name}",
        prop_subject=f"{name}（{description}）",
        material_and_color=dims["material"] or "未指定",
        shape_and_condition=dims["shape"] or name,
        visual_anchor=dims["visual_anchor"] or "未指定",
        environment_and_lighting=dims["environment"] or "中性灰背景，单光源柔光，主体居中",
        style_and_rendering="电影质感，参考帧风格，真实材质表现，写实质感，柔和打光，景深适中",
        **load_style_baseline_kwargs(project_dir, "prop") if project_dir else {},
    )

    return prompt


def compile_props(project_path: Path, source: dict, manifest: dict) -> list[dict]:
    """编译所有道具的 prompt，写入 manifest。"""
    new_versions = []
    for asset in manifest.get("assets", []):
        if asset["type"] != "prop":
            continue

        prompt_text = build_prop_prompt(asset, source, project_path)
        if prompt_text.startswith("# ") and "缺少" in prompt_text:
            continue

        # 写到 examples/demo_ep01/prompts/formal_prompts/<ID>_key_visual.md
        out_dir = project_path / "prompts" / "formal_prompts"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / f"{asset['asset_id']}_key_visual.md"
        out_file.write_text(prompt_text, encoding="utf-8")

        # 更新 manifest，加一个新 version
        from stage7_trial_character import next_version

        version_num = next_version(asset)
        version_id = f"v{version_num:03d}"
        new_v = {
            "version_id": version_id,
            "file": out_file.as_posix(),
            "type": "prompt",
            "status": "needs_user_review",
            "created_at": utc_now(),
            "notes": "Generated by compile_prop_prompts.py",
        }
        asset.setdefault("versions", []).append(new_v)
        asset["status"] = "needs_user_review"
        new_versions.append({"asset_id": asset["asset_id"], "version_id": version_id, "file": str(out_file)})

    return new_versions


def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="从 source.md + asset_manifest 生成道具提示词"
    )
    parser.add_argument("project", help="项目目录路径")
    parser.add_argument(
        "--update-manifest", action="store_true", default=True,
        help="在 asset_manifest.json 中登记生成的 prompt（默认 True）",
    )
    parser.add_argument(
        "--no-update-manifest", dest="update_manifest", action="store_false",
        help="不写 asset_manifest.json（仅生成 prompt 文件）",
    )
    args = parser.parse_args()

    project_path = Path(args.project).resolve()
    if not project_path.exists():
        print(f"FAIL 项目目录不存在：{project_path}")
        return 1

    source_file = project_path / "source" / "source.md"
    manifest_file = project_path / "ctl" / "asset_manifest.json"

    if not source_file.exists():
        print(f"FAIL 找不到 {source_file}")
        return 1
    if not manifest_file.exists():
        print(f"FAIL 找不到 {manifest_file}")
        return 1

    source = parse_source_md(source_file)
    manifest = read_json(manifest_file)

    print(f"[解析] {source_file} 完成")
    new_versions = compile_props(project_path, source, manifest)

    if args.update_manifest:
        write_json(manifest_file, manifest)
        print(f"[写入] {manifest_file}")
    else:
        print(f"[跳过] 不写 manifest（--no-update-manifest）")

    print(f"   新增 {len(new_versions)} 个道具 prompt:")
    for v in new_versions:
        print(f"   - {v['asset_id']} {v['version_id']} → {v['file']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
