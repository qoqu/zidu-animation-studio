from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
from pathlib import Path

from common import rel_display, utc_now, write_json
from validate_project import validate_project


def main() -> int:
    parser = argparse.ArgumentParser(description="Create output/package_manifest.json for a project.")
    parser.add_argument("project")
    args = parser.parse_args()
    project = Path(args.project)

    errors = validate_project(project)
    files = [p for p in project.rglob("*") if p.is_file()]
    manifest = {
        "schema_version": "1.0.0",
        "project": str(project),
        "created_at": utc_now(),
        "validation_status": "failed" if errors else "passed",
        "validation_errors": errors,
        "files": [rel_display(p) for p in files if "output/package_manifest.json" not in str(p).replace("\\", "/")],
    }
    write_json(project / "output/package_manifest.json", manifest)
    if errors:
        print("PACKAGED with validation errors")
        for error in errors:
            print(f"FAIL {error}")
        return 1
    print(f"PACKAGED {project / 'output/package_manifest.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
