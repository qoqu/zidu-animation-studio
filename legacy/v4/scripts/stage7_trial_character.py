#!/usr/bin/env python3
"""
stage7_trial_character.py — 单角色试生成（决策 4 落地：单图 trial 流程）

用途：手动挑 1 个资产（如 C01）做单图试生成，验证 prompt + 资产风格是否过关。
不影响其他资产，但会用 breaker_state.json 累计成本。

用法：
  python stage7_trial_character.py <project> --asset C01
  python stage7_trial_character.py <project> --asset C01 --provider dry-run
  python stage7_trial_character.py <project> --asset C01 --reference-assets C01_v001
"""
from __future__ import annotations
from common import setup_utf8_stdout  # scripts/ 同目录（v1.1.10 注入已修，v2.1.0）  # GBK 保护 (PowerShell)

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import read_json, write_json, rel_display, utc_now  # noqa: E402
from image_provider import get_provider  # noqa: E402
from stage7_breaker import CircuitBreaker  # noqa: E402


# ════════════════════════════════════════════════════════════════
# 资产元数据查找
# ════════════════════════════════════════════════════════════════

def find_prompt_file(project: Path, asset: dict) -> Path | None:
    """
    找资产对应的 prompt 文件。
    优先用最新 version 的 file 字段；找不到则用约定路径。
    """
    versions = asset.get("versions", [])
    # 找 type=prompt 的最新 version
    prompt_versions = [v for v in versions if v.get("type") == "prompt"]
    if prompt_versions:
        latest = prompt_versions[-1]
        rel = latest.get("file", "")
        # 相对路径可能是 project 相对或 ROOT 相对
        candidate1 = project / rel
        if candidate1.exists():
            return candidate1
        # 尝试 ROOT 相对
        from common import ROOT
        candidate2 = ROOT / rel
        if candidate2.exists():
            return candidate2

    # 约定路径
    asset_id = asset["asset_id"]
    if asset["type"] == "character":
        return project / "prompts" / "formal_prompts" / f"{asset_id}_identity_sheet.md"
    if asset["type"] == "scene":
        return project / "prompts" / "formal_prompts" / f"{asset_id}_key_visual.md"
    if asset["type"] == "storyboard":
        return project / "prompts" / "formal_prompts" / f"{asset_id}_6panel.md"
    if asset["type"] == "shot":
        return project / "prompts" / "formal_prompts" / f"{asset_id}_visual.md"
    return None


def find_reference_images(
    project: Path, asset: dict, ref_ids: list[str]
) -> list[str]:
    """从 ref_ids 找已 approved 的图片 URL 列表（用于 i2i）"""
    manifest = read_json(project / "ctl" / "asset_manifest.json")
    ref_urls = []
    for ref_id in ref_ids:
        for a in manifest.get("assets", []):
            if a["asset_id"] == ref_id and a.get("status") == "approved":
                # 找最近一张 approved 的图
                for v in reversed(a.get("versions", [])):
                    if v.get("type") == "image":
                        f = v.get("file", "")
                        if f:
                            ref_urls.append(f"file://{project / f}")
                            break
    return ref_urls


def find_output_path(project: Path, asset: dict, version_num: int) -> Path:
    """计算输出图片路径"""
    asset_id = asset["asset_id"]
    type_dir_map = {
        "character": "character",
        "scene": "scene",
        "prop": "prop",
        "storyboard": "storyboard",
        "shot": "shot",
    }
    type_dir = type_dir_map.get(asset["type"], "other")

    # 文件名前缀
    name_map = {
        "character": "identity_sheet",
        "scene": "key_visual",
        "storyboard": "6panel",
        "shot": "visual",
    }
    prefix = name_map.get(asset["type"], "image")

    out_dir = project / "assets" / type_dir / asset_id
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir / f"{prefix}_v{version_num:03d}.png"


def next_version(asset: dict) -> int:
    """计算下一个版本号"""
    return len(asset.get("versions", [])) + 1


# ════════════════════════════════════════════════════════════════
# Provider Gate 检查
# ════════════════════════════════════════════════════════════════

def check_provider_gate(project: Path, provider_name: str) -> tuple[bool, str]:
    """
    检查 provider_gate 是否允许。
    dry-run 永远允许。
    其他 provider 要求 smoke_test_passed + approved_by_user。
    """
    gate_path = project / "ctl" / "provider_gate.json"
    if not gate_path.exists():
        return True, "no gate file"
    gate = read_json(gate_path)

    if provider_name == "dry-run":
        return True, "dry-run 永远允许"

    if not gate.get("approved_by_user"):
        return False, "approved_by_user=false"

    providers = gate.get("providers", [])
    provider_cfg = next((p for p in providers if p.get("name") == provider_name), None)
    if not provider_cfg:
        return False, f"provider '{provider_name}' 不在 provider_gate 中"
    if provider_cfg.get("status") != "smoke_test_passed":
        return False, f"provider '{provider_name}' 状态：{provider_cfg.get('status')}（需 smoke_test_passed）"

    if not gate.get("production_allowed"):
        return False, "production_allowed=false"

    return True, "passed"


# ════════════════════════════════════════════════════════════════
# 更新 manifest
# ════════════════════════════════════════════════════════════════

