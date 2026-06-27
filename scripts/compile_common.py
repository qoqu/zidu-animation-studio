"""
compile_common.py — 编译层共享工具库

为 compile_asset_manifest / compile_character_prompts / compile_scene_prompts /
compile_storyboard / compile_shot_prompts 提供共享的：
  - 剧本解析（从 source.md 提取结构化数据）
  - 景别推断（决策 1：关键词 + 字数兜底 + override）
  - 情绪曲线（决策 2：峰值识别）
  - 6 格分镜切分（决策 2：B 浮动 + 情绪权重）
  - 资产 ID 生成器
  - 文件路径生成
  - Prompt 模板加载与填充

所有 compile_* 脚本都从本模块导入，不直接重复实现。
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import re
import sys
from pathlib import Path
from typing import Any

# 允许 scripts/ 同级目录互相 import
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json, rel_display, utc_now, ROOT  # noqa: E402


# ════════════════════════════════════════════════════════════════
# 剧本解析：从 source.md 提取结构化数据
# ════════════════════════════════════════════════════════════════

# 段落标题标准化（用户写什么我们都接受）
SECTION_ALIASES = {
    "一句话故事": "one_line",
    "简介": "one_line",
    "故事": "one_line",
    "主要角色": "characters",
    "角色": "characters",
    "人物": "characters",
    "主要场景": "scenes",
    "场景": "scenes",
    "关键道具": "props",
    "道具": "props",
    "剧情段落": "plot",
    "剧情": "plot",
    "段落": "plot",
    "视觉风格": "style",
    "风格": "style",
}


def parse_source_md(path: Path) -> dict:
    """解析 source.md，返回结构化数据

    返回格式:
    {
      'title': str,
      'one_line': str,
      'characters': [{'asset_id', 'number', 'name', 'description'}],
      'scenes': [{'asset_id', 'number', 'name', 'description'}],
      'props': [{'asset_id', 'number', 'name', 'description'}],
      'plot': [str, ...],
      'style': str,
    }
    """
    text = path.read_text(encoding="utf-8")
    return parse_source_text(text)


def parse_source_text(text: str) -> dict:
    """从 source.md 文本解析（不读文件，方便单测）"""
    result: dict[str, Any] = {
        "title": "",
        "one_line": "",
        "characters": [],
        "scenes": [],
        "props": [],
        "plot": [],
        "style": "",
    }

    # 标题：第一行 # xxx
    first_line = text.strip().split("\n", 1)[0]
    m = re.match(r"^#\s+(.+?)\s*$", first_line)
    if m:
        result["title"] = m.group(1).strip()

    # 按 ## xxx 切分段落
    sections = re.split(r"\n##\s+", text)
    for section in sections[1:]:  # 跳过第一个（title 之前的部分）
        lines = section.strip().split("\n")
        if not lines:
            continue
        head = lines[0].strip()
        body = "\n".join(lines[1:]).strip()

        key = SECTION_ALIASES.get(head)
        if key is None:
            continue  # 未知段落，忽略

        if key == "one_line":
            result["one_line"] = body
        elif key == "characters":
            result["characters"] = _parse_id_name_list(body, prefix="C")
        elif key == "scenes":
            result["scenes"] = _parse_id_name_list(body, prefix="S")
        elif key == "props":
            result["props"] = _parse_id_name_list(body, prefix="P")
        elif key == "plot":
            result["plot"] = _parse_plot(body)
        elif key == "style":
            result["style"] = body

    return result


def _parse_id_name_list(body: str, prefix: str) -> list[dict]:
    """解析 `- C01 林岚：22岁，...` 这种列表

    支持两种格式（同一文件可混用）：

    格式 A（单行，老格式）：
      - C01 林岚：22岁，...
      - C01 林岚 - 22岁，...
      * C01 林岚：22岁，...

    格式 B（多行结构化）：
      - C02 周叔
        年龄: 60-70 岁
        职业: 快递站夜班管理员
        服装: 深灰旧工装外套、白背心
        配饰: 老花镜
        性格: 慢热、沉稳、惜字如金
        视觉锚点: 满头白发、深刻法令纹

    格式 B 解析后 item 含 "structured" 字段（dict），
    "description" 字段是所有结构化字段的拼合（兼容用）。
    """
    items: list[dict] = []
    current: dict | None = None

    pattern_inline = re.compile(rf"^[-*]\s+({prefix}\d+)\s+([^：:\-]+)\s*[:：\-]\s*(.*)$")
    pattern_name_only = re.compile(rf"^[-*]\s+({prefix}\d+)\s+([^：:\-]+?)\s*$")
    pattern_field = re.compile(r"^\s+(\S+)\s*[:：]\s*(.+?)\s*$")

    for line in body.split("\n"):
        stripped = line.rstrip()
        if not stripped:
            continue

        # 格式 A：单行完整
        m = pattern_inline.match(stripped)
        if m:
            if current is not None:
                items.append(current)
            num_m = re.match(rf"^{prefix}(\d+)$", m.group(1))
            description = m.group(3).strip()
            current = {
                "asset_id": m.group(1),
                "number": int(num_m.group(1)) if num_m else 0,
                "name": m.group(2).strip(),
                "description": description,
                "structured": {},
            }
            # 格式 A 的 description 是单行拼合串。拆为多字段，存入 structured。
            # 拆为「年龄/身份」「性格」「服装」「视觉锚点」四个
            if prefix == "C":
                from compile_common import extract_character_dimensions
                current["structured"] = extract_character_dimensions(description)
            elif prefix == "S":
                from compile_common import extract_scene_dimensions
                current["structured"] = extract_scene_dimensions(description)
            continue

        # 格式 B 起点：单行只有名字
        m = pattern_name_only.match(stripped)
        if m:
            if current is not None:
                items.append(current)
            num_m = re.match(rf"^{prefix}(\d+)$", m.group(1))
            current = {
                "asset_id": m.group(1),
                "number": int(num_m.group(1)) if num_m else 0,
                "name": m.group(2).strip(),
                "description": "",
                "structured": {},
            }
            continue

        # 格式 B 续行：缩进字段
        m = pattern_field.match(stripped)
        if m and current is not None:
            field_name = m.group(1).strip()
            field_value = m.group(2).strip()
            current["structured"][field_name] = field_value
            if current["description"]:
                current["description"] += f"；{field_name}：{field_value}"
            else:
                current["description"] = f"{field_name}：{field_value}"
            continue

        # 其他：忽略

    if current is not None:
        items.append(current)

    return items


def _parse_plot(body: str) -> list[str]:
    """解析 `1. xxx\\n2. xxx` 这种编号列表

    也支持：`- xxx`、`* xxx`、纯文本行
    """
    items: list[str] = []
    for line in body.split("\n"):
        line = line.strip()
        if not line:
            continue
        # 优先匹配编号
        m = re.match(r"^\d+[\.\)]\s*(.+)$", line)
        if m:
            items.append(m.group(1).strip())
            continue
        # - 或 * 开头
        m = re.match(r"^[-*]\s*(.+)$", line)
        if m:
            items.append(m.group(1).strip())
            continue
    return items


# ════════════════════════════════════════════════════════════════
# 维度抽取（选项 A：从单段 description 抽取 4-5 个维度，填入 prompt 模板不同字段）
# ════════════════════════════════════════════════════════════════

def extract_character_dimensions(description: str) -> dict:
    """从单段角色 description 抽取 4 个维度（兑底用，老格式 source 走这条路径）

    输入: "55 岁，快递站夜班管理员，灰色工装，戴老花镜，说话慢。"
    输出: {
        "age": "55 岁",
        "role": "快递站夜班管理员",
        "clothing": "灰色工装；老花镜",
        "personality": "说话慢",
        "visual_anchor": "55 岁，快递站夜班管理员，灰色工装，戴老花镜，说话慢。",
    }
    """
    if not description:
        return {
            "age": "", "role": "", "clothing": "",
            "personality": "", "visual_anchor": "",
        }

    result: dict[str, str] = {
        "age": "",
        "role": "",
        "clothing": "",
        "personality": "",
        "visual_anchor": description,
    }

    # age: X 岁 / X岁 / 少年/青年/中年/老年/儿童
    m = re.search(r"(\d+\s*岁|少年|青年|中年|老年|儿童)", description)
    if m:
        result["age"] = m.group(0)

    # 拆分为 parts（逗号/分号/句号）
    parts = [p.strip() for p in re.split(r"[，,；;。]", description) if p.strip()]

    # role: age 后的下一个 part
    age_idx = -1
    for i, p in enumerate(parts):
        if result["age"] and result["age"] in p:
            age_idx = i
            break
    if age_idx >= 0 and age_idx + 1 < len(parts):
        result["role"] = parts[age_idx + 1]
    elif parts and not result["age"]:
        result["role"] = parts[0]

    # clothing: 包含服装/配饰关键词的 parts
    clothing_kw = r"色|衣|服|裤|鞋|帽|包|链|带|绳|镜|外套|背心|裙|衫|袄|袍|丝巾|围巾|头巾|手套"
    clothing_items: list[str] = []
    for p in parts:
        if re.search(clothing_kw, p) and p != result["age"] and p != result["role"]:
            clothing_items.append(p)
    if clothing_items:
        result["clothing"] = "；".join(clothing_items)

    # personality: 包含情绪/性格关键词的 parts
    personality_kw = (
        r"但|执拗|谨慎|慢|急|冷|热|稳|躁|沉|寡|善|恶|软|硬|"
        r"野|温|悍|弱|强|敏|木|讷|爽|阴|郁|乐|愁|怯|勇|"
        r"悲|喜|怒|哀|悍|说话|眼神|表情|语速|心软|心硬|天真|沉默|安静|话少|多话|唠叨"
    )
    personality_items: list[str] = []
    for p in parts:
        if (
            re.search(personality_kw, p)
            and p not in clothing_items
            and p != result["age"]
            and p != result["role"]
        ):
            personality_items.append(p)
    if personality_items:
        result["personality"] = "；".join(personality_items)

    # visual_anchor: 剩余未被识别的 parts（发型、体型、肤色等）
    remaining = [
        p for p in parts
        if p != result["age"]
        and p != result["role"]
        and p not in clothing_items
        and p not in personality_items
    ]
    if remaining:
        result["visual_anchor"] = "，".join(remaining)

    return result


def extract_scene_dimensions(description: str) -> dict:
    """从单段场景 description 抽取 4 个维度（兑底用，老格式 source 走这条路径）

    输入: "窄门面、蓝白货架、潮湿地面、冷白灯"
    输出: {
        "building": "窄门面",
        "objects": "蓝白货架",
        "lighting": "冷白灯",
        "atmosphere": "潮湿地面",
        "visual_anchor": "窄门面、蓝白货架、潮湿地面、冷白灯",
    }

    支持中文键（格式 B）："建筑" / "内部元素" / "灯光" / "氛围" / "视觉锚点"
    键名优先匹配中文，匹配不到再走英文键名或兑底。
    """
    if not description:
        return {
            "building": "", "objects": "", "lighting": "",
            "atmosphere": "", "visual_anchor": "",
        }

    # 中文键名映射
    cn_to_en = {
        "建筑": "building",
        "内部元素": "objects",
        "灯光": "lighting",
        "氛围": "atmosphere",
        "视觉锚点": "visual_anchor",
    }

    result: dict[str, str] = {
        "building": "",
        "objects": "",
        "lighting": "",
        "atmosphere": "",
        "visual_anchor": description,
    }

    # 检查 description 是否是结构化中文键格式（"建筑: xxx\n灯光: yyy"）
    cn_pattern = re.compile(r"^\s*(建筑|内部元素|灯光|氛围|视觉锚点)\s*[:：]\s*(.+?)\s*$")
    cn_fields = {}
    for line in description.split("\n"):
        m = cn_pattern.match(line)
        if m:
            cn_fields[m.group(1)] = m.group(2).strip()

    if cn_fields:
        # 结构化中文格式
        for cn, val in cn_fields.items():
            en = cn_to_en.get(cn)
            if en:
                result[en] = val
        return result

    # 拆分为 parts（逗号/分号/顿号）
    parts = [p.strip() for p in re.split(r"[，,；;、]", description) if p.strip()]

    # building: 包含建筑/门面/室/内/外
    building_kw = r"门|墙|窗|建筑|屋|房|店|站|室|内|外|街|路|广场|厅|顶|面|壁"
    for p in parts:
        if re.search(building_kw, p):
            result["building"] = p
            break

    # objects: 包含货架/包裹/桌/椅/柜/架/包/盒/牌/帘/雨棚/箱/地
    object_kw = r"货架|包裹|桌|椅|柜|架|包|盒|牌|帘|雨棚|箱|地|台|架|门牌"
    obj_items = [p for p in parts if re.search(object_kw, p) and p != result["building"]]
    if obj_items:
        result["objects"] = "；".join(obj_items)

    # lighting: 包含灯/光/明/暗/霓虹
    lighting_kw = r"灯|光|明|暗|霓虹|照|亮"
    lighting_items = [p for p in parts if re.search(lighting_kw, p)]
    if lighting_items:
        result["lighting"] = "；".join(lighting_items)

    # atmosphere: 包含雨/夜/潮湿/雾/尘/冷/暖/热/阴/晴
    atm_kw = r"雨|夜|潮湿|雾|尘|冷|暖|热|阴|晴|风|雷|雪"
    atm_items = [p for p in parts if re.search(atm_kw, p)]
    if atm_items:
        result["atmosphere"] = "；".join(atm_items)

    return result


# ════════════════════════════════════════════════════════════════
# 景别推断（决策 1：关键词 + 字数兜底 + override）
# ════════════════════════════════════════════════════════════════

# 标准景别枚举
SHOT_SIZES = ("EWS", "WS", "MS", "MCU", "CU", "ECU")

# 关键词 → 景别（顺序重要：长的先匹配）
SHOT_SIZE_KEYWORDS: list[tuple[str, str]] = [
    (r"大远景|大全景|航拍|俯瞰|鸟瞰|上帝视角", "EWS"),
    (r"远景|广角|全景|远景人物|远景大全", "WS"),
    (r"中景|半身|腰部以上|胸像|半身像|膝上", "MS"),
    (r"近景|中近景|胸部以上|头像|肩部以上|肖像|肩像", "MCU"),
    (r"大特写|微距|局部|细节", "ECU"),
    (r"特写|表情|眼|手|面部|嘴|眉|瞳孔", "CU"),
]

# 字数兜底阈值（>= 长度 → 景别）
FALLBACK_LENGTH_THRESHOLDS: list[tuple[int, str]] = [
    (50, "WS"),
    (20, "MS"),
    (0, "CU"),
]

# 景别字符串归一化（用户写的各种变体都映射到标准值）
SHOT_SIZE_NORMALIZE: dict[str, str] = {
    "EWS": "EWS", "大远景": "EWS", "极远景": "EWS",
    "WS": "WS", "LS": "WS", "远景": "WS", "全景": "WS", "广角": "WS", "大全景": "WS",
    "MS": "MS", "中景": "MS", "半身": "MS", "半身像": "MS", "MIDS": "MS", "MID": "MS",
    "MCU": "MCU", "近景": "MCU", "中近景": "MCU", "MEDIUM": "MCU",
    "CU": "CU", "TC": "CU", "特写": "CU",
    "ECU": "ECU", "大特写": "ECU", "XCU": "ECU", "微距": "ECU",
}

# 群像镜最低角色数（≥ 此值时禁用 CU/ECU）
GROUP_SHOT_THRESHOLD = 3


def infer_shot_size(
    text: str,
    override: str | None = None,
) -> tuple[str, str]:
    """
    推断景别。
    返回 (景别, 来源)，来源 ∈ {'override', 'keyword', 'fallback', 'default'}

    优先级：override > keyword > fallback > default
    """
    if override:
        return _normalize_shot_size(override), "override"

    for pattern, size in SHOT_SIZE_KEYWORDS:
        if re.search(pattern, text):
            return size, "keyword"

    length = len(text.strip())
    for threshold, size in FALLBACK_LENGTH_THRESHOLDS:
        if length >= threshold:
            return size, "fallback"

    return "MS", "default"


def _normalize_shot_size(s: str) -> str:
    """归一化景别字符串到标准值。未知值返回 'MS' 并打印警告。"""
    s = s.strip()
    norm = SHOT_SIZE_NORMALIZE.get(s, SHOT_SIZE_NORMALIZE.get(s.upper(), ""))
    if norm:
        return norm
    # 中文不带冒号的情况
    return "MS"  # fallback


def enforce_group_shot_constraint(
    shot_size: str,
    source: str,
    character_count: int,
) -> tuple[str, bool]:
    """
    群像镜约束：≥3 角色时禁用 CU/ECU，降级为 MCU。
    返回 (调整后景别, 是否被强制调整)
    """
    if character_count >= GROUP_SHOT_THRESHOLD and shot_size in ("CU", "ECU"):
        return "MCU", True
    return shot_size, False


def has_group_shot(text: str, characters: list[str]) -> bool:
    """判断文本中是否提到 ≥3 个角色（粗略：按名字出现次数）"""
    hits = sum(1 for c in characters if c in text)
    return hits >= GROUP_SHOT_THRESHOLD


def parse_shot_size_override(text: str) -> tuple[str, str | None]:
    """
    从镜头文本中提取 `景别: XXX` override 语法。
    返回 (清理后文本, override值或None)

    支持：
      - 景别: 中景
      - 镜头: 中景
      - shot: MS
    """
    patterns = [
        r"(?:景别|镜头|shot)\s*[:：]\s*([A-Za-z一-龥]+)",
    ]
    override = None
    cleaned = text
    for p in patterns:
        m = re.search(p, text)
        if m:
            override = m.group(1)
            cleaned = re.sub(p, "", cleaned).strip()
            break
    return cleaned, override


# ════════════════════════════════════════════════════════════════
# 情绪曲线（决策 2：峰值识别）
# ════════════════════════════════════════════════════════════════

EMOTION_PEAK_KEYWORDS = [
    "天啊", "我的天", "不可能", "怎么会", "为什么", "凭什么",
    "惊", "震", "恐", "怒", "悲", "喜", "哭", "死", "杀", "血",
    "冲", "撞", "摔", "砸", "爆", "炸", "跳", "扑", "抓",
]

EMOTION_PEAK_WEIGHTS: dict[str, int] = {
    "!": 1, "！": 1, "?": 1, "？": 1,
    "??": 2, "?!": 2, "！！": 2, "？！": 2, "！？": 2,
}


def detect_emotion_peaks(shots: list[str]) -> set[int]:
    """
    识别情绪峰值镜头下标。
    返回 set of shot indices（0-indexed）。
    """
    peaks: set[int] = set()
    for i, shot in enumerate(shots):
        score = 0

        # 关键词加权
        for kw in EMOTION_PEAK_KEYWORDS:
            if kw in shot:
                score += 1

        # 标点密度
        for pat, weight in EMOTION_PEAK_WEIGHTS.items():
            score += shot.count(pat) * weight

        # 短促动作（▲开头、单句、含强动词）
        if re.match(r"^[▲→]", shot.strip()):
            score += 1

        # 短句（<15字）且有强情绪
        if len(shot.strip()) < 15 and score >= 1:
            score += 1

        if score >= 2:
            peaks.add(i)
    return peaks


# ════════════════════════════════════════════════════════════════
# 6 格分镜切分（决策 2：B 浮动 + 情绪权重）
# ════════════════════════════════════════════════════════════════

# 镜头数 → 基础格数
PANEL_COUNT_BY_SHOTS: list[tuple[int, int]] = [
    (8, 4),    # ≤ 8 镜 → 4 格
    (15, 6),   # 9-15 镜 → 6 格
    (float("inf"), 8),  # 16+ 镜 → 8 格
]

# 格数范围约束
MIN_PANELS = 4
MAX_PANELS = 8


def decide_panel_count(shot_count: int) -> int:
    """按镜头数决定基础格数（决策 2-B）"""
    for threshold, panels in PANEL_COUNT_BY_SHOTS:
        if shot_count <= threshold:
            return panels
    return 8  # 默认


def distribute_panels(
    shots: list[str],
    peaks: set[int] | None = None,
) -> list[list[int]]:
    """
    把 shots 分配到 4-8 格 panels。
    返回 panel → [shot indices] 的映射。

    规则：
      1. 情绪峰值镜头独立成格
      2. 其余 shots 尽量平均分到剩余格
      3. 总格数约束 4-8
    """
    n = len(shots)
    if n == 0:
        return []

    base = decide_panel_count(n)
    peaks = peaks or set()

    # 分离峰值镜和非峰值镜
    peak_shots = [i for i in range(n) if i in peaks]
    non_peak_shots = [i for i in range(n) if i not in peaks]

    panels: list[list[int]] = []

    # 1. 峰值镜头独立成格（按出现顺序）
    for ps in peak_shots:
        panels.append([ps])

    # 2. 计算剩余格数
    # 目标：总格数 = base，但 ≤ MAX_PANELS，且能容纳所有非峰值镜
    target_panels = base - len(panels)
    if non_peak_shots:
        # 至少要 1 格
        target_panels = max(1, min(target_panels, len(non_peak_shots)))
    else:
        target_panels = 0

    # 总格数约束
    total = len(panels) + target_panels
    if total > MAX_PANELS:
        # 优先压缩非峰值格
        overflow = total - MAX_PANELS
        target_panels = max(0, target_panels - overflow)

    # 3. 平均分非峰值镜
    if target_panels > 0 and non_peak_shots:
        chunk_size = max(1, len(non_peak_shots) // target_panels)
        for i in range(target_panels):
            start = i * chunk_size
            end = (i + 1) * chunk_size if i < target_panels - 1 else len(non_peak_shots)
            chunk = non_peak_shots[start:end]
            if chunk:
                panels.append(chunk)

    # 4. 范围约束：太少则拆，太多则合
    panels = _normalize_panel_count(panels, MIN_PANELS, MAX_PANELS, n)

    # 5. 排序（按 shot 索引自然顺序）
    for p in panels:
        p.sort()

    # 6. 按 panel 起始 shot 排序
    panels.sort(key=lambda p: p[0])

    return panels


def _normalize_panel_count(
    panels: list[list[int]],
    min_panels: int,
    max_panels: int,
    total_shots: int,
) -> list[list[int]]:
    """调整 panel 数量到 [min, max] 范围"""
    if not panels:
        return panels

    # 太少了：拆大格
    while len(panels) < min_panels:
        # 找最大的格拆
        biggest_idx = max(range(len(panels)), key=lambda i: len(panels[i]))
        if len(panels[biggest_idx]) < 2:
            break  # 都只有 1 镜了，拆不动
        biggest = panels[biggest_idx]
        mid = len(biggest) // 2
        panels[biggest_idx] = biggest[:mid]
        panels.insert(biggest_idx + 1, biggest[mid:])
        if len(panels) >= max_panels:
            break

    # 太多了：合并相邻小格
    while len(panels) > max_panels:
        # 找最短的两个相邻合并
        merged = False
        for i in range(len(panels) - 1):
            if len(panels[i]) + len(panels[i + 1]) <= 2:
                panels[i] = panels[i] + panels[i + 1]
                del panels[i + 1]
                merged = True
                break
        if not merged:
            # 强制合并最后两个
            panels[-2] = panels[-2] + panels[-1]
            del panels[-1]

    return panels


# ════════════════════════════════════════════════════════════════
# 资产 ID 生成器
# ════════════════════════════════════════════════════════════════

def make_char_id(n: int) -> str:
    return f"C{n:02d}"


def make_scene_id(n: int) -> str:
    return f"S{n:02d}"


def make_prop_id(n: int) -> str:
    return f"P{n:02d}"


def make_storyboard_id(n: int) -> str:
    return f"SB{n:02d}"


def make_shot_id(panel_num: int, shot_in_panel: int) -> str:
    """SH01_01 = 第1格第1镜"""
    return f"SH{panel_num:02d}_{shot_in_panel:02d}"


# ════════════════════════════════════════════════════════════════
# 文件路径生成（项目内标准路径）
# ════════════════════════════════════════════════════════════════

def character_prompt_path(project: Path, char_id: str) -> Path:
    return project / "prompts" / "formal_prompts" / f"{char_id}_identity_sheet.md"


def scene_prompt_path(project: Path, scene_id: str) -> Path:
    return project / "prompts" / "formal_prompts" / f"{scene_id}_key_visual.md"


def storyboard_prompt_path(project: Path, storyboard_id: str) -> Path:
    return project / "prompts" / "formal_prompts" / f"{storyboard_id}_6panel.md"


def shot_prompt_path(project: Path, shot_id: str) -> Path:
    return project / "prompts" / "formal_prompts" / f"{shot_id}_visual.md"


# ════════════════════════════════════════════════════════════════
# Prompt 模板加载与填充
# ════════════════════════════════════════════════════════════════

def load_prompt_template(template_name: str) -> str:
    """从项目根目录的 prompts/ 加载 .md 模板，提取 ```text ... ``` 代码块

    未找到代码块时返回整个文件内容。
    """
    path = ROOT / "prompts" / template_name
    if not path.exists():
        raise SystemExit(f"Prompt 模板不存在：{path}")
    text = path.read_text(encoding="utf-8")
    m = re.search(r"```text\s*\n(.+?)```", text, re.DOTALL)
    if m:
        return m.group(1).strip()
    return text


def fill_template(template: str, **kwargs: Any) -> str:
    """用 kwargs 替换 {key} 占位符。检查未填充的占位符并报错。"""
    result = template
    for k, v in kwargs.items():
        placeholder = "{" + k + "}"
        result = result.replace(placeholder, str(v))
    unfilled = set(re.findall(r"\{(\w+)\}", result))
    if unfilled:
        raise SystemExit(f"模板有未填充占位符：{unfilled}")
    return result


# ════════════════════════════════════════════════════════════════
# 工具函数
# ════════════════════════════════════════════════════════════════

def extract_character_names(source: dict) -> list[str]:
    """从 source 解析结果提取所有角色名（中文）"""
    return [c["name"] for c in source.get("characters", [])]


def extract_scene_names(source: dict) -> list[str]:
    """从 source 解析结果提取所有场景名"""
    return [s["name"] for s in source.get("scenes", [])]


def find_first_match(text: str, names: list[str]) -> str | None:
    """从 text 中找第一个出现的 name，返回 name 或 None"""
    for n in names:
        if n in text:
            return n
    return None


def find_all_matches(text: str, names: list[str]) -> list[str]:
    """从 text 中找所有出现的 name，按出现顺序"""
    hits = []
    for n in names:
        if n in text:
            hits.append(n)
    return hits


def get_character_brief(char_id: str, project: Path, manifest: dict, studio_root: Path | None = None) -> str:
    """
    从 character 资产最新 approved 的 identity_sheet.md 提取简短外观描述。
    返回格式示例：'25岁快递员，黄色雨衣短黄，快递员工牌'
    最多 3 个字段（年龄/身份、穿着、视觉锚点），每字段限 12 字
    project: 项目目录（如 examples/demo_ep01），fallback 用
    studio_root: studio 根目录（如 D:/.../zidu-animation-studio），manifest.file 是相对这个的
    """
    asset = next(
        (a for a in manifest.get("assets", [])
         if a["asset_id"] == char_id and a["type"] == "character"),
        None,
    )
    if not asset:
        return ""
    # 找最新 prompt type 的 version
    prompt_version = None
    for v in reversed(asset.get("versions", [])):
        if v.get("type") == "prompt":
            prompt_version = v
            break
    if not prompt_version:
        return ""
    # file 字段是相对 studio 根的（如 "examples\demo_ep01\..."），
    # 但有时也可能是相对 project 的。优先按 studio_root 找。
    md_path = None
    if studio_root is not None:
        candidate = studio_root / prompt_version["file"]
        if candidate.exists():
            md_path = candidate
    if md_path is None:
        candidate = project / prompt_version["file"]
        if candidate.exists():
            md_path = candidate
    if md_path is None:
        return ""
    text = md_path.read_text(encoding="utf-8")
    # 提取身份信息段下的关键字段
    brief_parts = []
    for key, max_len in [("年龄/身份", 12), ("穿着", 12), ("视觉锚点", 16)]:
        m = re.search(rf"-\s*{re.escape(key)}：(.+)", text)
        if m:
            val = m.group(1).strip()
            if len(val) > max_len:
                val = val[:max_len - 1] + "…"
            brief_parts.append(val)
    return "，".join(brief_parts)



# ─────────────────────────────────────────────────────────────
# v4.0.32 新增：美术基底注入（消费 project_spec.style_baseline）
# ─────────────────────────────────────────────────────────────
def load_style_baseline_kwargs(project_dir: str | Path, asset_type: str = "character") -> dict[str, str]:
    """从 project_spec.json 读 style_baseline，注入到 3 个 prompt 模板末尾。

    Args:
        project_dir: 项目根目录
        asset_type: 'character' / 'scene' / 'prop'（决定是否用 scene_supplement）

    Returns:
        6 个 kwarg dict：{style_prefix, scene_supplement, style_suffix, global_suffix, style_negative, global_negative_anti_conflict}
        任何字段缺失都返回空字符串（兼容降级）
    """
    project_dir = Path(project_dir)
    result = {
        "style_prefix": "",
        "scene_supplement": "",
        "style_suffix": "",
        "global_suffix": "",
        "style_negative": "",
        "global_negative_anti_conflict": "",
    }

    # 1. 读 project_spec.json
    spec_path = project_dir / "ctl" / "project_spec.json"
    if not spec_path.exists():
        return result
    try:
        spec = read_json(spec_path)
    except Exception:
        return result
    style_baseline_id = spec.get("style_baseline", "")
    if not style_baseline_id:
        return result

    # 2. 读 style_baselines.json
    sb_path = ROOT / "prompts" / "_style_baselines" / "style_baselines.json"
    if not sb_path.exists():
        return result
    try:
        sb = read_json(sb_path)
    except Exception:
        return result

    baselines = sb.get("baselines", {})
    bl = baselines.get(style_baseline_id, {})
    if not bl:
        return result

    # 3. 填 6 个字段
    result["style_prefix"] = bl.get("prefix", "")
    result["style_negative"] = bl.get("negative", "")
    if asset_type == "scene":
        result["scene_supplement"] = bl.get("scene_supplement", "")
    else:
        # 角色/道具也用 scene_supplement（场景基底对角色/道具同样适用）
        result["scene_supplement"] = bl.get("scene_supplement", "")

    result["global_suffix"] = sb.get("global_suffix", "")
    result["global_negative_anti_conflict"] = sb.get("global_negative_anti_conflict", "")

    return result
