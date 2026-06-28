#!/usr/bin/env python3
"""
stage10_subtitle_burn.py — 字幕烧入 (v3.0)

功能：
  1. 读 source/subtitles.md 解析每个 shot 的字幕
  2. 对每个有字幕的 shot 调 FFmpeg：
     - 烧字幕版 MP4（drawtext 硬字幕，1280x720）
     - 同名 .srt 文件（软字幕，可外挂）
  3. 4 版全覆盖（master/抖音/B站/Shorts）：
     - master: 原始 1280x720，带字幕
     - 抖音/Shorts: 9:16 竖屏，1080x1920，中心裁切
     - B站: 16:9 横屏，1920x1080

用法：
  python stage10_subtitle_burn.py <project> --only SH01_01   # 只跑 SH01_01
  python stage10_subtitle_burn.py <project> --all-shots       # 跑所有有字幕的 shot
  python stage10_subtitle_burn.py <project> --variants        # 同时生成 4 版

输出：
  output/<project_id>/subtitled/<shot_id>_master.mp4
  output/<project_id>/subtitled/<shot_id>_douyin.mp4
  output/<project_id>/subtitled/<shot_id>_bilibili.mp4
  output/<project_id>/subtitled/<shot_id>_shorts.mp4
  output/<project_id>/subtitled/<shot_id>.srt
"""
from __future__ import annotations
import argparse
import re
import subprocess
import sys
from pathlib import Path

# 强制 UTF-8 stdout (解决 Windows GBK 问题) - v1.1.10 注入规则
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent))


SUBTITLE_SECTION_RE = re.compile(
    r"##\s+(SH\d+_\d+)\s+[—\-]\s+(.+?)\n(.*?)(?=\n##\s+|\Z)",
    re.DOTALL,
)
# 匹配 "1\n00:00:00,000 --> 00:00:05,000\n字幕文本"（SRT 风格块）
SRT_BLOCK_RE = re.compile(
    r"(\d+)\s*\n(\d{2}:\d{2}:\d{2},\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2},\d{3})\s*\n(.+?)(?=\n\n|\n```|\Z)",
    re.DOTALL,
)


def parse_subtitles_md(md_path: Path) -> dict[str, list[dict]]:
    """
    解析 subtitles.md，返回 {shot_id: [(start_ms, end_ms, text), ...]}
    """
    if not md_path.exists():
        return {}
    text = md_path.read_text(encoding="utf-8")
    result = {}
    for section_match in SUBTITLE_SECTION_RE.finditer(text):
        shot_id = section_match.group(1)
        body = section_match.group(3)
        cues = []
        for srt in SRT_BLOCK_RE.finditer(body):
            start_ms = _srt_time_to_ms(srt.group(2))
            end_ms = _srt_time_to_ms(srt.group(3))
            cue_text = srt.group(4).strip()
            if cue_text:
                cues.append({"start_ms": start_ms, "end_ms": end_ms, "text": cue_text})
        if cues:
            result[shot_id] = cues
    return result


def _srt_time_to_ms(t: str) -> int:
    """00:00:00,000 → 毫秒"""
    h, m, s_ms = t.split(":")
    s, ms = s_ms.split(",")
    return int(h) * 3600_000 + int(m) * 60_000 + int(s) * 1000 + int(ms)


def _ms_to_srt_time(ms: int) -> str:
    """毫秒 → 00:00:00,000"""
    h = ms // 3600_000
    ms %= 3600_000
    m = ms // 60_000
    ms %= 60_000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _ms_to_ffmpeg_time(ms: int) -> str:
    """毫秒 → 秒数 (避开 ffmpeg 滤镜冒号分隔符问题)"""
    return f"{ms / 1000.0:.3f}"


def _build_drawtext_filter(cues: list[dict], video_w: int = 1280, video_h: int = 720) -> str:
    """
    构建 FFmpeg drawtext 滤镜链。
    cues: [{"start_ms": 0, "end_ms": 5000, "text": "..."}, ...]
    字体: msyh.ttc, 字号 48, 白色文字 + 黑色描边, 底部居中距底 60px
    """
    font_path = "C\\:/Windows/Fonts/msyh.ttc"
    fontsize = 48
    margin_bottom = 60
    chain = []
    for cue in cues:
        start = _ms_to_ffmpeg_time(cue["start_ms"])
        end = _ms_to_ffmpeg_time(cue["end_ms"])
        # FFmpeg drawtext 转义：单引号 → '\\''  ; 冒号 → '\\:' (Windows)
        text_escaped = cue["text"].replace("'", "\\'").replace(":", "\\:").replace("\\", "\\\\")
        chain.append(
            f"drawtext=fontfile='{font_path}':text='{text_escaped}':"
            f"fontsize={fontsize}:fontcolor=white:borderw=2:bordercolor=black:"
            f"x=(w-text_w)/2:y=h-{margin_bottom}-text_h:"
            f"enable='between(t\\,{start}\\,{end})'"
        )
    return ",".join(chain)


