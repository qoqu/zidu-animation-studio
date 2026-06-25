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

# 模型降级链：免费额度绑单个模型，后缀时间的快照版本算独立模型
# 403 (FreeTierOnly) 或超时时自动切下一个
TEXT_MODEL_FALLBACK_CHAIN = [
    "qwen3.7-plus",
    "qwen3.7-plus-2026-05-26",
    "qwen3.7-max-preview",
    "qwen3.6-plus-2026-04-02",
    "qwen3.6-max-preview",
    "qwen3.6-flash",
    "qwen3.6-27b",
    "qwen3.5-plus",
    "qwen3.5-flash",
]

CACHE_FILENAME = "_assets_cache.json"
NAME_MATCH_THRESHOLD = 0.75  # name 模糊匹配同一人阈值，可调


def load_cache(project_dir: Path) -> dict:
    """读缓存：source/_assets_cache.json"""
    path = project_dir / "source" / CACHE_FILENAME
    if not path.exists():
        return {
            "characters": [],
            "scenes": [],
            "props": [],
            "created_at": "",
            "updated_at": "",
        }
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        # 防止空字段
        for k in ("characters", "scenes", "props"):
            data.setdefault(k, [])
        return data
    except json.JSONDecodeError:
        print(f"[WARN] 缓存文件损坏，重新创建: {path}")
        return {"characters": [], "scenes": [], "props": [], "created_at": "", "updated_at": ""}


def save_cache(project_dir: Path, data: dict) -> Path:
    """写缓存"""
    from datetime import datetime
    now = datetime.now().isoformat(timespec="seconds")
    if not data.get("created_at"):
        data["created_at"] = now
    data["updated_at"] = now
    path = project_dir / "source" / CACHE_FILENAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _name_similarity(a: str, b: str) -> float:
    """name 相似度：长公共子串 / SequenceMatcher 取 max"""
    from difflib import SequenceMatcher
    a, b = (a or "").strip(), (b or "").strip()
    if not a or not b:
        return 0.0
    # 1) 完全包含
    if a in b or b in a:
        return 0.95
    # 2) SequenceMatcher
    return SequenceMatcher(None, a, b).ratio()


def merge_assets_by_id(
    section: str,
    existing: list[dict],
    new: list[dict],
    threshold: float = NAME_MATCH_THRESHOLD,
) -> tuple[list[dict], list[str]]:
    """合并：按 name 模糊匹配（主路径）

    LLM 每次提取不稳定（资产名同义变体、描述措辞变），所以**不信任 LLM 给的 asset_id**。
    匹配顺序：
      1) name 精确匹配
      2) name 模糊匹配 (>= threshold) → 视为同人，复用旧 asset_id
      3) 都不匹配 → 按 max(existing_num)+1 分配新 ID

    字段合并策略：new 里的非空字段补充到 old 上，**不覆盖已审阅的字段**。
    「已审阅」 = 缓存里存在且有 _verified 标记（默认未审阅）。这样人工 review 后加 _verified 即可锁定。
    """
    log: list[str] = []
    prefix = "C" if section == "characters" else ("S" if section == "scenes" else "P")

    max_num = 0
    for a in existing:
        m = re.match(rf"{prefix}(\d+)", a.get("asset_id", ""))
        if m:
            max_num = max(max_num, int(m.group(1)))

    # 走过的 name 不能重复匹配
    by_name: list[tuple[str, dict]] = [(a.get("name", "").strip(), a) for a in existing if a.get("name")]

    for item in new:
        new_name = (item.get("name", "") or "").strip()
        if not new_name:
            continue

        # 1) name 精确匹配
        matched_old: dict | None = None
        for old_name, old_asset in by_name:
            if old_name == new_name:
                matched_old = old_asset
                break

        # 2) name 模糊匹配
        if matched_old is None:
            best_score = 0.0
            best_old: dict | None = None
            for old_name, old_asset in by_name:
                s = _name_similarity(new_name, old_name)
                if s > best_score:
                    best_score = s
                    best_old = old_asset
            if best_score >= threshold:
                matched_old = best_old

        if matched_old is not None:
            old_id = matched_old["asset_id"]
            old_verified = matched_old.get("_verified", False)
            # 字段补充：未审阅字段才接受 LLM 覆盖
            for k, v in item.items():
                if k in ("asset_id", "_verified", "unverified"):
                    continue
                if v in (None, "", []):
                    continue
                if old_verified and matched_old.get(k):
                    # 已审阅且该字段非空 → 不覆盖
                    continue
                matched_old[k] = v
            matched_old.pop("unverified", None)
            score = _name_similarity(new_name, matched_old.get("name", ""))
            log.append(f"  [merged:{score:.2f}] {old_id} {matched_old.get('name','')} ← {new_name} 字段已补充")
            continue

        # 3) 新增
        max_num += 1
        assigned_id = f"{prefix}{max_num:02d}"
        item["asset_id"] = assigned_id
        item["unverified"] = True
        existing.append(item)
        by_name.append((new_name, item))
        log.append(f"  [new:{assigned_id}] {new_name} (unverified)")

    return existing, log


