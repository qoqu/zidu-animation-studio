"""
write_episode_from_design.py — 从设计JSON生成剧本粗稿

输入: 设计JSON + 源小说文本
输出: 可直接投递给check_episode.py的剧本粗稿

工作方式:
1. 读取设计JSON获取场景列表、冲突、角色
2. 从源小说提取相关段落（基于关键词匹配）
3. 将段落转换为▲动作行，保持可拍性约束
4. 输出结构化剧本文件
"""

import json
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)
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


def _chapter_map(ep_num: int, num_chapters: int, ratio: float = 1.5) -> tuple[int, int]:
    """集号到章节范围的映射。ratio 为平均每集消耗的章节数，默认 1.5 章/集。
    可通过 project_spec.json 的 chapter_per_episode 字段覆盖。"""
    if ep_num <= 1:
        return (1, 1)
    start_ch = 1 + int((ep_num - 1) * ratio)
    start_ch = min(start_ch, num_chapters)
    end_ch = min(int(start_ch + ratio), num_chapters)
    return (start_ch, end_ch)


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
    text = re.sub(r'(?<![""''「「『『【【））])我的', heroine + '的', text)
    text = re.sub(r'(?<![""''「「『『【【））])\b我\b', heroine, text)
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
    text = re.sub(r'(?:能|会|可能|竟然|居然|还是|连|比|连自己|自己|自己都|连自己都)(?:都)?[:：]?(?:不觉得|觉得|感到|感觉到).{0,10}[。！？]?', '（静默反应）', text)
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


