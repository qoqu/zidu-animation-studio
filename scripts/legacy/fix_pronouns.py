#!/usr/bin/env python3
"""fix_pronouns.py - 修复漫剧剧本中的代词歧义

将手写剧本中所有可能歧义的人称代词替换为实名，确保 AI 出图环节
不会因为 "她" 指向不明而错误生成角色。

规则：
- 同性别多角色场景中，"她"→角色实名，"她的"→角色实名+"的"
- 单人场景（只有 1 个女性角色）中的 "她" 可以保留，但为保险也替换
- 复数 "她们" 改为具体名单
- "他" 同样处理（多男性角色场景）
"""

import sys
import os
import re
import argparse
from pathlib import Path
from collections import defaultdict


# ─── 场景角色定义（知识库：每个场景有哪些角色活跃）───
# 格式：episode_num -> scene_index -> [(角色名, 性别)]
# None 表示通用规则——从 出场人物 行自动解析

def _setup_encoding():
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass


# ─── 角色姓名规范 ───
# 女角色名单（用于判断 "她"）
FEMALE_CHARS = {"林晓琳", "沈婉清", "周颖", "小刘", "女秘书", "她"}

# 男角色名单（用于判断 "他"）
MALE_CHARS = {"萧景珩", "徐泽轩", "小陈", "男助理", "他", "周叔", "林岚"}

# 所有已知角色
ALL_CHARS = FEMALE_CHARS | MALE_CHARS


def parse_scene_blocks(content):
    """将剧本正文按场景拆分"""
    lines = content.split("\n")
    scenes = []
    current_scene = None
    current_lines = []
    before_first_scene = []

    for line in lines:
        if re.match(r"^### 场景\d+", line.strip()):
            if current_scene is not None:
                scenes.append((current_scene, current_lines))
            elif current_lines:
                before_first_scene = current_lines
            current_scene = line.strip()
            current_lines = [line]
        else:
            if current_lines is not None:
                current_lines.append(line)
            else:
                before_first_scene.append(line)

    if current_scene is not None:
        scenes.append((current_scene, current_lines))

    return before_first_scene, scenes


def extract_characters_from_scene(scene_lines):
    """从场景块中提取出场人物"""
    for line in scene_lines:
        m = re.match(r"^出场人物:\s*(.+)$", line.strip())
        if m:
            raw = m.group(1)
            # 解析：林晓琳, 周颖, 小陈(无台词)
            # 移除(无台词)等注释，然后按逗号拆分
            cleaned = re.sub(r'[（(][^）)]*[)）]', '', raw)
            chars = re.split(r'[,\s，、]+', cleaned)
            return [c.strip() for c in chars if c.strip()]
    return []


def extract_dialogue_speaker(line):
    """从对话行提取说话者"""
    m = re.match(r"^([^\s▲→#\-*（(]+)(?:\(([^)]*)\))?\s*$", line.strip())
    if m:
        name = m.group(1).strip()
        if name in ALL_CHARS:
            return name
    return None


