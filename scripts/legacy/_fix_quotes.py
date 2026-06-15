import sys
filepath = sys.argv[1]

with open(filepath, 'r', encoding='utf-8') as f:
    content = f.read()

# Fix 1: scene_details f-strings - replace problematic double-quoted f-strings with single-quoted
# The issue was "她" (smart quotes) inside double-quote-delimited f-string
replacements = [
    ('''scene_details.append(f"[\\u5171{len(chars)}\\u89d2] "她"\\u51fa\\u73b0{scene_she}\\u6b21")''',
     """scene_details.append(f'[共{len(chars)}角] \\u201c\\u5979\\u201d出现{scene_she}次')"""),
    
    ('''scene_details.append(f"[\\u5171{len(chars)}\\u89d2] "他"\\u51fa\\u73b0{scene_he}\\u6b21")''',
     """scene_details.append(f'[共{len(chars)}角] \\u201c\\u4ed6\\u201d出现{scene_he}次')"""),
]

for old, new in replacements:
    if old in content:
        content = content.replace(old, new)
        print(f"[OK] Replaced: {old[:50]}...")
    else:
        print(f"[SKIP] Not found: {old[:50]}...")
        # Try to find similar text
        import re
        for m in re.finditer(r'scene_details\.append\(.*?\)', content):
            line = m.group()
            if '她' in line or '他' in line:
                print(f"    Nearby: {line[:80]}")

# Fix 2: Replace the big nested issues.append line with a simpler version
old_big = '''issues.append(f"\\u2020 \\u5171{total_flagged}\\u5904'\\u5979'/\\u4ed6'\\uff0c\\u5efa\\u8bae\\u66ff\\u6362\\u4e3a\\u89d2\\u8272\\u540d\\uff08\\u4e25\\u91cd\\u5ea6\\uff1a{\\"\\u5982\\u679c\\u573a\\u666f\\u5185\\u89d2\\u8272\\u89c4\\u6a21\\u8f83\\u5927\\uff0c\\u8fd9\\u4f1a\\u5f71\\u54cd\\u5206\\u955c\\u6e05\\u6670\\u5ea6\\" if total_flagged > 10 else \\"\\u5c11\\u91cf\\u53ef\\u63a5\\u53d7\\uff0c\\u4f46\\u5efa\\u8bae\\u6539\\u5584\\"}")'''
new_big = '''if total_flagged > 10:
            issues.append('\\u2020 \\u5171{0}\\u5904\\uff0c\\u573a\\u666f\\u89d2\\u8272\\u89c4\\u6a21\\u5927\\uff0c\\u5f71\\u54cd\\u5206\\u955c\\u6e05\\u6670\\u5ea6\\uff0c\\u5efa\\u8bae\\u5168\\u90e8\\u66ff\\u6362\\u4e3a\\u89d2\\u8272\\u540d'.format(total_flagged))
        else:
            issues.append('\\u2020 \\u5171{0}\\u5904\\uff0c\\u5c11\\u91cf\\u53ef\\u63a5\\u53d7\\uff0c\\u4f46\\u5efa\\u8bae\\u6539\\u5584'.format(total_flagged))'''

if old_big in content:
    content = content.replace(old_big, new_big)
    print("[OK] Replaced big issues.append")
else:
    print("[SKIP] Big issues.append not found")

# Fix 3: The ▲ action middle term line  
old_mid = '''issues.append(f"\\u25b2\\u52a8\\u4f5c\\u63cf\\u8ff0\\u4e2d\\u4ee3\\u8bcd({total_flagged}\\u5904)\\uff1a\\u591a\\u89d2\\u8272\\u573a\\u666f\\u5efa\\u8bae\\u76f4\\u63a5\\u4f7f\\u7528\\u89d2\\u8272\\u540d")'''
new_mid = "issues.append(f'\\u25b2\\u52a8\\u4f5c\\u63cf\\u8ff0\\u4e2d\\u4ee3\\u8bcd({total_flagged}\\u5904)\\uff1a\\u591a\\u89d2\\u8272\\u573a\\u666f\\u5efa\\u8bae\\u76f4\\u63a5\\u4f7f\\u7528\\u89d2\\u8272\\u540d')"

if old_mid in content:
    content = content.replace(old_mid, new_mid)
    print("[OK] Replaced mid issues.append")
else:
    print("[SKIP] Mid issues.append not found")

with open(filepath, 'w', encoding='utf-8') as f:
    f.write(content)

print("\n[DONE] All replacements complete")
