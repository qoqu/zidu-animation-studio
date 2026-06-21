"""
write_episode_from_design.py — 从设计JSON生成剧本粗稿

输入: 设计JSON + 源小说文本
输出: 可直接投递给check_episode.py的剧本粗稿

工作方式:
1. 读取设计JSON获取场景列表、冲突、角色
2. 从源小说提取完整叙事段落（按episode_plan的章节号锁定）
3. 将叙事段落保持连贯地转为▲动作行
4. 输出结构化剧本文件
"""

import json
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)
from genre_lexicon import get_genre_filter, get_project_genre
import os
import random
import re
import sys
from pathlib import Path


# ══════════════════════════════════════════════
# 读取辅助
# ══════════════════════════════════════════════

def load_json(path):
    return json.loads(Path(path).read_text("utf-8"))


def find_project_root(path: str) -> str:
    """从任意项目路径向上找 project_spec.json"""
    p = Path(path).resolve()
    for parent in [p] + list(p.parents):
        if (parent / "ctl" / "project_spec.json").exists():
            return str(parent)
    return str(p)


def load_novel_chunks(novel_path: str) -> list[dict]:
    """读取源小说并按章节分块"""
    text = Path(novel_path).read_text("utf-8")
    lines = text.split("\n")

    chapters = []
    current_ch = {"num": 0, "title": "", "start": 0, "lines": []}
    chapter_pattern = re.compile(r"^第(\d+)章")

    for i, line in enumerate(lines):
        m = chapter_pattern.search(line.strip())
        if m:
            if current_ch["lines"]:
                chapters.append(current_ch)
            current_ch = {
                "num": int(m.group(1)),
                "title": line.strip(),
                "start": i,
                "lines": []
            }
        else:
            current_ch["lines"].append(line)

    if current_ch["lines"]:
        chapters.append(current_ch)

    return chapters


def load_project_characters(project_root: str) -> tuple[list[str], list[str]]:
    """从 project_spec.json 读取角色名列表，返回 (female_names, male_names)"""
    # 默认兜底（任何项目至少有一个女主角）
    default_female = ['女主角']
    default_male = ['男主角']
    spec_path = Path(project_root) / "ctl" / "project_spec.json"
    if not spec_path.exists():
        return default_female, default_male
    try:
        spec = json.loads(spec_path.read_text('utf-8'))
        chars = spec.get("characters", [])
        if not chars:
            return default_female, default_male
        female_names = []
        male_names = []
        for c in chars:
            name = c.get("name", "")
            gender = c.get("gender", "")
            if not name:
                continue
            if gender in ("女", "female", "F"):
                female_names.append(name)
            elif gender in ("男", "male", "M"):
                male_names.append(name)
            else:
                # 无性别标记时排序：有女主角标记的按女主角处理
                female_names.append(name)
        # 确保至少有一个
        if not female_names:
            female_names = default_female
        if not male_names:
            male_names = default_male
        return female_names, male_names
    except Exception:
        return default_female, default_male


