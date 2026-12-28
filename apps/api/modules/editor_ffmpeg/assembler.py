"""Động cơ hậu kỳ không phá hủy kiểu LosslessCut trên FFmpeg/FFprobe thật."""

from __future__ import annotations

import json
import os
import re
import shlex
import shutil
import struct
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field


class MediaProbeInfo(BaseModel):
    path: str
    duration_sec: float
    width: int
    height: int
    video_codec: str
    audio_codec: str | None = None
    keyframes_index: list[float] = Field(default_factory=list)


class Segment(BaseModel):
    id: str
    label: str
    source_path: str
    start: float
    end: float
    keep: bool = True
    order: int
    subtitle_vi: str = ""


class ExportResult(BaseModel):
    export_mode: str
    output_video_path: str
    subtitle_srt_path: str | None = None
    duration_sec: float
    render_time_ms: int
    measured_lufs: float | None = None
    ffmpeg_command_used: str


def _escape_filter_path(path: Path) -> str:
    """Escape đường dẫn cho filter_complex (lut3d / subtitles) của FFmpeg."""
    raw = str(path.resolve())
    return (
        raw.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "\\'")
        .replace(",", "\\,")
        .replace("[", "\\[")
        .replace("]", "\\]")
    )


def _format_srt_ts(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    hrs, rem = divmod(ms_total, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, ms = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{ms:03d}"


def probe_media(media_path: Path) -> MediaProbeInfo:
    """Chạy ffprobe để lấy thời lượng, độ phân giải, codec và chỉ mục I-Frames (keyframes)."""
    fmt_cmd = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type,codec_name,width,height",
        "-of",
        "json",
        str(media_path),
    ]
    proc = subprocess.run(fmt_cmd, check=True, capture_output=True, text=True)
    info = json.loads(proc.stdout)
    duration = float(info.get("format", {}).get("duration", 0.0))
    width = 0
    height = 0
    v_codec = ""
    a_codec: str | None = None
    for st in info.get("streams", []):
        if st.get("codec_type") == "video" and not v_codec:
            v_codec = str(st.get("codec_name", ""))
            width = int(st.get("width", 0))
            height = int(st.get("height", 0))
        elif st.get("codec_type") == "audio" and a_codec is None:
            a_codec = str(st.get("codec_name", ""))

    kf_cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-skip_frame",
        "nokey",
        "-show_entries",
        "frame=pts_time",
        "-of",
        "csv=p=0",
        str(media_path),
    ]
    kf_proc = subprocess.run(kf_cmd, check=True, capture_output=True, text=True)
    keyframes: list[float] = []
    for line in kf_proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            keyframes.append(round(float(line), 3))
        except ValueError:
            continue

    return MediaProbeInfo(
        path=str(media_path),
        duration_sec=round(duration, 3),
        width=width,
        height=height,
        video_codec=v_codec,
        audio_codec=a_codec,
        keyframes_index=keyframes,
    )


def build_trimmed_segments(
    clip_paths: list[Path],
    narration_lines_vi: list[str] | None = None,
    *,
    tail_trim_sec: float = 0.3,
) -> list[Segment]:
    """Tạo danh sách Segment không phá hủy: tự đánh dấu bỏ 0.3s đuôi clip AI hay bị méo."""
    segments: list[Segment] = []
    order = 0
    for idx, clip_path in enumerate(clip_paths, start=1):
        meta = probe_media(clip_path)
        dur = meta.duration_sec
        line_vi = (
            narration_lines_vi[idx - 1]
            if narration_lines_vi and idx - 1 < len(narration_lines_vi)
            else ""
        )
        if tail_trim_sec > 0 and dur > tail_trim_sec + 0.5:
            keep_end = round(dur - tail_trim_sec, 3)
            segments.append(
                Segment(
                    id=f"seg_{idx}_keep",
                    label=f"Cảnh {idx}",
                    source_path=str(clip_path.resolve()),
                    start=0.0,
                    end=keep_end,
                    keep=True,
                    order=order,
                    subtitle_vi=line_vi,
                )
            )
            order += 1
            segments.append(
                Segment(
                    id=f"seg_{idx}_tail",
                    label=f"Đuôi AI Cảnh {idx} (cắt bỏ)",
                    source_path=str(clip_path.resolve()),
                    start=keep_end,
                    end=round(dur, 3),
                    keep=False,
                    order=order,
                    subtitle_vi="",
                )
            )
            order += 1
        else:
            segments.append(
                Segment(
                    id=f"seg_{idx}_keep",
                    label=f"Cảnh {idx}",
                    source_path=str(clip_path.resolve()),
                    start=0.0,
                    end=round(dur, 3),
                    keep=True,
                    order=order,
                    subtitle_vi=line_vi,
                )
            )
            order += 1
    return segments


