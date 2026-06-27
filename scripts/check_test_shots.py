import sys, json
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
d = json.load(open(r"C:\Users\qoqu\zidu-animation\qingchun_fuhou_fuhou\ctl\asset_manifest.json", encoding='utf-8'))
for a in d['assets']:
    if a['asset_id'] in ('C01','S01','P01'):
        last = a.get('versions', [])[-1] if a.get('versions') else None
        if last:
            print(f'  {a["asset_id"]} {a["name"]}: {last["version_id"]} {last["file"]} model={last.get("model")} cost=¥{last.get("cost_yuan",0):.2f}')
        else:
            print(f'  {a["asset_id"]} {a["name"]}: NO VERSION')
        print(f'    status: {a["status"]}, total versions: {len(a.get("versions",[]))}')