def assets_to_source_lines(section: str, assets: list[dict]) -> str:
    """从缓存里的 assets 列表生成 source.md 某节内容"""
    if section == "characters":
        lines: list[str] = []
        for c in assets:
            aid = c.get("asset_id", "CXX")
            name = c.get("name", "未知")
            desc = c.get("description", "")
            age = c.get("age", "")
            occ = c.get("occupation", "")
            costume = c.get("costume", "")
            acc = c.get("accessories", "")
            personality = c.get("personality", "")
            va = c.get("visual_anchor", "")
            tag = " [unverified]" if c.get("unverified") else ""
            parts: list[str] = []
            if age: parts.append(f"    年龄: {age}")
            if occ: parts.append(f"    职业: {occ}")
            if costume: parts.append(f"    服装: {costume}")
            if acc: parts.append(f"    配饰: {acc}")
            if personality:
                p_str = personality if isinstance(personality, str) else ", ".join(personality)
                parts.append(f"    性格: {p_str}")
            if va: parts.append(f"    视觉锚点: {va}")
            if parts:
                lines.append(f"- {aid} {name}{tag}")
                lines.extend(parts)
                lines.append("")
            else:
                lines.append(f"- {aid} {name}：{desc}{tag}")
                lines.append("")
        return "\n".join(lines).strip()
    elif section == "scenes":
        lines = []
        for s in assets:
            aid = s.get("asset_id", "SXX")
            name = s.get("name", "未知")
            desc = s.get("description", "")
            time_ = s.get("time", "")
            mood = s.get("mood", "")
            elements = s.get("key_elements", [])
            cp = s.get("color_palette", "")
            tag = " [unverified]" if s.get("unverified") else ""
            parts = []
            if time_: parts.append(f"    时间: {time_}")
            if mood:
                m_str = mood if isinstance(mood, str) else ", ".join(mood)
                parts.append(f"    氛围: {m_str}")
            if elements:
                e_str = elements if isinstance(elements, str) else ", ".join(elements)
                parts.append(f"    核心元素: {e_str}")
            if cp: parts.append(f"    色调: {cp}")
            if parts:
                lines.append(f"- {aid} {name}{tag}")
                lines.extend(parts)
                lines.append("")
            else:
                lines.append(f"- {aid} {name}：{desc}{tag}")
                lines.append("")
        return "\n".join(lines).strip()
    else:  # props
        lines = []
        for p in assets:
            aid = p.get("asset_id", "PXX")
            name = p.get("name", "未知")
            desc = p.get("description", "")
            owner = p.get("owner", "")
            significance = p.get("significance", "")
            visual = p.get("visual", "")
            tag = " [unverified]" if p.get("unverified") else ""
            parts = []
            if owner: parts.append(f"    归属: {owner}")
            if significance: parts.append(f"    作用: {significance}")
            if visual: parts.append(f"    外观: {visual}")
            if parts:
                lines.append(f"- {aid} {name}{tag}")
                lines.extend(parts)
                lines.append("")
            else:
                lines.append(f"- {aid} {name}：{desc}{tag}")
                lines.append("")
        return "\n".join(lines).strip()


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


