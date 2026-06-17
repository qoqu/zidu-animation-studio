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


# 主技法 → 镜头模板的路由（5 种技法 + 默认）
TECHNIQUE_TEMPLATES = {
    "情绪段落化": {
        "empty_texts": [
            "(空镜) 走廊尽头的窗户透进一轮冷白的月，光在地板上只画了一条细线——静止画面",
            "(空镜) 桌上未动过的杯子，杯壁外侧结了一圈冷凝水珠——静止画面",
            "(空镜) 走廊转角的灯管上一只飞蛾停了一夜，翅膀透亮——静止画面",
            "(空镜) 桌面上一张纸被风扇吹起后落回原位，页角折了一个小角——静止画面",
            "(空镜) 电梯间的金属按钮发暗，指示灯逐层亮起又熄灭——静止画面",
        ],
        "action_window": 18,        # 动作片段前后窗口偏小（抓细节）
        "empty_ratio": 0.25,        # 空镜偏多
    },
    "能力展示": {
        "empty_texts": [
            "(空镜) 战报面板浮现在空气中央，等级变化金边闪烁后归位——静止画面",
            "(空镜) 资源面板的数值从个位数跳到六位数，光粒倒卷入面板——静止画面",
            "(空镜) 技能图标依次亮起，主技能光环一动，后面的技能逐个展开——静止画面",
            "(空镜) 物品清单从背包里展开，又一格格填满——静止画面",
            "(空镜) 称号列表翻滚，最后一行定格——静止画面",
        ],
        "action_window": 30,        # 动作窗口偏大（允许技能/特效描述）
        "empty_ratio": 0.15,        # 空镜偏少
    },
    "场景递进": {
        "empty_texts": [
            "(空镜) 府外石阶从下往上拍，仰视镜头里门框逐渐升高——静止画面",
            "(空镜) 走廊尽头的门一下下打开，每一扇后都是另一个房间——静止画面",
            "(空镜) 楼梯护手从低处拍向高处，层数数字在拍上指示——静止画面",
            "(空镜) 电梯楼层数字一个一个跳，金属门缝里的光变亮——静止画面",
            "(空镜) 从窗口望出去，远处一栋大楼的顶层亮灯了——静止画面",
        ],
        "action_window": 25,
        "empty_ratio": 0.20,
    },
    "反转堆叠": {
        "empty_texts": [
            "(空镜) 一封拆过的信被压在桌下，牌面在阴影中看不清字——静止画面",
            "(空镜) 同一个走廊被拍第二次，灯坏了，门槛上多了一双鞋——静止画面",
            "(空镜) 某个不起眼的小物件被拍了个特写，背景模糊化——静止画面",
            "(空镜) 屏幕上的文件被定格在某一页，页脚被手指一捏折角——静止画面",
            "(空镜) 同一扇门被拍第二次，门上的手纹在右下方——静止画面",
        ],
        "action_window": 20,
        "empty_ratio": 0.30,        # 空镜最多（留白多）
    },
    "混合": {
        "empty_texts": [
            "(空镜) 走廊尽头的窗户透进一轮冷白的月，光在地板上只画了一条细线——静止画面",
            "(空镜) 桌上未动过的杯子，杯壁外侧结了一圈冷凝水珠——静止画面",
            "(空镜) 一封拆过的信被压在桌下，牌面在阴影中看不清字——静止画面",
            "(空镜) 桌面上一张纸被风扇吹起后落回原位，页角折了一个小角——静止画面",
            "(空镜) 电梯间的金属按钮发暗，指示灯逐层亮起又熄灭——静止画面",
        ],
        "action_window": 22,        # 中等窗口（兼顾不同技法）
        "empty_ratio": 0.20,        # 取常见技法的中值
    },
}

