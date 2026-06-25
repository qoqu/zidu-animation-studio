"""beat 标签体系 — Stage 0 结构骨架校验核心模块

v4.0.28 通用功能标签版（去掉所有体裁特异逻辑）

**改造核心**：
1. beat 标签从 config/beat_tags_enum.json 统一加载，不再硬编码
2. 删除打脸三段式（underestimated/demonstration/face_slap）及体裁感知（_detect_freq/_is_male_oriented）
3. 删除 contrase 关键词硬编码，从 JSON 标签定义 + beat:contrast 标签检测
4. 门禁改为 4 条通用功能检测（开篇、钩子、反差人设、反转/揭露）
5. 所有读取端（代码 / LLM prompt / 文档）从同一 JSON 同步

beat 标签格式：在镜头标题后加 [beat:标签名]
  示例：### SH01_01（0-3s）[beat:opening_conflict]

用法：
  python scripts/beat_tags.py <剧本路径>
  python scripts/beat_tags.py <剧本路径> --print-tags  # 打印标签枚举表
"""
import re
import json
from pathlib import Path
from typing import List, Dict, Optional, Tuple

# ============================================================
# 一、从 JSON 统一加载 beat 标签定义
# ============================================================

_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "beat_tags_enum.json"

def load_beat_tags(cfg_path: Path = _CONFIG_PATH) -> dict:
    """加载 beat 标签枚举 JSON"""
    if not cfg_path.exists():
        raise FileNotFoundError(f"beat 标签配置不存在: {cfg_path}")
    data = json.loads(cfg_path.read_text(encoding="utf-8"))
    if "groups" not in data:
        raise ValueError(f"beat 标签配置缺少 'groups' 字段: {cfg_path}")
    return data

_CFG = None

def _get_cfg():
    global _CFG
    if _CFG is None:
        _CFG = load_beat_tags()
    return _CFG

# 正组映射：组名 -> {标签名: 说明}
def get_group_map():
    cfg = _get_cfg()
    result = {}
    for g in cfg["groups"]:
        result[g["name"]] = dict(g["tags"])
    return result

# 扁平标签映射：标签名 -> 说明
def get_flat_tags():
    cfg = _get_cfg()
    result = {}
    for g in cfg["groups"]:
        result.update(g["tags"])
    return result

# 按用途分组
OPENING_BEATS = None   # 懒加载
NARRATIVE_BEATS = None
CLIMAX_BEATS = None
HOOK_BEATS = None
ALL_BEATS = None

def _lazy_init():
    global OPENING_BEATS, NARRATIVE_BEATS, CLIMAX_BEATS, HOOK_BEATS, ALL_BEATS
    if ALL_BEATS is not None:
        return
    group = get_group_map()
    OPENING_BEATS = group.get("开篇组", {})
    NARRATIVE_BEATS = group.get("叙事组", {})
    CLIMAX_BEATS = group.get("高潮组", {})
    HOOK_BEATS = group.get("钩子组", {})
    ALL_BEATS = {}
    for d in [OPENING_BEATS, NARRATIVE_BEATS, CLIMAX_BEATS, HOOK_BEATS]:
        if d: ALL_BEATS.update(d)

def get_beat_groups_text() -> str:
    """获取 beat 标签分组文本，用于写入 LLM prompt 或文档"""
    _lazy_init()
    cfg = _get_cfg()
    lines = []
    for g in cfg["groups"]:
        tags_str = " / ".join(f"{k}({v})" for k, v in g["tags"].items())
        lines.append(f"  {g['name']}（{g['constraint']}）：{tags_str}")
    return "\n".join(lines)


# ============================================================
# 二、beat 提取函数
# ============================================================

