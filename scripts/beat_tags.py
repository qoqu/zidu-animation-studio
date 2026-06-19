"""beat 标签体系 — Stage 0 结构骨架校验核心模块

v4.0 Stage 0 重新设计产物。
基于四部爆款剧本分析：情绪节奏结构完整性 > 数量阈值。

三层校验体系中的第一层（FAIL 硬门禁）实现。
五条硬门禁：开篇奇观/冲突、结尾钩子、反差人设、打脸循环、反转。

beat 标签格式：在镜头标题后加 [beat:标签名]
  示例：### SH01_01（0-3s）[beat:opening_wonder]

beat 标签四组（中英文双标）：
  开篇组：opening_wonder / opening_conflict / opening_reveal
  打脸循环组：underestimated → demonstration → face_slap
  反转组：reversal / reveal
  钩子组：hook_suspense / hook_crisis / hook_mystery / hook_twist
"""
import re
from pathlib import Path
from typing import List, Dict, Optional, Tuple


# ============================================================
# 一、beat 标签定义
# ============================================================

# 开篇组（任选1，必须出现在第一个镜头）
OPENING_BEATS = {
    'opening_wonder': '视觉奇观',
    'opening_conflict': '强冲突开场',
    'opening_reveal': '信息降落伞',
}

# 打脸循环组（三段式序列，至少1次完整循环，按顺序但不要求连续）
FACE_SLAP_BEATS = {
    'underestimated': '被低估/被轻视/被质疑',
    'demonstration': '展示实力/揭示身份/亮出底牌',
    'face_slap': '打脸时刻',
}

# 反转组（硬门禁，至少出现1个）
REVERSAL_BEATS = {
    'reversal': '剧情反转',
    'reveal': '身份揭露/真相揭露',
}

# 钩子组（任选1，必须出现在最后一个镜头）
HOOK_BEATS = {
    'hook_suspense': '悬念钩子',
    'hook_crisis': '危机钩子',
    'hook_mystery': '神秘钩子',
    'hook_twist': '反转钩子',
}

# 全部标签合集
ALL_BEATS = {**OPENING_BEATS, **FACE_SLAP_BEATS, **REVERSAL_BEATS, **HOOK_BEATS}

# 打脸循环正确顺序
FACE_SLAP_SEQUENCE = ['underestimated', 'demonstration', 'face_slap']


# ============================================================
# 二、标签提取
# ============================================================

def extract_beats(episode_path: Path) -> Dict[str, List[str]]:
    """从剧本中提取每个镜头的 beat 标签

    扫描 ### SHxx_xx 标题行中的 [beat:xxx] 标记。
    一个镜头可以有多个 beat 标签。

    返回: {"SH01_01": ["opening_wonder"], "SH02_01": ["underestimated"], ...}
    """
    text = episode_path.read_text(encoding='utf-8')
    result = {}

    # 匹配 ### SH01_01（0-3s）[beat:opening_wonder] 或 [beat:opening_wonder][beat:hook_suspense]
    # 镜头标题行
    pattern = r'^###\s+(SH\d+_\d+)[^\n]*?\[beat[:：]\s*([^\]]+)\]'
    for match in re.finditer(pattern, text, re.M):
        shot_id = match.group(1)
        beat_raw = match.group(2).strip()
        # 支持一个 [beat:xxx yyy] 里空格分隔多个标签
        beats = [b.strip().lower() for b in re.split(r'[\s,，]+', beat_raw) if b.strip()]
        if shot_id not in result:
            result[shot_id] = []
        result[shot_id].extend(beats)

    # 也支持多个 [beat:xxx][beat:yyy] 写法
    multi_pattern = r'^###\s+(SH\d+_\d+)[^\n]*?(\[beat[:：]\s*[^\]]+\]\s*)+'
    for match in re.finditer(multi_pattern, text, re.M):
        shot_id = match.group(1)
        full_line = match.group(0)
        all_beats = re.findall(r'\[beat[:：]\s*([^\]]+)\]', full_line)
        beats = []
        for b in all_beats:
            beats.extend([x.strip().lower() for x in re.split(r'[\s,，]+', b) if x.strip()])
        if shot_id not in result:
            result[shot_id] = []
        # 去重但保持顺序
        seen = set(result[shot_id])
        for b in beats:
            if b not in seen:
                result[shot_id].append(b)
                seen.add(b)

    return result


def get_shot_order(episode_path: Path) -> List[str]:
    """获取剧本中镜头的出场顺序"""
    text = episode_path.read_text(encoding='utf-8')
    matches = re.findall(r'^###\s+(SH\d+_\d+)', text, re.M)
    return matches


