"""Stage 0.1→0.2 反馈门禁 — 素材充分性闭环

v3.1 Stage 0 治本改造产物

用法：
  python scripts/check_0_1_to_0_2.py --project <项目目录>

输出：
  source/_check_0_1_to_0_2.json
  stdout: 检查报告

退出码：
  0 = PASS（素材充分，可进 0.2 分集规划）
  1 = FAIL（退回 0.1 补充提取）

阻塞项（FAIL 必退回 0.1）：
  - 核心冲突
  - 角色阵容
  - 频段确认
  - 调性确认

警告项（WARN 不阻塞但记录）：
  - 爽点密度（≥单集标准×总集数）
  - 钩子数量（≥单集标准×总集数）
  - 高张力片段

v3.2: 爽点/钩子阈值统一从 stage0_rules 查询（4 部爆款校准版）
"""
import argparse
import json
import re
import sys
from pathlib import Path
from datetime import datetime

# 引入集中规则
from stage0_rules import (
    shuang_density_min, hook_density_min,
    readiness_threshold,
    enabled_rules, STAGE0_RULES_VERSION, SHORT_30S,
)

# 让子进程 `python scripts/xxx.py` 也能找到 stage0_rules（cwd 不在 scripts/ 时）
_HERE = Path(__file__).parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))


