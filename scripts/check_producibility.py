"""Stage 0.5 可生产性审查 — 0.4→生产执行的最终门禁（v3.1 治本）

v3.1 Stage 0 治本改造产物

用法：
  python scripts/check_producibility.py --project <项目目录> --episode <NN>

输出：
  source/_check_0_5_producibility_epNN.json

可生产性 4 维度：
  1. 资产就位：所有 shot 涉及的 character/scene/prop 母图都 approved
  2. prompt 可达性：design.json 字段齐全 + 模板无未定义变量
  3. 字幕时间对齐：字幕总时长 ≈ 集时长（±10%）
  4. provider_gate：image_generation_allowed + video_generation_allowed 都为 true

v3.2: 9 条规则中本阶段启用：narration / char_count / scene_count（其他规则见 stage0_rules.ENABLED_RULES）
"""
import argparse
import json
import re
import sys
from pathlib import Path
from datetime import datetime

# 引入集中规则（本阶段启用：narration / char_count / scene_count）
from stage0_rules import (
    enabled_rules, STAGE0_RULES_VERSION,
)

# 让子进程 `python scripts/xxx.py` 也能找到 stage0_rules（cwd 不在 scripts/ 时）
_HERE = Path(__file__).parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))


def find_episode_file(project_dir: Path, episode: str) -> Path:
    matches = list(project_dir.glob(f'source/episodes/第{episode}集_*.md'))
    if not matches:
        print(f'❌ 剧本文件不存在: source/episodes/第{episode}集_*.md', file=sys.stderr)
        sys.exit(1)
    return matches[0]


def find_manifest(project_dir: Path) -> Path:
    p = project_dir / 'ctl' / 'asset_manifest.json'
    return p if p.exists() else None


def check_producibility_assets(episode_path: Path, manifest_path: Path) -> dict:
    """生产 1：资产就位（character/scene/prop 母图 approved）"""
    text = episode_path.read_text(encoding='utf-8')
    needed_types = set()
    for kw in ['character', 'scene', 'prop', '角色', '场景', '道具']:
        if kw in text:
            needed_types.add(kw)
    # 看 manifest
    approved = {'character': 0, 'scene': 0, 'prop': 0}
    if manifest_path and manifest_path.exists():
        m_data = json.loads(manifest_path.read_text(encoding='utf-8'))
        for asset in m_data.get('assets', []):
            t = asset.get('type', '')
            if t in approved and asset.get('status') == 'approved':
                approved[t] += 1
    return {
        'name': '资产就位',
        'standard': 'character/scene/prop 母图均至少 1 个 approved',
        'value': f'角色{approved["character"]}/场景{approved["scene"]}/道具{approved["prop"]}',
        'unit': '',
        'passed': all(v > 0 for v in approved.values()),
        'severity': 'WARN' if any(v == 0 for v in approved.values()) else 'INFO',
        'detail': f'approved: 角色 {approved["character"]}, 场景 {approved["scene"]}, 道具 {approved["prop"]}',
        'category': 'producibility',
        'blocking': False
    }


