#!/usr/bin/env python3
"""
视觉化评分脚本 - 生成逻辑版
功能：预判观众反应，不是检查合规
核心逻辑：这一幕结束，观众会划走吗？
"""

import re
import argparse
import sys
from pathlib import Path
from collections import Counter

try:
    sys.stdout.reconfigure(encoding='utf-8')
except Exception:
    pass

# 情绪形容词列表（需要控制的）
EMOTION_ADJECTIVES = [
    "生气", "愤怒", "开心", "高兴", "难过", "伤心", "害怕", "恐惧",
    "惊讶", "震惊", "失望", "绝望", "兴奋", "激动", "平静", "冷静",
    "紧张", "焦虑", "痛苦", "幸福", "满足", "遗憾", "后悔", "自豪",
    "羞愧", "尴尬", "无奈", "无助", "迷茫", "坚定", "温柔", "冷漠",
    "热情", "冷淡", "亲切", "疏远", "信任", "怀疑", "感激", "怨恨"
]

# 视觉化动作关键词（扩展版）
VISUAL_ACTIONS = [
    # 基础动作
    "跑", "跳", "打", "踢", "推", "拉", "抓", "握", "挥", "砍",
    "刺", "射", "扔", "接", "抱", "摔", "撞", "冲", "退", "躲",
    "闪", "挡", "劈", "斩", "砸", "敲", "拍", "按", "压",
    "抬", "举", "抛", "捡", "拾", "撕", "扯", "破",
    "碎", "裂", "断", "折", "弯", "曲", "立", "倒",
    "站", "坐", "躺", "趴", "跪", "蹲", "走", "奔", "逃", "追",
    # 肢体精细动作
    "转", "探", "缩", "伸", "仰", "俯", "侧", "弓", "挺", "塌",
    "抖", "颤", "晃", "摇", "摆", "扭", "拧", "旋", "弹", "蹬",
    "跨", "迈", "踩", "跺", "踢", "蹭", "擦", "贴", "靠", "撑",
    "揪", "拽", "攥", "捏", "掐", "抠", "掰", "握", "捻", "托",
    "抚", "摩", "拭", "拨", "拢", "挽", "甩", "掀", "掀", "揭",
    "扒", "拽", "拖", "顶", "抵", "抵", "勾", "扣", "抿", "舔",
    "咬", "嚼", "咽", "吞", "吐", "喷", "洒", "泼", "浇", "滴",
    # 表情与细微动作
    "眯", "眨", "瞪", "盯", "瞥", "瞟", "扫", "闭", "睁",
    "皱", "挑", "撇", "咧", "嘟", "噘", "鼓", "吸", "呼", "叹"
]

# 环境细节关键词（扩展版）
ENVIRONMENT_DETAILS = [
    # 光线与颜色
    "阳光", "月光", "灯光", "星光", "火光", "天光", "晨光", "夕照",
    "阴影", "黑暗", "明亮", "昏暗", "暖色", "冷色", "暖黄", "惨白",
    "橘黄", "暗红", "深灰", "浅灰", "米色", "驼色", "亮色", "哑光",
    # 自然元素
    "风", "雨", "雪", "雾", "云", "雷", "电", "霜", "露",
    "山", "水", "河", "海", "湖", "树", "花", "草", "木",
    "叶", "枝", "根", "藤", "林", "森", "原", "野",
    # 人工环境
    "楼", "房", "屋", "门", "窗", "墙", "地", "天", "路",
    "街", "巷", "场", "院", "园", "庭", "廊", "梯", "顶",
    # 材质与纹理
    "水泥", "大理石", "木纹", "木材", "皮质", "布料", "丝绒",
    "金属", "玻璃", "陶瓷", "毛毯", "地毯", "窗帘", "幕布",
    # 光源与反射
    "灯", "烛", "火", "焰", "余烬", "炭", "反光", "反射",
    "投影", "轮廓", "剪影", "透光", "折射"
]

