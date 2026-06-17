"""Stage 9 视频拼接（v3.0 / v2.1.0）
- 输入：6 段视频（v001.mp4） + 可选 cross-fade 转场
- 输出：master_30s.mp4（30s 主视频）
- 守门：视频数 == 6 + 分辨率一致 + provider_gate passed
- 质检①（CLIP 跨镜相似度）由 quality_check.py 单独跑
- 编码：默认 c copy（流复制，无重编码）；带转场走 filter_complex 重编码
"""
import sys
import argparse
import json
import subprocess
from pathlib import Path
from typing import List, Optional

# 脚本在 scripts/，sys.path 第一项即 scripts/，同目录 import 即可
from common import setup_utf8_stdout

setup_utf8_stdout()


def find_videos(project_dir: Path) -> List[Path]:
    """按 SH01-SH06 顺序找 6 段 v001.mp4"""
    base = project_dir / "assets" / "video"
    if not base.exists():
        raise FileNotFoundError(f"视频目录不存在：{base}")
    vids = sorted([p for p in base.rglob("v001.mp4")])
    return vids


def check_resolutions(videos: List[Path]) -> Optional[str]:
    """检查所有视频分辨率是否一致（h264 + 同分辨率才可 c copy）"""
    res = set()
    for v in videos:
        r = subprocess.run(
            ["ffmpeg", "-i", str(v), "-f", "null", "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace"
        )
        for line in r.stderr.split("\n"):
            if "Video:" in line and "Stream" in line:
                # 抓 "1286x716"
                import re
                m = re.search(r"(\d{2,4})x(\d{2,4})", line)
                if m:
                    res.add(f"{m.group(1)}x{m.group(2)}")
                    break
    if len(res) > 1:
        return f"分辨率不一致：{res}"
    return None


def check_provider_gate(project_dir: Path) -> bool:
    """读 pipeline_state.json / provider_gate.json 看是否解锁"""
    ctl = project_dir / "ctl"
    for fname in ["provider_gate.json", "pipeline_state.json"]:
        p = ctl / fname
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                # 多种状态字段兼容
                status = data.get("status") or data.get("provider_gate") or data.get("state", "")
                if status in ("passed", "approved", "unlocked", "complete"):
                    return True
            except Exception:
                pass
    return False


def write_concat_list(videos: List[Path], output_dir: Path) -> Path:
    """写 ffmpeg concat list（绝对路径，避开相对路径陷阱）"""
    list_file = output_dir / "_concat_list.txt"
    with open(list_file, "w", encoding="utf-8") as f:
        for v in videos:
            f.write(f"file '{v.absolute().as_posix()}'\n")
    return list_file


def concat_with_ffmpeg(list_file: Path, output_mp4: Path, transition: float = 0.0) -> int:
    """调 ffmpeg concat，transition=0 走 c copy，带转场走 filter_complex"""
    if transition <= 0:
        # 简单拼接（流复制）
        cmd = [
            "ffmpeg", "-y",
            "-f", "concat", "-safe", "0",
            "-i", str(list_file),
            "-c", "copy",
            str(output_mp4)
        ]
    else:
        # cross-fade 转场（filter_complex 模式）
        # 简化：默认不实现，因为 demo_ep01 不需要转场
        # 留 v3.0 v2.1.x 后续迭代
        raise NotImplementedError("cross-fade 转场留 v2.1.x 后续迭代，v2.1.0 不带")

    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode


def verify_output(output_mp4: Path) -> dict:
    """ffprobe 验证输出"""
    r = subprocess.run(
        ["ffmpeg", "-i", str(output_mp4), "-f", "null", "-"],
        capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    info = {"path": str(output_mp4), "size_mb": round(output_mp4.stat().st_size / 1024 / 1024, 2)}
    import re
    for line in r.stderr.split("\n"):
        if "Duration" in line:
            m = re.search(r"Duration: (\d{2}):(\d{2}):(\d{2})\.(\d{2})", line)
            if m:
                h, mi, s, cs = map(int, m.groups())
                info["duration_sec"] = h * 3600 + mi * 60 + s + cs / 100
        if "Stream" in line and "Video" in line and "wrapped" not in line:
            m = re.search(r"(\d{2,4})x(\d{2,4})", line)
            if m:
                info["resolution"] = f"{m.group(1)}x{m.group(2)}"
    return info


def main():
    parser = argparse.ArgumentParser(description="Stage 9 视频拼接")
    parser.add_argument("project_dir", help="项目目录，如 examples/demo_ep01")
    parser.add_argument("--transition", type=float, default=0.0, help="cross-fade 秒数（默认 0）")
    parser.add_argument("--skip-gate-check", action="store_true", help="跳过 provider_gate 检查")
    args = parser.parse_args()

    project_dir = Path(args.project_dir)
    output_dir = project_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"[Stage 9] 项目：{project_dir}")
    print(f"[Stage 9] 输出：{output_dir / 'master_30s.mp4'}")

    # 守门 1：provider_gate
    if not args.skip_gate_check:
        if not check_provider_gate(project_dir):
            print(f"❌ provider_gate 未解锁，请先跑 Stage 0-8")
            sys.exit(1)
        print(f"✓ provider_gate 已解锁")

    # 守门 2：找视频
    vids = find_videos(project_dir)
    if len(vids) != 6:
        print(f"❌ 视频数 {len(vids)} != 6，预期 6 段")
        sys.exit(1)
    print(f"✓ 找到 6 段视频：")
    for v in vids:
        print(f"    {v.relative_to(project_dir)}")

    # 守门 3：分辨率一致
    err = check_resolutions(vids)
    if err:
        print(f"❌ {err}")
        sys.exit(1)
    print(f"✓ 分辨率一致")

    # 写 concat list
    list_file = write_concat_list(vids, output_dir)
    print(f"✓ concat list 写入：{list_file.name}")

    # ffmpeg concat
    output_mp4 = output_dir / "master_30s.mp4"
    rc = concat_with_ffmpeg(list_file, output_mp4, transition=args.transition)
    if rc != 0:
        print(f"❌ ffmpeg 退出码 {rc}")
        sys.exit(1)
    print(f"✓ ffmpeg 拼接成功")

    # 验证
    info = verify_output(output_mp4)
    print(f"✓ 输出验证：")
    for k, v in info.items():
        print(f"    {k}: {v}")

    # 清理中间文件
    list_file.unlink()
    print(f"✓ 清理 {list_file.name}")

    # 写 qa 报告占位（实际 CLIP 跨镜相似度由 quality_check.py 跑）
    qa_placeholder = output_dir / "qa_stage9_concat.json"
    qa_placeholder.write_text(
        json.dumps({
            "stage": "stage_9_video_concat",
            "video_count": len(vids),
            "transition": args.transition,
            "output": info,
            "qa_clip_consistency": "pending (run scripts/quality_check.py)"
        }, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    print(f"✓ qa 报告占位：{qa_placeholder.name}")

    print(f"\n✅ Stage 9 完成：6 段 → {output_mp4.name}")


if __name__ == "__main__":
    main()
