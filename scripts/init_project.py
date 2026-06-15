from __future__ import annotations

import argparse
import shutil
from pathlib import Path

from common import ROOT, require_slug, read_json, write_json


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an Animation Studio project from PROJECT_TEMPLATE.")
    parser.add_argument("--slug", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--output-root", default=str(ROOT.parent.parent / "projects"))
    args = parser.parse_args()

    slug = require_slug(args.slug)
    template = ROOT / "PROJECT_TEMPLATE"
    target = Path(args.output_root) / slug
    if target.exists():
        raise SystemExit(f"目标项目已存在：{target}")

    shutil.copytree(template, target)
    spec_path = target / "ctl" / "project_spec.json"
    spec = read_json(spec_path)
    spec["project_id"] = slug
    spec["title"] = args.title
    write_json(spec_path, spec)

    print(f"CREATED {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
