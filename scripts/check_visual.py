"""Stage 0.4 视觉化审查 — 剧本→设计图纸转换（v3.1 治本）

v3.1 Stage 0 治本改造产物

用法：
  python scripts/check_visual.py --project <项目目录> --episode <NN>

输出：
  source/_check_0_4_visual_epNN.json
  stdout: 审查报告

视觉化维度（5 项）：角色可视化 / 场景可视化 / 道具可视化 / 镜头语言 / 动作可视化

v3.2: 9 条规则中本阶段启用：visual / char_count / scene_count（其他规则见 stage0_rules.ENABLED_RULES）
"""
import argparse
import json
import re
import sys
from pathlib import Path
from datetime import datetime

# 引入集中规则（本阶段启用：visual / char_count / scene_count）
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


def check_visual_characters(episode_path: Path, manifest_path: Path) -> dict:
    """视觉化 1：角色可视化（design.json 中列出的角色是否有母图）"""
    text = episode_path.read_text(encoding='utf-8')
    # 找元信息表 character_count
    m = re.search(r'\|\s*character_count\s*\|\s*([^\n|]+)\|', text)
    declared_chars = m.group(1).strip() if m else ''
    # 解析括号里"4（萧珩 / 执事 A / 老管事 / 沈墨寒）"
    char_names = []
    if '（' in declared_chars or '(' in declared_chars:
        bracket = re.search(r'[（(]([^）)]+)[）)]', declared_chars)
        if bracket:
            char_names = [c.strip() for c in re.split(r'[/、，]', bracket.group(1)) if c.strip()]

    # 检查母图（用 name 字段匹配）
    approved_chars = []
    if manifest_path and manifest_path.exists():
        m_data = json.loads(manifest_path.read_text(encoding='utf-8'))
        for asset in m_data.get('assets', []):
            if asset.get('type') == 'character' and asset.get('status') == 'approved':
                # 收集 asset_id + name
                approved_chars.append((asset.get('asset_id', '?'), asset.get('name', '')))

    def char_in_manifest(c):
        """检查 c 是否在 manifest 角色列表（用 name 和 asset_id 模糊匹配）"""
        for aid, name in approved_chars:
            if c in name or c in aid:
                return True
        return False

    missing = [c for c in char_names if not char_in_manifest(c)]
    return {
        'name': '角色可视化',
        'standard': '剧本涉及的角色在 manifest 中有 approved 母图',
        'value': f'剧本{len(char_names)}人, manifest {len(approved_chars)} approved',
        'unit': '',
        'passed': len(missing) == 0,
        'severity': 'WARN' if missing else 'INFO',
        'detail': f'角色: {", ".join(char_names)}' if not missing else f'缺母图: {", ".join(missing)}（已声明但 manifest 无 approved 母图）',
        'category': 'visual',
        'blocking': False
    }


def check_visual_scenes(episode_path: Path, manifest_path: Path) -> dict:
    """视觉化 2：场景可视化"""
    text = episode_path.read_text(encoding='utf-8')
    scenes_in_ep = re.findall(r'\*\*场景\*\*[：:]\s*(\w+)', text)
    scene_ids = list(set(scenes_in_ep))

    approved_scenes = []
    if manifest_path and manifest_path.exists():
        m_data = json.loads(manifest_path.read_text(encoding='utf-8'))
        for asset in m_data.get('assets', []):
            if asset.get('type') == 'scene' and asset.get('status') == 'approved':
                approved_scenes.append(asset.get('asset_id', '?'))

    missing = [s for s in scene_ids if s not in approved_scenes]
    return {
        'name': '场景可视化',
        'standard': '剧本涉及的场景在 manifest 中有 approved 母图',
        'value': f'剧本{len(scene_ids)}场景, manifest {len(approved_scenes)} approved',
        'unit': '',
        'passed': len(missing) == 0,
        'severity': 'WARN' if missing else 'INFO',
        'detail': f'场景: {", ".join(scene_ids)}（manifest: {", ".join(approved_scenes)}）' if not missing else f'缺母图: {", ".join(missing)}（manifest 仅有 {", ".join(approved_scenes)}）',
        'category': 'visual',
        'blocking': False
    }


def check_visual_props(episode_path: Path) -> dict:
    """视觉化 3：道具可视化（剧本提及的道具是否登记）"""
    text = episode_path.read_text(encoding='utf-8')
    # 常见道具关键词
    prop_keywords = ['剑', '玉简', '佩剑', '符', '法器', '阵眼', '丹药', '灵脉', '玉佩', '玄铁', '玉盒', '锦盒', '图谱', '古籍']
    found_props = [k for k in prop_keywords if k in text]
    return {
        'name': '道具可视化',
        'standard': '关键道具关键词识别（玉简/佩剑/阵眼等）',
        'value': f'{len(found_props)} 个',
        'unit': '',
        'passed': True,  # 仅识别，不阻塞
        'severity': 'INFO',
        'detail': f'识别: {", ".join(found_props) if found_props else "无显著道具"}',
        'category': 'visual',
        'blocking': False
    }


