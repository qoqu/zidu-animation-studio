"""Stage 0.4 视觉化审查"""
import sys, re, json, argparse, os
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
from common import get_episode_count, ep_pad

ap = argparse.ArgumentParser(description='Stage 0.4 视觉化审查')
ap.add_argument('--project', required=True, help='项目目录')
args = ap.parse_args()

PROJ = os.path.abspath(args.project)
EP_COUNT = get_episode_count(PROJ)
EPISODE_DIR = os.path.join(PROJ, 'episodes')
OUT_DIR = os.path.join(PROJ, 'source')

# 镜头景别映射（中文 → 标准）
CAMERA_MAP = {
    '特写': 'CU', '大特写': 'ECU',
    '近景': 'CU', '中近景': 'MCU',
    '中景': 'MS',
    '全景': 'WS', '中全景': 'MS→WS', '远中景': 'WS→MS',
    '远景': 'EWS', '大全景': 'EWS',
}

def parse_episode(text):
    """解析单集剧本"""
    # 元信息
    meta = {}
    for m in re.finditer(r'> (\w+): (.+)', text):
        meta[m.group(1)] = m.group(2).strip()
    
    # 场景列表
    scenes = re.findall(r'^### 场景[\d：]*([^\n]+)', text, re.M)
    
    # 镜头
    shot_sections = re.split(r'^####?\s+(SH\d+_\d+)（(\d+)-(\d+)s）(\[.*?\])?', text, 0, re.M)
    shots = []
    patterns = re.findall(r'^### (SH\d+_\d+)（(\d+)-(\d+)s）(\[.*?\])?', text, re.M)
    shot_starts = [m.start() for m in re.finditer(r'^### SH\d+_\d+', text, re.M)]
    
    for i, s in enumerate(patterns):
        start = text.find(s[0], text.rfind('\n### SH', 0, text.find(s[0])) if i > 0 else 0)
        shots.append({
            'id': s[0],
            'start': int(s[1]),
            'end': int(s[2]),
            'beat': s[3].strip('[]') if s[3] else '',
        })
    
    # 读取shot内容
    shot_contents = []
    parts = re.split(r'^### SH\d+_\d+（\d+-\d+s）(\[.*?\])?\n', text, 0, re.M)
    # 更简单的：直接按行匹配
    all_shots = []
    current = None
    for line in text.split('\n'):
        m = re.match(r'^### (SH\d+_\d+)（(\d+)-(\d+)s）(?:\[([^\]]*)\])?', line)
        if m:
            if current:
                all_shots.append(current)
            current = {'id': m.group(1), 'start': int(m.group(2)), 'end': int(m.group(3)), 'beat': m.group(4) or '', 'lines': []}
        elif current:
            current['lines'].append(line)
    if current:
        all_shots.append(current)
    
    return meta, scenes, all_shots


