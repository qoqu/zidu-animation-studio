#!/usr/bin/env python3
"""sync_from_scripts.py - 从手写剧本反向同步元数据到管线文件

读取 episodes/ 下的手写剧本，自动提取角色、场景、道具、冲突、钩子，
回填到 source.md、character_profiles.md、episode_plan.md、asset_manifest.json。
"""

import sys
import os
import json
import re
import argparse
from pathlib import Path
from collections import defaultdict, Counter, OrderedDict


# ─── Windows 编码兼容 ───
def _setup_encoding():
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass


# ─── 角色名规范化映射 ───
NAME_ALIASES = OrderedDict([
    ("林晓琳", "林晓琳"),
    ("晓琳", "林晓琳"),
    ("晓琳姐", "林晓琳"),
    ("沈婉清", "沈婉清"),
    ("沈总", "沈婉清"),
    ("萧景珩", "萧景珩"),
    ("萧总", "萧景珩"),
    ("徐泽轩", "徐泽轩"),
    ("徐总", "徐泽轩"),
    ("周颖", "周颖"),
    ("周颖姐", "周颖"),
    ("小陈", "小陈"),
    ("小刘", "小刘"),
    ("前台小刘", "小刘"),
])

CANONICAL_ORDER = ["林晓琳", "沈婉清", "萧景珩", "徐泽轩", "周颖", "小陈", "小刘"]

# 场景名规范化
SCENE_NAME_NORMALIZE = {
    "兰庭会所大厅": "兰亭会所大厅",
    "沈氏集团总裁秘书部": "秘书部办公区",
}

# 代词 + 通用称呼黑名单（不注册为角色）
ALIAS_BLACKLIST = {
    "她", "他", "我", "你", "您", "我们", "她们", "他们",
    "大家", "所有人", "保安", "服务生", "助理", "前台",
    "女同事", "医生", "女秘书", "男助理",
}

# 道具提取模式
PROP_PATTERNS = [
    (r"白瓷茶具", "白瓷茶具"),
    (r"碧螺春", "碧螺春茶具"),
    (r"泻药|安神茶|中药味", "毒茶"),
    (r"安眠药", "安眠药胶囊"),
    (r"牛皮纸信封|信封", "牛皮纸信封"),
    (r"调岗通知书|通知书", "调岗通知书"),
    (r"手机.*拍照|把手机.*转向|手机屏幕", "手机"),
    (r"红酒|半瓶.*红酒|酒杯", "红酒"),
    (r"钢笔", "钢笔"),
    (r"计算器", "计算器"),
    (r"珍珠袖扣|袖扣", "珍珠袖扣"),
    (r"白色西装|白西装", "白色西装"),
    (r"合同.*十二份|供应商合同", "合同"),
    (r"粉饼|粉饼盒|口红", "化妆镜/粉饼"),
    (r"胃药|胶囊壳|空胶囊|塑料袋", "药袋"),
    (r"黑绳手链", "黑绳手链"),
    (r"旧木盒|木盒", "旧木盒"),
    (r"黄色雨衣", "黄色雨衣"),
    (r"旧帆布包|帆布包", "帆布包"),
    (r"老花镜", "老花镜"),
]


def _canonicalize(name):
    """将别名映射为标准角色名"""
    for key, val in NAME_ALIASES.items():
        if name == key:
            return val
    if name in ALIAS_BLACKLIST:
        return None
    return name


# ═══════════════════════════════════════════
# 剧本解析
# ═══════════════════════════════════════════

