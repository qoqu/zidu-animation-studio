#!/usr/bin/env python3
"""
compile_storyboard.py — 逐镜故事板 / 六格故事板

v4.0.20: 新增 per-shot 逐镜模式（默认），与分镜脚本 1:1 对齐。
         旧版 6panel 模式保留兼容。

模式说明：
  per-shot（默认）: 从 episodes/第0X集.md 解析分镜脚本，每个镜头行 → 一个 panel。
                    适用于 v4.0.18+ LLM 驱动的分镜脚本流程。
                    故事板与分镜脚本 1:1 对齐，可作为 i2i reference image 库。
  6panel（旧版）:   从 source.md plot 段落生成 6 格压缩故事板。
                    适用于旧版 source.md 流程。

用法：
  # 逐镜模式（默认）— 指定集数
  python compile_storyboard.py <project_dir> --mode per-shot --episode 1
  python compile_storyboard.py <project_dir> --mode per-shot --episode 1 --storyboard-id SB01

  # 旧版 6 格模式
  python compile_storyboard.py <project_dir> --mode 6panel [--storyboard-id SB01] [--panels 6]
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json, rel_display, utc_now  # noqa: E402
from compile_common import (  # noqa: E402
    parse_source_md,
    load_prompt_template,
    fill_template,
    storyboard_prompt_path,
    detect_emotion_peaks,
    infer_shot_size,
    parse_shot_size_override,
    enforce_group_shot_constraint,
    extract_character_names,
    find_all_matches,
    make_shot_id,
    get_character_brief,
)


# ════════════════════════════════════════════════════════════════
# 分镜脚本解析（per-shot 模式专用）
# ════════════════════════════════════════════════════════════════

# 镜头标题行：### SH01_01（0-3s）[beat:opening_conflict]
RE_SHOT_HEADER = re.compile(
    r"^###\s+(SH\d+_\d+)\s*[（(]\s*(\d+)-(\d+)\s*s?\s*[)）]\s*(?:\[beat:([^\]]+)\])?\s*$"
)

# 镜头画面行：▲(特写) 描述...
RE_SHOT_VISUAL = re.compile(
    r"^▲\s*[（(]\s*([^)）]+)\s*[)）]\s*(.+)$"
)

# 台词行：角色名：台词内容
RE_DIALOGUE = re.compile(
    r"^([\u4e00-\u9fff]{2,4})\s*[:：]\s*(.+)$"
)

# 独白行：【独白】内容
RE_MONOLOGUE = re.compile(
    r"^【独白】\s*(.+)$"
)

# 场景标题行：### 场景1：萧珩洞府
RE_SCENE_HEADER = re.compile(
    r"^###\s+场景(\d+)\s*[:：]\s*(.+)$"
)

# 人物行：| 人物: 萧珩, 柳如烟
RE_SCENE_CHARS = re.compile(
    r"^\|\s*人物\s*[:：]\s*(.+)$"
)


def parse_episode_file(path: Path) -> dict:
    """
    解析 episodes/第0X集.md 分镜脚本。

    返回格式:
    {
        'title': str,           # 第1集：碎玉断情
        'episode_num': int,     # 1
        'core_conflict': str,   # 核心冲突描述
        'is_paid': bool,        # 付费集
        'scenes': [             # 场景列表
            {'num': 1, 'name': '萧珩洞府', 'characters': ['萧珩', '柳如烟', '沈墨寒']}
        ],
        'shots': [              # 镜头列表（1:1 对齐）
            {
                'shot_id': 'SH01_01',      # 镜头编号
                'scene_num': 1,            # 所属场景
                'start_sec': 0,            # 起始秒
                'end_sec': 3,              # 结束秒
                'beat': 'opening_conflict', # beat 标签（可选）
                'shot_size': '特写',        # 景别（从 ▲(xx) 提取）
                'action': '暗冷冰雪色调...', # 画面动作描述
                'dialogue': '...',          # 台词（可选）
                'dialogue_speaker': '沈墨寒', # 台词说话人（可选）
                'monologue': '...',         # 独白（可选）
                'raw_lines': [...],         # 原始行（调试用）
            }
        ],
    }
    """
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")

    result = {
        "title": "",
        "episode_num": 0,
        "core_conflict": "",
        "is_paid": False,
        "scenes": [],
        "shots": [],
    }

    # 解析标题（第一行 # xxx）
    for line in lines:
        line = line.strip()
        if line.startswith("# "):
            result["title"] = line[2:].strip()
            # 提取集数
            m = re.search(r"第(\d+)集", line)
            if m:
                result["episode_num"] = int(m.group(1))
            break

    # 解析 > 引用块（核心冲突 / 设计说明 / 付费集）
    for line in lines:
        line = line.strip()
        if line.startswith("> "):
            inner = line[2:].strip()
            if inner.startswith("核心冲突"):
                m = re.search(r"核心冲突\s*[:：]\s*(.+)", inner)
                if m:
                    result["core_conflict"] = m.group(1).strip()
            elif inner.startswith("付费集"):
                if "true" in inner.lower():
                    result["is_paid"] = True
        elif not line.startswith(">") and result.get("core_conflict"):
            break  # 引用块结束

    # 逐行解析场景和镜头
    current_scene_num = 0
    current_scene_name = ""
    current_scene_chars: list[str] = []
    current_shot: dict | None = None

    for line in lines:
        stripped = line.strip()

        # 场景标题
        m = RE_SCENE_HEADER.match(stripped)
        if m:
            # 先关闭上一个镜头
            if current_shot:
                result["shots"].append(current_shot)
                current_shot = None
            current_scene_num = int(m.group(1))
            current_scene_name = m.group(2).strip()
            current_scene_chars = []
            result["scenes"].append({
                "num": current_scene_num,
                "name": current_scene_name,
                "characters": [],
            })
            continue

        # 人物行
        m = RE_SCENE_CHARS.match(stripped)
        if m:
            raw_chars = m.group(1).strip()
            current_scene_chars = [c.strip() for c in raw_chars.split(",") if c.strip()]
            if result["scenes"]:
                result["scenes"][-1]["characters"] = current_scene_chars
            continue

        # 镜头标题行
        m = RE_SHOT_HEADER.match(stripped)
        if m:
            # 关闭上一个镜头
            if current_shot:
                result["shots"].append(current_shot)

            shot_id = m.group(1)
            start_sec = int(m.group(2))
            end_sec = int(m.group(3))
            beat = m.group(4) or ""

            # 从 shot_id 推断场景号（SH01_03 → 场景1）
            scene_from_id = int(shot_id.split("_")[0].replace("SH", ""))

            current_shot = {
                "shot_id": shot_id,
                "scene_num": current_scene_num or scene_from_id,
                "start_sec": start_sec,
                "end_sec": end_sec,
                "beat": beat,
                "shot_size": "",
                "action": "",
                "dialogue": "",
                "dialogue_speaker": "",
                "monologue": "",
                "raw_lines": [],
            }
            continue

        # 镜头画面行 ▲(景别) 描述
        if current_shot is not None:
            m = RE_SHOT_VISUAL.match(stripped)
            if m:
                current_shot["shot_size"] = m.group(1).strip()
                current_shot["action"] = m.group(2).strip()
                current_shot["raw_lines"].append(stripped)
                continue

            # 台词行
            m = RE_DIALOGUE.match(stripped)
            if m and not stripped.startswith("▲"):
                current_shot["dialogue_speaker"] = m.group(1).strip()
                current_shot["dialogue"] = m.group(2).strip()
                current_shot["raw_lines"].append(stripped)
                continue

            # 独白行
            m = RE_MONOLOGUE.match(stripped)
            if m:
                current_shot["monologue"] = m.group(1).strip()
                current_shot["raw_lines"].append(stripped)
                continue

    # 关闭最后一个镜头
    if current_shot:
        result["shots"].append(current_shot)

    return result


# ════════════════════════════════════════════════════════════════
# 逐镜故事板：从解析后的分镜脚本构造 panels
# ════════════════════════════════════════════════════════════════

def build_per_shot_panels(
    episode: dict,
    source_parsed: dict,
    manifest: dict,
    project: Path,
    studio_root: Path | None = None,
) -> list[dict]:
    """
    从分镜脚本构造逐镜 panels（1:1 对齐）。
    每个镜头 → 一个 panel。
    """
    panels: list[dict] = []
    last_char_ids: list[str] = []

    # 构建 name → asset_id 映射
    char_name_to_id = {
        a["name"]: a["asset_id"]
        for a in manifest.get("assets", [])
        if a.get("type") == "character"
    }
    scene_name_to_id = {
        a["name"]: a["asset_id"]
        for a in manifest.get("assets", [])
        if a.get("type") == "scene"
    }

    # 所有角色名和场景名（用于匹配）
    all_char_names = list(char_name_to_id.keys())
    all_scene_names = list(scene_name_to_id.keys())

    for i, shot in enumerate(episode["shots"], 1):
        action_text = shot["action"]
        full_text = action_text
        if shot["dialogue"]:
            full_text += f" {shot['dialogue_speaker']}：{shot['dialogue']}"
        if shot["monologue"]:
            full_text += f" 【独白】{shot['monologue']}"

        # 推断角色：从 action + dialogue 中找名字
        char_hits = find_all_matches(full_text, all_char_names)
        char_ids = [char_name_to_id[n] for n in char_hits if n in char_name_to_id]

        # 无人物镜：继承上一镜
        if not char_ids and last_char_ids:
            char_ids = list(last_char_ids)

        # 推断场景：从 episode scenes 结构 + 文本匹配
        scene_id = ""
        scene_num = shot.get("scene_num", 0)
        # 先按场景号找 episode 里的场景名
        ep_scene = next(
            (s for s in episode["scenes"] if s["num"] == scene_num),
            None,
        )
        if ep_scene:
            ep_scene_name = ep_scene["name"]
            # 精确匹配
            if ep_scene_name in scene_name_to_id:
                scene_id = scene_name_to_id[ep_scene_name]
            else:
                # 模糊匹配：场景名是 manifest 场景名的子串，或反过来
                for sn, sid in scene_name_to_id.items():
                    if ep_scene_name in sn or sn in ep_scene_name:
                        scene_id = sid
                        break
                if not scene_id:
                    # fallback: 从镜头文本匹配场景名
                    for sn in all_scene_names:
                        if sn in full_text:
                            scene_id = scene_name_to_id.get(sn, "")
                            break

        # 景别：直接用分镜脚本里的，做归一化
        shot_size_raw = shot.get("shot_size", "")
        shot_size, source_type = infer_shot_size(full_text, _normalize_cn_shot_size(shot_size_raw))

        # 群像镜约束
        char_count = len(char_hits)
        shot_size, was_constrained = enforce_group_shot_constraint(shot_size, source_type, char_count)

        # 参考资产
        reference_assets = sorted(set(char_ids + ([scene_id] if scene_id else [])))

        # 构造完整 action 描述（含台词/独白）
        action_desc = action_text
        if shot["dialogue"]:
            action_desc += f"\n  {shot['dialogue_speaker']}：{shot['dialogue']}"
        if shot["monologue"]:
            action_desc += f"\n  【独白】{shot['monologue']}"

        panel = {
            "panel_id": f"P{i:02d}",
            "shot_id": shot["shot_id"],
            "scene": scene_id,
            "scene_name": ep_scene["name"] if ep_scene else "",
            "characters": char_ids,
            "action": action_desc.strip(),
            "camera": shot_size,
            "camera_raw": shot_size_raw,
            "camera_source": source_type,
            "camera_constrained": was_constrained,
            "beat": shot.get("beat", ""),
            "start_sec": shot.get("start_sec", 0),
            "end_sec": shot.get("end_sec", 0),
            "duration_sec": shot.get("end_sec", 0) - shot.get("start_sec", 0),
            "dialogue": shot.get("dialogue", ""),
            "dialogue_speaker": shot.get("dialogue_speaker", ""),
            "monologue": shot.get("monologue", ""),
            "reference_assets": reference_assets,
            "status": "draft",
        }
        panels.append(panel)

        if char_ids:
            last_char_ids = char_ids

    return panels


def _normalize_cn_shot_size(cn: str) -> str | None:
    """将中文景别归一化为英文代码（用于 infer_shot_size 的 override 参数）"""
    mapping = {
        "大远景": "EWS", "极远景": "EWS", "航拍": "EWS",
        "远景": "WS", "全景": "WS", "广角": "WS",
        "中景": "MS", "半身": "MS",
        "近景": "MCU", "中近景": "MCU",
        "特写": "CU",
        "大特写": "ECU", "微距": "ECU",
    }
    cn = cn.strip()
    return mapping.get(cn)


# ════════════════════════════════════════════════════════════════
# 逐镜故事板 prompt 文本生成
# ════════════════════════════════════════════════════════════════

def build_per_shot_prompt_text(
    episode: dict,
    panels_data: list[dict],
    manifest: dict,
    project_style: str,
    project: Path,
    studio_root: Path | None = None,
) -> str:
    """构造逐镜故事板 prompt 文本（每镜一段）"""

    # 找 approved 角色
    approved_chars = [
        a for a in manifest.get("assets", [])
        if a.get("type") == "character" and a.get("status") in ("approved", "needs_user_review")
    ]
    approved_scenes = [
        a for a in manifest.get("assets", [])
        if a.get("type") == "scene" and a.get("status") in ("approved", "needs_user_review")
    ]

    # 角色描述
    char_lines = []
    for a in approved_chars:
        brief = get_character_brief(
            a["asset_id"], project, manifest, studio_root=studio_root
        )
        brief_suffix = f"({brief})" if brief else ""
        char_lines.append(f"- {a['asset_id']} {a['name']}{brief_suffix}")

    # 场景描述
    scene_lines = []
    for a in approved_scenes:
        scene_lines.append(f"- {a['asset_id']} {a['name']}")

    # 逐镜描述
    shot_descs = []
    for p in panels_data:
        chars = ", ".join(p["characters"]) or "（无角色）"
        scene = p["scene"] or "（无场景）"
        beat_tag = f" [beat:{p['beat']}]" if p["beat"] else ""
        dialogue_line = ""
        if p["dialogue"]:
            dialogue_line = f"\n  台词：{p['dialogue_speaker']}：{p['dialogue']}"
        monologue_line = ""
        if p["monologue"]:
            monologue_line = f"\n  独白：{p['monologue']}"

        shot_descs.append(
            f"Panel {p['panel_id']}（{p['shot_id']}，{p['start_sec']}-{p['end_sec']}s，{p['camera']}）{beat_tag}\n"
            f"  画面：{p['action']}\n"
            f"  角色：{chars} | 场景：{scene} | 引用：{', '.join(p['reference_assets']) or '（无）'}"
            f"{dialogue_line}{monologue_line}"
        )

    # 拼装最终文本
    char_block = "\n".join(char_lines) if char_lines else "（无）"
    scene_block = "\n".join(scene_lines) if scene_lines else "（无）"
    header = f"""# 逐镜故事板 — {episode['title']}