def _build_srt_content(cues: list[dict]) -> str:
    """生成 SRT 文件内容"""
    lines = []
    for i, cue in enumerate(cues, 1):
        lines.append(str(i))
        lines.append(f"{_ms_to_srt_time(cue['start_ms'])} --> {_ms_to_srt_time(cue['end_ms'])}")
        lines.append(cue["text"])
        lines.append("")
    return "\n".join(lines)


def burn_subtitle(
    input_video: Path,
    output_video: Path,
    cues: list[dict],
    variant: str = "master",
) -> bool:
    """
    调用 FFmpeg 烧字幕。
    variant: master (1280x720), douyin (1080x1920 9:16), bilibili (1920x1080), shorts (1080x1920)
    """
    if not input_video.exists():
        print(f"  FAIL 输入视频不存在: {input_video}")
        return False

    output_video.parent.mkdir(parents=True, exist_ok=True)

    drawtext = _build_drawtext_filter(cues)

    # variant 对应的视频滤镜
    if variant == "master":
        vf = drawtext  # 1280x720 不变
    elif variant == "douyin" or variant == "shorts":
        # 9:16 竖屏：scale + crop 中心 1080x1920
        vf = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,{drawtext}"
    elif variant == "bilibili":
        vf = f"scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,{drawtext}"
    else:
        print(f"  FAIL 未知 variant: {variant}")
        return False

    cmd = [
        "ffmpeg", "-y", "-i", str(input_video),
        "-vf", vf,
        "-c:v", "libx264", "-crf", "18", "-preset", "fast",
        "-c:a", "aac", "-b:a", "128k",
        "-movflags", "+faststart",
        str(output_video),
    ]
    print(f"  → {output_video.name} ({variant})")
    result = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        print(f"  FAIL ffmpeg 退出码 {result.returncode}")
        # 输出最后几行 stderr 便于诊断
        stderr_tail = "\n".join(result.stderr.splitlines()[-10:])
        print(f"  stderr (tail):\n{stderr_tail}")
        return False
    return True


def write_srt(cues: list[dict], srt_path: Path) -> None:
    """写 srt 文件"""
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    srt_path.write_text(_build_srt_content(cues), encoding="utf-8")
    print(f"  → {srt_path.name} (srt)")


def main() -> int:
    parser = argparse.ArgumentParser(description="Stage 10: 字幕烧入 (v3.0)")
    parser.add_argument("project", help="项目目录")
    parser.add_argument("--only", help="只跑指定 shot (逗号分隔, 例 SH01_01,SH02_01)")
    parser.add_argument("--all-shots", action="store_true", help="跑所有有字幕的 shot")
    parser.add_argument("--variants", action="store_true", help="生成 4 版 (master/抖音/B站/Shorts)")
    parser.add_argument("--subtitles", help="subtitles.md 路径 (默认 source/subtitles.md)")
    args = parser.parse_args()

    project = Path(args.project).resolve()
    if not project.exists():
        print(f"FAIL 项目目录不存在: {project}")
        return 1

    subtitles_path = Path(args.subtitles) if args.subtitles else project / "source" / "subtitles.md"
    if not subtitles_path.exists():
        print(f"FAIL subtitles.md 不存在: {subtitles_path}")
        return 1

    subtitles = parse_subtitles_md(subtitles_path)
    if not subtitles:
        print(f"FAIL subtitles.md 没有有效字幕（无 SHxx_xx 段）")
        return 1

    # 过滤 shot
    if args.only:
        shot_ids = [s.strip() for s in args.only.split(",") if s.strip()]
        subtitles = {sid: subtitles[sid] for sid in shot_ids if sid in subtitles}
    elif not args.all_shots:
        # 默认：跑所有有字幕的 shot
        print(f"INFO 默认跑所有有字幕的 shot ({len(subtitles)} 个)，用 --only <id> 限定")
    if not subtitles:
        print(f"FAIL 过滤后无 shot 可处理")
        return 1

    print(f"INFO 待烧字幕: {list(subtitles.keys())}")
    output_dir = project / "output" / "subtitled"
    output_dir.mkdir(parents=True, exist_ok=True)

    variants = ["master", "douyin", "bilibili", "shorts"] if args.variants else ["master"]

    success = 0
    fail = 0
    for shot_id, cues in subtitles.items():
        print(f"\n[shot] {shot_id} ({len(cues)} 句字幕)")
        input_video = project / "assets" / "video" / shot_id / "v001.mp4"
        if not input_video.exists():
            print(f"  FAIL 视频不存在: {input_video}")
            fail += 1
            continue

        # 写 srt
        srt_path = output_dir / f"{shot_id}.srt"
        write_srt(cues, srt_path)

        # 烧字幕
        for v in variants:
            output_video = output_dir / f"{shot_id}_{v}.mp4"
            if burn_subtitle(input_video, output_video, cues, variant=v):
                success += 1
            else:
                fail += 1

    print(f"\n══════ 汇总 ══════")
    print(f"生成: {success} | 失败: {fail}")
    print(f"输出: {output_dir}")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
