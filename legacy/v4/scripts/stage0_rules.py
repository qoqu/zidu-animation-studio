"""Stage 0 规则常量 — v4.0 三层校验体系

v3.1 Stage 0 治本改造产物。
v3.2 规则集中化。
v3.2.3 字数算法/钩子关键词/硬编码修复。
v4.0 三层校验重构：
  - 第一层 结构骨架校验（FAIL 硬门禁）：开篇奇观/结尾钩子/反差人设/打脸循环/反转
  - 第二层 视觉可拍性校验（WARN 软门禁）：视觉化密度/❌动作/⚠️动作/同镜角色/运镜/物理交互/空镜率
  - 第三层 节奏密度参考（INFO 不拦截）：字数/场景/台词/独白/旁白

v4.0.8 伪需求硬约束降级（B 方案，自渡拍板 2026-06-21 09:29）：
  - 9 条规则（字数/视觉/爽点/钩子/角色/场景/台词/旁白）统一一套参考值
  - 不分 30s/60s/90s/120s/long 5 档（5 档仅作为元信息保留）
  - 时长档位由 gen_episode_plan.py / script-format-standard.md 主导
  - check_0_2_to_0_3.py reference 层 severity 永远 INFO + blocking False
  - 9 条规则查询函数保留 `duration` 参数（兼容旧调用），但忽略档位

设计原则：
  1. 数量阈值不再拦截，降为参考值（v4.0）
  2. 结构完整性（beat 标签）替代数量校验（v4.0）
  3. 9 条规则统一一套（v4.0.8 B 方案）
  4. 5 档时长档位作为元信息保留（duration → tier）
  5. 视觉化要求保留但不卡死模型能力边界

规则分级：
  FAIL 级（阻塞）：5 条结构骨架门禁（beat_tags.py 实现）
  WARN 级（不阻塞）：7 条视觉可拍性校验
  INFO 级（参考值）：9 条数量指标（v4.0.8 9 条全统一单值）
"""
from typing import Literal
import sys
from pathlib import Path

# 让子进程 `python scripts/xxx.py` 也能找到 stage0_rules（cwd 是 scripts/ 时）
_HERE = Path(__file__).parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))

# ============================================================
# 一、集长档位（元信息保留，不参与 9 条规则分档）
# ============================================================
SHORT_30S = 30          # 30 秒短剧（A.1 后期拼接段）
MEDIUM_60S = 60         # 60 秒中剧（v3.2 沿用）
STANDARD_90S = 90       # 90 秒标准集（v4.0.6 主战场）
OPENING_120S = 120      # 120 秒首集/付费点集
LONG_DEFAULT = 300      # 5 分钟长剧（默认上限）
LONG_MAX = 600          # 10 分钟长剧（绝对上限）

# 时长档位速查表（元信息）
EPISODE_DURATION_TIERS = {
    'short_30s': SHORT_30S,
    'medium_60s': MEDIUM_60S,
    'standard_90s': STANDARD_90S,
    'opening_120s': OPENING_120S,
    'long': LONG_DEFAULT,
}


def get_tier(duration_sec: float) -> Literal['short_30s', 'medium_60s', 'standard_90s', 'opening_120s', 'long']:
    """按集长返回档位标签（v4.0.8 加 90/120 档）

    仅作为元信息分类，不参与 9 条规则分档。
    """
    if duration_sec <= SHORT_30S:
        return 'short_30s'
    elif duration_sec <= MEDIUM_60S:
        return 'medium_60s'
    elif duration_sec <= STANDARD_90S:
        return 'standard_90s'
    elif duration_sec <= OPENING_120S:
        return 'opening_120s'
    else:
        return 'long'


# ============================================================
# 二、9 条规则参考值（v4.0.8 B 方案：统一一套，不分档）
# 校准依据：
#   - script-format-standard.md：90/120s 集 500-700 字 / 5 句台词（首集可弹性 8 句）
#   - v3.2.1 爆款实战标杆：跨档统一 >=15 视觉 / >=3 爽点 / >=7 钩子
# 阈值不阻塞（INFO 级），仅作参考
# ============================================================

# 规则 1: 字数阈值（上限）— 90/120s 集 500-700 字 + 余量 300 = 1000
WORD_COUNT_MAX = 1000

# 规则 2: 视觉化密度（下限，关键词命中数）— v3.2.1 跨档统一 >=15
VISUAL_DENSITY_MIN = 15

# 规则 3: 爽点密度（下限，关键词命中数）— v3.2.1 跨档统一 >=3
SHUANG_DENSITY_MIN = 3

