"""Stage 0 规则常量 — 9 条规则爆款实战标杆值（v3.2.2 自渡拍板校准版）

v3.1 Stage 0 治本改造产物。
v3.2 自渡规则修改最终建议表（4 部爆款校准通过率 89%-100%）落地。
v3.2.2 自渡拍板加项：0.0 预检 12 项阈值 + ❌ 动作上限 + 空镜率下限全部进 stage0_rules。

设计原则：
  1. 11 条规则集中定义（避免各 check 脚本阈值漂移）
  2. 单点修改全部生效
  3. 提供 5 个 check 脚本的"启用规则清单"

11 条规则 + 标杆值（v3.2.2 自渡拍板）：
  - 字数:        30s<=700 / 60s<=1500 / 长集<=1500
  - 视觉化:      跨档 >=15
  - 爽点:        跨档 >=3
  - 钩子:        跨档 >=7
  - 独白上限:    主技法分档（内驱式 100% / 对话式 30% / 能力展示 60% / 场景递进 40%）
  - 旁白上限:    跨档 <=30%
  - 角色:        30s<=5 / 60s<=10 / 长集<=10
  - 场景:        30s<=3 / 60s<=6 / 长集<=6
  - 台词:        30s<=50 / 60s<=30 / 长集<=30
  - stage0_12 项: 0.0 预检 12 项硬门禁 + 12 项判定阈值
  - ❌ 动作:     <= 1
  - 空镜率:      按主技法分档（内驱 20% / 对话 10% / 能力 30% / 递进 30%）
"""
from typing import Literal
import sys
from pathlib import Path

# 让子进程 `python scripts/xxx.py` 也能找到 stage0_rules（cwd 是 scripts/ 时）
_HERE = Path(__file__).parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

# ============================================================
# 一、集长档位
# ============================================================
SHORT_30S = 30      # 30 秒短剧
MEDIUM_60S = 60     # 60 秒中剧
LONG_DEFAULT = 300  # 5 分钟长剧（默认上限）
LONG_MAX = 600      # 10 分钟长剧（绝对上限）


def get_tier(duration_sec: float) -> Literal['short_30s', 'medium_60s', 'long']:
    """按集长返回档位标签"""
    if duration_sec <= 30:
        return 'short_30s'
    elif duration_sec <= 60:
        return 'medium_60s'
    else:
        return 'long'


# ============================================================
# 二、9 条规则爆款实战标杆值（v3.2.1 自渡拍板）
# ============================================================

# 规则 1: 字数阈值（上限）
WORD_COUNT_MAX = {
    'short_30s': 700,
    'medium_60s': 1500,
    'long': 1500,         # v3.2.1 长集改 1500
}

# 规则 2: 视觉化密度（下限，关键词命中数）—— v3.2.1 跨档统一 >=15
VISUAL_DENSITY_MIN = {
    'short_30s': 15,
    'medium_60s': 15,
    'long': 15,
}

# 规则 3: 爽点密度（下限，关键词命中数）—— v3.2.1 跨档统一 >=3
SHUANG_DENSITY_MIN = {
    'short_30s': 3,
    'medium_60s': 3,
    'long': 3,
}

# 规则 4: 钩子密度（下限，关键词命中数）—— v3.2.1 跨档统一 >=7
HOOK_DENSITY_MIN = {
    'short_30s': 7,
    'medium_60s': 7,
    'long': 7,
}

# 规则 5: 独白比例上限（旁白时长 / 集时长）—— v3.2.1 主技法分档
SOLO_RATIO_MAX = {
    'technique': {
        '内驱式': 1.00,           # 100% 内心戏
        '对话式': 0.30,           # 30%  对话为主
        '能力展示': 0.60,         # 60%  能力演示
        '场景递进': 0.40,         # 40%  场景转换
    },
    'default_by_tier': {           # 技法未指定时的退化阈值
        'short_30s': 0.50,        # 30s 集退化到 50%
        'medium_60s': 0.40,
        'long': 0.40,
    },
}

# 规则 6: 旁白比例上限 —— v3.2.1 跨档统一 <=30%
NARRATION_RATIO_MAX = {
    'short_30s': 0.30,
    'medium_60s': 0.30,
    'long': 0.30,
}

