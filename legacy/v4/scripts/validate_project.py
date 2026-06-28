from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import json
from pathlib import Path

from common import read_json, VALID_STATUSES


REQUIRED_FILES = [
    "source/source.md",
    "ctl/project_spec.json",
    "ctl/pipeline_state.json",
    "ctl/provider_gate.json",
    "ctl/asset_manifest.json",
]

# JSON Schema 校验：仅当 schemas/ 目录下存在对应 schema 时启用
SCHEMA_DIR = Path(__file__).resolve().parent.parent / "schemas"
SCHEMA_FILES = {
    "ctl/project_spec.json": "project_spec.schema.json",
    "ctl/pipeline_state.json": "pipeline_state.schema.json",
    "ctl/provider_gate.json": "provider_gate.schema.json",
    "ctl/asset_manifest.json": "asset_manifest.schema.json",
}


def _load_schema(name: str) -> dict | None:
    path = SCHEMA_DIR / name
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _validate_against_schema(data: dict, schema: dict, errors: list[str], label: str) -> None:
    try:
        import jsonschema
        jsonschema.validate(data, schema)
    except ImportError:
        # jsonschema 未装时跳过硬 schema 校验（不报错，不阻塞）
        return
    except jsonschema.ValidationError as e:
        path = "/".join(str(p) for p in e.absolute_path) or "(root)"
        errors.append(f"{label} schema 校验失败 [{path}]: {e.message}")
    except jsonschema.SchemaError as e:
        errors.append(f"{label} schema 定义自身错误: {e.message}")


def require(condition: bool, message: str, errors: list[str]) -> None:
    if not condition:
        errors.append(message)


def validate_project(project: Path) -> list[str]:
    errors: list[str] = []
    require(project.exists(), f"项目不存在：{project}", errors)
    if errors:
        return errors

    for rel in REQUIRED_FILES:
        require((project / rel).exists(), f"缺少文件：{rel}", errors)

    if errors:
        return errors

    # JSON Schema 硬校验（如可用）
    for rel, schema_name in SCHEMA_FILES.items():
        path = project / rel
        schema = _load_schema(schema_name)
        if schema is None:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            errors.append(f"{rel} 不是合法 JSON: {e}")
            continue
        _validate_against_schema(data, schema, errors, rel)

    spec = read_json(project / "ctl/project_spec.json")
    require(spec.get("project_id"), "project_spec.project_id 不能为空", errors)
    require(spec.get("title"), "project_spec.title 不能为空", errors)
    require(spec.get("status") in {"draft", "approved", "paused", "archived"}, "project_spec.status 非法", errors)
    require(spec.get("aspect_ratio") in {"16:9", "9:16", "1:1", "4:3"}, "project_spec.aspect_ratio 非法", errors)

    anchor = spec.get("style_anchor", {})
    if anchor.get("locked"):
        require(anchor.get("user_approved") is True, "style_anchor locked 但 user_approved 不为 true", errors)
        require(isinstance(anchor.get("test_shot_files"), list) and len(anchor["test_shot_files"]) > 0, "style_anchor locked 但 test_shot_files 为空", errors)
        require(bool(anchor.get("description")), "style_anchor locked 但 description 为空", errors)

    provider = read_json(project / "ctl/provider_gate.json")
    for key in ["image_generation_allowed", "video_generation_allowed", "production_allowed"]:
        require(isinstance(provider.get(key), bool), f"provider_gate.{key} 必须是 boolean", errors)
    if provider.get("production_allowed"):
        require(provider.get("approved_by_user") is True, "production_allowed=true 时 approved_by_user 必须为 true", errors)

    manifest = read_json(project / "ctl/asset_manifest.json")
    seen: set[str] = set()
    for item in manifest.get("assets", []):
        asset_id = item.get("asset_id")
        status = item.get("status")
        require(bool(asset_id), "asset_manifest 中存在空 asset_id", errors)
        require(asset_id not in seen, f"asset_id 重复：{asset_id}", errors)
        seen.add(asset_id)
        require(status in VALID_STATUSES, f"{asset_id} status 非法：{status}", errors)
        require(isinstance(item.get("versions"), list), f"{asset_id}.versions 必须是数组", errors)
        for version in item.get("versions", []):
            vstatus = version.get("status")
            rel_file = version.get("file")
            require(vstatus in VALID_STATUSES, f"{asset_id} version status 非法：{vstatus}", errors)
            require(bool(rel_file), f"{asset_id} version 缺少 file", errors)
            if rel_file and not (project / rel_file).exists():
                require(False, f"{asset_id} version 文件不存在：{rel_file}", errors)

    for item in manifest.get("assets", []):
        if item.get("status") == "approved":
            approved_versions = [v for v in item.get("versions", []) if v.get("status") == "approved"]
            require(bool(approved_versions), f"{item.get('asset_id')} approved 但没有 approved version", errors)

    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate required files and core gates for an Animation Studio project.")
    parser.add_argument("project")
    args = parser.parse_args()

    errors = validate_project(Path(args.project))
    if errors:
        for error in errors:
            print(f"FAIL {error}")
        return 1
    print(f"OK {args.project}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
