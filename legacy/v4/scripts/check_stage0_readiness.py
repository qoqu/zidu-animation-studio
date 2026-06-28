"""Stage 0.0 预检 — 检查小说素材就绪度，阻塞不通过则不进入 0.1

v3.1 Stage 0 治本改造产物

用法：
  python scripts/check_stage0_readiness.py <小说文件> [--project <项目目录>]

输出：
  source/_check_0_0.json (落盘)
  stdout: 人类可读检查报告

退出码：
  0 = PASS
  1 = FAIL

v3.2: 12 项硬门禁（v3.1 5 项 → v3.2 12 项）
  1. novel_wordcount            小说字数 ≥1万
  2. novel_chapter_count        章节数 ≥3
  3. novel_encoding             文本编码 UTF-8
  4. genre_freq_confirmed       频段已确认
  5. genre_tone_confirmed       调性已确认
  6. character_count            主要角色 ≥3
  7. main_conflict              核心冲突明确
  8. satisfying_points          爵点清单
  9. hook_density               钩子密度
  10. visual_density            视觉化密度
  11. high_tension_scenes       高张力场景
  12. narrative_technique       主技法已指定
"""
import argparse
import json
import re
import sys
from pathlib import Path
from datetime import datetime

# 引入集中规则（本阶段启用：word_count + stage0_12）
from stage0_rules import (
    word_count_max, STAGE0_RULES_VERSION, STAGE0_READINESS_12,
    enabled_rules, readiness_threshold,
)

# 让子进程 `python scripts/xxx.py` 也能找到 stage0_rules（cwd 不在 scripts/ 时）
_HERE = Path(__file__).parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))


def check_novel_wordcount(novel_path: Path) -> dict:
    """检查小说字数 ≥1万字（6+ 项硬门禁之一）"""
    text = novel_path.read_text(encoding='utf-8')
    chinese_chars = len(re.findall(r'[\u4e00-\u9fff]', text))
    passed = chinese_chars >= 10000
    return {
        'name': '小说字数',
        'standard': '≥1万字（够拍 ≥3 集）',
        'value': chinese_chars,
        'unit': '字',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': f'{chinese_chars} 字' if passed else f'仅 {chinese_chars} 字，不足 1 万字'
    }


def check_chapter_count(novel_path: Path) -> dict:
    """检查章节数 ≥3"""
    text = novel_path.read_text(encoding='utf-8')
    # 常见章节标记：第X章/Chapter X/卷X
    patterns = [
        r'^第[\u4e00-\u9fff\d]+章',
        r'^Chapter\s+\d+',
        r'^卷[\u4e00-\u9fff\d]+',
        r'^\d+\.',
    ]
    chapter_marks = set()
    for line in text.split('\n'):
        line = line.strip()
        for pat in patterns:
            if re.match(pat, line):
                chapter_marks.add(line[:50])
                break
    count = len(chapter_marks)
    limit = readiness_threshold('novel_chapter_count') or 3
    passed = count >= limit
    return {
        'name': '章节数',
        'standard': f'≥{limit} 章',
        'value': count,
        'unit': '章',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': f'{count} 章' if passed else f'仅 {count} 章'
    }


def check_encoding(novel_path: Path) -> dict:
    """检查文本编码 UTF-8 干净"""
    try:
        text = novel_path.read_text(encoding='utf-8')
        # 尝试编码再解码验证
        text.encode('utf-8').decode('utf-8')
        passed = True
        detail = 'UTF-8 干净'
    except UnicodeDecodeError as e:
        passed = False
        detail = f'UTF-8 解码失败: {e}'
    return {
        'name': '文本编码',
        'standard': 'UTF-8 干净',
        'value': 'utf-8' if passed else 'unknown',
        'unit': '',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': detail
    }


