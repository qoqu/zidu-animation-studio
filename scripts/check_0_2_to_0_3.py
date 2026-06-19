"""Stage 0.2→0.3 反馈门禁 — v4.0 三层校验体系

v4.0 重新设计：
  第一层 结构骨架校验（FAIL 硬门禁）：5 条，beat 标签校验
  第二层 视觉可拍性校验（WARN 软门禁）：7 条，不阻塞
  第三层 节奏密度参考（INFO 纯信息）：6 条+，不拦截

用法：
  python scripts/check_0_2_to_0_3.py --project <项目目录> --episode <NN>

输出：
  source/_check_0_2_to_0_3_epNN.json
  stdout: 检查报告
"""
import argparse
import json
import re
import sys
from pathlib import Path
from datetime import datetime

# GBK 终端保护
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')

# 引入集中规则（9 条规则爆款实战标杆值）
from stage0_rules import (
    VISUAL_KEYWORDS, SHUANG_KEYWORDS, HOOK_KEYWORDS,
    word_count_max, visual_density_min, shuang_density_min, hook_density_min,
    solo_ratio_max, narration_ratio_max, char_count_max, scene_count_max,
    dialogue_max,
    fail_action_max, empty_shot_ratio_min,
    enabled_rules, STAGE0_RULES_VERSION,
)
from beat_tags import check_structure

# 让子进程 `python scripts/xxx.py` 也能找到 stage0_rules（cwd 不在 scripts/ 时）
_HERE = Path(__file__).parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))


def get_episode_duration(episode_path: Path) -> float:
    """从集元信息表读取 duration（秒）"""
    text = episode_path.read_text(encoding='utf-8')
    m = re.search(r'\|\s*duration\s*\|\s*([\d.]+)s?\s*\|', text)
    if m:
        return float(m.group(1))
    return 30.0  # 默认 30s


def count_scenes(episode_path: Path) -> int:
    """统计场景数：每段`场景：`行的场景代号去重数"""
    text = episode_path.read_text(encoding='utf-8')
    scenes = re.findall(r'\*\*场景\*\*[：:]\s*(\w+)', text)
    return len(set(scenes))


def count_dialogue_lines(episode_path: Path) -> int:
    """统计台词数：只数真正对话行（- 角色（时间）：对话 格式，排除 **字幕** 等元信息行）"""
    text = episode_path.read_text(encoding='utf-8')
    # 逐行扫描，隔离在 **对话** 段内
    lines = text.split('\n')
    in_dialogue_section = False
    count = 0
    for line in lines:
        stripped = line.strip()
        # **对话**： 或 - **对话**： 都算进入对话段
        # 注意：lstrip 不能用 '*-' 一起 strip（会 strip 掉 **）
        if re.match(r'^\s*[-*]?\s*\*\*对话\*\*\s*[：:]', stripped):
            in_dialogue_section = True
            continue
        # 遇到其他 **xxx** 标题（不在对话/旁白 列表内），退出对话段
        if in_dialogue_section:
            tags = ['**字幕**', '**音效', '**镜头语言', '**难度等级', '**画面时间轴', '**旁白**']
            if any(t in stripped for t in tags):
                in_dialogue_section = False
        if in_dialogue_section:
            # 真正对话行：- <角色>（<时间区间>）：对话 或 - <角色>（<时间区间>）: 对话
            # 角色名可能含空格（"执事 A"）和中文，用 [\S ]+ 允许一个空格
            if re.match(r'\s*[-*]\s*[\S ]+[（(][\d.\-]+\s*[-~]\s*[\d.\-]+\s*s?[）)]\s*[：:]\s*\S', line):
                count += 1
    return count


def count_narration_duration(episode_path: Path) -> float:
    """统计旁白时长（独角戏近似）"""
    text = episode_path.read_text(encoding='utf-8')
    # 找 **旁白**（字幕）下的时间区间
    pattern = r'\*\*旁白\*\*\s*[\uff08(]字幕[\uff09)]\s*[：:]?\s*\n((?:\s*[-*]\s*[^\n]+\n)+)'
    blocks = re.findall(pattern, text)
    total = 0.0
    for block in blocks:
        # 每条 "- 第一条（0.5-2.0s）：xxx"
        ranges = re.findall(r'[\(（]([\d.]+)\s*[-~]\s*([\d.]+)\s*s', block)
        for start, end in ranges:
            try:
                total += float(end) - float(start)
            except ValueError:
                pass
    return total