# 姓氏→性别（用于代词检测）
SURNAME_PREFIXES = ['皇甫', '上官', '欧阳', '夏侯', '诸葛', '司马', '司徒']


def _get_gender(name: str) -> str:
    """
    用姓氏粗略推断性别，仅用于代词歧义检测的辅助决策。
    不精确是设计意图——宁可多报不可漏报。
    """
    ch = name
    for pre in SURNAME_PREFIXES:
        if name.startswith(pre):
            ch = pre
            break
    sur = ch[0] if ch else ''
    # 常见的女频姓氏（以故事世界观为主，宁可偏宽）
    female = {'沈', '林', '周', '陈', '李', '王', '张', '刘', '赵', '杨', '黄', '吴', '徐',
              '孙', '马', '胡', '朱', '郭', '何', '罗', '高', '梁', '宋', '唐', '许', '韩',
              '冯', '邓', '曹', '彭', '曾', '程', '蔡', '袁', '田', '董', '潘',
              '于', '蒋', '叶', '余', '杜', '苏', '魏', '吕', '丁', '任', '姚', '卢',
              '姜', '崔', '钟', '谭', '陆', '汪', '范', '金', '石', '廖', '贾', '夏',
              '韦', '付', '方', '白', '邹', '孟', '熊', '秦', '邱', '江', '尹', '薛',
              '闫', '段', '雷', '侯', '龙', '史', '陶', '贺', '顾', '毛', '郝', '龚',
              '邵', '万', '钱', '严', '覃', '武', '戴', '莫', '孔', '向', '汤', '温',
              '康', '施', '文', '牛', '樊', '葛', '邢', '安', '齐', '易', '乔', '伍',
              '庞', '颜', '倪', '庄', '聂', '章', '鲁', '岳', '翟', '殷', '詹', '申',
              '欧', '耿', '关', '兰', '焦', '俞', '左', '柳', '甘', '祝', '包', '宁',
              '尚', '符', '舒', '阮', '柯', '纪', '梅', '童', '凌', '毕', '单', '季',
              '裴', '霍', '涂', '成', '苗', '谷', '盛', '曲', '翁', '冉', '骆', '蓝',
              '路', '游', '辛', '管', '柴', '蒙', '鲍', '华', '喻', '祁', '蒲', '房',
              '滕', '屈', '解', '牟', '艾', '尤', '阳', '时', '穆', '农', '司', '卓',
              '古', '吉', '缪', '简', '车', '项', '连', '芦', '麦', '褚', '窦', '戚',
              '岑', '景', '党', '宫', '费', '卜', '冷', '晏', '席', '卫', '米', '柏',
              '宗', '瞿', '桂', '全', '佟', '应', '藏', '闵', '苟', '邬', '巩', '戎',
              '权', '师', '鞠', '敖', '原', '官', '衣', '楚', '栾', '巨', '都', '凡',
              '苑', '幺', '栗', '匡', '扈', '丑', '谌', '蹇', '暨', '母', '商', '那',
              '晁', '佘', '谯', '琴', '年', '阙', '刚', '行', '鲜', '京'}
    male = {'萧', '徐', '陈', '李', '王', '张', '刘', '赵', '杨', '黄', '吴', '孙',
            '马', '胡', '朱', '郭', '何', '罗', '高', '梁', '宋', '唐', '许', '韩',
            '冯', '邓', '曹', '彭', '曾', '程', '蔡', '袁', '田', '董', '潘',
            '于', '蒋', '叶', '余', '杜', '苏', '魏', '吕', '丁', '任', '姚', '卢',
            '姜', '崔', '钟', '谭', '陆', '汪', '范', '金', '石', '廖', '贾', '夏',
            '韦', '付', '方', '白', '邹', '孟', '熊', '秦', '邱', '江', '尹', '薛',
            '闫', '段', '雷', '侯', '龙', '史', '陶', '贺', '顾', '毛', '郝', '龚',
            '邵', '万', '钱', '严', '覃', '武', '戴', '莫', '孔', '向', '汤', '温',
            '康', '施', '文', '牛', '樊', '葛', '邢', '安', '齐', '易', '乔', '伍',
            '庞', '颜', '倪', '庄', '聂', '章', '鲁', '岳', '翟', '殷', '詹', '申',
            '欧', '耿', '关', '兰', '焦', '俞', '左', '柳', '甘', '祝', '包', '宁',
            '尚', '符', '舒', '阮', '柯', '纪', '梅', '童', '凌', '毕', '单', '季',
            '裴', '霍', '涂', '成', '苗', '谷', '盛', '曲', '翁', '冉', '骆', '蓝',
            '路', '游', '辛', '管', '柴', '蒙', '鲍', '华', '喻', '祁', '蒲', '房',
            '滕', '屈', '解', '牟', '艾', '尤', '阳', '时', '穆', '农', '司', '卓',
            '古', '吉', '缪', '简', '车', '项', '连', '芦', '麦', '褚', '窦', '戚',
            '岑', '景', '党', '宫', '费', '卜', '冷', '晏', '席', '卫', '米', '柏',
            '宗', '瞿', '桂', '全', '佟', '应', '藏', '闵', '苟', '邬', '巩', '戎',
            '权', '师', '鞠', '敖', '原', '官', '衣', '楚', '栾', '巨', '都', '凡',
            '苑', '幺', '栗', '匡', '扈', '丑', '谌', '蹇', '暨', '母', '商', '那',
            '晁', '佘', '谯', '琴', '年', '阙', '刚', '行', '鲜', '京'}
    for pre in SURNAME_PREFIXES:
        if name.startswith(pre):
            ch = pre
            break
    sur = ch[0] if ch else ''
    if sur in female:
        return 'f'
    if sur in male:
        return 'm'
    return ''