# 规则 7: 角色上限 —— v3.2.1 30s<=5 / 长集<=10
CHAR_COUNT_MAX = {
    'short_30s': 5,
    'medium_60s': 10,
    'long': 10,
}

# 规则 8: 场景上限 —— v3.2.1 30s<=3 / 长集<=6
SCENE_COUNT_MAX = {
    'short_30s': 3,
    'medium_60s': 6,
    'long': 6,
}

# 规则 9: 台词上限（句数）—— v3.2.1 30s<=50 / 长集<=30
DIALOGUE_MAX = {
    'short_30s': 50,
    'medium_60s': 30,
    'long': 30,
}

# 规则 10: stage0 0.0 预检 12 项硬门禁
STAGE0_READINESS_12 = [
    'novel_wordcount',           # 1. 小说字数 >=1万字
    'novel_chapter_count',       # 2. 章节数 >=3
    'novel_encoding',            # 3. 文本编码 UTF-8
    'genre_freq_confirmed',      # 4. 频段已确认
    'genre_tone_confirmed',      # 5. 调性已确认
    'character_count',           # 6. 主要角色 >=3
    'main_conflict',             # 7. 核心冲突明确
    'satisfying_points',         # 8. 爽点清单
    'hook_density',              # 9. 钩子密度
    'visual_density',            # 10. 视觉化密度
    'high_tension_scenes',       # 11. 高张力场景
    'narrative_technique',       # 12. 主技法已指定
]

# 规则 10b: stage0 0.0 预检 12 项的判定阈值（v3.2.1 自渡拍板加项）
# None 表示该项只判 bool 不阈值；其余为下限/上限
STAGE0_READINESS_THRESHOLDS = {
    'novel_wordcount': 10000,         # 字数 >= 1 万
    'novel_chapter_count': 3,         # 章节数 >= 3
    'novel_encoding': None,           # 只判编码 (UTF-8)
    'genre_freq_confirmed': None,     # 只判 bool (用户拍板)
    'genre_tone_confirmed': None,     # 只判 bool (用户拍板)
    'character_count': 3,             # 主要角色 >= 3
    'main_conflict': 1,               # 核心冲突 >= 1
    'satisfying_points': 3,           # 爽点数 >= 3（与 9 条规则"爽点"一致）
    'hook_density': 7,                # 钩子数 >= 7（与 9 条规则"钩子"一致）
    'visual_density': 15,             # 视觉化关键词 >= 15（与 9 条规则"视觉化"一致）
    'high_tension_scenes': 3,         # 高张力场景 >= 3
    'narrative_technique': None,      # 只判指定
}


def readiness_threshold(rule_id: str):
    """查 0.0 预检某项的判定阈值（None 表示只判 bool）"""
    return STAGE0_READINESS_THRESHOLDS.get(rule_id)


# 规则 11: 生产规则加项阈值（v3.2.1 自渡拍板加项）

# 11.1 ❌ 等级动作上限（超过 = 生产风险，剧本报 WARN/FAIL）
FAIL_ACTION_MAX = 1                  # 整套剧 ❌ 动作 <= 1

# 11.2 空镜率下限（按主技法分档，节奏切分）
EMPTY_SHOT_RATIO_MIN = {
    'technique': {
        '内驱式': 0.20,              # 内心戏 20%（少镜头+留白）
        '对话式': 0.10,              # 对话为主 10%（少空镜防拖）
        '能力展示': 0.30,            # 能力展示 30%（多空镜承转）
        '场景递进': 0.30,            # 场景递进 30%（空镜做切场）
    },
    'default_by_tier': {              # 技法未指定时退化
        'short_30s': 0.20,
        'medium_60s': 0.15,
        'long': 0.10,
    },
}


def fail_action_max() -> int:
    """❌ 等级动作上限"""
    return FAIL_ACTION_MAX


def empty_shot_ratio_min(technique: str, duration_sec: float) -> float:
    """空镜率下限（按主技法分档，未指定按档位退化）"""
    if technique in EMPTY_SHOT_RATIO_MIN['technique']:
        return EMPTY_SHOT_RATIO_MIN['technique'][technique]
    return EMPTY_SHOT_RATIO_MIN['default_by_tier'][get_tier(duration_sec)]