# 规则 4: 钩子密度（下限，关键词命中数）— v3.2.1 跨档统一 >=7
HOOK_DENSITY_MIN = 7

# 规则 5: 独白比例上限（旁白时长 / 集时长）— 按主技法分档（v3.2.1 拍板）
# 独白比例按主技法分档是真实逻辑（不同流派合法独白量不同），不分档不可简化为单值
SOLO_RATIO_MAX = {
    'technique': {
        '内驱式': 1.00,           # 100% 内心戏
        '对话式': 0.30,           # 30%  对话为主
        '能力展示': 0.60,         # 60%  能力演示
        '场景递进': 0.40,         # 40%  场景转换
    },
    'default': 0.40,                # v4.0.8 技法未指定时统一退化 40%
}

# 规则 6: 旁白比例上限 — 跨档统一 <=30%
NARRATION_RATIO_MAX = 0.30

# 规则 7: 角色上限 — 90/120s 集 5 角色（信息密度高）
CHAR_COUNT_MAX = 5

# 规则 8: 场景上限 — 90/120s 集 3 场景（场景密度高）
SCENE_COUNT_MAX = 3

# 规则 9: 台词上限（句数）— script-format 硬要求 5 句（首集/悬疑可弹性 8 句）
DIALOGUE_MAX = 5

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
    'default': 0.20,                  # v4.0.8 技法未指定时统一退化 20%
}


def fail_action_max() -> int:
    """❌ 等级动作上限"""
    return FAIL_ACTION_MAX


def empty_shot_ratio_min(technique: str, duration_sec: float = 0) -> float:
    """空镜率下限（按主技法分档，未指定统一退化）"""
    if technique in EMPTY_SHOT_RATIO_MIN['technique']:
        return EMPTY_SHOT_RATIO_MIN['technique'][technique]
    return EMPTY_SHOT_RATIO_MIN['default']


# ============================================================
# 三、查询函数（v4.0.8 B 方案：返回单值，duration 参数保留兼容）
# ============================================================
def word_count_max(duration_sec: float = 0) -> int:
    """字数上限（v4.0.8 不分档，duration 参数仅作兼容）"""
    return WORD_COUNT_MAX


def visual_density_min(duration_sec: float = 0) -> int:
    """视觉化密度下限（不分档）"""
    return VISUAL_DENSITY_MIN


def shuang_density_min(duration_sec: float = 0, act: str = None) -> int:
    """爽点密度下限（不分档，act 参数仅作兼容）"""
    return SHUANG_DENSITY_MIN


def hook_density_min(duration_sec: float = 0) -> int:
    """钩子密度下限（不分档）"""
    return HOOK_DENSITY_MIN


def solo_ratio_max(technique: str = '', duration_sec: float = 0) -> float:
    """独白比例上限（按主技法分档，未指定统一退化 40%）"""
    if technique in SOLO_RATIO_MAX['technique']:
        return SOLO_RATIO_MAX['technique'][technique]
    return SOLO_RATIO_MAX['default']


def narration_ratio_max(duration_sec: float = 0) -> float:
    """旁白比例上限（不分档）"""
    return NARRATION_RATIO_MAX


def char_count_max(duration_sec: float = 0) -> int:
    """角色上限（不分档）"""
    return CHAR_COUNT_MAX


def scene_count_max(duration_sec: float = 0) -> int:
    """场景上限（不分档）"""
    return SCENE_COUNT_MAX


def dialogue_max(duration_sec: float = 0) -> int:
    """台词句数上限（不分档）"""
    return DIALOGUE_MAX


# ============================================================
# 四、规则分级（v4.0 三层校验）
# ============================================================

# 第一层：结构骨架校验（FAIL 硬门禁）— 由 beat_tags.py 实现
# 5 条：开篇奇观/冲突、结尾钩子、反差人设、打脸循环、反转
STRUCTURE_RULES = [
    'opening',       # 开篇3秒视觉奇观或强冲突
    'hook',          # 结尾悬念钩子
    'contrast',      # 主角反差人设
    'face_slap',     # 打脸循环（underestimated→demonstration→face_slap）
    'reversal',      # 反转/揭露（reversal/reveal）
]

# 第二层：视觉可拍性校验（WARN 软门禁，不阻塞）
VISUAL_CHECK_RULES = [
    'visual_density',      # 视觉化密度（保留但不拦截）
    'fail_actions',        # ❌ 等级动作
    'warn_actions',        # ⚠️ 等级动作
    'chars_per_shot',      # 同镜角色数
    'camera_complexity',   # 运镜复杂度
    'physical_interactions', # 物理交互
    'empty_shot_ratio',    # 空镜率
]