def check_freq_confirmed(project_dir: Path) -> dict:
    """检查 genre.freq 已确认"""
    spec_path = project_dir / 'ctl' / 'project_spec.json'
    if not spec_path.exists():
        return {
            'name': '频段确认',
            'standard': 'genre.freq 已填且 freq_reviewed==true',
            'value': 'no_spec',
            'unit': '',
            'passed': False,
            'severity': 'FAIL',
            'detail': 'ctl/project_spec.json 不存在，需先建项目骨架'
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
            'value': f'{freq} (reviewed={freq_reviewed})' if freq else '未填',
            'unit': '',
            'passed': passed,
            'severity': 'FAIL' if not passed else 'INFO',
            'detail': f'freq={freq}, freq_reviewed={freq_reviewed}' if freq else 'genre.freq 未确认'
        }
    except json.JSONDecodeError as e:
        return {
            'name': '频段确认',
            'standard': 'genre.freq 已填且 freq_reviewed==true',
            'value': 'invalid_json',
            'unit': '',
            'passed': False,
            'severity': 'FAIL',
            'detail': f'project_spec.json 解析失败: {e}'
        }


def check_tone_confirmed(project_dir: Path) -> dict:
    """检查 genre.narrative_tone.user_confirmed"""
    spec_path = project_dir / 'ctl' / 'project_spec.json'
    if not spec_path.exists():
        return {
            'name': '调性确认',
            'standard': 'genre.narrative_tone.user_confirmed==true',
            'value': 'no_spec',
            'unit': '',
            'passed': False,
            'severity': 'FAIL',
            'detail': 'ctl/project_spec.json 不存在'
        }
    try:
        spec = json.loads(spec_path.read_text(encoding='utf-8'))
        tone = spec.get('genre', {}).get('narrative_tone', {})
        confirmed = tone.get('user_confirmed', False) if isinstance(tone, dict) else False
        tone_text = tone.get('label') or tone.get('description') or tone.get('atmosphere') or '' if isinstance(tone, dict) else str(tone)
        passed = confirmed
        return {
            'name': '调性确认',
            'standard': 'genre.narrative_tone.user_confirmed==true',
            'value': f'{tone_text[:30]} (confirmed={confirmed})' if tone_text else '未填',
            'unit': '',
            'passed': passed,
            'severity': 'FAIL' if not passed else 'INFO',
            'detail': f'narrative_tone={tone_text[:30]}, user_confirmed={confirmed}' if tone_text else 'genre.narrative_tone 未确认'
        }
    except json.JSONDecodeError as e:
        return {
            'name': '调性确认',
            'standard': 'genre.narrative_tone.user_confirmed==true',
            'value': 'invalid_json',
            'unit': '',
            'passed': False,
            'severity': 'FAIL',
            'detail': f'project_spec.json 解析失败: {e}'
        }


def check_style_baseline_confirmed(project_dir: Path) -> dict:
    """检查 style_baseline 已填 13 套基底 ID 之一（Stage 0.0 第 6 项阻塞门禁）

    v4.0.31 落地：基底选择前移至 Stage 0.0 预检阶段，与调性/频段同等级
    候选清单见 prompts/_style_baselines/style_baselines.json
    验证工具：python scripts/style_baseline.py list / show <id> / validate --project <path>
    """
    spec_path = project_dir / 'ctl' / 'project_spec.json'
    if not spec_path.exists():
        return {
            'name': '基底确认',
            'standard': 'project_spec.style_baseline 已填 13 套基底 ID 之一',
            'value': 'no_spec',
            'unit': '',
            'passed': False,
            'severity': 'FAIL',
            'detail': 'ctl/project_spec.json 不存在'
        }
    try:
        spec = json.loads(spec_path.read_text(encoding='utf-8'))
        baseline = spec.get('style_baseline')
        # 13 套合法 ID 硬编码（避免 import style_baseline 引入循环依赖；正式项目跑 stage0_rules 风格基底线 13 套校验一致）
        VALID_BASELINES = {
            'anime_tv_standard', 'anime_tv_ghibli',
            'shonen_jump', 'shojo_romance',
            'korean_modern', 'korean_painterly',
            'guofeng_2d', 'guofeng_ink',
            'retro_ova', 'cinematic_realistic',
            'flat_illustration', 'q版_chibi',  # q版_chibi: 保守用原 ID 避免编码漂移
            'realistic_costume_drama',
        }
        if not baseline:
            passed = False
            detail = 'style_baseline 未填，请用 `python scripts/style_baseline.py list` 看 13 套并选 1 套'
        elif baseline not in VALID_BASELINES:
            passed = False
            detail = f'style_baseline="{baseline}" 不在 13 套合法 ID 之内，请用 `style_baseline.py list` 看候选'
        else:
            passed = True
            detail = f'style_baseline="{baseline}"（已选）'
        return {
            'name': '基底确认',
            'standard': 'project_spec.style_baseline 已填 13 套基底 ID 之一',
            'value': baseline or '未填',
            'unit': '',
            'passed': passed,
            'severity': 'FAIL' if not passed else 'INFO',
            'detail': detail
        }
    except json.JSONDecodeError as e:
        return {
            'name': '基底确认',
            'standard': 'project_spec.style_baseline 已填 13 套基底 ID 之一',
            'value': 'invalid_json',
            'unit': '',
            'passed': False,
            'severity': 'FAIL',
            'detail': f'project_spec.json 解析失败: {e}'
        }