# ============================================================
# 三、查询函数（按 duration 走分档）
# ============================================================
def word_count_max(duration_sec: float) -> int:
    """字数上限"""
    return WORD_COUNT_MAX[get_tier(duration_sec)]


def visual_density_min(duration_sec: float) -> int:
    """视觉化密度下限"""
    return VISUAL_DENSITY_MIN[get_tier(duration_sec)]


def shuang_density_min(duration_sec: float, act: str = None) -> int:
    """爽点密度下限（v3.2.1 跨档统一 3，按幕分档已废弃）"""
    return SHUANG_DENSITY_MIN[get_tier(duration_sec)]


def hook_density_min(duration_sec: float) -> int:
    """钩子密度下限"""
    return HOOK_DENSITY_MIN[get_tier(duration_sec)]


def solo_ratio_max(technique: str, duration_sec: float) -> float:
    """独白比例上限（按主技法，未指定按档位退化）"""
    if technique in SOLO_RATIO_MAX['technique']:
        return SOLO_RATIO_MAX['technique'][technique]
    return SOLO_RATIO_MAX['default_by_tier'][get_tier(duration_sec)]


def narration_ratio_max(duration_sec: float) -> float:
    """旁白比例上限"""
    return NARRATION_RATIO_MAX[get_tier(duration_sec)]


def char_count_max(duration_sec: float) -> int:
    """角色上限"""
    return CHAR_COUNT_MAX[get_tier(duration_sec)]


def scene_count_max(duration_sec: float) -> int:
    """场景上限"""
    return SCENE_COUNT_MAX[get_tier(duration_sec)]


def dialogue_max(duration_sec: float) -> int:
    """台词句数上限"""
    return DIALOGUE_MAX[get_tier(duration_sec)]


# ============================================================
# 四、各阶段启用规则清单（给 5 个 check 脚本用）
# ============================================================
ENABLED_RULES = {
    '0.0_readiness': [
        'word_count', 'stage0_12',         # 字数阈值 + 12 项门禁
    ],
    '0.1_to_0.2': [
        'word_count', 'shuang', 'hook',     # 素材阶段：字数、爽点数、钩子数
        'char_count',                       # 角色阵容
    ],
    '0.2_to_0.3': [
        'word_count', 'visual', 'shuang', 'hook',
        'solo', 'narration', 'char_count', 'scene_count', 'dialogue',  # 设计规则 9 项
    ],
    '0.4_visual': [
        'visual', 'char_count', 'scene_count',  # 视觉化 3 维
    ],
    '0.5_producibility': [
        'narration', 'char_count', 'scene_count',  # 字幕/资产/门禁 4 项
    ],
}


def enabled_rules(stage_id: str) -> list:
    """返回该阶段启用的规则列表"""
    return ENABLED_RULES.get(stage_id, [])


# ============================================================
# 五、关键词表（共享给 4 类密度检查）
# ============================================================
VISUAL_KEYWORDS = {
    "打斗": r"(打|战|出手|掌|剑|斩|杀|击败|轰|斗|拳|击|御|挥|挡|闪|爆|血|碎|打飞|打翻)",
    "环境": r"(大殿|山门|城|废墟|街道|荒原|洞府|教室|农场|工厂|金库|冥府|温室|镇神碑|碧游宫|金鳌岛|海河镇|深山|悬崖|森林|太清宗|基地|废土|荒野|龙宫|正殿|正门|出口|入口|洞|口|山门)",
    "特殊": r"(法宝|变异|诡异|神文|汉字|S级|冥币|异象|大罗|三花|灵气|诡币|异能|丧尸|晶核|空间|神力|神纹|共鸣|镇|剑|刀|戟|法器|灵宝|阵|符|丹药|诀|法力|神通)",
    "身份": r"(弟子|掌门|老祖|老板|员工|长老|师兄|师姐|老师|师傅|师尊|穿越者|大师兄|重生者|金仙|圣人|阐教|截教|凡人|神豪|系统|位|级|层|等)",
}

SHUANG_KEYWORDS = {
    "装X": r"(本座|小爷|区区|雕虫小技|何足挂齿|不配|可笑|可笑至极|可笑可笑|笑)",
    "打脸": r"(震惊|傻了|怎么可能|不可能|跪|臣服|颤抖|呆住|愣住了|哑口无言|目瞪口呆|失声)",
    "变强": r"(突破|灵压|杀意|法力|神通|境界|修为|威压|法术|一剑|一拳|一掌|一棒|一戟|一枪)",
    "显摆": r"(看|看好了|睁大眼睛|睁大你的眼睛|看清楚|竖起耳朵|听好|我数三下)",
    "反转": r"(原来|竟然|居然|没想到|没想到吧|殊不知)",
}

