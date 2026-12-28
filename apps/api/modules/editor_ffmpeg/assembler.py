"""Động cơ hậu kỳ không phá hủy kiểu LosslessCut trên FFmpeg/FFprobe thật."""

from __future__ import annotations

import json
import re
import shlex
import struct
import subprocess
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
            blocks.append(
                f"{cue_idx}\n{_format_srt_ts(start_ts)} --> {_format_srt_ts(end_ts)}\n{seg.subtitle_vi.strip()}\n"
            )
            cue_idx += 1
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


def export_master(
    segments: list[Segment],
    output_video_path: Path,
    *,
    vo_audio_path: Path | None = None,
    sfx_audio_path: Path | None = None,
    bgm_audio_path: Path | None = None,
    lut_cube_path: Path | None = None,
    subtitle_srt_path: Path | None = None,
    aspect_ratio: Literal["9:16", "16:9", "1:1"] | None = None,
    grain_strength: int = 8,
    subtitle_font: str = "Arial Unicode MS",
    subtitle_font_size: int = 20,
    safe_zone_margin_v: int = 75,
    safe_zone_margin_r: int = 90,
    target_lufs: float = -14.0,
) -> ExportResult:
    """Xuất Master: tỉa đoạn + đổi tỷ lệ nền mờ + 3D LUT + hạt phim 35mm + phụ đề Safe Zone + 2-pass -14 LUFS."""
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

    # Xây chuỗi filter video (hỗ trợ nền mờ khi đổi tỷ lệ 9:16 <-> 16:9 <-> 1:1)
    v_filters: list[str] = ["format=yuv420p"]
    if lut_cube_path and lut_cube_path.exists():
        v_filters.append(f"lut3d=file='{_escape_filter_path(lut_cube_path)}':interp=trilinear")
    if grain_strength > 0:
        v_filters.append(f"noise=alls={grain_strength}:allf=t+u")
    if subtitle_srt_path and subtitle_srt_path.exists():
        eff_font_size = subtitle_font_size
        eff_margin_r = safe_zone_margin_r
        # Tự cân chỉnh cỡ chữ & lề phải nếu độ phân giải nguồn nhỏ hơn HD (tránh chữ quá to)
        src_w_check = (reframe_size[0] if reframe_size else (src_info.width if src_info else 720))
        if src_w_check <= 540 and eff_font_size > 14:
            eff_font_size = 14
            eff_margin_r = min(eff_margin_r, 40)
        force_style = (
            f"FontName={subtitle_font},FontSize={eff_font_size},"
            f"PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,Outline=2,"
            f"MarginV={safe_zone_margin_v},MarginR={eff_margin_r},Alignment=2"
        )
        v_filters.append(
            f"subtitles=filename='{_escape_filter_path(subtitle_srt_path)}':force_style='{force_style}'"
        )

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

    # Xây chuỗi filter audio (SFX cân bằng + Auto-Ducking BGM + 2-pass loudnorm -14 LUFS)
    audio_file_list: list[Path] = []
    if vo_idx is not None and vo_audio_path is not None:
        audio_file_list.append(vo_audio_path)
    if sfx_idx is not None and sfx_audio_path is not None:
        audio_file_list.append(sfx_audio_path)
    if bgm_idx is not None and bgm_audio_path is not None:
        audio_file_list.append(bgm_audio_path)

    has_audio_out = len(audio_file_list) > 0
    if has_audio_out:
        pre_parts: list[str] = []
        mix_inputs: list[str] = []
        if vo_idx is not None:
            mix_inputs.append(f"[{vo_idx}:a]")
            if sfx_idx is not None:
                pre_parts.append(f"[{sfx_idx}:a]volume=0.42[sfx_bed]")
                pre_parts.append(
                    f"[sfx_bed][{vo_idx}:a]sidechaincompress=threshold=0.025:ratio=3.5:attack=15:release=220[sfx_duck]"
                )
                mix_inputs.append("[sfx_duck]")
            if bgm_idx is not None:
                pre_parts.append(
                    f"[{bgm_idx}:a][{vo_idx}:a]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=250[bgm_duck]"
                )
                mix_inputs.append("[bgm_duck]")
        else:
            if sfx_idx is not None:
                mix_inputs.append(f"[{sfx_idx}:a]")
            if bgm_idx is not None:
                mix_inputs.append(f"[{bgm_idx}:a]")

        if len(mix_inputs) > 1:
            pre_parts.append(
                f"{''.join(mix_inputs)}amix=inputs={len(mix_inputs)}:duration=longest:normalize=0[amixed]"
            )
            pre_label = "[amixed]"
        else:
            pre_label = mix_inputs[0]

        # Pass 1 đo loudnorm
        p1_cmd = ["ffmpeg", "-hide_banner"]
        for af in audio_file_list:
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
                p1_parts.append(f"[{p1_cursor}:a]volume=0.42[sfx_bed]")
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