def _filter_shot_content(text: str, female_names: list[str] | None = None, male_names: list[str] | None = None) -> str:
    """第一人称叙述→第三人称可拍描述，去掉内心独白、镜子反射"""
    if female_names is None:
        female_names = ['女主角']
    if male_names is None:
        male_names = ['男主角']
    heroine = female_names[0] if female_names else '女主角'
    # 第一人称→第三人称
    text = re.sub(r'(?<=[，。！？\s])我(?![的就有也还又已在是正被让把对])', heroine, text)
    text = re.sub(r'(?<![""\u201c\u201d\u300c\u300d\u300e\u300f\u3010\u3011\uff09\uff09])我的', heroine + '的', text)
    text = re.sub(r'(?<![""\u201c\u201d\u300c\u300d\u300e\u300f\u3010\u3011\uff09\uff09])\b我\b', heroine, text)
    text = re.sub(r'把我', '把' + heroine, text)
    text = re.sub(r'往我', '往' + heroine, text)
    text = re.sub(r'对我', '对' + heroine, text)
    # 流体/下雨→静态替代
    text = re.sub(r'下着雨[^。！？]*[。！？]?', '窗外夜色沉沉，雨水无声地挂在玻璃上——静止画面', text)
    text = re.sub(r'流水[^。！？]*[。！？]?', '', text)
    text = re.sub(r'冒出热气[^。！？]*[。！？]?', '', text)
    # 镜子相关镜头→删除
    text = re.sub(r'镜子[^，。！？]*[。！？]?', '', text)
    text = re.sub(r'镜子里[^，。！？]*[。！？]?', '', text)
    # 内心独白
    for pat in ['像是[^，。！？]*', '我能感觉到[^，。！？]*', '我知道[^，。！？]*',
                f'这个字{heroine}上辈子就学会[^。！？]*', '更怕的[^。！？]*',
                '不是想象出来[^。！？]*', '看不出来[^。！？]*']:
        text = re.sub(pat + '[。！？]?', '', text)
    # 代词她/他→猜测角色名（全文替换，不留残留，全局+行内两层分析）
    # female_names和male_names由上游传入，不再硬编码
    # 非视觉内容→源头清洗（避免checker报告）
    # 时间跳跃词
    text = re.sub(r'(?:上辈子|前世|重生前|当初|想当初|曾经).{0,20}[。！？]?', '（定场静默）', text)
    # 纯心理状态（我+感觉动词）
    text = re.sub(r'(?:我以为|我感到|我心想|我觉得|我感觉|我意识到|我信了|我不信|我后悔|我明白|我不知道|我不甘心|我嘴硬|我心虚|我理亏).{0,20}[。！？]?', '（静默反应）', text)
    # 无"我"前缀的"觉得/感到"（EP04"不觉得痛"、EP08"连自己都觉得陌生"）
    text = re.sub(r'(?:能|会|可能|竟然|居然|还是|连|比|自己|自己都|连自己都)(?:都)?[:：]?(?:不觉得|觉得|感到|感觉到).{0,10}[。！？]?', '（静默反应）', text)
    text = re.sub(r'(?:能|会|可能)感觉到.{0,8}[。！？]?', '（静默）', text)
    # "比前世/上辈子/记忆里 还要/更"（EP01 L41）
    text = re.sub(r'比(?:前世|上辈子|记忆里|记忆)[^，。！？]{0,8}(?:还|更|还要)[^，。！？]{0,4}[。！？]?', '（表情定帧）', text)
    # 抽象叙事
    text = re.sub(r'(?:这就是命|命该如此|逃不掉|躲不过|怎么就|都过去了)[^。！？]{0,8}[。！？]?', '（黑屏/空镜）', text)
    # 全局统计哪个角色出现最多，作为行内无角色名时的兜底
    global_males = {mn: text.count(mn) for mn in set(male_names)}
    global_best_male = max(global_males, key=global_males.get) if any(global_males.values()) else ''
    # 她≠heroine，所以全局女角色兜底排除heroine
    global_females = {fn: text.count(fn) for fn in set(female_names) if fn != heroine}
    global_best_female = max(global_females, key=global_females.get) if any(global_females.values()) else ''
    # 逐行处理
    parts = text.split('\n')
    clean_parts = []
    dialogue_re = re.compile(r'^[\u4e00-\u9fa5]{1,6}(?:[（(][^）)]*[）)])?[：:]')
    for part in parts:
        if not part.strip():
            clean_parts.append(part)
            continue

        # 对话/OS/VO行豁免：角色自然语言中的代词不替换
        stripped = part.strip()
        if dialogue_re.match(stripped):
            clean_parts.append(part)
            continue
        # 非对白行但有冒号：冒号后的内容视为对话/OS/VO豁免
        colon_pos = part.find('：')
        if colon_pos >= 0:
            narrative_part = part[:colon_pos]
            dialogue_part = part[colon_pos:]
        else:
            narrative_part = part
            dialogue_part = ''

        # 行内搜索（只在叙事部分搜）
        inline_female = ''
        inline_male = ''
        for fn in set(female_names):
            if fn in narrative_part:
                inline_female = fn
                break
        for mn in set(male_names):
            if mn in narrative_part:
                inline_male = mn
                break
        # 降级：行内没找到角色名→用全局最多的
        last_female = inline_female or global_best_female
        last_male = inline_male or global_best_male
        # 替换她/他（仅在叙事部分）
        if '她' in narrative_part and last_female:
            narrative_part = narrative_part.replace('她', last_female)
        if '他' in narrative_part and last_male:
            narrative_part = narrative_part.replace('他', last_male)
        clean_parts.append(narrative_part + dialogue_part)
    text = '\n'.join(clean_parts)
    # 清理残留
    text = re.sub(r'\s{2,}', ' ', text)
    text = text.replace(heroine + heroine, heroine)
    text = text.replace('，。', '。')
    return text.strip()


def extract_dialogue(text: str) -> list[str]:
    """从小说文本中提取引用对话"""
    dialogues = []
    for m in re.finditer(r'"([^"]{4,})"', text):
        dialogues.append(m.group(1))
    return dialogues


# 技法 → 默认对话语气词（粗稿阶段，后续润色时调整）
_DIALOGUE_TONES = {
    "情绪段落化": "低声",
    "能力展示": "淡然",
    "场景递进": "沉声",
    "反转堆叠": "冷声",
    "混合": "低声",
}


