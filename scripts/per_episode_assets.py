"""0.3b: 逐集从 source.md 挑选本集用到的 asset_id，写入 episodes/manifest/EPxx_assets.json"""
import sys, re, json, os, glob, argparse
from pathlib import Path
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
from common import get_episode_count, ep_pad

ap = argparse.ArgumentParser(description='Stage 0.3b per-episode asset picking')
ap.add_argument('--project', required=True, help='项目目录')
args = ap.parse_args()

PROJ = os.path.abspath(args.project)
SOURCE = os.path.join(PROJ, 'source', 'source.md')
OUT_DIR = os.path.join(PROJ, 'episodes', 'manifest')
EP_COUNT = get_episode_count(PROJ)

# ---- 1. 解析 source.md 资产清单 ----
src = open(SOURCE, 'r', encoding='utf-8').read()

# 角色清单
chars_raw = re.findall(r'- (C\d+) (.+)', src)
char_map = {}  # C01 -> {id, name, keywords}
for cid, cname in chars_raw:
    name = cname.strip().split('     ')[0]  # 去掉后续字段
    char_map[cid] = {'name': name, 'keywords': [name, cname.split('     ')[0]]}

# 场景清单
scenes_raw = re.findall(r'- (S\d+) (.+)', src)
scene_map = {}
for sid, sname in scenes_raw:
    name = sname.split('    ')[0].strip().replace(' [unverified]', '')
    scene_map[sid] = {'name': name, 'keywords': [name]}

# 道具清单
props_raw = re.findall(r'- (P\d+) (.+)', src)
prop_map = {}
for pid, pname in props_raw:
    name = pname.split('    ')[0].strip().replace(' [unverified]', '')
    prop_map[pid] = {'name': name, 'keywords': [name]}

print(f'角色: {len(char_map)} | 场景: {len(scene_map)} | 道具: {len(prop_map)}')
for cid, v in char_map.items(): print(f'  {cid}: {v["name"]}')
for sid, v in scene_map.items(): print(f'  {sid}: {v["name"]}')
for pid, v in prop_map.items(): print(f'  {pid}: {v["name"]}')

# ---- 2. 做一个角色别名映射（剧中称呼 vs 资产名） ----
char_aliases = {
    '林晓琳': 'C01', '晓琳': 'C01', '女主': 'C01', '她': 'C01', '林秘书': 'C01',
    '萧景珩': 'C02', '景珩': 'C02', '萧总': 'C02', '男主': 'C02', '他': 'C02',
    '沈婉清': 'C03', '沈总': 'C03', '婉清': 'C03', '沈': 'C03',
    '徐泽轩': 'C04', '徐总': 'C04',
    '周颖': 'C05', '周': 'C05',
    '二婶': 'C06', '婶': 'C06',
}

# 场景别名（来自场景名）
scene_aliases = {}
for sid, v in scene_map.items():
    scene_aliases[v['name'].split()[0]] = sid  # "沈家别墅后院" -> S01
    # 也加入全名
    scene_aliases[v['name']] = sid

def extract_asset_ids(text):
    """从文本中提取出现的人物、场景ID"""
    found_chars = set()
    found_scenes = set()
    found_props = set()
    
    # 人物匹配
    for alias, cid in char_aliases.items():
        if alias in text:
            found_chars.add(cid)
    
    # 场景匹配（从场景标题行）
    scene_headers = re.findall(r'^### 场景[\d：]*(.+)$', text, re.M)
    for sh in scene_headers:
        sh = sh.strip()
        for sid, v in scene_map.items():
            if v['name'] in sh:
                found_scenes.add(sid)
    
    # 道具匹配（双向子串：资产名含于文本 或 文本含资产名的短词）
    for pid, v in prop_map.items():
        name = v['name']
        if name in text:
            found_props.add(pid)
            continue
        # 短词匹配：从资产名中提取关键词匹配文本
        prop_words = [w for w in re.split(r'[（(\s]+', name) if len(w) >= 2]
        if any(w in text for w in prop_words):
            found_props.add(pid)
    
    return sorted(found_chars), sorted(found_scenes), sorted(found_props)

# ---- 3. 逐集处理 ----
os.makedirs(OUT_DIR, exist_ok=True)

for ep in range(1, EP_COUNT + 1):
    ep_path = f'{PROJ}/episodes/第{ep_pad(ep, PROJ)}集.md'
    if not os.path.exists(ep_path):
        print(f'EP{ep_pad(ep, PROJ)}: 文件不存在，跳过')
        continue

    text = open(ep_path, 'r', encoding='utf-8').read()
    chars, scenes, props = extract_asset_ids(text)

    manifest = {
        'episode': f'{ep_pad(ep, PROJ)}',
        'characters': chars,
        'scenes': scenes,
        'props': props,
        'total': len(chars) + len(scenes) + len(props)
    }

    out_path = f'{OUT_DIR}/{PROJ.split(chr(92))[-1]}_ep{ep_pad(ep, PROJ)}_assets.json'
    # 简化文件名
    out_path = f'{OUT_DIR}/ep{ep_pad(ep, PROJ)}_assets.json'
    with open(out_path, 'w', encoding='utf-8') as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f'EP{ep_pad(ep, PROJ)}: 角色{chars} 场景{scenes} 道具{props} → {out_path.split(chr(92))[-1]}')

# ---- 4. 汇总 ----
print('\n===== 0.3b 汇总 =====')
total_assets = 0
for ep in range(1, EP_COUNT + 1):
    m = json.load(open(f'{OUT_DIR}/ep{ep_pad(ep, PROJ)}_assets.json', 'r', encoding='utf-8'))
    print(f'EP{ep_pad(ep, PROJ)}: {m["total"]} 资产 (角色{m["characters"]} 场景{m["scenes"]} 道具{m["props"]})')
    total_assets += m['total']
print(f'\n总计: {total_assets} 资产条目')
print('===== 0.3b 完成 =====')
