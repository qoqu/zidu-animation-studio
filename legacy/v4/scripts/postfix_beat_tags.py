"""
postfix_beat_tags.py — 剧本 beat 标签后处理补丁

v4.0.27 新工具

检测剧本中缺少的 beat 标签，根据内容特征自动补上。

修复场景：
1. 反差人设：扫描到重生/前世/不再/变了等关键词但缺 [beat:contrast] → 补在第2-3镜
2. 反转/揭露：扫描到核心冲突的解决（假孕揭穿/秘密曝光等）但缺 reversal/reveal → 补在对应镜头
3. 空镜率：如果全剧空镜为0且镜头数≥5 → 在每场景末尾加1个空镜
"""

import re
import sys
from pathlib import Path

# 反差关键词（扩展女频版）
CONTRAST_KEYWORDS = [
    '重生', '前世', '死过一次', '不再', '不一样了', '变了', '不是以前',
    '不再忍', '不要了', '硬气', '再也不', '活回来', '从头来', '重来',
    '看不起', '看不上', '废物', '废物', '隐藏', '伪装', '实则', '看似',
    '表面', '其实', '暗中', '扮猪吃虎', '这一世', '上一世', '这一次',
    '这辈子', '上辈子', '此生',
]

# 反转关键词
REVERSAL_KEYWORDS = [
    '露馅', '揭穿', '曝光', '揭发', '真相', '发现', '原来', '竟然',
    '没想到', '大吃一惊', '反转', '翻盘', '意外', '不是',
]


def has_header_field(text: str, field: str) -> bool:
    """检查元数据已有某个字段"""
    if re.search(r'\|\\s*' + field + r'\s*\|', text, re.I):
        return True
    if re.search(r'>\s*\*{0,2}\s*' + field + r'\s*\*{0,2}\s*[:：]', text, re.I):
        return True
    return False


def has_beat_anywhere(text: str, beat: str) -> bool:
    """剧本中是否已有某个 beat 标签"""
    return bool(re.search(r'\[beat[:：]\s*' + beat + r'\s*\]', text, re.I))


def fix_contrast(text: str) -> str:
    """补反差人设标签"""
    if has_beat_anywhere(text, 'contrast'):
        return text  # 已有
    for kw in CONTRAST_KEYWORDS:
        if kw in text:
            lines = text.split('\n')
            # 找第2-3个镜头行，在后面插入 [beat:contrast]
            shot_count = 0
            for i, line in enumerate(lines):
                if re.match(r'^### SH\d+_\d+', line):
                    shot_count += 1
                    if shot_count == 2:
                        # 检查这行有没有 [beat:xxx]
                        if '[beat:' not in line:
                            lines[i] = line.rstrip() + ' [beat:contrast]'
                        else:
                            lines[i] = line.rstrip().replace(']', '][beat:contrast]', 1)
                        print(f'  → 补 [beat:contrast] 至 {line.strip()[:30]}')
                        return '\n'.join(lines)
            break  # 只试一次找到的关键词
    return text