def check_format(text: str) -> dict:
    """检查格式规范"""
    issues = []
    score = 100

    # 检查场景标题格式
    scene_pattern = re.compile(r'\[(\d+)\](内|外)\.(.+)-(.+)')
    scenes = scene_pattern.findall(text)

    if not scenes:
        issues.append("❌ 未找到正确的场景标题格式（应为：[编号]内/外.地点-时间）")
        score -= 20

    # 检查动作标记
    action_count = text.count('\u25b2')
    if action_count == 0:
        issues.append("❌ 动作描述前未加▲标记")
        score -= 15

    # 检查对白格式
    dialog_pattern = re.compile(r'([\u4e00-\u9fa5]{2,4})\((.+?)\)')
    dialogs = dialog_pattern.findall(text)

    if not dialogs:
        issues.append("⚠️ 未找到角色对白（应为：角色名(神态/动作)）")
        score -= 10

    # 检查悬念标记
    suspense_count = text.count('\u2192悬念')
    if suspense_count == 0:
        issues.append("⚠️ 未找到悬念标记（应在关键对白后加→悬念:）")
        score -= 10

    return {
        "score": max(0, score),
        "issues": issues,
        "scene_count": len(scenes),
        "action_count": action_count,
        "dialog_count": len(dialogs),
        "suspense_count": suspense_count
    }


