#!/usr/bin/env python3
"""
plan_episodes.py — 分集规划脚本（v2.0）
功能：从分析报告素材生成分集规划表格，核心冲突/爽点/钩子从素材动态分配
核心逻辑：观众的情绪节奏 > 剧情的信息密度
数据来源优先顺序：analysis_report.json > analysis_report.md（回退）
"""

import re
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)
import json
import os
import argparse
import sys
from pathlib import Path
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass


def _load_spec_freq(project_root: str | None) -> str | None:
    """从 ctl/project_spec.json 读取 genre.freq，作为权威频段来源。
    返回 None 表示不存在或不可读，调用方回退 md 解析。"""
    if not project_root:
        return None
    spec_path = Path(project_root) / "ctl" / "project_spec.json"
    if not spec_path.exists():
        return None
    try:
        spec = json.loads(spec_path.read_text("utf-8"))
        freq = spec.get("genre", {}).get("freq", "")
        if freq and freq != "未判定":
            print(f"[plan_episodes] 从 spec.json 读取权威频段: {freq}")
            return freq
        return None
    except Exception as e:
        print(f"[plan_episodes] spec.json 读取失败({e})，回退markdown频段")
        return None


def load_analysis(analysis_file: str, project_root: str | None = None) -> dict:
    """加载分析报告。优先 JSON，回退 markdown 解析。
    频段优先从 ctl/project_spec.json 读取（单一真相源），md 解析作回退。"""
    # 优先读取同名的 JSON 报告
    base = analysis_file.rsplit('.', 1)[0]
    json_path = base + '.json'
    if os.path.exists(json_path):
        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                result = json.load(f)
            print(f"[plan_episodes] 从JSON加载分析报告: {json_path}")
            # 频段从 spec.json 覆盖（单一真相源优先）
            spec_freq = _load_spec_freq(project_root)
            if spec_freq:
                result["gender_freq"] = spec_freq
            return result
        except Exception as e:
            print(f"[plan_episodes] JSON加载失败({e})，回退markdown解析")

    # 回退：markdown解析
    with open(analysis_file, 'r', encoding='utf-8') as f:
        content = f.read()

    result = {
        "best_genre": None,
        "gender_freq": "未知",
        "market_score": 0,
        "primary_technique": "情绪段落化",
        "secondary_techniques": [],
        "conflicts": [],
        "hooks": [],
        "satisfying_moments": [],
        "high_tension_scenes": [],
    }

    # 获取最佳赛道
    genre_match = re.search(r'###\s*最佳赛道\s*\n\s*(.+)', content)
    if genre_match:
        result["best_genre"] = genre_match.group(1).strip()

    # 获取男女频
    gender_match = re.search(r'-\s*判定结果\s*[:：]?\s*(.+)', content)
    if gender_match:
        result["gender_freq"] = gender_match.group(1).strip()

    # 获取评分
    score_match = re.search(r'###\s*综合评分\s*[:：]?\s*(\d+)', content)
    if score_match:
        result["market_score"] = int(score_match.group(1))

    # 获取主技法
    tech_match = re.search(r'-\s*主技法\s*[:：]?\s*(.+)', content)
    if tech_match:
        result["primary_technique"] = tech_match.group(1).strip()

    # 获取备用技法
    sec_tech_match = re.search(r'-\s*备用技法\s*[:：]?\s*(.+)', content)
    if sec_tech_match:
        items = [t.strip() for t in sec_tech_match.group(1).split('、')]
        result["secondary_techniques"] = [t for t in items if t]

    # 尝试从markdown提取冲突
    conflict_section = re.search(r'##\s*核心冲突.*?\n(.*?)(?=\n##|\Z)', content, re.DOTALL)
    if conflict_section:
        for m in re.finditer(r'\d+\.\s*\*\*(.+?)\*\*[:：]\s*(.+?)(?:\n|$)', conflict_section.group(1)):
            result["conflicts"].append({"type": m.group(1).strip(), "summary": m.group(2).strip()[:80]})

    # 尝试从markdown提取钩子
    hook_section = re.search(r'##\s*核心钩子.*?\n(.*?)(?=\n##|\Z)', content, re.DOTALL)
    if hook_section:
        for m in re.finditer(r'\d+\.\s*(.+?)(?:\n|$)', hook_section.group(1)):
            result["hooks"].append({"context": m.group(1).strip()[:60]})

    return result