def extract_conflicts(analysis_path: Path) -> list:
    """从 analysis_report.md 提取核心冲突"""
    if not analysis_path.exists():
        return []
    text = analysis_path.read_text(encoding='utf-8')
    # 找核心冲突段落
    conflicts = []
    patterns = [
        r'##\s*核心冲突[^\n]*\n+([\s\S]*?)(?=\n##|\Z)',
        r'核心冲突[:：]\s*\n+([\s\S]*?)(?=\n##|\n###|\Z)',
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            content = m.group(1)
            # 提取条目（以数字开头/以-开头/中文章节开头）
            items = re.findall(r'(?:^|\n)\s*[\d\-\*]+[\.、]?\s*([^\n]+)', content)
            conflicts.extend([i.strip() for i in items if i.strip()])
    return [c for c in conflicts if c and len(c) > 5]


def extract_satisfying_points(analysis_path: Path) -> list:
    """从 analysis_report.md 提取爽点"""
    if not analysis_path.exists():
        return []
    text = analysis_path.read_text(encoding='utf-8')
    points = []
    patterns = [
        r'##\s*核心爽点[^\n]*\n+([\s\S]*?)(?=\n##|\Z)',
        r'##\s*爽点[^\n]*\n+([\s\S]*?)(?=\n##|\Z)',
        r'爽点[:：]?\s*\n+([\s\S]*?)(?=\n##|\n###|\Z)',
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            content = m.group(1)
            # 表格行格式优先：| 1 | 类型 | 触发词 | ...
            table_items = re.findall(r'^\|\s*(\d+)\s*\|', content, re.M)
            if table_items:
                points.extend([f'爵点 #{i}' for i in table_items])
            else:
                items = re.findall(r'(?:^|\n)\s*[\d\-\*]+[\.、]?\s*([^\n]+)', content)
                points.extend([i.strip() for i in items if i.strip()])
    return [p for p in points if p and len(p) > 3]


def extract_hooks(analysis_path: Path) -> list:
    """从 analysis_report.md 提取钩子"""
    if not analysis_path.exists():
        return []
    text = analysis_path.read_text(encoding='utf-8')
    hooks = []
    patterns = [
        r'##\s*核心钩子[^\n]*\n+([\s\S]*?)(?=\n##|\Z)',
        r'##\s*钩子[^\n]*\n+([\s\S]*?)(?=\n##|\Z)',
        r'钩子[:：]?\s*\n+([\s\S]*?)(?=\n##|\n###|\Z)',
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            content = m.group(1)
            items = re.findall(r'(?:^|\n)\s*[\d\-\*]+[\.、]?\s*([^\n]+)', content)
            hooks.extend([i.strip() for i in items if i.strip()])
    return [h for h in hooks if h and len(h) > 3]


def extract_tension_scenes(analysis_path: Path) -> list:
    """从 analysis_report.md 提取高张力片段"""
    if not analysis_path.exists():
        return []
    text = analysis_path.read_text(encoding='utf-8')
    scenes = []
    patterns = [
        r'##\s*高张力片段[^\n]*\n+([\s\S]*?)(?=\n##|\Z)',
        r'##\s*高张力[^\n]*\n+([\s\S]*?)(?=\n##|\Z)',
        r'高张力[场景片段]*[:：]?\s*\n+([\s\S]*?)(?=\n##|\n###|\Z)',
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            content = m.group(1)
            items = re.findall(r'(?:^|\n)\s*[\d\-\*]+[\.、]?\s*([^\n]+)', content)
            scenes.extend([i.strip() for i in items if i.strip()])
    return [s for s in scenes if s and len(s) > 3]


def check_core_conflicts(project_dir: Path) -> dict:
    analysis = project_dir / 'source' / 'analysis_report.md'
    conflicts = extract_conflicts(analysis)
    limit = readiness_threshold('main_conflict') or 1
    passed = len(conflicts) >= limit
    return {
        'name': '核心冲突',
        'standard': f'≥{limit} 个明确冲突（stage0_rules.main_conflict, v{STAGE0_RULES_VERSION}）',
        'value': len(conflicts),
        'unit': '个',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': '; '.join(conflicts[:3]) if conflicts else '未在 analysis_report.md 找到核心冲突段落',
        'blocking': True
    }


def check_satisfying_density(project_dir: Path) -> dict:
    """爽点密度（v3.2.1 素材阶段用'够拍总集数'标准，不按密铺×集数）

    4 部爆款样本：单本素材总爽点 8-30。本阶段要求 ≥ 总集数（避免 8 素材拍 10 集）。
    0.2→0.3 剧本阶段会按单集密铺标准（×3/集/30s）复查。
    """
    analysis = project_dir / 'source' / 'analysis_report.md'
    points = extract_satisfying_points(analysis)
    spec_path = project_dir / 'ctl' / 'project_spec.json'
    total_eps = 10
    if spec_path.exists():
        try:
            spec = json.loads(spec_path.read_text(encoding='utf-8'))
            total_eps = spec.get('episode', {}).get('total', 10)
        except json.JSONDecodeError:
            pass
    # 素材阶段：总爽点 ≥ 总集数
    required = max(3, total_eps)
    passed = len(points) >= required
    return {
        'name': '爽点密度',
        'standard': f'总爽点 ≥ 总集数（≥{required}）/ stage0_rules v{STAGE0_RULES_VERSION}（素材阶段不按密铺×集数）',
        'value': len(points),
        'unit': '个',
        'passed': passed,
        'severity': 'WARN' if not passed else 'INFO',
        'detail': f'实际 {len(points)} 个，{required} 个达标' if passed else f'实际 {len(points)} 个，{required} 个不达标（素材阶段建议补充或减少集数）',
        'blocking': False
    }


def check_hook_count(project_dir: Path) -> dict:
    """钩子数量（v3.2.1 素材阶段用'够拍总集数'标准，不按密铺×集数）

    4 部爆款样本：单本素材总钩子 8-30。本阶段要求 ≥ 总集数。
    0.2→0.3 剧本阶段会按单集密铺标准（×7/集/30s）复查。
    """
    analysis = project_dir / 'source' / 'analysis_report.md'
    hooks = extract_hooks(analysis)
    spec_path = project_dir / 'ctl' / 'project_spec.json'
    total_eps = 10
    if spec_path.exists():
        try:
            spec = json.loads(spec_path.read_text(encoding='utf-8'))
            total_eps = spec.get('episode', {}).get('total', 10)
        except json.JSONDecodeError:
            pass
    # 素材阶段：总钩子 ≥ 总集数
    required = max(3, total_eps)
    passed = len(hooks) >= required
    return {
        'name': '钩子数量',
        'standard': f'总钩子 ≥ 总集数（≥{required}）/ stage0_rules v{STAGE0_RULES_VERSION}（素材阶段不按密铺×集数）',
        'value': len(hooks),
        'unit': '个',
        'passed': passed,
        'severity': 'WARN' if not passed else 'INFO',
        'detail': f'实际 {len(hooks)} 个' if passed else f'实际 {len(hooks)} 个，建议补充',
        'blocking': False
    }


def check_high_tension(project_dir: Path) -> dict:
    analysis = project_dir / 'source' / 'analysis_report.md'
    scenes = extract_tension_scenes(analysis)
    limit = readiness_threshold('high_tension_scenes') or 3
    passed = len(scenes) >= limit
    return {
        'name': '高张力片段',
        'standard': f'≥{limit} 处可视觉化的高潮场景（stage0_rules.high_tension_scenes, v{STAGE0_RULES_VERSION}）',
        'value': len(scenes),
        'unit': '处',
        'passed': passed,
        'severity': 'WARN' if not passed else 'INFO',
        'detail': f'{len(scenes)} 处' if passed else f'仅 {len(scenes)} 处，建议补充',
        'blocking': False
    }


def check_character_cast(project_dir: Path) -> dict:
    profiles = project_dir / 'source' / 'character_profiles.md'
    if not profiles.exists():
        return {
            'name': '角色阵容',
            'standard': '主角+对手+配角 ≥3 人，且关系明确',
            'value': 0,
            'unit': '人',
            'passed': False,
            'severity': 'FAIL',
            'detail': 'character_profiles.md 不存在',
            'blocking': True
        }
    text = profiles.read_text(encoding='utf-8')
    # 找角色名（## 标题 格式）
    names = re.findall(r'^##\s+(.+?)$', text, re.M)
    # 过滤掉非人名（通用词/常见误识别）
    blacklist = {'角色', '角色档案', '主角', '配角', '对手', '次要', '主要', '男频', '女频', '关系', '设定', '简介', '姓名', '名字', '身份', '背景', '基本', '信息'}
    # 过滤掉位置词/虚词结尾
    suffix_blacklist = {'站', '没', '与', '在', '的', '了', '是', '不', '都', '也'}
    filtered = []
    for n in names:
        n = n.strip()
        if not n or n in blacklist or n.startswith('#') or n.startswith('（') or n.startswith('('):
            continue
        if 2 <= len(n) <= 12 and n[-1] not in suffix_blacklist:
            filtered.append(n)
    # 去重（保持顺序）
    seen = set()
    deduped = []
    for n in filtered:
        if n not in seen:
            seen.add(n)
            deduped.append(n)
    names = deduped
    limit = readiness_threshold('character_count') or 3
    passed = len(names) >= limit
    return {
        'name': '角色阵容',
        'standard': f'主角+对手+配角 ≥{limit} 人，且关系明确（stage0_rules.character_count, v{STAGE0_RULES_VERSION}）',
        'value': len(names),
        'unit': '人',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': f'角色：{", ".join(names[:5])}' if passed else f'仅 {len(names)} 人（{", ".join(names)}）',
        'blocking': True
    }


def check_freq_confirmed(project_dir: Path) -> dict:
    spec_path = project_dir / 'ctl' / 'project_spec.json'
    if not spec_path.exists():
        return {
            'name': '频段确认',
            'standard': 'genre.freq 已填且 freq_reviewed==true',
            'value': 'no_spec',
            'unit': '',
            'passed': False,
            'severity': 'FAIL',
            'detail': 'project_spec.json 不存在',
            'blocking': True
        }
    try:
        spec = json.loads(spec_path.read_text(encoding='utf-8'))
        genre = spec.get('genre', {})
        freq = genre.get('freq')
        freq_reviewed = genre.get('freq_reviewed', False)
        passed = bool(freq) and freq_reviewed
        return {
            'name': '频段确认',
            'standard': 'genre.freq 已填且 freq_reviewed==true',
            'value': f'{freq}' if freq else '未填',
            'unit': '',
            'passed': passed,
            'severity': 'FAIL' if not passed else 'INFO',
            'detail': f'freq={freq}, freq_reviewed={freq_reviewed}' if freq else 'genre.freq 未填',
            'blocking': True
        }
    except json.JSONDecodeError as e:
        return {
            'name': '频段确认',
            'standard': 'genre.freq 已填且 freq_reviewed==true',
            'value': 'invalid_json',
            'unit': '',
            'passed': False,
            'severity': 'FAIL',
            'detail': f'project_spec.json 解析失败: {e}',
            'blocking': True
        }


def check_tone_confirmed(project_dir: Path) -> dict:
    spec_path = project_dir / 'ctl' / 'project_spec.json'
    if not spec_path.exists():
        return {
            'name': '调性确认',
            'standard': 'genre.narrative_tone.user_confirmed==true',
            'value': 'no_spec',
            'unit': '',
            'passed': False,
            'severity': 'FAIL',
            'detail': 'project_spec.json 不存在',
            'blocking': True
        }
    try:
        spec = json.loads(spec_path.read_text(encoding='utf-8'))
        tone = spec.get('genre', {}).get('narrative_tone', {})
        confirmed = tone.get('user_confirmed', False) if isinstance(tone, dict) else False
        passed = confirmed
        return {
            'name': '调性确认',
            'standard': 'genre.narrative_tone.user_confirmed==true',
            'value': 'confirmed' if confirmed else 'unconfirmed',
            'unit': '',
            'passed': passed,
            'severity': 'FAIL' if not passed else 'INFO',
            'detail': f'user_confirmed={confirmed}' if confirmed else 'genre.narrative_tone 未确认，需用户走 C 通道确认',
            'blocking': True
        }
    except json.JSONDecodeError as e:
        return {
            'name': '调性确认',
            'standard': 'genre.narrative_tone.user_confirmed==true',
            'value': 'invalid_json',
            'unit': '',
            'passed': False,
            'severity': 'FAIL',
            'detail': f'project_spec.json 解析失败: {e}',
            'blocking': True
        }


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
    ap = argparse.ArgumentParser(description='Stage 0.1→0.2 反馈门禁 — 素材充分性闭环')
    ap.add_argument('--project', default='.', help='项目目录')
    args = ap.parse_args()

    project_dir = Path(args.project)
    if not project_dir.exists():
        print(f'❌ 项目目录不存在: {project_dir}', file=sys.stderr)
        sys.exit(1)

    checks = [
        check_core_conflicts(project_dir),
        check_satisfying_density(project_dir),
        check_hook_count(project_dir),
        check_high_tension(project_dir),
        check_character_cast(project_dir),
        check_freq_confirmed(project_dir),
        check_tone_confirmed(project_dir),
    ]

    fails = sum(1 for c in checks if not c['passed'] and c['severity'] == 'FAIL' and c.get('blocking', False))
    warns = sum(1 for c in checks if not c['passed'] and c['severity'] == 'WARN')

    report = {
        'stage': '0.1→0.2',
        'name': '素材充分性反馈门禁',
        'timestamp': datetime.now().isoformat(),
        'project': str(project_dir),
        'checks': checks,
        'fails': fails,
        'warns': warns,
        'passed': fails == 0,
        'next_stage': '0.2 分集规划' if fails == 0 else '0.1 补充提取',
        'rule_version': f'stage0_rules v{STAGE0_RULES_VERSION}',
        'enabled_rules': enabled_rules('0.1_to_0.2'),
    }

    # 落盘
    source_dir = project_dir / 'source'
    source_dir.mkdir(parents=True, exist_ok=True)
    out_path = source_dir / '_check_0_1_to_0_2.json'
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    # 打印
    print(f"\n=== Stage 0.1→0.2 反馈门禁（素材充分性）===")
    print(f"阻塞项（FAIL 必退回 0.1）：核心冲突 / 角色阵容 / 频段确认 / 调性确认")
    print(f"警告项（WARN 不阻塞）：爽点密度 / 钩子数量 / 高张力片段\n")
    for c in checks:
        icon = '✓' if c['passed'] else '✗'
        block = ' [阻塞]' if c.get('blocking', False) else ''
        print(f"  {icon} [{c['severity']}{block}] {c['name']}: {c['detail']}")
    print(f"\n报告: {out_path}")
    print(f"总结: {fails} FAIL（阻塞） / {warns} WARN（不阻塞）")
    print(f"建议: {'进 0.2 分集规划' if fails == 0 else '退回 0.1 补充提取'}")

    sys.exit(0 if fails == 0 else 1)


if __name__ == '__main__':
    main()