def check_pacing(text: str) -> dict:
    """检查节奏"""
    issues = []
    score = 100

    first_100 = text[:100]
    has_opening_hook = any(kw in first_100 for kw in ["爆", "惊", "死", "杀", "反转", "意外", "突然"])

    if not has_opening_hook:
        issues.append("⚠️ 前5秒可能缺乏爆点（建议在前100字内加入强冲突/悬念）")
        score -= 15

    last_100 = text[-100:]
    has_ending_hook = any(kw in last_100 for kw in ["悬念", "钩子", "\u2192", "突然", "竟然", "原来", "难道", "不会", "小心"])

    if not has_ending_hook:
        issues.append("⚠️ 结尾可能缺乏钩子（建议最后100字内加入悬念/反转）")
        score -= 15

    lines = text.split('\n')
    dialog_lines = [l for l in lines if re.match(r'^[\u4e00-\u9fa5]{2,4}\(', l.strip())]

    if len(dialog_lines) > 5:
        issues.append(f"⚠️ 台词数量偏多（{len(dialog_lines)}句，建议≤5句/1-2分钟）")
        score -= 10

    long_dialogs = [l for l in dialog_lines if len(l) > 30]
    if long_dialogs:
        issues.append(f"⚠️ 有{len(long_dialogs)}句台词过长（建议每句≤20字）")
        score -= 5

    return {
        "score": max(0, score),
        "issues": issues,
        "dialog_count": len(dialog_lines),
        "has_opening_hook": has_opening_hook,
        "has_ending_hook": has_ending_hook
    }


def check_visualization(text: str) -> dict:
    """检查视觉化程度"""
    issues = []
    score = 100

    emotion_count = sum(1 for adj in EMOTION_ADJECTIVES if adj in text)
    text_length = len(text)
    emotion_density = emotion_count / text_length * 1000 if text_length > 0 else 0

    if emotion_density > 2.0:
        issues.append(f"❌ 情绪形容词密度超标（{emotion_density:.1f}/1000字，建议≤2.0）")
        score -= 20

    action_count = sum(1 for act in VISUAL_ACTIONS if act in text)
    action_ratio = action_count / text_length * 100 if text_length > 0 else 0

    if action_ratio < 3.0:
        issues.append(f"⚠️ 动作描写占比偏低（{action_ratio:.1f}%，建议≥3%）")
        score -= 15

    env_count = sum(1 for env in ENVIRONMENT_DETAILS if env in text)
    env_ratio = env_count / text_length * 100 if text_length > 0 else 0

    if env_ratio < 1.0:
        issues.append(f"⚠️ 环境细节偏少（{env_ratio:.1f}%，建议≥1%）")
        score -= 10

    lines = text.split('\n')
    consecutive_dialogs = 0
    max_consecutive = 0
    for line in lines:
        if re.match(r'^[\u4e00-\u9fa5]{2,4}\(', line.strip()):
            consecutive_dialogs += 1
            max_consecutive = max(max_consecutive, consecutive_dialogs)
        elif line.strip().startswith('\u25b2'):
            consecutive_dialogs = 0

    if max_consecutive > 3:
        issues.append(f"❌ 存在嘴炮现象（连续{max_consecutive}句对话无动作，建议每3句内加1个视觉化情节）")
        score -= 20

    return {
        "score": max(0, score),
        "issues": issues,
        "emotion_density": round(emotion_density, 2),
        "action_ratio": round(action_ratio, 2),
        "env_ratio": round(env_ratio, 2),
        "max_consecutive_dialogs": max_consecutive
    }


