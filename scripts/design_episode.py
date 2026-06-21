#!/usr/bin/env python3
"""
design_episode.py - Episode Design Generator
==============================================
根本问题解决方案:每一集先定核心关头,再围绕它生成内容。
不再顺着时间线写过渡戏。

输入: analysis_report.md (提取素材) + episode_plan.md (分集规划)
输出: 每集一份设计文件,精确约束"这集只能拍什么"

v2.0: 移除全部硬编码设计数据,改为从 analysis 素材 + plan 规划动态生成。
"""

import re, json, os, sys
from pathlib import Path

# ── 路径(通过 main() 的 --project 参数注入)──
REPO = Path(__file__).resolve().parent.parent.parent.parent  # workspace
PROJECT = None  # 由 main() 设置
SOURCE = None
EPISODES = None
DESIGN_DIR = None
EXTRACTED = None
EP_PLAN = None

def _set_paths(project_dir: Path) -> None:
    global PROJECT, SOURCE, EPISODES, DESIGN_DIR, EXTRACTED, EP_PLAN, SPEC
    PROJECT = project_dir
    SOURCE = project_dir / "source"
    EPISODES = project_dir / "episodes"
    DESIGN_DIR = project_dir / "designs"
    # analysis_report.md: 先找项目根目录,回退 source/
    _root_report = project_dir / "analysis_report.md"
    EXTRACTED = _root_report if _root_report.exists() else SOURCE / "analysis_report.md"
    # episode_plan.md: 同理
    _root_plan = project_dir / "episode_plan.md"
    EP_PLAN = _root_plan if _root_plan.exists() else SOURCE / "episode_plan.md"
    SPEC = project_dir / "ctl" / "project_spec.json"


# === C 通道:调性确认门禁 ===
# narrative_tone 从 adapt_novel.py 推断 → spec.json 里。
# 启动 design_episode.py 前检查:
# 1. tone 存在吗?不存 → 严重错误(必须先跑 adapt_novel.py)
# 2. user_confirmed=true 吗?没确认 → 警告(不阻塞,但提示)
# 3. low_confidence=true 吗?是 → 警告(提示人工复核)
def _check_narrative_tone(spec_path: Path) -> tuple[bool, str]:
    """返回 (is_ok, message)。is_ok=False 时 main 应退出。"""
    import json
    if not spec_path.exists():
        return (False, f"project_spec.json 不存在 ({spec_path}),请先运行 adapt_novel.py 生成素材提取报告")
    try:
        spec = json.loads(spec_path.read_text("utf-8"))
    except Exception as e:
        return (False, f"project_spec.json 解析失败: {e}")
    genre = spec.get("genre", {})
    tone = genre.get("narrative_tone")
    if not tone or not isinstance(tone, dict):
        return (False, "project_spec.json.genre.narrative_tone 缺失或非 dict,请运行 adapt_novel.py 重新生成")
    if "label" not in tone:
        return (False, "narrative_tone.label 缺失,无法定位调性")
    msgs = []
    if not tone.get("user_confirmed", False):
        msgs.append(f"调性「{tone.get('label')}」未被用户确认。**请走 C 通道在 design 前人工确认**--看小说内容是否匹配,必要时修正后写回 spec.json 的 user_confirmed: true")
    if tone.get("low_confidence", False):
        msgs.append(f"调性「{tone.get('label')}」为低置信度推断(短文本或信号不足),强烈建议人工复核")
    if msgs:
        return (True, " | ".join(msgs))
    return (True, "")

# ── 解析提取素材 ──

