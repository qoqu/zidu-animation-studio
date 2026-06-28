from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate JSON syntax.")
    parser.add_argument("files", nargs="+", help="JSON files to validate")
    args = parser.parse_args()

    ok = True
    for raw in args.files:
        path = Path(raw)
        try:
            with path.open("r", encoding="utf-8") as f:
                json.load(f)
            print(f"OK {path}")
        except Exception as exc:
            ok = False
            print(f"FAIL {path}: {exc}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
