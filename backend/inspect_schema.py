import sqlite3, os, sys

db = r'D:\Desktop\zidu-animation-studio-v5\backend\data_v5\zidu.db'
if not os.path.exists(db):
    print('NO DB')
    sys.exit(0)
con = sqlite3.connect(db)
cur = con.cursor()
tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()]
print('TABLES:', tables)
for t in tables:
    if t.startswith('sqlite_'):
        continue
    cols = [r[1] for r in cur.execute(f"PRAGMA table_info({t})").fetchall()]
    print(f'  {t}: {len(cols)} cols -> {cols[:6]}...')
con.close()