def count_dialogue_duration(episode_path: Path) -> float:
    """统计对话时长"""
    text = episode_path.read_text(encoding='utf-8')
    pattern = r'\*\*对话\*\*[：:]\s*\n((?:\s*[-*]\s*[^\n]+\n)+)'
    blocks = re.findall(pattern, text)
    total = 0.0
    for block in blocks:
        ranges = re.findall(r'[\(（]([\d.]+)\s*[-~]\s*([\d.]+)\s*s', block)
        for start, end in ranges:
            try:
                total += float(end) - float(start)
            except ValueError:
                pass
    return total


def count_total_chars(episode_path: Path) -> int:
    """统计剧本正文字数（只数剧本内容，排除元信息表/markdown格式标记）

    v3.2.3 修复：之前统计整个文件字符（含元信息表、格式符号），导致虚高。
    现在只统计剧本正文：去掉文件头部的 markdown 元信息表格、标题行、
    空行、纯格式符号（|, -, *, #, >等）。
    """
    text = episode_path.read_text(encoding='utf-8')
    lines = text.split('\n')
    # 跳过 markdown 元信息区（文件开头的 --- ... --- 块或 | key | value | 表格）
    in_frontmatter = False
    in_table = False
    char_count = 0
    for line in lines:
        stripped = line.strip()
        # 跳过 YAML frontmatter
        if stripped == '---':
            in_frontmatter = not in_frontmatter
            continue
        if in_frontmatter:
            continue
        # 跳过 markdown 表格行（| key | value | 格式）
        if stripped.startswith('|') and stripped.endswith('|'):
            in_table = True
            continue
        # 表格分隔行
        if re.match(r'^\|[-\s|:]+\|$', stripped):
            continue
        # 跳过纯标题行（# 开头，没有正文内容）
        if re.match(r'^#+\s+', stripped) and len(stripped) < 50:
            continue
        # 跳过空行
        if not stripped:
            continue
        # 统计非空白字符，但去掉 markdown 格式符号
        clean = re.sub(r'[#*|>\-]', '', stripped)
        char_count += len([c for c in clean if c.strip()])
    return char_count


def count_visual_density(episode_path: Path) -> dict:
    """统计视觉化密度（v3.2 关键词从 stage0_rules.VISUAL_KEYWORDS 统一读取）

    返回 4 维分类数 + 总数 + 详情
    """
    text = episode_path.read_text(encoding='utf-8')
    details = {}
    total = 0
    for cat, pat in VISUAL_KEYWORDS.items():
        hits = len(re.findall(pat, text))
        details[cat] = hits
        total += hits
    return {"total": total, "details": details}


def count_shuang_density(episode_path: Path) -> dict:
    """统计爽点密度（v3.2 关键词从 stage0_rules.SHUANG_KEYWORDS 统一读取）

    返回 5 维分类数 + 总数 + 详情
    """
    text = episode_path.read_text(encoding='utf-8')
    details = {}
    total = 0
    for cat, pat in SHUANG_KEYWORDS.items():
        hits = len(re.findall(pat, text))
        details[cat] = hits
        total += hits
    return {"total": total, "details": details}


def count_hook_density(episode_path: Path) -> dict:
    """统计钩子密度（v3.2 关键词从 stage0_rules.HOOK_KEYWORDS 统一读取）

    返回 4 维分类数 + 总数 + 详情
    """
    text = episode_path.read_text(encoding='utf-8')
    details = {}
    total = 0
    for cat, pat in HOOK_KEYWORDS.items():
        hits = len(re.findall(pat, text))
        details[cat] = hits
        total += hits
    return {"total": total, "details": details}


def check_design_scene_count(episode_path: Path, duration: float) -> dict:
    """设计规则 1：场景数（v3.2 阈值从 stage0_rules.scene_count_max 查）"""
    count = count_scenes(episode_path)
    limit = scene_count_max(duration)
    passed = count <= limit
    return {
        'name': '场景数',
        'standard': f'{int(duration)}s 集 ≤{limit} 场景（stage0_rules v{STAGE0_RULES_VERSION}）',
        'value': count,
        'unit': '个',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': f'{count} 个场景（限 {limit}）' if passed else f'{count} 个场景，超出 {limit}',
        'category': 'design',
        'blocking': True
    }


