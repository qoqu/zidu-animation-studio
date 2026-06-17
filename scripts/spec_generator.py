"""
spec_generator.py — 治理层 project_spec.json 生成器

扩展 init_project 的能力：
  1. 从 PROJECT_TEMPLATE 复制项目骨架（默认）
  2. 从已有 project 复制（--from <slug>）
  3. 填充 episode / aspect_ratio / style / model_selection 等字段
  4. 声明跨集 asset 继承（--inherit KEY=SLUG:ID）
  5. bump schema_version 1.2.0 → 1.3.0（增加 inherited_assets 字段）
  6. 写回前用 jsonschema 校验（如果库可用）

设计：
  - 复用 init_project.create_project 建骨架
  - 自身只负责 spec 字段填充 + 继承 + 校验
  - 与 init_project 的最小耦合：复用 create_project 即可

用法示例：

  # 从模板生成 demo_ep03
  python spec_generator.py --slug demo_ep03 --title "新项目" \\
      --total-episodes 10 --aspect-ratio 9:16

  # 跨集继承：demo_ep03 沿用 demo_ep01 的 C01/C02/S01
  python spec_generator.py --slug demo_ep03 --title "新项目" \\
      --from demo_ep01 \\
      --inherit character:C01=demo_ep01:C01 \\
      --inherit character:C02=demo_ep01:C02 \\
      --inherit scene:S01=demo_ep01:S01
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import json
import sys
from pathlib import Path

# 允许 scripts/ 同级目录互相 import
sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json, ROOT  # noqa: E402
from init_project import create_project  # noqa: E402


# ════════════════════════════════════════════════════════════════
# 常量
# ════════════════════════════════════════════════════════════════

# 加 inherited_assets 字段后，schema_version 需 bump
SCHEMA_VERSION = "1.3.0"

# --from <slug> 模式下要复制的文件（相对项目根）
COPY_FROM_EXISTING = [
    "source/source.md",
    # ctl/asset_manifest.json 不复制（路径是 git root 相对，复制后路径错位）
    # 跨集继承走 --inherit 参数 + inherit_assets.py
    # prompts/ 不复制（新项目从 source.md 重新生成）
]


# ════════════════════════════════════════════════════════════════
# 解析跨集继承
# ════════════════════════════════════════════════════════════════

VALID_INHERIT_KEYS = ("character", "scene", "prop", "storyboard", "shot")


def parse_inherit(spec: str) -> dict:
    """解析 --inherit KEY=SLUG:ID 格式

    例: --inherit character:C01=demo_ep01:C01
    返回: {
        asset_type, asset_id, from_project, from_asset_id,
        inherit_image, inherit_prompt, auto_approved
    }
    """
    if "=" not in spec:
        raise SystemExit(
            f"[--inherit] 格式错误: '{spec}'\n"
            f"  期望: --inherit <key>=<slug>:<id>\n"
            f"  例:   --inherit character:C01=demo_ep01:C01"
        )
    key_part, value_part = spec.split("=", 1)
    if ":" not in key_part:
        raise SystemExit(
            f"[--inherit] 左侧 key 格式错误: '{key_part}'\n"
            f"  期望: <type>:<id>，type ∈ {VALID_INHERIT_KEYS}"
        )
    asset_type, asset_id = key_part.split(":", 1)
    if asset_type not in VALID_INHERIT_KEYS:
        raise SystemExit(
            f"[--inherit] 不支持的资产类型: '{asset_type}'\n"
            f"  支持: {VALID_INHERIT_KEYS}"
        )
    if ":" not in value_part:
        raise SystemExit(
            f"[--inherit] 右侧 value 格式错误: '{value_part}'\n"
            f"  期望: <slug>:<id>，例 demo_ep01:C01"
        )
    from_project, from_asset_id = value_part.split(":", 1)
    return {
        "asset_type": asset_type.strip(),
        "asset_id": asset_id.strip(),
        "from_project": from_project.strip(),
        "from_asset_id": from_asset_id.strip(),
        # 默认三个标志全 True：沿用已 approved 的图、prompt、状态
        "inherit_image": True,
        "inherit_prompt": True,
        "auto_approved": True,
    }


# ════════════════════════════════════════════════════════════════
# 填充 spec
# ════════════════════════════════════════════════════════════════

def fill_spec(spec: dict, args, inherit_list: list[dict]) -> dict:
    """用 args 字段填充 spec 模板

    规则：
      - slug/title 写入顶层
      - episode/aspect_ratio/style/model_selection 按需填充
      - inherit_list 写入 inherited_assets 字段
    """
    # 必填
    spec["project_id"] = args.slug
    spec["title"] = args.title
    spec["schema_version"] = SCHEMA_VERSION

    # 顶层可选
    if args.aspect_ratio:
        if spec.get("aspect_ratio") and spec["aspect_ratio"] != args.aspect_ratio:
            print(f"[覆盖] aspect_ratio: {spec['aspect_ratio']} -> {args.aspect_ratio}")
        spec["aspect_ratio"] = args.aspect_ratio
    if args.language:
        spec["language"] = args.language
    if args.platform:
        spec["platform"] = args.platform

    # episode
    if args.total_episodes is not None:
        spec.setdefault("episode", {})
        spec["episode"]["total"] = args.total_episodes
    if args.default_duration is not None:
        spec.setdefault("episode", {})
        spec["episode"]["default_duration"] = args.default_duration
    if args.premium_duration is not None:
        spec.setdefault("episode", {})
        spec["episode"]["premium_duration"] = args.premium_duration

    # style
    if args.style_visual:
        spec.setdefault("style", {})
        spec["style"]["visual"] = args.style_visual
    if args.style_color:
        spec.setdefault("style", {})
        spec["style"]["color"] = args.style_color

    # model_selection
    if args.image_model:
        spec.setdefault("model_selection", {})
        spec["model_selection"]["image_model"] = args.image_model
    if args.video_model:
        spec.setdefault("model_selection", {})
        spec["model_selection"]["video_model"] = args.video_model

    # 跨集继承
    if inherit_list:
        spec["inherited_assets"] = inherit_list

    # 备注
    if args.notes:
        spec["notes"] = args.notes

    return spec


# ════════════════════════════════════════════════════════════════
# 复制已有 project 文件（--from 模式）
# ════════════════════════════════════════════════════════════════

def copy_from_existing(target: Path, from_slug: str, output_root: str) -> None:
    """从已有 project 复制部分文件到 target

    复制清单见 COPY_FROM_EXISTING。
    失败的文件（如 asset_manifest.json 不存在）跳过，不报错。
    """
    from inherit_assets import _resolve_source_project
    source_project = _resolve_source_project(from_slug, output_root)
    if source_project is None:
        print(f"[警告] 源项目不存在: {output_root}/{from_slug} 或 git repo examples/{from_slug}，跳过 --from 复制")
        return

    for rel in COPY_FROM_EXISTING:
        src = source_project / rel
        dst = target / rel
        if not src.exists():
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"[复制] {rel}  <-  {from_slug}/{rel}")


# ════════════════════════════════════════════════════════════════
# Schema 校验
# ════════════════════════════════════════════════════════════════

def validate_spec(spec: dict, schema_path: Path) -> None:
    """用 jsonschema 校验 spec 合法性

    jsonschema 未安装时跳过（仅警告），不阻塞流程。
    """
    try:
        import jsonschema
    except ImportError:
        print("[警告] jsonschema 未安装，跳过 schema 校验（pip install jsonschema）")
        return

    if not schema_path.exists():
        print(f"[警告] schema 文件不存在: {schema_path}，跳过校验")
        return

    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    try:
        jsonschema.validate(spec, schema)
        print(f"[校验] schema 校验通过 (schema_version={spec.get('schema_version')})")
    except jsonschema.ValidationError as e:
        raise SystemExit(
            f"[校验失败] {e.message}\n"
            f"  path: {'/'.join(str(p) for p in e.absolute_path)}\n"
            f"  提示: 用 --no-validate 跳过校验"
        )


# ════════════════════════════════════════════════════════════════
# 入口
# ════════════════════════════════════════════════════════════════

def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate project_spec.json with optional cross-episode asset inheritance.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  %(prog)s --slug demo_ep03 --title "新项目"
  %(prog)s --slug demo_ep03 --title "..." --from demo_ep01 \\
      --inherit character:C01=demo_ep01:C01 \\
      --inherit scene:S01=demo_ep01:S01
        """,
    )
    parser.add_argument("--slug", required=True, help="项目短名（字母+连字符）")
    parser.add_argument("--title", required=True, help="项目中文标题")
    parser.add_argument("--output-root", default=r"C:\Users\qoqu\zidu-animation",
                        help="项目输出根目录（默认 C:\\Users\\qoqu\\zidu-animation）")
    parser.add_argument("--reuse", action="store_true",
                        help="项目目录已存在时复用（仅更新 spec）")

    # 生成模式
    parser.add_argument("--from-template", action="store_true", default=True,
                        help="从 PROJECT_TEMPLATE 生成（默认）")
    parser.add_argument("--from", dest="from_slug",
                        help="从已有 project 复制 source/source.md 等文件")

    # 字段填充
    parser.add_argument("--total-episodes", type=int, help="总集数")
    parser.add_argument("--default-duration", type=int, help="常规集目标时长（秒）")
    parser.add_argument("--premium-duration", type=int, help="首集目标时长（秒）")
    parser.add_argument("--aspect-ratio", help="16:9 / 9:16 / 1:1 / 4:3")
    parser.add_argument("--language", help="zh-CN / en-US")
    parser.add_argument("--platform", help="douyin / kuaishou / youtube 等")
    parser.add_argument("--style-visual", help="visual 字段，如 'cinematic comic drama'")
    parser.add_argument("--style-color", help="color 字段，如 'low-saturation cool tone'")
    parser.add_argument("--image-model", help="图像模型，如 'qwen-image-max'")
    parser.add_argument("--video-model", help="视频模型")
    parser.add_argument("--notes", help="备注")

    # 跨集继承（可多次）
    parser.add_argument("--inherit", action="append", default=[], metavar="KEY=SLUG:ID",
                        help="跨集继承，例: --inherit character:C01=demo_ep01:C01")

    # 调试
    parser.add_argument("--no-validate", action="store_true", help="跳过 schema 校验")
    parser.add_argument("--dry-run", action="store_true", help="只打印不写盘")

    args = parser.parse_args()

    # 1. 创建/复用项目骨架
    if args.dry_run:
        print(f"[DRY-RUN] 将创建项目: {args.output_root}/{args.slug}")
    else:
        project_dir = create_project(args.slug, args.title, args.output_root, reuse_ok=args.reuse)

    # 2. --from 模式：复制文件
    if args.from_slug and not args.dry_run:
        copy_from_existing(project_dir, args.from_slug, args.output_root)

    # 3. 解析 --inherit
    inherit_list = [parse_inherit(s) for s in args.inherit]
    if inherit_list and not args.dry_run:
        print(f"[继承] {len(inherit_list)} 个跨集资产:")
        for inh in inherit_list:
            print(f"   - {inh['asset_type']}:{inh['asset_id']} <- "
                  f"{inh['from_project']}:{inh['from_asset_id']}")

    # 4. 加载模板 spec 并填充
    if args.dry_run:
        spec = {
            "schema_version": SCHEMA_VERSION,
            "project_id": args.slug,
            "title": args.title,
        }
    else:
        spec_path = project_dir / "ctl" / "project_spec.json"
        spec = read_json(spec_path)
    spec = fill_spec(spec, args, inherit_list)

    # 5. 校验
    if not args.no_validate and not args.dry_run:
        schema_path = ROOT / "schemas" / "project_spec.schema.json"
        validate_spec(spec, schema_path)

    # 6. 写回
    if args.dry_run:
        print("[DRY-RUN] 生成的 spec:")
        print(json.dumps(spec, ensure_ascii=False, indent=2))
    else:
        write_json(spec_path, spec)
        print(f"[写入] project_spec.json (schema_version={spec['schema_version']})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