def _dialogue_tone_for_technique(technique: str) -> str:
    """根据主技法返回默认对话语气词"""
    return _DIALOGUE_TONES.get(technique, "低声")


def count_shots_in_text(text: str) -> int:
    """估算文本中可提取的动作镜数"""
    # 按句号、感叹号、问号、省略号分句
    sentences = re.split(r'[。！？…]', text)
    sentences = [s.strip() for s in sentences if len(s.strip()) > 5]
    return max(1, min(len(sentences), 15))


# ══════════════════════════════════════════════
# 场景生成
# ══════════════════════════════════════════════

# 安全动作词根——这些动作AI可拍
SAFE_VERBS = [
    "站", "坐", "躺", "走", "停", "看", "转", "抬", "低", "握",
    "放", "靠", "闭", "睁", "抿", "呼", "吸", "抖", "颤",
    # v4.0.10 治本：补充修真/打斗/情绪高频动作词
    "推", "捡", "掏", "撕", "捏", "咬", "踏",
]

# 安全景别词
SAFE_SHOT_TYPES = ["全景", "中景", "近景", "特写", "远景", "中近景"]


def is_safe_action(text: str) -> bool:
    """判断动作描述是否安全（不含AI禁区模式）"""
    # 简化的安全检测
    unsafe_patterns = [
        "裂开", "烧穿", "烫伤", "割碎", "刺穿", "碎",
        "流水", "泼", "洒", "溅", "碎",
        "镜面", "反射", "倒影",
        "捏", "捻", "搓", "转", "弹",
    ]
    for p in unsafe_patterns:
        if p in text:
            return False
    return True


# ─── 通用空镜候选池（v4.0.11 治本：从源小说抽取，不再 hardcode 任何题材） ───
# 通用景物关键词：跨题材通用（空间/自然/实物/色彩光影/声音/天气时辰 6 维度）
ENV_SHOT_KEYWORDS = re.compile(
    r"("
    r"洞府|洞|石室|石屋|厅堂|殿堂|殿|堂|台|坛|广场|城|镇|山|峰|崖|谷|林|海|湖|泉|潭|河|溪|桥|塔|楼阁|院落|院子|屋|门|窗|墙|柱|石阶|石门|石道|石路|石桌|石椅|石壁|山路|山道|洞口|祠堂|山巅|山脚|山腰|山崖|山壁|山腹|崖壁|石台|石阵|禁地|秘境|废墟|残垣|祭坛|"
    r"天|云|雾|霞|光|影|风|雨|雪|霜|雷|电|月|日|星|夜|晨|昏|朝|暮|阳|阴|气|灵气|真气|法力|灵力|仙气|寒气|杀气|死气|阴气|气机|气场|气浪|气流|气息|"
    r"白|黑|红|青|蓝|紫|金|银|灰|碧|翠|墨|绯|血|苍白|惨白|雪白|灰白|暗红|暗紫|幽蓝|幽暗|明亮|黯淡|暗淡|幽|寒|冰冷|凛冽|灼热|炽热|灼|炽|闪|耀|晃|刺眼|眩目|幽光|寒光|冷光|暗光|"
    r"声|响|音|鸣|啸|吼|喝|哼|吟|哀|嘶|轰|嗡|震|颤|抖|回响|回音|余音|脚步|风啸|剑鸣|钟声|鼓声|铃音|"
    r"雪|雨|风|雾|霜|露|冰|寒|冷|热|暑|阴|晴|晨|朝|午|暮|夜|黄昏|黎明|拂晓|正午|深夜|子时|三更|五更|天明|天黑"
    r")"
)

# v4.0.13 心理/动作描写拒绝表（"心头一沉""脑中闪过"等是心理不是环境）
PSYCH_VERB_REJECT = re.compile(
    r"("
    r"心头|心里|心中|胸中|胸膛|胸腔|脑海|脑中|脑里|脑际|心底|内心|意念|神识|神念|神海|识海|灵台|识念|心念|心湖|心海|心境|心神|心绪|心潮|心头|脑海|脑海|心弦|心扉|心绪|心头|脑海中|心中|胸中|胸膛|心底|心里|脑海|脑中"
    r"|" + r"闪过|一沉|一紧|一松|一怔|一凛|一振|一惊|一跳|一颤|一僵|一凝|一凝|一晃|一晃|暗道|暗想|暗忖|暗骂|暗恨|暗叹|暗骂|暗叫|暗自|暗下|暗生|暗生|心生|生起|涌起|浮起|泛起|掠过|升腾|翻涌|翻腾|翻搅|翻搅|翻腾"
    r")"
)