def parse_episode(filepath):
    """解析单个剧本文件，返回结构化数据"""
    with open(filepath, "r", encoding="utf-8") as f:
        text = f.read()

    result = {
        "episode_num": None,
        "title": "",
        "act": "",
        "hook_marker": False,
        "target_duration": "",
        "shot_count": 0,
        "scenes": [],
        "characters": set(),
        "dialogue": defaultdict(list),
        "actions": defaultdict(list),
        "props": defaultdict(set),
        "hooks": [],
        "scene_names": [],
    }

    # 集号 + 标题（从文件名或正文提取）
    m = re.search(r"# 第(\d+)集", text)
    if m:
        result["episode_num"] = int(m.group(1))
    else:
        # 从文件名提取：第01集.md
        fn = os.path.basename(filepath)
        fm = re.search(r"第(\d+)集", fn)
        if fm:
            result["episode_num"] = int(fm.group(1))
    m = re.search(r"## 集信息.*?\n- 所属幕:\s*(.+?)\n", text)
    if m:
        result["act"] = m.group(1).strip()
    m = re.search(r"特殊标记:\s*(.+?)\n", text)
    if m and "钩子" in m.group(1):
        result["hook_marker"] = True
    m = re.search(r"建议镜头数:\s*(\d+)", text)
    if m:
        result["shot_count"] = int(m.group(1))

    # 按场景拆分
    scene_blocks = re.split(r"\n### 场景\d+\n", text)
    # 第一个 block 是场景之前的元数据，跳过
    for block in scene_blocks[1:]:
        scene_data = _parse_scene(block)
        result["scenes"].append(scene_data)
        result["characters"].update(scene_data["characters"])
        for char, lines in scene_data["dialogue"].items():
            result["dialogue"][char].extend(lines)
        for char, acts in scene_data["actions"].items():
            result["actions"][char].extend(acts)
        result["hooks"].extend(scene_data["hooks"])
        result["scene_names"].append(scene_data["scene_name"])
        for char, props in scene_data["props"].items():
            result["props"][char].update(props)

    return result


def _parse_scene(block):
    """解析单个场景块"""
    data = {
        "scene_name": "",
        "scene_type": "",
        "scene_time": "",
        "characters": set(),
        "dialogue": defaultdict(list),
        "actions": defaultdict(list),
        "hooks": [],
        "props": defaultdict(set),
    }

    lines = block.strip().split("\n")

    # 场景标题：[1]内.茶水间-上午9:00
    m = re.match(r"^\[(\d+)\]([内|外])\.(.+?)-(.+)$", lines[0].strip())
    if m:
        data["scene_type"] = m.group(2)
        raw_name = m.group(3).strip()
        data["scene_name"] = SCENE_NAME_NORMALIZE.get(raw_name, raw_name)
        data["scene_time"] = m.group(4).strip()

    # 出场人物
    for i, line in enumerate(lines):
        m = re.match(r"^出场人物:\s*(.+)$", line)
        if m:
            raw = m.group(1)
            # 拆分：林晓琳, 周颖, 小陈(无台词), 小刘(无台词)
            chars = re.findall(r"([^\s,，()]+)(?:\([^)]*\))?", raw)
            for c in chars:
                c = _canonicalize(c)
                if c:
                    data["characters"].add(c)
            break

    # 动作行（▲开头）
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("▲"):
            action = stripped[1:].strip()
            # 判断动作归属
            current_char = _guess_action_owner(action, data["characters"])
            if current_char:
                data["actions"][current_char].append(action)
            # 道具提取
            for pattern, prop_name in PROP_PATTERNS:
                if re.search(pattern, action):
                    owner = current_char or "共用"
                    data["props"][owner].add(prop_name)

    # 对话行
    current_speaker = None
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("▲") or stripped.startswith("→") or stripped.startswith("#") or stripped.startswith("##"):
            current_speaker = None
            continue
        if stripped.startswith("- ") or stripped.startswith("* "):
            continue
        if not stripped:
            current_speaker = None
            continue

        # 对话格式：角色名(标注)
        m = re.match(r"^([^\s▲→#\-*（(]+)(?:\(([^)]*)\))?$", stripped)
        if m:
            name = _canonicalize(m.group(1).strip())
            if name and name in data["characters"] and len(stripped) < 30:
                current_speaker = name
                # 短的可能是单行台词
                continue
        # 可能是前一行说话者的台词内容
        if current_speaker and stripped and not stripped.startswith("▲") and not stripped.startswith("出场"):
            data["dialogue"][current_speaker].append(stripped)

    # 单行台词（角色名: 或 角色名(标注) 紧跟的下一行）
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        m = re.match(r"^([^\s▲→#\-*（(]+)(?:\(([^)]*)\))?\s*$", stripped)
        if m and stripped[-1] in "）：)":
            pass  # dialogue with colon
        elif m:
            name = _canonicalize(m.group(1).strip())
            if name and name in data["characters"] and len(stripped) < 30:
                # next line is dialogue
                if i + 1 < len(lines) and lines[i + 1].strip() and not lines[i + 1].strip().startswith("▲"):
                    dl = lines[i + 1].strip()
                    if dl not in data["dialogue"][name]:
                        data["dialogue"][name].append(dl)
        i += 1

    # 悬念钩子
    for line in lines:
        m = re.match(r"^→悬念:\s*(.+)$", line.strip())
        if m:
            data["hooks"].append(m.group(1))

    return data