# ============================================================
# v3.2 新增 7 项（从 5 项 扩到 12 项）
# ============================================================
def check_character_count_2(novel_path: Path, project_dir: Path) -> dict:
    """6. 主要角色 ≥3（character_profiles.md 存在且有 ≥3 个角色）"""
    profiles = project_dir / 'source' / 'character_profiles.md'
    if not profiles.exists():
        return {
            'name': '主要角色',
            'standard': 'character_profiles.md 有 ≥3 个主要角色',
            'value': 0, 'unit': '人',
            'passed': False, 'severity': 'FAIL',
            'detail': 'character_profiles.md 不存在'
        }
    text = profiles.read_text(encoding='utf-8')
    names = re.findall(r'^##\s+(.+?)$', text, re.M)
    blacklist = {'角色', '角色档案', '主角', '配角', '对手', '次要', '主要', '男频', '女频', '关系', '设定', '简介', '姓名', '名字', '身份', '背景', '基本', '信息'}
    suffix_blacklist = {'站', '没', '与', '在', '的', '了', '是', '不', '都', '也'}
    filtered = []
    for n in names:
        n = n.strip()
        if not n or n in blacklist or n.startswith('#'):
            continue
        if 2 <= len(n) <= 12 and n[-1] not in suffix_blacklist:
            filtered.append(n)
    seen = set(); deduped = []
    for n in filtered:
        if n not in seen:
            seen.add(n); deduped.append(n)
    count = len(deduped)
    return {
        'name': '主要角色',
        'standard': '≥3 主要角色',
        'value': count, 'unit': '人',
        'passed': count >= 3, 'severity': 'FAIL' if count < 3 else 'INFO',
        'detail': f'主要角色 {count} 个: {", ".join(deduped[:5])}' if count >= 3 else f'仅 {count} 个'
    }


def check_main_conflict(project_dir: Path) -> dict:
    """7. 核心冲突明确"""
    analysis = project_dir / 'source' / 'analysis_report.md'
    if not analysis.exists():
        return {
            'name': '核心冲突', 'standard': 'analysis_report.md 含核心冲突',
            'value': 'missing', 'unit': '', 'passed': False, 'severity': 'FAIL',
            'detail': 'analysis_report.md 不存在'
        }
    text = analysis.read_text(encoding='utf-8')
    has_conflict = bool(re.search(r'##\s*核心冲突', text, re.M)) or bool(re.search(r'核心冲突[：:]', text))
    return {
        'name': '核心冲突', 'standard': 'analysis_report.md 含 ≥1 个核心冲突',
        'value': 'present' if has_conflict else 'missing', 'unit': '',
        'passed': has_conflict, 'severity': 'FAIL' if not has_conflict else 'INFO',
        'detail': '已识别核心冲突' if has_conflict else 'analysis_report.md 未提及核心冲突'
    }


