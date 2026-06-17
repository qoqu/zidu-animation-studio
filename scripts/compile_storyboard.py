#!/usr/bin/env python3
"""
compile_storyboard.py — 从 source.md + asset_manifest 生成六格故事板

对应 Stage 5+6：
  - Stage 5: 编译故事板提示词文本（formal_prompts/SB01_6panel.md）
  - Stage 6: 输出结构化故事板（assets/storyboard/SB01.json），供后续 Stage 7 引用

逻辑（决策 2-B+）：
  - 默认 6 panels（漫剧工业惯例）
  - N 个 plot points 映射到 6 panels：
    * N = 6: 1-1
    * N < 6: 按比例分配，climax 优先
    * N > 6: 合并相邻，保留情绪峰值

用法：
  python compile_storyboard.py <project_dir> [--storyboard-id SB01] [--panels 6]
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
# 6 格分镜切分（决策 2：6 板固定 + 情绪权重）
# ════════════════════════════════════════════════════════════════

def distribute_to_six_panels(shots: list[str], peaks: set[int] | None = None) -> list[list[int]]:
    """
    把 shots 分配到 6 个 panels。
    返回 panel → [shot indices] 的映射。

    规则：
      - N = 6: 1-1
      - N < 6: 按比例分配，最后几个 shots 获得更多 panels
      - N > 6: 合并相邻，优先保留 emotion peaks
    """
    n = len(shots)
    if n == 0:
        return []
    if n == 6:
        return [[i] for i in range(6)]

    if n < 6:
        # 按比例分配，climax（最后几个）拿更多
        base = 6 // n
        extras = 6 - n * base
        # 末尾 'extras' 个 shots 多分 1 个 panel
        result = []
        for i in range(n):
            panels_for_shot = base + (1 if i >= n - extras else 0)
            for _ in range(panels_for_shot):
                result.append([i])
        return result

    # n > 6: 合并相邻到 6，保留 emotion peaks
    return _merge_to_six_panels(shots, peaks or set())


def _merge_to_six_panels(shots: list[str], peaks: set[int]) -> list[list[int]]:
    """合并相邻 shots 直到剩 6 panels，保留 emotion peaks"""
    n = len(shots)
    panels: list[list[int]] = [[i] for i in range(n)]

    while len(panels) > 6:
        # 选最佳合并对：合并代价最小
        best_i = 0
        best_score = float("inf")
        for i in range(len(panels) - 1):
            pair_len = len(panels[i]) + len(panels[i + 1])
            # 含 emotion peak 的 shots 不优先合并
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


# ════════════════════════════════════════════════════════════════
# 故事板内容构造
# ════════════════════════════════════════════════════════════════

def build_panel_content(
    panel_num: int,
    shot_indices: list[int],
    shots: list[str],
    source_parsed: dict,
    manifest: dict,
    inherited_char_ids: list[str] | None = None,
) -> dict:
    """
    构造单个 panel 的内容。
    返回 schema 要求的 panel 对象。

    inherited_char_ids: 上一 panel 的角色（用于无人物镜如"木盒打开"的继承）
    """
    # 合并本 panel 包含的所有 shots 文本
    panel_shots_text = [shots[i] for i in shot_indices]
    panel_action_text = " ".join(panel_shots_text)

    # 推断本 panel 出现的角色（从 panel action 文本找名字）
    char_names = extract_character_names(source_parsed)
    char_assets_in_panel = find_all_matches(panel_action_text, char_names)
    char_ids = _names_to_asset_ids(char_names, char_assets_in_panel, manifest, "character")

    # 无人物镜：从上一 panel 继承（决策 2 增强）
    if not char_ids and inherited_char_ids:
        char_ids = list(inherited_char_ids)

    # 推断本 panel 的场景（取第一个出现的）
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

    # 推断景别（决策 1：关键词 + 字数兜底 + override）
    cleaned_text, override = parse_shot_size_override(panel_action_text)
    shot_size, source_type = infer_shot_size(panel_action_text, override)

    # 群像镜约束
    char_count = len(char_assets_in_panel)
    shot_size, was_constrained = enforce_group_shot_constraint(
        shot_size, source_type, char_count,
    )

    # 参考资产：所有相关角色 + 场景
    reference_assets = sorted(set(char_ids + scene_id))

    # shot_id 列表（本 panel 内的每个 shot 一个 ID）
    shot_ids = [
        make_shot_id(panel_num, idx + 1) for idx in range(len(shot_indices))
    ]

    return {
        "panel_id": f"P{panel_num:02d}",
        "scene": scene_id[0] if scene_id else "",
        "characters": char_ids,
        "action": panel_action_text.strip(),
        "camera": shot_size,
        "camera_source": source_type,  # override/keyword/fallback/default
        "camera_constrained": was_constrained,  # 是否被群像约束强制调整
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


# ════════════════════════════════════════════════════════════════
# 故事板 Prompt 文本生成
# ════════════════════════════════════════════════════════════════

def build_storyboard_prompt_text(
    source_parsed: dict,
    panels_data: list[dict],
    manifest: dict,
    project_style: str,
    project: Path | None = None,
    studio_root: Path | None = None,
) -> str:
    """构造 storyboard_6panel.md 提示词文本"""
    sb_id = "SB01"
    # 找 approved 角色
    approved_chars = [
        a for a in manifest.get("assets", [])
        if a.get("type") == "character" and a.get("status") == "approved"
    ]
    approved_scenes = [
        a for a in manifest.get("assets", [])
        if a.get("type") == "scene" and a.get("status") == "approved"
    ]

    # 格式化为文本
    char_lines = []
    for a in approved_chars:
        # 从 source 里找描述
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

    # 6 个 panel 描述
    panel_descs = []
    for i, p in enumerate(panels_data, 1):
        chars = ", ".join(p["characters"]) or "（无角色）"
        ref_assets = ", ".join(p["reference_assets"]) or "（无引用）"
        panel_descs.append(
            f"Panel {i}（{p['panel_id']}，{p['camera']}）：{p['action']}\n"
            f"  角色：{chars} | 场景：{p['scene']} | 引用：{ref_assets}"
        )

    # 关键变量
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
            # 先看是否有结构化记录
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
            # 提示词文本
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
                # 升级为 v00X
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
        description="从 source.md + asset_manifest 生成六格故事板"
    )
    parser.add_argument("project", help="项目目录路径")
    parser.add_argument("--storyboard-id", default="SB01", help="故事板 ID（默认 SB01）")
    parser.add_argument("--panels", type=int, default=6, help="panel 数量（默认 6）")
    parser.add_argument("--out-dir", help="结构化输出目录（默认 assets/storyboard/）")
    parser.add_argument("--prompt-out-dir", help="提示词输出目录（默认 prompts/formal_prompts/）")
    parser.add_argument("--update-manifest", action="store_true", help="更新 asset_manifest.json")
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

    source_parsed = parse_source_md(source)
    shots = source_parsed.get("plot", [])
    if not shots:
        print("FAIL 剧情段落为空，无法生成故事板")
        return 1

    # 1. 检测情绪峰值
    peaks = detect_emotion_peaks(shots)
    print(f"INFO 剧情段落数：{len(shots)}，情绪峰值：{sorted(peaks) or '无'}")

    # 2. 分配 panels
    if args.panels == 6:
        distribution = distribute_to_six_panels(shots, peaks)
    else:
        from compile_common import distribute_panels
        distribution = distribute_panels(shots, peaks)[:args.panels]
    print(f"INFO 分配到 {len(distribution)} 个 panels")

    # 3. 构造每个 panel 的内容
    panels_data: list[dict] = []
    last_char_ids: list[str] = []
    for i, shot_indices in enumerate(distribution, 1):
        panel = build_panel_content(
            i, shot_indices, shots, source_parsed, manifest,
            inherited_char_ids=last_char_ids,
        )
        panels_data.append(panel)
        # 记录本 panel 的 char_ids 供下一个 panel 继承
        if panel.get("characters"):
            last_char_ids = panel["characters"]
        chars_str = ", ".join(panel["characters"]) or "（无）"
        print(
            f"  P{i:02d}: {panel['camera']:3s} | 角色={chars_str:20s} "
            f"| 镜头={len(shot_indices)} | 引用={','.join(panel['reference_assets'])}"
        )

    # 4. 输出结构化故事板
    out_dir = Path(args.out_dir) if args.out_dir else project / "assets" / "storyboard"
    out_dir.mkdir(parents=True, exist_ok=True)
    sb_json_path = out_dir / f"{args.storyboard_id}.json"

    storyboard = {
        "schema_version": "1.0.0",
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

    # 5. 输出故事板提示词文本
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

    # 6. 更新 manifest
    if args.update_manifest:
        update_manifest_with_storyboard(
            manifest, args.storyboard_id,
            rel_display(sb_json_path),
            rel_display(sb_prompt_path),
        )
        write_json(manifest_path, manifest)
        print(f"OK 更新 {rel_display(manifest_path)}")

    print(f"完成：生成 {len(panels_data)} 个 panels，{sum(len(p['shot_ids']) for p in panels_data)} 个 shot IDs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