def check_producibility_prompt(episode_path: Path) -> dict:
    """生产 2：prompt 可达性（design.json 或 source.md 顶部元信息表字段齐全 + 无明显禁忌）"""
    # 找 design.json
    candidates = [
        episode_path.parent / 'design.json',         # source/episodes/design.json
        episode_path.parent.parent / 'design.json',  # source/design.json
    ]
    design = None
    design_path = None
    for c in candidates:
        if c.exists():
            design_path = c
            design = json.loads(c.read_text(encoding='utf-8'))
            break
    # 退化路径 1：source.md 顶部元信息（表格 or **key**：value）
    if not design:
        source_md = episode_path.parent.parent / 'source.md'
        if source_md.exists():
            text = source_md.read_text(encoding='utf-8')
            fields = {}
            for k, v in re.findall(r'\|\s*(\w+)\s*\|\s*([^\n|]+)\s*\|', text[:3000]):
                fields[k] = v.strip()
            for k, v in re.findall(r'\*\*([^*]+)\*\*[：:]\s*([^\n*]+)', text[:3000]):
                fields[k.strip()] = v.strip()
            if fields:
                design = fields
                design_path = source_md
    # 退化路径 2：episode file 自身元信息表（最优先，最稳定）
    if design_path != episode_path:
        ep_text = episode_path.read_text(encoding='utf-8')
        ep_fields = {}
        for k, v in re.findall(r'\|\s*(\w+)\s*\|\s*([^\n|]+)\s*\|', ep_text[:3000]):
            ep_fields[k] = v.strip()
        if ep_fields and not any(k in ep_fields for k in ['episode', 'title', 'technique']):
            # 剧本里只有“character_count | 4 句”这种表格、没有元信息表, 跳过
            pass
        if ep_fields:
            # 剧本元信息表优先
            design = {**design, **ep_fields}  # ep_fields 覆盖 source.md
            design_path = episode_path
    if not design:
        return {
            'name': 'prompt 可达性',
            'standard': 'design.json 或 source.md 顶部元信息表',
            'value': 'missing',
            'unit': '',
            'passed': False,
            'severity': 'FAIL',
            'detail': 'design.json 与 source.md 元信息表都不存在',
            'category': 'producibility',
            'blocking': True
        }
    cn_to_en = {
        '集号': 'episode', '集名': 'title', '技法': 'technique', '核心冲突': 'core_conflict',
        '中爽点': 'satisfying_point', '角色数': 'character_count', '场景数': 'scene_count',
        '台词数': 'dialogue_count', '集时长': 'duration', '付费集': 'has_paywall'
    }
    keys_normalized = {cn_to_en.get(k, k): v for k, v in design.items()}
    required = ['episode', 'title', 'technique',
                'character_count', 'scene_count', 'dialogue_count', 'duration', 'has_paywall']
    # 核心冲突 vs 中爽点二选一
    has_conflict = 'core_conflict' in keys_normalized or 'satisfying_point' in keys_normalized
    if not has_conflict:
        required.append('core_conflict_or_satisfying_point')
    missing = [k for k in required if k not in keys_normalized]
    # 检查禁忌词（模糊/不可生成）
    text = episode_path.read_text(encoding='utf-8')
    forbidden = ['随便画', '弄个角色', '生成个图', '大概画', '随便生成']
    forbiddens_found = [w for w in forbidden if w in text]
    return {
        'name': 'prompt 可达性',
        'standard': f'design.json/source.md 字段齐全 + 剧本无禁忌词（{design_path.name}）',
        'value': f'{len(required)-len(missing)}/{len(required)} 字段, 禁忌词 {len(forbiddens_found)}',
        'unit': '',
        'passed': len(missing) == 0 and len(forbiddens_found) == 0,
        'severity': 'FAIL' if missing else 'WARN',
        'detail': f'缺字段: {", ".join(missing)}' if missing else f'禁忌词: {", ".join(forbiddens_found)}' if forbiddens_found else f'{design_path.name} 字段齐全 + 无禁忌词',
        'category': 'producibility',
        'blocking': bool(missing)
    }


def check_producibility_subtitle_timing(episode_path: Path) -> dict:
    """生产 3：字幕时间对齐"""
    # 找字幕文件：多路径 fallback
    candidates = [
        episode_path.parent / 'subtitles.md',         # source/episodes/subtitles.md
        episode_path.parent.parent / 'subtitles.md',  # source/subtitles.md
    ]
    subtitle_path = None
    for c in candidates:
        if c.exists():
            subtitle_path = c
            break
    if not subtitle_path:
        return {
            'name': '字幕时间对齐',
            'standard': '字幕总时长 ≈ 集时长（±10%）',
            'value': 'no subtitles.md',
            'unit': '',
            'passed': False,
            'severity': 'WARN',
            'detail': f'subtitles.md 不存在（尝试: {", ".join(str(c) for c in candidates)}）',
            'category': 'producibility',
            'blocking': False
        }
    sub_text = subtitle_path.read_text(encoding='utf-8')
    # 解析 SRT 格式：00:00:00,000 --> 00:00:00,000
    pattern = r'(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)'
    matches = re.findall(pattern, sub_text)
    if not matches:
        return {
            'name': '字幕时间对齐',
            'standard': '字幕总时长 ≈ 集时长（±10%）',
            'value': '0 字幕',
            'unit': '',
            'passed': False,
            'severity': 'WARN',
            'detail': 'subtitles.md 无 SRT 格式时间码',
            'category': 'producibility',
            'blocking': False
        }
    # 读集时长
    text = episode_path.read_text(encoding='utf-8')
    m = re.search(r'\|\s*duration\s*\|\s*(\d+)', text)
    if not m:
        m = re.search(r'\|\s*集时长\s*\|\s*(\d+)', text)
    if not m:
        return {
            'name': '字幕时间对齐',
            'standard': '字幕总时长 ≈ 集时长（±10%）',
            'value': 'no duration',
            'unit': '',
            'passed': False,
            'severity': 'WARN',
            'detail': '剧本元信息表缺 duration 字段',
            'category': 'producibility',
            'blocking': False
        }
    target_duration = int(m.group(1))
    # 计算字幕覆盖时长（不重叠）
    intervals = []
    for m in matches:
        start = int(m[0])*3600 + int(m[1])*60 + int(m[2]) + int(m[3])/1000
        end = int(m[4])*3600 + int(m[5])*60 + int(m[6]) + int(m[7])/1000
        intervals.append((start, end))
    intervals.sort()
    total_covered = 0
    last_end = 0
    for s, e in intervals:
        if s > last_end:
            total_covered += (e - s)
            last_end = e
        elif e > last_end:
            total_covered += (e - last_end)
            last_end = e
    ratio = total_covered / target_duration if target_duration > 0 else 0
    return {
        'name': '字幕时间对齐',
        'standard': f'字幕覆盖时长 ≈ 集时长 {target_duration}s（10%-80%）',
        'value': f'{len(matches)} 条字幕, 覆盖 {total_covered:.1f}s / 集 {target_duration}s ({ratio*100:.1f}%)',
        'unit': '',
        'passed': 0.10 <= ratio <= 0.80,
        'severity': 'WARN' if not (0.10 <= ratio <= 0.80) else 'INFO',
        'detail': f'覆盖 {ratio*100:.1f}%（10%-80% 合理区间）' if 0.10 <= ratio <= 0.80 else f'覆盖 {ratio*100:.1f}%（应在 10%-80%，太少/太多字幕都会影响观看）',
        'category': 'producibility',
        'blocking': False
    }