def run():
    all_reports = []
    
    for ep in range(1, EP_COUNT + 1):
        ep_str = ep_pad(ep, PROJ)
        path = f'{EPISODE_DIR}/第{ep_str}集.md'
        text = open(path, 'r', encoding='utf-8').read()
        meta, scenes, all_shots = parse_episode(text)
        
        checks = []
        
        # 1. 角色可视化 — 检查人物字段
        char_matches = re.findall(r'\| 人物:\s*([^\n]+)', text)
        all_chars = set()
        for cm in char_matches:
            for c in re.split(r'[，、/]', cm):
                c = c.strip()
                if c and '（' in c:
                    c = c.split('（')[0]
                if c:
                    all_chars.add(c)
        checks.append({
            'name': '角色可视化',
            'value': f'{len(all_chars)} 角色: {", ".join(sorted(all_chars))}',
            'passed': len(all_chars) >= 1,
            'detail': f'场景: {len(scenes)} | 角色数: {len(all_chars)}'
        })
        
        # 2. 场景可视化 — 每场景有视觉描述
        checks.append({
            'name': '场景可视化',
            'value': f'{len(scenes)} 场景',
            'passed': len(scenes) >= 1 and len(scenes) <= 3,
            'detail': f'场景: {", ".join(s.strip() for s in scenes[:5])}'
        })
        
        # 3. 道具可视化 — 扫描道具关键词
        prop_kw = ['手机', '闹钟', 'B超', 'U盘', '档案', '录音', '荷包', '香包', '玉佩', '信', '纸条', '剪报', '名片', '红酒', '酒杯', '药', '茶', '餐', '面膜', '西装', '连衣裙', '项链', '戒指']
        found_props = [k for k in prop_kw if k in text]
        checks.append({
            'name': '道具可视化',
            'value': f'{len(found_props)} 道具关键词',
            'passed': True,
            'detail': f'识别: {", ".join(found_props) if found_props else "无"}'
        })
        
        # 4. 镜头语言 — 拍号有景别标注
        cam_tags = []
        missing_cam = []
        for s in all_shots:
            lns = '\n'.join(s['lines'])
            m = re.match(r'▲\(([^)]+)\)', lns.strip())
            if m:
                cam = m.group(1)
                # 标准化
                std = CAMERA_MAP.get(cam, cam)
                cam_tags.append(std)
            else:
                missing_cam.append(s['id'])
        
        unique_cams = set(c.strip() for c in cam_tags if len(c.strip()) <= 10)
        checks.append({
            'name': '镜头语言',
            'value': f'{len(cam_tags)}/{len(all_shots)} 有景别',
            'passed': len(missing_cam) == 0,
            'detail': f'景别分布: {", ".join(sorted(unique_cams)) if unique_cams else "无"}'
        })
        
        # 5. 动作可视化 — 每镜有实质视觉内容（▲()描述=有内容）
        # 修正：有▲()描述的镜头本身就是视觉叙事，不是空镜头
        # 真正的空镜头是没有▲()没有对白没有独白的行
        empty_shots = 0
        for s in all_shots:
            lns = '\n'.join(s['lines']).strip()
            lines_body = [l.strip() for l in s['lines'] if l.strip()]
            has_dialog = any(re.match(r'[^【▲]\S+[：:]', l) for l in lines_body)
            has_monologue = '【独白】' in lns
            has_flashback = '【闪回】' in lns
            has_action_paren = '▲(' in lns
            # 有▲()描述 = 有视觉内容, 不算空
            # 空镜头 = 无▲() 且 无对白 且 无独白
            if not has_action_paren and not has_dialog and not has_monologue:
                empty_shots += 1
        
        checks.append({
            'name': '动作可视化',
            'value': f'{empty_shots}/{len(all_shots)} 无视觉描述',
            'passed': empty_shots <= max(1, len(all_shots) * 0.05),
            'detail': f'空镜头(无视觉描述且无对白): {empty_shots}'
        })
        
        # 评分
        scored = sum(100/5 for c in checks if c['passed'])
        fails = sum(1 for c in checks if not c['passed'])
        
        report = {
            'stage': '0.4',
            'episode': ep_str,
            'episode_file': f'第{ep_str}集.md',
            'score': round(scored),
            'warns': fails,
            'checks': checks,
            'passed': fails == 0,
            'next_stage': '0.5 可生产性审查'
        }
        
        # 写文件
        out = f'{OUT_DIR}/_check_0_4_visual_ep{ep_str}.json'
        with open(out, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=2)
        
        all_reports.append(report)
        
        icon = '✓' if report['passed'] else '⚠'
        print(f'{icon} EP{ep_str}: 评分{report["score"]}/100 | {fails} FAIL')
        for c in checks:
            ic = '✓' if c['passed'] else '⚠'
            print(f'   {ic} {c["name"]}: {c["detail"][:60]}')
    
    # 汇总
    print('\n' + '=' * 60)
    print('0.4 视觉化检查汇总')
    print('=' * 60)
    for r in all_reports:
        status = '通过 ≥80' if r['score'] >= 80 else '⚠ <80分'
        print(f'  EP{r["episode"]}: {r["score"]}分 {status}')
    
    passed_all = all(r['score'] >= 80 for r in all_reports)
    print(f'\n结论: {"全部通过, 进0.5" if passed_all else "有剧本<80, 需精修"}')
    print('=' * 60)

run()