# 第三层：节奏密度参考（INFO 纯信息，不拦截）
REFERENCE_RULES = [
    'word_count',     # 字数
    'scene_count',    # 场景数
    'dialogue_count', # 台词数
    'solo_ratio',     # 独白比例
    'narration_ratio', # 旁白比例
    'shuang_density', # 爽点密度
    'hook_density',   # 钩子密度
    'char_count',     # 角色数
]

# ============================================================
# 五、各阶段启用规则清单（给 5 个 check 脚本用）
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
        'structure',                        # v4.0: 5 条结构骨架硬门禁
        'visual_density', 'fail_actions', 'warn_actions',  # v4.0: 视觉可拍性 WARN
        'chars_per_shot', 'camera_complexity', 'physical_interactions', 'empty_shot_ratio',
        'word_count', 'scene_count', 'dialogue_count',    # v4.0: 参考值 INFO
        'solo_ratio', 'narration_ratio', 'shuang_density', 'hook_density', 'char_count',
        'core_conflict', 'hook', 'metadata', 'paywall',   # 保留原有设计规则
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
    # v3.2.3 修复：去掉裸 ？（匹配所有问号导致虚高），改为疑问句尾词组合
    "悬念": r"(为什么|怎么|什么|到底|如何|为何|岂不|究竟是|难道|莫非|莫不是|怎么会|怎么可能)",
    "危机": r"(危险|逃|死亡|被杀|遇袭|陷阱|围|追|杀|爆炸|尸|诡|废土|末世|杀机|暴露)",
    "神秘": r"(突然|猛然|骤然|刹那间|异变|异常|诡异|灵气|诡|神文|汉字|法宝)",
    "转折": r"(但是|然而|可是|谁知|哪知|不料|没成想|却|竟然|居然)",
}


# ============================================================
# 六、当前版本与来源说明
# ============================================================
STAGE0_RULES_VERSION = '4.0.22'
SOURCE = (
    'v4.0.8 伪需求硬约束降级（B 方案）：9 条规则统一参考值 + 5 档时长元信息保留（自渡拍板 2026-06-21 09:29）。\n'
    'v4.0.22 新增 Stage 1 立项第 7 门禁「美术基底锁定」：项目立项时必须从 13 套基底中选 1 套（详见 prompts/_style_baselines/style_baselines.json），\n'
    '避免跨模型/跨 prompt 画风分裂（yujian_yihuafei 沉没成本 ¥8.40 教训）。\n'
    'v4.0.31 基底前移至 Stage 0.0 预检阶段：与频段、调性同级作为阻塞项第 6 项（check_stage0_readiness.check_style_baseline_confirmed）。\n'
    'Stage 1 第 4 项 style_baseline_locked 降级为二次自检（默认通过）；强制选择仍由 Stage 0.0 把守。'
)


# ============================================================
# 七、Stage 1 立项第 7 门禁（v4.0.22 新增；v4.0.31 降级为二次自检）
# ============================================================
# 背景：
#   - 2026-06-22 yujian_yihuafei 项目跨模型/跨 prompt 画风分裂，沉没成本 ¥8.40
#   - 根因：未在立项时锁定美术基底，导致角色/场景 prompt 模型不统一
# 治本（v4.0.31 升级）：
#   - 基底选择前移至 Stage 0.0 预检阶段，与频段、调性同级作为交互阻塞项
#   - check_stage0_readiness.py: check_style_baseline_confirmed 强制 13 套之一
#   - 写 project_spec.json.style_baseline = '<baseline_id>'（Stage 0.0 已写）
#   - 所有 prompt 强制注入该基底 prefix + global_suffix + 该基底 negative
#   - 跨 Stage 切基底 = 警告，可由 user override 但需记录理由
# 位置（v4.0.31 调整）：
#   - 强制选基底：Stage 0.0 预检（阻塞门禁第 6 项）
#   - Stage 1 第 4 项：降级为二次自检（默认通过，引用 Stage 0.0 已选字段）
STAGE1_GATES = [
    'cost_estimate',              # 1. 成本估算
    'model_audit',                # 2. 模型能力审计
    'character_consistency_path', # 3. 角色一致性路线选择
    'style_baseline_locked',      # 4. 美术基底锁定（v4.0.22 新增）
    'market_competition',         # 5. 市场竞争评估
    'compliance_check',           # 6. 合规检查
]

