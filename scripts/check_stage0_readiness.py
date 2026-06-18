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
"""
import argparse
import json
import re
import sys
from pathlib import Path
from datetime import datetime


def check_novel_wordcount(novel_path: Path) -> dict:
    """检查小说字数 ≥1万字"""
    text = novel_path.read_text(encoding='utf-8')
    # 去除空白和标点后的中文字符数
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
    passed = count >= 3
    return {
        'name': '章节数',
        'standard': '≥3 章',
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
        tone_text = tone.get('description', '') if isinstance(tone, dict) else str(tone)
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


def main():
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

    checks = [
        check_novel_wordcount(novel_path),
        check_chapter_count(novel_path),
        check_encoding(novel_path),
        check_freq_confirmed(project_dir),
        check_tone_confirmed(project_dir),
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
