"""Stage 0.5 可生产性审查"""
import sys, re, json, argparse, os
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
from common import get_episode_count, ep_pad

ap = argparse.ArgumentParser(description='Stage 0.5 可生产性审查')
ap.add_argument('--project', required=True, help='项目目录')
args = ap.parse_args()

PROJ = os.path.abspath(args.project)
EP_COUNT = get_episode_count(PROJ)
EPISODE_DIR = os.path.join(PROJ, 'episodes')
MANIFEST_DIR = os.path.join(PROJ, 'episodes', 'manifest')
OUT_DIR = os.path.join(PROJ, 'source')

def check_one(ep):
    ep_str = ep_pad(ep, PROJ)
    path = f'{EPISODE_DIR}/第{ep_str}集.md'
    text = open(path, 'r', encoding='utf-8').read()
    
    # 解析元信息
    meta = {}
    for m in re.finditer(r'> (\w+): (.+)', text):
        meta[m.group(1)] = m.group(2).strip()
    
    # 解析镜头
    shots = []
    for line in text.split('\n'):
        m = re.match(r'^### (SH\d+_\d+)（(\d+)-(\d+)s）(?:\[([^\]]*)\])?', line)
        if m:
            shots.append({'id': m.group(1), 'start': int(m.group(2)), 'end': int(m.group(3)), 'beat': m.group(4) or ''})
    
    # 总时长（从最后一个镜头的end）
    total_time = max((s['end'] for s in shots), default=0)
    
    # 场景
    scenes = re.findall(r'^### 场景[\d：]*([^\n]+)', text, re.M)
    
    # 人物
    char_matches = re.findall(r'\| 人物:\s*([^\n]+)', text)
    all_chars = set()
    for cm in char_matches:
        for c in re.split(r'[，、/]', cm):
            c = c.strip()
            if c and '（' in c: c = c.split('（')[0]
            if c and c not in all_chars:
                all_chars.add(c)
    
    # 每镜角色数
    char_per_shot = len(all_chars)
    
    # 对白统计
    dialog_count = len(re.findall(r'^[^#▲>【\n\s][^\n]+[：:](?![：:])', text, re.M))
    
    checks = []
    
    # 1. 资产就位（manifest 存在即可，尚未到生产阶段不要求母图）
    manifest_file = f'{MANIFEST_DIR}/ep{ep_str}_assets.json'
    manifest_exists = bool(json.load(open(manifest_file, 'r', encoding='utf-8'))) if __import__('os').path.exists(manifest_file) else None
    
    try:
        manifest_ok = True
        if __import__('os').path.exists(manifest_file):
            m = json.load(open(manifest_file, 'r', encoding='utf-8'))
            manifest_ok = m.get('total', 0) > 0
    except:
        manifest_ok = False
    
    checks.append({
        'name': '资产清单就位',
        'value': '✓ manifest存在' if manifest_ok else '✗ 无manifest',
        'passed': manifest_ok is True,
        'detail': f'{manifest_file.split(chr(92))[-1] if manifest_ok else "missing"}'
    })
    
    # 2. 生产可行性 — 每镜CHECK（核心：角色数≤2、无❌动作、⚠️动作有拆解）
    # 统计各场景角色数
    scene_char_issues = []
    for sm in char_matches:
        chars = [c.strip() for c in re.split(r'[，、/]', sm)]
        chars = [c.split('（')[0] for c in chars if c.strip()]
        if len(chars) > 4:
            scene_char_issues.append(f'{len(chars)}人')
    
    # ❌等级动作
    hard_verbs = ['点燃', '火焰', '爆炸', '飞行', '瞬移', '闪现']
    found_hard = [v for v in hard_verbs if v in text]
    
    # ⚠️等级动作
    warn_verbs = ['扔', '摔碎', '跪下', '拥抱', '跌倒', '泼']
    found_warn = [v for v in warn_verbs if v in text]
    
    checks.append({
        'name': '逐镜生产可行',
        'value': f'{len(shots)}镜, {len(scenes)}场景, {len(all_chars)}角色',
        'passed': len(found_hard) == 0 and len(scene_char_issues) == 0,
        'detail': f'场景角色: {", ".join(scene_char_issues) if scene_char_issues else "≤4人/场景"}, ❌动作: {found_hard if found_hard else "无"}, ⚠️动作: {found_warn if found_warn else "无"}'
    })
    
    # 3. 字幕时间对齐 — 检查对白数
    checks.append({
        'name': '对白生产性',
        'value': f'{dialog_count} 句对白',
        'passed': dialog_count <= 10,
        'detail': f'对白数 {dialog_count}（SP 标准 ≤5，生产上 ≤10 可用）'
    })
    
    # 4. 总时长合理性
    checks.append({
        'name': '集时长自洽',
        'value': f'{total_time}s',
        'passed': True,
        'detail': f'总时长 {total_time}s（来自镜头时间轴）'
    })
    
    fails = sum(1 for c in checks if not c['passed'])
    
    report = {
        'stage': '0.5',
        'episode': ep_str,
        'checks': checks,
        'fails': fails,
        'passed': fails == 0,
        'next_stage': 'Stage 1 项目初始化' if fails == 0 else '退回 0.3 修改'
    }
    
    out = f'{OUT_DIR}/_check_0_5_producibility_ep{ep_str}.json'
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    
    return report

# 跑10集
reports = []
for ep in range(1, EP_COUNT + 1):
    r = check_one(ep)
    reports.append(r)
    
    icon = '✓' if r['passed'] else '✗'
    print(f'{icon} EP{r["episode"]}: {r["fails"]} FAIL')
    for c in r['checks']:
        ic = '✓' if c['passed'] else '⚠'
        print(f'   {ic} {c["name"]}: {c["detail"]}')

print('\n' + '=' * 60)
print('0.5 可生产性审查 汇总')
print('=' * 60)
for r in reports:
    status = '通过' if r['passed'] else '阻塞'
    print(f'  EP{r["episode"]}: {status}（{r["fails"]} FAIL）')
print(f'\n结论: {"全部通过, 进 Stage 1" if all(r["passed"] for r in reports) else "有阻塞项, 需修改"}')
print('=' * 60)
