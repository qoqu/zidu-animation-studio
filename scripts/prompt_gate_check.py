from __future__ import annotations

import argparse
from pathlib import Path

from common import read_json


FORBIDDEN_PLACEHOLDERS = ["{source_excerpt}", "{approved_character_assets}", "{角色}", "{场景}", "{动作}"]


def main() -> int:
    parser = argparse.ArgumentParser(description="Check generated prompt files before provider use.")
    parser.add_argument("project")
    args = parser.parse_args()
    project = Path(args.project)

    manifest = read_json(project / "ctl/asset_manifest.json")
    approved_assets = {a["asset_id"] for a in manifest.get("assets", []) if a.get("status") == "approved"}
    prompt_files = list((project / "prompts").rglob("*.md"))
    if not prompt_files:
        print("BLOCKED no prompt files found")
        return 1

    errors: list[str] = []
    for path in prompt_files:
        text = path.read_text(encoding="utf-8")
        for token in FORBIDDEN_PLACEHOLDERS:
            if token in text:
                errors.append(f"{path}: 未替换模板占位符 {token}")
        if "approved_assets:" in text:
            listed = [x.strip() for x in text.split("approved_assets:", 1)[1].splitlines()[0].split(",") if x.strip()]
            missing = [x for x in listed if x not in approved_assets]
            if missing:
                errors.append(f"{path}: 引用了未 approved 的资产 {', '.join(missing)}")

    if errors:
        for error in errors:
            print(f"FAIL {error}")
        return 1
    print("OK Prompt Gate passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