def _detect_technique(episode_path: Path) -> str:
    """从元信息表读主技法"""
    text = episode_path.read_text(encoding='utf-8')
    m = re.search(r'\|\s*technique\s*\|\s*([^\n|]+)\s*\|', text)
    if m:
        return m.group(1).strip()
    return '未指定'


def check_design_solo_ratio(episode_path: Path, duration: float) -> dict:
    """设计规则 2：独角戏占比（v3.2.1 阈值从 stage0_rules.solo_ratio_max 查）

    阈值按主技法分档（v3.2.1 自渡拍板）：
      内驱式≤100% / 对话式≤30% / 能力展示≤60% / 场景递进≤40%
    未指定技法时按档位退化（30s 50% / 60s 40% / 长集 40%）
    """
    narration = count_narration_duration(episode_path)
    technique = _detect_technique(episode_path)
    tech_limit = solo_ratio_max(technique, duration)
    ratio = narration / duration if duration > 0 else 0
    passed = ratio <= tech_limit
    return {
        'name': '独角戏占比',
        'standard': f'{technique} 技法 ≤{int(tech_limit*100)}%（stage0_rules）',
        'value': f'{ratio*100:.1f}%',
        'unit': '',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': f'旁白 {narration:.1f}s / 总 {duration:.1f}s = {ratio*100:.1f}%（{technique} ≤{int(tech_limit*100)}%）' if passed else f'旁白 {narration:.1f}s / 总 {duration:.1f}s = {ratio*100:.1f}%，超出 {technique} ≤{int(tech_limit*100)}%',
        'category': 'design',
        'blocking': True
    }


def check_design_word_count(episode_path: Path, duration: float) -> dict:
    """设计规则 0：字数（v3.2.1 阈值从 stage0_rules.word_count_max 查）

    30s 集 ≤700 字 / 60s 集 ≤1500 字 / 长集 ≤1500 字
    """
    count = count_total_chars(episode_path)
    limit = word_count_max(duration)
    passed = count <= limit
    return {
        'name': '字数',
        'standard': f'{int(duration)}s 集 ≤{limit} 字（stage0_rules v{STAGE0_RULES_VERSION}）',
        'value': count,
        'unit': '字',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': f'{count} 字（限 {limit}）' if passed else f'{count} 字，超出 {limit}',
        'category': 'design',
        'blocking': True
    }


def check_design_visual_density(episode_path: Path, duration: float) -> dict:
    """设计规则 8：视觉化密度（v3.2 阈值从 stage0_rules.visual_density_min 查）"""
    vis = count_visual_density(episode_path)
    total = vis['total']
    limit = visual_density_min(duration)
    passed = total >= limit
    return {
        'name': '视觉化密度',
        'standard': f'{int(duration)}s 集 ≥{limit} 关键词命中（stage0_rules）',
        'value': total,
        'unit': '关键词',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': f'{total} 个关键词（{vis["details"]}）≥{limit}' if passed else f'{total} 个关键词（{vis["details"]}），不足 {limit}',
        'category': 'design',
        'blocking': True
    }


def check_design_shuang_density(episode_path: Path, duration: float) -> dict:
    """设计规则 9：爽点密度（v3.2.1 阈值从 stage0_rules.shuang_density_min 查，跨档统一 ≥3）"""
    shuang = count_shuang_density(episode_path)
    total = shuang['total']
    limit = shuang_density_min(duration)  # v3.2.1 跨档统一
    passed = total >= limit
    # 顺手读 act 只为 detail 标注
    text = episode_path.read_text(encoding='utf-8')
    act_m = re.search(r'\|\s*act\s*\|\s*([^\n|]+)\s*\|', text)
    act = act_m.group(1).strip() if act_m else 'setup'
    return {
        'name': '爽点密度',
        'standard': f'{int(duration)}s 集 ≥{limit} 关键词（stage0_rules v{STAGE0_RULES_VERSION}，跨档统一）',
        'value': total,
        'unit': '关键词',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': f'{total} 个爽点（{shuang["details"]}）≥{limit}（{act} 幕）' if passed else f'{total} 个爽点（{shuang["details"]}），不足 {limit}（{act} 幕）',
        'category': 'design',
        'blocking': True
    }


