#!/usr/bin/env python3
"""
prompt_gate_check.py — 检查编译层产出的所有 prompt 文件

升级点（v2）：
  1. 占位符未替换检查（保留 v1）
  2. approved_assets 引用检查（保留 v1）
  3. **新增**：shot_prompt.md 必须标注景别（决策 1 强制）
  4. **新增**：shot_prompt.md 的 prompt 文本 ≤ 100 字（中文）
  5. **新增**：storyboard.json 的 panel.camera 必须是合法值
  6. **新增**：storyboard.json 的 reference_assets 全部 approved
  7. **新增**：shot_prompt.md 至少引用 1 个 approved 资产

退出码：
  0 = 全部通过
  1 = 有 FAIL
  2 = 有 WARN
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json  # noqa: E402
from compile_common import SHOT_SIZES  # noqa: E402


# v1 保留的占位符检查
FORBIDDEN_PLACEHOLDERS = [
    "{source_excerpt}",
    "{approved_character_assets}",
    "{角色}",
    "{场景}",
    "{动作}",
    "{asset_id}",
    "{name}",
    "{from_source}",
    "{from_asset_manifest}",
    "{project_style}",
    "{source_ref}",
    "{core_subject}",
    "{integrated_board_layout}",
    "{foreground_details}",
    "{midground_details}",
    "{background_details}",
    "{mood_and_lighting}",
    "{style_and_rendering}",
]

# 合法景别（含中文）
VALID_SHOT_SIZES = set(SHOT_SIZES) | {"远景", "全景", "中景", "近景", "特写", "大特写"}


def check_placeholder_unfilled(prompt_files: list[Path]) -> list[str]:
    """v1 检查：未替换的占位符"""
    errors: list[str] = []
    for path in prompt_files:
        text = path.read_text(encoding="utf-8")
        for token in FORBIDDEN_PLACEHOLDERS:
            if token in text:
                errors.append(f"{path.name}: 未替换模板占位符 {token}")
    return errors


def check_approved_assets_referenced(
    prompt_files: list[Path],
    approved_assets: set[str],
) -> list[str]:
    """v1 检查：approved_assets: 行引用的资产都 approved"""
    errors: list[str] = []
    for path in prompt_files:
        text = path.read_text(encoding="utf-8")
        if "approved_assets:" in text:
            try:
                listed_str = text.split("approved_assets:", 1)[1].splitlines()[0]
                listed = [x.strip() for x in listed_str.split(",") if x.strip()]
                missing = [x for x in listed if x not in approved_assets]
                if missing:
                    errors.append(f"{path.name}: 引用了未 approved 的资产 {', '.join(missing)}")
            except (IndexError, AttributeError):
                errors.append(f"{path.name}: approved_assets 行解析失败")
    return errors


def check_shot_prompt_size(prompt_files: list[Path]) -> tuple[list[str], list[str]]:
    """新增：shot_prompt.md 必须有景别标注 + prompt ≤ 100 字"""
    errors: list[str] = []
    warnings: list[str] = []
    for path in prompt_files:
        # 识别 shot_prompt 文件：文件名 SH\d+_\d+_visual.md
        if not re.match(r"SH\d+_\d+_visual\.md$", path.name):
            continue
        text = path.read_text(encoding="utf-8")

        # 1. 景别必须标注（在基础信息段或 prompt 文本中）
        size_markers = re.findall(
            r"景别[:：]?\s*\*?\*?(" + "|".join(re.escape(s) for s in VALID_SHOT_SIZES) + r"|远景|全景|中景|近景|特写|大特写)\*?\*?",
            text,
        )
        if not size_markers:
            errors.append(f"{path.name}: 缺少景别标注")
        else:
            # 进一步检查 prompt 文本首字段是否为景别
            m = re.search(r"```text\s*\n(.+?)```", text, re.DOTALL)
            if m:
                first_token = m.group(1).strip().split("/", 1)[0].strip()
                if first_token not in VALID_SHOT_SIZES and first_token not in {"远景", "全景", "中景", "近景", "特写", "大特写"}:
                    warnings.append(f"{path.name}: prompt 首字段 '{first_token}' 不是标准景别")

        # 2. prompt 文本 ≤ 100 字
        m = re.search(r"```text\s*\n(.+?)```", text, re.DOTALL)
        if m:
            prompt_text = m.group(1).strip()
            n = len(prompt_text)
            if n > 100:
                errors.append(f"{path.name}: prompt 文本 {n} 字超过 100 字上限")
            elif n < 30:
                warnings.append(f"{path.name}: prompt 文本仅 {n} 字，过短")

        # 3. 至少引用 1 个 approved 资产（决策 4 强绑定）
        if "引用资产" in text or "reference_assets" in text:
            ref_section = text.split("## 引用资产", 1)[1] if "## 引用资产" in text else text
            # 检查是不是只有 "(无引用资产)" 这类标记
            if "（无引用资产）" in ref_section and "无引用" in ref_section.split("---")[0]:
                warnings.append(f"{path.name}: shot_prompt.md 无引用资产（应有 approved 角色/场景）")

    return errors, warnings


def check_storyboard_json(
    project: Path,
    approved_assets: set[str],
) -> tuple[list[str], list[str]]:
    """新增：storyboard.json 的 panel.camera 合法 + reference_assets 全 approved"""
    errors: list[str] = []
    warnings: list[str] = []
    sb_path = project / "assets" / "storyboard" / "SB01.json"
    if not sb_path.exists():
        return errors, warnings  # 没生成就不检查

    try:
        sb = read_json(sb_path)
    except Exception as e:
        errors.append(f"SB01.json: 解析失败：{e}")
        return errors, warnings

    for panel in sb.get("panels", []):
        pid = panel.get("panel_id", "?")

        # camera 合法
        cam = panel.get("camera", "")
        if cam not in VALID_SHOT_SIZES:
            errors.append(f"SB01.json {pid}: camera='{cam}' 不是合法景别（应∈{sorted(VALID_SHOT_SIZES)}）")

        # reference_assets 全 approved（v3 升级：阻塞）
        for ref in panel.get("reference_assets", []):
            if ref not in approved_assets:
                errors.append(
                    f"SB01.json {pid}: 引用 {ref} 非 approved（v3 升级为 BLOCKED）"
                )

        # scene 非空
        if not panel.get("scene"):
            warnings.append(f"SB01.json {pid}: scene 为空")

        # characters 至少 1 个（如 panel 有动作）
        action = panel.get("action", "")
        if action and not panel.get("characters"):
            warnings.append(f"SB01.json {pid}: 有动作但未识别到角色")

    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(
        description="检查编译层产出的所有 prompt 文件（占位符 + 景别 + 100字 + 资产引用）"
    )
    parser.add_argument("project", help="项目目录路径")
    args = parser.parse_args()

    project = Path(args.project).resolve()
    if not project.exists():
        print(f"FAIL 项目目录不存在：{project}")
        return 1

    manifest_path = project / "ctl" / "asset_manifest.json"
    if not manifest_path.exists():
        print(f"FAIL asset_manifest.json 不存在")
        return 1
    manifest = read_json(manifest_path)
    approved_assets = {
        a["asset_id"] for a in manifest.get("assets", [])
        if a.get("status") == "approved"
    }

    prompt_files = list((project / "prompts").rglob("*.md"))
    if not prompt_files:
        print("BLOCKED no prompt files found")
        return 1

    all_errors: list[str] = []
    all_warnings: list[str] = []

    # v1 检查
    all_errors.extend(check_placeholder_unfilled(prompt_files))
    all_errors.extend(check_approved_assets_referenced(prompt_files, approved_assets))

    # v2 新增
    shot_errors, shot_warnings = check_shot_prompt_size(prompt_files)
    all_errors.extend(shot_errors)
    all_warnings.extend(shot_warnings)

    sb_errors, sb_warnings = check_storyboard_json(project, approved_assets)
    all_errors.extend(sb_errors)
    all_warnings.extend(sb_warnings)

    # 输出
    if all_errors:
        for e in all_errors:
            print(f"FAIL {e}")
    if all_warnings:
        for w in all_warnings:
            print(f"WARN {w}")
    if not all_errors and not all_warnings:
        print(f"OK Prompt Gate passed（{len(prompt_files)} 个 prompt 文件，{len(approved_assets)} 个 approved 资产）")
    elif not all_errors:
        print(f"OK Prompt Gate passed（with {len(all_warnings)} warnings）")
    elif all_warnings:
        print(f"BLOCKED Prompt Gate failed（{len(all_errors)} errors, {len(all_warnings)} warnings）")
    else:
        print(f"BLOCKED Prompt Gate failed（{len(all_errors)} errors）")

    return 1 if all_errors else (2 if all_warnings else 0)


if __name__ == "__main__":
    raise SystemExit(main())