# v4.0.22 美术基底可用清单（保持与 style_baselines.json 一致）
STYLE_BASELINE_IDS = [
    'anime_tv_standard',          # 1. 标准赛璐璐动画原画
    'anime_tv_ghibli',            # 2. 吉卜力剧场版精致动画基底
    'shonen_jump',                # 3. 周刊少年Jump彩漫基底
    'shojo_romance',              # 4. 日系少女漫画基底
    'korean_modern',              # 5. 标准韩式彩色薄涂条漫基底
    'korean_painterly',           # 6. 韩漫厚涂写实基底
    'guofeng_2d',                 # 7. 二次元国风二维动画基底
    'guofeng_ink',                # 8. 国风条漫水墨彩漫基底
    'retro_ova',                  # 9. 90年代复古日系OVA老动画胶片基底
    'cinematic_realistic',        # 10. 电影感写实影视漫基底
    'flat_illustration',          # 11. 扁平日系插漫基底
    'q版_chibi',                  # 12. Q版卡通漫基底
    'realistic_costume_drama',    # 13. 古装剧真人摄影级写实国风基底
]


def is_valid_baseline(baseline_id: str) -> bool:
    """校验美术基底 ID 是否在 13 套标准清单中"""
    return baseline_id in STYLE_BASELINE_IDS


def style_baseline_gate_check(project_spec: dict) -> dict:
    """Stage 1 立项第 7 门禁自检

    Args:
        project_spec: 项目 ctl/project_spec.json 内容

    Returns:
        dict: {'pass': bool, 'baseline': str|None, 'reason': str|None}
    """
    baseline = project_spec.get('style_baseline')
    if not baseline:
        return {
            'pass': False,
            'baseline': None,
            'reason': 'project_spec.json 缺少 style_baseline 字段。Stage 1 立项必须从 13 套基底中选 1 套。'
        }
    if not is_valid_baseline(baseline):
        return {
            'pass': False,
            'baseline': baseline,
            'reason': f'style_baseline={baseline} 不在 13 套标准清单中。可用: {", ".join(STYLE_BASELINE_IDS)}'
        }
    return {'pass': True, 'baseline': baseline, 'reason': None}


if __name__ == '__main__':
    """打印 9 条规则统一参考值 + 时长档位元信息表"""
    print(f'\n=== Stage 0 规则 v{STAGE0_RULES_VERSION} ===')
    print(f'来源: {SOURCE}\n')

    print(f'【9 条规则统一参考值】（v4.0.8 B 方案，不分档）')
    print(f'{"规则":<14} {"参考值":<10} {"依据"}')
    print('-' * 60)
    print(f'{"字数<=":<12} {WORD_COUNT_MAX:<10} script-format 500-700 + 300 余量')
    print(f'{"视觉化>=":<12} {VISUAL_DENSITY_MIN:<10} v3.2.1 跨档统一')
    print(f'{"爽点>=":<12} {SHUANG_DENSITY_MIN:<10} v3.2.1 跨档统一')
    print(f'{"钩子>=":<12} {HOOK_DENSITY_MIN:<10} v3.2.1 跨档统一')
    print(f'{"角色<=":<12} {CHAR_COUNT_MAX:<10} script-format 信息密度')
    print(f'{"场景<=":<12} {SCENE_COUNT_MAX:<10} script-format 场景密度')
    print(f'{"台词<=":<12} {DIALOGUE_MAX:<10} script-format 硬要求 5 句')
    print(f'{"旁白<=":<12} {int(NARRATION_RATIO_MAX*100)}%{"":<7}     v3.2.1 跨档统一 30%')

    print(f'\n独白上限（按主技法，真实逻辑不分档）:')
    for tech, ratio in SOLO_RATIO_MAX['technique'].items():
        print(f'  {tech}: {int(ratio*100)}%')
    print(f'独白上限（未指定技法）: {int(SOLO_RATIO_MAX["default"]*100)}%')

    print(f'\n时长档位（元信息保留，不参与规则分档）:')
    for tier, sec in EPISODE_DURATION_TIERS.items():
        print(f'  {tier}: {sec}s')
    print(f'  max: {LONG_MAX}s（10 分钟绝对上限）')

    print(f'\nStage 0 预检 12 项:')
    for i, rule in enumerate(STAGE0_READINESS_12, 1):
        print(f'  {i}. {rule}')

    print(f'\n各阶段启用规则:')
    for stage, rules in ENABLED_RULES.items():
        print(f'  {stage}: {", ".join(rules)}')