# 默认模板（未识别主技法时）
DEFAULT_TEMPLATE = {
    "empty_texts": [
        "(空镜) 窗外天色渐亮，城市轮廓在薄雾中浮现——静止画面",
        "(空镜) 会议室长桌表面倒映着天花板的灯光——静止画面",
        "(空镜) 电梯门缓缓合上，楼层指示灯逐级跳动——静止画面",
        "(空镜) 走廊尽头空无一人，日光灯管嗡嗡作响——静止画面",
        "(空镜) 办公桌上翻开的文件页角被风轻轻掀起——静止画面",
    ],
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
    tone_empty_texts: list[str] | None = None,
) -> str:
    """生成一个场景块（Markdown格式）。

    - `technique` 决定空镜比例（empty_ratio）和动作窗口（action_window）。
    - `tone_empty_texts` 决定空镜的文本内容（从 spec.json 的 narrative_tone 读取）。
      未提供时回退到 TECHNIQUE_TEMPLATES 自带的空镜文本。
    """
    tmpl = TECHNIQUE_TEMPLATES.get(technique, DEFAULT_TEMPLATE)
    # 调性空镜优先，技法空镜回退
    _empty_texts = tone_empty_texts if tone_empty_texts else tmpl["empty_texts"]
    lines = []
    lines.append(f"### 场景{scene_num}：{title}")
    lines.append(f"| 人物: {', '.join(characters)}")
    lines.append(f"| 主技法: {technique}")  # 记录在剧本头部，方便后续审查
    lines.append("")

    # 从参考文本生成镜头
    ref_lines = [l.strip() for l in reference_text.split("\n") if l.strip() and len(l.strip()) > 8]

    # 按句拆成动作单位
    shot_units = []
    for rl in ref_lines:
        # 去掉对话
        rl_clean = re.sub(r'"([^"]*)"', "", rl)
        rl_clean = re.sub(r'[\u201c\u201d][^\u201c\u201d]*[\u201c\u201d]', "", rl_clean)
        # 拆句
        parts = re.split(r'[。！？…；]', rl_clean)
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
            # 找到一个安全动词，以此为锚点
            anchor = verba_found[0]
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

    # 读取源小说
    novel_path = Path(project_root) / "source" / "source_novel.txt"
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

    # 从 project_spec.json 读取 chapter_per_episode + narrative_tone
    chapter_ratio = 1.5  # 默认
    tone_color = None    # 调性颜色（冷调/暖调/暗色/灰调/明快）
    spec_path = Path(project_root) / "ctl" / "project_spec.json"
    if spec_path.exists():
        try:
            spec = json.load(open(spec_path, encoding="utf-8"))
            if spec.get("episode", {}).get("chapter_per_episode"):
                chapter_ratio = float(spec["episode"]["chapter_per_episode"])
            tone = spec.get("genre", {}).get("narrative_tone", {})
            if tone and tone.get("color"):
                tone_color = tone["color"]
        except Exception:
            pass

    # 加载调性空镜文本（tone → concrete_shots）
    tone_empty_texts = None
    if tone_color:
        skill_root = Path(__file__).resolve().parent.parent  # scripts/.. → skill dir
        tone_templates_path = skill_root / "rules" / "tone_shot_templates.json"
        if tone_templates_path.exists():
            try:
                tone_db = json.load(open(tone_templates_path, encoding="utf-8"))
                tone_entry = tone_db.get(tone_color, tone_db.get("_fallback", {}))
                if tone_entry.get("concrete_shots"):
                    tone_empty_texts = tone_entry["concrete_shots"]
            except Exception:
                pass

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
        if chapters:
            ref_text = find_relevant_paragraphs(
                chapters, ep_num, keywords, max_chars=2000,
                scene_idx=i, num_scenes=len(required_scenes),
                female_names=female_names, male_names=male_names,
                chapter_ratio=chapter_ratio,
            )

        block = build_scene_block(
            scene_num=i + 1,
            title=scene_name,
            characters=scene_char_map.get(i, all_chars[:2]),
            reference_text=ref_text or f"(场景{i+1}: {scene_name}——填写具体内容)",
            target_shots=shots_per_scene[i],
            is_opening=(ep_num == 1 and i == 0),
            technique=mid_technique,
            characters_all=all_chars,
            tone_empty_texts=tone_empty_texts,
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