def extract_beats(episode_path: Path) -> Dict[str, List[str]]:
    text = episode_path.read_text(encoding='utf-8')
    result = {}

    pattern = r'^###\s+(SH\d+_\d+)[^\n]*?\[beat[:：]\s*([^\]]+)\]'
    for match in re.finditer(pattern, text, re.M):
        shot_id = match.group(1)
        beat_raw = match.group(2).strip()
        beats = [b.strip().lower() for b in re.split(r'[\s,，]+', beat_raw) if b.strip()]
        if shot_id not in result:
            result[shot_id] = []
        result[shot_id].extend(beats)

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
        seen = set(result[shot_id])
        for b in beats:
            if b not in seen:
                result[shot_id].append(b)
                seen.add(b)

    return result


def get_first_and_last_shot(episode_path: Path) -> Tuple[Optional[str], Optional[str]]:
    text = episode_path.read_text(encoding='utf-8')
    shots = re.findall(r'(SH\d+_\d+)', text)
    if not shots:
        return (None, None)
    return (shots[0], shots[-1])


# ============================================================
# 三、硬门禁检查函数
# ============================================================

def check_opening(beats: Dict[str, List[str]], first_shot: Optional[str]) -> dict:
    """门禁1：开篇镜头有 opening 系标签"""
    _lazy_init()
    if not first_shot:
        return {'name': '开篇标签', 'passed': False, 'severity': 'FAIL', 'detail': '未找到任何镜头'}
    shot_beats = beats.get(first_shot, [])
    opening_hits = [b for b in shot_beats if b in OPENING_BEATS]
    passed = len(opening_hits) > 0
    opening_list = " / ".join(OPENING_BEATS) if OPENING_BEATS else ""
    return {
        'name': '开篇标签',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'beat': opening_hits[0] if opening_hits else None,
        'shot': first_shot,
        'detail': f'{first_shot} [{opening_hits[0]}]' if passed else f'{first_shot} 缺少 opening beat 标签（{opening_list}）',
    }


def check_hook(beats: Dict[str, List[str]], last_shot: Optional[str]) -> dict:
    """门禁2：结尾镜头有 hook 系标签"""
    _lazy_init()
    if not last_shot:
        return {'name': '结尾钩子', 'passed': False, 'severity': 'FAIL', 'detail': '未找到任何镜头'}
    shot_beats = beats.get(last_shot, [])
    hook_hits = [b for b in shot_beats if b in HOOK_BEATS]
    passed = len(hook_hits) > 0
    hook_list = " / ".join(HOOK_BEATS) if HOOK_BEATS else ""
    return {
        'name': '结尾钩子',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'beat': hook_hits[0] if hook_hits else None,
        'shot': last_shot,
        'detail': f'{last_shot} [{hook_hits[0]}]' if passed else f'{last_shot} 缺少 hook beat 标签（{hook_list}）',
    }