def check_design_hook_density(episode_path: Path, duration: float) -> dict:
    """设计规则 10：钩子密度（v3.2 阈值从 stage0_rules.hook_density_min 查）"""
    hook = count_hook_density(episode_path)
    total = hook['total']
    limit = hook_density_min(duration)
    passed = total >= limit
    return {
        'name': '钩子密度',
        'standard': f'{int(duration)}s 集 ≥{limit} 关键词命中（stage0_rules）',
        'value': total,
        'unit': '关键词',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': f'{total} 个钩子（{hook["details"]}）≥{limit}' if passed else f'{total} 个钩子（{hook["details"]}），不足 {limit}',
        'category': 'design',
        'blocking': True
    }


def check_design_dialogue_count(episode_path: Path, duration: float) -> dict:
    """设计规则 3：台词数（v3.2.1 阈值从 stage0_rules.dialogue_max 查）

    30s 集 ≤50 句 / 60s 集 ≤30 句 / 长集 ≤30 句
    """
    count = count_dialogue_lines(episode_path)
    limit = dialogue_max(duration)
    passed = count <= limit
    return {
        'name': '台词数',
        'standard': f'{int(duration)}s 集 ≤{limit} 句（stage0_rules v{STAGE0_RULES_VERSION}）',
        'value': count,
        'unit': '句',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': f'{count} 句（限 {limit}）' if passed else f'{count} 句，超出 {limit}',
        'category': 'design',
        'blocking': True
    }


def check_design_core_conflict(episode_path: Path) -> dict:
    """设计规则 4：核心冲突（v3.1 兼容 satisfying_point / 故事梗概）"""
    text = episode_path.read_text(encoding='utf-8')
    has_conflict = bool(re.search(r'\|\s*core_conflict\s*\|', text, re.I)) or \
                   bool(re.search(r'\|\s*satisfying_point\s*\|', text, re.I)) or \
                   bool(re.search(r'核心冲突[：:]', text)) or \
                   bool(re.search(r'核心冲突线', text)) or \
                   bool(re.search(r'##\s*核心冲突', text, re.M)) or \
                   bool(re.search(r'##\s*故事梗概', text, re.M))
    return {
        'name': '核心冲突',
        'standard': '每集 1 个核心冲突（兼容 satisfying_point / 故事梗概）',
        'value': 'present' if has_conflict else 'missing',
        'unit': '',
        'passed': has_conflict,
        'severity': 'FAIL' if not has_conflict else 'INFO',
        'detail': '剧本已设计核心冲突' if has_conflict else '剧本未提及核心冲突或 satisfying_point',
        'category': 'design',
        'blocking': True
    }


def check_design_hook(episode_path: Path) -> dict:
    """设计规则 5：钩子（每集末尾）"""
    text = episode_path.read_text(encoding='utf-8')
    has_hook = bool(re.search(r'\|\s*hook\s*\|', text)) or \
               bool(re.search(r'钩子', text))
    return {
        'name': '钩子',
        'standard': '每集末尾有钩子',
        'value': 'present' if has_hook else 'missing',
        'unit': '',
        'passed': has_hook,
        'severity': 'FAIL' if not has_hook else 'INFO',
        'detail': '剧本已设钩子' if has_hook else '剧本未设钩子',
        'category': 'design',
        'blocking': True
    }


def check_design_metadata(episode_path: Path) -> dict:
    """设计规则 6：design.json 完整（v3.1 兼容 satisfying_point 代 core_conflict）"""
    text = episode_path.read_text(encoding='utf-8')
    # 必填字段：act / has_paywall / title
    # core_conflict 或 satisfying_point 二选一
    required_strict = ['act', 'has_paywall', 'title']
    required_optional = [('core_conflict', 'satisfying_point')]
    missing = []
    for f in required_strict:
        if not re.search(r'\|\s*' + f + r'\s*\|', text, re.I):
            if not re.search(r'[\s\W]' + f + r'\s*[:：]', text):
                missing.append(f)
    for primary, alt in required_optional:
        has_p = bool(re.search(r'\|\s*' + primary + r'\s*\|', text, re.I))
        has_a = bool(re.search(r'\|\s*' + alt + r'\s*\|', text, re.I))
        if not (has_p or has_a):
            missing.append(f'{primary}/{alt}')
    passed = len(missing) == 0
    return {
        'name': 'design.json 完整',
        'standard': 'act/has_paywall/title + (core_conflict 或 satisfying_point) 字段齐全',
        'value': 'present' if passed else f'missing: {missing}',
        'unit': '',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': '必填字段齐全' if passed else f'缺字段: {", ".join(missing)}',
        'category': 'design',
        'blocking': True
    }