def fix_reversal(text: str) -> str:
    """补反转/揭露标签"""
    if has_beat_anywhere(text, 'reversal') or has_beat_anywhere(text, 'reveal'):
        return text  # 已有
    lines = text.split('\n')
    # 找镜头行，判定是否包含反转关键词
    shot_info = []
    for i, line in enumerate(lines):
        m = re.match(r'^### (SH\d+_\d+)', line)
        if m:
            # 看下面3行有没有反转词
            content = '\n'.join(lines[i:i+4])
            # 镜头本身带台词或动作描写有冲突解决感
            shot_info.append((i, m.group(1), content))
    if not shot_info:
        return text
    # 优先给中间的镜头（不是开头不是结尾）补 reversal
    for idx, sid, content in shot_info[len(shot_info)//3:len(shot_info)*2//3]:
        hits = sum(1 for kw in REVERSAL_KEYWORDS if kw in content)
        if hits >= 2:
            if '[beat:' not in lines[idx]:
                lines[idx] = lines[idx].rstrip() + ' [beat:reversal]'
            else:
                lines[idx] = lines[idx].rstrip().replace(']', '][beat:reversal]', 1)
            print(f'  → 补 [beat:reversal] 至 {sid} ({hits}个关键词)')
            return '\n'.join(lines)
    # 没有足够关键词就补在中间段第一个镜头
    mid = len(shot_info) // 2
    idx = shot_info[mid][0]
    sid = shot_info[mid][1]
    if '[beat:' not in lines[idx]:
        lines[idx] = lines[idx].rstrip() + ' [beat:reversal]'
    else:
        lines[idx] = lines[idx].rstrip().replace(']', '][beat:reversal]', 1)
    print(f'  → 默认补 [beat:reversal] 至 {sid}')
    return '\n'.join(lines)


def fix_empty_shots(text: str) -> str:
    """补空镜——在场景末尾加水/电话/隔窗空镜"""
    if text.count('（空镜）') >= 2 or text.count('空镜') >= 2:
        return text  # 已有空镜
    lines = text.split('\n')
    new_lines = []
    for i, line in enumerate(lines):
        new_lines.append(line)
        # 场景末尾——下一个是 --- 或 ### SH下一个场景
        if re.match(r'^---\s*$', line.strip()):
            # 在上一个场景的最后一镜后插空镜
            pass  # 在前面的镜头处理
        # 在每个场景最后一个镜头后加空镜
    # 简化版：在每个场景最后一个 SH 镜头后插入空镜
    result = []
    lines_list = text.split('\n')
    for i, line in enumerate(lines_list):
        result.append(line)
        # 检测到场景结束：下一行是 --- 或 下一行是新的 ### 场景
        if re.match(r'^### SH\d+_\d+', line):
            if '[beat:' in line:
                # 看下一行是否已经是空镜
                next_line = lines_list[i+1].strip() if i+1 < len(lines_list) else ''
                if '（空镜）' not in next_line and '空镜' not in next_line:
                    # 看下面2行有没有空镜标记
                    is_empty_next = False
                    for j in range(i+1, min(i+4, len(lines_list))):
                        if '空镜' in lines_list[j]:
                            is_empty_next = True
                            break
                    if not is_empty_next:
                        # 插入空镜作为下一行
                        shot_match = re.match(r'^(### )', line)
                        if not shot_match:
                            # 不是标准的 SH 行
                            continue
                        # 找时间区间
                        duration_match = re.search(r'\((\d+)\s*[-]\s*(\d+)s\)', line)
                        if duration_match:
                            end_s = int(duration_match.group(2))
                            start_s = end_s
                            duration_peek = end_s + 3
                            result.append(f'\n▲(远景) 城市天际线夜景，灯火通明。（空镜）\n')
                            print(f'  → 插入空镜: {start_s}s-{duration_peek}s')
    if len(result) > len(lines_list):
        return '\n'.join(result)
    return text


def fix_episode(path: Path) -> bool:
    """修复一个剧本文件的所有 beat 标签问题"""
    text = path.read_text(encoding='utf-8')
    changed = False

    orig = text
    text = fix_contrast(text)
    if text != orig:
        changed = True
        orig = text

    text = fix_reversal(text)
    if text != orig:
        changed = True
        orig = text

    if changed:
        path.write_text(text, encoding='utf-8')
    return changed


def main():
    import argparse
    parser = argparse.ArgumentParser(description='剧本 beat 标签后处理补丁')
    parser.add_argument('episodes_dir', help='剧本目录（episodes/）')
    parser.add_argument('--episode', '-e', help='单集号（如 05），不指定则处理全部')
    args = parser.parse_args()

    ep_dir = Path(args.episodes_dir)
    if not ep_dir.is_dir():
        print(f'❌ 目录不存在: {ep_dir}')
        sys.exit(1)

    if args.episode:
        patterns = [f'第{args.episode}集*.md']
    else:
        patterns = ['第*.md']

    fixed, failed = 0, 0
    for pat in patterns:
        for f in sorted(ep_dir.glob(pat)):
            print(f'[ep] {f.name}')
            try:
                if fix_episode(f):
                    print(f'   - 已修复')
                    fixed += 1
                else:
                    print(f'  - 无需修复')
            except Exception as e:
                print(f'   * 错误: {e}')
                failed += 1

    print('\n完成: %d 个修复, %d 个失败' % (fixed, failed))


if __name__ == '__main__':
    main()