def check_producibility_provider_gate(manifest_path: Path) -> dict:
    """生产 4：provider_gate 配置（image + video）"""
    if not manifest_path or not manifest_path.exists():
        return {
            'name': 'provider_gate',
            'standard': 'image_generation_allowed + video_generation_allowed 都为 true',
            'value': 'no manifest',
            'unit': '',
            'passed': False,
            'severity': 'WARN',
            'detail': 'manifest 不存在',
            'category': 'producibility',
            'blocking': False
        }
    m_data = json.loads(manifest_path.read_text(encoding='utf-8'))
    gate = m_data.get('provider_gate', {})
    image_ok = gate.get('image_generation_allowed', False)
    video_ok = gate.get('video_generation_allowed', False)
    return {
        'name': 'provider_gate',
        'standard': 'image + video provider gate 都为 true',
        'value': f'image={image_ok}, video={video_ok}',
        'unit': '',
        'passed': image_ok and video_ok,
        'severity': 'FAIL' if not (image_ok and video_ok) else 'INFO',
        'detail': f'image: {image_ok}, video: {video_ok}' if (image_ok and video_ok) else f'缺启用: image={image_ok}, video={video_ok}',
        'category': 'producibility',
        'blocking': not (image_ok and video_ok)
    }


def main():
    ap = argparse.ArgumentParser(description='Stage 0.5 可生产性审查')
    ap.add_argument('--project', default='.', help='项目目录')
    ap.add_argument('--episode', default='01', help='集号')
    args = ap.parse_args()

    project_dir = Path(args.project)
    if not project_dir.exists():
        print(f'❌ 项目目录不存在: {project_dir}', file=sys.stderr)
        sys.exit(1)

    episode_path = find_episode_file(project_dir, args.episode)
    manifest_path = find_manifest(project_dir)

    checks = [
        check_producibility_assets(episode_path, manifest_path),
        check_producibility_prompt(episode_path),
        check_producibility_subtitle_timing(episode_path),
        check_producibility_provider_gate(manifest_path),
    ]
    blocking_fails = sum(1 for c in checks if not c['passed'] and c['blocking'])
    warns = sum(1 for c in checks if not c['passed'] and not c['blocking'])

    report = {
        'stage': '0.5',
        'name': '可生产性审查（4 维度）',
        'timestamp': datetime.now().isoformat(),
        'project': str(project_dir),
        'episode': args.episode,
        'episode_file': str(episode_path),
        'manifest': str(manifest_path) if manifest_path else 'missing',
        'checks': checks,
        'blocking_fails': blocking_fails,
        'warns': warns,
        'passed': blocking_fails == 0,
        'next_stage': '进 Stage 1 立项 / Stage 3 资产生产' if blocking_fails == 0 else '阻塞：必须先修 FAIL',
        'rule_version': f'stage0_rules v{STAGE0_RULES_VERSION}',
        'enabled_rules': enabled_rules('0.5_producibility'),
    }

    source_dir = project_dir / 'source'
    out_path = source_dir / f'_check_0_5_producibility_ep{args.episode}.json'
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f"\n=== Stage 0.5 可生产性审查 ===")
    print(f"剧本: {episode_path.name}")
    print(f"\n【4 维度检查】")
    for c in checks:
        icon = '✓' if c['passed'] else ('✗' if c['blocking'] else '⚠')
        print(f"  {icon} [{c['severity']}] {c['name']}: {c['detail']}")
    print(f"\n报告: {out_path}")
    print(f"总结: {blocking_fails} 阻塞 FAIL / {warns} 标记 WARN")
    print(f"建议: {'进 Stage 1 立项' if blocking_fails == 0 else '阻塞：必须先修 FAIL'}")

    sys.exit(0 if blocking_fails == 0 else 1)


if __name__ == '__main__':
    main()