def load_characters(char_file: str) -> list:
    """加载角色资料。优先 JSON"""
    base = char_file.rsplit('.', 1)[0]
    json_path = base + '.json'
    if os.path.exists(json_path):
        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
            characters = data.get("characters", [])
            if characters:
                print(f"[plan_episodes] 从JSON加载角色资料: {json_path} ({len(characters)}人)")
                return characters
        except Exception as e:
            print(f"[plan_episodes] 角色JSON加载失败({e})，回退markdown")

    # 回退：markdown解析
    with open(char_file, 'r', encoding='utf-8') as f:
        content = f.read()

    characters = []
    char_matches = re.findall(r'##\s(.+)', content)
    for name in char_matches:
        name = name.strip()
        if not name or name.startswith('项目信息') or name.startswith('第一幕') or name.startswith('第二幕') or name.startswith('第三幕') or name.startswith('分集设计') or name.startswith('剧本正文'):
            continue
        characters.append({
            "name": name,
            "tags": [],
            "actions": [],
            "quotes": [],
            "props": []
        })

    return characters


def _distribute_materials_to_episodes(
    conflicts: list[dict],
    satisfying_moments: list[dict],
    hooks: list[dict],
    episodes: int,
    act1_end: int,
    act2_end: int,
) -> list[dict]:
    """将分析素材按三幕式骨架分配到各集。

    返回: list[dict], 每个dict含 conflict, happy_moment, hook, has_big_moment, has_hook
    """
    # 每集的素材槽
    episode_materials = []
    for i in range(1, episodes + 1):
        episode_materials.append({
            "conflict": "",
            "happy_moment": "",
            "hook": "",
            "has_big_moment": (i == act1_end or i == act2_end or i == episodes),
            "has_hook": (i % 2 == 0),
        })

    # 分配冲突：按幕分配不同角度
    act_angles = {
        1: "建立",  # 第一幕：身份建立、关系确立
        2: "对抗",  # 第二幕：矛盾升级、困境加剧
        3: "高潮",  # 第三幕：终极对决、真相揭露
    }
    for i, c in enumerate(conflicts):
        if i >= episodes:
            break
        ep_idx = i
        act_num = 1 if ep_idx < act1_end else (2 if ep_idx < act2_end else 3)
        angle = act_angles[act_num]
        conflict_type = c.get("type", "矛盾")
        summary = (c.get("summary") or c.get("context") or "")[:30]
        episode_materials[ep_idx]["conflict"] = f"{angle}·{conflict_type}：{summary}"

    # 如果冲突少于集数，后续集用"延续+升级"填充
    for i in range(len(conflicts), episodes):
        act_num = 1 if i < act1_end else (2 if i < act2_end else 3)
        angle = act_angles[act_num]
        if conflicts:
            prev = conflicts[min(i, len(conflicts) - 1)]
            episode_materials[i]["conflict"] = f"{angle}·{prev.get('type', '矛盾')}升级"
        else:
            episode_materials[i]["conflict"] = f"{angle}·待定"

    # 分配爽点：has_big_moment的集优先
    big_ep_indices = [i for i, m in enumerate(episode_materials) if m["has_big_moment"]]
    other_ep_indices = [i for i, m in enumerate(episode_materials) if not m["has_big_moment"]]

    mom_idx = 0
    for ep_idx in big_ep_indices:
        if mom_idx < len(satisfying_moments):
            m = satisfying_moments[mom_idx]
            episode_materials[ep_idx]["happy_moment"] = m.get("type", "爽点")
            mom_idx += 1
        else:
            episode_materials[ep_idx]["happy_moment"] = "大高潮"

    for ep_idx in other_ep_indices:
        if mom_idx < len(satisfying_moments):
            m = satisfying_moments[mom_idx]
            episode_materials[ep_idx]["happy_moment"] = m.get("type", "爽点")
            mom_idx += 1
        else:
            episode_materials[ep_idx]["happy_moment"] = ""

    # 分配钩子：has_hook的集优先
    hook_ep_indices = [i for i, m in enumerate(episode_materials) if m["has_hook"]]
    non_hook_ep_indices = [i for i, m in enumerate(episode_materials) if not m["has_hook"]]

    hook_idx = 0
    for ep_idx in hook_ep_indices:
        if hook_idx < len(hooks):
            h = hooks[hook_idx]
            episode_materials[ep_idx]["hook"] = h.get("context", "")[:20]
            hook_idx += 1

    for ep_idx in non_hook_ep_indices:
        if hook_idx < len(hooks):
            h = hooks[hook_idx]
            episode_materials[ep_idx]["hook"] = h.get("context", "")[:20]
            hook_idx += 1

    return episode_materials