def check_design_paywall(episode_path: Path) -> dict:
    """设计规则 7：付费集判定（has_paywall 显式标记）"""
    text = episode_path.read_text(encoding='utf-8')
    m = re.search(r'\|\s*has_paywall\s*\|\s*(\w+)\s*\|', text)
    if m:
        val = m.group(1).lower()
        passed = val in ('true', 'false')
        return {
            'name': '付费集判定',
            'standard': 'has_paywall 显式 true/false',
            'value': val,
            'unit': '',
            'passed': passed,
            'severity': 'WARN' if not passed else 'INFO',
            'detail': f'has_paywall={val}' if passed else f'has_paywall={val}（非法值，不拦截）',
            'category': 'visual',
            'blocking': False
        }
    return {
        'name': '付费集判定',
        'standard': 'has_paywall 显式 true/false',
        'value': 'missing',
        'unit': '',
        'passed': False,
        'severity': 'WARN',
        'detail': 'has_paywall 字段缺失（不拦截）',
        'category': 'visual',
        'blocking': False
    }


def count_chars_per_shot(episode_path: Path) -> list:
    """生产规则：每段角色数（找"角色："行）"""
    text = episode_path.read_text(encoding='utf-8')
    # 找每段"角色："后的内容
    pattern = r'\*\*角色\*\*[：:]\s*([^\n]+)'
    matches = re.findall(pattern, text)
    char_counts = []
    for m in matches:
        # 用"+"或"、"分隔
        chars = re.split(r'[+、，,和与及]', m)
        chars = [c.strip() for c in chars if c.strip() and c.strip() not in ('（远景）', '（跟随在侧）')]
        char_counts.append(len(chars))
    return char_counts


def find_difficulty_levels(episode_path: Path) -> dict:
    """找 ❌/⚠️/✅ 难度等级动作"""
    text = episode_path.read_text(encoding='utf-8')
    fail = len(re.findall(r'难度等级[：:]\s*❌', text))
    warn = len(re.findall(r'难度等级[：:]\s*⚠️', text))
    return {'fail': fail, 'warn': warn}


def check_production_chars_per_shot(episode_path: Path) -> dict:
    """生产规则 1：同镜角色数 ≤2"""
    counts = count_chars_per_shot(episode_path)
    over = [c for c in counts if c > 2]
    passed = len(over) == 0
    return {
        'name': '同镜角色数',
        'standard': '≤2 角色/镜',
        'value': f'max {max(counts) if counts else 0}',
        'unit': '',
        'passed': passed,
        'severity': 'WARN' if not passed else 'INFO',
        'detail': f'共 {len(counts)} 段，每段角色数 {counts}' if passed else f'{len(over)} 段超 2 角色',
        'category': 'production',
        'blocking': False
    }


def check_production_fail_actions(episode_path: Path) -> dict:
    """生产规则 2：❌ 等级动作（必改写，v3.2.2 阈值从 stage0_rules.fail_action_max 查）"""
    diff = find_difficulty_levels(episode_path)
    limit = fail_action_max()
    return {
        'name': '❌ 等级动作',
        'standard': f'必改写（<= {limit} 个，stage0_rules v{STAGE0_RULES_VERSION}）',
        'value': diff['fail'],
        'unit': '个',
        'passed': diff['fail'] <= limit,
        'severity': 'WARN' if diff['fail'] > limit else 'INFO',
        'detail': f'无 ❌ 动作' if diff['fail'] == 0 else f'{diff["fail"]} 个 ❌ 动作待改写（限 {limit}）',
        'category': 'production',
        'blocking': False
    }