def parse_analysis(src: Path) -> dict:
    text = src.read_text("utf-8")

    def parse_conflicts(text: str) -> list[dict]:
        m = re.search(r"^## 核心冲突.*?\n(.+?)(?=\n## |\Z)", text, re.DOTALL | re.MULTILINE)
        if not m: return []
        body = m.group(1).strip()
        items = re.findall(r'^\d+\.\s*\*\*([^*]+)\*\*:\s*(.+?)$', body, re.MULTILINE)
        return [{"label": lbl.strip(), "desc": desc.strip()[:200]} for lbl, desc in items]

    def parse_happy(text: str) -> list[dict]:
        m = re.search(r"^## 核心爽点.*?\n(.+?)(?=\n## |\Z)", text, re.DOTALL | re.MULTILINE)
        if not m: return []
        body = m.group(1).strip()
        items = re.findall(r'^\|\s*\d+\s*\|\s*([^|]+)\s*\|\s*([^|]+)\s*\|\s*([^|]+)\s*\|\s*([^|]+)\s*\|', body, re.MULTILINE)
        return [{"type": it[0].strip(), "trigger": it[1].strip(),
                 "snippet": it[2].strip()[:120], "shootability": it[3].strip()} for it in items]

    def parse_hooks(text: str) -> list[dict]:
        m = re.search(r"^## 核心钩子.*?\n(.+?)(?=\n## |\Z)", text, re.DOTALL | re.MULTILINE)
        if not m: return []
        body = m.group(1).strip()
        items = re.findall(r'^\d+\.\s*(.+?)$', body, re.MULTILINE)
        return [{"desc": i.strip()[:200]} for i in items]

    return {
        "conflicts": parse_conflicts(text),
        "happy_moments": parse_happy(text),
        "hooks": parse_hooks(text),
    }


def parse_primary_technique(src: Path) -> dict:
    """
    从 analysis_report.md 读取"中段主技法"节(与频段解耦)
    返回:{primary, secondary, rhythm_density, rhythm_pace}
    """
    out = {
        "primary": "情绪段落化",  # 默认值
        "secondary": [],
        "rhythm_density": "中等",
        "rhythm_pace": "允许停顿和留白",
    }
    try:
        text = src.read_text("utf-8")
    except Exception:
        return out

    m_primary = re.search(r"-\s*\*\*主技法\*\*:\s*([^\n]+)", text)
    m_secondary = re.search(r"-\s*\*\*备选技法\*\*:\s*([^\n]+)", text)
    m_density = re.search(r"-\s*\*\*密度倾向\*\*:\s*([^\n]+)", text)
    m_pace = re.search(r"-\s*\*\*节奏倾向\*\*:\s*([^\n]+)", text)

    if m_primary:
        out["primary"] = m_primary.group(1).strip()
    if m_secondary:
        sec = m_secondary.group(1).strip()
        # 去掉括号占位
        if sec and not sec.startswith("("):
            out["secondary"] = [s.strip() for s in re.split(r"[,,、]", sec) if s.strip()]
    if m_density:
        out["rhythm_density"] = m_density.group(1).strip()
    if m_pace:
        out["rhythm_pace"] = m_pace.group(1).strip()
    return out