def _call_llm_with_fallback(messages: list[dict], fallback_chain: list[str],
                             label: str = "") -> str | None:
    """带模型降级链的 LLM 调用

    messages: OpenAI messages 格式
    fallback_chain: 从优先到备选的模型名列表
    label: 日志标签

    返回 content 字符串；全部失败返回 None。
    """
    from openai import OpenAI

    client = OpenAI(
        api_key=os.environ.get("DASHSCOPE_API_KEY", ""),
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
    )

    for model_name in fallback_chain:
        for attempt in range(2):
            try:
                resp = client.chat.completions.create(
                    model=model_name,
                    messages=messages,
                    temperature=0.3,
                    response_format={"type": "json_object"},
                    timeout=120,
                )
                ut = resp.usage
                tok = f" ({ut.completion_tokens}/{ut.total_tokens} tok)" if ut else ""
                print(f" {label}{model_name}{tok}", end="", flush=True)
                return resp.choices[0].message.content
            except Exception as e:
                code = getattr(e, 'status_code', None) or getattr(e, 'code', None) or type(e).__name__
                is_free_tier = "AllocationQuota.FreeTierOnly" in str(e) or "403" in str(code)
                if attempt == 0:
                    if is_free_tier:
                        print(f" {label}{model_name} 403(no quota)->", end="", flush=True)
                        break  # 免费额度用完，不重试直接切下一个模型
                    else:
                        import time; time.sleep(5)
                        continue
                else:
                    print(f" {label}{model_name} retry fail->", end="", flush=True)
                    break
        else:
            break
    else:
        print(f" {label}全部模型不可用!")
        return None
    return None


def call_llm_for_extraction(novel_text: str, extract_type: str) -> dict[str, Any]:
    """调用 LLM 提取结构化资产定义

    extract_type: 'characters' | 'scenes' | 'props'
    返回 JSON 列表。
    """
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

        "story": """你是一个小说→漫剧叙事设计专家。
请从小说中提取以下三个维度的信息，输出 JSON 对象：
{
  "one_line_story": "一句话概括整个故事的核心冲突和走向（20-40字）",
  "plot_summary": [
    "剧情段落1（30-60字，用一句话描述起因）",
    "剧情段落2（30-60字）",
    ...
  ],
  "visual_style": "视觉风格方向描述（20-50字，包括整体色调、画风格式、参考风格等）"
}

注意：
- one_line_story 要抓住核心矛盾，不要流水账
- plot_summary 每条是一个叙事段落，不是分集，是故事结构
- visual_style 要具体到色调和画风，如“东方古风，暗冷色调为主，高潮场景暖光突破”

输出纯 JSON，不要 markdown 包裹。""",
    }

    print(f"  ⏳ 提取 {extract_type}...", end="", flush=True)
    raw = _call_llm_with_fallback(
        messages=[
            {"role": "system", "content": prompts[extract_type]},
            {"role": "user", "content": f"小说内容：\n\n{novel_text[:25000]}"},
        ],
        fallback_chain=TEXT_MODEL_FALLBACK_CHAIN,
        label=f"提取 {extract_type}: ",
    )
    if raw is None:
        print(f"")
        print(f"  [FAIL] 所有文本模型不可用")
        return []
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


def call_llm_for_story(novel_text: str, model: str) -> dict:
    """调用 LLM 提取故事元数据（一句话故事/剧情段落/视觉风格）

    返回 {one_line_story, plot_summary, visual_style}
    """
    from openai import OpenAI

    prompt = """你是一个小说→漫剧叙事设计专家。
请从小说中提取以下三个维度的信息，输出 JSON 对象：
{
  "one_line_story": "一句话概括整个故事的核心冲突和走向（20-40字）",
  "plot_summary": [
    "剧情段落1（30-60字，用一句话描述起因）",
    "剧情段落2（30-60字）",
    ...
  ],
  "visual_style": "视觉风格方向描述（20-50字，包括整体色调、画风格式、参考风格等）"
}

注意：
- one_line_story 要抓住核心矛盾，不要流水账
- plot_summary 每条是一个叙事段落，不是分集，是故事结构
- visual_style 要具体到色调和画风，如"东方古风，暗冷色调为主，高潮场景暖光突破"

输出纯 JSON，不要 markdown 包裹。"""

    print(f"  ⏳ 提取 story...", end="", flush=True)
    raw = _call_llm_with_fallback(
        messages=[
            {"role": "system", "content": prompt},
            {"role": "user", "content": f"小说内容：\n\n{novel_text[:25000]}"},
        ],
        fallback_chain=TEXT_MODEL_FALLBACK_CHAIN,
        label="story: ",
    )
    if raw is None:
        print(f"")
        print(f"  [FAIL] 所有文本模型不可用")
        return {}
    raw = re.sub(r'^```(?:json)?\n', '', raw.strip())
    raw = re.sub(r'\n```$', '', raw)

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        print(f"  [WARN] story JSON 解析失败，返回空")
        return {}

    # 归一化字段名
    result = {}
    for key in ["one_line_story", "plot_summary", "visual_style"]:
        if key in data:
            result[key] = data[key]
    return result