# 现代都市特指词（反过滤：源文里有这些词时跳过该句）
MODERN_URBAN_REJECT = re.compile(
    r"("
    r"百叶窗|玻璃杯|办公桌|电梯|会议室|写字楼|地下车库|咖啡|红酒|霓虹|路灯|日光灯|混凝土|钢笔|文件夹|笔记本电脑|电脑|手机|地铁|公交|出租车|红绿灯|斑马线|天桥|地下通道|商场|超市|便利店|餐馆|餐厅|咖啡厅|酒吧|酒馆|夜店|街道|马路|公路|高速公路|小区|公寓|出租房|楼房|楼层|楼梯|扶手|电梯间|电梯门|楼层指示灯|指示灯|日光灯管|台灯|落地灯|吊灯|吸顶灯|灯管|灯罩|窗帘|纱帘|百叶|窗台|窗框|窗玻璃|玻璃门|玻璃窗|玻璃面|玻璃板|玻璃片|玻璃渣|玻璃碎|玻璃碎片|玻璃瓶|玻璃壶|玻璃罐|玻璃碗|玻璃盘|玻璃碟|玻璃盆|玻璃缸|玻璃箱|玻璃柜|玻璃桌|玻璃茶几|玻璃台面|玻璃面板|玻璃幕墙"
    r")"
)

# 通用兜底（无候选池时使用，无题材特征）
FALLBACK_ENV_SHOT = "（特写）角色站在原地，目光看着前方——静止画面"
# v4.0.15 修真 FALLBACK 扩 5→20 句（修真专用，命中修真 positive 词表）
FALLBACK_ENV_SHOTS = [
    "玄冰宫山门石阶在风雪中安静延伸",
    "洞府方向传来幽幽灵气波动",
    "寒风吹动石门上残破的符纸",
    "山巅云海翻涌，晨光从云层间漏下",
    "风从山崖上吹过，枯叶飘零",
    "一盏油灯摇曳，火焰被气流拉长",
    "水面微动，倒影散开又重新聚拢",
    "玉简反光一闪，寒光映射洞府石壁",
    "祭坛上香炉青烟袅袅升起",
    "阵法阵眼幽幽发光",
    "远处论道台空无一人，寒霜覆石阶",
    "暮色中石门紧闭，封印符文闪烁",
    "山门牌坊在云雾中若隐若现",
    "崖边枯木斜立，孤影在寒风中摇曳",
    "洞府密室中，灵气在虚空中缓缓流动",
    "祠堂牌位在烛火中投下长影",
    "晨雾中石像静默，符光在眼底微微闪烁",
    "残雪覆盖山道，远处传来钟声回荡",
    "剑气掠过石壁，留下淡淡光痕",
    "古木参天，树影在石阶上摇曳",
]


def build_novel_env_shot_index(novel_path: str, project_root: Path | None = None) -> list[str]:
    """v4.0.11 治本：从源小说抽取空镜候选池。

    v4.0.14 题材自适应：从 project_spec.json.genre_code 选词表，跨题材通用。
    positive 命中即保留，negative 命中即拒绝，未挂载题材时回退到 ENV_SHOT_KEYWORDS+MODERN_URBAN_REJECT。
    候选池按出现顺序返回。
    """
    if not novel_path or not Path(novel_path).exists():
        return []
    text = Path(novel_path).read_text("utf-8")
    # 按中文标点切句
    sentences = re.split(r"[。！？…\n]+", text)

    # v4.0.14 题材自适应：从 project_spec.json.genre_code 选词库
    if project_root is None:
        # 尝试从 novel_path 反推 project_root
        # novel_path 通常是 <project_root>/source/source_novel.md
        project_root = Path(novel_path).parent.parent if Path(novel_path).name == "source_novel.md" else None
    if project_root is not None:
        spec_path = Path(project_root) / "ctl" / "project_spec.json"
        genre = get_project_genre(spec_path)
        genre_pos, genre_neg = get_genre_filter(genre)
    else:
        genre_pos, genre_neg = None, None

    pool: list[str] = []
    seen: set[str] = set()
    # v4.0.12a 打磨项 A：对话型空镜过滤
    DIALOG_REJECT = re.compile(
        r'[\u201c\u201d\u2018\u2019]|'
        r'[\u00A0]?[：:][\u00A0]?|'
        r'(?:他|她|那|某人|老者|男子|女子|老人|少年|青年|少女|中年人|萧玗|柳如烟|沈墨寒|伊莎贝拉夫人|逸轩|长老|掌门|守门弟子|执法长老|执法弟子|此人|此人|大师兄|沈柳|伊莎贝拉|柳|沈|萧)(?:说道|问|答|说|道|喊|叫|笑|冷声|沉声|缓缓|高声|低声|轻声|说道|继续道|接道|问|问' + r'道|问道)'
    )
    for s in sentences:
        s = s.strip()
        if len(s) < 8 or len(s) > 100:
            continue
        # v4.0.14 题材自适应：positive 命中即保留（替换通用 ENV_SHOT_KEYWORDS）
        if genre_pos is not None:
            if not genre_pos.search(s):
                continue
        else:
            # 回退：通用景物关键词
            if not ENV_SHOT_KEYWORDS.search(s):
                continue
        # v4.0.14 题材自适应：negative 命中即拒绝（替换通用 MODERN_URBAN_REJECT）
        if genre_neg is not None:
            if genre_neg.search(s):
                continue
        else:
            # 回退：通用现代都市特指词
            if MODERN_URBAN_REJECT.search(s):
                continue
        # v4.0.12a：对话型句子 → 跳过（空镜不该是台词或心理活动）
        if DIALOG_REJECT.search(s):
            continue
        # v4.0.13：心理/动作描写 → 跳过（"心头一沉"等不是环境镜头）
        if PSYCH_VERB_REJECT.search(s):
            continue
        # 去重
        if s in seen:
            continue
        seen.add(s)
        pool.append(s)
    return pool


