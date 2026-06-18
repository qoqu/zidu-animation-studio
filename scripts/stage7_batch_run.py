#!/usr/bin/env python3
"""
stage7_batch_run.py — 批量生成 + 三重熔断（决策 3 + 4 集成）

扫描 manifest 中所有 approved 资产的 prompt，按 batch_size 分批生成。
每 batch 后调用 breaker.check_batch()：
  - PASS: 继续
  - TRIP: 停止
  - ESCALATE: 标记该资产重做，继续

用法：
  python stage7_batch_run.py <project>
  python stage7_batch_run.py <project> --batch-size 3 --type character
  python stage7_batch_run.py <project> --dry-run  # 不真发请求
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json, rel_display, utc_now  # noqa: E402
from image_provider import get_provider, DryRunProvider  # noqa: E402
from stage7_breaker import CircuitBreaker  # noqa: E402
from stage7_trial_character import (  # noqa: E402
    find_prompt_file,
    find_reference_images,
    find_output_path,
    next_version,
    check_provider_gate,
    update_pipeline_state,
    record_version,
)


# ════════════════════════════════════════════════════════════════
# 扫描待生成资产
# ════════════════════════════════════════════════════════════════

def _is_real_image_version(v: dict) -> bool:
    """
    判断 version 是否为"真正"已生成的图像。
    治本修复：SB01 的 v002 是结构化 JSON（6panel.json）被错标 type=image，
    用 .json 后缀过滤掉这类伪 image。
    """
    if v.get("type") != "image":
        return False
    f = (v.get("file") or "").lower()
    return f.endswith((".png", ".jpg", ".jpeg", ".webp", ".bmp"))


def collect_pending_assets(
    manifest: dict, asset_type: str | list[str] | None, include_review: bool
) -> list[dict]:
    """
    收集需要生成的资产列表。
    优先级：needs_user_review（有 prompt 但没图） > approved

    asset_type 接受：None（全部）/ str（单类型）/ list[str]（多类型）
    """
    if isinstance(asset_type, str):
        type_filter = {asset_type}
    elif asset_type:
        type_filter = set(asset_type)
    else:
        type_filter = None

    pending = []
    for asset in manifest.get("assets", []):
        if type_filter and asset["type"] not in type_filter:
            continue

        # 是否有 image version（用 _is_real_image_version 过滤 JSON 等伪图）
        has_image = any(_is_real_image_version(v) for v in asset.get("versions", []))

        if has_image and not include_review:
            # 已生成过，跳过
            continue

        # 是否有 prompt
        prompt_path = find_prompt_file_for_asset(asset)
        if not prompt_path:
            continue

        pending.append(asset)
    return pending


def find_prompt_file_for_asset(asset: dict) -> Path | None:
    """不依赖 project 的简化版（用约定路径）"""
    asset_id = asset["asset_id"]
    # 用 versions 里的 prompt file 找
    for v in reversed(asset.get("versions", [])):
        if v.get("type") == "prompt" and v.get("file"):
            f = Path(v["file"])
            if f.exists():
                return f
            # 尝试在 project 下找
            if not f.is_absolute():
                for proj in [Path("examples/demo_ep01"), Path(".")]:
                    cand = proj / f
                    if cand.exists():
                        return cand
    return None


# ════════════════════════════════════════════════════════════════
# 主流程
# ════════════════════════════════════════════════════════════════

def main() -> int:
    parser = argparse.ArgumentParser(
        description="批量生成 + 三重熔断（决策 3+4 集成）"
    )
    parser.add_argument("project", help="项目目录")
    parser.add_argument(
        "--batch-size", type=int, default=3,
        help="每批生成数（默认 3）",
    )
    parser.add_argument(
        "--type",
        nargs="+",
        choices=["character", "scene", "prop", "storyboard", "shot"],
        help="限定资产类型（可多选：--type character scene prop）",
    )
    parser.add_argument(
        "--include-review",
        action="store_true",
        help="包括已生成过 image 的资产（强制重做）",
    )
    parser.add_argument(
        "--provider",
        default="auto",
        help="Provider：auto / dashscope / dry-run",
    )
    parser.add_argument(
        "--bypass-gate",
        action="store_true",
        help="跳过 provider_gate 检查（仅调试）",
    )
    parser.add_argument(
        "--size", default="1664*928", help="输出尺寸",
    )
    parser.add_argument(
        "--max-batches", type=int, default=20,
        help="最大批次数（防御性）",
    )
    args = parser.parse_args()

    project = Path(args.project).resolve()
    if not project.exists():
        print(f"FAIL 项目目录不存在：{project}")
        return 1

    manifest = read_json(project / "ctl" / "asset_manifest.json")
    pending = collect_pending_assets(manifest, args.type, args.include_review)
    if not pending:
        print("OK 无待生成资产（全部已生成过）")
        return 0

    print(f"INFO 待生成：{len(pending)} 个资产")
    for a in pending:
        print(f"  - {a['asset_id']} {a['type']} {a['status']} {a['name']}")

    # Provider
    provider = get_provider(args.provider)
    if not args.bypass_gate:
        ok, reason = check_provider_gate(project, provider.name)
        if not ok:
            print(f"BLOCKED provider_gate：{reason}")
            return 1
    print(f"INFO Provider: {provider.name} ({provider.model}) cost=RMB{provider.cost_per_call}/张")

    # Breaker
    cb = CircuitBreaker.load(project) or CircuitBreaker()
    print(f"INFO {cb.summary()}")

    # 分批
    escalated_assets: list[str] = []
    generated = 0
    failed = 0
    skipped = 0

    for batch_idx in range(args.max_batches):
        start = batch_idx * args.batch_size
        end = start + args.batch_size
        batch = pending[start:end]
        if not batch:
            break

        print(f"\n── Batch {batch_idx + 1} ({len(batch)} 个) ──")
        results = []
        for asset in batch:
            prompt_path = find_prompt_file(project, asset)
            if not prompt_path or not prompt_path.exists():
                print(f"  SKIP {asset['asset_id']}（缺 prompt）")
                skipped += 1
                continue
            prompt_text = prompt_path.read_text(encoding="utf-8")
            # 清理 markdown
            prompt_text = re.sub(r"```text\s*\n(.+?)```", r"\1", prompt_text, flags=re.DOTALL)
            prompt_text = re.sub(r"```.+?```", "", prompt_text, flags=re.DOTALL)
            prompt_text = prompt_text.strip()

            # i2i 参考图
            ref_urls = find_reference_images(project, asset, asset.get("i2i_refs", []))

            result = provider.generate(
                prompt_text, asset["asset_id"],
                size=args.size, reference_image_urls=ref_urls,
            )
            results.append(result)

            tag = "OK" if result.success else "FAIL"
            i2i_tag = " [i2i]" if result.is_i2i else ""
            print(
                f"  {tag} {result.asset_id} "
                f"duration={result.duration_seconds:.1f}s "
                f"cost=RMB{result.cost_yuan:.2f}{i2i_tag}"
            )
            if not result.success:
                print(f"    错误：{result.error}")
                failed += 1
                continue

            # 保存图片
            image_path = find_output_path(project, asset, next_version(asset))
            if result.image_url and result.image_url.startswith("file://"):
                local_src = Path(result.image_url.replace("file://", "", 1))
                if local_src != image_path:
                    image_path.write_bytes(local_src.read_bytes())
            elif result.image_url and result.image_url.startswith("http"):
                import urllib.request
                with urllib.request.urlopen(result.image_url, timeout=60) as resp:
                    image_path.write_bytes(resp.read())

            # 登记
            record_version(
                project, asset["asset_id"], next_version(asset), image_path,
                status="needs_user_review", is_i2i=result.is_i2i,
            )
            generated += 1

        # Breaker 检查
        if results:
            status = cb.check_batch(results)
            print(
                f"  Breaker: {status.decision.value.upper()} | "
                f"reject={status.reject_rate:.1%} cost=RMB{status.cost_yuan:.2f} | "
                f"{status.reason}"
            )
            if status.decision.value == "trip":
                print("  ⛔ 熔断，停止批量")
                break
            if status.decision.value == "escalate" and status.asset_id:
                escalated_assets.append(status.asset_id)
                print(f"  ⚠️ 资产 {status.asset_id} 升级为重做候选")

    # 保存 breaker
    cb.save(project)
    print(f"\n────── 汇总 ──────")
    print(f"生成成功：{generated}")
    print(f"生成失败：{failed}")
    print(f"跳过：{skipped}")
    print(f"升级资产：{escalated_assets or '无'}")
    print(cb.summary())
    update_pipeline_state(project, "stage_6_image_generated", f"batch {generated} ok, {failed} fail")
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
