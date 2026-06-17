from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
from pathlib import Path

from common import read_json


def main() -> int:
    parser = argparse.ArgumentParser(description="Check provider gate before paid or external generation.")
    parser.add_argument("project")
    args = parser.parse_args()

    gate = read_json(Path(args.project) / "ctl/provider_gate.json")
    if not gate.get("production_allowed"):
        print("BLOCKED production_allowed=false")
        return 1
    if gate.get("approved_by_user") is not True:
        print("BLOCKED approved_by_user is not true")
        return 1

    providers = gate.get("providers", [])
    ready = [p for p in providers if p.get("status") == "smoke_test_passed"]
    if not ready:
        print("BLOCKED no provider has smoke_test_passed")
        return 1

    print("OK Provider Gate passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