def _split_subtitle_clauses(text: str, *, max_words: int = 9) -> list[str]:
    """Tách câu thoại dài hơn max_words theo dấu ',' hoặc '—' để mỗi cue tối đa ~2 dòng gọn đẹp."""
    clean = " ".join(text.split())
    if not clean:
        return []
    if len(clean.split()) <= max_words:
        return [clean]
    parts = [p.strip(" ,—-") for p in re.split(r"\s*[—]\s*|,\s+", clean) if p.strip(" ,—-")]
    if len(parts) <= 1:
        words = clean.split()
        mid = (len(words) + 1) // 2
        return [" ".join(words[:mid]), " ".join(words[mid:])]
    # Gom các vế nhỏ thành tối đa 2 cụm cân đối khi có >2 dấu phẩy
    if len(parts) > 2:
        total_w = sum(len(p.split()) for p in parts)
        left: list[str] = []
        acc = 0
        for p in parts:
            left.append(p)
            acc += len(p.split())
            if acc >= total_w / 2:
                break
        right = parts[len(left):]
        if right:
            return [", ".join(left), ", ".join(right)]
    return parts


def _parse_srt_ts(ts: str) -> float:
    hms, ms = ts.strip().replace(".", ",").split(",", 1)
    h, m, s = [int(x) for x in hms.split(":")]
    return h * 3600 + m * 60 + s + int(ms) / 1000.0