def check_structure(text: str) -> dict:
    """
    检查结构节奏——场景镜头分配、前5秒爆点预算、时长估算。

    硬规则:
      - 总镜头：20-30镜（1-2分钟标准）
      - 开场场景：≤3镜（前5秒爆点预算），最多不超5镜
      - 单场景占比：≤45%（防止一个场景占半集）
      - 时长估算：45-120秒（含松紧剪辑区间）
    """
    issues = []
    score = 100

    # 识别场景边界——匹配 [编号]内/外. 的行
    scene_pattern = re.compile(r'^\[\d+\](内|外)\.', re.MULTILINE)
    splits = list(scene_pattern.finditer(text))

    if not splits:
        return {
            "score": 50, "issues": ["❌ 未找到场景标记，无法做结构检查"],
            "shot_counts": [], "scene_names": [], "total_shots": 0, "est_seconds": (0, 0)
        }

    # 按场景边界切块
    scene_starts = [s.start() for s in splits]
    if not scene_starts:
        return {
            "score": 50, "issues": ["❌ 无法解析场景边界"],
            "shot_counts": [], "scene_names": [], "total_shots": 0, "est_seconds": (0, 0)
        }
    scene_bounds = list(zip(scene_starts, scene_starts[1:] + [len(text)]))

    # 预扫所有场景标题（格式：### 场景N：标题 或 ### 场景N(标题)）
    all_scene_headers = list(re.finditer(
        r'###\s*场景\d+\s*[：:]\s*([^（(\n]+)', text
    ))
    scene_name_map = {}
    for m in all_scene_headers:
        # 下面找离这个标题最近的 [N] 标记
        hdr_pos = m.start()
        for si, sp in enumerate(scene_starts):
            if sp > hdr_pos:
                scene_name_map[si] = m.group(1).strip()
                break
        else:
            # 如果标题在所有 [N] 之后（最后场景），归到最后一个
            scene_name_map[len(scene_starts) - 1] = m.group(1).strip()

    shot_counts = []
    scene_names = []

    for i, (start, end) in enumerate(scene_bounds):
        block = text[start:end]
        lines = block.split('\n')
        shots = sum(1 for l in lines if l.strip().startswith(u'\u25b2'))
        shot_counts.append(shots)

        name = scene_name_map.get(i) or f"场景{i+1}"
        scene_names.append(name)

    total_shots = sum(shot_counts)

    # 规则1：总镜头数 20-30
    if total_shots < 15:
        issues.append(f"❌ 总镜头数偏少（{total_shots}镜，建议20-30镜）")
        score -= 10
    elif total_shots > 35:
        issues.append(f"❌ 总镜头数过多（{total_shots}镜，建议20-30镜），实际时长将超2分钟")
        score -= 15

    # 规则2：开场场景（前5秒爆点）必须≤5镜
    if shot_counts:
        first_scene_shots = shot_counts[0]
        if first_scene_shots > 5:
            issues.append(
                f"❌ 开场场景镜头过多（{first_scene_shots}镜）。"
                "前5秒爆点场景应≤5镜，否则观众在得到冲击前已划走"
            )
            score -= 25
        elif first_scene_shots > 3:
            issues.append(
                f"⚠️ 开场场景镜头偏多（{first_scene_shots}镜）。"
                "理想≤3镜≈5秒，当前结构可能超过前5秒窗口"
            )
            score -= 10

    # 规则3：单场景占比
    #   第一场景 >35% → 硬罚（前5秒不该长）
    #   中间/结尾场景 >55% → 软警告
    if total_shots > 0:
        for i, cnt in enumerate(shot_counts):
            ratio = cnt / total_shots
            name = scene_names[i] if i < len(scene_names) else f"场景{i+1}"
            is_first = (i == 0)
            if ratio > 0.55:
                if is_first:
                    issues.append(
                        f"❌ 「{name}」占全片{ratio*100:.0f}%（{cnt}/{total_shots}镜），"
                        "首集开场不应超50%"
                    )
                    score -= 25
                else:
                    issues.append(
                        f"⚠️ 「{name}」偏重（占{ratio*100:.0f}%），注意平衡其他场景"
                    )
                    score -= 10
            elif is_first and ratio > 0.35:
                issues.append(
                    f"⚠️ 开场场景偏重（占{ratio*100:.0f}%），"
                    "建议将部分内容拆分到后续场景"
                )
                score -= 10

    # 规则4：时长估算
    est_sec_low = int(total_shots * 2.5)  # 快剪 2.5s/镜
    est_sec_high = int(total_shots * 4.0)  # 正常 4s/镜

    if est_sec_low > 120:
        issues.append(
            f"❌ 估算时长{est_sec_low}-{est_sec_high}秒（{total_shots}镜×2.5-4s），"
            "超2分钟阈值，建议删减"
        )
        score -= 15
    elif est_sec_high > 120:
        issues.append(
            f"⚠️ 估算时长{est_sec_low}-{est_sec_high}秒（{total_shots}镜），"
            "接近2分钟上限，注意剪辑节奏不要拖"
        )
        score -= 5
    elif est_sec_high < 45:
        issues.append(
            f"⚠️ 估算时长仅{est_sec_low}-{est_sec_high}秒（{total_shots}镜），"
            "偏短，建议补充节奏缓冲镜头"
        )
        score -= 5

    return {
        "score": max(0, score),
        "issues": issues,
        "shot_counts": shot_counts,
        "scene_names": scene_names,
        "total_shots": total_shots,
        "est_seconds": (est_sec_low, est_sec_high)
    }


