from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import shutil
from pathlib import Path

from common import ROOT, require_slug, read_json, write_json


def create_project(slug: str, title: str, output_root: str | Path, reuse_ok: bool = False) -> Path:
    """从 PROJECT_TEMPLATE 创建项目骨架并写入 project_id/title。

    参数:
        slug: 项目短名（字母+连字符）
        title: 项目中文标题
        output_root: 输出根目录
        reuse_ok: 若 True，项目已存在时复用（仅更新 project_spec.json）；
                  若 False（默认），已存在则报错退出。

    返回: 项目目录路径 (Path)
    """
    slug = require_slug(slug)
    template = ROOT / "PROJECT_TEMPLATE"
    target = Path(output_root) / slug

    if target.exists():
        if reuse_ok:
            print(f"[警告] 项目目录已存在，将复用: {target}")
        else:
            raise SystemExit(f"目标项目已存在：{target}")
    else:
        shutil.copytree(template, target)
        print(f"[创建] 项目骨架: {target}")

    spec_path = target / "ctl" / "project_spec.json"
    if spec_path.exists():
        spec = read_json(spec_path)
    else:
        spec = {}
    spec["project_id"] = slug
    spec["title"] = title
    write_json(spec_path, spec)
    print(f"[写入] project_spec.json: {spec_path}")

    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an Animation Studio project from PROJECT_TEMPLATE.")
    parser.add_argument("--slug", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--output-root", default=r"C:\Users\qoqu\zidu-animation")
    parser.add_argument(
        "--force", action="store_true",
        help="目标已存在时，先备份为 <slug>.bak-<时间戳> 再创建新项目",
    )
    parser.add_argument(
        "--reuse", action="store_true",
        help="目标已存在时复用（仅刷新 project_spec.json）",
    )
    args = parser.parse_args()

    if args.force and args.reuse:
        print("FAIL --force 和 --reuse 互斥")
        return 1

    # 传 --force 时调 create_project 前先备份
    if args.force:
        target = Path(args.output_root) / args.slug
        if target.exists():
            import datetime as _dt
            stamp = _dt.datetime.now().strftime("%Y%m%d-%H%M%S")
            backup = target.with_name(f"{target.name}.bak-{stamp}")
            print(f"[备份] 移动 {target} -> {backup}")
            shutil.move(str(target), str(backup))

    create_project(args.slug, args.title, args.output_root, reuse_ok=args.reuse)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