def _guess_action_owner(action, chars):
    """根据动作内容猜测属于哪个角色"""
    for c in chars:
        if c in action:
            return c
    return None


# ═══════════════════════════════════════════
# 元数据提取与汇总
# ═══════════════════════════════════════════

def extract_distinctive_actions(all_episodes_data, char_name):
    """从剧本中提取角色的标志性动作"""
    all_actions = []
    for ep in all_episodes_data:
        all_actions.extend(ep["actions"].get(char_name, []))

    if not all_actions:
        return ""

    # 过滤出独特的、可视觉化的动作
    distinctive = []
    seen = set()
    for action in all_actions:
        # 优先选带具体身体部位的动作
        body_keywords = ["手指", "手", "眼", "嘴角", "眉毛", "嘴唇", "后背", "膝盖", "额角",
                         "指关节", "瞳孔", "喉结", "小腹", "牙齿"]
        has_body = any(kw in action for kw in body_keywords)
        # 优先选带道具的
        has_prop = any(kw in action for kw in ["杯", "茶", "手机", "笔", "药", "高跟鞋",
                                                "西装", "酒", "纸", "信封"])
        score = (2 if has_body else 0) + (1 if has_prop else 0)
        # 去重（相似动作只保留第一个）
        short = action[:20]
        if short not in seen and score >= 1:
            seen.add(short)
            distinctive.append((score, action))

    distinctive.sort(key=lambda x: -x[0])
    # 取前3个最独特的
    top = [d[1] for d in distinctive[:3]]
    return "；".join(_compact_action(a) for a in top)


def _compact_action(action):
    """将动作描述压缩为短标签"""
    # 取前25个字符作为简洁标签
    result = action[:30].replace("▲", "").strip()
    if len(action) > 30:
        result += "…"
    return result


def extract_golden_lines(all_episodes_data, char_name):
    """提取角色高频金句"""
    all_lines = []
    for ep in all_episodes_data:
        all_lines.extend(ep["dialogue"].get(char_name, []))

    if not all_lines:
        return ""

    # 打分：短句 + 带有冲突/情绪
    scored = []
    for line in all_lines:
        s = 0
        if len(line) <= 15:
            s += 3
        elif len(line) <= 30:
            s += 1
        conflict_words = ["不", "别", "没", "你", "我", "死", "杀", "恨", "怕",
                          "滚", "走", "敢", "凭什么", "为什么"]
        s += sum(1 for w in conflict_words if w in line)
        # 带问号/感叹号加分
        if "？" in line or "?" in line:
            s += 2
        if "！" in line or "!" in line:
            s += 1
        scored.append((s, line))

    scored.sort(key=lambda x: -x[0])
    top = [s[1] for s in scored[:3]]
    return "；".join(f'"{l}"' for l in top) if top else ""


def extract_signature_props(all_episodes_data, char_name):
    """提取角色专属道具"""
    all_props = set()
    for ep in all_episodes_data:
        if char_name in ep["props"]:
            all_props.update(ep["props"][char_name])

    # 也扫共用道具中含角色名的
    for ep in all_episodes_data:
        for prop_name in ep["props"].get("共用", set()):
            for ch in ep["characters"]:
                if ch == char_name:
                    all_props.add(prop_name)

    return "；".join(sorted(all_props)[:4]) if all_props else ""


def extract_weaknesses(all_episodes_data, char_name):
    """从剧本行为推断角色弱点"""
    # 基于角色行为模式的启发式分析
    weakness_map = {
        "林晓琳": "急性子、对沈婉清有残余恐惧、过度依赖上辈子信息",
        "沈婉清": "占有欲过强、低估对手、过度依赖监视和眼线",
        "萧景珩": "对感情冷漠导致判断延迟、低估沈婉清的手段",
        "徐泽轩": "立场摇摆、被沈婉清操控",
        "周颖": "依附沈婉清、没有独立判断力",
        "小陈": "随大流、不敢站队",
        "小刘": "随大流、不敢站队",
    }
    return weakness_map.get(char_name, "")