def check_market(text: str) -> dict:
    """检查市场合规"""
    issues = []
    score = 100

    ai_patterns = [
        r'非常', r'十分', r'极其', r'特别', r'相当',
        r'感到', r'觉得', r'认为', r'以为',
        r'然后', r'接着', r'随后', r'之后',
        r'突然', r'忽然', r'猛然', r'骤然'
    ]
    ai_score = 0
    for pattern in ai_patterns:
        if re.search(pattern, text):
            ai_score += 1

    if ai_score > 5:
        issues.append(f"⚠️ 可能存在AI味（检测到{ai_score}个正式表达，建议口语化）")
        score -= 15

    edge_keywords = ["裸", "胸", "腿", "腰", "臀", "床", "吻", "抱", "摸", "脱"]
    edge_count = sum(1 for kw in edge_keywords if kw in text)

    if edge_count > 3:
        issues.append(f"⚠️ 擦边内容较多（{edge_count}处，注意尺度，中文博大精深）")
        score -= 10

    has_quote = False
    lines = text.split('\n')
    for line in lines:
        if len(line) < 20 and any(punct in line for punct in ['!', '！', '?', '？']):
            has_quote = True
            break

    if not has_quote:
        issues.append("⚠️ 可能缺少传播性金句（建议加入简短有力的台词）")
        score -= 10

    return {
        "score": max(0, score),
        "issues": issues,
        "ai_score": ai_score,
        "edge_count": edge_count,
        "has_memorable_quote": has_quote
    }


def check_pronouns(text: str) -> dict:
    """
    检查▲动作描述中的'她'/'他'是否指代明确。
    规则：
      - 同场景≥2个角色时，▲行里的'她'/'他'都标记为潜在歧义
      - 独角戏（场景仅1人）不检
      - 对白行（角色名(神态)台词）不检——角色可以说"她"
      - 此规则宁可多报不可漏报：所有多角色场景的代词一律标记
    """
    issues = []
    score = 100

    scene_blocks = re.split(
        r'(?=^#{1,3}\s*场景\d|^\[\d+\]|^\s*###\s*场景)',
        text, flags=re.MULTILINE
    )
    if scene_blocks and len(scene_blocks[0].strip()) < 20:
        scene_blocks = scene_blocks[1:]

    total_she = 0
    total_he = 0
    flagged_she = 0
    flagged_he = 0
    scene_details = []

    for block in scene_blocks:
        lines = block.strip().split('\n')
        if len(lines) < 2:
            continue

        # 提取出场人物
        chars = []
        for line in lines:
            if '出场人物' in line or '出场角色' in line:
                part = line.split(':', 1)[-1].split('：', 1)[-1].strip()
                chars = [n.strip() for n in part.replace('、', ',').split(',') if n.strip()]
                break

        # 少于2人 → 独角戏，跳过
        if len(chars) < 2:
            continue

        scene_she = 0
        scene_he = 0

        for line in lines:
            stripped = line.strip()
            if not stripped.startswith('\u25b2'):
                continue
            # 跳过对白行：▲角色名(神态)台词
            if re.match(r'\u25b2[\u4e00-\u9fa5]+\(', stripped):
                continue

            idx = stripped.find('\u25b2')
            body = stripped[idx + 1:]
            for ch in body:
                if ch == '\u5979':
                    total_she += 1
                    scene_she += 1
                elif ch == '\u4ed6':
                    total_he += 1
                    scene_he += 1

        if scene_she > 0:
            scene_details.append(f'[共{len(chars)}角] \u201c\u5979\u201d出现{scene_she}次')
        if scene_he > 0:
            scene_details.append(f'[共{len(chars)}角] \u201c\u4ed6\u201d出现{scene_he}次')

    flagged_she = total_she
    flagged_he = total_he
    total_flagged = flagged_she + flagged_he

    if total_flagged == 0:
        pass
    else:
        issues.append(f'\u25b2\u52a8\u4f5c\u63cf\u8ff0\u4e2d\u4ee3\u8bcd({total_flagged}\u5904)\uff1a\u591a\u89d2\u8272\u573a\u666f\u5efa\u8bae\u76f4\u63a5\u4f7f\u7528\u89d2\u8272\u540d')
        if total_flagged > 5:
            score -= 15
            if total_flagged > 10:
                issues.append('† 共{0}处，场景角色规模大，影响分镜清晰度，建议全部替换为角色名'.format(total_flagged))
            else:
                issues.append('† 共{0}处，少量可接受，但建议改善'.format(total_flagged))
        else:
            score -= 8

        for d in scene_details:
            issues.append(f"  - {d}")

    return {
        "score": max(0, score),
        "issues": issues,
        "total_she": total_she,
        "total_he": total_he,
        "flagged_she": flagged_she,
        "flagged_he": flagged_he
    }