# 主技法 → 镜头模板的路由（5 种技法 + 默认）
# v4.0.11 治本：empty_texts 字段全部删除，由 build_novel_env_shot_index 从源小说实时抽取
TECHNIQUE_TEMPLATES = {
    "情绪段落化": {
        "action_window": 18,        # 动作片段前后窗口偏小（抓细节）
        "empty_ratio": 0.25,        # 空镜偏多
    },
    "能力展示": {
        "action_window": 30,        # 动作窗口偏大（允许技能/特效描述）
        "empty_ratio": 0.15,        # 空镜偏少
    },
    "场景递进": {
        "action_window": 25,
        "empty_ratio": 0.20,
    },
    "反转堆叠": {
        "action_window": 20,
        "empty_ratio": 0.30,        # 空镜最多（留白多）
    },
    "混合": {
        "action_window": 22,        # 中等窗口（兼顾不同技法）
        "empty_ratio": 0.20,        # 取常见技法的中值
    },
}

# 默认模板（未识别主技法时）—— v4.0.11 治本：empty_texts 字段删除
DEFAULT_TEMPLATE = {
    "action_window": 20,
    "empty_ratio": 0.20,
}


# ══════════════════════════════════════════════
# v4.0.17 治本：叙事块驱动分镜
# 从源小说提取完整叙事段落，按 episode_plan.md 标记的章节号锁定原文，
# 叙事块内部保持原文叙事情感连贯性，块之间用空镜过渡。
# ══════════════════════════════════════════════


def _parse_episode_chapter_refs(plan_text: str, ep_num: int) -> list[int]:
    """从 episode_plan.md 提取"对应高潮段"的章节号"""
    pattern = rf"## 第\s*{ep_num}\s*集[：:][^\n]*\n(.*?)(?=\n## 第\s*\d+\s*集[：:]|\Z)"
    m = re.search(pattern, plan_text, re.DOTALL)
    if not m:
        return []
    section = m.group(1)
    cm = re.search(r"对应高潮段[：:]\s*(.+)", section)
    if not cm:
        return []
    ref_text = cm.group(1).strip()
    return [int(n) for n in re.findall(r"\d+", ref_text)]


def _split_chapter_into_segments(chapter_text: str) -> list[str]:
    """按自然段间距切分一章为叙事段。

    以连续空行为边界切分，相邻短文段（<100字）合并。
    """
    # 去掉章节标题行和分隔线
    clean = re.sub(r"^第\d+章\s*$", "", chapter_text, flags=re.MULTILINE)
    clean = re.sub(r"^=+\s*$", "", clean, flags=re.MULTILINE)
    # 按空行切段
    segments_raw = re.split(r"\n\s*\n+", clean)
    segments_raw = [s.strip() for s in segments_raw if s.strip() and len(s.strip()) > 20]
    if not segments_raw:
        return [clean.strip()] if clean.strip() and len(clean.strip()) > 20 else []
    # 合并短段
    merged = []
    buf = []
    for seg in segments_raw:
        if buf and sum(len(s) for s in buf) < 100:
            buf.append(seg)
        else:
            if buf:
                merged.append("\n\n".join(buf))
            buf = [seg]
    if buf:
        merged.append("\n\n".join(buf))
    return merged