def get_first_and_last_shot(episode_path: Path) -> Tuple[Optional[str], Optional[str]]:
    """获取第一个和最后一个镜头ID"""
    shots = get_shot_order(episode_path)
    if not shots:
        return None, None
    return shots[0], shots[-1]


# ============================================================
# 三、五条硬门禁校验
# ============================================================

def check_opening(beats: Dict[str, List[str]], first_shot: Optional[str]) -> dict:
    """门禁1：开篇3秒有视觉奇观或强冲突

    第一个镜头必须标注 opening 相关 beat。
    """
    if not first_shot:
        return {
            'name': '开篇奇观/冲突',
            'passed': False,
            'severity': 'FAIL',
            'beat': None,
            'shot': None,
            'detail': '未找到任何镜头',
        }

    shot_beats = beats.get(first_shot, [])
    opening_hits = [b for b in shot_beats if b in OPENING_BEATS]

    passed = len(opening_hits) > 0
    return {
        'name': '开篇奇观/冲突',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'beat': opening_hits[0] if opening_hits else None,
        'shot': first_shot,
        'detail': f'{first_shot} [{opening_hits[0]}]' if passed else f'{first_shot} 缺少 opening beat 标签（opening_wonder/opening_conflict/opening_reveal）',
    }


def check_hook(beats: Dict[str, List[str]], last_shot: Optional[str]) -> dict:
    """门禁2：结尾有悬念钩子

    最后一个镜头必须标注 hook 相关 beat。
    """
    if not last_shot:
        return {
            'name': '结尾悬念钩子',
            'passed': False,
            'severity': 'FAIL',
            'beat': None,
            'shot': None,
            'detail': '未找到任何镜头',
        }

    shot_beats = beats.get(last_shot, [])
    hook_hits = [b for b in shot_beats if b in HOOK_BEATS]

    passed = len(hook_hits) > 0
    return {
        'name': '结尾悬念钩子',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'beat': hook_hits[0] if hook_hits else None,
        'shot': last_shot,
        'detail': f'{last_shot} [{hook_hits[0]}]' if passed else f'{last_shot} 缺少 hook beat 标签（hook_suspense/hook_crisis/hook_mystery/hook_twist）',
    }


def check_contrast(episode_path: Path) -> dict:
    """门禁3：主角有反差人设

    从元信息表或 design.json 中检查角色是否有反差描述。
    扫描 |contrast| 字段，或 character_profiles 中的反差关键词。
    """
    text = episode_path.read_text(encoding='utf-8')

    # 方式1：元信息表中有 contrast 字段
    has_contrast_field = bool(re.search(r'\|\s*contrast\s*\|', text, re.I))

    # 方式2：角色描述中有反差关键词
    contrast_keywords = ['废物', '天才', '隐藏', '伪装', '实则', '看似', '表面', '其实', '暗中', '扮猪吃虎']
    has_contrast_kw = any(kw in text for kw in contrast_keywords)

    # 方式3：character_profiles.json 存在且有 contrast 字段
    project_dir = episode_path.parent.parent.parent  # source/episodes/ -> source/ -> project/
    char_profile_path = project_dir / 'source' / 'character_profiles.json'
    has_json_contrast = False
    if char_profile_path.exists():
        try:
            import json
            data = json.loads(char_profile_path.read_text(encoding='utf-8'))
            for char in data.values() if isinstance(data, dict) else data:
                if isinstance(char, dict) and char.get('contrast'):
                    has_json_contrast = True
                    break
        except (json.JSONDecodeError, KeyError):
            pass

    passed = has_contrast_field or has_contrast_kw or has_json_contrast

    # 找到具体的反差描述
    detail = ''
    if has_contrast_field:
        m = re.search(r'\|\s*contrast\s*\|\s*([^\n|]+)\s*\|', text)
        detail = m.group(1).strip() if m else 'contrast 字段存在'
    elif has_contrast_kw:
        found = [kw for kw in contrast_keywords if kw in text]
        detail = f'检测到反差关键词: {", ".join(found)}'
    elif has_json_contrast:
        detail = 'character_profiles.json 含 contrast 字段'
    else:
        detail = '未检测到反差人设（需 contrast 字段或反差关键词）'

    return {
        'name': '反差人设',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': detail,
    }


