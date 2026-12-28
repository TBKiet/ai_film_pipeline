"""Integration test chạy thật FFmpeg 8.0 & FFprobe 8.0 (Lossless + Master -14 LUFS + Snapshot PNG)."""

from __future__ import annotations

import subprocess
from pathlib import Path

from apps.api.config import REPO_ROOT
from apps.api.modules.editor_ffmpeg.assembler import (
    build_trimmed_segments,
    capture_snapshot_png,
    export_lossless,
    export_master,
    generate_forced_aligned_srt,
    probe_media,
)


def _gen_synthetic_clip(path: Path, color: str, freq: int, duration: float = 2.0) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"color=c={color}:s=360x640:r=24:d={duration}",
            "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={duration}",
            "-c:v", "libx264", "-g", "12", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", str(path),
        ],
        check=True,
    )


def _gen_tone_wav(path: Path, freq: int, volume: float, duration: float) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={duration}",
            "-af", f"volume={volume}", "-ar", "48000", str(path),
        ],
        check=True,
    )


def test_ffmpeg_lossless_master_lufs_and_snapshot_e2e(tmp_path: Path) -> None:
    clips: list[Path] = []
    for idx, (color, freq) in enumerate(
        [("0x5c3a28", 220), ("0x3c4734", 260), ("0x6a4b32", 300), ("0x2e353d", 340)], start=1
    ):
        clip = tmp_path / f"clip_{idx}.mp4"
        _gen_synthetic_clip(clip, color, freq, duration=2.0)
        clips.append(clip)

    lines_vi = [
        "Lòng chảo Mường Thanh chìm trong sương lạnh.",
        "Đường hào đất đỏ âm thầm tiến sát chân đồi.",
        "Ánh đèn dầu ấm hắt lên chiếc mũ nan.",
        "Từ ngọn đồi A1 ấy... lịch sử sang trang.",
    ]

    segments = build_trimmed_segments(clips, lines_vi, tail_trim_sec=0.3)
    kept = [s for s in segments if s.keep]
    discarded = [s for s in segments if not s.keep]
    assert len(kept) == 4
    assert len(discarded) == 4

    srt_path = generate_forced_aligned_srt(segments, tmp_path / "tap01.srt")
    srt_text = srt_path.read_text(encoding="utf-8")
    assert "Mường Thanh" in srt_text
    assert "Đồi A1" in srt_text or "đồi A1" in srt_text

    lossless_out = tmp_path / "lossless.mp4"
    lossless_res = export_lossless(segments, lossless_out, subtitle_srt_path=srt_path)
    assert lossless_out.exists()
    assert "-c:v copy" in lossless_res.ffmpeg_command_used
    assert "+faststart" in lossless_res.ffmpeg_command_used
    assert 6.0 <= lossless_res.duration_sec <= 7.5

    vo_wav = tmp_path / "vo.wav"
    sfx_wav = tmp_path / "sfx.wav"
    bgm_wav = tmp_path / "bgm.wav"
    _gen_tone_wav(vo_wav, 330, 0.25, 7.0)
    _gen_tone_wav(sfx_wav, 140, 0.08, 7.0)
    _gen_tone_wav(bgm_wav, 196, 0.12, 7.0)

    lut_path = (
        REPO_ROOT / "seeds" / "pilot_dien_bien_phu_1954" / "assets" / "kodak_35mm_warm_1954.cube"
    )
    master_out = tmp_path / "master_9x16.mp4"
    master_res = export_master(
        segments,
        master_out,
        vo_audio_path=vo_wav,
        sfx_audio_path=sfx_wav,
        bgm_audio_path=bgm_wav,
        lut_cube_path=lut_path,
        subtitle_srt_path=srt_path,
        grain_strength=8,
        safe_zone_margin_v=75,
        target_lufs=-14.0,
    )
    assert master_out.exists()
    assert "lut3d=" in master_res.ffmpeg_command_used
    assert "sidechaincompress" in master_res.ffmpeg_command_used
    assert "loudnorm=I=-14.0" in master_res.ffmpeg_command_used
    assert "ass=filename=" in master_res.ffmpeg_command_used
    from apps.api.modules.editor_ffmpeg.assembler import _srt_to_scaled_ass
    check_ass = tmp_path / "check_style.ass"
    _srt_to_scaled_ass(
        srt_path,
        check_ass,
        play_res_x=384,
        play_res_y=682,
        font_name="Arial Unicode MS",
        font_size=19,
        margin_v=75,
    )
    ass_txt = check_ass.read_text(encoding="utf-8")
    assert "PlayResY: 682" in ass_txt
    assert ",24,36,75,1" in ass_txt
    assert master_res.measured_lufs is not None
    assert -16.0 <= master_res.measured_lufs <= -12.0

    info = probe_media(master_out)
    assert info.video_codec == "h264"
    assert info.audio_codec == "aac"
    assert info.width == 360 and info.height == 640
    assert len(info.keyframes_index) >= 1

    snap = capture_snapshot_png(master_out, 1.0, tmp_path / "snap.png")
    assert snap.exists() and snap.stat().st_size > 1000