def _format_ass_ts(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    hrs, rem = divmod(cs_total, 360_000)
    mins, rem = divmod(rem, 6_000)
    secs, cs = divmod(rem, 100)
    return f"{hrs}:{mins:02d}:{secs:02d}.{cs:02d}"


def _srt_to_scaled_ass(
    srt_path: Path,
    ass_path: Path,
    *,
    play_res_x: int,
    play_res_y: int,
    font_name: str,
    font_size: int,
    margin_v: int,
    margin_l: int = 24,
    margin_r: int = 36,
    outline: float = 1.8,
    shadow: float = 1.0,
) -> Path:
    """Chuyển .SRT sang .ASS với PlayRes chuẩn tỷ lệ để tránh libass phóng to chữ từ PlayResY=288 mặc định."""
    raw = srt_path.read_text(encoding="utf-8")
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        f"PlayResX: {play_res_x}\n"
        f"PlayResY: {play_res_y}\n"
        "WrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
        "Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Default,{font_name},{font_size},&H00FFFFFF,&H000000FF,&H00000000,&H64000000,"
        f"-1,0,0,0,100,100,0,0,1,{outline:.1f},{shadow:.1f},2,{margin_l},{margin_r},{margin_v},1\n\n"
        "[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    events: list[str] = []
    for block in re.split(r"\r?\n\r?\n", raw.strip()):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        if len(lines) < 2:
            continue
        ts_line = next((ln for ln in lines if "-->" in ln), None)
        if ts_line is None:
            continue
        ts_idx = lines.index(ts_line)
        t_start_s, t_end_s = [p.strip() for p in ts_line.split("-->", 1)]
        text = r"\N".join(lines[ts_idx + 1 :])
        if not text:
            continue
        events.append(
            f"Dialogue: 0,{_format_ass_ts(_parse_srt_ts(t_start_s))},"
            f"{_format_ass_ts(_parse_srt_ts(t_end_s))},Default,,0,0,0,,{text}"
        )
    ass_path.parent.mkdir(parents=True, exist_ok=True)
    ass_path.write_text(header + "\n".join(events) + "\n", encoding="utf-8")
    return ass_path


def generate_forced_aligned_srt(segments: list[Segment], output_srt_path: Path) -> Path:
    """Sinh phụ đề .SRT chuẩn dấu từ kịch bản gốc đã duyệt (Forced Alignment theo mốc segment)."""
    kept = sorted((s for s in segments if s.keep), key=lambda s: s.order)
    cursor = 0.0
    blocks: list[str] = []
    cue_idx = 1
    for seg in kept:
        dur = max(0.0, seg.end - seg.start)
        if seg.subtitle_vi.strip():
            start_ts = cursor + 0.08
            end_ts = max(start_ts + 0.4, cursor + dur - 0.08)
            clauses = _split_subtitle_clauses(seg.subtitle_vi.strip(), max_words=9)
            if len(clauses) <= 1:
                blocks.append(
                    f"{cue_idx}\n{_format_srt_ts(start_ts)} --> {_format_srt_ts(end_ts)}\n{clauses[0]}\n"
                )
                cue_idx += 1
            else:
                total_chars = max(1, sum(len(c) for c in clauses))
                span = max(0.6, end_ts - start_ts)
                t_cur = start_ts
                for c_i, clause in enumerate(clauses):
                    frac = len(clause) / total_chars
                    t_next = end_ts if c_i == len(clauses) - 1 else round(t_cur + span * frac, 3)
                    blocks.append(
                        f"{cue_idx}\n{_format_srt_ts(t_cur)} --> {_format_srt_ts(max(t_cur + 0.35, t_next))}\n{clause}\n"
                    )
                    cue_idx += 1
                    t_cur = t_next
        cursor += dur

    output_srt_path.parent.mkdir(parents=True, exist_ok=True)
    output_srt_path.write_text("\n".join(blocks), encoding="utf-8")
    return output_srt_path


def capture_snapshot_png(video_path: Path, timestamp_sec: float, output_png_path: Path) -> Path:
    """Chụp chính xác 1 khung hình PNG độ phân giải gốc (Snapshot-to-Ref)."""
    output_png_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-ss",
        f"{max(0.0, timestamp_sec):.3f}",
        "-i",
        str(video_path),
        "-frames:v",
        "1",
        str(output_png_path),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return output_png_path


def _write_concat_list(kept_segments: list[Segment], concat_file: Path) -> Path:
    lines: list[str] = []
    for seg in kept_segments:
        escaped = seg.source_path.replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
        lines.append(f"inpoint {seg.start:.3f}")
        lines.append(f"outpoint {seg.end:.3f}")
    concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return concat_file


def measure_integrated_lufs(media_path: Path) -> float | None:
    """Đo độ lớn âm thanh tích hợp thực tế (LUFS) bằng bộ lọc loudnorm của FFmpeg."""
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-i",
        str(media_path),
        "-af",
        "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json",
        "-f",
        "null",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    m = re.search(r'"input_i"\s*:\s*"([-0-9.]+)"', proc.stderr)
    if m:
        val = float(m.group(1))
        if val > -90.0:
            return round(val, 2)
    return None


def export_lossless(
    segments: list[Segment],
    output_video_path: Path,
    *,
    subtitle_srt_path: Path | None = None,
) -> ExportResult:
    """Xuất siêu tốc không re-encode video (-c:v copy, ~1s) kèm cờ +faststart."""
    kept = sorted((s for s in segments if s.keep), key=lambda s: s.order)
    if not kept:
        raise ValueError("Không có phân đoạn (Segment) nào được đánh dấu Giữ (keep=True).")

    output_video_path.parent.mkdir(parents=True, exist_ok=True)
    concat_file = output_video_path.parent / f".{output_video_path.stem}_lossless.txt"
    _write_concat_list(kept, concat_file)

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_file),
    ]
    if subtitle_srt_path and subtitle_srt_path.exists():
        cmd += ["-i", str(subtitle_srt_path)]
        cmd += ["-map", "0:v:0", "-map", "0:a?", "-map", "1:s:0", "-c:s", "mov_text"]
    cmd += [
        "-c:v",
        "copy",
        "-c:a",
        "aac",
        "-avoid_negative_ts",
        "make_zero",
        "-movflags",
        "+faststart",
        str(output_video_path),
    ]

    t0 = time.monotonic()
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    finally:
        concat_file.unlink(missing_ok=True)
    elapsed_ms = int((time.monotonic() - t0) * 1000)

    probed = probe_media(output_video_path)
    return ExportResult(
        export_mode="LOSSLESS",
        output_video_path=str(output_video_path),
        subtitle_srt_path=str(subtitle_srt_path) if subtitle_srt_path else None,
        duration_sec=probed.duration_sec,
        render_time_ms=elapsed_ms,
        measured_lufs=None,
        ffmpeg_command_used=" ".join(shlex.quote(c) for c in cmd),
    )


