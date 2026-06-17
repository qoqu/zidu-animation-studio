#!/usr/bin/env python3
"""
feasibility_check.py — 薄包装（已迁移至 check_episode.py）
===========================================================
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
    """完全委托给 check_episode.py，传递相同参数"""
    cmd = [sys.executable, str(CHECKER)] + sys.argv[1:]
    print("[feasibility_check.py] 已迁移 → check_episode.py（规则集中在 episode_constraints.json）")
    sys.exit(subprocess.call(cmd))


if __name__ == "__main__":
    main()