def record_version(
    project: Path,
    asset_id: str,
    version_num: int,
    image_path: Path,
    status: str,
    is_i2i: bool,
) -> dict:
    """在 manifest 中登记新版本"""
    manifest = read_json(project / "ctl" / "asset_manifest.json")
    for asset in manifest.get("assets", []):
        if asset["asset_id"] == asset_id:
            version = {
                "version_id": f"v{version_num:03d}",
                "file": rel_display(image_path),
                "type": "image",
                "status": status,
                "created_at": utc_now(),
                "is_i2i": is_i2i,
                "notes": "Generated by stage7_trial_character.py",
            }
            asset.setdefault("versions", []).append(version)
            if status == "approved":
                asset["status"] = "approved"
            elif status == "needs_user_review":
                asset["status"] = "needs_user_review"
            elif status == "rejected":
                # 不修改 asset.status（draft/needs_user_review 保持）
                pass
            write_json(project / "ctl" / "asset_manifest.json", manifest)
            return version
    raise ValueError(f"资产 {asset_id} 不在 manifest 中")


def update_pipeline_state(project: Path, new_stage: str, note: str) -> None:
    """更新 pipeline_state.current_stage"""
    state_path = project / "ctl" / "pipeline_state.json"
    if not state_path.exists():
        return
    state = read_json(state_path)
    state["current_stage"] = new_stage
    state["updated_at"] = utc_now()[:10]
    write_json(state_path, state)


# ════════════════════════════════════════════════════════════════
# 主函数
# ════════════════════════════════════════════════════════════════

def main() -> int:
    parser = argparse.ArgumentParser(description="单角色试生成（trial 流程）")
    parser.add_argument("project", help="项目目录")
    parser.add_argument("--asset", required=True, help="资产 ID，如 C01")
    parser.add_argument(
        "--provider",
        default="auto",
        help="Provider：auto / dashscope / dry-run（默认 auto）",
    )
    parser.add_argument(
        "--reference-assets",
        nargs="*",
        help="i2i 参考资产 ID 列表（决策 4 强化 i2i）",
    )
    parser.add_argument(
        "--size",
        default="1664*928",
        help="输出尺寸（默认 1664*928 16:9）",
    )
    parser.add_argument(
        "--bypass-gate",
        action="store_true",
        help="跳过 provider_gate 检查（仅用于本地调试）",
    )
    args = parser.parse_args()

    project = Path(args.project).resolve()
    if not project.exists():
        print(f"FAIL 项目目录不存在：{project}")
        return 1

    manifest = read_json(project / "ctl" / "asset_manifest.json")
    asset = next(
        (a for a in manifest.get("assets", []) if a["asset_id"] == args.asset),
        None,
    )
    if not asset:
        print(f"FAIL 资产 {args.asset} 不在 manifest 中")
        return 1

    # 1. 找 prompt 文件
    prompt_path = find_prompt_file(project, asset)
    if not prompt_path or not prompt_path.exists():
        print(f"FAIL 资产 {args.asset} 缺 prompt 文件，请先运行 compile_character_prompts.py")
        return 1
    prompt_text = prompt_path.read_text(encoding="utf-8")
    # 去掉 markdown 标记
    prompt_text = re.sub(r"```text\s*\n(.+?)```", r"\1", prompt_text, flags=re.DOTALL)
    prompt_text = re.sub(r"```.+?```", "", prompt_text, flags=re.DOTALL)
    prompt_text = prompt_text.strip()
    print(f"INFO 资产 {args.asset} prompt 长度：{len(prompt_text)} 字")

    # 2. 找参考图（i2i）
    ref_urls: list[str] = []
    if args.reference_assets:
        ref_urls = find_reference_images(project, asset, args.reference_assets)
        print(f"INFO i2i 参考图：{len(ref_urls)} 张")

    # 3. Provider gate
    provider = get_provider(args.provider)
    if not args.bypass_gate:
        ok, reason = check_provider_gate(project, provider.name)
        if not ok:
            print(f"BLOCKED provider_gate：{reason}")
            print("提示：可用 --bypass-gate 跳过（仅调试）")
            return 1

    # 4. 加载 breaker
    cb = CircuitBreaker.load(project) or CircuitBreaker()

    # 5. 生成
    print(f"INFO Provider: {provider.name} ({provider.model})")
    result = provider.generate(
        prompt_text, args.asset, size=args.size, reference_image_urls=ref_urls,
    )
    print(
        f"{'OK' if result.success else 'FAIL'} {result.asset_id} "
        f"duration={result.duration_seconds:.1f}s cost=RMB{result.cost_yuan:.2f}"
    )
    if not result.success:
        print(f"  错误：{result.error}")
        # 失败也记录到 breaker
        status = cb.check_batch([result])
        cb.save(project)
        return 1

    # 6. 保存图片（如果是 URL，先下载）
    image_path = find_output_path(project, asset, next_version(asset))
    if result.image_url and result.image_url.startswith("file://"):
        # dry-run 已经写到了 local_path
        local_src = Path(result.image_url.replace("file://", "", 1))
        if local_src != image_path:
            image_path.write_bytes(local_src.read_bytes())
    elif result.image_url and result.image_url.startswith("http"):
        # 真 API 路径：下载到本地
        import urllib.request
        with urllib.request.urlopen(result.image_url, timeout=60) as resp:
            image_path.write_bytes(resp.read())
    else:
        print(f"WARN 无法获取图片（image_url={result.image_url}），但成本已计入")
    print(f"OK 图片 → {rel_display(image_path)}")

    # 7. 登记 manifest
    version = record_version(
        project, args.asset, next_version(asset), image_path,
        status="needs_user_review", is_i2i=result.is_i2i,
    )
    print(f"OK manifest version: {version['version_id']} ({version['status']})")

    # 8. breaker check
    status = cb.check_batch([result])
    cb.save(project)
    if status.decision.value != "pass":
        print(f"{status.decision.value.upper()} {status.reason}")
    print(f"  Breaker: {cb.summary()}")

    # 9. 更新 pipeline state
    update_pipeline_state(project, "stage_6_image_generated", f"{args.asset} 试生成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