def find_relevant_paragraphs(chapters: list[dict], ep_num: int, keywords: list[str], max_chars: int = 3000, scene_idx: int = 0, num_scenes: int = 1, female_names: list[str] | None = None, male_names: list[str] | None = None, chapter_ratio: float = 1.5) -> str:
    """按集号锁定章节范围，按场景索引切片（不同场景取不同段落）"""
    if not chapters:
        return ""

    start_ch, end_ch = _chapter_map(ep_num, len(chapters), chapter_ratio)

    range_chapters = [ch for ch in chapters if start_ch <= ch['num'] <= end_ch]
    if not range_chapters:
        range_chapters = [chapters[min(ep_num - 1, len(chapters) - 1)]]

    all_lines = []
    seen = set()

    for ch in range_chapters:
        for line in ch["lines"]:
            ls = line.strip()
            if len(ls) < 5 or ls.startswith("第") or "====" in ls:
                continue
            if ls in seen:
                continue
            seen.add(ls)

            matched = any(kw.strip() and len(kw.strip()) >= 2 and kw in ls for kw in keywords)
            if matched or len(all_lines) < max_chars // 30:
                all_lines.append(ls)

    # 关键词权重排序：匹配关键词多的段落排前面，防止切片切掉关键情节
    if keywords and any(kw.strip() and len(kw.strip()) >= 2 for kw in keywords):
        valid_kw = [kw.strip() for kw in keywords if len(kw.strip()) >= 2]
        def _score(line: str) -> int:
            return sum(1 for kw in valid_kw if kw in line)
        all_lines.sort(key=_score, reverse=True)

    # 按场景索引切片（排序后保留前 N 个高分段落）
    if not all_lines:
        return ""
    if num_scenes <= 1 or scene_idx >= num_scenes:
        raw = "\n".join(all_lines[:max(5, max_chars // 30)])
    else:
        chunk = max(1, len(all_lines) // num_scenes)
        start = scene_idx * chunk
        end = min(len(all_lines), start + chunk + 2)
        # 从排序后的列表中取当前场景的切片
        raw = "\n".join(all_lines[start:end])

    return _filter_shot_content(raw, female_names, male_names) if raw.strip() else ""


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

# 现代都市特指词（反过滤：源文里有这些词时跳过该句）
MODERN_URBAN_REJECT = re.compile(
    r"("
    r"百叶窗|玻璃杯|办公桌|电梯|会议室|写字楼|地下车库|咖啡|红酒|霓虹|路灯|日光灯|混凝土|钢笔|文件夹|笔记本电脑|电脑|手机|地铁|公交|出租车|红绿灯|斑马线|天桥|地下通道|商场|超市|便利店|餐馆|餐厅|咖啡厅|酒吧|酒馆|夜店|街道|马路|公路|高速公路|小区|公寓|出租房|楼房|楼层|楼梯|扶手|电梯间|电梯门|楼层指示灯|指示灯|日光灯管|台灯|落地灯|吊灯|吸顶灯|灯管|灯罩|窗帘|纱帘|百叶|窗台|窗框|窗玻璃|玻璃门|玻璃窗|玻璃面|玻璃板|玻璃片|玻璃渣|玻璃碎|玻璃碎片|玻璃瓶|玻璃壶|玻璃罐|玻璃碗|玻璃盘|玻璃碟|玻璃盆|玻璃缸|玻璃箱|玻璃柜|玻璃桌|玻璃茶几|玻璃台面|玻璃面板|玻璃幕墙"
    r")"
)

# 通用兜底（无候选池时使用，无题材特征）
FALLBACK_ENV_SHOT = "（特写）角色站在原地，目光看着前方——静止画面"


def build_novel_env_shot_index(novel_path: str) -> list[str]:
    """v4.0.11 治本：从源小说抽取空镜候选池。

    不绑定任何题材——通用景物关键词命中 + 现代都市特指词过滤。
    科幻/古风/修仙/现代都市全部走同一套机制。
    候选池按出现顺序返回，build_scene_block 按 i 索引取用。
    """
    if not novel_path or not Path(novel_path).exists():
        return []
    text = Path(novel_path).read_text("utf-8")
    # 按中文标点切句
    sentences = re.split(r"[。！？…\n]+", text)
    pool: list[str] = []
    seen: set[str] = set()
    for s in sentences:
        s = s.strip()
        if len(s) < 8 or len(s) > 100:
            continue
        # 通用景物关键词必须命中
        if not ENV_SHOT_KEYWORDS.search(s):
            continue
        # 现代都市特指词命中 → 跳过
        if MODERN_URBAN_REJECT.search(s):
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


def build_scene_block(
    scene_num: int,
    title: str,
    characters: list[str],
    reference_text: str,
    target_shots: int,
    is_opening: bool = False,
    technique: str = "情绪段落化",
    characters_all: list[str] | None = None,
    env_shot_pool: list[str] | None = None,
) -> str:
    """生成一个场景块（Markdown格式）。

    - `technique` 决定空镜比例（empty_ratio）和动作窗口（action_window）。
    - `env_shot_pool` 决定空镜的文本内容（v4.0.11 治本：由 build_novel_env_shot_index
      从源小说实时抽取，不绑定任何题材）。
      未提供时回退到 FALLBACK_ENV_SHOT 通用兜底。
    """
    tmpl = TECHNIQUE_TEMPLATES.get(technique, DEFAULT_TEMPLATE)
    # v4.0.11 治本：空镜文本从源小说候选池抽取，不再用 TECHNIQUE_TEMPLATES["empty_texts"]
    _empty_texts = env_shot_pool if env_shot_pool else [FALLBACK_ENV_SHOT]
    lines = []
    lines.append(f"### 场景{scene_num}：{title}")
    lines.append(f"| 人物: {', '.join(characters)}")
    lines.append(f"| 主技法: {technique}")  # 记录在剧本头部，方便后续审查
    lines.append("")

    # 从参考文本生成镜头
    # v4.0.10: 跳过三幕段元信息行（"- 建立（0-30s）：[beat:xxx]" 等 + 时间锚残片）
    ref_lines = [
        l.strip() for l in reference_text.split("\n")
        if l.strip() and len(l.strip()) > 8
        and not re.match(r"^\s*-\s*(建立|对抗|钩子结尾)", l)
        and not re.match(r"^\d+-\d+s[）)]", l)  # 0-30s）：[beat:...] 残片
    ]

    # 按句拆成动作单位
    shot_units = []
    for rl in ref_lines:
        # 去掉对话
        rl_clean = re.sub(r'"([^"]*)"', "", rl)
        rl_clean = re.sub(r'[\u201c\u201d][^\u201c\u201d]*[\u201c\u201d]', "", rl_clean)
        # 拆句（含逗号：逗号是中文自然句子边界）
        parts = re.split(r'[。！？…；，]', rl_clean)
        for p in parts:
            p = p.strip()
            if len(p) > 5:
                shot_units.append(p)

    # 构建实际镜头
    shots = []
    empty_shots_needed = max(2, int(target_shots * tmpl["empty_ratio"]))
    empty_placed = 0

    for i, unit in enumerate(shot_units):
        if len(shots) >= target_shots:
            break
        unit = unit.strip()

        # 空镜分配：按比例插入（文本用调性感知的，比例用技法的）
        if empty_placed < empty_shots_needed and i > 0 and i % 4 == 0:
            shots.append(f"▲{_empty_texts[empty_placed % len(_empty_texts)]}")
            empty_placed += 1
            continue

        # 构建动作行
        verba_found = [v for v in SAFE_VERBS if v in unit]
        if verba_found:
            # 找到文本中最早出现的动词作为锚点（不是列表顺序）
            anchor = min(verba_found, key=lambda v: unit.find(v))
            # 截取包含该动词的短片段（窗口大小由主技法决定）
            idx = unit.find(anchor)
            win = tmpl["action_window"]
            start = max(0, idx - int(win * 0.6))
            end = min(len(unit), idx + int(win * 0.4))
            snippet = unit[start:end].strip()

            # 添加景别
            shot_type = SAFE_SHOT_TYPES[i % len(SAFE_SHOT_TYPES)]
            shot_line = f"▲({shot_type}) {snippet}"
            if is_safe_action(shot_line):
                shots.append(shot_line)
            else:
                # 不安全，改用安全替代
                shots.append(f"▲({shot_type}) {snippet[:40]}——静止画面")
        else:
            # 没有安全动词，用通用描述
            snippet = unit[:35]
            shot_line = f"▲{snippet}"
            if is_safe_action(shot_line):
                shots.append(shot_line)

    # 补足空镜（文本用调性感知的）
    while empty_placed < empty_shots_needed and len(shots) < target_shots:
        shots.append(f"▲{_empty_texts[empty_placed % len(_empty_texts)]}")
        empty_placed += 1

    # 补足不足的镜头数
    while len(shots) < target_shots:
        shots.append(f"▲{SAFE_SHOT_TYPES[len(shots) % len(SAFE_SHOT_TYPES)]} 角色站在原地，目光看着前方——静止画面")

    # 只取target_shots镜
    shots = shots[:target_shots]

    lines.extend(shots)
    lines.append("")

    return "\n".join(lines)


def parse_episode_three_acts(plan_text: str, ep_num: int) -> dict:
    """从 episode_plan.md 提取当前集的"三幕详细分镜"段作为分镜骨架。

    返回 dict {"前段": "建立+对抗", "末段": "钩子结尾"}
    - 前段：包含 "建立" 和 "对抗" 两幕文本（适合分配给前 N-1 个 scene）
    - 末段：包含 "钩子结尾" 幕文本（适合分配给最后 1 个 scene）

    build_scene_block 会按行拆句作为分镜骨架。

    Args:
        plan_text: gen_episode_plan.py 输出的 episode_plan.md 全文
        ep_num: 集号（1-5）

    Returns:
        {"前段": str, "末段": str}，未找到则返回空 dict。
    """
    if not plan_text:
        return {"前段": "", "末段": ""}
    # 匹配 "## 第 N 集：xxx" 到下一个 "## 第 M 集" 之间的内容
    pattern = rf"## 第\s*{ep_num}\s*集[：:][^\n]*\n(.*?)(?=\n## 第\s*\d+\s*集[：:]|\Z)"
    m = re.search(pattern, plan_text, re.DOTALL)
    if not m:
        return {"前段": "", "末段": ""}
    section = m.group(1)
    # 提取 "**三幕**：" 后的内容（到下一个 "**xxx**：" 小节或段落结束）
    m2 = re.search(
        r"\*\*三幕\*\*[：:](.*?)(?=\n\*\*[^*]+：\*\*|\Z)",
        section,
        re.DOTALL,
    )
    if not m2:
        return {"前段": "", "末段": ""}
    full_text = m2.group(1).strip()

    # 按 "- 钩子结尾" 切分前段和末段
    # 末段只取"钩子结尾"幕那一行（不含"爽点/钩子"等段落元信息）
    m3 = re.search(r"-\s*钩子结尾", full_text)
    if m3:
        end_idx = m3.start()
        end_text = full_text[end_idx:].rstrip()
        # 切掉"钩子结尾"行后的"- **" 列表项（爽点/钩子）
        next_section = re.search(r"\n\s*-\s*\*\*", end_text)
        if next_section:
            end_text = end_text[:next_section.start()].rstrip()
        front = full_text[:end_idx].rstrip()
        # v4.0.9 治标：三幕段每行是"0-5s...5-10s...10-30s..."多时间轴连写，
        # build_scene_block 只按 [。！？…；] 拆句不切逗号，会把整段当一句
        # 按时间锚（\d+-\d+s）前面插换行，让 build_scene_block 拆行时自然切开
        front = re.sub(r"(\d+-\d+s)", r"\n\1", front)
        end_text = re.sub(r"(\d+-\d+s)", r"\n\1", end_text)
        return {"前段": front, "末段": end_text}
    return {"前段": re.sub(r"(\d+-\d+s)", r"\n\1", full_text), "末段": ""}


def build_episode(
    ep_num: int,
    project_root: str,
    output_dir: str | None = None,
) -> str:
    """生成第EP集的剧本粗稿"""
    # 读取设计
    design_path = Path(project_root) / "designs" / f"ep{ep_num:02d}_design.json"
    if not design_path.exists():
        print(f"❌ 设计文件不存在: {design_path}")
        sys.exit(1)

    design = load_json(str(design_path))

    # 读取源小说（v4.0.9 治本：原文存档统一命名 source_novel.md，与 source.md 形成「提取的源/源小说」规范）
    novel_path = Path(project_root) / "source" / "source_novel.md"
    if novel_path.exists():
        chapters = load_novel_chunks(str(novel_path))
    else:
        chapters = []

    # 角色映射（从设计文件的 description 和 required_scenes 推断角色）
    title = design.get("title", f"第{ep_num}集")
    required_scenes = design.get("required_scenes", [])
    core_conflict = design.get("core_conflict", "")
    description = design.get("description", "")

    # 从episode_plan获取角色出场规划
    plan_path = Path(project_root) / "source" / "episode_plan.md"
    plan_text = ""
    if plan_path.exists():
        plan_text = plan_path.read_text("utf-8")

    # v4.0.9 治本：提取"三幕详细分镜"作为高密度分镜输入（优先于小说摘抄）
    # 返回 dict {"前段": "建立+对抗", "末段": "钩子结尾"}，按 scene 分配
    three_acts = parse_episode_three_acts(plan_text, ep_num)

    # 从 project_spec.json 读取 chapter_per_episode
    chapter_ratio = 1.5  # 默认

    spec_path = Path(project_root) / "ctl" / "project_spec.json"
    if spec_path.exists():
        try:
            spec = json.load(open(spec_path, encoding="utf-8"))
            if spec.get("episode", {}).get("chapter_per_episode"):
                chapter_ratio = float(spec["episode"]["chapter_per_episode"])
        except Exception:
            pass

    # v4.0.11 治本：空镜文本改为从源小说实时抽取（不分调性、不绑题材）
    # 一次性建索引，全集复用；v4.0.11a 优化：shuffle 一次让 scene 间不按顺序复用
    novel_env_pool = build_novel_env_shot_index(str(novel_path) if chapters else "")
    if novel_env_pool:
        random.shuffle(novel_env_pool)

    # 角色映射——从 project_spec.json 动态加载
    female_names, male_names = load_project_characters(project_root)
    all_named_chars = female_names + male_names
    heroine = female_names[0] if female_names else '女主角'

    # 从 design 的 required_scenes / core_conflict / end_hook 文本中提取出现的角色名
    # + 女主角必定在场
    def _chars_in_text(text: str) -> list[str]:
        """从文本中匹配已知角色名"""
        found = []
        for name in all_named_chars:
            if name in text:
                found.append(name)
        return found

    # 全集角色：女主角 + 出现在冲突/钩子描述中的角色
    design_texts = [core_conflict, description] + required_scenes
    if design.get("end_hook"):
        design_texts.append(design["end_hook"])
    design_text_all = " ".join(design_texts)
    scene_chars = _chars_in_text(design_text_all)
    # 去重保序，女主角排第一
    all_chars = [heroine]
    for c in scene_chars:
        if c != heroine and c not in all_chars:
            all_chars.append(c)
    # 兜底：至少2个角色（女主角+第一个配角）
    if len(all_chars) < 2 and len(all_named_chars) > 1:
        for c in all_named_chars:
            if c != heroine and c not in all_chars:
                all_chars.append(c)
                break

    # per-scene character suggestions（逐场景角色分配，基于 required_scenes 文本匹配）
    scene_char_map = {}
    num_scenes = len(required_scenes)

    for i, scene_name in enumerate(required_scenes):
        scene_found = _chars_in_text(scene_name)
        if scene_found:
            # 保证女主角在场
            if heroine not in scene_found:
                scene_found = [heroine] + scene_found
            scene_char_map[i] = scene_found[:3]  # 最多3角色/场景
        else:
            # 无明确角色名 → 女主角 + 全集配角
            scene_char_map[i] = all_chars[:min(2, len(all_chars))]

    # 最后一场加全集角色（通常是高潮场景）
    if num_scenes > 1:
        last_idx = num_scenes - 1
        for c in all_chars:
            if c not in scene_char_map[last_idx]:
                scene_char_map[last_idx].append(c)
        scene_char_map[last_idx] = scene_char_map[last_idx][:3]

    # 镜头分配：由主技法决定密度
    mid_technique = design.get("mid_act_technique", "情绪段落化")
    rhythm_density = design.get("rhythm_density", "中等")

    # 主技法 → 镜头密度的默认映射
    TECHNIQUE_DENSITY = {
        "情绪段落化": 25,   # 偏中
        "能力展示": 30,     # 偏密
        "场景递进": 26,     # 偏中
        "反转堆叠": 28,     # 偏密
        "混合": 27,          # 偏中（按主技法）+辅助技法加权
    }
    # 节奏密度覆盖（如设计文件里写了高/低）
    if rhythm_density == "高":
        base_shots = 30
    elif rhythm_density == "低":
        base_shots = 22
    else:
        base_shots = TECHNIQUE_DENSITY.get(mid_technique, 25)

    # 开场集少一些
    if ep_num == 1:
        target_shots = min(base_shots, 28)
    else:
        target_shots = max(20, base_shots)

    shots_per_scene = [max(5, target_shots // num_scenes)] * num_scenes
    # 将余数分配给第一个场景
    remainder = target_shots - sum(shots_per_scene)
    shots_per_scene[0] += remainder

    # ── 开始构建 ──
    # v4.0.11a 治本：按 scene 切片池子（不再每 scene 都从头取）
    pool_offset = 0

    has_paywall = design.get("has_paywall", False)
    output = []
    output.append(f"# 第{ep_num:02d}集：{title}")
    output.append("")
    output.append(f"> 核心冲突: {core_conflict}")
    output.append(f"> 设计说明: {description}")
    if has_paywall:
        output.append(f"> 付费集: true")
    output.append("")

    for i, scene_name in enumerate(required_scenes):
        # 查找相关小说内容——仅用场景名+冲突（不混入其他场景名）
        # 不同场景按场景名精确匹配
        keywords = [scene_name] + [core_conflict] + [all_chars[-1] if all_chars else ""]
        ref_text = ""
        # v4.0.9 治本：优先用 episode_plan.md 的"三幕详细分镜"作为分镜骨架
        # 三幕段是分镜级描述（时间轴+人物+动作+beat 标签），比小说摘抄质量高
        # 按 scene 分配：前 N-1 个 scene 用"建立+对抗"段，最后 1 个 scene 用"钩子结尾"段
        if three_acts.get("前段") or three_acts.get("末段"):
            if i < len(required_scenes) - 1:
                ref_text = three_acts.get("前段", "")
            else:
                # 最后 1 个 scene 优先用末段，没有末段则用前段
                ref_text = three_acts.get("末段", "") or three_acts.get("前段", "")
        elif chapters:
            ref_text = find_relevant_paragraphs(
                chapters, ep_num, keywords, max_chars=2000,
                scene_idx=i, num_scenes=len(required_scenes),
                female_names=female_names, male_names=male_names,
                chapter_ratio=chapter_ratio,
            )

        # v4.0.11a 治本：按 scene 切片池子，保证 scene 间不复用候选
        target = shots_per_scene[i]
        if novel_env_pool and target > 0:
            scene_pool = novel_env_pool[pool_offset:pool_offset + target]
            if not scene_pool:
                # 池子用完，从头再来（保证不空）
                scene_pool = novel_env_pool[:target]
            pool_offset += target
        else:
            scene_pool = novel_env_pool

        block = build_scene_block(
            scene_num=i + 1,
            title=scene_name,
            characters=scene_char_map.get(i, all_chars[:2]),
            reference_text=ref_text or f"(场景{i+1}: {scene_name}——填写具体内容)",
            target_shots=shots_per_scene[i],
            is_opening=(ep_num == 1 and i == 0),
            technique=mid_technique,
            characters_all=all_chars,
            env_shot_pool=scene_pool,
        )
        output.append(block)

    # 额外台词行：从参考文本提取对话
    dialogue_used = False
    for i, scene_name in enumerate(required_scenes):
        keywords = [scene_name, title, core_conflict]
        if chapters:
            for ch in chapters:
                ch_text = "\n".join(ch["lines"])
                dialogues = extract_dialogue(ch_text)
                if dialogues and not dialogue_used and i == len(required_scenes) - 1:
                    # 在最后一场景插入1-2句关键对话
                    for d_idx, d in enumerate(dialogues[:2]):
                        # 用该场景对应的角色（第二个角色）作为说话者
                        scene_chars_for_dialogue = scene_char_map.get(i, all_chars)
                        speaker = scene_chars_for_dialogue[min(1, len(scene_chars_for_dialogue)-1)] if len(scene_chars_for_dialogue) > 1 else heroine
                        # 语气词按技法推断，不硬编码
                        tone = _dialogue_tone_for_technique(mid_technique)
                        output.append(f"{speaker}（{tone}）")
                        output.append(d)
                    dialogue_used = True
                    break

    # 最后一行——编辑器换行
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
        print(f"📁 项目根目录: {project_root}")

    if not output_dir:
        output_dir = str(Path(project_root) / "episodes")

    script = build_episode(ep_num, project_root, output_dir)

    out_path = Path(output_dir) / f"第{ep_num:02d}集.md"
    out_path.write_text(script, encoding="utf-8")
    print(f"✅ 粗稿已生成: {out_path}")
    print(f"   共 {script.count('▲')} 镜 | {len(re.findall(r'### 场景\d+', script))} 场景")
