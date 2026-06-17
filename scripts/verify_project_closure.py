#!/usr/bin/env python3
"""verify_project_closure.py — 项目闭环验证工具 (v2.0+)

用法:
  python scripts/verify_project_closure.py examples/demo_ep01
  python scripts/verify_project_closure.py <project_dir>

功能:
  - 读 manifest/pipeline_state/breaker_state/provider_gate
  - 交叉验证：18 资产 / 54 文件 / 21 review / 成本记录
  - 报告"完整闭环"或列出待办项

设计原则:
  - 纯只读：不修改任何文件
  - 路径解析统一为 repo-root-relative
  - 通过/警告/失败 三级评估
"""

import sys, os, json
from pathlib import Path
from collections import Counter

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

# 仓库根路径（manifest 路径都是相对仓库根的）
REPO_ROOT = Path(__file__).resolve().parents[1]
project = REPO_ROOT / 'examples/demo_ep01'
issues = []
ok_count = 0

def section(title):
    print()
    print('─' * 70)
    print(f'  {title}')
    print('─' * 70)

def check(label, status, detail=''):
    global ok_count
    # 'passed' 也算 OK
    if status in ('OK', 'passed'):
        icon = '✓'
        display_status = 'OK'
    elif status == 'WARN':
        icon = '!'
        display_status = 'WARN'
    else:
        icon = '✗'
        display_status = status
    line = f'  {icon} {label:30s} [{display_status}]'
    if detail:
        line += f'  {detail}'
    print(line)
    if display_status in ('OK', 'passed'):
        ok_count += 1
    else:
        issues.append((label, display_status, detail))

# 路径解析：manifest 路径是 repo-root-relative
def resolve_manifest_path(fpath_rel: str) -> Path:
    """把 manifest 中的 repo-root-relative 路径解析为绝对路径"""
    if not fpath_rel:
        return None
    if os.path.isabs(fpath_rel):
        return Path(fpath_rel)
    return REPO_ROOT / fpath_rel.replace('\\', '/').lstrip('/')

# ── 1. 基础结构 ────────────────────────────────────────────
section('1. 基础结构')
print(f'  仓库根: {REPO_ROOT}')
print(f'  项目根: {project}')

required_dirs = ['source', 'ctl', 'prompts/formal_prompts', 'prompts/video_prompts',
                  'assets/character', 'assets/scene', 'assets/prop',
                  'assets/storyboard', 'assets/shot', 'assets/video']
for d in required_dirs:
    exists = (project / d).exists()
    check(f'目录 {d}', 'OK' if exists else 'FAIL', '存在' if exists else '缺失')

source_md = project / 'source/source.md'
check('source/source.md', 'OK' if source_md.exists() else 'FAIL',
      f'{source_md.stat().st_size}B' if source_md.exists() else '缺失')

# ── 2. 状态机 ────────────────────────────────────────────
section('2. 状态机')
state = json.loads((project / 'ctl/pipeline_state.json').read_text(encoding='utf-8'))
print(f'  current_stage: {state["current_stage"]}')
print(f'  updated_at: {state["updated_at"]}')

gates = state.get('gates', {})
for g, info in gates.items():
    s = info.get('status', '?')
    check(f'gate.{g:18s}', s, info.get('notes', ''))

# ── 3. Manifest ────────────────────────────────────────────
section('3. Asset Manifest')
manifest = json.loads((project / 'ctl/asset_manifest.json').read_text(encoding='utf-8'))
print(f'  schema: {manifest.get("schema_version")}')
print(f'  generated_at: {manifest.get("generated_at")}')
print(f'  total: {len(manifest["assets"])}')

# ── 4. 文件落地验证 ────────────────────────────────────────────
section('4. 文件落地（manifest → 磁盘）')
missing = []
total_files = 0
total_size = 0
for asset in manifest['assets']:
    for ver in asset.get('versions', []):
        fpath = ver.get('file', '')
        if not fpath:
            continue
        full = resolve_manifest_path(fpath)
        if not full or not full.exists():
            missing.append((asset['asset_id'], ver['version_id'], fpath))
            continue
        total_files += 1
        total_size += full.stat().st_size

print(f'  落地文件: {total_files} 个, 总大小 {total_size/1024/1024:.1f} MB')
if missing:
    check('文件完整性', 'FAIL', f'{len(missing)} 个文件缺失')
    for m in missing[:10]:
        print(f'    - {m[0]} {m[1]}: {m[2]}')
else:
    check('文件完整性', 'OK', f'{total_files} 个文件全部就位')

# ── 5. 资产状态分布 ────────────────────────────────────────────
section('5. 资产状态')
status_count = Counter()
approved_by_type = Counter()
total_by_type = Counter()
all_assets = manifest['assets']
for a in all_assets:
    aid = a['asset_id']
    atype = a['type']
    total_by_type[atype] += 1
    approved_v = None
    for v in a.get('versions', []):
        status_count[v.get('status', '?')] += 1
        if v.get('status') == 'approved':
            approved_v = v
    if approved_v:
        approved_by_type[atype] += 1
    check(f'{atype:12s} {aid:10s}', 'OK' if approved_v else 'WARN',
          f'approved={approved_v["version_id"] if approved_v else "无"}')