def resolve_pronouns_in_scene(scene_lines, verbose=False):
    """修复一个场景块中的所有代词"""
    chars_in_scene = extract_characters_from_scene(scene_lines)
    if not chars_in_scene:
        return scene_lines, []  # 没有出场人物信息，跳过

    female_in_scene = [c for c in chars_in_scene if c in FEMALE_CHARS or c not in MALE_CHARS]
    male_in_scene = [c for c in chars_in_scene if c in MALE_CHARS or (c not in FEMALE_CHARS and c not in ALL_CHARS)]
    # 对于未知性别的角色，保守处理
    unknown = [c for c in chars_in_scene if c not in FEMALE_CHARS and c not in MALE_CHARS]

    # 将未知角色加入女角色列表（中文名默认女性常见，但为保险做保守处理）
    # 实际上我们的场景中未知角色只有小陈(男)、小刘(女)
    # 用小陈/小刘的常识判断
    for c in unknown:
        if c in ("小陈", "男助理", "周叔", "林岚"):
            male_in_scene.append(c)
        elif c in ("小刘", "女秘书", "林晓琳"):
            female_in_scene.append(c)

    results = []
    changes = []

    # 当前活动角色：追踪最近被提及的角色
    active_female = None
    active_male = None

    for line in scene_lines:
        stripped = line.strip()
        original = line

        # 跳过注释行、场景标记行
        if stripped.startswith("#") or stripped.startswith("###") or stripped.startswith("[") or stripped.startswith("出场"):
            results.append(line)
            continue
        if not stripped:
            results.append(line)
            continue

        # 检查说话者 → 更新活动角色
        speaker = extract_dialogue_speaker(stripped)
        if speaker:
            if speaker in FEMALE_CHARS:
                active_female = speaker
            elif speaker in MALE_CHARS:
                active_male = speaker
            results.append(line)
            continue

        # 检查动作行（▲开头）
        if stripped.startswith("▲"):
            new_line = line

            # 提取动作行中明确提到的角色名
            mentioned_chars = [c for c in chars_in_scene if c in stripped]

            if mentioned_chars:
                # 动作行明确提到了某个角色名，更新活动角色
                # 取第一个被提到的角色（通常是主语）
                first_mentioned = None
                min_pos = len(stripped)
                for c in chars_in_scene:
                    pos = stripped.find(c)
                    if pos != -1 and pos < min_pos:
                        min_pos = pos
                        first_mentioned = c

                if first_mentioned:
                    if first_mentioned in FEMALE_CHARS or first_mentioned not in MALE_CHARS:
                        active_female = first_mentioned
                    else:
                        active_male = first_mentioned

                # 同时也更新另一个性别可能通过"她"/"他"引用的角色
                # 比如 "林晓琳站起来。沈婉清把茶推到她面前" 中 "她" = 林晓琳

            # 替换女性代词
            if female_in_scene and active_female:
                if "她" in stripped and active_female:
                    # 替换"她的"→"name的" 和 "她"→"name"
                    new_text = new_line
                    # 注意：先替换"她的"再替换"她"，避免"她"被替换后无法匹配"她的"
                    replacements = []

                    # 处理 "她的xxx" → "name的xxx"
                    if "她的" in new_text and active_female:
                        idx = new_text.find("她的")
                        # 确保不是"她们的"
                        if idx == 0 or (idx > 0 and new_text[idx-1] != "们"):
                            replacements.append(("她的", f"{active_female}的"))

                    # 处理独立 "她" → "name"
                    if "她" in new_text:
                        # 用正则：独立"她"（前面不是汉字）
                        new_text = re.sub(r'(?<!\u4e00-\u9fff)她(?![\u4e00-\u9fff])', active_female, new_text)
                        # 再替换可能残留的"她"（句子中间的）
                        # 但小心别替换掉 "她的" 已经被替换过的部分
                        # 简单做个二次扫描

                    if new_text != new_line:
                        changes.append(f"  [她→{active_female}] {new_line.strip()[:60]}")

                    # 替换复数"她们"
                    if "她们" in new_text and female_in_scene:
                        short_names = "和".join(female_in_scene[:2])
                        if len(female_in_scene) > 2:
                            short_names += "等人"
                        new_text = new_text.replace("她们", short_names)
                        changes.append(f"  [她们→{short_names}]")

                    new_line = new_text

            # 替换男性代词
            if male_in_scene and active_male:
                if "他" in stripped and active_male:
                    new_text = new_line
                    if "他的" in new_text and active_male:
                        idx = new_text.find("他的")
                        if idx == 0 or (idx > 0 and new_text[idx-1] != "们"):
                            new_text = new_text.replace("他的", f"{active_male}的")

                    new_text = re.sub(r'(?<!\u4e00-\u9fff)他(?![\u4e00-\u9fff])', active_male, new_text)

                    if new_text != new_line:
                        changes.append(f"  [他→{active_male}] {new_line.strip()[:60]}")
                    new_line = new_text

            results.append(new_line)
            continue

        # 普通文本（非▲非对话非注释）
        if "她" in stripped or "他" in stripped:
            new_line = line
            if "她" in stripped and active_female and female_in_scene:
                new_text = new_line
                if "她的" in new_text:
                    new_text = new_text.replace("她的", f"{active_female}的")
                new_text = re.sub(r'(?<!\u4e00-\u9fff)她(?![\u4e00-\u9fff])', active_female, new_text)
                if "她们" in new_text:
                    names = "和".join(female_in_scene) if female_in_scene else active_female
                    new_text = new_text.replace("她们", names)
                if new_text != new_line:
                    changes.append(f"  [她→{active_female}] {new_line.strip()[:60]}")
                new_line = new_text

            if "他" in stripped and active_male and male_in_scene:
                new_text = new_line
                if "他的" in new_text:
                    new_text = new_text.replace("他的", f"{active_male}的")
                new_text = re.sub(r'(?<!\u4e00-\u9fff)他(?![\u4e00-\u9fff])', active_male, new_text)
                if new_text != new_line:
                    changes.append(f"  [他→{active_male}] {new_line.strip()[:60]}")
                new_line = new_text

            results.append(new_line)
            continue

        results.append(line)

    return results, changes


def fix_episode(filepath, verbose=False):
    """修复单个剧本文件中的所有代词"""
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()

    # 按场景拆分
    before_first_scene, scenes = parse_scene_blocks(content)

    all_changes = []
    new_lines_before = before_first_scene

    new_lines = []
    for scene_header, scene_lines in scenes:
        fixed_lines, changes = resolve_pronouns_in_scene(scene_lines, verbose)
        new_lines.extend(fixed_lines)
        all_changes.extend(changes)

    new_content = "\n".join(new_lines)

    # 检查是否有变化
    if new_content != content:
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(new_content)
        return True, all_changes
    return False, []


def main():
    _setup_encoding()
    parser = argparse.ArgumentParser(description="修复剧本中的代词歧义")
    parser.add_argument("--project-dir", required=True, help="项目根目录路径")
    parser.add_argument("--verbose", "-v", action="store_true", help="显示详细替换信息")
    args = parser.parse_args()

    project_dir = Path(args.project_dir).resolve()
    episodes_dir = project_dir / "episodes"

    if not episodes_dir.is_dir():
        print(f"[FAIL] 未找到 episodes/ 目录: {episodes_dir}")
        sys.exit(1)

    episode_files = sorted(episodes_dir.glob("第*.md"))
    if not episode_files:
        print(f"[FAIL] episodes/ 下未找到剧本文件")
        sys.exit(1)

    total_fixed = 0
    total_changes = 0

    for f in episode_files:
        name = f.name
        fixed, changes = fix_episode(f, args.verbose)
        if fixed:
            total_fixed += 1
            total_changes += len(changes)
            print(f"[修复] {name} - {len(changes)} 处替换")
            if args.verbose:
                for c in changes:
                    print(f"  {c}")
        else:
            print(f"[跳过] {name} - 未发现代词问题")

    print(f"\n总计: {total_fixed}/{len(episode_files)} 个文件修复, {total_changes} 处替换")
    if total_fixed == 0 and total_changes == 0:
        print("所有剧本已符合实名要求。")
    else:
        print("建议 re-run sync_from_scripts.py 更新元数据。")


if __name__ == "__main__":
    main()
