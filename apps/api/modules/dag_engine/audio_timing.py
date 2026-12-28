"""Tính toán thời lượng Audio-First & làm tròn số frame hợp lệ (4k + 1) cho Wan 2.2."""

from __future__ import annotations

import math
from typing import Any


def snap_wan_frame_count(
    target_sec: float,
    fps: int = 16,
    min_frames: int = 49,
    max_frames: int = 129,
) -> int:
    """Làm tròn thời lượng (giây) lên số frame dạng 4k + 1 gần nhất hợp lệ cho Wan 2.2."""
    safe_fps = max(1, int(fps))
    safe_min = max(1, int(min_frames))
    safe_max = max(safe_min, int(max_frames))
    raw = max(1, int(math.ceil(max(0.1, float(target_sec)) * safe_fps)))
    if raw <= safe_min:
        return safe_min
    rem = (raw - 1) % 4
    snapped = raw if rem == 0 else raw + (4 - rem)
    if snapped > safe_max:
        max_rem = (safe_max - 1) % 4
        return safe_max if max_rem == 0 else safe_max - max_rem
    return snapped


def estimate_vietnamese_narration_duration_sec(
    text: str,
    *,
    words_per_sec: float = 2.5,
    breath_padding_sec: float = 0.45,
    tail_trim_sec: float = 0.3,
    fps: int = 16,
) -> dict[str, Any]:
    """Ước lượng thời lượng đọc lời dẫn tiếng Việt và số frame đề xuất."""
    clean = (text or "").strip()
    word_count = len([w for w in clean.split() if w])
    safe_wps = max(0.5, float(words_per_sec))
    speech_sec = round(word_count / safe_wps, 2) if word_count > 0 else 0.0
    recommended_duration_sec = max(
        3.5, round(speech_sec + float(breath_padding_sec) + float(tail_trim_sec), 2)
    )
    recommended_frames = snap_wan_frame_count(recommended_duration_sec, fps=fps)
    return {
        "word_count": word_count,
        "speech_sec": speech_sec,
        "recommended_duration_sec": recommended_duration_sec,
        "recommended_frames": recommended_frames,
    }


def compute_audio_first_shot_timings(
    shots: list[dict[str, Any]],
    *,
    measured_durations_sec: list[float] | None = None,
    fps: int = 16,
    tail_trim_sec: float = 0.3,
    words_per_sec: float = 2.5,
) -> dict[str, Any]:
    """So sánh thời lượng lời dẫn với thời lượng khả dụng từng cảnh và phát hiện tràn lời."""
    per_shot: list[dict[str, Any]] = []
    warnings_vi: list[str] = []
    total_words = 0
    total_recommended_sec = 0.0

    for idx, shot in enumerate(shots):
        shot_idx = int(shot.get("shot_index", idx + 1))
        narration = str(shot.get("narration_line_vi") or "").strip()
        clip_duration_sec = float(shot.get("duration_sec", 5.0))
        usable_sec = max(1.0, round(clip_duration_sec - float(tail_trim_sec), 2))
        est = estimate_vietnamese_narration_duration_sec(
            narration,
            words_per_sec=words_per_sec,
            tail_trim_sec=tail_trim_sec,
            fps=fps,
        )
        measured = (
            float(measured_durations_sec[idx])
            if measured_durations_sec is not None
            and idx < len(measured_durations_sec)
            and measured_durations_sec[idx] is not None
            else None
        )
        effective_voice_sec = round(measured, 2) if measured is not None else est["speech_sec"]
        recommended_duration_sec = (
            max(3.5, round(effective_voice_sec + 0.45 + float(tail_trim_sec), 2))
            if measured is not None
            else est["recommended_duration_sec"]
        )
        recommended_frames = snap_wan_frame_count(recommended_duration_sec, fps=fps)

        overflow_warning_vi: str | None = None
        if effective_voice_sec > usable_sec:
            overflow_warning_vi = (
                f"Cảnh {shot_idx}: lời dẫn {est['word_count']} từ (~{effective_voice_sec:.1f}s) "
                f"vượt thời lượng clip khả dụng ({usable_sec:.1f}s)."
            )
            warnings_vi.append(overflow_warning_vi)

        total_words += est["word_count"]
        total_recommended_sec = round(total_recommended_sec + recommended_duration_sec, 2)
        per_shot.append(
            {
                "shot_index": shot_idx,
                "word_count": est["word_count"],
                "estimated_voice_sec": effective_voice_sec,
                "clip_duration_sec": clip_duration_sec,
                "usable_sec": usable_sec,
                "recommended_duration_sec": recommended_duration_sec,
                "recommended_frames": recommended_frames,
                "is_overflow": overflow_warning_vi is not None,
                "overflow_warning_vi": overflow_warning_vi,
            }
        )

    return {
        "per_shot": per_shot,
        "total_words": total_words,
        "total_recommended_sec": total_recommended_sec,
        "has_overflow": bool(warnings_vi),
        "warnings_vi": warnings_vi,
    }
