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

# ── 阿里云百炼可用模型清单 (2026-06-19 验证有额度) ──
# 任何需要调 LLM 或生图的脚本，必须从这个清单选，不能猜。
# 新增模型必须从百炼控制台验证额度后追加，并记录验证日期。
BailianModels = {
    # ── 图片生成 (qwen-image / wan-image 系列) ──
    "qwen-image-edit-max":              {"type": "i2i",  "tier": "edit",   "verified": "2026-06-19"},
    "qwen-image-edit-max-2026-01-16":   {"type": "i2i",  "tier": "edit",   "verified": "2026-06-19"},
    "qwen-image-edit-plus":             {"type": "i2i",  "tier": "edit",   "verified": "2026-06-19"},
    "qwen-image-edit":                  {"type": "i2i",  "tier": "edit",   "verified": "2026-06-19"},
    "qwen-image-edit-plus-2025-12-15":  {"type": "i2i",  "tier": "edit",   "verified": "2026-06-19"},
    "qwen-image-edit-plus-2025-10-30":  {"type": "i2i",  "tier": "edit",   "verified": "2026-06-19"},
    "qwen-image-2.0-pro":               {"type": "t2i",  "tier": "pro",    "verified": "2026-06-19"},
    "qwen-image-2.0-pro-2026-04-22":    {"type": "t2i",  "tier": "pro",    "verified": "2026-06-19"},
    "qwen-image-2.0-pro-2026-03-03":    {"type": "t2i",  "tier": "pro",    "verified": "2026-06-19"},
    "qwen-image-2.0":                   {"type": "t2i",  "tier": "std",    "verified": "2026-06-19"},
    "qwen-image-2.0-2026-03-03":        {"type": "t2i",  "tier": "std",    "verified": "2026-06-19"},
    "qwen-image-max":                   {"type": "t2i",  "tier": "max",    "verified": "2026-06-19"},
    "qwen-image-max-2025-12-30":        {"type": "t2i",  "tier": "max",    "verified": "2026-06-19"},
    "qwen-image-plus-2026-01-09":       {"type": "t2i",  "tier": "plus",   "verified": "2026-06-19"},
    "qwen-image-plus":                  {"type": "t2i",  "tier": "plus",   "verified": "2026-06-19"},
    "qwen-image":                       {"type": "t2i",  "tier": "std",    "verified": "2026-06-19"},
    # ── 图片生成 (通义 wan 系列) ──
    "z-image-turbo":                    {"type": "t2i",  "tier": "turbo",  "verified": "2026-06-19"},
    "wan2.6-t2i":                       {"type": "t2i",  "tier": "std",    "verified": "2026-06-19"},
    "wan2.5-t2i-preview":               {"type": "t2i",  "tier": "preview","verified": "2026-06-19"},
    "wan2.2-t2i-plus":                  {"type": "t2i",  "tier": "plus",   "verified": "2026-06-19"},
    "wan2.2-t2i-flash":                 {"type": "t2i",  "tier": "flash",  "verified": "2026-06-19"},
    "wanx2.1-t2i-plus":                 {"type": "t2i",  "tier": "legacy", "verified": "2026-06-19"},
    "wanx2.1-t2i-turbo":                {"type": "t2i",  "tier": "legacy", "verified": "2026-06-19"},
    "wanx-v1":                          {"type": "t2i",  "tier": "legacy", "verified": "2026-06-19"},
    "wan2.7-image":                     {"type": "t2i",  "tier": "std",    "verified": "2026-06-19"},
    "wan2.6-image":                     {"type": "t2i",  "tier": "std",    "verified": "2026-06-19"},
    "wan2.5-i2i-preview":               {"type": "i2i",  "tier": "preview","verified": "2026-06-19"},
    "wanx2.1-imageedit":                {"type": "i2i",  "tier": "legacy", "verified": "2026-06-19"},
    # ── 文本 LLM (qwen3.x / deepseek-v4) ──
    "qwen3.7-plus":                     {"type": "chat", "tier": "plus",   "verified": "2026-06-19"},
    "qwen3.7-plus-2026-05-26":          {"type": "chat", "tier": "plus",   "verified": "2026-06-19"},
    "qwen3.7-max":                      {"type": "chat", "tier": "max",    "verified": "2026-06-19"},
    "qwen3.7-max-2026-06-08":           {"type": "chat", "tier": "max",    "verified": "2026-06-19"},
    "qwen3.7-max-preview":              {"type": "chat", "tier": "max",    "verified": "2026-06-19"},
    "qwen3.7-max-2026-05-20":           {"type": "chat", "tier": "max",    "verified": "2026-06-19"},
    "qwen3.7-max-2026-05-17":           {"type": "chat", "tier": "max",    "verified": "2026-06-19"},
    "qwen3.6-plus-2026-04-02":          {"type": "chat", "tier": "plus",   "verified": "2026-06-19"},
    "qwen3.6-max-preview":              {"type": "chat", "tier": "max",    "verified": "2026-06-19"},
    "qwen3.6-flash":                    {"type": "chat", "tier": "flash",  "verified": "2026-06-19"},
    "qwen3.6-flash-2026-04-16":         {"type": "chat", "tier": "flash",  "verified": "2026-06-19"},
    "qwen3.6-27b":                      {"type": "chat", "tier": "std",    "verified": "2026-06-19"},
    "qwen3.6-35b-a3b":                  {"type": "chat", "tier": "std",    "verified": "2026-06-19"},
    "qwen3.6-plus":                     {"type": "chat", "tier": "plus",   "verified": "2026-06-19"},
    "qwen3.5-plus-2026-04-20":          {"type": "chat", "tier": "plus",   "verified": "2026-06-19"},
    "qwen3.5-plus-2026-02-15":          {"type": "chat", "tier": "plus",   "verified": "2026-06-19"},
    "qwen3.5-plus":                     {"type": "chat", "tier": "plus",   "verified": "2026-06-19"},
    "qwen3.5-27b":                      {"type": "chat", "tier": "std",    "verified": "2026-06-19"},
    "qwen3.5-35b-a3b":                  {"type": "chat", "tier": "std",    "verified": "2026-06-19"},
    "qwen3.5-122b-a10b":                {"type": "chat", "tier": "std",    "verified": "2026-06-19"},
    "qwen3.5-397b-a17b":                {"type": "chat", "tier": "max",    "verified": "2026-06-19"},
    "qwen3.5-flash":                    {"type": "chat", "tier": "flash",  "verified": "2026-06-19"},
    "qwen3.5-flash-2026-02-23":         {"type": "chat", "tier": "flash",  "verified": "2026-06-19"},
    "deepseek-v4-pro":                  {"type": "chat", "tier": "pro",    "verified": "2026-06-19"},
    "deepseek-v4-flash":                {"type": "chat", "tier": "flash",  "verified": "2026-06-19"},
}