def write_source_md(project_dir: Path, proj_name: str,
                    char_body: str, scene_body: str, prop_body: str,
                    existing: str | None,
                    story_meta: dict | None = None) -> tuple[str, list[str]]:
    """生成 source.md 内容，与现有内容合并

    body 参数为已渲染的字符串（不带节标题）
    story_meta: {one_line_story, plot_summary, visual_style}，如有则覆盖三空节
    返回 (新内容, 变更清单)
    """
    changes: list[str] = []
    if char_body.strip():
        for line in char_body.split("\n"):
            if line.startswith("- "):
                changes.append(f"  角色节: {line[:80]}")
    if scene_body.strip():
        for line in scene_body.split("\n"):
            if line.startswith("- "):
                changes.append(f"  场景节: {line[:80]}")
    if prop_body.strip():
        for line in prop_body.split("\n"):
            if line.startswith("- "):
                changes.append(f"  道具节: {line[:80]}")

    # 拼接：与已有内容合并（按节，缺则补、有则替换）
    import re
    existing_sections: dict[str, str] = {}
    if existing:
        # 解析已有 source.md 的每个 ## 块
        for m in re.finditer(r'(^## .+?)(?=^## |\Z)', existing, re.M | re.S):
            head = m.group(1).split('\n', 1)
            existing_sections[head[0].strip()] = m.group(1)

    def section_block(title: str, body: str, default: str) -> str:
        """构造节。本轮有内容用本轮的；本轮空但已有内容则保留；都没有用默认占位"""
        if body.strip():
            return f"{title}\n{body}"
        if title in existing_sections and existing_sections[title].strip():
            # 去掉标题行，保留内容
            return existing_sections[title]
        return f"{title}\n{default}"

    char_block = section_block(
        "## 主要角色",
        char_body.strip(),
        "（请根据分析报告填写）"
    )
    scene_block = section_block(
        "## 主要场景",
        scene_body.strip(),
        "（请根据分析报告填写）"
    )
    prop_block = section_block(
        "## 关键道具",
        prop_body.strip(),
        "（请根据分析报告填写）"
    )
    # 一句话故事/剧情段落/视觉风格：story_meta 优先，其次保留已有，再不行默认占位
    story_text = ""
    if story_meta and story_meta.get("one_line_story"):
        story_text = story_meta["one_line_story"]
    if story_text.strip():
        story_block = f"## 一句话故事\n{story_text}"
    elif "## 一句话故事" in existing_sections and existing_sections["## 一句话故事"].strip():
        story_block = existing_sections["## 一句话故事"]
    else:
        story_block = "## 一句话故事\n（请根据分析报告填写）"

    plot_text = ""
    if story_meta and story_meta.get("plot_summary"):
        ps = story_meta["plot_summary"]
        if isinstance(ps, list):
            plot_text = "\n".join(f"- {p}" for p in ps)
        else:
            plot_text = str(ps)
    if plot_text.strip():
        plot_block = f"## 剧情段落\n{plot_text}"
    elif "## 剧情段落" in existing_sections and existing_sections["## 剧情段落"].strip():
        plot_block = existing_sections["## 剧情段落"]
    else:
        plot_block = "## 剧情段落\n（请根据分析报告填写，每行一个段落，用 `- ` 开头）"

    style_text = ""
    if story_meta and story_meta.get("visual_style"):
        style_text = story_meta["visual_style"]
    if style_text.strip():
        style_block = f"## 视觉风格\n{style_text}"
    elif "## 视觉风格" in existing_sections and existing_sections["## 视觉风格"].strip():
        style_block = existing_sections["## 视觉风格"]
    else:
        style_block = "## 视觉风格\n（请根据分析报告填写风格方向）"

    head = f"# {proj_name}\n" if proj_name else ""
    full = (
        f"{head}"
        f"{story_block}\n\n"
        f"{char_block}\n\n"
        f"{scene_block}\n\n"
        f"{prop_block}\n\n"
        f"{plot_block}\n\n"
        f"{style_block}\n"
    )
    return full, changes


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
    ap.add_argument("--section", choices=["characters", "scenes", "props", "story", "all"],
                    default="all", help="只提取指定部分（story=一句话故事/剧情段落/视觉风格）")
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
    sections = [args.section] if args.section != "all" else ["characters", "scenes", "props"]
    if args.section == "all":
        sections = ["characters", "scenes", "props", "story"]

    print(f"[2/4] LLM 提取资产定义（模型: {args.model}）")
    new_characters: list[dict] = []
    new_scenes: list[dict] = []
    new_props: list[dict] = []
    story_meta: dict = {}

    if "characters" in sections:
        new_characters = call_llm_for_extraction(novel_text, "characters")
        print(f"       → 本轮提取 {len(new_characters)} 个角色")
    if "scenes" in sections:
        new_scenes = call_llm_for_extraction(novel_text, "scenes")
        print(f"       → 本轮提取 {len(new_scenes)} 个场景")
    if "props" in sections:
        new_props = call_llm_for_extraction(novel_text, "props")
        print(f"       → 本轮提取 {len(new_props)} 个道具")
    if "story" in sections:
        story_meta = call_llm_for_story(novel_text, args.model)
        print(f"       → 故事元数据提取完成")

    # ---- 读缓存 + 合并去重 ----
    print(f"[3/4] 合并到缓存（去重 + 补提）")
    cache = load_cache(project_dir)
    print(f"      缓存当前: 角色 {len(cache['characters'])} / 场景 {len(cache['scenes'])} / 道具 {len(cache['props'])}")

    merge_log: list[str] = []

    if new_characters:
        cache["characters"], log = merge_assets_by_id("characters", cache["characters"], new_characters)
        merge_log.extend(["[characters]"] + log)
    if new_scenes:
        cache["scenes"], log = merge_assets_by_id("scenes", cache["scenes"], new_scenes)
        merge_log.extend(["[scenes]"] + log)
    if new_props:
        cache["props"], log = merge_assets_by_id("props", cache["props"], new_props)
        merge_log.extend(["[props]"] + log)

    for line in merge_log:
        print(f"   {line}")

    # ---- 写缓存 + 写 source.md ----
    cache_path = save_cache(project_dir, cache)
    print(f"      缓存已保存: {cache_path}")
    print(f"      合并后: 角色 {len(cache['characters'])} / 场景 {len(cache['scenes'])} / 道具 {len(cache['props'])}")

    print(f"[4/4] 同步生成 source.md")

    source_dir = project_dir / "source"
    source_path = source_dir / "source.md"
    existing = None
    if source_path.exists():
        existing = source_path.read_text(encoding="utf-8")

    char_body = assets_to_source_lines("characters", cache["characters"])
    scene_body = assets_to_source_lines("scenes", cache["scenes"])
    prop_body = assets_to_source_lines("props", cache["props"])

    content, changes = write_source_md(
        project_dir, proj_name, char_body, scene_body, prop_body, existing,
        story_meta=story_meta if story_meta else None
    )

    source_dir.mkdir(parents=True, exist_ok=True)
    source_path.write_text(content, encoding="utf-8")

    print(f"[4/4] 写入完成: {source_path}")
    print(f"\n变更清单 ({len(changes)} 项):")
    for c in changes:
        print(f"  {c}")

    # 适配 novel 目录复制（v4.0.9 治本：原文存档统一命名 source_novel.md，与 source.md 形成「提取的源/源小说」规范）
    novel_dest = source_dir / "source_novel.md"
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