def check_production_warn_actions(episode_path: Path) -> dict:
    """生产规则 3：⚠️ 等级动作（必拆解）"""
    diff = find_difficulty_levels(episode_path)
    return {
        'name': '⚠️ 等级动作',
        'standard': '必拆解',
        'value': diff['warn'],
        'unit': '个',
        'passed': diff['warn'] == 0,
        'severity': 'WARN' if diff['warn'] > 0 else 'INFO',
        'detail': f'无 ⚠️ 动作' if diff['warn'] == 0 else f'{diff["warn"]} 个 ⚠️ 动作需拆解方案',
        'category': 'production',
        'blocking': False
    }


def check_production_camera_complexity(episode_path: Path) -> dict:
    """生产规则 4：运镜复杂度 中等"""
    text = episode_path.read_text(encoding='utf-8')
    # 统计 EWS/WS/MS/CU/ECU 等镜头
    complex_cams = ['ECU', '手柄', '旋转', '推拉', '无人机', '轨道', '航拍']
    hits = sum(1 for c in complex_cams if c in text)
    passed = hits <= 1
    return {
        'name': '运镜复杂度',
        'standard': '中等（避免高复杂度镜头）',
        'value': f'{hits} 个高复杂度关键词',
        'unit': '',
        'passed': passed,
        'severity': 'WARN' if not passed else 'INFO',
        'detail': f'未检出高复杂度运镜' if passed else f'检出 {hits} 个高复杂度运镜，建议简化',
        'category': 'production',
        'blocking': False
    }


def check_production_physical_interactions(episode_path: Path) -> dict:
    """生产规则 5：关键物理交互（流体/多人同步）"""
    text = episode_path.read_text(encoding='utf-8')
    # 只在"画面"或"动作"段中匹配，避开元信息/规则说明区
    physical_keywords = ['喷火', '喷水', '水花', '飞溅', '爆炸', '流血', '斗法', '混战', '对打', '飞剑']  # 移除'烟雾'/'多人同步'等高频误识别
    hits = [k for k in physical_keywords if k in text]
    return {
        'name': '关键物理交互',
        'standard': '必规避（流体/多人同步）',
        'value': f'{len(hits)} 个',
        'unit': '',
        'passed': len(hits) == 0,
        'severity': 'WARN' if hits else 'INFO',
        'detail': '未检出关键物理交互' if not hits else f'检出: {", ".join(hits)}',
        'category': 'production',
        'blocking': False
    }


def check_production_empty_shot_ratio(episode_path: Path, duration: float = 30.0) -> dict:
    """生产规则 6：空镜率（v3.2.2 阈值从 stage0_rules.empty_shot_ratio_min 查，按主技法分档）"""
    text = episode_path.read_text(encoding='utf-8')
    # 找空镜相关
    empty_count = len(re.findall(r'空镜', text))
    # 找段数（#### SHxx_xx 标题）
    shot_count = len(re.findall(r'^###\s+SH\d+_\d+', text, re.M))
    ratio = empty_count / shot_count if shot_count > 0 else 0
    # 按主技法查下限
    technique = _detect_technique(episode_path)
    tech_min = empty_shot_ratio_min(technique, duration)
    passed = ratio >= tech_min
    return {
        'name': '空镜率',
        'standard': f'{technique} 技法 ≥{int(tech_min*100)}%（stage0_rules v{STAGE0_RULES_VERSION}）',
        'value': f'{ratio*100:.1f}%',
        'unit': '',
        'passed': passed,
        'severity': 'WARN' if not passed else 'INFO',
        'detail': f'空镜 {empty_count} / 总段数 {shot_count} = {ratio*100:.1f}% ≥{int(tech_min*100)}%' if passed else f'空镜率 {ratio*100:.1f}%，不足 {technique} ≥{int(tech_min*100)}%',
        'category': 'production',
        'blocking': False
    }


