#!/usr/bin/env python3
"""
validate_scene.py — 薄包装（已迁移至 check_episode.py）
=========================================================
所有规则已合并到 scripts/check_episode.py + rules/episode_constraints.json
此文件保留以保持旧调用兼容，内部委托 check_episode.py 执行。

v1.1: 2026-06-12 — 规则合并完成，此文件仅作转发层。
"""

import sys, subprocess
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
CHECKER = SCRIPT_DIR / "check_episode.py"


def main():
    args = sys.argv[1:]
    # 旧接口 --ep 3 → check_episode.py target
    target = None
    rest = []
    i = 0
    while i < len(args):
        if args[i] == "--ep":
            i += 1
            if i < len(args):
                target = f"--ep{int(args[i]):0>2d}"
            i += 1
            continue
        if args[i] == "--fix":
            rest.append("--auto-fix")
        else:
            rest.append(args[i])
        i += 1

    if target:
        cmd = [sys.executable, str(CHECKER), target] + rest
    else:
        cmd = [sys.executable, str(CHECKER), "--scan", "."] + rest

    print("[validate_scene.py] 已迁移 → check_episode.py（规则集中在 episode_constraints.json）")
    sys.exit(subprocess.call(cmd))


if __name__ == "__main__":
    main()