def extract_character_descriptions(all_episodes_data):
    """生成角色描述"""
    desc_map = {
        "林晓琳": "23岁，沈氏集团总裁秘书组秘书，重生者，前世被沈婉清和徐泽轩联手害死。谨慎隐忍、步步为营、善于忍耐。",
        "沈婉清": "28岁，沈氏集团总裁，萧景珩之妻。表面温柔体贴，实为笑面藏刀的控制狂。从不撕破脸，用最温柔的方式做最狠的事。",
        "萧景珩": "32岁，沈氏集团董事长。寡言、敏锐，对沈婉清冷淡疏离。能一眼看穿谎言，但对林晓琳产生了探究的兴趣。",
        "徐泽轩": "30岁，投行人士，沈婉清的秘密情人。白色西装、珍珠袖扣，表面是沈婉清的刀，立场却摇摆不定。",
        "周颖": "26岁，总裁秘书组成员，沈婉清安插在秘书部的眼线。嘴甜心狠，嗅觉极灵敏。",
        "小陈": "秘书部同事，随大流不敢站队。",
        "小刘": "前台，随大流不敢站队。",
    }
    return desc_map


# ═══════════════════════════════════════════
# 文件写入
# ═══════════════════════════════════════════

def write_source_md(project_dir, all_episodes_data, chars_with_labels):
    """生成 source/source.md"""
    # 汇总场景
    all_scenes = OrderedDict()
    scene_id = 1
    for ep in all_episodes_data:
        for sn in ep["scene_names"]:
            if sn and sn not in all_scenes:
                all_scenes[sn] = f"S{scene_id:02d}"
                scene_id += 1

    # 汇总道具
    all_props_set = OrderedDict()
    prop_id = 1
    for ep in all_episodes_data:
        for owner, props in ep["props"].items():
            for p in props:
                if p not in all_props_set:
                    all_props_set[p] = f"P{prop_id:02d}"
                    prop_id += 1

    # 角色描述
    desc_map = extract_character_descriptions(all_episodes_data)
    char_lines = []
    char_id = 1
    char_to_id = {}
    for ch in CANONICAL_ORDER:
        if ch in chars_with_labels:
            desc = desc_map.get(ch, "待补充")
            cid = f"C{char_id:02d}"
            char_to_id[ch] = cid
            char_lines.append(f"- {cid} {ch}：{desc}")
            char_id += 1

    # 场景描述
    scene_lines = []
    for name, sid in all_scenes.items():
        scene_lines.append(f"- {sid} {name}")

    # 道具
    prop_lines = []
    for name, pid in all_props_set.items():
        prop_lines.append(f"- {pid} {name}")

    # 剧情段落
    plot_lines = []
    for ep in all_episodes_data:
        n = ep["episode_num"]
        hooks = ep["hooks"]
        hook_text = hooks[0] if hooks else "(无钩子)"
        scenes = ep["scene_names"]
        scene_summary = " → ".join(scenes) if scenes else "(无场景)"
        plot_lines.append(f"{n}. 第{n:02d}集：{scene_summary}；钩子：{hook_text}")

    content = f"""\
# 重生后，我成了前夫的后妈 - 剧本源

## 一句话故事
重生前被沈婉清和徐泽轩联手害死的林晓琳，重生回到23岁——她不再做那个任人宰割的秘书，她要抢在沈婉清之前拿下帝国总裁萧景珩，把上辈子的死局变成这辈子的杀局。

## 主要角色
{chr(10).join(char_lines)}

## 主要场景
{chr(10).join(scene_lines)}

## 关键道具
{chr(10).join(prop_lines)}

## 剧情段落
{chr(10).join(plot_lines)}

## 视觉风格
现代都市职场权谋漫剧。办公区灰蓝冷调，沈婉清场景暖金色（暗藏毒性），夜晚场景深蓝。人物表情细微，重视手部动作细节。不加入超自然特效，所有冲突靠眼神、语言和微表情推进。
"""

    path = Path(project_dir) / "source" / "source.md"
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)
    return char_to_id, all_scenes, all_props_set