def check_visual_camera_language(episode_path: Path) -> dict:
    """视觉化 4：镜头语言（EWS/WS/MS/CU/ECU 标注）"""
    text = episode_path.read_text(encoding='utf-8')
    # 找 ### SHxx_xx 段的镜头标注
    shot_sections = re.split(r'^###\s+SH\d+_\d+', text, flags=re.M)
    if len(shot_sections) <= 1:
        return {
            'name': '镜头语言',
            'standard': '每段标注镜头景别',
            'value': '0 段',
            'unit': '',
            'passed': False,
            'severity': 'WARN',
            'detail': '未发现 SHxx_xx 段落',
            'category': 'visual',
            'blocking': False
        }
    shot_sections = shot_sections[1:]  # 跳过第一个空段
    camera_tags = re.findall(r'(EWS|WS|MS|CU|ECU|FS|ELS|MS→CU|WS→CU|EWS→MS|ECU→MS|EWS→CU)', text)
    has_camera = []
    missing_camera = []
    for i, section in enumerate(shot_sections, 1):
        first_line = section.split('\n')[0]
        m = re.search(r'(EWS|WS|MS|CU|ECU|FS|ELS|EWS→MS|MS→CU|WS→CU|EWS→CU|ECU→MS)', first_line)
        if m:
            has_camera.append(m.group(1))
        else:
            missing_camera.append(f'SH{i:02d}')
    return {
        'name': '镜头语言',
        'standard': '每段标注镜头景别（EWS/WS/MS/CU/ECU）',
        'value': f'{len(has_camera)}/{len(shot_sections)} 段有标注',
        'unit': '',
        'passed': len(missing_camera) == 0,
        'severity': 'WARN' if missing_camera else 'INFO',
        'detail': f'景别: {", ".join(set(has_camera))}' if not missing_camera else f'缺标注: {", ".join(missing_camera)}',
        'category': 'visual',
        'blocking': False
    }


def check_visual_action_description(episode_path: Path) -> dict:
    """视觉化 5：动作可视化（每段有具体动作描述）"""
    text = episode_path.read_text(encoding='utf-8')
    # 找每段"画面时间轴"段，看动作数量
    action_blocks = re.findall(r'\*\*画面时间轴\*\*[：:]\s*\n((?:\s*[-*]\s*[^\n]+\n?)+)', text)
    total = len(action_blocks)
    short_actions = 0
    for block in action_blocks:
        # 找每条动作（- ...s）
        lines = re.findall(r'[-*]\s*([^\n]+)', block)
        if not lines:
            short_actions += 1
            continue
        # 每段应有 ≥3 条动作
        if len(lines) < 2:
            short_actions += 1
    return {
        'name': '动作可视化',
        'standard': '每段画面时间轴 ≥2 条具体动作',
        'value': f'{total - short_actions}/{total} 段达标',
        'unit': '',
        'passed': short_actions == 0,
        'severity': 'WARN' if short_actions > 0 else 'INFO',
        'detail': f'共 {total} 段，{short_actions} 段动作不足' if short_actions else f'{total} 段动作充足',
        'category': 'visual',
        'blocking': False
    }


def main():
    ap = argparse.ArgumentParser(description='Stage 0.4 视觉化审查')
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
        check_visual_characters(episode_path, manifest_path),
        check_visual_scenes(episode_path, manifest_path),
        check_visual_props(episode_path),
        check_visual_camera_language(episode_path),
        check_visual_action_description(episode_path),
    ]
    warns = sum(1 for c in checks if not c['passed'] and c['severity'] == 'WARN')

    report = {
        'stage': '0.4',
        'name': '视觉化审查（5 维度）',
        'timestamp': datetime.now().isoformat(),
        'project': str(project_dir),
        'episode': args.episode,
        'episode_file': str(episode_path),
        'manifest': str(manifest_path) if manifest_path else 'missing',
        'checks': checks,
        'warns': warns,
        'passed': warns == 0,
        'next_stage': '0.5 可生产性审查' if warns == 0 else '回 0.3 补剧本细节',
        'rule_version': f'stage0_rules v{STAGE0_RULES_VERSION}',
        'enabled_rules': enabled_rules('0.4_visual'),
    }

    source_dir = project_dir / 'source'
    out_path = source_dir / f'_check_0_4_visual_ep{args.episode}.json'
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

    print(f"\n=== Stage 0.4 视觉化审查 ===")
    print(f"剧本: {episode_path.name}")
    print(f"manifest: {manifest_path.name if manifest_path else '（未找到）'}")
    print(f"\n【5 维度检查】")
    for c in checks:
        icon = '✓' if c['passed'] else '⚠'
        print(f"  {icon} [{c['severity']}] {c['name']}: {c['detail']}")
    print(f"\n报告: {out_path}")
    print(f"总结: {warns} WARN（标记，不阻塞）")
    print(f"建议: {'进 0.5 可生产性审查' if warns == 0 else '回 0.3 补剧本细节'}")

    sys.exit(0 if warns == 0 else 1)


if __name__ == '__main__':
    main()