def generate_episode_plan(analysis: dict, characters: list, episodes: int = 10) -> str:
    """生成分集规划——从分析素材动态填充核心冲突/爽点/钩子"""
    # 确定结构
    if episodes <= 10:
        structure = "短剧"
        act1_end = 3
        act2_end = 7
    elif episodes <= 30:
        structure = "中篇"
        act1_end = 10
        act2_end = 20
    else:
        structure = "长篇"
        act1_end = 10
        act2_end = 40

    # 钩子位置计算（每2-3集一个）
    hook_interval = 2
    hook_episodes = list(range(hook_interval, episodes + 1, hook_interval))

    # 付费点（10集必付费，之后每20集一个）
    pay_points = [10]
    pay_points.extend(range(30, episodes + 1, 20))

    # 大爽点
    big_climax = [act1_end, act2_end, episodes]
    big_climax.extend(range(20, episodes + 1, 10))
    big_climax = sorted(set(big_climax))

    # 主技法
    technique = analysis.get('primary_technique', '情绪段落化')

    # 项目级频段（表格行内显示）
    project_freq = analysis.get('gender_freq', '未判定')

    # 从 analysis 提取素材
    conflicts = analysis.get('conflicts', [])
    satisfying_moments = analysis.get('satisfying_moments', [])
    hooks = analysis.get('hooks', [])

    # 如果analysis有technique子结构（JSON格式），提取primary
    if isinstance(analysis.get('technique'), dict):
        technique = analysis['technique'].get('primary', technique)

    # 分配素材到各集
    episode_materials = _distribute_materials_to_episodes(
        conflicts, satisfying_moments, hooks,
        episodes, act1_end, act2_end,
    )

    plan = f"""# 分集规划方案

## 项目信息
- 总集数: {episodes}集
- 结构类型: {structure}
- 目标赛道: {analysis.get('best_genre', '未确定')}
- 频段定位: {analysis.get('gender_freq', '未知')}
- 市场评分: {analysis.get('market_score', 0)}/100
- 主技法: {technique}
- 辅助技法: {', '.join(analysis.get('secondary_techniques', [])) or '无'}
- 可用冲突: {len(conflicts)}个 | 可用爽点: {len(satisfying_moments)}个 | 可用钩子: {len(hooks)}个

## 三幕式结构

### 第一幕：建立（第1-{act1_end}集）
- 目标：角色登场、抛出核心冲突、留住观众
- 要求：前3集必须有强签钩子
- 钩子密度：每2集1个
- 大爽点：第{act1_end}集

### 第二幕：对抗（第{act1_end+1}-{act2_end}集）
- 目标：推进冲突、深化矛盾、制造期待
- 要求：每3集1个有效剧情进展
- 付费点：{', '.join([str(x) for x in pay_points if act1_end < x <= act2_end]) or '无'}

### 第三幕：高潮（第{act2_end+1}-{episodes}集）
- 目标：解决核心冲突、释放爽感、铺垫续作
- 要求：高潮密集、结尾留钩
- 付费点：{', '.join([str(x) for x in pay_points if x > act2_end]) or '无'}

## 分集设计

| 集号 | 幕 | 频段 | 技法 | 核心冲突 | 爽点类型 | 情绪结尾 | 付费点 | 关键钩 |
|------|-----|------|------|----------|----------|----------|--------|--------|
"""

    # 生成每行——从素材动态填充
    for i in range(1, episodes + 1):
        mat = episode_materials[i - 1]

        if i <= act1_end:
            act = "一"
        elif i <= act2_end:
            act = "二"
        else:
            act = "三"

        has_hook = "✅" if i in hook_episodes else ""
        is_pay = "✅" if i in pay_points else ""
        is_climax = "✅" if i in big_climax else ""

        conflict = mat["conflict"]
        happy = mat["happy_moment"]
        if not happy and mat["has_big_moment"]:
            happy = "大高潮"
        ending = mat["hook"] if mat["hook"] else ""

        plan += f"| {i:02d} | {act} | {project_freq} | {technique} | {conflict} | {happy or is_climax} | {ending} | {is_pay} | {has_hook} |\n"

    # 素材使用统计
    used_conflicts = sum(1 for m in episode_materials if m["conflict"])
    used_moments = sum(1 for m in episode_materials if m["happy_moment"])
    used_hooks = sum(1 for m in episode_materials if m["hook"])
    plan += f"""
## 素材使用统计
- 冲突已分配: {used_conflicts}/{episodes}集
- 爽点已分配: {used_moments}/{episodes}集
- 钩子已分配: {used_hooks}/{episodes}集
- 素材缺口: {'无' if used_conflicts == episodes and used_moments >= len(big_climax) else f'冲突缺{episodes - used_conflicts}集, 爽点缺{max(0, len(big_climax) - used_moments)}集'}
"""

    return plan