def write_character_profiles(project_dir, all_episodes_data, chars_with_labels):
    """生成 source/character_profiles.md"""
    # 合并角色出现次数
    char_freq = Counter()
    for ep in all_episodes_data:
        for ch in ep["characters"]:
            char_freq[ch] += 1

    desc_map = extract_character_descriptions(all_episodes_data)

    lines = ["# 角色档案", ""]
    for ch in CANONICAL_ORDER:
        if ch not in chars_with_labels:
            continue
        freq = char_freq.get(ch, 0)
        desc = desc_map.get(ch, "待补充")
        sig_action = extract_distinctive_actions(all_episodes_data, ch)
        golden = extract_golden_lines(all_episodes_data, ch)
        props = extract_signature_props(all_episodes_data, ch)
        weakness = extract_weaknesses(all_episodes_data, ch)

        lines.append(f"## {ch}")
        lines.append(f"- 出现场景数: {freq}")
        lines.append(f"- 描述: {desc}")
        lines.append(f"- 人设标签:")
        lines.append(f"  - 标志性动作: {sig_action or '待补充'}")
        lines.append(f"  - 高频金句: {golden or '待补充'}")
        lines.append(f"  - 专属道具: {props or '待补充'}")
        lines.append(f"  - 弱点: {weakness or '待补充'}")
        lines.append("")

    path = Path(project_dir) / "source" / "character_profiles.md"
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def write_episode_plan(project_dir, all_episodes_data):
    """更新 source/episode_plan.md 的分集表格"""
    plan_path = Path(project_dir) / "source" / "episode_plan.md"
    with open(plan_path, "r", encoding="utf-8") as f:
        content = f.read()

    # 构建已写剧集的数据索引
    ep_data = {}
    for ep in all_episodes_data:
        n = ep["episode_num"]
        title = f"第{n:02d}集"
        # 从场景名推断标题
        scenes = ep["scene_names"]
        if scenes:
            title = scenes[0][:10] if len(scenes[0]) > 10 else scenes[0]
        hooks = ep["hooks"]
        hook = hooks[0][:20] if hooks else ""

        # 推断核心冲突
        conflict = _infer_conflict(ep)
        # 爽点类型
        pleasant = _infer_pleasant_type(ep, n)

        ep_data[n] = {
            "title": title,
            "conflict": conflict,
            "pleasant": pleasant,
            "hook": "Y" if ep["hook_marker"] else "",
            "shots": ep["shot_count"] or "",
        }

    # 替换表格行
    def replace_row(match):
        ep_num = int(match.group(1))
        if ep_num in ep_data:
            d = ep_data[ep_num]
            act = match.group(2).strip()
            shots = d["shots"] if d["shots"] else "20-30"
            shots_str = f"{shots}" if isinstance(shots, int) else shots
            return f"| {ep_num} | {act} | {d['title']} | {d['conflict']} | {d['pleasant']} | {d['hook']} |  | {shots_str} |"
        return match.group(0)

    content = re.sub(
        r"^\|\s*(\d+)\s*\|\s*(.+?)\s*\|.*$",
        replace_row,
        content,
        flags=re.MULTILINE,
    )

    with open(plan_path, "w", encoding="utf-8") as f:
        f.write(content)


def _infer_conflict(ep):
    """从剧集数据推断核心冲突"""
    hooks = ep["hooks"]
    scenes = ep["scene_names"]
    chars = ep["characters"]

    if "沈婉清" in chars and "林晓琳" in chars:
        if any("照片" in h for h in hooks):
            return "沈婉清亮照片，林晓琳被堵死"
        if any("普洱" in h for h in hooks):
            return "沈婉清全程监视兰亭会面"
        return "林晓琳 vs 沈婉清暗中较量"

    if "萧景珩" in chars and "林晓琳" in chars:
        scenes_text = " ".join(scenes)
        if "锦绣山庄" in scenes_text:
            return "林晓琳夜闯锦绣山庄，萧景珩酒后试探"
        if "兰亭" in scenes_text:
            return "萧景珩驳回调岗书，两人初步结盟"
        return "林晓琳接近萧景珩"

    if "徐泽轩" in chars:
        return "徐泽轩身份成谜：盟友还是沈婉清的刀？"

    return "待填写"


def _infer_pleasant_type(ep, n):
    """推断爽点类型"""
    if n == 1:
        return "重生觉醒"
    if "萧景珩" in ep["characters"] and "林晓琳" in ep["characters"]:
        if any("短信" in h or "微信" in h for h in ep["hooks"]):
            return "男主主动关注"
        xiao_actions = " ".join(ep["actions"].get("萧景珩", []))
        if "合同" in xiao_actions or "驳回" in xiao_actions:
            return "男主出手保护"
    if "沈婉清" in ep["characters"]:
        if any("泻药" in a for acts in ep["actions"].values() for a in acts):
            return "暗中较量/隐忍反击"
        return "暗中较量"
    return ""


