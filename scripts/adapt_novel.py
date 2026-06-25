#!/usr/bin/env python3
"""
小说素材提取脚本 - 采素材版
功能:不分析小说,而是提取可拍的素材——核心冲突、爽点、钩子、高张力片段
核心逻辑:小说是原材料,拆了重新建,不是照着原样缩印
输出:哪些点值得拍 + 哪些必须删 + 怎么重构
"""

import re
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)
import json
import argparse
import sys
from pathlib import Path
from datetime import datetime

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

# 配置路径 — genre_keywords.json 外部化
_CONFIG_DIR = Path(__file__).resolve().parent.parent / "config"
_GENRE_KEYWORDS_PATH = _CONFIG_DIR / "genre_keywords.json"

# 加载外部配置（带 fallback）
def _load_genre_config() -> dict:
    default = {
        "high_potential_genres": {
            "新中式职业修仙": ["符箓师", "丹师", "阵法师", "堪舆师", "职业修仙", "轻系统"],
            "成长型系统": ["边境战场", "朝堂权谋", "民生治理", "代价机制", "系统"],
            "近地写实机甲": ["机甲", "工业", "2040", "2060", "救援", "制造"],
            "悬疑探案": ["法医", "痕迹检验", "文物警察", "缉私警察", "单元案", "探案"],
            "中式克苏鲁": ["克苏鲁", "民俗", "山海经", "道家", "规则怪谈", "探案"],
            "都市职场逆袭": ["芯片", "外贸", "建筑", "农业", "职场", "逆袭", "无金手指"],
            "大女主事业脑": ["大女主", "事业", "女性成长", "独立", "双向奔赴", "重生", "复仇", "觉醒", "掌控", "翻身"],
            "末世经营": ["末世", "经营", "基建", "安全屋", "招募", "重建"],
            "直播规则怪谈": ["直播", "规则怪谈", "弹幕", "副本", "闯关"]
        },
        "forbidden_genres": ["历史", "四大名著", "都市修仙", "都市道士", "传统霸总", "无脑战神", "废柴修仙", "婆媳", "血腥暴力", "恐怖", "种马", "后宫"],
        "male_freq_keywords": ["战神", "玄幻", "修仙", "系统", "异能", "末日", "机甲", "悬疑", "探案"],
        "female_freq_keywords": ["甜宠", "霸总", "重生", "逆袭", "萌宝", "女强", "恋爱", "宫斗", "宅斗"],
    }
    try:
        with open(_GENRE_KEYWORDS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        print(f"[WARN] 无法加载 {_GENRE_KEYWORDS_PATH}: {e}，使用内置 fallback")
        return default

_GENRE_CONFIG = _load_genre_config()
HIGH_POTENTIAL_GENRES = _GENRE_CONFIG["high_potential_genres"]
FORBIDDEN_GENRES = _GENRE_CONFIG["forbidden_genres"]
MALE_FREQ_KEYWORDS = _GENRE_CONFIG["male_freq_keywords"]
FEMALE_FREQ_KEYWORDS = _GENRE_CONFIG["female_freq_keywords"]


# 当前脚本所在目录（用于定位 reference 文件）
_SCRIPT_DIR = Path(__file__).resolve().parent
_REF_DIR = _SCRIPT_DIR.parent / "references"

FREQUENCY_GUIDE_PATH = _REF_DIR / "frequency-adaptation-guide.md"


def load_frequency_guide() -> str:
    """
    加载男女频节奏适配操作指南，返回完整内容。
    此函数供 LLM 自动加载使用——指南内容已嵌入分析流程，
    无需人工查阅。
    """
    try:
        with open(FREQUENCY_GUIDE_PATH, 'r', encoding='utf-8') as f:
            return f.read()
    except Exception as e:
        return f"[WARN] 无法加载频率指南: {e}"


def load_feasibility_guide() -> str:
    """
    加载生产可行性指南（从 episode_constraints.json 的 writing_feasibility_guide 节）。
    与频率指南配合使用：频率指南告诉你怎么写好，可行性指南告诉你怎么写能拍。
    """
    try:
        constraint_path = _REF_DIR.parent / "rules" / "episode_constraints.json"
        with open(constraint_path, 'r', encoding='utf-8') as f:
            data = json.load(f)
        wfg = data.get("writing_feasibility_guide", {})
        lines = ["## 生产可行性写作指导（来自 episode_constraints.json writing_feasibility_guide）"]
        lines.append("以下为各场景类型的镜头可行性约束。编写剧本时，禁止事项不可写，警戒事项需替换为建设性方案。")
        lines.append("")
        for section_key, section_val in wfg.items():
            if section_key == "description":
                continue
            lines.append(f"### {section_key}")
            if isinstance(section_val, dict):
                for k, v in section_val.items():
                    if isinstance(v, str) and v:
                        lines.append(f"- {k}: {v}")
            lines.append("")
        return "\n".join(lines)
    except Exception as e:
        return f"[WARN] 无法加载可行性指南: {e}"


def analyze_genre(text: str) -> dict:
    """分析题材类型和市场潜力"""
    text_lower = text.lower()

    # 检查禁区
    forbidden_hits = []
    for forbidden in FORBIDDEN_GENRES:
        if forbidden in text_lower:
            forbidden_hits.append(forbidden)

    # 检查高潜力赛道
    potential_hits = {}
    for genre, keywords in HIGH_POTENTIAL_GENRES.items():
        score = 0
        matched = []
        for keyword in keywords:
            if keyword.lower() in text_lower:
                score += 1
                matched.append(keyword)
        if score > 0:
            potential_hits[genre] = {
                "score": score,
                "matched_keywords": matched,
                "confidence": min(score / len(keywords) * 100, 100)
            }

    # 排序取最高
    best_genre = None
    best_score = 0
    for genre, data in potential_hits.items():
        if data["score"] > best_score:
            best_score = data["score"]
            best_genre = genre

    # 男女频判定
    male_score = sum(1 for k in MALE_FREQ_KEYWORDS if k in text_lower)
    female_score = sum(1 for k in FEMALE_FREQ_KEYWORDS if k in text_lower)

    if male_score > female_score:
        gender_freq = "男频"
        gender_confidence = male_score / (male_score + female_score) * 100 if (male_score + female_score) > 0 else 50
    elif female_score > male_score:
        gender_freq = "女频"
        gender_confidence = female_score / (male_score + female_score) * 100 if (male_score + female_score) > 0 else 50
    else:
        gender_freq = "中性/不明"
        gender_confidence = 50


    # 频段默认倾向（仅作参考，不绑定结构或技法）。
    # 三幕式是所有频段的通用骨架；中段主技法由 analyze_primary_technique() 从小说主线推断。
    # 频段影响的是：镜头偏好、钩子风格、提取侧重——不是结构选择。
    default_by_freq = {
        "女频": {
            "lens_preference": "多用特写和中近景，节奏允许停顿和留白，台词少情绪画面多",
            "golden_line_style": "反问句比陈述句有力，不直接骂人但句句扎心",
            "extraction_focus": "优先提取【感受刻画】类爽点",
            "hook_style": "悬念来自关系变化：'原来他一直看着''他为什么帮他'",
        },
        "男频": {
            "lens_preference": "多用中景和全景，节奏紧凑无停顿，特效是语言不是装饰",
            "golden_line_style": "直接用数字或等级说话，反问式打脸，简洁有力的宣告",
            "extraction_focus": "优先提取【能力展示】类爽点",
            "hook_style": "悬念来自新威胁出现或能力解锁：'更大的麻烦在靠近''新能力刚刚觉醒'",
        },
        "中性/不明": {
            "lens_preference": "以特写+全景交替为主，情绪段落留白，能力段落紧凑",
            "golden_line_style": "视当前场景类型在以上两种间切换",
            "extraction_focus": "同时关注【感受刻画】和【能力展示】两类爽点",
            "hook_style": "按场景情绪判断：关系线用女频钩子，剧情线用男频钩子",
        },
    }
    freq_defaults = default_by_freq.get(gender_freq, default_by_freq["中性/不明"])

    # 统一标准——所有频段共用三幕式骨架
    adaptation_strategy = {
        "structure_unified": "三幕式（统一骨架）：建立→对抗→高潮。所有频段通用。",
        "technique_independent": "中段主技法由 analyze_primary_technique() 从小说主线推断，不与频段绑定。",
        "lens_preference": freq_defaults["lens_preference"],
        "golden_line_style": freq_defaults["golden_line_style"],
        "extraction_focus": freq_defaults["extraction_focus"],
        "hook_style": freq_defaults["hook_style"],
    }

    return {
        "gender_freq": gender_freq,
        "gender_confidence": gender_confidence,
        "potential_genres": potential_hits,
        "best_genre": best_genre,
        "is_forbidden": len(forbidden_hits) > 0,
        "forbidden_hits": forbidden_hits,
        # 叙事调性：从小说文本的关键词密度推断 3 维标签
        # user_confirmed=False 走 C 通道后写回 True
        "narrative_tone": infer_narrative_tone(text),
        "adaptation_strategy": adaptation_strategy,
    }


def extract_characters(text: str) -> list:
    """提取角色信息

    v4.0.5 修复：长人名（"伊莎贝拉夫人"）被 trigram 滑动窗拆成 "伊莎贝" / "莎贝拉" /
    "贝拉夫" / "拉夫人" 四个碎片，部分碎片被误判为独立人名。修法：
    1) speech_pattern 上限 4 → 5，捕到 "伊莎贝拉夫人说"
    2) 增加 4-gram 和 5-gram 滑动窗，捕长人名
    3) 合并时 5-gram / 4-gram 加权最高（高于 trigram 和 speech）
    4) trigram / speech 加分前过 is_substring_of_long 检查，碎片跳过
    """
    # 方法1: 找"XX说/道/问"等对话引导模式（上限改为5，捕长人名）
    speech_pattern = re.compile(r'([\u4e00-\u9fa5]{2,5})(?:说|道|问|答|喊|叫|冷笑|怒道|思忖|吩咐|命令|开口)')
    speech_chars = speech_pattern.findall(text)

    # 方法2: 扫全文中高频 3-6 字中文串（捕捉 "伊莎贝拉" / "伊莎贝拉夫人" 这类长人名）
    trigram_pattern = re.compile(r'([\u4e00-\u9fa5]{3})')
    fourgram_pattern = re.compile(r'([\u4e00-\u9fa5]{4})')
    fivegram_pattern = re.compile(r'([\u4e00-\u9fa5]{5})')
    sixgram_pattern = re.compile(r'([\u4e00-\u9fa5]{6})')
    all_trigrams = trigram_pattern.findall(text)
    all_fourgrams = fourgram_pattern.findall(text)
    all_fivegrams = fivegram_pattern.findall(text)
    all_sixgrams = sixgram_pattern.findall(text)

    # 虚词/代词前缀(去掉虚词开头的碎片)
    INVALID_PREFIXES = set("我你他她它俺咱这不也还就都只才又再已可没被把让与跟和或但却而因所虽便能会要想该应是")

    # 常见非人名模式(描述、动作、副词等)
    INVALID_WORDS = {
        "自己", "什么", "怎么", "这个", "那个", "不知", "知道", "觉得",
        "没有", "已经", "可以", "轻声", "冷笑", "有人", "所有", "一直",
        "忽然", "突然", "还是", "只是", "终于", "然后", "出来", "起来",
        "下来", "过来", "过去", "他的", "她的", "我的", "你的",
        "他们", "我们", "她们", "你们", "开口", "回头", "抬头", "低头",
        "转身", "或者", "因为", "所以", "不过", "如果", "虽然",
        "看见", "听见", "感觉", "发现", "想起", "记得", "明白",
        "清楚", "应该", "一定", "可能", "马上", "立刻", "赶紧",
        "慢慢", "轻轻", "深深", "狠狠", "死死", "远远",
        "上辈子", "这辈子", "那时候", "这一刻", "那一刻",
        "第一次", "第二次", "第三次", "最后一",
        "的声音", "的时候", "的面前", "的身上",
        "在心里", "在心里", "在原地",
        "一点", "一下", "一眼", "一阵", "一声", "一些",
    }

    INVALID_POSTFIXES = {"里", "外", "上", "下", "中", "间", "边", "旁", "内", "前", "后", "的", "地", "得", "着", "了", "过"}
    INVALID_STARTS = {"然后", "接着", "所以", "不过", "但是", "然而", "于是", "因此", "而且", "还有", "这里", "那里", "那个", "这个"}

    def is_valid_name(w: str) -> bool:
        w = w.strip()
        if len(w) < 2:
            return False
        if w in INVALID_WORDS:
            return False
        if w[0] in INVALID_PREFIXES:
            return False
        if w[-1] in INVALID_POSTFIXES:
            return False
        if any(w.startswith(s) for s in INVALID_STARTS):
            return False
        if any(c.isdigit() or c.isspace() or c in '！？，。；：""''《》、—…' for c in w):
            return False
        return True

    # 统计 trigram 频率（用边界法，避免长人名内部子串被重复计）
    # "独立 trigram" = 前后是中英文标点/非汉字字符
    trigram_freq = {}
    for m in trigram_pattern.finditer(text):
        w = m.group(1)
        if not is_valid_name(w):
            continue
        start, end = m.start(), m.end()
        prev_ch = text[start - 1] if start > 0 else ''
        next_ch = text[end] if end < len(text) else ''
        # 边界判断：前后必须是标点/非汉字 才算"独立词"
        prev_is_cjk = '\u4e00' <= prev_ch <= '\u9fff'
        next_is_cjk = '\u4e00' <= next_ch <= '\u9fff'
        if prev_is_cjk or next_is_cjk:
            # trigram 是更长汉字段的内部切片，跳过不计
            continue
        trigram_freq[w] = trigram_freq.get(w, 0) + 1

    # 统计 4-gram / 5-gram / 6-gram（长人名）—— 取消边界判断，无脑算 freq
    # 理由：长人名（"伊莎贝拉夫人"）大多在句子中间，前后必是 CJK
    # 用 long_name_set 跟 trigram 比对去重即可
    fourgram_freq = {}
    for t in all_fourgrams:
        w = t.strip()
        if is_valid_name(w):
            fourgram_freq[w] = fourgram_freq.get(w, 0) + 1
    fivegram_freq = {}
    for t in all_fivegrams:
        w = t.strip()
        if is_valid_name(w):
            fivegram_freq[w] = fivegram_freq.get(w, 0) + 1
    sixgram_freq = {}
    for t in all_sixgrams:
        w = t.strip()
        if is_valid_name(w):
            sixgram_freq[w] = sixgram_freq.get(w, 0) + 1

    # 建立"长人名"集合：6-gram ≥1 + 5-gram ≥2 + 4-gram ≥2
    # 门槛低，依赖 is_valid_name + is_substring_of_long 互相对抗
    long_name_set = set()
    for w, f in sixgram_freq.items():
        if f >= 1:
            long_name_set.add(w)
    for w, f in fivegram_freq.items():
        if f >= 2:
            long_name_set.add(w)
    for w, f in fourgram_freq.items():
        if f >= 2:
            long_name_set.add(w)

    # 统计语音引导器检测到的名称
    speech_freq = {}
    for c in speech_chars:
        c = c.strip()
        if is_valid_name(c):
            speech_freq[c] = speech_freq.get(c, 0) + 1

    # 碎片过滤：如果 trigram / speech 是长人名的子串，跳过
    def is_substring_of_long(w: str) -> bool:
        for ln in long_name_set:
            if w in ln:
                return True
        return False

    # 合并:长人名加权最高,语音其次,trigram 最低;trigram / speech 过碎片过滤
    # 4+gram 也要过过滤:如果其本身是另一个长人名的真子串,跳过(只保留最长串)
    char_freq = {}
    for w, f in sixgram_freq.items():
        if f >= 1:
            char_freq[w] = char_freq.get(w, 0) + f * 10
    for w, f in fivegram_freq.items():
        if f >= 2 and not is_substring_of_long(w):
            char_freq[w] = char_freq.get(w, 0) + f * 7
    for w, f in fourgram_freq.items():
        if f >= 2 and not is_substring_of_long(w):
            char_freq[w] = char_freq.get(w, 0) + f * 5
    for w, f in trigram_freq.items():
        if len(w) == 3 and not is_substring_of_long(w):
            char_freq[w] = char_freq.get(w, 0) + f * 2  # trigram baseline
    for w, f in speech_freq.items():
        if not is_substring_of_long(w):
            char_freq[w] = char_freq.get(w, 0) + f * 5  # speech-weighted (strong evidence)

    # 也搜索 2 字名称(从语音检测中取)
    for w, f in speech_freq.items():
        if len(w) == 2 and f >= 2 and not is_substring_of_long(w):
            char_freq[w] = char_freq.get(w, 0) + f * 3

    # 取前10个高频角色
    top_chars = sorted(char_freq.items(), key=lambda x: x[1], reverse=True)[:10]

    characters = []
    for name, freq in top_chars:
        # 尝试提取角色相关描述(前后50字)
        desc = ""
        for match in re.finditer(re.escape(name), text):
            start = max(0, match.start() - 50)
            end = min(len(text), match.end() + 80)
            context = text[start:end]
            # 找"XX的XX"模式中的描述
            adj_pattern = re.compile(r'([\u4e00-\u9fa5]{2,6})的' + re.escape(name))
            adj_match = adj_pattern.search(context)
            if adj_match:
                desc = adj_match.group(1)
                break
            # 找"叫/称XX"中的称呼
            title_pattern = re.compile(r'[叫称呼是]([\u4e00-\u9fa5]{2,4})的' + re.escape(name))
            title_match = title_pattern.search(context)
            if title_match:
                desc = title_match.group(1)
                break

        characters.append({
            "name": name,
            "frequency": freq,
            "description": desc or "待补充"
        })

    return characters

def extract_conflicts(text: str) -> list:
    """提取冲突点"""
    conflicts = []

    # 冲突关键词
    conflict_keywords = [
        "背叛", "陷害", "欺骗", "误会", "对立", "斗争",
        "复仇", "追杀", "争夺", "矛盾", "冲突", "战争",
        "分手", "出轨",
        "死亡", "牺牲", "离别", "失踪", "囚禁"
    ]

    for keyword in conflict_keywords:
        if keyword in text:
            # 找上下文
            for match in re.finditer(keyword, text):
                start = max(0, match.start() - 50)
                end = min(len(text), match.end() + 50)
                context = text[start:end].replace('\n', ' ')
                conflicts.append({
                    "type": keyword,
                    "context": context,
                    "position": match.start()
                })
                break  # 每个关键词只取第一个

    return conflicts

def extract_satisfying_moments(text: str) -> list:
    """提取可拍的爽点——适合卡点留住的情节（10类系统）"""
    moments = []

    # 10类爽点的关键词模式（来自十大类爽点总结.md）
    satisfaction_patterns = [
        # 1.身份揭露与反转——别人发现主角真正身份的那一个瞬间
        ("身份揭露", ["原来", "竟然是", "真面目", "暴露身份", "隐藏身份", "幕后", "真实身份", "他就是", "看见他"]),
        # 2.实力碾压与战斗——纯战斗力/技能展示，不涉及羞辱
        ("实力碾压", ["碾压", "一招", "秒杀", "吊打", "完胜", "降维打击", "轻易", "轻松", "反手", "一指"]),
        # 3.情感关系与冲突——虐心拉扯、误会、爱恨纠葛
        ("情感冲突", ["误会", "背叛", "伤心", "吃醋", "流泪", "心碎", "争吵", "冷战", "不明白", "为什么"]),
        # 4.资源与能力获取——金手指、奇遇、宝物、能力觉醒
        ("资源获取", ["觉醒", "获得", "传承", "金手指", "系统", "宝物", "奇遇", "突破", "天赋", "领悟"]),
        # 5.打脸与装逼——主动打脸，含隐藏身份利用、装逼后揭晓
        ("打脸装逼", ["打脸", "装逼", "啪啪", "震惊", "全场安静", "鸦雀无声", "目瞪口呆", "教训", "给点颜色"]),
        # 6.组织与势力操控——幕后势力、手下、操控权谋
        ("势力操控", ["势力", "暗卫", "手下", "掌控", "命令", "号令", "调遣", "忠诚", "追随", "归顺"]),
        # 7.成长与突破——刻苦修炼后变强
        ("成长突破", ["刻苦", "努力", "千辛万苦", "终于", "突破瓶颈", "变强", "突飞猛进", "成长"]),
        # 8.剧情反转与意外——出乎意料的转折
        ("剧情反转", ["没想到", "谁料到", "突然", "反转", "惊喜", "意外", "转折", "原来是", "真相"]),
        # 9.人际关系与影响——甜宠/被偏爱/被守护/人际关系带来的好处
        ("人际甜宠", ["被保护", "细节", "温暖", "偏袒", "只对你", "独一无二", "守护", "宠溺", "偏爱"]),
        # 10.特殊设定与趣味——恶搞、幽默、反差萌、特殊设定
        ("趣味设定", ["搞笑", "幽默", "反差", "萌", "意想不到", "恶搞", "有趣", "奇葩"]),
    ]

    for stype, keywords in satisfaction_patterns:
        for kw in keywords:
            for match in re.finditer(kw, text):
                start = max(0, match.start() - 40)
                end = min(len(text), match.end() + 60)
                context = text[start:end].replace('\n', ' ')[:120]

                # 去重：同一类爽点不超过5个
                already = [m for m in moments if m["type"] == stype]
                if len(already) >= 5:
                    continue

                moments.append({
                    "type": stype,
                    "trigger": kw,
                    "context": context,
                    "position": match.start(),
                    "adaptability": "高" if len(context) < 100 else "中" if len(context) < 150 else "低"
                })
                break  # 每类每个关键词只取1条

    return moments[:10]

def extract_hooks(text: str) -> list:
    """提取核心钩子——让人想看下一集的悬念"""
    hooks = []

    hook_patterns = [
        r'(?:突然|这时|就在这时|猛然|忽然)([^。！？]{5,30}[。！？])',
        r'(?:没想到|谁知道|竟然|原来|居然)([^。！？]{5,40}[。！？])',
        r'([^。！？]*门(?:被|突|推|打)开[^。！？]*[。！？])',
        r'([^。！？]*真相[^。！？]{5,30}[。！？])',
        r'([^。！？]*秘密[^。！？]{5,30}[。！？])',
        r'([^。！？]*(?:电话|消息|短信|信息|通知)[^。！？]*响起[^。！？]*[。！？])',
        r'(?:他|她|它)(?:猛然|突然|忽然)睁(?:开|大)眼[^。！？]*[。！？]',
        r'([^。！？]*不是[^。！？]{3,20}而是[^。！？]*[。！？])',
    ]

    seen = set()
    for pattern in hook_patterns:
        for match in re.finditer(pattern, text):
            matched = match.group(0)[:80].strip()
            if matched and matched not in seen:
                seen.add(matched)
                start = max(0, match.start() - 30)
                end = min(len(text), match.end() + 30)
                hooks.append({
                    "text": matched,
                    "context": text[start:end].replace('\n', ' ')[:120],
                    "position": match.start()
                })

    return hooks[:10]


def extract_high_tension_scenes(text: str) -> list:
    """
    提取高张力片段——「有动作+有情绪」的可拍素材
    合格的标志：角色有动作 + 句式短 + 有情绪词
    v4.0.25 扩展信号词支持女频/都市文；改用句粒度扫描代替连续3行匹配
    """
    scenes = []

    action_signals = ["推", "拉", "抓", "抱", "踢", "砸", "冲", "跪", "摔", "撕",
                     "握拳", "颤抖", "转身", "抬头", "低头", "皱眉", "冷笑",
                     "扇", "泼", "拍", "拽", "甩", "推搡", "拽住", "扯住",
                     "倒水", "拍桌", "起身", "扭头", "别过脸",
                     "攥紧", "捏", "抓握", "撑住", "按住", "捂住",
                     "咬唇", "红眼", "泛红", "哽咽", "哑声"]
    emotion_signals = ["愤怒", "震惊", "恐惧", "绝望", "激动", "恨", "怒", "喜", "悲",
                      "痛苦", "羞辱", "慌张", "颤抖", "冷静", "冷漠",
                      "委屈", "心寒", "心死", "心碎", "心酸", "难堪",
                      "崩溃", "失控", "窒息", "刺痛", "刺痛感",
                      "释然", "不甘", "屈辱", "恶心", "厌恶"]

    # 句粒度扫描：按句号/感叹号/问号/换行切分
    sentences = re.split(r'[。！？\n]+', text)
    window = []  # 滑动 3 句窗口
    for i, s in enumerate(sentences):
        s = s.strip()
        if len(s) < 5:
            continue
        window.append((i, s))
        if len(window) > 10:
            window.pop(0)

        # 当前局部的 action/emotion 密度
        block_text = ' '.join(w[1] for w in window)
        action_count = sum(block_text.count(a) for a in action_signals)
        emotion_count = sum(block_text.count(e) for e in emotion_signals)

        if action_count >= 2 and emotion_count >= 1:
            # 计算实际字符偏移（近似）
            excerpt = block_text[:150]
            # 避免重复添加：检查摘录位置是否接近已有
            pos_approx = s[:30]
            if not any(pos_approx in ex['excerpt'] for ex in scenes):
                scenes.append({
                    "action_count": action_count,
                    "emotion_count": emotion_count,
                    "tension_score": action_count + emotion_count,
                    "excerpt": excerpt,
                    "position": max(0, text.find(s[:20]))
                })
            window = window[-3:]  # 窗口滑到找到的片段末尾

    # 按紧张度排序取前8
    scenes.sort(key=lambda x: x["tension_score"], reverse=True)
    return scenes[:8]


def extract_transformation_candidates(text: str) -> dict:
    """
    标记必须删除的内容——心理独白、背景解释、无冲突独角戏
    """
    result = {
        "psych_monologues": [],
        "background_exposition": [],
        "solo_scenes": [],
        "total_deletable_chars": 0
    }

    lines = text.split('\n')
    current_para = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue

        # 心理独白：常见标志
        if any(kw in stripped for kw in ["心想", "想道", "心里想", "觉得", "感觉", "暗自", "默默"]):
            result["psych_monologues"].append({
                "text": stripped[:100],
                "chars": len(stripped)
            })
            result["total_deletable_chars"] += len(stripped)

        # 背景解释
        if any(kw in stripped for kw in ["原来", "其实", "实际上", "说实话", "众所周知", "大家都知道"]) and len(stripped) > 20 and "说" not in stripped[:3]:
            result["background_exposition"].append({
                "text": stripped[:100],
                "chars": len(stripped)
            })
            result["total_deletable_chars"] += len(stripped)

    return result


def analyze_primary_technique(text: str) -> dict:
    """
    推断剧本的中段主技法（与 gender_freq 解耦，独立判定）

    核心思路：从文本中识别"主线推动力"——关系推进 / 事件推进 / 空间推进 / 信息推进
    识别到的推动力 → 决定主技法
    """
    # 4 类主技法的关键词组（每组加权）
    technique_signals = {
        "情绪段落化": {
            "relation_kw": ["爱", "恨", "情", "心", "温柔", "恨意", "委屈", "不甘", "心动", "心酸", "心死", "爱慕", "相守", "陪伴"],
            "dialogue_kw": ["他", "她", "你", "我", "我们", "她们"],
            "relation_weight": 3.0,   # 关系词权重
            "dialogue_weight": 0.5,  # 对话密度权重
        },
        "能力展示": {
            "event_kw": ["升级", "觉醒", "系统", "技能", "异能", "修仙", "突破", "修炼", "境界", "装备", "属性", "面板", "数值", "等级"],
            "action_kw": ["击败", "秒杀", "碾压", "一招", "降维", "翻盘", "逆袭", "打脸", "挑战", "应战", "对决"],
            "event_weight": 3.0,
            "action_weight": 2.0,
        },
        "场景递进": {
            "space_kw": ["府", "殿", "堂", "公司", "集团", "宗门", "领地", "宫殿", "府邸", "办公室", "会议室", "顶楼", "地下室", "楼梯", "走廊", "大门"],
            "status_kw": ["升职", "调岗", "调动", "升阶", "封号", "封爵", "授勋", "入职", "上任", "晋级", "上位"],
            "space_weight": 2.0,
            "status_weight": 3.0,
        },
        "反转堆叠": {
            "twist_kw": ["真相", "秘密", "身份", "原来", "没想到", "竟是", "竟然", "居然", "幕后", "黑手", "真凶", "谜底", "谜团"],
            "reveal_kw": ["发现", "揭露", "揭开", "暴露", "现身", "浮出", "水落石出", "真相大白"],
            "twist_weight": 3.0,
            "reveal_weight": 2.5,
        },
    }

    text_len = max(len(text), 1)
    scores = {}

    for tech, sigs in technique_signals.items():
        score = 0.0
        # 关系词 / 事件词 / 空间词 / 反转词
        for kw in sigs.get("relation_kw", []):
            score += text.count(kw) * sigs["relation_weight"]
        for kw in sigs.get("event_kw", []):
            score += text.count(kw) * sigs["event_weight"]
        for kw in sigs.get("action_kw", []):
            score += text.count(kw) * sigs.get("action_weight", 1.0)
        for kw in sigs.get("space_kw", []):
            score += text.count(kw) * sigs.get("space_weight", 1.0)
        for kw in sigs.get("status_kw", []):
            score += text.count(kw) * sigs.get("status_weight", 1.0)
        for kw in sigs.get("twist_kw", []):
            score += text.count(kw) * sigs["twist_weight"]
        for kw in sigs.get("reveal_kw", []):
            score += text.count(kw) * sigs.get("reveal_weight", 1.0)

        # 归一化到"每万字出现次数"，便于不同长度小说可比
        scores[tech] = score / (text_len / 10000)

    # 排序取主 + 备
    sorted_techs = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    primary = sorted_techs[0][0]
    secondaries = [t for t, s in sorted_techs[1:] if s > sorted_techs[0][1] * 0.5][:2]

    # 节奏倾向：主技法决定
    rhythm_map = {
        "情绪段落化": {"density": "中等", "pace": "允许停顿和留白"},
        "能力展示": {"density": "高", "pace": "节奏紧凑无停顿"},
        "场景递进": {"density": "中等", "pace": "由慢到快"},
        "反转堆叠": {"density": "高", "pace": "层层递进，每镜信息密度高"},
    }

    return {
        "primary": primary,
        "secondary": secondaries,
        "scores": scores,
        "rhythm": rhythm_map.get(primary, {"density": "中等", "pace": "标准"}),
    }


# === 叙事调性信号表（infer_narrative_tone 用）===
# 设计原则：3 维独立判定 (color/atmosphere/intensity)，各维度按归一化得分选 top1。
# max() 在 zero-score 时强制给值问题：用 MIN_THRESHOLD 门槛，达不到则标 "未识别"。
# 短文本 (< 1000字) 误差大：归一化后总分低于 MIN_THRESHOLD 时输出 "未识别"，让用户走 C 通道手动确认。

NARRATIVE_TONE_COLOR_SIG = {
    # 冷调：自然/感官冷信号 + 情绪冷信号
    "冷调": {
        "kw": ["冷", "寒", "凉", "冰", "雪", "霜", "冬", "深夜", "凌晨", "夜", "黑", "阴", "影", "寂寞", "孤独", "冷漠", "凛", "苍", "死寂", "孤寂", "寂静"],
        "w": 1.0,
    },
    # 暖调：自然暖信号 + 情绪暖信号
    "暖调": {
        "kw": ["暖", "热", "温", "光", "阳", "火", "红", "金", "笑", "甜", "蜜", "拥抱", "温柔", "体贴", "灯火", "温馨", "晴", "晴天", "春日", "夏日"],
        "w": 1.0,
    },
    # 暗色：暴力/血腥/阴谋
    "暗色": {
        "kw": ["血", "刀", "剑", "杀", "死", "尸", "毒", "恨", "怨", "咒", "诅咒", "血腥", "暗杀", "阴谋", "深渊", "黑暗", "阴冷", "复仇", "杀意", "狠厉"],
        "w": 1.3,  # 暗色信号强，权重略高
    },
    # 灰调：沉闷/压抑/无奈
    "灰调": {
        "kw": ["雨", "雾", "阴天", "阴沉", "沉", "压抑", "灰色", "沉默", "沉闷", "无奈", "茫然", "怅惘", "麻木", "倦怠", "疲倦", "疲惫"],
        "w": 1.0,
    },
    # 明快：清新/活泼/跃动（与暖调重叠时归一化会拉开）
    "明快": {
        "kw": ["清", "亮", "蓝", "晴朗", "清新", "明朗", "明亮", "爽朗", "活泼", "跃动", "欢快", "轻盈", "清透"],
        "w": 0.9,
    },
}

NARRATIVE_TONE_ATM_SIG = {
    "压抑": {
        "kw": ["压抑", "窒息", "喘不过气", "绝望", "崩溃", "被困", "笼", "囚", "困顿", "走投无路", "喘不上气", "透不过气"],
        "w": 1.0,
    },
    "爽感": {
        "kw": ["爽", "快意", "痛快", "碾压", "秒杀", "逆袭", "翻盘", "暴富", "打脸", "解气", "扬眉吐气", "痛快淋漓", "酣畅"],
        "w": 1.2,
    },
    "虐心": {
        "kw": ["痛", "疼", "泪", "哭", "心碎", "心死", "心死如灰", "残忍", "伤害", "背叛", "遗弃", "失去", "死亡", "重伤", "心酸", "难过", "伤心"],
        "w": 1.1,
    },
    "温情": {
        "kw": ["温", "暖", "拥抱", "陪伴", "守护", "相守", "相濡以沫", "不离不弃", "关心", "照顾", "心疼", "在意", "关心", "体贴"],
        "w": 1.0,
    },
    "紧张": {
        "kw": ["紧张", "危险", "逼近", "逃", "追", "冲", "突袭", "陷阱", "危机", "对峙", "僵持", "惊险", "迫在眉睫", "命悬一线"],
        "w": 1.0,
    },
    "悬疑": {
        "kw": ["谜", "案", "真相", "秘密", "暗中", "线索", "可疑", "奇怪", "诡异", "蹊跷", "离奇", "扑朔迷离", "身份不明", "伪装", "假象"],
        "w": 1.0,
    },
    "平静": {
        "kw": ["安静", "静", "淡", "从容", "平和", "平缓", "日常", "寻常", "无波", "风平浪静", "平静", "宁静", "淡然"],
        "w": 0.8,
    },
}

# 强度检测：高强度标志 (标点/突发副词/动词) 出现密度
NARRATIVE_TONE_INTENSITY_HIGH = [
    "！", "!", "突然", "猛地", "狠狠", "一巴掌", "一拳", "砸", "摔", "暴", "激烈", "激烈地",
    "急促", "瞬间", "骤然", "刹那", "霎时", "猛然", "蓦然", "倏地", "猝然", "突然地", "猝不及防",
]


def infer_narrative_tone(text: str) -> dict:
    """
    推断小说的叙事调性（与频段/主技法独立判定）

    3 维结构化标签：
    - color: 冷调/暖调/暗色/灰调/明快
    - atmosphere: 压抑/爽感/虐心/温情/紧张/悬疑/平静
    - intensity: 高/中/低

    返回结构：
    {
        "color": "冷调",
        "atmosphere": "虐心",
        "intensity": "中",
        "label": "冷调-虐心-中强度",
        "user_confirmed": False,  # 走 C 通道后写回 True
        "scores": {"color": {...}, "atmosphere": {...}, "intensity": {...}},
        "low_confidence": False,  # 任一维度低于门槛则标 True, 提示走 C 通道
    }

    短板：短文本 (< 1000字) 误差大；max() 在 zero-score 时强制给值。
    补救：每维度独立 MIN_THRESHOLD，低于门槛输出 "未识别" + low_confidence=True。
    """
    text_len = max(len(text), 1)
    factor = text_len / 10000  # 每万字归一化

    def _score(text, signals, weight_default=1.0):
        s = {}
        for k, sig in signals.items():
            w = sig.get("w", weight_default)
            s[k] = sum(text.count(kw) * w for kw in sig["kw"])
        return s

    # 1. color 维度
    color_scores = _score(text, NARRATIVE_TONE_COLOR_SIG)
    color_norm = {k: v / factor for k, v in color_scores.items()}
    COLOR_MIN = 5.0  # 每万字至少 5 个信号词才认为有效
    color_top = max(color_norm, key=color_norm.get)
    if color_norm[color_top] < COLOR_MIN:
        color_top = "未识别"

    # 2. atmosphere 维度
    atm_scores = _score(text, NARRATIVE_TONE_ATM_SIG)
    atm_norm = {k: v / factor for k, v in atm_scores.items()}
    ATM_MIN = 3.0
    atm_top = max(atm_norm, key=atm_norm.get)
    if atm_norm[atm_top] < ATM_MIN:
        atm_top = "未识别"

    # 3. intensity 维度（高强度标志密度）
    high_count = sum(text.count(kw) for kw in NARRATIVE_TONE_INTENSITY_HIGH)
    high_per_10k = high_count / factor
    if high_per_10k >= 30:
        intensity_top = "高"
    elif high_per_10k >= 8:
        intensity_top = "中"
    else:
        intensity_top = "低"

    # 4. 复合标签
    label_parts = []
    if color_top != "未识别": label_parts.append(color_top)
    if atm_top != "未识别": label_parts.append(atm_top)
    label_parts.append(f"{intensity_top}强度")
    label = "-".join(label_parts) if label_parts else "未识别"

    # 5. 整体置信度：任一维度未识别即低置信度，提示走 C 通道
    low_confidence = (color_top == "未识别") or (atm_top == "未识别")

    return {
        "color": color_top,
        "atmosphere": atm_top,
        "intensity": intensity_top,
        "label": label,
        "user_confirmed": False,
        "low_confidence": low_confidence,
        "scores": {
            "color": color_norm,
            "atmosphere": atm_norm,
            "intensity": {"高": high_per_10k},
        },
    }


def analyze_market_potential(genre_result: dict, characters: list, conflicts: list) -> dict:
    """综合市场潜力评分"""
    score = 0
    reasons = []

    # 禁区扣分
    if genre_result["is_forbidden"]:
        score -= 50
        reasons.append(f"触及禁区: {', '.join(genre_result['forbidden_hits'])}")

    # 高潜力赛道加分
    if genre_result["best_genre"]:
        score += 30
        reasons.append(f"高潜力赛道: {genre_result['best_genre']}")

    # 角色数量
    if len(characters) >= 3:
        score += 10
        reasons.append(f"角色丰富: {len(characters)}个主要角色")

    # 冲突密度
    if len(conflicts) >= 3:
        score += 20
        reasons.append(f"冲突密集: {len(conflicts)}处核心冲突")
    elif len(conflicts) >= 1:
        score += 10
        reasons.append(f"有基本冲突: {len(conflicts)}处")

    # 女频加分
    if genre_result["gender_freq"] == "女频":
        score += 10
        reasons.append("女频赛道: 已验证市场消费潜力")

    return {
        "score": max(0, min(100, score)),
        "rating": "优秀" if score >= 70 else "良好" if score >= 50 else "一般" if score >= 30 else "较差",
        "reasons": reasons,
        "recommendation": "强烈推荐" if score >= 70 else "推荐" if score >= 50 else "谨慎考虑" if score >= 30 else "不建议"
    }


def run_full_scan(novel_path: str, output_dir: str) -> dict:
    """0.1a 全文扫描：扫完整小说，定位高潮段、冲突主线、节奏落点

    产出三个文件：
    - _full_scan.md：全文章节结构 + 3-5 个高潮段定位
    - _conflict_map.md：核心冲突 1-2 个 + 副线 1-2 个
    - _pacing_plan.md：每集要落在哪个高潮段

    v3.1 落地 WORKFLOW.md 0.1a/0.1b 拆分
    """
    with open(novel_path, 'r', encoding='utf-8') as f:
        text = f.read()

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    # --- 章节切分 ---
    chapter_pattern = re.compile(r'^第[一二三四五六七八九十百千零\d]+[章节回卷]', re.MULTILINE)
    chapters = list(chapter_pattern.finditer(text))
    chapter_count = len(chapters)

    # 每章关键词密度统计（打斗/情绪/冲突词）
    climax_keywords = re.compile(r'(怒|杀|战|爆发|震惊|不可能|怎么可能|跪|颤抖|突破|境界|法力|神通|剑|斩|轰|碎|血|死|危险|突然|猛然|异变)')
    chapter_segments = []
    for i, match in enumerate(chapters):
        start = match.start()
        end = chapters[i+1].start() if i+1 < len(chapters) else len(text)
        chap_text = text[start:end]
        chap_title = match.group(0).strip()
        climax_hits = len(climax_keywords.findall(chap_text))
        chapter_segments.append({
            'title': chap_title,
            'start': start,
            'length': len(chap_text),
            'climax_density': climax_hits,
        })

    # 按高潮密度排序，取 top 5
    climax_segments = sorted(chapter_segments, key=lambda x: x['climax_density'], reverse=True)[:5]

    # --- 冲突提取（复用已有函数） ---
    conflicts = extract_conflicts(text)

    # --- 写 _full_scan.md ---
    full_scan_md = f"""# 全文扫描报告

## 基本信息
- 文件: {Path(novel_path).name}
- 扫描时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
- 总字数: {len(text)}
- 章节数: {chapter_count}

## 章节结构
"""
    for seg in chapter_segments:
        density_bar = '█' * min(seg['climax_density'] // 5, 20)
        full_scan_md += f"- {seg['title']} ({seg['length']}字, 高潮密度={seg['climax_density']}) {density_bar}\n"

    full_scan_md += "\n## 高潮段定位（Top 5）\n\n"
    full_scan_md += "> 以下章节高潮关键词密度最高，建议作为分集素材优先使用。\n\n"
    for i, seg in enumerate(climax_segments, 1):
        full_scan_md += f"### 高潮段 {i}: {seg['title']}\n"
        full_scan_md += f"- 字数: {seg['length']}\n"
        full_scan_md += f"- 高潮密度: {seg['climax_density']}\n"
        # 取该章节前 200 字作为预览
        preview_start = seg['start']
        preview = text[preview_start:preview_start+200].replace('\n', ' ')
        full_scan_md += f"- 预览: {preview}...\n\n"

    full_scan_md += """## LLM 补充指引

> 以上为脚本自动扫描结果。以下需要 LLM 介入补充：

1. **每个高潮段的具体冲突点是什么？**（不是关键词密度，是剧情冲突）
2. **高潮段之间的因果关系链**——为什么高潮段 A 导致了高潮段 B？
3. **哪些日常章节可以删？**（无冲突、无爽点、无钩子的过渡章）
4. **每集应该落在哪个高潮段？**（考虑情绪曲线和集数限制）
"""

    (out / '_full_scan.md').write_text(full_scan_md, encoding='utf-8')

    # --- 写 _conflict_map.md ---
    conflict_map_md = f"""# 冲突地图

## 核心冲突（自动提取）
"""
    for i, c in enumerate(conflicts[:2], 1):
        conflict_map_md += f"### 核心冲突 {i}: {c.get('description', c.get('type', str(c)[:100]))}\n\n"

    conflict_map_md += """## 副线冲突（待 LLM 补充）

> 自动提取可能遗漏副线冲突，LLM 应基于 _full_scan.md 的章节结构补充：

1. 除核心冲突外，有哪些副线冲突？（角色间的、角色与社会环境的、角色内心的）
2. 每条副线冲突在哪几个章节有体现？
3. 副线冲突是否可以合并到主线以增强戏剧张力？

## 冲突关系图（待 LLM 补充）

> 画出冲突之间的关系：哪些冲突互相促进？哪些互相矛盾？哪些是表面冲突（实际指向更深层矛盾）？
"""

    (out / '_conflict_map.md').write_text(conflict_map_md, encoding='utf-8')

    # --- 写 _pacing_plan.md ---
    pacing_plan_md = f"""# 节奏规划

## 基础数据
- 总章节数: {chapter_count}
- 高潮段数: {len(climax_segments)}
- 建议集数: 待用户指定

## 高潮段分配建议（待 LLM 补充）

> 基于 _full_scan.md 的高潮段定位，LLM 应补充：

1. 每集的核心情绪落点是什么？（爆发/反转/悬念/温情）
2. 每集使用哪个高潮段？
3. 集与集之间的情绪过渡如何处理？
4. 付费卡点放在哪几集？

## 情绪曲线参考

```
情绪强度
  ↑
10│     ╱╲      ╱╲
  │    ╱  ╲    ╱  ╲
 5│   ╱    ╲  ╱    ╲
  │  ╱      ╲╱      ╲
 0└──────────────────→ 集数
   1  2  3  4  5  6
```

> 规则：每 3-5 集一个情绪高峰，低谷不能连续超过 2 集。
> 高潮段分配应匹配情绪曲线的峰位置。
"""

    (out / '_pacing_plan.md').write_text(pacing_plan_md, encoding='utf-8')

    return {
        'chapter_count': chapter_count,
        'climax_segments': climax_segments,
        'conflicts': conflicts,
    }


def generate_report(novel_path: str, output_dir: str, project_dir: Path = None):
    """生成素材提取报告（非分析报告）"""
    if project_dir is None:
        project_dir = Path(output_dir)
        if not (project_dir / 'ctl' / 'project_spec.json').exists():
            project_dir = project_dir.parent
    """生成素材提取报告（非分析报告）"""
    # 读取小说
    with open(novel_path, 'r', encoding='utf-8') as f:
        text = f.read()

    # 原分析
    genre_result = analyze_genre(text)

    # v4.0.25 治本：优先从 source.md / _assets_cache.json 加载角色
    # 弃用 extract_characters() NLP 高频短语猜角色法——它对"指甲掐进掌心"这类
    # 高频非人名短语会误识别为角色，而真实角色名因被"她/他"代称而词频上不去。
    source_chars = _load_characters_from_source(project_dir)
    if source_chars:
        characters = source_chars
        print(f"[角色来源] source.md / _assets_cache.json => {len(characters)} 个角色")
        # 源角色直接使用，不走白名单过滤（白名单可能含旧project_spec.json的NLP误识别结果）
    else:
        # fallback: n-gram → 白名单滤波
        characters = extract_characters(text)
        whitelist = _load_character_whitelist(project_dir)
        if whitelist:
            before_n = len(characters)
            characters = _filter_characters_by_whitelist(characters, whitelist)
            kept_names = ", ".join(c.get("name", "?") for c in characters)
            print(f"[白名单 v4.0.7] {before_n} 候选 → {len(characters)} 真名: {kept_names}")
        else:
            print(f"[白名单 v4.0.7] 未配置白名单，走 n-gram 兜底（{len(characters)} 候选）")

    conflicts = extract_conflicts(text)
    market = analyze_market_potential(genre_result, characters, conflicts)

    # 主技法推断（与 gender_freq 解耦）
    primary_technique = analyze_primary_technique(text)

    # 新提取（爽点/钩子/高张力/删除建议）
    satisfying_moments = extract_satisfying_moments(text)
    hooks = extract_hooks(text)
    high_tension_scenes = extract_high_tension_scenes(text)
    deletion = extract_transformation_candidates(text)

    # 自动加载频率适配指南（注入 LLM 上下文，非人工参考）
    _frequency_guide = load_frequency_guide()
    _feasibility_guide = load_feasibility_guide()

    # ---------- 主报告 ----------
    report = f"""
<!-- ####################################################################
# 系统指令 - LLM 必须遵守以下男女频改编策略
# 此内容由 load_frequency_guide() 自动加载，无需人工操作
# 判定结果见下方「自动加载的改编策略」章节
#################################################################### -->
{_frequency_guide}

{_feasibility_guide}

<!-- ####################################################################
# 系统指令结束。以下为提取报告正文
#################################################################### -->

# 小说素材提取报告

## 基本信息
- 分析文件: {Path(novel_path).name}
- 分析时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
- 文本长度: {len(text)}字
- 可删除字数: {deletion['total_deletable_chars']}字 ({deletion['total_deletable_chars']/len(text)*100:.1f}%)

## 题材分析

### 禁区检查
{"[WARN] 触及禁区: " + ", ".join(genre_result['forbidden_hits']) if genre_result['is_forbidden'] else "[OK] 未触及禁区"}

### 高潜力赛道匹配
"""

    if genre_result["potential_genres"]:
        for genre, data in sorted(genre_result["potential_genres"].items(), key=lambda x: x[1]["score"], reverse=True):
            kw = ', '.join(data['matched_keywords'])
            report += f"- {genre}: 匹配度{data['confidence']:.1f}% (关键词: {kw})\n"
    else:
        report += "- 未匹配到高潜力赛道\n"

    report += f"""
### 最佳赛道
{genre_result['best_genre'] or "未确定"}

### 男女频判定
- 判定结果: {genre_result['gender_freq']}
- 置信度: {genre_result['gender_confidence']}%

### 叙事调性（3 维标签）

> 从小说文本的关键词密度推断3 维调性标签。**low_confidence=True 提示走 C 通道在 design 阶段人工确认**。

- **复合标签**: {genre_result['narrative_tone']['label']}
- **色调 (color)**: {genre_result['narrative_tone']['color']}
- **氛围 (atmosphere)**: {genre_result['narrative_tone']['atmosphere']}
- **强度 (intensity)**: {genre_result['narrative_tone']['intensity']}
- **用户已确认**: {genre_result['narrative_tone']['user_confirmed']}
- **低置信度提示**: {genre_result['narrative_tone']['low_confidence']}
- **颜色得分** (每万字): {', '.join(f'{k}={v:.1f}' for k, v in genre_result['narrative_tone']['scores']['color'].items())}
- **氛围得分** (每万字): {', '.join(f'{k}={v:.1f}' for k, v in genre_result['narrative_tone']['scores']['atmosphere'].items())}
- **高强度信号** (每万字): {genre_result['narrative_tone']['scores']['intensity']['高']:.1f}

### 中段主技法（与频段解耦）

> **重要**：主技法不再由男女频绑定，而是**从小说主线推动力推断**。三幕式是通用骨架，主技法只决定中段填充方式。

- **主技法**: {primary_technique['primary']}
- **备选技法**: {', '.join(primary_technique['secondary']) if primary_technique['secondary'] else '（无显著备选）'}
- **节奏倾向**: {primary_technique['rhythm']['pace']}
- **密度倾向**: {primary_technique['rhythm']['density']}
- **技法得分**（每万字）: {', '.join(f'{k}={v:.1f}' for k, v in primary_technique['scores'].items())}

### 自动加载的改编策略

> 下面是基于男女频的**默认策略**——仅作起点参考。若主技法判定与频段默认不一致，以**主技法**为准（剧情需要 > 频段惯性）。

**默认风格**: {genre_result['adaptation_strategy']['golden_line_style']}
**默认段落结构**: {genre_result['adaptation_strategy']['structure_unified']}
**默认镜头偏好**: {genre_result['adaptation_strategy']['lens_preference']}

> 策略来源: `references/frequency-adaptation-guide.md`（LLM已在上下文加载此指南）

## 市场潜力评分

### 综合评分: {market['score']}/100 ({market['rating']})

### 评分理由
"""
    for reason in market["reasons"]:
        report += f"- {reason}\n"

    report += f"""
### 最终建议
{market['recommendation']}

## 角色提取(前10)

| 角色名 | 出现频率 | 描述 |
|--------|----------|------|
"""
    for char in characters:
        report += f"| {char['name']} | {char['frequency']} | {char['description']} |\n"

    # --- 素材提取部分（新） ---
    report += "\n---\n\n"
    report += "# 素材提取（可拍素材清单）\n\n"

    # 核心冲突
    report += "## 核心冲突（支撑全剧的主要矛盾线）\n\n"
    if conflicts:
        for i, c in enumerate(conflicts[:3], 1):
            report += f"{i}. **{c['type']}**: {c['context'][:100]}...\n\n"
    else:
        report += "未检测到明显冲突（此小说可能不适合改编）\n\n"
    report += "> 每个项目只需1-2个核心冲突。超过3个需压缩\n\n"

    # 爽点
    report += "## 核心爽点（观众看完会记住的画面）\n\n"
    if satisfying_moments:
        report += "| # | 类型 | 触发词 | 原文片段 | 可拍性 |\n"
        report += "|---|------|--------|----------|--------|\n"
        for i, m in enumerate(satisfying_moments, 1):
            excerpt = m['context'][:60].replace('|', '/')
            report += f"| {i} | {m['type']} | {m['trigger']} | {excerpt}... | {m['adaptability']} |\n"
    else:
        report += "未检测到明显爽点（建议重新分析或检查小说类型）\n"
    report += "\n"

    # 钩子
    report += "## 核心钩子（让人想看下一集）\n\n"
    if hooks:
        for i, h in enumerate(hooks[:8], 1):
            report += f"{i}. {h['text'][:80]}\n"
    else:
        report += "未检测到明显钩子\n"
    report += "\n"

    # 高张力片段
    report += "## 高张力片段（有动作+有情绪的可拍素材）\n\n"
    if high_tension_scenes:
        for i, s in enumerate(high_tension_scenes, 1):
            report += f"{i}. [紧张度{s['tension_score']}] {s['excerpt'][:80]}...\n"
    else:
        report += "未检测到高张力片段\n"
    report += "\n"

    # --- 删除建议 ---
    report += "---\n\n"
    report += "# 删除建议（这些内容不要写进剧本）\n\n"

    report += f"**可删除占比**: {deletion['total_deletable_chars']}字 / {len(text)}字\n\n"

    report += "### 心理独白（删掉，或改成1句OS+表情特写）\n"
    if deletion['psych_monologues']:
        for d in deletion['psych_monologues'][:5]:
            report += f"- {d['text'][:60]}...\n"
    else:
        report += "- 无明显心理独白\n"

    report += "\n### 背景解释（删掉，用2秒画面替代）\n"
    if deletion['background_exposition']:
        for d in deletion['background_exposition'][:5]:
            report += f"- {d['text'][:60]}...\n"
    else:
        report += "- 无明显背景解释\n"

    report += "\n---\n\n"
    report += "# 重构建议\n\n"
    report += f"1. **核心冲突线**: 以{'/'.join(c['type'] for c in conflicts[:3]) if conflicts else '待确认'}为主线\n"
    report += f"2. **爽点密度**: 找到{len(satisfying_moments)}个可拍爽点，够匹配{len(satisfying_moments) * 8}集素材（每8集服务1个爽点）\n"
    report += f"3. **删除量**: {deletion['total_deletable_chars']}字内容标记为要删（心理独白+背景解释），剧本阶段不要再写这些\n"
    report += "4. **开篇建议**: 从冲突最直接的画面开始，不要从第一章第一句开始\n"
    report += "5. **独角戏限制**: 角色一人在场景中的镜头不超过总镜头数的20%\n"

    # ---------- 保存文件 ----------
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    report_file = output_path / "analysis_report.md"
    with open(report_file, 'w', encoding='utf-8') as f:
        f.write(report)

    # ── 附：机读JSON块（供下游管线解析） ──
    json_block = "\n" + "#" * 60 + "\n"
    json_block += "# 机读数据块（供下游管线解析）\n"
    json_block += "#" * 60 + "\n"

    json_data = {
        "metadata": {
            "version": "1.0",
            "generator": "adapt_novel.py",
            "generated_at": datetime.now().isoformat(),
        },
        "genre": {
            "best_genre": genre_result.get("best_genre"),
            "gender_freq": genre_result.get("gender_freq"),
            "gender_confidence": genre_result.get("gender_confidence"),
            "is_forbidden": genre_result.get("is_forbidden", False),
            "market_potential": market.get("score"),
            "narrative_tone": genre_result.get("narrative_tone"),
        },
        "technique": {
            "primary": primary_technique.get("primary"),
            "secondary": primary_technique.get("secondary", []),
            "rhythm_density": primary_technique.get("rhythm", {}).get("density"),
            "rhythm_pace": primary_technique.get("rhythm", {}).get("pace"),
        },
        "conflicts": [{"type": c.get("type"), "summary": c.get("short_context")} for c in conflicts[:3]],
        "hooks": [{"text": h.get("text", "")[:80], "context": h.get("context", "")[:60]} for h in hooks[:10]],
        "satisfying_moments": [{"type": m.get("type"), "context": m.get("context", "")[:60]} for m in satisfying_moments],
        "high_tension_scenes": [{"location": s.get("location", "")[:30], "context": s.get("context", "")[:60]} for s in high_tension_scenes],
    }
    json_block += json.dumps(json_data, ensure_ascii=False, indent=2) + "\n"
    report += json_block

    with open(report_file, 'w', encoding='utf-8') as f:
        f.write(report)

    # ── 独立JSON文件（供plan_episodes.py等下游直接加载） ──
    json_file = output_path / "analysis_report.json"
    with open(json_file, 'w', encoding='utf-8') as f:
        json.dump(json_data, f, ensure_ascii=False, indent=2)
    print(f"[OK] analysis_report.json 已保存: {json_file}")

    # 将频段和主技法写入 project_spec.json（供下游管线使用）
    _save_project_spec(project_dir, genre_result, primary_technique)

    # 角色档案
    char_file = output_path / "character_profiles.md"
    with open(char_file, 'w', encoding='utf-8') as f:
        f.write("# 角色档案\n\n")
        for char in characters:
            f.write(f"## {char['name']}\n")
            f.write(f"- 出现频率: {char['frequency']}\n")
            f.write(f"- 描述: {char['description']}\n")
            f.write(f"- 人设标签(自动提取):\n")
            # 从原文提取角色特征
            _ctx = text[max(0,char.get('_position',0)-100):char.get('_position',0)+300] if '_position' in char else char.get('description','')[:500]
            # 标志性动作：匹配"她/他/角色名" + 动词
            _action_m = re.findall(r'(?:她|他|' + re.escape(char['name'][:2]) + r')\s*(.{1,20}(?:了|着|过))', _ctx[:300])
            _action = _action_m[0] if _action_m else "（需人工补充）"
            f.write(f"  - 标志性动作: {_action}\n")
            # 高频金句
            _quote_m = re.findall(r'"([^"]{4,20})"', _ctx[:500])
            _quote = _quote_m[0] if _quote_m else "（需人工补充）"
            f.write(f"  - 高频金句: 「{_quote}」\n")
            # 专属道具
            _prop_m = re.findall(re.escape(char['name'][:1]) + r'.{0,6}(?:手里|拿着|握着|带着|戴着|包里|桌上|面前)\s*(.{2,10})', _ctx[:300])
            _prop = _prop_m[0] if _prop_m else "（需人工补充）"
            f.write(f"  - 专属道具: {_prop}\n")
            # 弱点
            _weak_m = re.findall(r'(?:害怕|不敢|担心|忌惮|弱点|软肋|怕|怵)(.{2,15})', _ctx[:500])
            _weak = _weak_m[0] if _weak_m else "（需人工补充）"
            f.write(f"  - 弱点: {_weak}\n\n")

    print(f"[OK] 素材提取报告已保存: {report_file}")
    print(f"[OK] 角色档案已保存: {char_file}")
    print(f"[提取] 核心爽点: {len(satisfying_moments)}个")
    print(f"[提取] 核心钩子: {len(hooks)}个")
    print(f"[提取] 高张力片段: {len(high_tension_scenes)}处")
    print(f"[OS改写] 建议改写为OS: {deletion['total_deletable_chars']}字")

    return {
        "genre": genre_result,
        "primary_technique": primary_technique,
        "market": market,
        "characters": characters,
        "conflicts": conflicts,
        "satisfying_moments": satisfying_moments,
        "hooks": hooks,
        "high_tension_scenes": high_tension_scenes,
        "deletion_candidates": deletion
    }



def _save_project_spec(project_dir: Path, genre_result: dict, primary_technique: dict) -> None:
    """更新 project_spec.json 中的 genre/technique 字段（在下游管线之前填充）。
    
    保护规则：用户已通过C通道确认的字段（freq_reviewed=True 或 user_confirmed=True）不会被覆盖。
    """
    spec_path = project_dir / "ctl" / "project_spec.json"
    if not spec_path.exists():
        print(f"[INFO] project_spec.json not found at {spec_path}, skipping")
        return
    try:
        with open(spec_path, "r", encoding="utf-8") as f:
            spec = json.load(f)
        changed = False
        genre = spec.setdefault("genre", {})
        # 频段：用户已确认则不覆盖
        if not genre.get("freq_reviewed", False):
            new_freq = genre_result.get("gender_freq", "")
            if genre.get("freq") != new_freq:
                genre["freq"] = new_freq
                changed = True
        if "freq_reviewed" not in genre:
            genre["freq_reviewed"] = False
        new_tech = primary_technique.get("primary", "") if primary_technique else ""
        if new_tech and genre.get("technique_default") != new_tech:
            genre["technique_default"] = new_tech
            changed = True
        # 调性：用户已确认则不覆盖
        existing_tone = genre.get("narrative_tone")
        tone_confirmed = isinstance(existing_tone, dict) and existing_tone.get("user_confirmed", False)
        if not tone_confirmed:
            tone = genre_result.get("narrative_tone", {})
            if tone and isinstance(tone, dict) and "color" in tone:
                if not isinstance(existing_tone, dict) or existing_tone.get("label") != tone.get("label"):
                    genre["narrative_tone"] = {
                        "color": tone.get("color"),
                        "atmosphere": tone.get("atmosphere"),
                        "intensity": tone.get("intensity"),
                        "label": tone.get("label"),
                        "user_confirmed": tone.get("user_confirmed", False),
                        "low_confidence": tone.get("low_confidence", False),
                        "source": "adapt_novel.py:infer_narrative_tone",
                    }
                    changed = True
        if changed:
            with open(spec_path, "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)
            print(f"[OK] project_spec.json updated (preserving user-confirmed fields)")
        else:
            print(f"[INFO] project_spec.json already up to date")
    except Exception as e:
        print(f"[WARN] Failed to update project_spec.json: {e}")


def _filter_characters_by_whitelist(characters: list, whitelist: set) -> list:
    """v4.0.7 白名单过滤 + 名称还原。

    背景：n-gram 滑动窗会把"真名+虚词"（如"萧珩从储物袋"/"沈墨寒的声音"）
    识别为独立人名，且对 2-3 字短人名漏识别（候选中无完整真名）。

    三段式处理：
    1. 完全匹配：候选 name 字段在白名单中 → 保留
    2. 前缀匹配：候选 name 字段以白名单真名开头 → 还原 name 为真名
       （保留原 description/frequency，覆盖虚词后缀）
    3. 强制注入：白名单内有但 n-gram 没识别的真名 → 以 freq=0 注入，
       避免 design 阶段漏人。

    返回：去重后的角色列表，按 frequency 降序。
    """
    if not whitelist:
        return characters

    result_map = {}  # 真名 -> character dict
    for c in characters:
        name = c.get("name", "")
        for wn in whitelist:
            if name == wn or name.startswith(wn):
                if wn not in result_map or c["frequency"] > result_map[wn]["frequency"]:
                    new_c = dict(c)
                    new_c["name"] = wn
                    result_map[wn] = new_c
                break

    # 白名单内 n-gram 没识别的真名 → 强制注入
    for wn in whitelist:
        if wn not in result_map:
            result_map[wn] = {
                "name": wn,
                "frequency": 0,
                "description": "（n-gram 未识别，由白名单强制注入）",
            }

    return sorted(result_map.values(), key=lambda x: x["frequency"], reverse=True)


def _load_characters_from_source(project_dir: Path) -> list | None:
    """从 source.md / _assets_cache.json 加载角色列表
    优先顺序：_assets_cache.json > source.md
    返回 list of {name, frequency, description} 或 None
    """
    if not project_dir:
        return None

    src_dir = project_dir / "source"
    if not src_dir.exists():
        return None

    # 1. 先试 _assets_cache.json（结构化数据，更可靠）
    cache_path = src_dir / "_assets_cache.json"
    if cache_path.exists():
        try:
            cache = json.loads(cache_path.read_text(encoding='utf-8'))
            chars = cache.get('characters', [])
            if chars:
                result = []
                for c in chars:
                    name = c.get("name", "")
                    if not name or len(name) < 2:
                        continue
                    desc = c.get("visual_anchor", "") or c.get("costume", "")[:30]
                    kw = c.get("keywords", [])
                    result.append({
                        "name": name,
                        "frequency": len(kw) + 10,
                        "description": desc or "（从 source.md 加载）",
                    })
                if result:
                    return result
        except Exception:
            pass

    # 2. 退到 source.md
    source_path = src_dir / "source.md"
    if source_path.exists():
        try:
            text = source_path.read_text(encoding='utf-8')
            chars = []
            in_char_section = False
            current_name = None
            current_desc = []
            for line in text.split('\n'):
                if line.startswith('## ') and '角色' in line:
                    in_char_section = True
                    continue
                if in_char_section and line.startswith('## ') and '角色' not in line:
                    if current_name:
                        chars.append({"name": current_name, "frequency": 50,
                                      "description": ' '.join(current_desc)[:50]})
                    break
                if in_char_section and line.startswith('### '):
                    if current_name:
                        chars.append({"name": current_name, "frequency": 50,
                                      "description": ' '.join(current_desc)[:50]})
                    raw = line.replace('###', '').strip()
                    parts = raw.split(None, 1)
                    current_name = parts[1] if len(parts) > 1 and parts[0].startswith('C') else raw
                    current_desc = []
                elif in_char_section and current_name:
                    t = line.strip()
                    if t and not t.startswith('#'):
                        current_desc.append(t)
            if current_name:
                chars.append({"name": current_name, "frequency": 50,
                              "description": ' '.join(current_desc)[:50]})
            if chars:
                return chars
        except Exception:
            pass

    return None


def _load_character_whitelist(project_dir) -> set:
    """v4.0.7 治本：从 project_spec.json 加载角色白名单。

    用途：解决 n-gram 滑动窗误识别"真名+虚词后缀"（如"萧珩从储物袋"/
    "沈墨寒的声音"）为独立人名的问题。当 project_spec.json 含
    characters 字段时，只保留白名单内的人名作为最终角色列表；
    n-gram 层不动，仍兜底无白名单的项目。

    返回：name 集合；空集合表示无白名单（走 n-gram 兜底逻辑）。

    schema 约定（c/ 后续会演进）：characters 是 list，每个元素
    至少含 name 字段。优先读 dict.name，回退字符串直接当 name。
    """
    if not project_dir:
        return set()
    spec_path = Path(project_dir) / "ctl" / "project_spec.json"
    if not spec_path.exists():
        return set()
    try:
        with open(spec_path, "r", encoding="utf-8") as f:
            spec = json.load(f)
        chars = spec.get("characters", [])
        names = set()
        for c in chars:
            if isinstance(c, dict):
                n = c.get("name", "").strip()
            else:
                n = str(c).strip()
            if n and len(n) >= 2:
                names.add(n)
        return names
    except Exception as e:
        print(f"[WARN] 白名单读取失败 ({spec_path}): {e}")
        return set()


def _write_characters_to_spec(project_dir: str, characters: list) -> None:
    """将角色列表写入 project_spec.json 的 characters 字段（仅当 characters 为空时写入）。
    
    注意：自动提取的角色名可能包含误识别（如机构名被当角色），
    建议用户在 C 通道中手动修正后再进入下游管线。
    """
    spec_path = Path(project_dir) / "ctl" / "project_spec.json"
    if not spec_path.exists():
        return
    try:
        with open(spec_path, "r", encoding="utf-8") as f:
            spec = json.load(f)
        # 仅当 characters 列表为空或不存在时写入（避免覆盖手动修正）
        if spec.get("characters"):
            print(f"[INFO] project_spec.json characters 已有 {len(spec['characters'])} 个角色，跳过自动写入")
            return
        char_list = []
        for c in characters:
            name = c.get("name", "")
            if not name or len(name) < 2:
                continue
            char_list.append({
                "name": name,
                "gender": "",  # 需要人工补充
                "description": c.get("description", "")
            })
        if char_list:
            spec["characters"] = char_list
            with open(spec_path, "w", encoding="utf-8") as f:
                json.dump(spec, f, ensure_ascii=False, indent=2)
            print(f"[OK] {len(char_list)} 个角色已写入 project_spec.json characters 字段")
    except Exception as e:
        print(f"[WARN] Failed to write characters to spec: {e}")

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="从小说提取可拍素材（冲突/爽点/钩子/高张力片段+删除建议）")
    parser.add_argument("novel", help="小说文件路径")
    parser.add_argument("--output-dir", default="source", help="输出目录")
    parser.add_argument("--project", default=None, help="项目目录（用于加载 source.md 角色和写回确认位）")
    parser.add_argument("--phase", choices=["full-scan", "extract"], default="extract",
                        help="full-scan: 0.1a 全文扫描; extract: 0.1b 素材提取（默认）")
    args = parser.parse_args()

    if args.phase == "full-scan":
        result = run_full_scan(args.novel, args.output_dir)
        print(f"\n[0.1a] 全文扫描完成")
        print(f"[章节] {result['chapter_count']} 章")
        print(f"[高潮段] {len(result['climax_segments'])} 个候选")
        print(f"[冲突] {len(result['conflicts'])} 处")
        print(f"[产出] _full_scan.md / _conflict_map.md / _pacing_plan.md")
        print(f"[下一步] 运行 --phase extract 进入 0.1b 素材提取")
        sys.exit(0)

    # 解析项目目录
    if args.project:
        project_dir = Path(args.project)
    else:
        project_dir = Path(args.output_dir).parent
        if not (project_dir / "ctl" / "project_spec.json").exists():
            project_dir = None

    result = generate_report(args.novel, args.output_dir, project_dir)

    # 输出关键结论
    print(f"\n[数据] 市场潜力: {result['market']['rating']} ({result['market']['score']}/100)")
    print(f"[目标] 最佳赛道: {result['genre']['best_genre'] or '未确定'}")
    print(f"[频段] {result['genre']['gender_freq']}（{result['genre']['gender_confidence']}%）")
    print(f"[主技] {result['primary_technique']['primary']}（备选: {', '.join(result['primary_technique']['secondary']) or '无'}）")
    nt = result['genre'].get('narrative_tone', {})
    conf = '低置信' if nt.get('low_confidence') else '高置信'
    print(f"[调性] {nt.get('label', '未识别')}（{conf}）")
    print(f"[WARN] 禁区: {', '.join(result['genre']['forbidden_hits']) if result['genre']['forbidden_hits'] else '无'}")
    print(f"[角色] 主要角色: {len(result['characters'])}个")
    print(f"[冲突] 核心冲突: {len(result['conflicts'])}处")
    # 将角色列表写入 project_spec.json（供下游 design/write 使用）
    spec_root = str(project_dir) if project_dir else args.output_dir
    _write_characters_to_spec(spec_root, result.get('characters', []))

    print(f"[提取] 核心爽点: {len(result['satisfying_moments'])}个")
    print(f"[提取] 核心钩子: {len(result['hooks'])}个")
    print(f"[删除] 建议删除: {result.get('deletion', {}).get('total_deletable_chars', 0)}字")