def main():
    parser = argparse.ArgumentParser(description="分集规划")
    parser.add_argument('--project-root', required=True, help='项目根目录')
    parser.add_argument('--episodes', type=int, default=10, help='总集数')
    args = parser.parse_args()

    root = Path(args.project_root)
    if not root.exists():
        print(f"项目目录不存在: {root}")
        sys.exit(1)

    # 查找分析报告
    analysis_file = root / 'analysis_report.md'
    if not analysis_file.exists():
        analysis_file = root / 'analysis_report.json'
        if not analysis_file.exists():
            # 尝试 source/ 子目录
            analysis_file = root / 'source' / 'analysis_report.md'
            if not analysis_file.exists():
                analysis_file = root / 'source' / 'analysis_report.json'
                if not analysis_file.exists():
                    print(f"分析报告不存在: {root}")
                    sys.exit(1)

    # 查找角色资料（支持 character_profiles.md / characters.md 两种命名）
    char_file = root / 'character_profiles.md'
    if not char_file.exists():
        char_file = root / 'characters.md'
    if not char_file.exists():
        char_file = root / 'characters.json'
    if not char_file.exists():
        char_file = root / 'source' / 'character_profiles.md'
    if not char_file.exists():
        char_file = root / 'source' / 'characters.md'
    if not char_file.exists():
        char_file = root / 'source' / 'characters.json'

    # 加载数据（传入 project_root 以便从 spec.json 读取权威频段）
    analysis = load_analysis(str(analysis_file), str(root))
    characters = []
    if char_file.exists():
        characters = load_characters(str(char_file))

    # 生成规划
    plan = generate_episode_plan(analysis, characters, args.episodes)

    # 输出
    output_path = root / 'episode_plan.md'
    output_path.write_text(plan, encoding='utf-8')
    print(f"分集规划已写入: {output_path}")
    print(f"  角色数: {len(characters)}")
    print(f"  分析数据键: {list(analysis.keys())}")
    # 输出素材统计
    print(f"  可用冲突: {len(analysis.get('conflicts', []))}个")
    print(f"  可用爽点: {len(analysis.get('satisfying_moments', []))}个")
    print(f"  可用钩子: {len(analysis.get('hooks', []))}个")


if __name__ == '__main__':
    main()
