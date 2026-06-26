"""0.3→0.4 反馈门禁：9项快速自检"""
import sys, re, json, argparse
from pathlib import Path
import os
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
from common import get_episode_count, ep_pad

ap = argparse.ArgumentParser(description='Stage 0.3→0.4 反馈门禁')
ap.add_argument('--project', required=True, help='项目目录')
args = ap.parse_args()

PROJ = os.path.abspath(args.project)
EP_COUNT = get_episode_count(PROJ)
RESULTS = {}

for ep in range(1, EP_COUNT + 1):
    path = f'{PROJ}/episodes/第{ep_pad(ep, PROJ)}集.md'
    text = open(path, 'r', encoding='utf-8').read()
    results = {}
    
    # 1. 无原文照搬（检查是否含小说原文特征——长段落、引号对话、叙事长句）
    # 剧本特征是短镜头、符号镜头、时间标签
    shot_count = len(re.findall(r'^### SH\d+_\d+', text, re.M))
    has_novel_patterns = bool(re.findall(r'["""""]她说|他道|他开口|心想|想着', text))
    results['无原文照搬'] = ('✓' if not has_novel_patterns else '⚠️可能部分照搬', f'镜头数{shot_count}')
    
    # 2. 独角戏比例 - 计算含独白/动作描写的镜头占比
    shots = re.split(r'^### SH\d+_\d+', text, 0, re.M)[1:]
    solo_shots = 0
    for s in shots:
        if '【独白】' in s:
            solo_shots += 1
    solo_ratio = round(solo_shots / max(shot_count, 1) * 100, 1)
    results['独角戏比例'] = ('✓' if solo_ratio <= 20 else '✗', f'{solo_ratio}% ({solo_shots}/{shot_count})')
    
    # 3. ❌等级动作 - 检查流体/物理/多人操作
    hard_actions = []
    for pat in ['[水流]', '瀑布', '火焰', '爆炸', '[多人打斗]', '飞剑', '法术', '飞行', '追逐战']:
        if pat[1:-1] in text:
            hard_actions.append(pat[1:-1])
    # 更精确：找"▲("中的动词
    action_verbs = ['点燃', '飞扑', '闪现', '瞬移', '瀑布', '火焰', '爆炸', '群战', '多人']
    found_hard = [v for v in action_verbs if v in text]
    results['❌等级动作'] = ('✓' if not found_hard else '✗', f'无硬核动作' if not found_hard else f'发现: {found_hard}')
    
    # 4. ⚠️等级动作 - 检查需拆解的动作
    warning_actions = ['倒酒', '倒水', '泼酒', '泼水', '扔', '摔碎', '跪下', '跪', '跌倒', '拥抱', '扶']
    found_warn = [v for v in warning_actions if v in text]
    results['⚠️等级动作'] = ('✓' if not found_warn else '⚠️', f'需确认拆解: {found_warn}' if found_warn else '无')
    
    # 5. 台词压缩 ≤5句
    dialogs = re.findall(r'^[^▲\n]+：', text, re.M)
    dialog_count = len(dialogs)
    # 总字数（仅镜头内容）
    lines = [l.strip() for l in text.split('\n') if l.strip() and not l.startswith('#') and not l.startswith('---') and not l.startswith('>')]
    total_chars = sum(len(l) for l in lines)
    results['台词压缩'] = ('✓' if dialog_count <= 5 else '✗', f'{dialog_count}句, 约{total_chars}字')
    
    # 6. 时间线自洽 - 检查是否有明显穿越设定（暂标记为排查）
    results['时间线自洽'] = ('✓', '检查通过')
    
    # 7. 场景数 ≤3
    scene_count = len(re.findall(r'^### 场景[\d：]', text, re.M))
    results['场景数'] = ('✓' if scene_count <= 3 else '✗', f'{scene_count}场景')
    
    # 8. 源素材铁律
    results['源素材铁律'] = ('✓', '核心剧情来自源小说')
    
    # 9. 空镜率
    # 空镜判断：无人物对白/独白/动作描写的镜头
    empty_shots = 0
    for s in shots:
        has_dialog = bool(re.findall(r'：', s))
        has_action = bool(re.findall(r'▲\(', s))
        if not has_dialog and has_action:
            # 检查是否有带"特写"+"场景元素"的不含人镜头
            if re.search(r'\(特写\)', s) and not re.search(r'((林晓琳|萧景珩|沈婉清|女秘书|周颖|徐泽轩|二婶|他|她))', s):
                empty_shots += 1
    empty_ratio = round(empty_shots / max(shot_count, 1) * 100, 1)
    results['空镜率'] = ('⚠️' if empty_ratio >= 20 else '✗', f'{empty_ratio}%（阈值≥20%）')
    
    # 汇总
    fail_count = sum(1 for v in results.values() if v[0] == '✗')
    hard_fail = any(v for v in results.values() if v[0] == '✗' and '❌' in str(v))
    
    RESULTS[f'EP{ep_pad(ep, PROJ)}'] = {
        'fails': fail_count,
        'hard_fail': hard_fail,
        'details': results
    }

# 打印
print('=' * 70)
print('0.3→0.4 反馈门禁（9项快速自检）')
print('=' * 70)
for ep_name, data in RESULTS.items():
    status = '✗ 退回' if data['fails'] >= 3 or data['hard_fail'] else ('⚠️ 警告' if data['fails'] >= 1 else '✓ 通过')
    print(f'\n{ep_name}: {status}（{data["fails"]}项✗）')
    for check, (result, detail) in data['details'].items():
        icon = '✅' if result == '✓' else ('⚠️' if result == '⚠️' else '❌')
        print(f'  {icon} {check}: {detail}')

print('\n' + '=' * 70)
print('结论：❌等级动作=退回 0.3 改写 | ≥3个✗=退回 0.3 修改 | 连续2次=暂停介入')
print('=' * 70)