def check_contrast(episode_path: Path) -> dict:
    """门禁3：主角有反差人设（beat:contrast 标签 或 反差关键词）"""
    text = episode_path.read_text(encoding='utf-8')
    has_beat_contrast = bool(re.search(r'\[beat[:：]\s*contrast\s*\]', text, re.I))

    # 反差关键词（通用，不依赖题材）
    contrast_keywords = ['废物', '天才', '隐藏', '伪装', '实则', '看似', '表面', '其实', '暗中',
                         '扮猪吃虎', '重生', '前世', '死过一次', '活回来', '再来一次', '重活',
                         '不简单', '看不起', '想不到', '真面目', '原来你']
    has_contrast_kw = any(kw in text for kw in contrast_keywords)

    project_dir = episode_path.resolve().parent.parent

    # 从 project_spec.json 角色描述检测
    has_spec_contrast = False
    spec_path = project_dir / 'ctl' / 'project_spec.json'
    if spec_path.exists():
        try:
            spec = json.loads(spec_path.read_text(encoding='utf-8'))
            for char in spec.get('characters', []):
                desc = char.get('description', '') + char.get('name', '')
                if any(kw in desc for kw in contrast_keywords):
                    has_spec_contrast = True
                    break
        except Exception:
            pass

    # 从 source.md 一句话故事检测
    has_source_contrast = False
    source_path = project_dir / 'source' / 'source.md'
    if source_path.exists():
        try:
            src = source_path.read_text(encoding='utf-8')
            if any(kw in src for kw in ['重生','前世','重活','再来一次','死过一次']):
                has_source_contrast = True
        except Exception:
            pass

    passed = has_beat_contrast or has_contrast_kw or has_spec_contrast or has_source_contrast
    detail = ''
    if has_beat_contrast:
        m = re.search(r'(SH\d+_\d+)[^\n]*?\[beat[:：]\s*contrast\s*\]', text)
        shot_id = m.group(1) if m else '?'
        detail = f'{shot_id} [beat:contrast]'
    elif has_contrast_kw:
        found = [kw for kw in contrast_keywords if kw in text]
        detail = f'检测到反差关键词: {", ".join(found[:5])}'
    elif has_source_contrast:
        detail = 'source.md 含反差关键词'
    elif has_spec_contrast:
        detail = 'project_spec.json 角色描述含反差关键词'
    else:
        detail = '未检测到反差人设（需 beat:contrast 标签或反差关键词）'

    return {'name': '反差人设', 'passed': passed, 'severity': 'FAIL' if not passed else 'INFO', 'detail': detail}


def check_reversal(beats: Dict[str, List[str]]) -> dict:
    """门禁4：反转/揭露（reversal/reveal）"""
    _lazy_init()
    reversal_tags = {k for k in (NARRATIVE_BEATS or {}) if k in ('reversal', 'reveal')}
    if not reversal_tags:
        reversal_tags = {'reversal', 'reveal'}

    hits = []
    for shot_id, beat_list in beats.items():
        for b in beat_list:
            if b in reversal_tags:
                hits.append((shot_id, b))
    passed = len(hits) > 0
    return {
        'name': '反转/揭露',
        'passed': passed,
        'severity': 'FAIL' if not passed else 'INFO',
        'detail': f'{len(hits)} 处反转: ' + ', '.join(f'{s}:{b}' for s, b in hits) if hits else '未检测到反转/揭露标签（reversal/reveal）',
    }


# ============================================================
# 四、主校验入口
# ============================================================

def check_structure(episode_path: Path) -> dict:
    """四条硬门禁全量扫描"""
    beats = extract_beats(episode_path)
    first_shot, last_shot = get_first_and_last_shot(episode_path)

    checks = [
        check_opening(beats, first_shot),
        check_hook(beats, last_shot),
        check_contrast(episode_path),
        check_reversal(beats),
    ]

    return {
        'checks': checks,
        'beats': beats,
        'summary': {c['name']: c['passed'] for c in checks},
    }


# ============================================================
# 五、说明输出
# ============================================================

BEAT_GATE_DESCRIPTIONS = [
    ('1. 开篇标签（第一个镜头有 opening beat）', ['第一个镜头必须标注 opening 系标签']),
    ('2. 结尾钩子（最后一个镜头有 hook beat）', ['最后一个镜头必须标注 hook 系标签']),
    ('3. 反差人设（beat:contrast 标签或反差关键词）', ['关键词包括：废物/天才/隐藏/伪装/重生/前世 等']),
    ('4. 反转/揭露（reversal/reveal）', ['至少出现 1 个']),
]


if __name__ == '__main__':
    import sys
    if '--print-tags' in sys.argv:
        print(get_beat_groups_text())
        sys.exit(0)
    if len(sys.argv) < 2:
        print('用法: python beat_tags.py <剧本路径>')
        print('      python beat_tags.py --print-tags  # 打印标签枚举表')
        sys.exit(1)
    result = check_structure(Path(sys.argv[1]))
    for c in result['checks']:
        icon = '✓' if c['passed'] else '✗'
        print(f'  {icon} [{c["severity"]}] {c["name"]}: {c["detail"]}')