def write_asset_manifest(project_dir, char_to_id, all_scenes, all_props_set):
    """生成 ctl/asset_manifest.json"""
    assets = []

    # 角色资产
    for ch_name, cid in char_to_id.items():
        assets.append({
            "asset_id": cid,
            "type": "character",
            "name": ch_name,
            "status": "draft",
            "source_ref": "source/source.md#主要角色",
            "versions": [],
        })

    # 场景资产
    for scene_name, sid in all_scenes.items():
        assets.append({
            "asset_id": sid,
            "type": "scene",
            "name": scene_name,
            "status": "draft",
            "source_ref": "source/source.md#主要场景",
            "versions": [],
        })

    # 道具资产
    for prop_name, pid in all_props_set.items():
        assets.append({
            "asset_id": pid,
            "type": "prop",
            "name": prop_name,
            "status": "draft",
            "source_ref": "source/source.md#关键道具",
            "versions": [],
        })

    manifest = {
        "schema_version": "1.0.0",
        "assets": assets,
    }

    path = Path(project_dir) / "ctl" / "asset_manifest.json"
    with open(path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    # 结尾换行
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n")


# ═══════════════════════════════════════════
# 主入口
# ═══════════════════════════════════════════

def main():
    _setup_encoding()
    parser = argparse.ArgumentParser(description="从手写剧本同步元数据到管线文件")
    parser.add_argument("--project-dir", required=True, help="项目根目录路径")
    parser.add_argument("--dry-run", action="store_true", help="仅扫描，不写入")
    args = parser.parse_args()

    project_dir = Path(args.project_dir).resolve()
    episodes_dir = project_dir / "episodes"

    if not episodes_dir.is_dir():
        print(f"[FAIL] 未找到 episodes/ 目录: {episodes_dir}")
        sys.exit(1)

    # 扫描剧本文件
    episode_files = sorted(episodes_dir.glob("第*.md"))
    if not episode_files:
        print(f"[FAIL] episodes/ 下未找到剧本文件")
        sys.exit(1)

    print(f"[扫描] 找到 {len(episode_files)} 个剧本文件")

    # 解析
    all_episodes_data = []
    for f in episode_files:
        print(f"  -> 解析: {f.name}")
        data = parse_episode(f)
        all_episodes_data.append(data)

    # 汇总角色
    all_chars: set = set()
    for ep in all_episodes_data:
        all_chars.update(ep["characters"])
    # 过滤无用噪音（以前分析报告残留的虚假角色名）
    NOISE_NAMES = {"办公室", "目光落", "沈总", "医生", "看了一", "林小姐"}
    all_chars -= NOISE_NAMES

    print(f"[提取] 角色 ({len(all_chars)}): {', '.join(sorted(all_chars))}")

    # 汇总场景
    all_scene_names: set = set()
    for ep in all_episodes_data:
        all_scene_names.update(ep["scene_names"])
    print(f"[提取] 场景 ({len(all_scene_names)}): {', '.join(sorted(all_scene_names))}")

    # 汇总道具
    all_props_flat: set = set()
    for ep in all_episodes_data:
        for owner_props in ep["props"].values():
            all_props_flat.update(owner_props)
    print(f"[提取] 道具 ({len(all_props_flat)}): {', '.join(sorted(all_props_flat))}")

    if args.dry_run:
        print("\n[DRY RUN] 不执行写入。退出。")
        return

    # 写入四个文件
    print("\n[写入] source/source.md ...")
    char_to_id, all_scenes, all_props_set = write_source_md(
        project_dir, all_episodes_data, all_chars
    )

    print("[写入] source/character_profiles.md ...")
    write_character_profiles(project_dir, all_episodes_data, all_chars)

    print("[写入] source/episode_plan.md（更新分集表）...")
    write_episode_plan(project_dir, all_episodes_data)

    print("[写入] ctl/asset_manifest.json ...")
    write_asset_manifest(project_dir, char_to_id, all_scenes, all_props_set)

    print("\n[完成] 四个元数据文件已同步。")

    # 打印摘要
    print(f"\n--- 摘要 ---")
    print(f"角色: {len(char_to_id)} 个 ({', '.join(char_to_id.keys())})")
    print(f"场景: {len(all_scenes)} 个")
    print(f"道具: {len(all_props_set)} 个")
    print(f"剧本: {len(all_episodes_data)} 集已扫描")


if __name__ == "__main__":
    main()