> 核心冲突：{episode['core_conflict']}
> 镜头数：{len(panels_data)}
> 模式：per-shot（逐镜 1:1 对齐）

## 可用角色资产
{char_block}

## 可用场景资产
{scene_block}

## 逐镜描述
"""
    body = "\n\n".join(shot_descs)

    footer = f"""

## 质量要求
high resolution, sharp details, clean layout, large readable panels, clear cinematic frames, professional storyboard, visual-readable storyboard, anchor-enhanced layout, explicit action moments, visible motion cues, per-shot storyboard grid, {len(panels_data)} panels in grid layout.

## 禁止
禁止加入剧本和资产表中没有的角色、道具、文字、徽章、武器或超自然元素。不要重新设计角色，不要重新设计场景，不要生成成片字幕，不要水印，不要 logo。
"""
    return header + body + footer


# ════════════════════════════════════════════════════════════════
# 旧版 6 格分镜切分（6panel 模式，保留兼容）
# ════════════════════════════════════════════════════════════════

def distribute_to_six_panels(shots: list[str], peaks: set[int] | None = None) -> list[list[int]]:
    """把 shots 分配到 6 个 panels（旧版逻辑，保留兼容）"""
    n = len(shots)
    if n == 0:
        return []
    if n == 6:
        return [[i] for i in range(6)]

    if n < 6:
        base = 6 // n
        extras = 6 - n * base
        result = []
        for i in range(n):
            panels_for_shot = base + (1 if i >= n - extras else 0)
            for _ in range(panels_for_shot):
                result.append([i])
        return result

    return _merge_to_six_panels(shots, peaks or set())


def _merge_to_six_panels(shots: list[str], peaks: set[int]) -> list[list[int]]:
    """合并相邻 shots 直到剩 6 panels，保留 emotion peaks"""
    n = len(shots)
    panels: list[list[int]] = [[i] for i in range(n)]

    while len(panels) > 6:
        best_i = 0
        best_score = float("inf")
        for i in range(len(panels) - 1):
            pair_len = len(panels[i]) + len(panels[i + 1])
            contains_peak = any(
                s in peaks for s in (panels[i] + panels[i + 1])
            )
            score = pair_len + (100 if contains_peak else 0)
            if score < best_score:
                best_score = score
                best_i = i
        panels[best_i] = panels[best_i] + panels[best_i + 1]
        del panels[best_i + 1]

    return panels


def build_panel_content(
    panel_num: int,
    shot_indices: list[int],
    shots: list[str],
    source_parsed: dict,
    manifest: dict,
    inherited_char_ids: list[str] | None = None,
) -> dict:
    """构造单个 panel 的内容（旧版 6panel 模式用）"""
    panel_shots_text = [shots[i] for i in shot_indices]
    panel_action_text = " ".join(panel_shots_text)

    char_names = extract_character_names(source_parsed)
    char_assets_in_panel = find_all_matches(panel_action_text, char_names)
    char_ids = _names_to_asset_ids(char_names, char_assets_in_panel, manifest, "character")

    if not char_ids and inherited_char_ids:
        char_ids = list(inherited_char_ids)

    scene_names = [s["name"] for s in source_parsed.get("scenes", [])]
    scene_name_in_panel = next(
        (n for n in scene_names if n in panel_action_text),
        scene_names[0] if scene_names else "",
    )
    scene_id = _names_to_asset_ids(
        [s["name"] for s in source_parsed.get("scenes", [])],
        [scene_name_in_panel] if scene_name_in_panel else [],
        manifest, "scene",
    )

    cleaned_text, override = parse_shot_size_override(panel_action_text)
    shot_size, source_type = infer_shot_size(panel_action_text, override)

    char_count = len(char_assets_in_panel)
    shot_size, was_constrained = enforce_group_shot_constraint(
        shot_size, source_type, char_count,
    )

    reference_assets = sorted(set(char_ids + scene_id))
    shot_ids = [
        make_shot_id(panel_num, idx + 1) for idx in range(len(shot_indices))
    ]

    return {
        "panel_id": f"P{panel_num:02d}",
        "scene": scene_id[0] if scene_id else "",
        "characters": char_ids,
        "action": panel_action_text.strip(),
        "camera": shot_size,
        "camera_source": source_type,
        "camera_constrained": was_constrained,
        "reference_assets": reference_assets,
        "shot_ids": shot_ids,
        "status": "draft",
    }


def _names_to_asset_ids(
    all_names: list[str],
    matched_names: list[str],
    manifest: dict,
    asset_type: str,
) -> list[str]:
    """从中文名反查 asset_id"""
    name_to_id: dict[str, str] = {}
    for asset in manifest.get("assets", []):
        if asset.get("type") == asset_type:
            name_to_id[asset["name"]] = asset["asset_id"]
    return [name_to_id[n] for n in matched_names if n in name_to_id]


def build_storyboard_prompt_text(
    source_parsed: dict,
    panels_data: list[dict],
    manifest: dict,
    project_style: str,
    project: Path | None = None,
    studio_root: Path | None = None,
) -> str:
    """构造 storyboard_6panel.md 提示词文本（旧版 6panel 模式用）"""
    approved_chars = [
        a for a in manifest.get("assets", [])
        if a.get("type") == "character" and a.get("status") == "approved"
    ]
    approved_scenes = [
        a for a in manifest.get("assets", [])
        if a.get("type") == "scene" and a.get("status") == "approved"
    ]

    char_lines = []
    for a in approved_chars:
        info = next(
            (c for c in source_parsed["characters"] if c["asset_id"] == a["asset_id"]),
            None,
        )
        desc = info["description"] if info else a["name"]
        brief = get_character_brief(a["asset_id"], project or Path("."), manifest, studio_root=studio_root)
        brief_suffix = f"({brief})" if brief else ""
        char_lines.append(f"- {a['asset_id']} {a['name']}{brief_suffix}：{desc}")

    scene_lines = []
    for a in approved_scenes:
        info = next(
            (s for s in source_parsed["scenes"] if s["asset_id"] == a["asset_id"]),
            None,
        )
        desc = info["description"] if info else a["name"]
        scene_lines.append(f"- {a['asset_id']} {a['name']}：{desc}")

    panel_descs = []
    for i, p in enumerate(panels_data, 1):
        chars = ", ".join(p["characters"]) or "（无角色）"
        ref_assets = ", ".join(p["reference_assets"]) or "（无引用）"
        panel_descs.append(
            f"Panel {i}（{p['panel_id']}，{p['camera']}）：{p['action']}\n"
            f"  角色：{chars} | 场景：{p['scene']} | 引用：{ref_assets}"
        )

    source_excerpt = "\n".join(f"{i+1}. {s}" for i, s in enumerate(source_parsed.get("plot", [])))

    template = load_prompt_template("storyboard_6panel.md")
    return fill_template(
        template,
        source_excerpt=source_excerpt,
        approved_character_assets="\n".join(char_lines) or "（无 approved 角色）",
        approved_scene_assets="\n".join(scene_lines) or "（无 approved 场景）",
        panel_01=panel_descs[0] if len(panel_descs) > 0 else "",
        panel_02=panel_descs[1] if len(panel_descs) > 1 else "",
        panel_03=panel_descs[2] if len(panel_descs) > 2 else "",
        panel_04=panel_descs[3] if len(panel_descs) > 3 else "",
        panel_05=panel_descs[4] if len(panel_descs) > 4 else "",
        panel_06=panel_descs[5] if len(panel_descs) > 5 else "",
    )


# ════════════════════════════════════════════════════════════════
# 更新 manifest
# ════════════════════════════════════════════════════════════════

def update_manifest_with_storyboard(
    manifest: dict,
    sb_id: str,
    json_file_rel: str,
    prompt_file_rel: str,
) -> None:
    """在 asset_manifest.json 中登记故事板版本"""
    for asset in manifest.get("assets", []):
        if asset["asset_id"] == sb_id:
            versions = asset.setdefault("versions", [])
            has_json = any(
                v.get("file", "").endswith(".json") for v in versions
            )
            if not has_json:
                versions.append({
                    "version_id": f"v{len(versions) + 1:03d}",
                    "file": json_file_rel,
                    "type": "image",
                    "status": "draft",
                    "created_at": utc_now(),
                    "notes": "Structured storyboard data (auto-generated).",
                })
            has_prompt = any(
                v.get("type") == "prompt" for v in versions
            )
            if not has_prompt:
                versions.append({
                    "version_id": f"v{len(versions) + 1:03d}",
                    "file": prompt_file_rel,
                    "type": "prompt",
                    "status": "needs_user_review",
                    "created_at": utc_now(),
                    "notes": "Generated by compile_storyboard.py",
                })
            else:
                versions.append({
                    "version_id": f"v{len(versions) + 1:03d}",
                    "file": prompt_file_rel,
                    "type": "prompt",
                    "status": "needs_user_review",
                    "created_at": utc_now(),
                    "notes": "Regenerated by compile_storyboard.py",
                })
            if asset.get("status") == "draft":
                asset["status"] = "needs_user_review"
            return


# ════════════════════════════════════════════════════════════════
# 主函数
# ════════════════════════════════════════════════════════════════

def main() -> int:
    parser = argparse.ArgumentParser(
        description="逐镜故事板 / 六格故事板生成器"
    )
    parser.add_argument("project", help="项目目录路径")
    parser.add_argument(
        "--mode", choices=["per-shot", "6panel"], default="per-shot",
        help="故事板模式：per-shot=逐镜1:1（默认）, 6panel=旧版6格压缩"
    )
    parser.add_argument("--episode", type=int, help="集数（per-shot 模式必填，如 --episode 1）")
    parser.add_argument("--storyboard-id", default="SB01", help="故事板 ID（默认 SB01）")
    parser.add_argument("--panels", type=int, default=6, help="panel 数量（6panel 模式用）")
    parser.add_argument("--out-dir", help="结构化输出目录（默认 assets/storyboard/）")
    parser.add_argument("--prompt-out-dir", help="提示词输出目录（默认 prompts/formal_prompts/）")
    parser.add_argument("--update-manifest", action="store_true", help="更新 asset_manifest.json")
    args = parser.parse_args()

    project = Path(args.project).resolve()
    if not project.exists():
        print(f"FAIL 项目目录不存在：{project}")
        return 1

    manifest_path = project / "ctl" / "asset_manifest.json"
    if not manifest_path.exists():
        print(f"FAIL asset_manifest.json 不存在，请先运行 compile_asset_manifest.py")
        return 1
    manifest = read_json(manifest_path)

    spec = read_json(project / "ctl" / "project_spec.json")
    project_style = spec.get("style", {}).get("visual", "")

    # ── per-shot 逐镜模式 ──
    if args.mode == "per-shot":
        if not args.episode:
            print("FAIL per-shot 模式需要 --episode 参数（如 --episode 1）")
            return 1

        # 查找分镜脚本文件
        ep_patterns = [
            f"第{args.episode:02d}集.md",
            f"第{args.episode}集.md",
        ]
        ep_file = None
        for pattern in ep_patterns:
            candidate = project / "episodes" / pattern
            if candidate.exists():
                ep_file = candidate
                break

        if not ep_file:
            print(f"FAIL 分镜脚本不存在：尝试过 {[p for p in ep_patterns]}")
            return 1

        print(f"INFO 模式：per-shot 逐镜")
        print(f"INFO 分镜脚本：{rel_display(ep_file)}")

        # 解析分镜脚本
        episode = parse_episode_file(ep_file)
        print(f"INFO 集数：{episode['episode_num']}")
        print(f"INFO 标题：{episode['title']}")
        print(f"INFO 场景数：{len(episode['scenes'])}")
        print(f"INFO 镜头数：{len(episode['shots'])}")

        # 解析 source.md（用于角色/场景资产匹配）
        source = project / "source" / "source.md"
        source_parsed = parse_source_md(source) if source.exists() else {
            "characters": [], "scenes": [], "plot": []
        }

        # 构造逐镜 panels
        panels_data = build_per_shot_panels(
            episode, source_parsed, manifest,
            project=project, studio_root=Path.cwd(),
        )

        # 打印概要
        for p in panels_data:
            chars_str = ", ".join(p["characters"]) or "（无）"
            beat_str = f" [{p['beat']}]" if p["beat"] else ""
            print(
                f"  {p['panel_id']} ({p['shot_id']}, {p['start_sec']}-{p['end_sec']}s, {p['camera']}){beat_str} "
                f"| 角色={chars_str} | 场景={p['scene'] or '（无）'}"
            )

        # 输出结构化故事板 JSON
        out_dir = Path(args.out_dir) if args.out_dir else project / "assets" / "storyboard"
        out_dir.mkdir(parents=True, exist_ok=True)
        sb_json_path = out_dir / f"{args.storyboard_id}.json"

        storyboard = {
            "schema_version": "2.0.0",
            "mode": "per-shot",
            "storyboard_id": args.storyboard_id,
            "episode_num": episode["episode_num"],
            "title": episode["title"],
            "core_conflict": episode["core_conflict"],
            "source_file": rel_display(ep_file),
            "scene_count": len(episode["scenes"]),
            "shot_count": len(episode["shots"]),
            "panel_count": len(panels_data),
            "scenes": episode["scenes"],
            "panels": panels_data,
            "generated_at": utc_now(),
        }
        write_json(sb_json_path, storyboard)
        print(f"OK 故事板 JSON → {rel_display(sb_json_path)}")

        # 输出逐镜故事板 prompt 文本
        prompt_out_dir = (
            Path(args.prompt_out_dir) if args.prompt_out_dir
            else project / "prompts" / "formal_prompts"
        )
        prompt_out_dir.mkdir(parents=True, exist_ok=True)
        sb_prompt_path = prompt_out_dir / f"{args.storyboard_id}_pershot.md"
        prompt_text = build_per_shot_prompt_text(
            episode, panels_data, manifest, project_style,
            project=project, studio_root=Path.cwd(),
        )
        sb_prompt_path.write_text(prompt_text, encoding="utf-8")
        print(f"OK 故事板 prompt → {rel_display(sb_prompt_path)}")

        # 更新 manifest
        if args.update_manifest:
            update_manifest_with_storyboard(
                manifest, args.storyboard_id,
                rel_display(sb_json_path),
                rel_display(sb_prompt_path),
            )
            write_json(manifest_path, manifest)
            print(f"OK 更新 {rel_display(manifest_path)}")

        print(f"完成：per-shot 模式，{len(panels_data)} 个 panels（1:1 对齐 {len(episode['shots'])} 个镜头）")
        return 0

    # ── 旧版 6panel 模式 ──
    source = project / "source" / "source.md"
    if not source.exists():
        print(f"FAIL 源文件不存在：{source}")
        return 1

    source_parsed = parse_source_md(source)
    shots = source_parsed.get("plot", [])
    if not shots:
        print("FAIL 剧情段落为空，无法生成故事板")
        return 1

    peaks = detect_emotion_peaks(shots)
    print(f"INFO 模式：6panel（旧版）")
    print(f"INFO 剧情段落数：{len(shots)}，情绪峰值：{sorted(peaks) or '无'}")

    if args.panels == 6:
        distribution = distribute_to_six_panels(shots, peaks)
    else:
        from compile_common import distribute_panels
        distribution = distribute_panels(shots, peaks)[:args.panels]
    print(f"INFO 分配到 {len(distribution)} 个 panels")

    panels_data: list[dict] = []
    last_char_ids: list[str] = []
    for i, shot_indices in enumerate(distribution, 1):
        panel = build_panel_content(
            i, shot_indices, shots, source_parsed, manifest,
            inherited_char_ids=last_char_ids,
        )
        panels_data.append(panel)
        if panel.get("characters"):
            last_char_ids = panel["characters"]
        chars_str = ", ".join(panel["characters"]) or "（无）"
        print(
            f"  P{i:02d}: {panel['camera']:3s} | 角色={chars_str:20s} "
            f"| 镜头={len(shot_indices)} | 引用={','.join(panel['reference_assets'])}"
        )

    out_dir = Path(args.out_dir) if args.out_dir else project / "assets" / "storyboard"
    out_dir.mkdir(parents=True, exist_ok=True)
    sb_json_path = out_dir / f"{args.storyboard_id}.json"

    storyboard = {
        "schema_version": "1.0.0",
        "mode": "6panel",
        "storyboard_id": args.storyboard_id,
        "source_file": rel_display(source),
        "plot_count": len(shots),
        "panel_count": len(panels_data),
        "emotion_peaks": sorted(peaks),
        "distribution_strategy": "B+emotion" if peaks else "B",
        "panels": panels_data,
        "generated_at": utc_now(),
    }
    write_json(sb_json_path, storyboard)
    print(f"OK 故事板 JSON → {rel_display(sb_json_path)}")

    prompt_out_dir = (
        Path(args.prompt_out_dir) if args.prompt_out_dir
        else project / "prompts" / "formal_prompts"
    )
    prompt_out_dir.mkdir(parents=True, exist_ok=True)
    sb_prompt_path = prompt_out_dir / f"{args.storyboard_id}_6panel.md"
    prompt_text = build_storyboard_prompt_text(
        source_parsed, panels_data, manifest, project_style,
        project=project, studio_root=Path.cwd(),
    )
    sb_prompt_path.write_text(prompt_text, encoding="utf-8")
    print(f"OK 故事板 prompt → {rel_display(sb_prompt_path)}")

    if args.update_manifest:
        update_manifest_with_storyboard(
            manifest, args.storyboard_id,
            rel_display(sb_json_path),
            rel_display(sb_prompt_path),
        )
        write_json(manifest_path, manifest)
        print(f"OK 更新 {rel_display(manifest_path)}")

    print(f"完成：6panel 模式，{len(panels_data)} 个 panels")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