def check_satisfying_points(project_dir: Path) -> dict:
    """8. 爽点清单（≥3 个）"""
    analysis = project_dir / 'source' / 'analysis_report.md'
    if not analysis.exists():
        return {
            'name': '爽点清单', 'standard': '≥3 个爽点',
            'value': 0, 'unit': '个', 'passed': False, 'severity': 'FAIL',
            'detail': 'analysis_report.md 不存在'
        }
    text = analysis.read_text(encoding='utf-8')
    patterns = [r'##\s*核心爽点', r'##\s*爽点', r'爽点[:：]?']
    for pat in patterns:
        m = re.search(pat + r'[^\n]*\n+([\s\S]*?)(?=\n##|\Z)', text)
        if m:
            # 优先匹配表格行 | # | xxx |，匹配不到再匹配列表行
            table_rows = re.findall(r'(?:^|\n)\|\s*\d+\s*\|', m.group(1))
            if table_rows:
                items = table_rows
            else:
                items = re.findall(r'(?:^|\n)\s*[\d\-\*]+[\.、]?\s*([^\n]+)', m.group(1))
                items = [i.strip() for i in items if i.strip() and len(i.strip()) > 3]
            count = len(items)
            limit = readiness_threshold('satisfying_points') or 3
            passed = count >= limit
            return {
                'name': '爽点清单', 'standard': f'≥{limit} 个爽点',
                'value': count, 'unit': '个',
                'passed': passed, 'severity': 'FAIL' if not passed else 'INFO',
                'detail': f'{count} 个爽点' if passed else f'仅 {count} 个'
            }
    return {
        'name': '爽点清单', 'standard': f'≥{readiness_threshold("satisfying_points") or 3} 个爽点',
        'value': 0, 'unit': '个', 'passed': False, 'severity': 'FAIL',
        'detail': '未在 analysis_report.md 找到爽点章节'
    }


def check_hook_density(project_dir: Path) -> dict:
    """9. 钩子密度（≥2 钩子）"""
    analysis = project_dir / 'source' / 'analysis_report.md'
    if not analysis.exists():
        return {
            'name': '钩子密度', 'standard': '≥2 个钩子',
            'value': 0, 'unit': '个', 'passed': False, 'severity': 'FAIL',
            'detail': 'analysis_report.md 不存在'
        }
    text = analysis.read_text(encoding='utf-8')
    patterns = [r'##\s*核心钩子', r'##\s*钩子', r'钩子[:：]?']
    for pat in patterns:
        m = re.search(pat + r'[^\n]*\n+([\s\S]*?)(?=\n##|\Z)', text)
        if m:
            # 优先匹配表格行 | # | xxx |，匹配不到再匹配列表行
            table_rows = re.findall(r'(?:^|\n)\|\s*\d+\s*\|', m.group(1))
            if table_rows:
                items = table_rows
            else:
                items = re.findall(r'(?:^|\n)\s*[\d\-\*]+[\.、]?\s*([^\n]+)', m.group(1))
                items = [i.strip() for i in items if i.strip() and len(i.strip()) > 3]
            count = len(items)
            limit = readiness_threshold('hook_density') or 7
            passed = count >= limit
            return {
                'name': '钩子密度', 'standard': f'≥{limit} 个钩子',
                'value': count, 'unit': '个',
                'passed': passed, 'severity': 'FAIL' if not passed else 'INFO',
                'detail': f'{count} 个钩子' if passed else f'仅 {count} 个'
            }
    return {
        'name': '钩子密度', 'standard': f'≥{readiness_threshold("hook_density") or 7} 个钩子',
        'value': 0, 'unit': '个', 'passed': False, 'severity': 'FAIL',
        'detail': '未在 analysis_report.md 找到钩子章节'
    }


def check_visual_density_v3(novel_path: Path, project_dir: Path) -> dict:
    """10. 视觉化密度（小说 + 报告 + 设定 联检）
    
    实际检查的是后续资产生产可行性：本阶段只粗检。
    """
    analysis = project_dir / 'source' / 'analysis_report.md'
    if not analysis.exists():
        return {
            'name': '视觉化密度', 'standard': '素材报告提及视觉化场景',
            'value': 0, 'unit': '处', 'passed': False, 'severity': 'WARN',
            'detail': 'analysis_report.md 不存在（本阶段粗检不阻塞）'
        }
    text = analysis.read_text(encoding='utf-8')
    # 检查"高张力片段"或"可视觉化"
    has_visual = bool(re.search(r'高张力', text)) or bool(re.search(r'可视觉化', text)) or bool(re.search(r'名场面', text))
    return {
        'name': '视觉化密度', 'standard': '素材报告含视觉化场景描述',
        'value': 'present' if has_visual else 'missing', 'unit': '',
        'passed': has_visual, 'severity': 'WARN' if not has_visual else 'INFO',
        'detail': '素材报告含视觉化场景' if has_visual else 'analysis_report.md 未提及高张力/可视觉化场景'
    }