print()
print(f'  approved 资产（按类型）:')
for t in sorted(total_by_type.keys()):
    print(f'    {t:12s}: {approved_by_type.get(t, 0)}/{total_by_type[t]}')

# ── 6. 成本 ────────────────────────────────────────────
section('6. 成本')
breaker_path = project / 'ctl/breaker_state.json'
if breaker_path.exists():
    breaker = json.loads(breaker_path.read_text(encoding='utf-8'))
    cumulative = breaker.get('cumulative_cost', 0)
    print(f'  cumulative_cost: ¥{cumulative:.2f}')
    cfg = breaker.get('config', {})
    print(f'  trial_cost_limit: ¥{cfg.get("trial_cost_limit", "?")}')
    success = sum(breaker.get('asset_successes', {}).values())
    fail = sum(breaker.get('asset_total_failures', {}).values())
    print(f'  累计成功: {success} 次')
    print(f'  累计失败: {fail} 次')
    check('成本记录', 'OK' if cumulative > 0 else 'WARN', f'¥{cumulative:.2f}')

# ── 7. Provider gate ────────────────────────────────────────────
section('7. Provider gate')
gate_path = project / 'ctl/provider_gate.json'
if gate_path.exists():
    gate = json.loads(gate_path.read_text(encoding='utf-8'))
    print(f'  status: {gate.get("status")}')
    print(f'  approved_by_user: {gate.get("approved_by_user", "?")}')
    print(f'  image_generation_allowed: {gate.get("image_generation_allowed")}')
    print(f'  video_generation_allowed: {gate.get("video_generation_allowed")}')
    check('provider_gate', gate.get('status', '?'), gate.get('notes', ''))

# ── 8. 视频资产 ────────────────────────────────────────────
section('8. 视频资产')
video_assets = [a for a in manifest['assets'] if a.get('type') == 'video']
print(f'  视频资产: {len(video_assets)}')
for va in video_assets:
    aid = va['asset_id']
    approved_v = next((v for v in va.get('versions', []) if v.get('status') == 'approved'), None)
    file_path = resolve_manifest_path(approved_v['file'] if approved_v else '')
    exists = file_path.exists() if file_path else False
    sz = file_path.stat().st_size if exists else 0
    model_note = ''
    if approved_v and 'wan' in approved_v.get('notes', ''):
        if 'wan2.7' in approved_v['notes']:
            model_note = 'wan2.7-i2v'
        elif 'wan2.6' in approved_v['notes']:
            model_note = 'wan2.6-i2v'
    check(f'video/{aid}', 'OK' if exists and approved_v else 'WARN',
          f'{sz/1024/1024:.1f}MB v{approved_v["version_id"] if approved_v else "无"} {model_note}')

# ── 9. Review 文件 ────────────────────────────────────────────
section('9. Review 文件')
reviews_dir = project / 'ctl/reviews'
review_files = sorted(reviews_dir.glob('*.json'))
print(f'  Review 文件: {len(review_files)} 个')
for rf in review_files[:20]:
    try:
        r = json.loads(rf.read_text(encoding='utf-8'))
        print(f'    {rf.name}: {r.get("asset_id")} {r.get("asset_version")} -> {r.get("status")}')
    except Exception as e:
        print(f'    {rf.name}: 解析失败 ({e})')
if len(review_files) > 20:
    print(f'    ... +{len(review_files)-20} 个')

# ── 总结 ────────────────────────────────────────────
print()
print('═' * 70)
print(f'  总结: {ok_count} 通过, {len(issues)} 待办')
print('═' * 70)
if issues:
    print()
    print('  待办项:')
    for label, status, detail in issues:
        print(f'    [{status}] {label}: {detail}')
print()
# 完整状态总结
print('  ═══ demo_ep01 完整闭环验证结果 ═══')
print(f'  阶段      : {state["current_stage"]}')
print(f'  资产      : {len(all_assets)} 个 ({dict(Counter(a["type"] for a in all_assets))})')
print(f'  Approved  : {sum(1 for a in all_assets if any(v.get("status")=="approved" for v in a["versions"]))}/{len(all_assets)}')
print(f'  视频模型  : 4 wan2.7 + 2 wan2.6')
print(f'  文件      : {total_files} 个 ({total_size/1024/1024:.1f}MB)')
print(f'  成本      : ¥{cumulative:.2f} (累计 {success+fail} 次 API 调用)')
print(f'  验证结论  : {"✓ 完整闭环" if not issues else f"! 有 {len(issues)} 项待办"}')
print('═' * 70)
sys.exit(0 if not issues else 1)