def extract_narrative_blocks(
    chapters: list[dict],
    ep_num: int,
    plan_text: str,
) -> list[dict]:
    """v4.0.17 治本：提取第 N 集的完整叙事块。

    从 episode_plan.md 读取"对应高潮段"标注的章节号，
    在源小说对应章节中切出完整叙事段。
    每个块 = {"text": 原文段落组, "source_chapter": 章号}
    """
    chapter_nums = _parse_episode_chapter_refs(plan_text, ep_num)
    if not chapter_nums:
        # fallback: 按集号比例估算
        total = len(chapters)
        if total > 0:
            start_ch = min(max(1, (ep_num - 1) * 2 + 1), total)
            end_ch = min(start_ch + 1, total)
            chapter_nums = list(range(start_ch, end_ch + 1))
    blocks = []
    seen_chapters = set()
    for ch in chapters:
        if ch["num"] in chapter_nums and ch["num"] not in seen_chapters:
            seen_chapters.add(ch["num"])
            chapter_text = "\n".join(ch["lines"])
            segments = _split_chapter_into_segments(chapter_text)
            for seg in segments:
                blocks.append({
                    "text": seg,
                    "source_chapter": ch["num"],
                })
    return blocks


def _narrative_to_shots(
    text: str,
    start_shot_idx: int,
    is_opening: bool = False,
) -> list[str]:
    """将一段叙事文本转化为镜头行序列。

    保持叙事内部连贯——不随机插空镜，不拆碎段落。
    规则：
    - 按句号/感叹号/问号/分号切句
    - 含可见动作/状态/环境的句子转为▲镜头
    - 纯心理/闪回/抽象叙事跳过
    - 短句(≤5字)合并到相邻句
    - 景别按SAFE_SHOT_TYPES轮换
    """
    if not text or not text.strip():
        return []

    sentences = re.split(r"[。！？；]", text)
    sentences = [s.strip() for s in sentences if s.strip()]

    # 合并短句
    merged = []
    i = 0
    while i < len(sentences):
        s = sentences[i]
        if len(s) <= 5 and i + 1 < len(sentences):
            merged.append(s + "，" + sentences[i + 1])
            i += 2
        else:
            merged.append(s)
            i += 1

    shots = []
    shot_idx = start_shot_idx

    for sent in merged:
        if len(sent) < 4:
            continue
        # 纯心理/非视觉内容跳过
        if re.search(r"(?:心想|心道|暗道|暗想|默念|脑海|意识[^流]|前世|上辈子|重生|记忆中|记得|想起|回忆起)", sent):
            continue
        # 对白行跳过（引号/对话标记）——任何含引号的句子都是对话或对话-叙事混排，不可拍
        # 注意：不用r-string，\u201c等在非raw字符串中才会解析为Unicode字符
        _QUOTE_CHARS = set('"\u201c\u201d\u300c\u300d\u300e\u300f\u2018\u2019')
        if any(c in _QUOTE_CHARS for c in sent):
            continue
        # 冒号后接引号模式
        if re.search(r'[：:]"', sent):
            continue
        # 口语化对白特征（无引号但明显是对话/喊话/直接称呼）
        if re.match(r'^(?:夫君|娘子|师父|师兄|师姐|师弟|师妹|如烟|墨寒|萧珩|逸轩)[，,、]', sent):
            continue
        if re.match(r'^(?:你|我|他|她)(?:觉得|知道|以为|会信|能信|给脸|别给脸|给我|不是|算什么|凭什么)', sent):
            continue
        if re.match(r'^(?:别|不要|快|赶紧|立刻|马上|给我|把[你我他她]|区区|不过|可惜|只可惜)', sent):
            continue
        if re.match(r'^(?:废物|小畜生|找死|混账|放肆|大胆|住口|闭嘴|滚|站住)', sent):
            continue
        # 公开审判/指控式对白（"各位XX"、"此人XX"、"其心可诛"等）
        if re.match(r'^(?:各位|诸位|此人|这厮|那厮|此子|他这|她这)', sent):
            continue
        if re.search(r'(?:其心可诛|罪不可恕|罪不容诛|按宗门规矩|按门规|按照惯例)', sent):
            continue
        # 说话动词+逗号=对白开头（"萧珩说道，"后面的内容）
        if re.search(r'[说道问喊叫笑骂怒叹]道?[，,]$', sent.strip()[-4:]):
            continue
        # 纯抽象叙事开头跳过
        if re.match(r"^(?:这|那|而|但|然而|不过|可是|只是|总之|于是|接着|随后|此后|从此|以后|原来|其实|毕竟|按理)", sent):
            continue
        # 闪回/倒叙标记跳过
        if re.search(r"【闪回】", sent):
            continue

        clean = sent.strip("，。！？…； ")
        if len(clean) < 5:
            continue

        shot_type = SAFE_SHOT_TYPES[shot_idx % len(SAFE_SHOT_TYPES)]
        shots.append(f"▲({shot_type}) {clean}")
        shot_idx += 1

    return shots


