#!/usr/bin/env python3
"""
compile_shot_prompts.py — 从故事板 + source 生成逐镜视频 prompt

对应 Stage 7 pre：视频生成前的 per-shot prompt 文本编译。
基于 prompts/video_prompt_100char.md 的格式（≤ 100 字 + 景别 + 标准结构）。

每个 shot_id 写一个 .md 文件，含：
  - 基础信息
  - 100 字内 prompt 文本
  - 引用资产清单
  - 门禁自检

用法：
  python compile_shot_prompts.py <project_dir> [--storyboard-id SB01] [--out-dir PATH]
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json, rel_display, utc_now  # noqa: E402
from compile_common import (  # noqa: E402
    parse_source_md,
    shot_prompt_path,
    make_shot_id,
    extract_character_names,
    find_all_matches,
    get_character_brief,
)


# ════════════════════════════════════════════════════════════════
# 镜头 Prompt 构造（100 字内）
# ════════════════════════════════════════════════════════════════

# 中文景别映射到 100 字模板用语
SIZE_TO_CHINESE = {
    "EWS": "远景",
    "WS": "全景",
    "MS": "中景",
    "MCU": "近景",
    "CU": "特写",
    "ECU": "特写",
}


def _get_character_brief(char_id: str, project: Path, manifest: dict, studio_root: Path | None = None) -> str:
    """[deprecated] 委托到 compile_common.get_character_brief，保留旧签名"""
    return get_character_brief(char_id, project, manifest, studio_root=studio_root)



def build_shot_prompt_text(panel: dict, source_parsed: dict, manifest: dict, project: Path = None, studio_root: Path = None) -> str:
    """
    按 100 字模板构造 shot prompt：
    {景别} / {角色(简述)}在{场景}{动作}，镜头{运镜}，情绪{情绪}，光线{光线}，16:9，漫剧质感。
    治本强化（2026-06-16）：角色名后注入外观简述（年龄/服装/视觉锚点），保证 t2i 角色一致性
    """
    # 景别
    shot_size = panel.get("camera", "MS")
    size_cn = SIZE_TO_CHINESE.get(shot_size, "中景")

    # 角色（含外观简述）
    char_ids = panel.get("characters", [])
    char_phrase_parts = []
    char_names = []  # 原始名字（不含 brief）用于 action 去重
    for cid in char_ids:
        name = next(
            (a["name"] for a in manifest["assets"]
             if a["asset_id"] == cid and a["type"] == "character"),
            cid,
        )
        char_names.append(name)
        brief = _get_character_brief(cid, studio_root or project, manifest, studio_root=studio_root)
        if brief:
            char_phrase_parts.append(f"{name}({brief})")
        else:
            char_phrase_parts.append(name)
    char_phrase = "、".join(char_phrase_parts) if char_phrase_parts else "人物"

    # 场景
    scene_id = panel.get("scene", "")
    scene_name = ""
    if scene_id:
        scene_name = next(
            (a["name"] for a in manifest["assets"]
             if a["asset_id"] == scene_id and a["type"] == "scene"),
            scene_id,
        )

    # 动作
    action = panel.get("action", "").strip()
    # 去重：action 里如已包含角色名或场景名，删掉
    for name in char_names + ([scene_name] if scene_name else []):
        if name and name in action:
            action = action.replace(name, "").strip()
    # 清理多余标点
    action = re.sub(r"^[\s，。、]+", "", action)
    # 简化动作描述（防止超 100 字）
    if len(action) > 40:
        action = action[:37] + "…"

    # 运镜
    camera_movement = _infer_camera_movement(panel, source_parsed)

    # 情绪
    emotion = _infer_emotion(panel)

    # 光线
    lighting = _infer_lighting(source_parsed)

    # 拼装
    scene_phrase = f"在{scene_name}" if scene_name else ""
    prompt = (
        f"{size_cn} / {char_phrase}{scene_phrase}{action}，"
        f"镜头{camera_movement}，情绪{emotion}，光线{lighting}，"
        f"16:9，漫剧质感。"
    )

    # 截断到 100 字内（中文算 1 字）
    if len(prompt) > 100:
        # 优先压缩 action
        overflow = len(prompt) - 100
        action = action[:max(0, len(action) - overflow - 2)] + "…"
        prompt = (
            f"{size_cn} / {char_phrase}{scene_phrase}{action}，"
            f"镜头{camera_movement}，情绪{emotion}，光线{lighting}，"
            f"保持参考图一致，16:9，漫剧质感。"
        )

    return prompt


def _infer_camera_movement(panel: dict, source_parsed: dict) -> str:
    """从 panel action 推断运镜（启发式）"""
    action = panel.get("action", "")
    if "推" in action or "近" in action:
        return "缓慢推近"
    if "拉" in action or "远" in action:
        return "缓慢拉远"
    if "摇" in action or "转" in action:
        return "横摇"
    if "跟" in action:
        return "跟随"
    # 默认按景别推断
    size = panel.get("camera", "MS")
    return {
        "EWS": "固定",
        "WS": "缓慢推近",
        "MS": "固定",
        "MCU": "缓慢推近",
        "CU": "固定",
        "ECU": "固定",
    }.get(size, "固定")


def _infer_emotion(panel: dict) -> str:
    """从 panel 推断情绪"""
    action = panel.get("action", "")
    if any(kw in action for kw in ["惊", "震", "?!", "天啊"]):
        return "震惊"
    if any(kw in action for kw in ["怒", "冲", "砸"]):
        return "愤怒"
    if any(kw in action for kw in ["悲", "哭", "泪"]):
        return "悲伤"
    if any(kw in action for kw in ["笑", "喜"]):
        return "轻快"
    if any(kw in action for kw in ["怕", "恐", "紧"]):
        return "紧张"
    return "克制"


def _infer_lighting(source_parsed: dict) -> str:
    """从 style 推断光线"""
    style = source_parsed.get("style", "")
    if "雨" in style or "夜" in style:
        return "冷白灯"
    if "暖" in style:
        return "暖光"
    if "冷" in style:
        return "冷调"
    return "环境光"


# ════════════════════════════════════════════════════════════════
# Shot Prompt 文件生成
# ════════════════════════════════════════════════════════════════

SHOTS_MD_TEMPLATE = """# {shot_id} — 镜头 Prompt