def main():
    ap = argparse.ArgumentParser(description='Stage 0.2→0.3 反馈门禁 — v4.0 三层校验体系')
    ap.add_argument('--project', default='.', help='项目目录')
    ap.add_argument('--episode', default='01', help='集号（如 01）')
    args = ap.parse_args()

    project_dir = Path(args.project)
    if not project_dir.exists():
        print(f'❌ 项目目录不存在: {project_dir}', file=sys.stderr)
        sys.exit(1)

    matches = list(project_dir.glob(f'source/episodes/第{args.episode}集_*.md'))
    if not matches:
        print(f'❌ 剧本文件不存在: source/episodes/第{args.episode}集_*.md', file=sys.stderr)
        sys.exit(1)
    episode_path = matches[0]

    duration = get_episode_duration(episode_path)

    # ============================================================
    # 第一层：结构骨架校验（FAIL 硬门禁）— beat_tags.py
    # ============================================================
    structure_result = check_structure(episode_path)
    structure_checks = structure_result['checks']

    # ============================================================
    # 第二层：视觉可拍性校验（WARN 软门禁，不阻塞）
    # ============================================================
    visual_checks = [
        check_design_visual_density(episode_path, duration),
        check_production_fail_actions(episode_path),
        check_production_warn_actions(episode_path),
        check_production_chars_per_shot(episode_path),
        check_production_camera_complexity(episode_path),
        check_production_physical_interactions(episode_path),
        check_production_empty_shot_ratio(episode_path, duration),
        check_design_core_conflict(episode_path),
        check_design_hook(episode_path),
        check_design_metadata(episode_path),
        check_design_paywall(episode_path),
    ]

    # ============================================================
    # 第三层：节奏密度参考（INFO 纯信息，不拦截）
    # ============================================================
    reference_checks = [
        check_design_word_count(episode_path, duration),
        check_design_scene_count(episode_path, duration),
        check_design_solo_ratio(episode_path, duration),
        check_design_dialogue_count(episode_path, duration),
        check_design_shuang_density(episode_path, duration),
        check_design_hook_density(episode_path, duration),
    ]

    structure_fails = sum(1 for c in structure_checks if not c['passed'] and c['severity'] == 'FAIL')
    visual_warns = sum(1 for c in visual_checks if not c['passed'] and c['severity'] == 'WARN')
    reference_infos = sum(1 for c in reference_checks if not c['passed'])

    report = {
        'stage': '0.2→0.3',
        'name': '三层校验反馈门禁',
        'version': 'v4.0',
        'timestamp': datetime.now().isoformat(),
        'project': str(project_dir),
        'episode': args.episode,
        'episode_file': str(episode_path),
        'duration': duration,
        'layer1_structure': structure_checks,
        'layer2_visual': visual_checks,
        'layer3_reference': reference_checks,
        'structure_fails': structure_fails,
        'visual_warns': visual_warns,
        'reference_infos': reference_infos,
        'beats_found': structure_result['beats'],
        'shot_order': structure_result['shot_order'],
        'passed': structure_fails == 0,
        'next_stage': '0.3 剧本编写' if structure_fails == 0 else '0.2 分集规划修改（补 beat 标签）',
        'rule_version': f'stage0_rules v{STAGE0_RULES_VERSION} + beat_tags',
        'enabled_rules': enabled_rules('0.2_to_0.3'),
    }

    # 落盘
    source_dir = project_dir / 'source'
    source_dir.mkdir(parents=True, exist_ok=True)
    out_path = source_dir / f'_check_0_2_to_0_3_ep{args.episode}.json'
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    # 打印
    print(f"\n=== Stage 0.2→0.3 三层校验 (v4.0) ===")
    print(f"剧本: {episode_path.name}（{duration}s）")

    print(f"\n【第一层 结构骨架校验】（FAIL 阻塞）：")
    for c in structure_checks:
        icon = '✓' if c['passed'] else '✗'
        print(f"  {icon} [{c['severity']}] {c['name']}: {c['detail']}")

    print(f"\n【第二层 视觉可拍性校验】（WARN 不阻塞）：")
    for c in visual_checks:
        icon = '✓' if c['passed'] else '⚠'
        print(f"  {icon} [{c['severity']}] {c['name']}: {c['detail']}")

    print(f"\n【第三层 节奏密度参考】（INFO 不拦截）：")
    for c in reference_checks:
        icon = '✓' if c['passed'] else '○'
        print(f"  {icon} [{c['severity']}] {c['name']}: {c['detail']}")

    print(f"\n报告: {out_path}")
    print(f"总结: {structure_fails} 结构 FAIL（阻塞） / {visual_warns} 视觉 WARN（不阻塞） / {reference_infos} 参考超限（不拦截）")
    print(f"建议: {'进 0.3 剧本编写' if structure_fails == 0 else '退回 0.2 补 beat 标签'}")

    sys.exit(0 if structure_fails == 0 else 1)


if __name__ == '__main__':
    main()