def check_high_tension_scenes(project_dir: Path) -> dict:
    """11. 高张力场景（≥3 处）"""
    analysis = project_dir / 'source' / 'analysis_report.md'
    if not analysis.exists():
        return {
            'name': '高张力场景', 'standard': '≥3 处可视觉化场景',
            'value': 0, 'unit': '处', 'passed': False, 'severity': 'WARN',
            'detail': 'analysis_report.md 不存在（本阶段粗检不阻塞）'
        }
    text = analysis.read_text(encoding='utf-8')
    patterns = [r'##\s*高张力片段', r'##\s*高张力', r'高张力[场景片段]*[:：]?']
    for pat in patterns:
        m = re.search(pat + r'[^\n]*\n+([\s\S]*?)(?=\n##|\Z)', text)
        if m:
            # 优先匹配表格行 | # | xxx |，匹配不到再匹配列表行
            table_rows = re.findall(r'(?:^|\n)\|\s*\d+\s*\|', m.group(1))
            if table_rows:
                items = table_rows
            else:
                items = re.findall(r'(?:^|\n)\s*[\d\-\*]+[\.、]?\s*([^\n]+)', m.group(1))
                items = [i.strip() for i in items if i.strip() and len(i.strip()) > 3]
            count = len(items)
            ts_limit = readiness_threshold('high_tension_scenes') or 3
            passed = count >= ts_limit
            return {
                'name': '高张力场景', 'standard': f'≥{ts_limit} 处（stage0_rules.high_tension_scenes, v{STAGE0_RULES_VERSION}）',
                'value': count, 'unit': '处',
                'passed': passed, 'severity': 'WARN' if not passed else 'INFO',
                'detail': f'{count} 处' if passed else f'仅 {count} 处'
            }
    ts_limit = readiness_threshold('high_tension_scenes') or 3
    return {
        'name': '高张力场景', 'standard': f'≥{ts_limit} 处（stage0_rules, v{STAGE0_RULES_VERSION}）',
        'value': 0, 'unit': '处', 'passed': False, 'severity': 'WARN',
        'detail': '未在 analysis_report.md 找到高张力场景'
    }


def check_narrative_technique(project_dir: Path) -> dict:
    """12. 主技法已指定"""
    spec_path = project_dir / 'ctl' / 'project_spec.json'
    if not spec_path.exists():
        return {
            'name': '主技法', 'standard': 'project_spec.narrative.technique 已指定',
            'value': 'no_spec', 'unit': '', 'passed': False, 'severity': 'WARN',
            'detail': 'ctl/project_spec.json 不存在（本阶段粗检不阻塞）'
        }
    try:
        spec = json.loads(spec_path.read_text(encoding='utf-8'))
        tech = spec.get('narrative', {}).get('technique') or spec.get('genre', {}).get('technique_default')
        if tech:
            return {
                'name': '主技法', 'standard': 'narrative.technique 已指定',
                'value': tech, 'unit': '', 'passed': True, 'severity': 'INFO',
                'detail': f'主技法: {tech}'
            }
        # 退化：source.md 元信息
        source_md = project_dir / 'source' / 'source.md'
        if source_md.exists():
            text = source_md.read_text(encoding='utf-8')
            m = re.search(r'\|\s*technique\s*\|\s*([^\n|]+)\s*\|', text)
            if m:
                return {
                    'name': '主技法', 'standard': 'narrative.technique 已指定',
                    'value': m.group(1).strip(), 'unit': '', 'passed': True, 'severity': 'INFO',
                    'detail': f'主技法: {m.group(1).strip()}（来源 source.md）'
                }
        return {
            'name': '主技法', 'standard': 'narrative.technique 已指定',
            'value': 'missing', 'unit': '', 'passed': False, 'severity': 'WARN',
            'detail': 'narrative.technique 未指定'
        }
    except json.JSONDecodeError as e:
        return {
            'name': '主技法', 'standard': 'narrative.technique 已指定',
            'value': 'invalid_json', 'unit': '', 'passed': False, 'severity': 'WARN',
            'detail': f'project_spec.json 解析失败: {e}'
        }