def generate_report(script_path: str) -> tuple:
    """生成检查报告"""
    with open(script_path, 'r', encoding='utf-8') as f:
        text = f.read()

    format_result = check_format(text)
    pacing_result = check_pacing(text)
    visual_result = check_visualization(text)
    structure_result = check_structure(text)
    market_result = check_market(text)
    pronoun_result = check_pronouns(text)

    # 综合评分（6维等权）
    dimensions = [
        format_result["score"],
        pacing_result["score"],
        visual_result["score"],
        structure_result["score"],
        market_result["score"],
        pronoun_result["score"]
    ]
    total_score = sum(dimensions) / 6

    # 时长估算
    est_low, est_high = structure_result["est_seconds"]

    report = f"""# 剧本视觉化检查报告

## 基本信息
- 检查文件: {Path(script_path).name}
- 文本长度: {len(text)}字

## 综合评分: {total_score:.1f}/100

### 评分等级
{"✅ 优秀（可直接投稿）" if total_score >= 80 else "⚠️ 良好（需小修改）" if total_score >= 60 else "❌ 不及格（需大改）"}

## 详细评分

### 1. 格式规范 ({format_result['score']}/100)
- 场景数: {format_result['scene_count']}
- 动作标记数: {format_result['action_count']}
- 对白数: {format_result['dialog_count']}
- 悬念标记数: {format_result['suspense_count']}

### 2. 节奏控制 ({pacing_result['score']}/100)
- 台词数: {pacing_result['dialog_count']}
- 前5秒爆点: {'✅' if pacing_result['has_opening_hook'] else '❌'}
- 结尾钩子: {'✅' if pacing_result['has_ending_hook'] else '❌'}

### 3. 视觉化程度 ({visual_result['score']}/100)
- 情绪形容词密度: {visual_result['emotion_density']}/1000字 (目标≤2.0)
- 动作描写占比: {visual_result['action_ratio']}% (目标≥3%)
- 环境细节占比: {visual_result['env_ratio']}% (目标≥1%)
- 最大连续对话: {visual_result['max_consecutive_dialogs']}句 (目标≤3)

### 4. 结构节奏 ({structure_result['score']}/100)
- 总镜头: {structure_result['total_shots']}镜 (目标20-30)
- 场景分布: {', '.join(f'{n}: {sc}镜' for n, sc in zip(structure_result['scene_names'], structure_result['shot_counts']))}
- 时长估算: {est_low}-{est_high}秒 (目标45-120秒)
- 开场场景: {structure_result['shot_counts'][0] if structure_result['shot_counts'] else 0}镜 (目标≤3)

### 5. 市场合规 ({market_result['score']}/100)
- AI味评分: {market_result['ai_score']} (越低越好)
- 擦边内容: {market_result['edge_count']}处
- 传播性金句: {'✅' if market_result['has_memorable_quote'] else '❌'}

### 6. 代词指代 ({pronoun_result['score']}/100)
- 她: {pronoun_result['total_she']}次, 歧义: {pronoun_result['flagged_she']}次
- 他: {pronoun_result['total_he']}次, 歧义: {pronoun_result['flagged_he']}次
- 同场景多同性角色时, ▲动作描述优先使用角色名而非代词

## 问题列表

### 格式问题
"""
    for issue in format_result["issues"]:
        report += f"- {issue}\n"

    report += "\n### 节奏问题\n"
    for issue in pacing_result["issues"]:
        report += f"- {issue}\n"

    report += "\n### 视觉化问题\n"
    for issue in visual_result["issues"]:
        report += f"- {issue}\n"

    report += "\n### 结构问题\n"
    for issue in structure_result["issues"]:
        report += f"- {issue}\n"

    report += "\n### 市场问题\n"
    for issue in market_result["issues"]:
        report += f"- {issue}\n"

    report += "\n### 代词问题\n"
    for issue in pronoun_result["issues"]:
        report += f"- {issue}\n"

    report += """
## 改进建议

### 立即修改（影响投稿）
"""
    if total_score >= 80:
        report += "- 无\n"
    if format_result['score'] < 80:
        report += "- 修正格式错误\n"
    if pacing_result['score'] < 80:
        report += "- 调整节奏，确保前5秒有爆点、结尾有钩子\n"
    if visual_result['score'] < 80:
        report += "- 减少情绪形容词，增加动作描写\n"
    if structure_result['score'] < 80:
        report += "- 调整场景结构：开场场景≤3镜，单场景占比≤45%，总镜头20-30\n"
    if market_result['score'] < 80:
        report += "- 消除AI味，增加口语化表达\n"
    if pronoun_result['score'] < 80:
        report += "- 替换▲动作描述中的歧义代词为角色名\n"

    report += """
### 优化建议（提升质量）
- 增加视觉记忆点场景
- 设计传播性金句
- 优化钩子密度
- 检查付费卡点强度

## 投稿检查清单

- [ ] 核心卖点是否具体？
- [ ] 人设是否有外形/性格/能力/金句/画面？
- [ ] 前10集大纲是否有爽点+钩子？
- [ ] 3集正文是否符合格式？
- [ ] 是否有AI味？
- [ ] 是否规避了禁区题材？
- [ ] 前5秒有爆点？
- [ ] 结尾有钩子？
- [ ] 对话+动作/特效 ≥ 7:3？
- [ ] 台词≤5句（1-2分钟）？
- [ ] ▲动作描述中无歧义代词？
"""

    return report, total_score


def main():
    parser = argparse.ArgumentParser(description="检查剧本视觉化程度")
    parser.add_argument("script", help="剧本文件路径")
    parser.add_argument("--output", help="输出报告路径")
    args = parser.parse_args()

    report, score = generate_report(args.script)

    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(report)
        print(f"[OK] 检查报告已保存: {args.output}")
    else:
        print(report)

    print(f"\n[数据] 综合评分: {score:.1f}/100")
    if score >= 80:
        print("[OK] 优秀（可直接投稿）")
    elif score >= 60:
        print("[WARN] 良好（需小修改）")
    else:
        print("[FAIL] 不及格（需大改）")


if __name__ == "__main__":
    main()
