import sqlite3
con = sqlite3.connect(r'D:\Desktop\zidu-animation-studio-v5\backend\data_v5\zidu.db')
cur = con.cursor()
for r in cur.execute("SELECT sql FROM sqlite_master WHERE name='assets'").fetchall():
    print(r[0])
print("---")
# 看 unique 约束
for r in cur.execute("SELECT name, sql FROM sqlite_master WHERE type='index' AND tbl_name='assets'").fetchall():
    print(r)
