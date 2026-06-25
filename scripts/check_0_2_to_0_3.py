"""Stage 0.2→0.3 反馈门禁 — v4.0 三层校验体系

v4.0 重新设计：
  第一层 结构骨架校验（FAIL 硬门禁）：4 条，beat 标签校验（v4.0.28 去掉体裁特异的打脸循环）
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
    """从最后一个 SH 镜头的时间戳推算 duration（秒）
    
    如 SH03_18（115-120s） -> 120
    """
    text = episode_path.read_text(encoding='utf-8')
    # 找所有 SH 镜头行的时间区间
    ranges = re.findall(r'[（(]\s*(\d+)\s*[-~]\s*(\d+)\s*s', text)
    if ranges:
        # 取最后一个时间段的止秒
        return float(ranges[-1][1])
    return 90.0  # 回退默认90s


def count_scenes(episode_path: Path) -> int:
    """统计场景数：数 `### 场景N：` 标题行"""
    text = episode_path.read_text(encoding='utf-8')
    scenes = re.findall(r'^###\s+场景\d+', text, re.MULTILINE)
    return len(scenes)


def count_dialogue_lines(episode_path: Path) -> int:
    """统计台词数：数 `角色名：台词` 格式的行，排除 `【独白】` 和镜头描述行"""
    text = episode_path.read_text(encoding='utf-8')
    lines = text.split('\n')
    count = 0
    for line in lines:
        stripped = line.strip()
        # 匹配 `角色名：` 开头且不是独白不是镜头描述的行
        # 角色名是中文名（2-4个中文字），后面跟中文冒号
        if re.match(r'^[\u4e00-\u9fff]{2,4}[：:]\s*\S', stripped):
            # 排除 `【独白】` 段落（虽然独白是 `【独白】` 开头不是角色名开头）
            # 排除 `▲` 开头的镜头行
            count += 1
    return count


def count_narration_duration(episode_path: Path) -> float:
    """统计旁白时长（独角戏近似）"""
    text = episode_path.read_text(encoding='utf-8')
    # 找 `【独白】` 段落，按该镜时间区间估算
    # 每个 `【独白】` 行属于前一个 SH 镜头，取该镜的时长
    total = 0.0
    # 先找所有 SH 镜头行的时间区间
    shot_ranges = re.findall(r'###\s+SH\d+_\d+\s*\((\d+)\s*-\s*(\d+)s\)', text)
    # 找所有【独白】行，数个数
    mono_count = len(re.findall(r'【独白】', text))
    if shot_ranges and mono_count > 0:
        # 取每个独白约占最后那个镜头的时长
        # 简单估：按比例分配
        total_duration = sum(int(e)-int(s) for s, e in shot_ranges)
        total_shots = len(shot_ranges)
        # 假设独白散布在各镜中，每段独白约占镜头的50%
        avg_per = total_duration / total_shots * 0.5 if total_shots > 0 else 1.5
        total = mono_count * avg_per
    return total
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


def load_asset_scene_names(project_dir: Path) -> list[str]:
    """从 source/source.md 读取合法场景资产名列表"""
    path = project_dir / "source" / "source.md"
    if not path.exists():
        return []
    names = []
    for m in re.finditer(r"^-\s+S\d+\s+(.+?)$", path.read_text("utf-8"), re.MULTILINE):
        name = m.group(1).strip()
        name = re.sub(r"\s*\[.*?\]\s*$", "", name).strip()
        if name:
            names.append(name)
    return names


def check_scene_names_against_assets(episode_path: Path, project_dir: Path) -> dict:
    """校验剧本中所有场景名是否在 source.md 资产清单中"""
    valid_names = load_asset_scene_names(project_dir)
    if not valid_names:
        return {
            'name': '场景名资产校验',
            'standard': '场景名必须来自 source.md 场景资产清单',
            'value': '无资产清单',
            'passed': True,  # 无清单时不拦截
            'severity': 'WARN',
            'detail': '未找到 source/source.md 场景资产清单，跳过校验',
            'category': 'visual',
            'blocking': False
        }

    text = episode_path.read_text(encoding="utf-8")
    scene_names_in_script = re.findall(r"^###\s+场景\d+[：:](.+)$", text, re.MULTILINE)
    bad_names = []
    for name in scene_names_in_script:
        name = name.strip()
        # 检查是否匹配任何一个合法场景名（前缀匹配即可，允许细微差异）
        matched = any(name in v or v in name for v in valid_names)
        if not matched:
            bad_names.append(name)

    passed = len(bad_names) == 0
    detail = f"剧本场景: {scene_names_in_script} | 资产场景: {valid_names[:6]}..." if bad_names else f"全部 {len(scene_names_in_script)} 个场景名匹配资产清单"
    if bad_names:
        detail = f"自创场景名（不在资产清单中）: {', '.join(bad_names)}。合法场景名如：{', '.join(valid_names[:6])}"
    return {
        'name': '场景名资产校验',
        'standard': '场景名必须来自 source.md 场景资产清单',
        'value': f"{'✓' if passed else '✗'} {len(scene_names_in_script)} 场景",
        'passed': passed,
        'severity': 'WARN',
        'detail': detail,
        'category': 'visual',
        'blocking': False
    }


def check_design_scene_count(episode_path: Path, duration: float) -> dict:
    """参考规则：场景数（v4.0.8 永远 INFO，不分档）"""
    count = count_scenes(episode_path)
    limit = scene_count_max(duration)
    passed = count <= limit
    return {
        'name': '场景数',
        'standard': f'≤{limit} 场景（stage0_rules v{STAGE0_RULES_VERSION} 统一参考值）',
        'value': count,
        'unit': '个',
        'passed': passed,
        'severity': 'INFO',  # v4.0.8: 参考值永远 INFO，不阻塞
        'detail': f'{count} 个场景（参考 {limit}）' if passed else f'{count} 个场景，超参考 {limit}',
        'category': 'design',
        'blocking': False
    }


def _detect_technique(episode_path: Path) -> str:
    """从元信息表读主技法"""
    text = episode_path.read_text(encoding='utf-8')
    m = re.search(r'\|\s*technique\s*\|\s*([^\n|]+)\s*\|', text)
    if m:
        return m.group(1).strip()
    return '未指定'


def check_design_solo_ratio(episode_path: Path, duration: float) -> dict:
    """参考规则：独角戏占比（v4.0.8 永远 INFO，按主技法分档保留真实逻辑）

    阈值按主技法分档（v3.2.1 自渡拍板）：
      内驱式≤100% / 对话式≤30% / 能力展示≤60% / 场景递进≤40%
    v4.0.8 技法未指定时统一退化 40%。
    """
    narration = count_narration_duration(episode_path)
    technique = _detect_technique(episode_path)
    tech_limit = solo_ratio_max(technique, duration)
    ratio = narration / duration if duration > 0 else 0
    passed = ratio <= tech_limit
    return {
        'name': '独角戏占比',
        'standard': f'{technique} 技法 ≤{int(tech_limit*100)}%（stage0_rules v{STAGE0_RULES_VERSION}）',
        'value': f'{ratio*100:.1f}%',
        'unit': '',
        'passed': passed,
        'severity': 'INFO',  # v4.0.8: 参考值永远 INFO，不阻塞
        'detail': f'旁白 {narration:.1f}s / 总 {duration:.1f}s = {ratio*100:.1f}%（{technique} ≤{int(tech_limit*100)}%）' if passed else f'旁白 {narration:.1f}s / 总 {duration:.1f}s = {ratio*100:.1f}%，超参考 {technique} ≤{int(tech_limit*100)}%',
        'category': 'design',
        'blocking': False
    }


def check_design_word_count(episode_path: Path, duration: float) -> dict:
    """参考规则：字数（v4.0.8 永远 INFO，统一参考值 1000）"""
    count = count_total_chars(episode_path)
    limit = word_count_max(duration)
    passed = count <= limit
    return {
        'name': '字数',
        'standard': f'≤{limit} 字（stage0_rules v{STAGE0_RULES_VERSION} 统一参考值）',
        'value': count,
        'unit': '字',
        'passed': passed,
        'severity': 'INFO',  # v4.0.8: 参考值永远 INFO，不阻塞
        'detail': f'{count} 字（参考 {limit}）' if passed else f'{count} 字，超参考 {limit}',
        'category': 'design',
        'blocking': False
    }


def check_design_visual_density(episode_path: Path, duration: float) -> dict:
    """设计规则 8：视觉化密度（v4.0.8 视觉可拍性 WARN，保留但不阻塞）

    视觉化密度是 v4.0 第二层视觉可拍性，保留视觉化要求但不阻塞（模型能力边界）。
    """
    vis = count_visual_density(episode_path)
    total = vis['total']
    limit = visual_density_min(duration)
    passed = total >= limit
    return {
        'name': '视觉化密度',
        'standard': f'≥{limit} 关键词命中（stage0_rules v{STAGE0_RULES_VERSION} 统一参考）',
        'value': total,
        'unit': '关键词',
        'passed': passed,
        'severity': 'WARN' if not passed else 'INFO',  # v4.0.8: 修反逻辑，失败时 WARN 不阻塞
        'detail': f'{total} 个关键词（{vis["details"]}）≥{limit}' if passed else f'{total} 个关键词（{vis["details"]}），不足参考 {limit}',
        'category': 'visual',
        'blocking': False
    }


def check_design_shuang_density(episode_path: Path, duration: float) -> dict:
    """参考规则：爽点密度（v4.0.8 永远 INFO，统一参考值 ≥3）"""
    shuang = count_shuang_density(episode_path)
    total = shuang['total']
    limit = shuang_density_min(duration)  # v4.0.8 统一参考值
    passed = total >= limit
    # 顺手读 act 只为 detail 标注
    text = episode_path.read_text(encoding='utf-8')
    act_m = re.search(r'\|\s*act\s*\|\s*([^\n|]+)\s*\|', text)
    act = act_m.group(1).strip() if act_m else 'setup'
    return {
        'name': '爽点密度',
        'standard': f'≥{limit} 关键词（stage0_rules v{STAGE0_RULES_VERSION} 统一参考值）',
        'value': total,
        'unit': '关键词',
        'passed': passed,
        'severity': 'INFO',  # v4.0.8: 参考值永远 INFO，不阻塞
        'detail': f'{total} 个爽点（{shuang["details"]}）≥参考 {limit}（{act} 幕）' if passed else f'{total} 个爽点（{shuang["details"]}），不足参考 {limit}（{act} 幕）',
        'category': 'design',
        'blocking': False
    }


def check_design_hook_density(episode_path: Path, duration: float) -> dict:
    """参考规则：钩子密度（v4.0.8 永远 INFO，统一参考值 ≥7）"""
    hook = count_hook_density(episode_path)
    total = hook['total']
    limit = hook_density_min(duration)
    passed = total >= limit
    return {
        'name': '钩子密度',
        'standard': f'≥{limit} 关键词命中（stage0_rules v{STAGE0_RULES_VERSION} 统一参考值）',
        'value': total,
        'unit': '关键词',
        'passed': passed,
        'severity': 'INFO',  # v4.0.8: 参考值永远 INFO，不阻塞
        'detail': f'{total} 个钩子（{hook["details"]}）≥参考 {limit}' if passed else f'{total} 个钩子（{hook["details"]}），不足参考 {limit}',
        'category': 'design',
        'blocking': False
    }


def check_design_dialogue_count(episode_path: Path, duration: float) -> dict:
    """参考规则：台词数（v4.0.8 永远 INFO，统一参考值 ≤5）"""
    count = count_dialogue_lines(episode_path)
    limit = dialogue_max(duration)
    passed = count <= limit
    return {
        'name': '台词数',
        'standard': f'≤{limit} 句（stage0_rules v{STAGE0_RULES_VERSION} 统一参考值，script-format 硬要求）',
        'value': count,
        'unit': '句',
        'passed': passed,
        'severity': 'INFO',  # v4.0.8: 参考值永远 INFO，不阻塞
        'detail': f'{count} 句（参考 {limit}）' if passed else f'{count} 句，超参考 {limit}',
        'category': 'design',
        'blocking': False
    }


def check_design_core_conflict(episode_path: Path) -> dict:
    """设计规则 4：核心冲突（v4.0.8 视觉层 WARN，结构层 beat 标签已覆盖）"""
    text = episode_path.read_text(encoding='utf-8')
    has_conflict = bool(re.search(r'\|\s*core_conflict\s*\|', text, re.I)) or \
                   bool(re.search(r'\|\s*satisfying_point\s*\|', text, re.I)) or \
                   bool(re.search(r'>\s*\*{0,2}\s*core_conflict\s*\*{0,2}\s*[:：]', text, re.I)) or \
                   bool(re.search(r'>\s*\*{0,2}\s*satisfying_point\s*\*{0,2}\s*[:：]', text, re.I)) or \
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
        'severity': 'WARN' if not has_conflict else 'INFO',  # v4.0.8: 修反逻辑，WARN 不阻塞
        'detail': '剧本已设计核心冲突' if has_conflict else '剧本未提及核心冲突或 satisfying_point',
        'category': 'design',
        'blocking': False
    }


def check_design_hook(episode_path: Path) -> dict:
    """设计规则 5：钩子（v4.0.8 视觉层 WARN，结构层 beat 标签已覆盖）"""
    text = episode_path.read_text(encoding='utf-8')
    has_hook = bool(re.search(r'\|\s*hook\s*\|', text)) or \
               bool(re.search(r'>\s*\*{0,2}\s*hook\s*\*{0,2}\s*[:：]', text, re.I)) or \
               bool(re.search(r'钩子', text))
    return {
        'name': '钩子',
        'standard': '每集末尾有钩子',
        'value': 'present' if has_hook else 'missing',
        'unit': '',
        'passed': has_hook,
        'severity': 'WARN' if not has_hook else 'INFO',  # v4.0.8: 修反逻辑，WARN 不阻塞
        'detail': '剧本已设钩子' if has_hook else '剧本未设钩子',
        'category': 'design',
        'blocking': False
    }


def _has_header_field(text: str, field: str) -> bool:
    """检查剧本头部元数据块中是否有指定字段（兼容表格和 blockquote 两种格式）"""
    # 表格格式: | field | value |
    if re.search(r'\|\s*' + field + r'\s*\|', text, re.I):
        return True
    # Blockquote 格式: > field: value  或  > **field**: value
    if re.search(r'>\s*\*{0,2}\s*' + field + r'\s*\*{0,2}\s*[:：]', text, re.I):
        return True
    # 独立行: field: value
    if re.search(r'^' + field + r'\s*[:：]', text, re.MULTILINE):
        return True
    return False


def check_design_metadata(episode_path: Path) -> dict:
    """设计规则 6：design.json 完整（v4.0.8 视觉层 WARN）

    v4.0.27: 兼容 > field: value blockquote 格式
    """
    text = episode_path.read_text(encoding='utf-8')
    required_strict = ['act', 'has_paywall', 'title']
    required_optional = [('core_conflict', 'satisfying_point')]
    missing = []
    for f in required_strict:
        if not _has_header_field(text, f):
            missing.append(f)
    for primary, alt in required_optional:
        if not (_has_header_field(text, primary) or _has_header_field(text, alt)):
            missing.append(f'{primary}/{alt}')
    passed = len(missing) == 0
    return {
        'name': 'design.json 完整',
        'standard': 'act/has_paywall/title + (core_conflict 或 satisfying_point) 字段齐全',
        'value': 'present' if passed else f'missing: {missing}',
        'unit': '',
        'passed': passed,
        'severity': 'WARN' if not passed else 'INFO',
        'detail': '必填字段齐全' if passed else f'缺字段: {", ".join(missing)}',
        'category': 'design',
        'blocking': False
    }


def check_design_paywall(episode_path: Path) -> dict:
    """设计规则 7：付费集判定（has_paywall 显式标记）"""
    text = episode_path.read_text(encoding='utf-8')
    m = re.search(r'\|\s*has_paywall\s*\|\s*(\w+)\s*\|', text)
    if not m:
        m = re.search(r'>\s*\*{0,2}\s*has_paywall\s*\*{0,2}\s*[:：]\s*(\w+)', text, re.I)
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

    # v4.0.26 直接扫描 episodes/ 目录下 `第{集号}集*.md`
    matches = list(project_dir.glob(f'episodes/第{args.episode}集*.md'))
    if not matches:
        print(f'❌ 剧本文件不存在: episodes/第{args.episode}集*.md', file=sys.stderr)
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
        check_scene_names_against_assets(episode_path, project_dir),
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
        'shot_order': list(structure_result.get('beats', {}).keys()),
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