def get_bailian_models_by_type(model_type: str) -> list[str]:
    """返回指定类型 (t2i / i2i) 的模型清单"""
    return [m for m, info in BailianModels.items() if info["type"] == model_type]

def is_bailian_model(model_name: str) -> bool:
    """检查模型名是否在已验证的百炼清单里"""
    return model_name in BailianModels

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


def get_episode_count(project_dir: str | Path) -> int:
    """从 source/episode_plan.md 中统计 ## Episode 标题个数，确定实际集数。
    这是单一日志入口：集数只在 stage 0.2 episode_plan.md 中定义，脚本不替它做主。
    """
    plan = Path(project_dir) / "source" / "episode_plan.md"
    if not plan.exists():
        return 10  # fallback：兼容无 episode_plan 的旧项目
    text = plan.read_text("utf-8", errors="replace")
    count = len(re.findall(r"^## Episode\s+\d+", text, re.MULTILINE))
    return max(count, 1)  # 至少 1 集


# ── 集号位宽规范 ──
# 集号格式化统一定入口：NN=01-99 两位宽，100+ 三位宽。
# 位置：文件名、ID 编号、表格列、报告行 —— 一律用 ep_pad()，禁散点写 :02d / .zfill(2)。
#
# 背景：项目初期 10-30 集 :02d 不出问题。100+ 集时第 100 集被排到第 10 集前（字典序），
#       文件名/资产 ID 排序乱套。ep_pad() 动态算位宽消除这个隐患。
#
# 用法：
#   from common import ep_pad
#   ep_pad(7, project_dir)          -> "07"   (10-99 集项目)
#   ep_pad(7, project_dir)          -> "007"  (100-999 集项目)
#   ep_pad(7)                       -> "07"   (兼容调用，按 99 集上限算)
def ep_pad(n: int, project_dir: str | Path | None = None) -> str:
    """集号补零到当前项目位宽。

    Args:
        n: 集号 (1-based)
        project_dir: 项目根目录；None 时按 99 集上限算（两位宽）

    Returns:
        补零后的字符串。10-99 集项目 → 两位宽，100-999 集 → 三位宽。
    """
    if project_dir is None:
        max_ep = 99
    else:
        max_ep = get_episode_count(project_dir)
    width = max(2, len(str(max_ep)))
    return str(n).zfill(width)
