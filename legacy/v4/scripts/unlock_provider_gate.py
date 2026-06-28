#!/usr/bin/env python3
"""
unlock_provider_gate.py — 解锁项目 provider gate

Phase 3 治本：orchestrator 应在 spec.status=approved 后自动解锁。
本工具是 orchestrator 的最小可执行版（手动调用），后续会被 orchestrator 取代。

行为：
  1. 读取 ctl/provider_gate.json
  2. 把 production_allowed/approved_by_user 置为 true
  3. 把 providers 状态从 dry_run 改为 smoke_test_passed
  4. 写回文件

安全约束：
  - 默认要求 DASHSCOPE_API_KEY 环境变量已设置
  - 重复解锁会打印当前状态
  - 不修改 ctl/pipeline_state.json（state machine 单独管理）

用法：
  python unlock_provider_gate.py <project_dir>
  python unlock_provider_gate.py <project_dir> --force  # 跳过 API key 检查
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json  # noqa: E402


def unlock(project: Path, force: bool = False) -> dict:
    gate_path = project / "ctl" / "provider_gate.json"
    if not gate_path.exists():
        raise SystemExit(f"provider_gate.json 不存在：{gate_path}")

    gate = read_json(gate_path)

    # 安全检查：DASHSCOPE_API_KEY 必须存在
    if not force:
        api_key = os.environ.get("DASHSCOPE_API_KEY", "")
        if not api_key:
            raise SystemExit(
                "DASHSCOPE_API_KEY 未设置。解锁前必须确认 API key 可用。"
                "如确认跳过 API key 检查（仅调试），加 --force。"
            )

    # 状态变更
    gate["production_allowed"] = True
    gate["approved_by_user"] = True
    for p in gate.get("providers", []):
        if p.get("status") == "dry_run":
            p["status"] = "smoke_test_passed"

    write_json(gate_path, gate)
    return gate


def main() -> int:
    parser = argparse.ArgumentParser(
        description="解锁 provider gate（Phase 3 治本：orchestrator 应自动调用）"
    )
    parser.add_argument("project", help="项目目录路径")
    parser.add_argument(
        "--force", action="store_true",
        help="跳过 DASHSCOPE_API_KEY 检查（仅调试）"
    )
    args = parser.parse_args()

    project = Path(args.project).resolve()
    if not project.exists():
        print(f"FAIL 项目目录不存在：{project}")
        return 1

    try:
        gate = unlock(project, force=args.force)
    except SystemExit as e:
        print(f"BLOCKED {e}")
        return 1

    print(f"OK 解锁 {project / 'ctl' / 'provider_gate.json'}")
    print(f"  production_allowed={gate.get('production_allowed')}")
    print(f"  approved_by_user={gate.get('approved_by_user')}")
    for p in gate.get("providers", []):
        print(f"  - {p['name']}: status={p.get('status')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
