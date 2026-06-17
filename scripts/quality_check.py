"""质量检查（D 嵌入 A 各阶段，v3.0 / v2.1.0）
- 阶段 ① SSIM 跨镜相似度（Stage 9 用）：抽每段视频中间帧，ffmpeg ssim 滤镜算相邻相似度
- 阶段 ② 字幕长度自检（Stage 10 用，留 v2.1.1）
- 阶段 ③ BPM 对齐（Stage 11 用，留 v2.1.2）
- 阶段 ④ 黑屏检测（Stage 12 用，留 v2.1.3）
- 阶段 ⑤ 清单完整性（Stage 13 用，留 v2.1.4）

设计原则：零新依赖（用 ffmpeg ssim 滤镜 + Pillow，不装 torch/transformers/open_clip）
"""
import sys
import json
import argparse
import subprocess
import tempfile
from pathlib import Path
from typing import List, Optional, Dict, Any

# 脚本在 scripts/，sys.path 第一项即 scripts/，同目录 import 即可
from common import setup_utf8_stdout

setup_utf8_stdout()


def extract_midframe(video: Path, output_dir: Path) -> Optional[Path]:
    """ffmpeg 抽中间帧（5s 视频抽 2.5s 帧），输出 jpg"""
    output_dir.mkdir(parents=True, exist_ok=True)
    out = output_dir / f"{video.parent.name}_midframe.jpg"
    # 取视频时长的一半
    r = subprocess.run(
        ["ffmpeg", "-y", "-i", str(video), "-ss", "2.5", "-vframes", "1", str(out)],
        capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    if r.returncode != 0 or not out.exists():
        return None
    return out


def ssim_pair(frame1: Path, frame2: Path) -> Optional[float]:
    """ffmpeg ssim 滤镜算两帧结构相似度，返回 0-1（1=完全一致）"""
    r = subprocess.run(
        [
            "ffmpeg", "-y",
            "-i", str(frame1),
            "-i", str(frame2),
            "-lavfi", "ssim",
            "-f", "null", "-"
        ],
        capture_output=True, text=True, encoding="utf-8", errors="replace"
    )
    # 输出形如："[Parsed_ssim_0 @ 0x..] SSIM Y:0.987 (12.0) U:0.999 (10.5) V:0.999 (10.5) All:0.991 (12.7)"
    for line in r.stderr.split("\n"):
        if "SSIM" in line and "All:" in line:
            import re
            m = re.search(r"All:([\d.]+)", line)
            if m:
                return float(m.group(1))
    return None


def check_clip_consistency(videos: List[Path], threshold_warn: float = 0.7) -> Dict[str, Any]:
    """阶段 ①：SSIM 跨镜相似度
    - 取每段视频中间帧
    - 算相邻两帧 SSIM（结构相似度，0-1）
    - 阈值 0.7（低于 WARN 不阻断）
    """
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        frames = []
        for v in videos:
            f = extract_midframe(v, tmp_dir)
            if f:
                frames.append((v, f))
            else:
                print(f"⚠ 抽帧失败：{v.name}")

        if len(frames) < 2:
            return {
                "stage": "①_clip_consistency",
                "method": "ffmpeg_ssim",
                "threshold": threshold_warn,
                "pairs": [],
                "avg_similarity": None,
                "warning_count": 0,
                "status": "INSUFFICIENT_FRAMES"
            }

        pairs = []
        warnings = 0
        sims = []
        for i in range(len(frames) - 1):
            (v1, f1), (v2, f2) = frames[i], frames[i+1]
            sim = ssim_pair(f1, f2)
            if sim is None:
                continue
            sims.append(sim)
            status = "PASS" if sim >= threshold_warn else "WARN"
            if status == "WARN":
                warnings += 1
            pairs.append({
                "from": v1.parent.name,
                "to": v2.parent.name,
                "similarity": round(sim, 4),
                "status": status
            })

        avg = sum(sims) / len(sims) if sims else None
        return {
            "stage": "①_clip_consistency",
            "method": "ffmpeg_ssim (YUV 加权结构相似度)",
            "threshold": threshold_warn,
            "pairs": pairs,
            "avg_similarity": round(avg, 4) if avg else None,
            "warning_count": warnings,
            "status": "PASS" if warnings == 0 else "WARN"
        }


def main():
    parser = argparse.ArgumentParser(description="质量检查（D 嵌入 A 各阶段）")
    parser.add_argument("--project-dir", required=True, help="项目目录")
    parser.add_argument("--check", default="clip_consistency", help="检查类型（默认 clip_consistency）")
    parser.add_argument("--threshold", type=float, default=0.7, help="WARN 阈值（默认 0.7）")
    parser.add_argument("--output", help="报告输出路径（默认 <project>/output/qa_<check>.json）")
    args = parser.parse_args()

    project_dir = Path(args.project_dir)
    output_dir = project_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.check == "clip_consistency":
        vids = sorted(project_dir.glob("assets/video/SH*/v001.mp4"))
        if not vids:
            print(f"❌ 没找到视频：{project_dir}/assets/video/SH*/v001.mp4")
            sys.exit(1)
        print(f"[质量检查 ①] SSIM 跨镜相似度（{len(vids)} 段视频，阈值 {args.threshold}）")
        result = check_clip_consistency(vids, threshold_warn=args.threshold)
    else:
        print(f"❌ 不支持的 check：{args.check}（v2.1.0 只实现 clip_consistency；其他留 v2.1.1-4）")
        sys.exit(1)

    # 输出
    out_path = Path(args.output) if args.output else output_dir / f"qa_{args.check}.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[结果] status={result['status']}")
    if result.get("avg_similarity") is not None:
        print(f"        avg_similarity={result['avg_similarity']}")
        print(f"        warning_count={result['warning_count']}")
    print(f"[输出] {out_path}")

    # 打印每对详情
    for p in result.get("pairs", []):
        marker = "✓" if p["status"] == "PASS" else "⚠"
        print(f"  {marker} {p['from']} → {p['to']}: {p['similarity']}")


if __name__ == "__main__":
    main()