def check_face_slap_cycle(beats: Dict[str, List[str]], shot_order: List[str]) -> dict:
    """门禁4：至少一次完整打脸循环

    打脸循环三段式：underestimated → demonstration → face_slap
    允许不连续，但必须按顺序出现。
    """
    # 收集所有打脸循环相关的 beat，按镜头顺序排列
    sequence_found = []
    for shot_id in shot_order:
        shot_beats = beats.get(shot_id, [])
        for b in FACE_SLAP_SEQUENCE:
            if b in shot_beats:
                sequence_found.append((shot_id, b))

    # 检查是否包含完整循环（按顺序）
    current_idx = 0  # 在 FACE_SLAP_SEQUENCE 中的位置
    cycle_complete = 0
    cycle_details = []

    for shot_id, beat in sequence_found:
        expected = FACE_SLAP_SEQUENCE[current_idx]
        if beat == expected:
            cycle_details.append(f'{shot_id}:{beat}')
            current_idx += 1
            if current_idx == len(FACE_SLAP_SEQUENCE):
                cycle_complete += 1
                current_idx = 0

    passed = cycle_complete >= 1
    return {
        'name': '打脸循环',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'cycle_count': cycle_complete,
        'cycle': cycle_details if cycle_complete > 0 else sequence_found,
        'detail': f'{cycle_complete} 次完整循环: {" → ".join(cycle_details)}' if passed else f'未检测到完整打脸循环（需要 underestimated → demonstration → face_slap 顺序），找到: {sequence_found or "无"}',
    }


def check_reversal(beats: Dict[str, List[str]], shot_order: List[str]) -> dict:
    """门禁5：至少一次反转/揭露

    反转组标签为硬门禁，至少出现1个。
    """
    reversal_found = []
    for shot_id in shot_order:
        shot_beats = beats.get(shot_id, [])
        for b in shot_beats:
            if b in REVERSAL_BEATS:
                reversal_found.append((shot_id, b))

    passed = len(reversal_found) > 0
    return {
        'name': '反转/揭露',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'reversals': reversal_found,
        'detail': f'{len(reversal_found)} 处反转: {", ".join(f"{s}:{b}" for s, b in reversal_found)}' if passed else '未检测到反转/揭露标签（reversal/reveal）',
    }


# ============================================================
# 四、批量校验入口
# ============================================================

def check_structure(episode_path: Path) -> dict:
    """运行全部五条结构骨架硬门禁

    返回:
    {
        'checks': [5个检查结果],
        'fails': int,
        'passed': bool,
        'beats': dict,  # 每个镜头的 beat 列表
        'shot_order': list,  # 镜头顺序
    }
    """
    beats = extract_beats(episode_path)
    shot_order = get_shot_order(episode_path)
    first_shot, last_shot = get_first_and_last_shot(episode_path)

    checks = [
        check_opening(beats, first_shot),
        check_hook(beats, last_shot),
        check_contrast(episode_path),
        check_face_slap_cycle(beats, shot_order),
        check_reversal(beats, shot_order),
    ]

    fails = sum(1 for c in checks if not c['passed'] and c['severity'] == 'FAIL')

    return {
        'checks': checks,
        'fails': fails,
        'passed': fails == 0,
        'beats': beats,
        'shot_order': shot_order,
    }


# ============================================================
# 五、beat 标签参考表（给文档/报告用）
# ============================================================

BEAT_REFERENCE = {
    'opening': OPENING_BEATS,
    'face_slap_cycle': FACE_SLAP_BEATS,
    'reversal': REVERSAL_BEATS,
    'hook': HOOK_BEATS,
}

BEAT_SEQUENCE_REQUIRED = {
    'face_slap_cycle': FACE_SLAP_SEQUENCE,
}


if __name__ == '__main__':
    """打印 beat 标签体系"""
    print('\n=== beat 标签体系 ===\n')

    print('【开篇组】（任选1，第一个镜头必须标注）:')
    for tag, desc in OPENING_BEATS.items():
        print(f'  [beat:{tag}]  {desc}')

    print('\n【打脸循环组】（至少1次完整循环，按顺序）:')
    for tag, desc in FACE_SLAP_BEATS.items():
        print(f'  [beat:{tag}]  {desc}')
    print(f'  顺序: {" → ".join(FACE_SLAP_SEQUENCE)}')

    print('\n【反转组】（硬门禁，至少1个）:')
    for tag, desc in REVERSAL_BEATS.items():
        print(f'  [beat:{tag}]  {desc}')

    print('\n【钩子组】（任选1，最后一个镜头必须标注）:')
    for tag, desc in HOOK_BEATS.items():
        print(f'  [beat:{tag}]  {desc}')

    print('\n五条硬门禁:')
    print('  1. 开篇奇观/冲突（第一个镜头有 opening beat）')
    print('  2. 结尾悬念钩子（最后一个镜头有 hook beat）')
    print('  3. 反差人设（contrast 字段或反差关键词）')
    print('  4. 打脸循环（underestimated → demonstration → face_slap 至少1次）')
    print('  5. 反转/揭露（reversal 或 reveal 至少1个）')
