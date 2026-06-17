from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any


def setup_utf8_stdout() -> None:
    """强制 stdout/stderr 用 UTF-8 编码。

    PowerShell 默认 GBK 会让 print('中文') 报 UnicodeEncodeError。
    在 Windows 上 sys.stdout.reconfigure() 是唯一可控的修法（环境变量 PYTHONIOENCODING 在某些场景不生效）。

    用法（在其他脚本里）：
        from scripts.common import setup_utf8_stdout
        # 模块级 import 即触发，无需显式调用
    """
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        # Python < 3.7 / 非标准流 / 已被 subprocess 包装等情况
        pass


# 模块级副作用：import common 立即触发 UTF-8 stdout 保护
setup_utf8_stdout()


ROOT = Path(__file__).resolve().parents[1]
VALID_STATUSES = {"draft", "needs_user_review", "approved", "rejected", "deprecated"}

# ── 加载约束数据 ──
DEFAULT_RULES = ROOT / "rules" / "episode_constraints.json"


def _load_constraints(path: str | Path | None = None) -> dict:
    p = Path(path) if path else DEFAULT_RULES
    return json.loads(p.read_text("utf-8"))


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def require_slug(value: str) -> str:
    if not re.match(r"^[a-zA-Z0-9_-]+$", value):
        raise SystemExit("slug 只能包含字母、数字、下划线和连字符")
    return value


def is_paywall_episode(
    ep_num: int,
    design: dict | None = None,
    constraints_path: str | Path | None = None,
) -> tuple[bool, list[dict]]:
    """
    ========== 付费集判定器 ==========

    基于设计文件的显式标记判定。不靠集数自动判——第几集收钱由编剧根据剧情拐点决定。

    判定规则（全部基于 design 标记）：
      1. hook_gate — design.has_paywall == true（主判定条件）
      2. big_moment_gate — design.has_big_moment == true（辅助）
      3. act_boundary_gate — design.is_act_boundary == true（辅助）

    返回值:
      (is_paywall: bool, reasons: list[dict])
      每个 reason = {"id": str, "label": str, "matched": bool, "detail": str}
    """
    data = _load_constraints(constraints_path)
    paywall = data.get("paywall_rules", {})
    if not paywall.get("enabled", True):
        return False, []

    criteria = paywall.get("criteria", [])
    reasons: list[dict] = []

    for c in criteria:
        cid = c["id"]
        label = c.get("label", cid)
        matched = False
        detail = ""

        if cid == "hook_gate" and design:
            matched = design.get("has_paywall", False)
            detail = f"has_paywall={'true' if matched else 'false'}"

        elif cid == "big_moment_gate" and design:
            matched = design.get("has_big_moment", False)
            detail = f"has_big_moment={'true' if matched else 'false'}"

        elif cid == "act_boundary_gate" and design:
            matched = design.get("is_act_boundary", False)
            detail = f"is_act_boundary={'true' if matched else 'false'}"

        else:
            detail = f"design={design is not None}, 无需匹配或条件不满足"

        reasons.append({
            "id": cid,
            "label": label,
            "matched": matched,
            "detail": detail,
        })

    is_paywall = any(r["matched"] for r in reasons)
    return is_paywall, reasons


def rel_display(path: Path) -> str:
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def utc_now() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def find_git_root(start: Path) -> Path | None:
    """从 start 向上找 .git 目录,返回 git root;找不到返回 None."""
    cur = Path(start).resolve()
    if cur.is_file():
        cur = cur.parent
    for _ in range(10):  # 最多 10 层,避免无限循环
        if (cur / ".git").exists():
            return cur
        if cur.parent == cur:
            return None
        cur = cur.parent
    return None