def parse_episode_plan(src: Path) -> list[dict]:
    text = src.read_text("utf-8")
    plan = []
    # 匹配表头含"集号/集数"和"幕"的表格
    table_match = re.search(r'\|.*(?:集号|集数).*幕.*\n\|[-\s|]*\n(.+?)(?=\n##|\Z)', text, re.DOTALL)
    if not table_match: return plan

    # 解析表头,确定各列的索引(兼容7列和8列格式)
    header_match = re.search(r'\|.*(?:集号|集数).*幕.*', text)
    if not header_match: return plan
    header_cols = [c.strip() for c in header_match.group(0).split("|")]
    col_map = {}
    for idx, name in enumerate(header_cols):
        if '集' in name:   col_map['ep'] = idx
        elif name == '幕': col_map['act'] = idx
        elif '冲突' in name: col_map['conflict'] = idx
        elif '爽点' in name: col_map['happy'] = idx
        elif '情绪' in name or '结尾' in name: col_map['ending'] = idx
        elif '付费' in name: col_map['paywall'] = idx
        elif '钩' in name:  col_map['hook'] = idx

    rows = table_match.group(1).strip().split("\n")
    for row in rows:
        cols = [c.strip() for c in row.split("|")]
        if len(cols) < 5: continue

        ep_str = cols[col_map.get('ep', 1)].strip() if col_map.get('ep', 1) < len(cols) else ""
        act = cols[col_map.get('act', 2)].strip() if col_map.get('act', 2) < len(cols) else ""
        conflict = cols[col_map.get('conflict', 4)].strip() if col_map.get('conflict', 4) < len(cols) else ""
        happy_col = col_map.get('happy', 5)
        happy_type = cols[happy_col].strip() if happy_col < len(cols) else ""
        paywall_col = col_map.get('paywall', 6)
        hook_col = col_map.get('hook', 7)

        has_paywall = bool(re.search(r'[✅V✓]', cols[paywall_col] if paywall_col < len(cols) else ""))
        has_hook = bool(re.search(r'[✅V✓]', cols[hook_col] if hook_col < len(cols) else ""))
        has_big = bool(re.search(r'[✅V✓]', happy_type)) or "大高潮" in happy_type

        ep_num = re.sub(r'\D', '', ep_str)
        plan.append({
            "ep": ep_num or ep_str,
            "act": act,
            "has_hook": has_hook,
            "has_big_moment": has_big,
            "has_paywall": has_paywall,
            "conflict": conflict,
            "happy_type": happy_type,
        })
    return plan


# ══════════════════════════════════════════════
# 动态设计生成(v2.0 - 零硬编码)
# ══════════════════════════════════════════════

# 幕→冲突角度模板(三幕式骨架,通用)
_ACT_CONFLICT_TEMPLATES = {
    "一": {
        "label": "建立",
        "conflict_angles": ["起点", "初见", "觉醒", "触发"],
        "description_template": "角色登场+核心冲突起爆。不给观众任何过渡,直接扔进核心矛盾。",
        "scene_count_default": 2,
    },
    "二": {
        "label": "对抗",
        "conflict_angles": ["设局", "陷害", "反击", "暗战", "升级"],
        "description_template": "冲突升级,主角腹背受敌。每一集推进一个对抗回合。",
        "scene_count_default": 2,
    },
    "三": {
        "label": "高潮",
        "conflict_angles": ["翻盘", "正面对决", "揭露", "收网"],
        "description_template": "第一幕高潮。核心矛盾正面碰撞,释放最大爽感。",
        "scene_count_default": 2,
    },
}

# 爽点类型→标题关键词
_HAPPY_MOMENT_TITLES = {
    "打脸": "打脸",
    "身份": "身份",
    "实力": "碾压",
    "虐心": "拉扯",
    "甜宠": "偏爱",
    "复仇": "复仇",
    "碾压": "碾压",
    "逆袭": "逆袭",
    "揭露": "揭露",
    "打脸装逼": "打脸",
}