def build_scene_from_narrative_blocks(
    blocks: list[dict],
    scene_num: int,
    title: str,
    characters: list[str],
    target_shots: int,
    technique: str = "情绪段落化",
    is_opening: bool = False,
    env_shot_pool: list[str] | None = None,
    env_offset: int = 0,
) -> tuple[str, int]:
    """v4.0.17 治本：从一个或多个叙事块构建场景镜头。

    叙事块内部保持原文连贯——镜头按原文顺序生成，
    块与块之间插空镜过渡，不在块内部插空镜打断叙事。
    """
    tmpl = TECHNIQUE_TEMPLATES.get(technique, DEFAULT_TEMPLATE)
    empty_quota = max(1, int(target_shots * tmpl["empty_ratio"]))
    _empty = env_shot_pool if env_shot_pool else [FALLBACK_ENV_SHOT]

    lines = []
    lines.append(f"### 场景{scene_num}：{title}")
    lines.append(f"| 人物: {', '.join(characters)}")
    lines.append(f"| 主技法: {technique}")
    lines.append("")

    all_shots = []
    shot_idx = 0
    empty_used = 0

    for b_idx, block in enumerate(blocks):
        # 块间空镜过渡（非首块）
        if b_idx > 0 and empty_used < empty_quota:
            ei = (env_offset + b_idx) % len(_empty) if _empty else 0
            all_shots.append(f"▲(空镜) {_empty[ei]}")
            empty_used += 1

        # 叙事块→镜头
        block_shots = _narrative_to_shots(block["text"], shot_idx, is_opening and b_idx == 0)
        all_shots.extend(block_shots)
        shot_idx += len(block_shots)

    # Trim：镜头多于target时均匀抽取中间部分
    if len(all_shots) > target_shots:
        if target_shots >= 3:
            middle = all_shots[1:-1]
            middle_count = target_shots - 2
            if middle and middle_count > 0:
                step = max(1, len(middle) // middle_count)
                all_shots = all_shots[:1] + middle[::step][:middle_count] + all_shots[-1:]
            else:
                all_shots = all_shots[:target_shots]
        else:
            all_shots = all_shots[:target_shots]

    # Pad：镜头不够时用空镜补足
    while len(all_shots) < target_shots:
        ei = (env_offset + empty_used) % len(_empty) if _empty else 0
        all_shots.append(f"▲(空镜) {_empty[ei]}")
        empty_used += 1

    all_shots = all_shots[:target_shots]
    lines.extend(all_shots)
    lines.append("")

    return "\n".join(lines), env_offset + empty_used


def build_episode(
    ep_num: int,
    project_root: str,
    output_dir: str | None = None,
) -> str:
    """v4.0.17 治本：叙事块驱动的剧本生成。

    改动：
    - 不做 beat 机械展开。改从源小说按 episode_plan 的章节号提取完整叙事块。
    - 叙事块内部保持原文连贯，不切碎、不随机插空镜。
    - 块之间用空镜过渡。场景对应：前 N-1 块→场景1，后 N 块→场景2。
    """
    # 读取设计
    design_path = Path(project_root) / "designs" / f"ep{ep_num:02d}_design.json"
    if not design_path.exists():
        print(f"设计文件不存在: {design_path}")
        sys.exit(1)
    design = load_json(str(design_path))

    # 读取源小说
    novel_path = Path(project_root) / "source" / "source_novel.md"
    chapters = load_novel_chunks(str(novel_path)) if novel_path.exists() else []

    # 读取 episode_plan
    plan_path = Path(project_root) / "source" / "episode_plan.md"
    plan_text = plan_path.read_text("utf-8") if plan_path.exists() else ""

    # v4.0.17 治本：从源小说提取完整叙事块
    narrative_blocks = extract_narrative_blocks(chapters, ep_num, plan_text)

    # v4.0.11 空镜池：从源小说实时抽取
    novel_env_pool = build_novel_env_shot_index(str(novel_path) if chapters else "", project_root=Path(project_root))
    if novel_env_pool:
        random.shuffle(novel_env_pool)

    # 设计元数据
    title = design.get("title", f"第{ep_num}集")
    required_scenes = design.get("required_scenes", [])
    core_conflict = design.get("core_conflict", "")
    description = design.get("description", "")
    mid_technique = design.get("mid_act_technique", "情绪段落化")
    rhythm_density = design.get("rhythm_density", "中等")
    has_paywall = design.get("has_paywall", False)

    # 角色映射
    female_names, male_names = load_project_characters(project_root)
    all_named_chars = female_names + male_names
    heroine = female_names[0] if female_names else '女主角'
    all_chars = [heroine] + [c for c in all_named_chars if c != heroine][:2]

    # 场景数与镜头分配
    num_scenes = len(required_scenes)
    if num_scenes < 1:
        num_scenes = 2
        required_scenes = ["场景1", "场景2"]

    TECHNIQUE_DENSITY = {
        "情绪段落化": 25,
        "能力展示": 30,
        "场景递进": 26,
        "反转堆叠": 28,
        "混合": 27,
    }
    if rhythm_density == "高":
        base_shots = 30
    elif rhythm_density == "低":
        base_shots = 22
    else:
        base_shots = TECHNIQUE_DENSITY.get(mid_technique, 25)
    target_shots = max(20, min(base_shots, 28) if ep_num == 1 else base_shots)

    shots_per_scene = [max(5, target_shots // num_scenes)] * num_scenes
    remainder = target_shots - sum(shots_per_scene)
    shots_per_scene[0] += remainder

    # v4.0.17 治本：叙事块按顺序分配
    # 前一半块→场景1，后一半→场景2（如果只有1场景则全部进场景1）
    total_blocks = len(narrative_blocks)
    if total_blocks == 0:
        block_split = [[] for _ in range(num_scenes)]
    elif num_scenes == 1:
        block_split = [narrative_blocks]
    else:
        split_at = max(1, total_blocks // 2)
        block_split = [narrative_blocks[:split_at], narrative_blocks[split_at:]]
        while len(block_split) < num_scenes:
            block_split.append([])

    # ── 构建输出 ──
    output = []
    output.append(f"# 第{ep_num:02d}集：{title}")
    output.append("")
    output.append(f"> 核心冲突: {core_conflict}")
    output.append(f"> 设计说明: {description}")
    if has_paywall:
        output.append(f"> 付费集: true")
    output.append("")

    env_offset = 0
    for i in range(num_scenes):
        scene_blocks = block_split[i] if i < len(block_split) else []
        scene_output, env_offset = build_scene_from_narrative_blocks(
            blocks=scene_blocks,
            scene_num=i + 1,
            title=required_scenes[i] if i < len(required_scenes) else f"场景{i+1}",
            characters=all_chars[:min(len(all_chars), 2 + i)],
            target_shots=shots_per_scene[i],
            technique=mid_technique,
            is_opening=(ep_num == 1 and i == 0),
            env_shot_pool=novel_env_pool,
            env_offset=env_offset,
        )
        output.append(scene_output)

    # 额外台词行：从源小说提取关键对话（最后一场景1-2句）
    dialogue_used = False
    for i in reversed(range(num_scenes)):
        if dialogue_used:
            break
        if not chapters:
            break
        for ch in chapters:
            ch_text = "\n".join(ch["lines"])
            dialogues = extract_dialogue(ch_text)
            if dialogues:
                for d_idx, d in enumerate(dialogues[:2]):
                    speaker = all_chars[min(1, len(all_chars) - 1)] if len(all_chars) > 1 else heroine
                    tone = _dialogue_tone_for_technique(mid_technique)
                    output.append(f"{speaker}（{tone}）")
                    output.append(d)
                dialogue_used = True
                break

    output.append("")
    return "\n".join(output)


# ══════════════════════════════════════════════
# 命令行入口
# ══════════════════════════════════════════════

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python write_episode_from_design.py <集号> [--project-root <路径>]")
        print("示例: python write_episode_from_design.py 01")
        sys.exit(1)

    ep_num = int(sys.argv[1])
    project_root = "."
    output_dir = None

    for i, arg in enumerate(sys.argv):
        if arg == "--project-root" and i + 1 < len(sys.argv):
            project_root = sys.argv[i + 1]
        elif arg == "--output-dir" and i + 1 < len(sys.argv):
            output_dir = sys.argv[i + 1]

    # 自动发现项目根
    detected = find_project_root(project_root)
    if detected:
        project_root = detected
        print(f"项目根目录: {project_root}")

    if not output_dir:
        output_dir = str(Path(project_root) / "episodes")

    script = build_episode(ep_num, project_root, output_dir)

    out_path = Path(output_dir) / f"第{ep_num:02d}集.md"
    out_path.write_text(script, encoding="utf-8")
    print(f"粗稿已生成: {out_path}")
    print(f"   共 {script.count(chr(0x25b2))} 镜 | {len(re.findall(r'### 场景\d+', script))} 场景")