def extract_waveform_peaks(media_path: Path, num_bins: int = 120) -> list[float]:
    """Giải mã âm thanh về mono PCM 8kHz và tính mảng biên độ sóng âm chuẩn hóa [0.0 .. 1.0]."""
    if num_bins <= 0 or not media_path.exists():
        return []
    cmd = [
        "ffmpeg",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(media_path),
        "-vn",
        "-ac",
        "1",
        "-ar",
        "8000",
        "-f",
        "s16le",
        "-",
    ]
    proc = subprocess.run(cmd, capture_output=True)
    if proc.returncode != 0 or not proc.stdout:
        return [0.0] * num_bins

    raw = proc.stdout
    usable_len = len(raw) - (len(raw) % 2)
    sample_count = usable_len // 2
    if sample_count == 0:
        return [0.0] * num_bins

    samples = struct.unpack(f"<{sample_count}h", raw[:usable_len])
    bin_size = max(1, sample_count // num_bins)
    peaks: list[float] = []
    max_peak = 0.0
    for i in range(num_bins):
        start = i * bin_size
        end = sample_count if i == num_bins - 1 else min(sample_count, start + bin_size)
        if start >= sample_count:
            peaks.append(0.0)
            continue
        chunk = samples[start:end]
        peak = max((abs(v) for v in chunk), default=0) / 32768.0
        peaks.append(peak)
        if peak > max_peak:
            max_peak = peak

    if max_peak > 1e-5:
        return [round(min(1.0, p / max_peak), 3) for p in peaks]
    return [0.0] * num_bins


def export_smart_cut(
    segments: list[Segment],
    output_video_path: Path,
    *,
    subtitle_srt_path: Path | None = None,
) -> ExportResult:
    """Chế độ SMART_CUT: cắt chính xác từng frame tại điểm lệch I-frame (H.264 veryfast)."""
    kept = sorted((s for s in segments if s.keep), key=lambda s: s.order)
    if not kept:
        raise ValueError("Không có phân đoạn (Segment) nào được đánh dấu Giữ (keep=True).")

    output_video_path.parent.mkdir(parents=True, exist_ok=True)
    concat_file = output_video_path.parent / f".{output_video_path.stem}_smartcut.txt"
    _write_concat_list(kept, concat_file)

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_file),
    ]
    if subtitle_srt_path and subtitle_srt_path.exists():
        cmd += ["-i", str(subtitle_srt_path)]
        cmd += ["-map", "0:v:0", "-map", "0:a?", "-map", "1:s:0", "-c:s", "mov_text"]
    cmd += [
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-preset",
        "veryfast",
        "-g",
        "16",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-avoid_negative_ts",
        "make_zero",
        "-movflags",
        "+faststart",
        str(output_video_path),
    ]

    t0 = time.monotonic()
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    finally:
        concat_file.unlink(missing_ok=True)
    elapsed_ms = int((time.monotonic() - t0) * 1000)

    probed = probe_media(output_video_path)
    return ExportResult(
        export_mode="SMART_CUT",
        output_video_path=str(output_video_path),
        subtitle_srt_path=str(subtitle_srt_path) if subtitle_srt_path else None,
        duration_sec=probed.duration_sec,
        render_time_ms=elapsed_ms,
        measured_lufs=None,
        ffmpeg_command_used=" ".join(shlex.quote(c) for c in cmd),
    )


def _target_canvas_size(aspect_ratio: Literal["9:16", "16:9", "1:1"], src_w: int, src_h: int) -> tuple[int, int] | None:
    """Trả kích thước đích khi cần đổi tỷ lệ khung hình (giữ chẵn cho yuv420p)."""
    if src_w <= 0 or src_h <= 0:
        return None
    src_ratio = src_w / src_h
    targets = {
        "9:16": (720, 1280, 9 / 16),
        "16:9": (1280, 720, 16 / 9),
        "1:1": (1080, 1080, 1.0),
    }
    tw, th, t_ratio = targets[aspect_ratio]
    if abs(src_ratio - t_ratio) <= 0.08:
        return None
    return tw, th