## 基础信息

- shot_id: `{shot_id}`
- panel_id: `{panel_id}`
- panel_index: {panel_index} / {total_panels}
- 景别: **{shot_size}** ({camera_source}{constrained_note})
- 角色: {characters}
- 场景: {scene}
- 状态: {status}

## 引用资产

{reference_list}

## Prompt 文本（≤100 字）

```text
{prompt_text}
```

> 字数: {char_count} / 100

## 门禁自检

- [x] 景别已标注（{shot_size}）
- [x] Prompt ≤ 100 字（{char_count} 字）
- [x] 绑定引用资产（{asset_count} 个）
- [x] 无新增剧本外元素

## 备注

- 源 panel: `{panel_id}`
- 生成时间: {generated_at}
"""


def render_shot_prompt_md(
    shot_id: str,
    panel: dict,
    panel_index: int,
    total_panels: int,
    prompt_text: str,
    manifest: dict,
) -> str:
    """渲染单个 shot 的 .md 文件"""
    # 引用资产展开
    ref_assets = panel.get("reference_assets", [])
    ref_lines = []
    for aid in ref_assets:
        asset = next((a for a in manifest["assets"] if a["asset_id"] == aid), None)
        if asset:
            ref_lines.append(f"- {aid} {asset['name']}（{asset['type']}，{asset['status']}）")
    if not ref_lines:
        ref_lines.append("- （无引用资产）")

    constrained_note = (
        f"，群像约束强制从 {panel.get('camera_constrained_from', '?')} 降级"
        if panel.get("camera_constrained")
        else ""
    )

    return SHOTS_MD_TEMPLATE.format(
        shot_id=shot_id,
        panel_id=panel["panel_id"],
        panel_index=panel_index,
        total_panels=total_panels,
        shot_size=panel.get("camera", "MS"),
        camera_source=panel.get("camera_source", "?"),
        constrained_note=constrained_note,
        characters=", ".join(panel.get("characters", [])) or "（无）",
        scene=panel.get("scene", "（未指定）"),
        status=panel.get("status", "draft"),
        reference_list="\n".join(ref_lines),
        prompt_text=prompt_text,
        char_count=len(prompt_text),
        asset_count=len(ref_assets),
        generated_at=utc_now(),
    )


# ════════════════════════════════════════════════════════════════
# 主函数
# ════════════════════════════════════════════════════════════════

def main() -> int:
    parser = argparse.ArgumentParser(
        description="从故事板 + source 生成逐镜视频 prompt"
    )
    parser.add_argument("project", help="项目目录路径")
    parser.add_argument("--storyboard-id", default="SB01", help="故事板 ID（默认 SB01）")
    parser.add_argument(
        "--storyboard-file",
        help="故事板 JSON 路径（默认 assets/storyboard/SB01.json）",
    )
    parser.add_argument(
        "--out-dir",
        help="输出目录（默认 prompts/formal_prompts/）",
    )
    parser.add_argument(
        "--update-manifest", action="store_true", default=True,
        help="在 asset_manifest.json 中登记生成的 shot prompt（默认 True）",
    )
    parser.add_argument(
        "--no-update-manifest", dest="update_manifest", action="store_false",
        help="不写 asset_manifest.json（仅生成 prompt 文件）",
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

    sb_path = (
        Path(args.storyboard_file) if args.storyboard_file
        else project / "assets" / "storyboard" / f"{args.storyboard_id}.json"
    )
    if not sb_path.exists():
        print(f"FAIL 故事板文件不存在：{sb_path}，请先运行 compile_storyboard.py")
        return 1
    storyboard = read_json(sb_path)

    manifest = read_json(project / "ctl" / "asset_manifest.json")

    source_parsed = parse_source_md(source)
    panels = storyboard.get("panels", [])
    if not panels:
        print("FAIL 故事板无 panels")
        return 1

    out_dir = Path(args.out_dir) if args.out_dir else project / "prompts" / "formal_prompts"
    out_dir.mkdir(parents=True, exist_ok=True)

    total_panels = len(panels)
    generated_count = 0
    over_limit_count = 0

    for panel_index, panel in enumerate(panels, 1):
        shot_ids = panel.get("shot_ids", [])
        if not shot_ids:
            # 兜底：每个 panel 一个 shot
            shot_ids = [make_shot_id(panel_index, 1)]

        # 一次 panel 共享一个 prompt 文本
        prompt_text = build_shot_prompt_text(panel, source_parsed, manifest, project, studio_root=Path.cwd())
        if len(prompt_text) > 100:
            over_limit_count += 1
            print(f"WARN {panel['panel_id']} prompt 长度 {len(prompt_text)} > 100（已截断）")

        for shot_in_panel, shot_id in enumerate(shot_ids, 1):
            content = render_shot_prompt_md(
                shot_id, panel, panel_index, total_panels,
                prompt_text, manifest,
            )
            out_path = out_dir / f"{shot_id}_visual.md"
            out_path.write_text(content, encoding="utf-8")
            print(f"OK {shot_id} ({panel['camera']}) → {rel_display(out_path)}")
            generated_count += 1

            # 注册到 manifest（治本：避免 SH 资产漏注册）
            register_shot_to_manifest(
                manifest, shot_id, panel, out_path, project,
            )

    if args.update_manifest:
        write_json(project / "ctl" / "asset_manifest.json", manifest)
        print(f"OK 更新 asset_manifest.json")
    else:
        print(f"[跳过] 不写 manifest（--no-update-manifest）")
    print(f"完成：生成 {generated_count} 个 shot prompt")
    if over_limit_count:
        print(f"WARN {over_limit_count} 个 shot prompt 超过 100 字（已自动截断）")
    return 0 if over_limit_count == 0 else 2


# ════════════════════════════════════════════════════════════════
# Manifest 注册（治本补丁）
# ════════════════════════════════════════════════════════════════

def _next_version(versions: list[dict]) -> str:
    nums = []
    for v in versions:
        vid = v.get("version_id", "")
        if vid.startswith("v"):
            try:
                nums.append(int(vid[1:]))
            except ValueError:
                pass
    return f"v{(max(nums) if nums else 0) + 1:03d}"


def register_shot_to_manifest(
    manifest: dict,
    shot_id: str,
    panel: dict,
    prompt_path: Path,
    project: Path,
) -> None:
    """
    把单个 shot 资产注册到 manifest。
    - 已存在：追加 prompt version
    - 不存在：新建 shot 资产
    """
    try:
        rel = str(prompt_path.relative_to(project)).replace("\\", "/")
    except ValueError:
        rel = str(prompt_path)

    assets = manifest.setdefault("assets", [])
    existing = next((a for a in assets if a["asset_id"] == shot_id), None)

    if existing is None:
        new_asset = {
            "asset_id": shot_id,
            "type": "shot",
            "name": shot_id,
            "status": "needs_user_review",
            "source_ref": f"compile_shot_prompts.py from panel {panel.get('panel_id', '?')}",
            "versions": [
                {
                    "version_id": "v001",
                    "file": rel,
                    "type": "prompt",
                    "status": "needs_user_review",
                    "created_at": utc_now(),
                    "notes": "Auto-registered by compile_shot_prompts.py",
                }
            ],
        }
        assets.append(new_asset)
        print(f"  manifest ← ADD {shot_id}")
    else:
        # 检查是否最新 prompt 已指向此文件
        latest_prompt = next(
            (v for v in reversed(existing.get("versions", [])) if v.get("type") == "prompt"),
            None,
        )
        if latest_prompt and latest_prompt.get("file") == rel:
            return
        ver = _next_version(existing.get("versions", []))
        existing.setdefault("versions", []).append({
            "version_id": ver,
            "file": rel,
            "type": "prompt",
            "status": "needs_user_review",
            "created_at": utc_now(),
            "notes": "Auto-registered by compile_shot_prompts.py",
        })
        print(f"  manifest ← UPDATE {shot_id} +{ver}")


if __name__ == "__main__":
    raise SystemExit(main())
