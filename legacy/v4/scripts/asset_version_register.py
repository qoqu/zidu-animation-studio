from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
from pathlib import Path

from common import VALID_STATUSES, read_json, utc_now, write_json


def main() -> int:
    parser = argparse.ArgumentParser(description="Register an asset version in ctl/asset_manifest.json.")
    parser.add_argument("project")
    parser.add_argument("--asset-id", required=True)
    parser.add_argument("--file", required=True, help="Path relative to project root")
    parser.add_argument("--type", required=True)
    parser.add_argument("--status", default="needs_user_review")
    parser.add_argument("--notes", default="")
    args = parser.parse_args()

    if args.status not in VALID_STATUSES:
        raise SystemExit(f"非法 status：{args.status}")

    project = Path(args.project)
    rel_file = args.file.replace("\\", "/")
    target_file = project / rel_file
    if not target_file.exists():
        raise SystemExit(f"资产文件不存在：{target_file}")

    manifest_path = project / "ctl/asset_manifest.json"
    manifest = read_json(manifest_path)
    for item in manifest.get("assets", []):
        if item.get("asset_id") == args.asset_id:
            versions = item.setdefault("versions", [])
            version_id = f"v{len(versions) + 1:03d}"
            versions.append({
                "version_id": version_id,
                "file": rel_file,
                "type": args.type,
                "status": args.status,
                "created_at": utc_now(),
                "notes": args.notes,
            })
            item["status"] = args.status
            write_json(manifest_path, manifest)
            print(f"REGISTERED {args.asset_id} {version_id}")
            return 0

    raise SystemExit(f"asset_id 不存在：{args.asset_id}")


if __name__ == "__main__":
    raise SystemExit(main())