def interpolate_video_rife(
    input_video_path: Path,
    output_video_path: Path,
    *,
    target_fps: int = 32,
    rife_bin: str | None = None,
) -> tuple[Path, str]:
    """Tăng FPS bằng RIFE (nếu có binary rife-ncnn-vulkan), fallback sang FFmpeg MCI (không dùng blend)."""
    output_video_path.parent.mkdir(parents=True, exist_ok=True)
    exe = rife_bin or os.getenv("VNFILM_RIFE_BIN") or shutil.which("rife-ncnn-vulkan")
    if exe:
        src_info = probe_media(input_video_path)
        out_frames_count = max(2, int(round(src_info.duration_sec * max(24, target_fps))))
        with tempfile.TemporaryDirectory(prefix="vnfilm_rife_") as td:
            in_dir = Path(td) / "in"
            out_dir = Path(td) / "out"
            in_dir.mkdir()
            out_dir.mkdir()
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(input_video_path),
                    str(in_dir / "frame_%06d.png"),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                [exe, "-i", str(in_dir), "-o", str(out_dir), "-n", str(out_frames_count)],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-framerate", str(target_fps),
                    "-i", str(out_dir / "%08d.png"),
                    "-c:v", "libx264", "-preset", "fast", "-crf", "16",
                    "-pix_fmt", "yuv420p",
                    str(output_video_path),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
        return output_video_path, "RIFE_NCNN"

    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(input_video_path),
            "-vf", f"minterpolate=fps={int(target_fps)}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1",
            "-c:v", "libx264", "-preset", "fast", "-crf", "16",
            "-pix_fmt", "yuv420p",
            str(output_video_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return output_video_path, "FFMPEG_MCI_FALLBACK"


def upscale_video_realesrgan(
    input_video_path: Path,
    output_video_path: Path,
    *,
    target_size: tuple[int, int] = (1080, 1920),
    realesrgan_bin: str | None = None,
    model_name: str = "realesrgan-x4plus",
) -> tuple[Path, str]:
    """Phóng to video bằng Real-ESRGAN (nếu có binary), fallback sang Lanczos + Unsharp."""
    output_video_path.parent.mkdir(parents=True, exist_ok=True)
    tw, th = target_size
    exe = realesrgan_bin or os.getenv("VNFILM_REALESRGAN_BIN") or shutil.which("realesrgan-ncnn-vulkan")
    if exe:
        fps_out = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=r_frame_rate",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(input_video_path),
            ],
            check=True, capture_output=True, text=True,
        ).stdout.strip() or "32"
        with tempfile.TemporaryDirectory(prefix="vnfilm_esrgan_") as td:
            in_dir = Path(td) / "in"
            out_dir = Path(td) / "out"
            in_dir.mkdir()
            out_dir.mkdir()
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", str(input_video_path),
                    str(in_dir / "frame_%06d.png"),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                [exe, "-i", str(in_dir), "-o", str(out_dir), "-n", model_name, "-s", "2", "-f", "png"],
                check=True,
                capture_output=True,
                text=True,
            )
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-framerate", fps_out,
                    "-i", str(out_dir / "frame_%06d.png"),
                    "-vf", f"scale={tw}:{th}:flags=lanczos",
                    "-c:v", "libx264", "-preset", "fast", "-crf", "16",
                    "-pix_fmt", "yuv420p",
                    str(output_video_path),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
        return output_video_path, "REAL_ESRGAN_NCNN"

    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-i", str(input_video_path),
            "-vf", f"scale={tw}:{th}:flags=lanczos,unsharp=5:5:0.45:5:5:0.0",
            "-c:v", "libx264", "-preset", "fast", "-crf", "16",
            "-pix_fmt", "yuv420p",
            str(output_video_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return output_video_path, "FFMPEG_LANCZOS_FALLBACK"


def export_master(
    segments: list[Segment],
    output_video_path: Path,
    *,
    vo_audio_path: Path | None = None,
    sfx_audio_path: Path | None = None,
    bgm_audio_path: Path | None = None,
    ambient_audio_path: Path | None = None,
    j_cut_sec: float = 0.0,
    dip_to_black_sec: float = 0.0,
    upscale_mode: Literal["NONE", "LANCZOS_1080P", "REAL_ESRGAN_1080P"] = "NONE",
    target_fps: int | None = None,
    interpolation_mode: Literal["NONE", "BLEND", "MCI", "RIFE"] = "NONE",
    lut_cube_path: Path | None = None,
    subtitle_srt_path: Path | None = None,
    aspect_ratio: Literal["9:16", "16:9", "1:1"] | None = None,
    grain_strength: int = 8,
    subtitle_font: str = "Arial Unicode MS",
    subtitle_font_size: int = 26,
    safe_zone_margin_v: int = 110,
    safe_zone_margin_r: int = 36,
    target_lufs: float = -14.0,
) -> ExportResult:
    """Xuất Master: tỉa đoạn + đổi tỷ lệ nền mờ + upscale 1080p + 32fps + 3D LUT + hạt phim 35mm + J-cut/ambient + phụ đề Safe Zone + 2-pass -14 LUFS."""
    kept = sorted((s for s in segments if s.keep), key=lambda s: s.order)
    if not kept:
        raise ValueError("Không có phân đoạn (Segment) nào được đánh dấu Giữ (keep=True).")

    output_video_path.parent.mkdir(parents=True, exist_ok=True)
    concat_file = output_video_path.parent / f".{output_video_path.stem}_master.txt"
    _write_concat_list(kept, concat_file)

    first_src = Path(kept[0].source_path)
    src_info = probe_media(first_src) if first_src.exists() else None
    reframe_size = (
        _target_canvas_size(aspect_ratio, src_info.width, src_info.height)
        if aspect_ratio and src_info
        else None
    )

    upscale_size: tuple[int, int] | None = None
    if upscale_mode in ("LANCZOS_1080P", "REAL_ESRGAN_1080P"):
        eff_ar = aspect_ratio
        if eff_ar is None and src_info and src_info.height > 0:
            ratio = src_info.width / src_info.height
            eff_ar = "9:16" if ratio < 0.85 else ("16:9" if ratio > 1.2 else "1:1")
        if eff_ar == "9:16":
            upscale_size = (1080, 1920)
        elif eff_ar == "16:9":
            upscale_size = (1920, 1080)
        else:
            upscale_size = (1080, 1080)

    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(concat_file),
    ]
    next_idx = 1
    vo_idx: int | None = None
    sfx_idx: int | None = None
    bgm_idx: int | None = None
    amb_idx: int | None = None
    if vo_audio_path and vo_audio_path.exists():
        cmd += ["-i", str(vo_audio_path)]
        vo_idx = next_idx
        next_idx += 1
    if sfx_audio_path and sfx_audio_path.exists():
        cmd += ["-i", str(sfx_audio_path)]
        sfx_idx = next_idx
        next_idx += 1
    if bgm_audio_path and bgm_audio_path.exists():
        cmd += ["-i", str(bgm_audio_path)]
        bgm_idx = next_idx
        next_idx += 1
    if ambient_audio_path and ambient_audio_path.exists():
        cmd += ["-stream_loop", "-1", "-i", str(ambient_audio_path)]
        amb_idx = next_idx
        next_idx += 1

    # Xây chuỗi filter video (hỗ trợ nền mờ, upscale 1080p, nội suy fps & dip-to-black)
    v_filters: list[str] = ["format=yuv420p"]
    if upscale_size is not None:
        uw, uh = upscale_size
        v_filters.append(
            f"scale={uw}:{uh}:flags=lanczos,unsharp=5:5:0.45:5:5:0.0"
        )
    if target_fps is not None and int(target_fps) >= 24 and interpolation_mode != "NONE":
        if interpolation_mode in ("MCI", "RIFE"):
            # Khi chạy trong filter_complex đơn bước (không có binary RIFE riêng), dùng MCI thay cho blend để tránh bóng ma.
            v_filters.append(
                f"minterpolate=fps={int(target_fps)}:mi_mode=mci:mc_mode=aobmc:me_mode=bidir:vsbmc=1"
            )
        else:
            v_filters.append(f"minterpolate=fps={int(target_fps)}:mi_mode=blend")
    if dip_to_black_sec > 0:
        v_filters.append(f"fade=t=in:st=0:d={dip_to_black_sec:.2f}")
    if lut_cube_path and lut_cube_path.exists():
        v_filters.append(f"lut3d=file='{_escape_filter_path(lut_cube_path)}':interp=trilinear")
    if grain_strength > 0:
        v_filters.append(f"noise=alls={grain_strength}:allf=t+u")
    temp_ass_path: Path | None = None
    if subtitle_srt_path and subtitle_srt_path.exists():
        eff_ar_sub = aspect_ratio
        if eff_ar_sub is None and src_info and src_info.height > 0:
            ratio_s = src_info.width / src_info.height
            eff_ar_sub = "9:16" if ratio_s < 0.85 else ("16:9" if ratio_s > 1.2 else "1:1")
        if eff_ar_sub == "9:16":
            play_res_x, play_res_y = 384, 682
        elif eff_ar_sub == "16:9":
            play_res_x, play_res_y = 682, 384
        else:
            play_res_x, play_res_y = 512, 512
        eff_font_size = subtitle_font_size
        eff_margin_r = safe_zone_margin_r
        eff_margin_v = safe_zone_margin_v
        temp_ass_path = output_video_path.parent / f".{output_video_path.stem}_sub.ass"
        _srt_to_scaled_ass(
            subtitle_srt_path,
            temp_ass_path,
            play_res_x=play_res_x,
            play_res_y=play_res_y,
            font_name=subtitle_font,
            font_size=eff_font_size,
            margin_v=eff_margin_v,
            margin_l=24,
            margin_r=eff_margin_r,
            outline=1.8,
            shadow=1.0,
        )
        v_filters.append(f"ass=filename='{_escape_filter_path(temp_ass_path)}'")

    filter_parts: list[str] = []
    if reframe_size is not None:
        tw, th = reframe_size
        filter_parts.append(
            f"[0:v]split[vbg][vfg];"
            f"[vbg]scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th},boxblur=20:2[bgb];"
            f"[vfg]scale={tw}:{th}:force_original_aspect_ratio=decrease[fgs];"
            f"[bgb][fgs]overlay=(W-w)/2:(H-h)/2,{','.join(v_filters)}[vout]"
        )
    else:
        filter_parts.append(f"[0:v]{','.join(v_filters)}[vout]")

    # Xây chuỗi filter audio (SFX cân bằng + J-cut pre-lap + ambient xuyên suốt + Auto-Ducking + 2-pass loudnorm)
    safe_j_cut = max(0.0, min(1.5, float(j_cut_sec)))
    audio_file_list: list[tuple[Path, bool]] = []
    if vo_idx is not None and vo_audio_path is not None:
        audio_file_list.append((vo_audio_path, False))
    if sfx_idx is not None and sfx_audio_path is not None:
        audio_file_list.append((sfx_audio_path, False))
    if bgm_idx is not None and bgm_audio_path is not None:
        audio_file_list.append((bgm_audio_path, False))
    if amb_idx is not None and ambient_audio_path is not None:
        audio_file_list.append((ambient_audio_path, True))

    total_kept_dur = max(0.5, sum(max(0.0, s.end - s.start) for s in kept))
    has_audio_out = len(audio_file_list) > 0
    if has_audio_out:
        pre_parts: list[str] = []
        mix_inputs: list[str] = []
        if vo_idx is not None:
            mix_inputs.append(f"[{vo_idx}:a]")
            if sfx_idx is not None:
                sfx_chain = (
                    f"atrim=start={safe_j_cut:.3f},asetpts=PTS-STARTPTS,afade=t=in:st=0:d={safe_j_cut:.3f},volume=0.42"
                    if safe_j_cut > 0
                    else "volume=0.42"
                )
                pre_parts.append(f"[{sfx_idx}:a]{sfx_chain}[sfx_bed]")
                pre_parts.append(
                    f"[sfx_bed][{vo_idx}:a]sidechaincompress=threshold=0.025:ratio=3.5:attack=15:release=220[sfx_duck]"
                )
                mix_inputs.append("[sfx_duck]")
            if bgm_idx is not None:
                pre_parts.append(
                    f"[{bgm_idx}:a][{vo_idx}:a]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=250[bgm_duck]"
                )
                mix_inputs.append("[bgm_duck]")
            if amb_idx is not None:
                amb_fade = max(0.25, safe_j_cut)
                pre_parts.append(
                    f"[{amb_idx}:a]atrim=0:{total_kept_dur:.3f},afade=t=in:st=0:d={amb_fade:.2f},volume=0.22[amb_bed]"
                )
                pre_parts.append(
                    f"[amb_bed][{vo_idx}:a]sidechaincompress=threshold=0.02:ratio=3.0:attack=20:release=250[amb_duck]"
                )
                mix_inputs.append("[amb_duck]")
        else:
            if sfx_idx is not None:
                if safe_j_cut > 0:
                    pre_parts.append(
                        f"[{sfx_idx}:a]atrim=start={safe_j_cut:.3f},asetpts=PTS-STARTPTS,afade=t=in:st=0:d={safe_j_cut:.3f}[sfx_jc]"
                    )
                    mix_inputs.append("[sfx_jc]")
                else:
                    mix_inputs.append(f"[{sfx_idx}:a]")
            if bgm_idx is not None:
                mix_inputs.append(f"[{bgm_idx}:a]")
            if amb_idx is not None:
                amb_fade = max(0.25, safe_j_cut)
                pre_parts.append(
                    f"[{amb_idx}:a]atrim=0:{total_kept_dur:.3f},afade=t=in:st=0:d={amb_fade:.2f},volume=0.22[amb_bed]"
                )
                mix_inputs.append("[amb_bed]")

        if len(mix_inputs) > 1:
            pre_parts.append(
                f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=longest:normalize=0[amixed]"
            )
            pre_label = "[amixed]"
        else:
            pre_label = mix_inputs[0]

        # Pass 1 đo loudnorm
        p1_cmd = ["ffmpeg", "-hide_banner"]
        for af, is_loop in audio_file_list:
            if is_loop:
                p1_cmd += ["-stream_loop", "-1"]
            p1_cmd += ["-i", str(af)]
        p1_parts: list[str] = []
        p1_mix: list[str] = []
        p1_cursor = 0
        p1_vo: int | None = None
        if vo_idx is not None:
            p1_vo = p1_cursor
            p1_mix.append(f"[{p1_vo}:a]")
            p1_cursor += 1
        if sfx_idx is not None:
            if p1_vo is not None:
                sfx_chain = (
                    f"atrim=start={safe_j_cut:.3f},asetpts=PTS-STARTPTS,afade=t=in:st=0:d={safe_j_cut:.3f},volume=0.42"
                    if safe_j_cut > 0
                    else "volume=0.42"
                )
                p1_parts.append(f"[{p1_cursor}:a]{sfx_chain}[sfx_bed]")
                p1_parts.append(
                    f"[sfx_bed][{p1_vo}:a]sidechaincompress=threshold=0.025:ratio=3.5:attack=15:release=220[sfx_duck]"
                )
                p1_mix.append("[sfx_duck]")
            else:
                p1_mix.append(f"[{p1_cursor}:a]")
            p1_cursor += 1
        if bgm_idx is not None:
            if p1_vo is not None:
                p1_parts.append(
                    f"[{p1_cursor}:a][{p1_vo}:a]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=250[bgm_duck]"
                )
                p1_mix.append("[bgm_duck]")
            else:
                p1_mix.append(f"[{p1_cursor}:a]")
            p1_cursor += 1
        if amb_idx is not None:
            amb_fade = max(0.25, safe_j_cut)
            p1_parts.append(
                f"[{p1_cursor}:a]atrim=0:{total_kept_dur:.3f},afade=t=in:st=0:d={amb_fade:.2f},volume=0.22[amb_bed]"
            )
            if p1_vo is not None:
                p1_parts.append(
                    f"[amb_bed][{p1_vo}:a]sidechaincompress=threshold=0.02:ratio=3.0:attack=20:release=250[amb_duck]"
                )
                p1_mix.append("[amb_duck]")
            else:
                p1_mix.append("[amb_bed]")
        if len(p1_mix) > 1:
            p1_parts.append(
                f"{''.join(p1_mix)}amix=inputs={len(p1_mix)}:duration=longest:normalize=0,"
                f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11:print_format=json[aout]"
            )
        else:
            p1_parts.append(
                f"{p1_mix[0]}loudnorm=I={target_lufs}:TP=-1.5:LRA=11:print_format=json[aout]"
            )
        p1_proc = subprocess.run(
            [*p1_cmd, "-filter_complex", ";".join(p1_parts), "-map", "[aout]", "-f", "null", "-"],
            capture_output=True,
            text=True,
        )
        loudnorm_filter = f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11"
        p1_json_match = re.search(r"\{\s*\"input_i\"[\s\S]*?\}", p1_proc.stderr)
        if p1_json_match:
            try:
                ln_stats = json.loads(p1_json_match.group(0))
                if float(ln_stats["input_i"]) > -70.0:
                    loudnorm_filter = (
                        f"loudnorm=I={target_lufs}:TP=-1.5:LRA=11:"
                        f"measured_I={ln_stats['input_i']}:"
                        f"measured_TP={ln_stats['input_tp']}:"
                        f"measured_LRA={ln_stats['input_lra']}:"
                        f"measured_thresh={ln_stats['input_thresh']}:"
                        f"offset={ln_stats['target_offset']}:linear=true"
                    )
            except (KeyError, ValueError, json.JSONDecodeError):
                pass
        filter_parts.extend([*pre_parts, f"{pre_label}{loudnorm_filter}[aout]"])

    cmd += ["-filter_complex", ";".join(filter_parts), "-map", "[vout]"]
    if has_audio_out:
        cmd += ["-map", "[aout]"]
    else:
        cmd += ["-map", "0:a?"]
    cmd += [
        "-c:v",
        "libx264",
        "-crf",
        "18",
        "-preset",
        "medium",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
    ]
    if has_audio_out:
        cmd += ["-shortest"]
    cmd += ["-movflags", "+faststart", str(output_video_path)]

    t0 = time.monotonic()
    try:
        subprocess.run(cmd, check=True, capture_output=True, text=True)
    finally:
        concat_file.unlink(missing_ok=True)
        if temp_ass_path is not None:
            temp_ass_path.unlink(missing_ok=True)
    elapsed_ms = int((time.monotonic() - t0) * 1000)

    probed = probe_media(output_video_path)
    measured = measure_integrated_lufs(output_video_path) if has_audio_out else None
    return ExportResult(
        export_mode="MASTER_RENDER",
        output_video_path=str(output_video_path),
        subtitle_srt_path=str(subtitle_srt_path) if subtitle_srt_path else None,
        duration_sec=probed.duration_sec,
        render_time_ms=elapsed_ms,
        measured_lufs=measured,
        ffmpeg_command_used=" ".join(shlex.quote(c) for c in cmd),
    )
