#!/usr/bin/env python3
"""
fix_pronouns_v2.py - 全面修复漫剧剧本中的代词歧义

对每一集剧本，逐场景提取角色表，将所有 "她"/"他" 
替换为对应的角色实名。处理所有行类型：▲动作行、
对话行、叙事行、→悬念行、对话标注。

单人场景自动默认，多人场景用上下文追踪。
"""

import sys, os, re, argparse
from pathlib import Path


def _e():
    if sys.platform == "win32":
        try: sys.stdout.reconfigure(encoding="utf-8")
        except: pass


FEMALE = {"林晓琳", "沈婉清", "周颖", "小刘", "女秘书"}
MALE = {"萧景珩", "徐泽轩", "小陈", "男助理", "周叔", "林岚"}


def gender(c):
    return "f" if c in FEMALE else ("m" if c in MALE else "?")


def extract_chars(lines):
    for line in lines:
        m = re.match(r"^出场人物:\s*(.+)$", line.strip())
        if m:
            cleaned = re.sub(r"[（(][^）)]*[)）]", "", m.group(1))
            return [c.strip() for c in re.split(r"[,，、\s]+", cleaned) if c.strip() and len(c.strip()) >= 2]
    return []


def scan_names_in_line(line, chars):
    """扫描行中出现的角色名，返回第一个出现的位置"""
    hits = []
    for c in chars:
        i = line.find(c)
        if i != -1:
            hits.append((i, c))
    hits.sort()
    return [c for _, c in hits]


def fix_scene(header, body):
    lines = body.split("\n") if isinstance(body, str) else body
    chars = extract_chars(lines) if lines else []
    if not chars:
        return lines

    ff = [c for c in chars if gender(c) == "f"]
    mm = [c for c in chars if gender(c) == "m"]

    default_f = ff[0] if len(ff) == 1 else None
    default_m = mm[0] if len(mm) == 1 else None

    af, am = default_f, default_m
    lf, lm = default_f, default_m

    changes, result = [], []

    for line in lines:
        s = line.strip()
        orig = line

        # 跳过行
        if not s or s.startswith("#") or s.startswith("---") or s.startswith("==="):
            result.append(line); continue
        if re.match(r"^### 场景\d+", s) or re.match(r"^出场人物:", s) or re.match(r"^\[\d+\]", s):
            if re.match(r"^### 场景\d+", s):
                # 重置默认角色
                ff2 = [c for c in chars if gender(c) == "f"]
                mm2 = [c for c in chars if gender(c) == "m"]
                af, am = ff2[0] if len(ff2) == 1 else None, mm2[0] if len(mm2) == 1 else None
                lf, lm = af, am
            result.append(line); continue

        # 更新活动角色
        for c in scan_names_in_line(s, chars):
            g = gender(c)
            if g == "f": af, lf = c, c
            elif g == "m": am, lm = c, c

        # 提取说话者
        speaker = None
        sm = re.match(r"^([^\s▲→#\-*（(]+?)(?:\(([^)]*)\))?\s*$", s)
        if sm:
            n = sm.group(1).strip()
            if n in chars:
                speaker = n
                g = gender(n)
                if g == "f": af, lf = n, n
                elif g == "m": am, lm = n, n

        new_line = line

        # ─── 替换"她" ───
        if "她" in new_line and ff:
            target = None
            if speaker:
                if gender(speaker) == "f":
                    others = [x for x in ff if x != speaker]
                    target = others[0] if others else (af if af != speaker else None)
                else:
                    target = af or lf
            elif af:
                target = af
            elif lf:
                target = lf
            elif len(ff) == 1:
                target = ff[0]

            if target:
                t = new_line
                if "她的" in t: t = t.replace("她的", f"{target}的")
                if "她们" in t:
                    short = "和".join(ff[:2])
                    if len(ff) > 2: short += "等人"
                    t = t.replace("她们", short)
                if "她" in t and "她" not in target:
                    t = t.replace("她", target)
                if t != new_line:
                    if args.verbose: changes.append(f"    [她→{target}] {new_line.strip()[:50]}")
                    new_line = t

        # ─── 替换"他" ───
        if "他" in new_line and mm:
            target = None
            if speaker:
                if gender(speaker) == "m":
                    others = [x for x in mm if x != speaker]
                    target = others[0] if others else (am if am != speaker else am)
                else:
                    target = am or lm
            elif am:
                target = am
            elif lm:
                target = lm
            elif len(mm) == 1:
                target = mm[0]

            if target:
                t = new_line
                if "他的" in t: t = t.replace("他的", f"{target}的")
                if "他" in t and "他" not in target:
                    t = t.replace("他", target)
                if t != new_line:
                    if args.verbose: changes.append(f"    [他→{target}] {new_line.strip()[:50]}")
                    new_line = t

        result.append(new_line)

    return result, changes


def parse_and_fix(filepath):
    with open(filepath, "r", encoding="utf-8") as f:
        content = f.read()

    lines = content.split("\n")
    scene_headers = []
    for i, line in enumerate(lines):
        if re.match(r"^### 场景\d+", line.strip()):
            scene_headers.append(i)

    if not scene_headers:
        return content, [], content

    # 按场景拆分
    scenes = []
    for idx, sh in enumerate(scene_headers):
        end = scene_headers[idx + 1] if idx + 1 < len(scene_headers) else len(lines)
        scene_lines = lines[sh:end]
        scenes.append((lines[sh], scene_lines[1:]))

    # 修复每个场景
    new_lines = lines[:scene_headers[0]]  # 保留场景前的内容
    total_changes = 0

    for header_line, scene_lines in scenes:
        fixed, changes = fix_scene(header_line, scene_lines)
        new_lines.append(header_line)
        new_lines.extend(fixed)
        total_changes += len(changes)
        for c in changes:
            print(f"  {c}")

    new_content = "\n".join(new_lines)
    return new_content, total_changes, content


def main():
    global args
    _e()
    parser = argparse.ArgumentParser(description="全面修复剧本中的代词歧义（v2）")
    parser.add_argument("--project-dir", required=True, help="项目根目录路径")
    parser.add_argument("--verbose", "-v", action="store_true", help="显示替换详情")
    args = parser.parse_args()

    proj = Path(args.project_dir).resolve()
    ep_dir = proj / "episodes"
    if not ep_dir.is_dir():
        print(f"[FAIL] 未找到 episodes/: {ep_dir}"); return

    for f in sorted(ep_dir.glob("第*.md")):
        new_content, count, old_content = parse_and_fix(f)
        if count > 0:
            with open(f, "w", encoding="utf-8") as fh:
                fh.write(new_content)
            print(f"[修复] {f.name} - {count} 处替换")
        else:
            print(f"[跳过] {f.name} - 无变化")

    print("\n建议 re-run sync_from_scripts.py 更新元数据。")


if __name__ == "__main__":
    main()