def ensure_project_skeleton(project_dir: Path, novel_path: Path) -> bool:
    """自动 init 引导：发现 ctl/project_spec.json 缺失时建最小骨架
    
    Returns:
        True  = 骨架已自动建好（新项目）
        False = 骨架原本存在（老项目）
    """
    ctl_dir = project_dir / 'ctl'
    spec_path = ctl_dir / 'project_spec.json'
    
    if spec_path.exists():
        return False
    
    # 自动建骨架
    ctl_dir.mkdir(parents=True, exist_ok=True)
    skeleton = {
        '_comment': '由 check_stage0_readiness.py 自动生成，请填写以下关键字段后再跑：genre.freq (female/male) + genre.freq_reviewed=true；genre.narrative_tone.label + genre.narrative_tone.user_confirmed=true；style_baseline（13 套美术基底 ID 之一，见 `python scripts/style_baseline.py list`）；narrative.technique',
        'genre': {
            'freq': None,
            'freq_reviewed': False,
            'narrative_tone': {
                'label': None,
                'user_confirmed': False
            }
        },
        'style_baseline': None,  # v4.0.31 新增：Stage 0.0 预检阻塞项第 6 项
        'narrative': {
            'technique': None
        }
    }
    spec_path.write_text(json.dumps(skeleton, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'[AUTO-INIT] 已自动建 ctl/project_spec.json 骨架: {spec_path}')
    print(f'[AUTO-INIT] 请填 genre.freq / genre.narrative_tone / style_baseline / narrative.technique 后重跑')
    return True


def main():
    # GBK 终端保护（必须在 print 之前）
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

    ap = argparse.ArgumentParser(description='Stage 0.0 预检 — 检查小说素材就绪度')
    ap.add_argument('novel', help='小说文件路径')
    ap.add_argument('--project', default='.', help='项目目录（默认当前目录）')
    args = ap.parse_args()

    novel_path = Path(args.novel)
    project_dir = Path(args.project)

    if not novel_path.exists():
        print(f'❌ 小说文件不存在: {novel_path}', file=sys.stderr)
        sys.exit(1)

    if not project_dir.exists():
        print(f'❌ 项目目录不存在: {project_dir}', file=sys.stderr)
        sys.exit(1)

    # 自动 init 引导：新项目自动建 ctl/project_spec.json 骨架
    ensure_project_skeleton(project_dir, novel_path)

    checks = [
        check_novel_wordcount(novel_path),
        check_chapter_count(novel_path),
        check_encoding(novel_path),
        check_freq_confirmed(project_dir),
        check_tone_confirmed(project_dir),
        check_style_baseline_confirmed(project_dir),  # v4.0.31 新增：基底前移至 Stage 0.0
        check_character_count_2(novel_path, project_dir),
        check_main_conflict(project_dir),
        check_satisfying_points(project_dir),
        check_hook_density(project_dir),
        check_visual_density_v3(novel_path, project_dir),
        check_high_tension_scenes(project_dir),
        check_narrative_technique(project_dir),
    ]

    fails = sum(1 for c in checks if not c['passed'] and c['severity'] == 'FAIL')
    warns = sum(1 for c in checks if not c['passed'] and c['severity'] == 'WARN')

    report = {
        'stage': '0.0',
        'name': 'Stage 0 预检',
        'timestamp': datetime.now().isoformat(),
        'novel': str(novel_path),
        'project': str(project_dir),
        'checks': checks,
        'fails': fails,
        'warns': warns,
        'passed': fails == 0,
        'rule_version': f'stage0_rules v{STAGE0_RULES_VERSION}',
        'enabled_rules': enabled_rules('0.0_readiness'),
    }

    # 落盘
    source_dir = project_dir / 'source'
    if not source_dir.exists():
        source_dir.mkdir(parents=True, exist_ok=True)
    out_path = source_dir / '_check_0_0.json'
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    # 打印
    print(f"\n=== Stage 0.0 预检 ===")
    for c in checks:
        icon = '✓' if c['passed'] else '✗'
        print(f"  {icon} [{c['severity']}] {c['name']}: {c['detail']}")
    print(f"\n报告: {out_path}")
    print(f"总结: {fails} FAIL / {warns} WARN")

    sys.exit(0 if fails == 0 else 1)


if __name__ == '__main__':
    main()