def _distribute_materials(
    conflicts: list[dict],
    happy_moments: list[dict],
    hooks: list[dict],
    num_episodes: int,
    plan: list[dict] | None = None,
) -> dict:
    """按三幕式把提取的素材分配到各集。
    返回 {ep_num: {conflict, happy_moment, hook}} 的映射表。
    优先级:has_big_moment 的集必分配爽点;must_have_hook 的集优先分配钩子。
    """
    distribution = {}

    # 核心冲突:主冲突贯穿全剧,副冲突在第二幕穿插
    main_conflict = conflicts[0] if conflicts else {"label": "未提取", "desc": "核心冲突待确认"}
    sub_conflict = conflicts[1] if len(conflicts) > 1 else None

    # 先建立 plan 查询表
    plan_map = {}
    if plan:
        for p in plan:
            plan_map[int(p["ep"])] = p

    # ── 第一步:确定哪些集需要爽点/钩子 ──
    happy_priority_eps = []  # has_big_moment 的集优先
    happy_regular_eps = []
    hook_priority_eps = []   # has_hook 的集优先
    hook_regular_eps = []

    for ep in range(1, num_episodes + 1):
        p = plan_map.get(ep, {})
        if p.get("has_big_moment"):
            happy_priority_eps.append(ep)
        else:
            happy_regular_eps.append(ep)
        if p.get("has_hook"):
            hook_priority_eps.append(ep)
        else:
            hook_regular_eps.append(ep)

    # ── 第二步:分配爽点 ──
    happy_assignment = {}
    happy_idx = 0
    # 优先分配给 has_big_moment 的集
    for ep in happy_priority_eps:
        if happy_idx < len(happy_moments):
            happy_assignment[ep] = happy_moments[happy_idx]
            happy_idx += 1
    # 剩余爽点均匀分配给普通集
    if happy_idx < len(happy_moments) and happy_regular_eps:
        interval = max(1, len(happy_regular_eps) // max(len(happy_moments) - happy_idx, 1))
        for i, ep in enumerate(happy_regular_eps):
            if happy_idx >= len(happy_moments):
                break
            if i % interval == 0 or ep == num_episodes:
                happy_assignment[ep] = happy_moments[happy_idx]
                happy_idx += 1

    # ── 第三步:分配钩子 ──
    hook_assignment = {}
    hook_idx = 0
    # 优先分配给 has_hook 的集
    for ep in hook_priority_eps:
        if hook_idx < len(hooks):
            hook_assignment[ep] = hooks[hook_idx]
            hook_idx += 1
    # 剩余钩子均匀分配
    if hook_idx < len(hooks) and hook_regular_eps:
        interval_h = max(1, len(hook_regular_eps) // max(len(hooks) - hook_idx, 1))
        for i, ep in enumerate(hook_regular_eps):
            if hook_idx >= len(hooks):
                break
            if i % interval_h == 0 or ep == num_episodes:
                hook_assignment[ep] = hooks[hook_idx]
                hook_idx += 1

    # ── 第四步:组装 distribution ──
    for ep in range(1, num_episodes + 1):
        entry = {"conflict": None, "happy_moment": None, "hook": None}

        # 冲突:优先用 plan 表格里的冲突(已从素材分配),否则回退到 main/sub 贯穿逻辑
        p = plan_map.get(ep, {})
        plan_conflict = p.get("conflict", "")
        if plan_conflict:
            entry["conflict"] = {"label": plan_conflict[:20], "desc": plan_conflict}
        elif ep <= 3:
            entry["conflict"] = main_conflict
        elif sub_conflict and ep > 3:
            entry["conflict"] = sub_conflict if ep % 2 == 0 else main_conflict
        else:
            entry["conflict"] = main_conflict

        if ep in happy_assignment:
            entry["happy_moment"] = happy_assignment[ep]
        elif p.get("happy_type"):
            entry["happy_moment"] = {"type": p["happy_type"], "context": ""}
        if ep in hook_assignment:
            entry["hook"] = hook_assignment[ep]

        distribution[ep] = entry

    return distribution


def _build_design_from_materials(
    ep_num: int,
    ep_info: dict,
    materials: dict,
    primary_technique: dict,
) -> dict:
    """从分配的素材 + 规则模板 动态生成一集设计JSON。不硬编码任何项目数据。"""
    act = ep_info["act"]
    act_tmpl = _ACT_CONFLICT_TEMPLATES.get(act, _ACT_CONFLICT_TEMPLATES["一"])
    angle = act_tmpl["conflict_angles"][(ep_num - 1) % len(act_tmpl["conflict_angles"])]

    # 核心冲突：取分配到的冲突
    conflict_data = materials.get("conflict")
    if conflict_data:
        conflict_label = conflict_data.get("label", "")
        conflict_desc = conflict_data.get("desc", "")
        # 如果 desc 以 "（angle）" 结尾,说明是上轮生成的产物,剥离
        if conflict_desc and not conflict_desc.endswith(f"（{angle}）"):
            core_conflict = conflict_desc
        elif conflict_label and not conflict_label.endswith(f"（{angle}）"):
            core_conflict = conflict_label
        else:
            core_conflict = angle
    else:
        core_conflict = angle

    # 爽点
    happy_data = materials.get("happy_moment")
    happy_moment = None
    if happy_data:
        happy_type = happy_data.get("type", "")
        happy_moment = _HAPPY_MOMENT_TITLES.get(happy_type, happy_type) + "爽"

    # 钩子
    hook_data = materials.get("hook")
    end_hook = None
    if hook_data:
        end_hook = hook_data.get("desc", hook_data.get("context", ""))[:60]

    # 标题：冲突角度 + 爽点关键词（老格式推导）
    title_parts = [angle]
    if happy_data:
        ht = _HAPPY_MOMENT_TITLES.get(happy_data.get("type", ""), "")
        if ht:
            title_parts.append(ht)
    title = "·".join(p for p in title_parts if p) or f"第{ep_num}集"

    # 必需场景:从冲突+钩子推断
    required_scenes = []
    if conflict_data:
        scene_hint = conflict_data.get("desc", "")[:30]
        if scene_hint:
            required_scenes.append(scene_hint)
    if hook_data:
        hook_hint = hook_data.get("desc", hook_data.get("context", ""))[:30]
        if hook_hint and hook_hint not in required_scenes:
            required_scenes.append(hook_hint)
    if not required_scenes:
        required_scenes = ["核心冲突场景"]

    # 场景数:幕默认 + 开场集特殊(不受 required_scenes 数量压低)
    scene_count = act_tmpl["scene_count_default"]
    if ep_num == 1:
        scene_count = 3  # 开场集3场景
    # 如果必需场景更多,以必需场景数为准(但不超过3)
    if len(required_scenes) > scene_count:
        scene_count = min(len(required_scenes), 3)

    # 描述:幕模板 + 素材特化
    desc = act_tmpl["description_template"]
    if happy_data:
        desc += f" 本集爽点:{happy_data.get('type', '待确认')}。"
    if hook_data:
        desc += f" 结尾钩子:{end_hook[:40]}。"

    design = {
        "ep": ep_num,
        "title": title,
        "act": act,
        "must_have_hook": ep_info["has_hook"],
        "has_big_moment": ep_info["has_big_moment"],
        "has_paywall": ep_info.get("has_paywall", False),
        "mid_act_technique": primary_technique.get("primary", "情绪段落化"),
        "rhythm_density": primary_technique.get("rhythm_density", "中等"),
        "rhythm_pace": primary_technique.get("rhythm_pace", "允许停顿和留白"),
        "scene_count_max": scene_count,
        "total_shots": (20, 30),
        "core_conflict": core_conflict,
        "happy_moment": happy_moment,
        "end_hook": end_hook,
        "required_scenes": required_scenes,
        "description": desc,
    }
    return design


def assign_beats(analysis: dict, plan: list[dict], primary_technique: dict = None) -> list[dict]:
    """从 analysis 素材 + plan 分集规划 动态生成每集设计。
    不再硬编码任何项目特定数据。v2.0。
    """
    if primary_technique is None:
        primary_technique = {"primary": "情绪段落化", "secondary": [], "rhythm_density": "中等", "rhythm_pace": "允许停顿和留白"}

    # 提取素材
    happy_moments = analysis.get("happy_moments", [])
    hooks = analysis.get("hooks", [])
    conflicts = analysis.get("conflicts", [])

    # 素材分配(传入 plan 以便优先分配)
    distribution = _distribute_materials(conflicts, happy_moments, hooks, len(plan), plan)

    # 逐集生成设计
    ep_designs = []
    for ep_info in plan:
        ep_num = int(ep_info["ep"])
        materials = distribution.get(ep_num, {})
        design = _build_design_from_materials(ep_num, ep_info, materials, primary_technique)
        ep_designs.append(design)

    return ep_designs


def write_designs(designs: list[dict]):
    DESIGN_DIR.mkdir(parents=True, exist_ok=True)
    for d in designs:
        ep = d["ep"]
        path = DESIGN_DIR / f"ep{ep:02d}_design.json"
        with open(path, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)
        print(f"  OK  ep{ep:02d}_design.json - {d['title']}")


# ── 入口 ──

def main():
    import json
    import argparse, sys as _sys
    _sys.stdout.reconfigure(encoding="utf-8")  # 强制UTF-8输出

    parser = argparse.ArgumentParser(description="每集设计文件生成器")
    parser.add_argument("--project", required=True,
                        help="项目目录路径,如 projects/rebirth-stepmom")
    args = parser.parse_args()

    project_dir = Path(args.project)
    if not project_dir.exists():
        print(f"ERROR: 项目目录不存在: {project_dir}")
        _sys.exit(1)
    _set_paths(project_dir)

    print("=" * 50)
    print("Episode Design Generator v2.0")
    print("=" * 50)

    print("\n[0/4] Checking narrative tone (C 通道门禁)...")
    tone_ok, tone_warn = _check_narrative_tone(SPEC)
    if not tone_ok:
        print(f"    [ERROR] {tone_warn}")
        _sys.exit(1)
    if tone_warn:
        print(f"    [WARN] {tone_warn}")
    else:
        print(f"    [OK] 调性已确认,可以开始生成设计")

    print("\n[1/4] Parsing analysis report...")
    analysis = parse_analysis(EXTRACTED)
    print(f"    Conflicts: {len(analysis['conflicts'])}"
          f"\n    Happy moments: {len(analysis['happy_moments'])}"
          f"\n    Hooks: {len(analysis['hooks'])}")

    print("\n[2/4] Parsing episode plan...")
    plan = parse_episode_plan(EP_PLAN)
    acts = sorted(set(p["act"] for p in plan))
    print(f"    Acts: {', '.join(acts)}, {len(plan)} episodes total")
    for a in acts:
        eps = [p["ep"] for p in plan if p["act"] == a]
        print(f"      Act {a}: EP{eps[0]}-EP{eps[-1]} ({len(eps)} episodes)")

    print("\n[2b/4] Reading primary technique from analysis...")
    primary_technique = parse_primary_technique(EXTRACTED)
    print(f"    主技法: {primary_technique['primary']}(备选: {', '.join(primary_technique['secondary']) or '无'})")
    print(f"    节奏: {primary_technique['rhythm_pace']} / 密度: {primary_technique['rhythm_density']}")

    print("\n[3/4] Generating designs from materials (v2.0 - dynamic)...")
    designs = assign_beats(analysis, plan, primary_technique)
    print(f"    Generated {len(designs)} design files")

    print("\n[4/4] Writing design files...")
    write_designs(designs)

    print(f"\n{'='*50}")
    print(f"Design files written to: {DESIGN_DIR}")
    print("每集设计文件包含: 标题 / 核心冲突 / 爽点 / 钩子 / 必需场景 / 描述")
    print("下一步: 按设计文件重写剧本, 每集只拍 '必需场景' 中的内容")
    print(f"{'='*50}")

    print("\nAct 1 Episode Designs:")
    print("-" * 60)
    for d in designs:
        hook = "[H]" if d["end_hook"] else "    "
        big = "[B]" if d["has_big_moment"] else "    "
        pay = "[P]" if d["has_paywall"] else "    "
        title = d["title"]
        scenes = d["scene_count_max"]
        conflict = d["core_conflict"]
        print(f"  ep{d['ep']:02d} {hook}{big}{pay} {title} | {scenes} scenes max | {conflict}")
    print("-" * 60)


if __name__ == "__main__":
    main()