HOOK_KEYWORDS = {
    "悬念": r"(？|为什么|怎么|什么|谁|哪|到底|如何|为何|岂不)",
    "危机": r"(危险|逃|死亡|被杀|遇袭|陷阱|围|追|杀|爆炸|尸|诡|废土|末世|杀机|暴露)",
    "神秘": r"(突然|猛然|骤然|刹那间|异变|异常|诡异|灵气|诡|神文|汉字|法宝)",
    "转折": r"(但是|然而|可是|谁知|哪知|不料|没成想|却|竟然|居然)",
}


# ============================================================
# 六、当前版本与来源说明
# ============================================================
STAGE0_RULES_VERSION = '3.2.2'
SOURCE = '自渡规则修改最终建议表 (2026-06-18 23:12) + 4 部爆款校准通过率 89%-100% + 加项 (0.0 预检 12 阈值 + ❌ 动作 + 空镜率)'


if __name__ == '__main__':
    """打印 9 条规则标杆值 + 档位对照表"""
    print(f'\n=== Stage 0 规则 v{STAGE0_RULES_VERSION} ===')
    print(f'来源: {SOURCE}\n')

    print(f'{"规则":<14} {"30s 集":<10} {"60s 集":<10} {"长集":<10}')
    print('-' * 50)
    print(f'{"字数<=":<12} {WORD_COUNT_MAX["short_30s"]:<10} {WORD_COUNT_MAX["medium_60s"]:<10} {WORD_COUNT_MAX["long"]:<10}')
    print(f'{"视觉化>=":<12} {VISUAL_DENSITY_MIN["short_30s"]:<10} {VISUAL_DENSITY_MIN["medium_60s"]:<10} {VISUAL_DENSITY_MIN["long"]:<10}')
    print(f'{"爽点>=":<12} {SHUANG_DENSITY_MIN["short_30s"]:<10} {SHUANG_DENSITY_MIN["medium_60s"]:<10} {SHUANG_DENSITY_MIN["long"]:<10}')
    print(f'{"钩子>=":<12} {HOOK_DENSITY_MIN["short_30s"]:<10} {HOOK_DENSITY_MIN["medium_60s"]:<10} {HOOK_DENSITY_MIN["long"]:<10}')
    print(f'{"角色<=":<12} {CHAR_COUNT_MAX["short_30s"]:<10} {CHAR_COUNT_MAX["medium_60s"]:<10} {CHAR_COUNT_MAX["long"]:<10}')
    print(f'{"场景<=":<12} {SCENE_COUNT_MAX["short_30s"]:<10} {SCENE_COUNT_MAX["medium_60s"]:<10} {SCENE_COUNT_MAX["long"]:<10}')
    print(f'{"台词<=":<12} {DIALOGUE_MAX["short_30s"]:<10} {DIALOGUE_MAX["medium_60s"]:<10} {DIALOGUE_MAX["long"]:<10}')
    print(f'{"旁白<=":<12} {int(NARRATION_RATIO_MAX["short_30s"]*100)}%{"":<7} {int(NARRATION_RATIO_MAX["medium_60s"]*100)}%{"":<7} {int(NARRATION_RATIO_MAX["long"]*100)}%{"":<7}')

    print(f'\n独白上限（按主技法）:')
    for tech, ratio in SOLO_RATIO_MAX['technique'].items():
        print(f'  {tech}: {int(ratio*100)}%')
    print(f'\n独白上限（按档位退化）:')
    for tier, ratio in SOLO_RATIO_MAX['default_by_tier'].items():
        print(f'  {tier}: {int(ratio*100)}%')

    print(f'\nStage 0 预检 12 项:')
    for i, rule in enumerate(STAGE0_READINESS_12, 1):
        print(f'  {i}. {rule}')

    print(f'\n各阶段启用规则:')
    for stage, rules in ENABLED_RULES.items():
        print(f'  {stage}: {", ".join(rules)}')
