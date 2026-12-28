"""Runners thực thi 9 khối sáng tạo chuẩn (kết nối DB, Prompt Compiler, Vast.ai GPU/Local & FFmpeg)."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.config import REPO_ROOT, Settings
from apps.api.db.models import (
    Episode,
    PromptOntology,
    Series,
    Shot,
    ShotRender,
    StylePack,
    StylePackAsset,
    StylePackVersion,
    Theme,
)
from apps.api.modules.dag_engine.audio_timing import (
    compute_audio_first_shot_timings,
    estimate_vietnamese_narration_duration_sec,
    snap_wan_frame_count,
)
from apps.api.modules.dag_engine.validator import DAGNode
from apps.api.modules.editor_ffmpeg.assembler import (
    build_trimmed_segments,
    export_lossless,
    export_master,
    generate_forced_aligned_srt,
    probe_media,
)
from apps.api.modules.llm_director.adapter import LLMProviderAdapter
from apps.api.modules.llm_director.prompt_compiler import DataDrivenPromptCompiler
from apps.api.modules.themes_packs.r2_storage import R2StorageClient
from apps.api.modules.themes_packs.schemas import (
    BriefSchema,
    EpisodeSeed,
    LoadedStylePackBundle,
    PromptOntologyEntry,
    ShotSeed,
    StylePackVersionConfig,
    ThemeConfig,
)

DEFAULT_BASE_SEED = 420000
_FRAMING_PROGRESSION = ["WIDE", "MEDIUM", "CLOSE_UP", "WIDE"]
_CAMERA_PROGRESSION = ["SLOW_PAN", "DOLLY_IN", "STATIC_BREATH", "CRANE_UP"]


def resolve_audio_first_frames(
    node_config: dict[str, Any],
    *,
    shot_pos_idx: int,
    shot_prompt: dict[str, Any],
    audio_payload: dict[str, Any] | None,
    fps: int,
    default_frames: int = 81,
) -> tuple[int, str]:
    """Xác định số frame cho từng cảnh theo thứ tự ưu tiên Audio-First (dây in_aud -> auto_fit -> cấu hình node)."""
    aud_frames = list((audio_payload or {}).get("perShotRecommendedFrames") or [])
    if 0 <= shot_pos_idx < len(aud_frames):
        try:
            f_val = int(aud_frames[shot_pos_idx])
            if f_val > 0:
                return snap_wan_frame_count(f_val / max(1, fps), fps=fps), "AUDIO_INPUT"
        except (TypeError, ValueError):
            pass

    if bool(node_config.get("audio_first_auto_fit", False)):
        rec = shot_prompt.get("recommended_frames")
        if rec is not None:
            try:
                f_val = int(rec)
                if f_val > 0:
                    return snap_wan_frame_count(f_val / max(1, fps), fps=fps), "AUTO_FIT"
            except (TypeError, ValueError):
                pass

    return int(node_config.get("frames", default_frames)), "NODE_CONFIG"


def build_audio_first_timing_fields(
    narration_lines: list[str],
    *,
    measured_per_shot_sec: list[float] | None = None,
    fps: int = 16,
    tail_trim_sec: float = 0.3,
) -> tuple[list[float], list[int]]:
    """Tính danh sách thời lượng (giây) & số frame khuyến nghị (4k+1) cho từng dòng lời dẫn."""
    per_shot_durs: list[float] = []
    per_shot_frames: list[int] = []
    for idx, line in enumerate(narration_lines):
        if measured_per_shot_sec is not None and idx < len(measured_per_shot_sec):
            eff_dur = max(3.5, round(float(measured_per_shot_sec[idx]) + 0.45 + tail_trim_sec, 2))
            per_shot_durs.append(eff_dur)
            per_shot_frames.append(snap_wan_frame_count(eff_dur, fps=fps))
        else:
            est = estimate_vietnamese_narration_duration_sec(
                line, tail_trim_sec=tail_trim_sec, fps=fps
            )
            per_shot_durs.append(float(est["recommended_duration_sec"]))
            per_shot_frames.append(int(est["recommended_frames"]))
    return per_shot_durs, per_shot_frames


def compute_shot_hash(payload: dict[str, Any]) -> str:
    """Tính SHA-256 cho từng cảnh để cache mịn ở cấp cảnh (sửa 1 cảnh chỉ render lại 1 cảnh)."""
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def resolve_lora_from_style(
    node_config: dict[str, Any],
    style_payload: dict[str, Any] | None,
    asset_type: str = "IMAGE_LORA",
) -> tuple[str, float]:
    """Trích tên file LoRA trên RAM-disk và độ mạnh từ dây style + cấu hình khối."""
    lora_refs = list((style_payload or {}).get("loraRefs") or [])
    matched = next((r for r in lora_refs if r.get("assetType") == asset_type), None)
    if matched is None:
        return "", 0.0
    lora_name = str(matched.get("ramDiskFilename") or "").strip()
    if not lora_name:
        asset_id = str(matched.get("assetId") or "").strip()
        lora_name = f"{asset_id}.safetensors" if asset_id else ""
    if not lora_name:
        return "", 0.0
    raw_strength = node_config.get("lora_strength")
    if raw_strength is None:
        raw_strength = (style_payload or {}).get("loraStrength", 0.85)
    strength = float(raw_strength)
    return (lora_name, strength) if strength > 0 else ("", 0.0)


def split_script_into_shots(
    text_vi: str,
    shot_count: int,
    target_duration_sec: float,
) -> list[dict[str, Any]]:
    """Chia kịch bản tiếng Việt thành đúng shot_count cảnh tất định khi không có seeded shots."""
    count = max(1, min(12, int(shot_count)))
    clean_text = re.sub(r"\s+", " ", (text_vi or "").strip())
    if not clean_text:
        clean_text = "Cảnh toàn không gian mở đầu."

    # Ưu tiên tách theo dòng/câu/mệnh đề
    segments = [
        seg.strip(" ,;.")
        for seg in re.split(r"[\n]+|(?<=[.!?…])\s+", clean_text)
        if seg.strip(" ,;.")
    ]
    if len(segments) < count:
        clause_segs = [
            seg.strip(" ,;.")
            for seg in re.split(r"[\n]+|(?<=[.!?;,…])\s+", clean_text)
            if seg.strip(" ,;.")
        ]
        if len(clause_segs) > len(segments):
            segments = clause_segs

    chunks: list[str] = []
    if len(segments) >= count:
        base_size = len(segments) // count
        rem = len(segments) % count
        cursor = 0
        for i in range(count):
            take = base_size + (1 if i < rem else 0)
            chunks.append(". ".join(segments[cursor : cursor + take]).strip())
            cursor += take
    else:
        words = clean_text.split()
        if len(words) >= count:
            base_w = len(words) // count
            rem_w = len(words) % count
            cursor = 0
            for i in range(count):
                take = base_w + (1 if i < rem_w else 0)
                chunks.append(" ".join(words[cursor : cursor + take]).strip())
                cursor += take
        else:
            chunks = [clean_text for _ in range(count)]

    per_shot_dur = round(float(target_duration_sec) / count, 2)
    shots: list[dict[str, Any]] = []
    for idx, chunk in enumerate(chunks, start=1):
        shots.append(
            {
                "shot_index": idx,
                "duration_sec": per_shot_dur,
                "shot_type": _FRAMING_PROGRESSION[(idx - 1) % len(_FRAMING_PROGRESSION)],
                "camera_motion": _CAMERA_PROGRESSION[(idx - 1) % len(_CAMERA_PROGRESSION)],
                "scene_desc_vi": chunk,
                "narration_line_vi": chunk,
                "sfx_cue_vi": "",
            }
        )
    return shots


def _split_script_with_llm(
    llm_adapter: LLMProviderAdapter,
    text_vi: str,
    shot_count: int,
    target_duration_sec: float,
    system_prompt: str,
) -> list[dict[str, Any]] | None:
    """Nhờ LLM chia kịch bản thành shot_count cảnh có cấu trúc; trả None nếu lỗi parse để fallback."""
    per_dur = round(float(target_duration_sec) / max(1, shot_count), 2)
    prompt = json.dumps(
        {
            "script_vi": text_vi,
            "shot_count": shot_count,
            "duration_per_shot_sec": per_dur,
            "instruction": (
                f"Split the Vietnamese script into EXACTLY {shot_count} distinct cinematic shots. "
                "Keep environment-first framing and natural Vietnamese narration lines. "
                'Return JSON: {"shots": [{"shot_index": 1, "duration_sec": 5.0, "shot_type": "WIDE", '
                '"camera_motion": "SLOW_PAN", "scene_desc_vi": "...", "narration_line_vi": "...", "sfx_cue_vi": "..."}]}'
            ),
        },
        ensure_ascii=False,
        indent=2,
    )
    try:
        res = llm_adapter.generate_text(prompt, system_prompt=system_prompt, json_mode=True)
        parsed = json.loads(res.text)
        raw_list = parsed.get("shots")
        if not isinstance(raw_list, list) or len(raw_list) == 0:
            return None
        normalized: list[dict[str, Any]] = []
        for idx, item in enumerate(raw_list[:shot_count], start=1):
            if not isinstance(item, dict):
                continue
            desc = str(item.get("scene_desc_vi") or "").strip()
            narr = str(item.get("narration_line_vi") or desc).strip()
            if not desc:
                continue
            normalized.append(
                {
                    "shot_index": int(item.get("shot_index", idx)),
                    "duration_sec": float(item.get("duration_sec", per_dur)),
                    "shot_type": str(
                        item.get("shot_type", _FRAMING_PROGRESSION[(idx - 1) % len(_FRAMING_PROGRESSION)])
                    ),
                    "camera_motion": str(
                        item.get("camera_motion", _CAMERA_PROGRESSION[(idx - 1) % len(_CAMERA_PROGRESSION)])
                    ),
                    "scene_desc_vi": desc,
                    "narration_line_vi": narr,
                    "sfx_cue_vi": str(item.get("sfx_cue_vi", "")),
                }
            )
        return normalized if len(normalized) == shot_count else None
    except Exception:
        return None


def _concat_audio_files_ffmpeg(audio_paths: list[Path], output_wav: Path, sample_rate: int = 48000) -> float:
    """Nối nhiều file âm thanh (từ Fan-In in_aud) thành 1 file WAV 48kHz stereo."""
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd: list[str] = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    filter_parts: list[str] = []
    labels: list[str] = []
    for idx, src in enumerate(audio_paths):
        cmd += ["-i", str(src.resolve())]
        filter_parts.append(
            f"[{idx}:a]aresample={sample_rate},aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[a{idx}]"
        )
        labels.append(f"[a{idx}]")
    filter_parts.append(f"{''.join(labels)}concat=n={len(labels)}:v=0:a=1[aout]")
    cmd += [
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[aout]",
        "-ar",
        str(sample_rate),
        "-ac",
        "2",
        "-c:a",
        "pcm_s16le",
        str(output_wav),
    ]
    subprocess.run(cmd, check=True, capture_output=True, text=True)
    return probe_media(output_wav).duration_sec


def _match_ref_for_shot(ref_payload: dict[str, Any] | None, shot_idx: int) -> dict[str, Any] | None:
    frames = list((ref_payload or {}).get("frames") or [])
    if not frames:
        return None
    exact = next((f for f in frames if int(f.get("shotIndex", -1)) == shot_idx), None)
    return exact or frames[0]


def _match_prompt_for_shot(prompt_payload: dict[str, Any] | None, shot_idx: int) -> dict[str, Any]:
    shots = list((prompt_payload or {}).get("shots") or [])
    if not shots:
        return {}
    exact = next((s for s in shots if int(s.get("shot_index", -1)) == shot_idx), None)
    return exact or shots[0]


class PartialNodeExecutionError(RuntimeError):
    """Lỗi xảy ra giữa chừng khi render nhiều cảnh, giữ lại các cảnh đã xong để lần sau chạy tiếp."""

    def __init__(self, message: str, *, partial_outputs: dict[str, Any]) -> None:
        super().__init__(message)
        self.partial_outputs = partial_outputs


@dataclass
class NodeExecutionOutput:
    outputs: dict[str, Any]
    preview: dict[str, Any]
    gpu_cost_usd: float = 0.0
    llm_cost_usd: float = 0.0
    duration_ms: int = 10


class GPUMediaBackend(Protocol):
    """Giao diện trừu tượng thực thi các khối GPU (P1_IMAGE, P2_VIDEO, P3_AUDIO)."""

    async def generate_keyframes(
        self,
        *,
        episode_id: str,
        node: DAGNode,
        shots_payload: list[dict[str, Any]],
        style_payload: dict[str, Any] | None,
        ref_payload: dict[str, Any] | None,
        previous_frames: list[dict[str, Any]] | None = None,
    ) -> NodeExecutionOutput: ...

    async def generate_videos(
        self,
        *,
        episode_id: str,
        node: DAGNode,
        keyframes_payload: dict[str, Any],
        prompt_payload: dict[str, Any] | None,
        style_payload: dict[str, Any] | None,
        audio_payload: dict[str, Any] | None = None,
        previous_clips: list[dict[str, Any]] | None = None,
    ) -> NodeExecutionOutput: ...

    async def generate_audio(
        self,
        *,
        episode_id: str,
        node: DAGNode,
        text_payload: dict[str, Any],
        video_payload: dict[str, Any] | None,
        style_payload: dict[str, Any] | None = None,
    ) -> NodeExecutionOutput: ...


class LocalArtifactGPUBackend:
    """Backend thực thi cục bộ bằng FFmpeg (sinh PNG/MP4/WAV thật để test & dev 0đ GPU)."""

    def __init__(self, work_dir: Path | None = None) -> None:
        self.work_dir = (work_dir or (REPO_ROOT / ".scratch" / "dag_runtime")).resolve()

    def _ep_dir(self, episode_id: str, node_id: str) -> Path:
        p = self.work_dir / episode_id / node_id
        p.mkdir(parents=True, exist_ok=True)
        return p

    async def generate_keyframes(
        self,
        *,
        episode_id: str,
        node: DAGNode,
        shots_payload: list[dict[str, Any]],
        style_payload: dict[str, Any] | None,
        ref_payload: dict[str, Any] | None,
        previous_frames: list[dict[str, Any]] | None = None,
    ) -> NodeExecutionOutput:
        out_dir = self._ep_dir(episode_id, node.id)
        width = int(node.config.get("width", 480))
        height = int(node.config.get("height", 832))
        steps = int(node.config.get("steps", 20))
        base_seed = int(node.config.get("base_seed", DEFAULT_BASE_SEED))
        lora_name, lora_strength = resolve_lora_from_style(node.config, style_payload, "IMAGE_LORA")
        palette = ["#2b3a2e", "#4a2c23", "#362b22", "#3b352a"]

        prev_by_key = {
            (int(f.get("shotIndex", -1)), str(f.get("shotHash", ""))): f
            for f in (previous_frames or [])
            if f.get("shotHash")
        }
        frames: list[dict[str, Any]] = []
        cached_count = 0
        rendered_count = 0
        ref_keys_used: list[str] = []

        for idx, shot in enumerate(shots_payload or [{"shot_index": 1}], start=1):
            shot_idx = int(shot.get("shot_index", idx))
            prompt_text = str(shot.get("compiled_image_prompt") or shot.get("scene_desc_vi") or "")
            neg_text = str(shot.get("compiled_negative_prompt") or "")
            ref_frame = _match_ref_for_shot(ref_payload, shot_idx)
            ref_r2 = str(ref_frame.get("r2Key") or "") if ref_frame else ""
            if ref_r2:
                ref_keys_used.append(ref_r2)
            seed = base_seed + shot_idx
            shot_hash = compute_shot_hash(
                {
                    "shot_index": shot_idx,
                    "prompt": prompt_text,
                    "negative": neg_text,
                    "width": width,
                    "height": height,
                    "steps": steps,
                    "seed": seed,
                    "lora_name": lora_name,
                    "lora_strength": lora_strength,
                    "ref_r2_key": ref_r2,
                }
            )
            cached = prev_by_key.get((shot_idx, shot_hash))
            if cached and cached.get("localPath") and Path(cached["localPath"]).is_file():
                reused = dict(cached)
                reused["cached"] = True
                reused["sourceNodeId"] = node.id
                frames.append(reused)
                cached_count += 1
                continue

            png_path = out_dir / f"shot_{shot_idx:02d}.png"
            color = palette[(shot_idx - 1) % len(palette)]
            try:
                subprocess.run(
                    [
                        "ffmpeg",
                        "-y",
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-f",
                        "lavfi",
                        "-i",
                        f"color=c={color}:s={width}x{height}:d=0.1",
                        "-frames:v",
                        "1",
                        str(png_path),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
            except Exception as exc:
                raise PartialNodeExecutionError(
                    f"Lỗi render keyframe cảnh {shot_idx}: {exc}",
                    partial_outputs={"out_kf": {"count": len(frames), "frames": frames}},
                ) from exc

            r2_key = f"episodes/{episode_id}/keyframes/{node.id}/shot_{shot_idx:02d}.png"
            frames.append(
                {
                    "shotIndex": shot_idx,
                    "sourceNodeId": node.id,
                    "r2Key": r2_key,
                    "localPath": str(png_path),
                    "seed": seed,
                    "qaScore": 4.6,
                    "shotHash": shot_hash,
                    "cached": False,
                    "loraApplied": bool(lora_name),
                    "loraName": lora_name,
                    "loraStrength": lora_strength,
                    "refR2Key": ref_r2 or None,
                    "promptUsed": prompt_text,
                }
            )
            rendered_count += 1

        payload = {"count": len(frames), "frames": frames}
        return NodeExecutionOutput(
            outputs={"out_kf": payload},
            preview={
                "backend_mode": "LOCAL_FFMPEG_PLACEHOLDER",
                "is_sample_media": True,
                "frame_count": len(frames),
                "rendered_shots": rendered_count,
                "cached_shots": cached_count,
                "lora_name": lora_name,
                "lora_strength": lora_strength,
                "ref_keys_used": ref_keys_used,
                "r2_keys": [f["r2Key"] for f in frames],
            },
            gpu_cost_usd=0.0,
            duration_ms=120,
        )

    async def generate_videos(
        self,
        *,
        episode_id: str,
        node: DAGNode,
        keyframes_payload: dict[str, Any],
        prompt_payload: dict[str, Any] | None,
        style_payload: dict[str, Any] | None,
        audio_payload: dict[str, Any] | None = None,
        previous_clips: list[dict[str, Any]] | None = None,
    ) -> NodeExecutionOutput:
        out_dir = self._ep_dir(episode_id, node.id)
        fps = int(node.config.get("fps", 16))
        default_clip_dur = float(node.config.get("clip_duration_sec", 2.0))
        width = int(node.config.get("width", 320))
        height = int(node.config.get("height", 568))
        frames = keyframes_payload.get("frames", []) or [{"shotIndex": 1}]
        lora_name, lora_strength = resolve_lora_from_style(node.config, style_payload, "VIDEO_LORA")

        prev_by_key = {
            (int(c.get("shotIndex", -1)), str(c.get("shotHash", ""))): c
            for c in (previous_clips or [])
            if c.get("shotHash")
        }
        clips: list[dict[str, Any]] = []
        cached_count = 0
        rendered_count = 0
        frame_sources_used: list[str] = []

        for idx, kf in enumerate(frames, start=1):
            shot_idx = int(kf.get("shotIndex", idx))
            shot_prompt = _match_prompt_for_shot(prompt_payload, shot_idx)
            motion_prompt = str(
                shot_prompt.get("compiled_video_prompt")
                or shot_prompt.get("scene_desc_vi")
                or (prompt_payload or {}).get("text")
                or ""
            )
            neg_prompt = str(shot_prompt.get("compiled_negative_prompt") or "")
            target_frames, frame_src = resolve_audio_first_frames(
                node.config,
                shot_pos_idx=idx - 1,
                shot_prompt=shot_prompt,
                audio_payload=audio_payload,
                fps=fps,
                default_frames=int(node.config.get("frames", 81)),
            )
            frame_sources_used.append(frame_src)
            clip_dur = (
                round(target_frames / max(1, fps), 2)
                if frame_src != "NODE_CONFIG"
                else default_clip_dur
            )
            src_png = kf.get("localPath")
            shot_hash = compute_shot_hash(
                {
                    "shot_index": shot_idx,
                    "kf_r2_key": kf.get("r2Key"),
                    "kf_selected_render_id": kf.get("selectedRenderId"),
                    "kf_shot_hash": kf.get("shotHash"),
                    "motion_prompt": motion_prompt,
                    "negative": neg_prompt,
                    "fps": fps,
                    "frames": target_frames,
                    "clip_dur": clip_dur,
                    "width": width,
                    "height": height,
                    "lora_name": lora_name,
                    "lora_strength": lora_strength,
                }
            )
            cached = prev_by_key.get((shot_idx, shot_hash))
            if cached and cached.get("localPath") and Path(cached["localPath"]).is_file():
                reused = dict(cached)
                reused["cached"] = True
                reused["sourceNodeId"] = node.id
                clips.append(reused)
                cached_count += 1
                continue

            mp4_path = out_dir / f"shot_{shot_idx:02d}.mp4"
            if src_png and Path(src_png).is_file():
                cmd = [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-loop",
                    "1",
                    "-i",
                    str(src_png),
                    "-t",
                    f"{clip_dur:.2f}",
                    "-vf",
                    f"scale={width}:{height},format=yuv420p",
                    "-r",
                    str(fps),
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    "-g",
                    str(fps),
                    str(mp4_path),
                ]
            else:
                cmd = [
                    "ffmpeg",
                    "-y",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-f",
                    "lavfi",
                    "-i",
                    f"color=c=#2f3b32:s={width}x{height}:r={fps}:d={clip_dur:.2f}",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "ultrafast",
                    "-pix_fmt",
                    "yuv420p",
                    str(mp4_path),
                ]
            try:
                subprocess.run(cmd, check=True, capture_output=True, text=True)
            except Exception as exc:
                raise PartialNodeExecutionError(
                    f"Lỗi render video cảnh {shot_idx}: {exc}",
                    partial_outputs={"out_vid": {"clipCount": len(clips), "clips": clips}},
                ) from exc

            r2_key = f"episodes/{episode_id}/videos/{node.id}/shot_{shot_idx:02d}.mp4"
            clips.append(
                {
                    "shotIndex": shot_idx,
                    "sourceNodeId": node.id,
                    "r2Key": r2_key,
                    "localPath": str(mp4_path),
                    "durationSec": clip_dur,
                    "fps": fps,
                    "framesUsed": target_frames,
                    "frameSource": frame_src,
                    "shotHash": shot_hash,
                    "cached": False,
                    "keyframeR2KeyUsed": kf.get("r2Key"),
                    "keyframeRenderIdUsed": kf.get("selectedRenderId"),
                    "motionPromptUsed": motion_prompt,
                    "loraApplied": bool(lora_name),
                    "loraStrength": lora_strength,
                }
            )
            rendered_count += 1

        total_sec = round(sum(c["durationSec"] for c in clips), 3)
        payload = {"clipCount": len(clips), "totalSec": total_sec, "clips": clips}
        return NodeExecutionOutput(
            outputs={"out_vid": payload},
            preview={
                "backend_mode": "LOCAL_FFMPEG_PLACEHOLDER",
                "is_sample_media": True,
                "clip_count": len(clips),
                "total_sec": total_sec,
                "rendered_shots": rendered_count,
                "cached_shots": cached_count,
                "prompt_applied": bool(prompt_payload),
                "style_applied": bool(style_payload),
                "audio_first_applied": any(s == "AUDIO_INPUT" for s in frame_sources_used),
                "per_shot_frames": [c.get("framesUsed") for c in clips],
            },
            gpu_cost_usd=0.0,
            duration_ms=260,
        )

    async def generate_audio(
        self,
        *,
        episode_id: str,
        node: DAGNode,
        text_payload: dict[str, Any],
        video_payload: dict[str, Any] | None,
        style_payload: dict[str, Any] | None = None,
    ) -> NodeExecutionOutput:
        out_dir = self._ep_dir(episode_id, node.id)
        narration_lines: list[str] = list(text_payload.get("narrationLines") or [])
        fps = int(node.config.get("fps", 16))
        tail_trim_sec = float(node.config.get("tail_trim_sec", 0.3))
        per_shot_durs, per_shot_frames = build_audio_first_timing_fields(
            narration_lines,
            fps=fps,
            tail_trim_sec=tail_trim_sec,
        )
        computed_total_sec = round(sum(per_shot_durs), 2) if per_shot_durs else 6.8
        total_sec = float((video_payload or {}).get("totalSec") or computed_total_sec)
        audio_first_mode = video_payload is None
        voice_id = str(
            node.config.get("voice_id")
            or (style_payload or {}).get("voiceProfile")
            or "default"
        )

        vo_wav = out_dir / "vo_48k.wav"
        sfx_wav = out_dir / "sfx_48k.wav"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"sine=frequency=220:sample_rate=48000:duration={total_sec:.2f}",
                "-af",
                "volume=0.18",
                str(vo_wav),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                f"anoisesrc=color=pink:sample_rate=48000:duration={total_sec:.2f}:amplitude=0.04",
                str(sfx_wav),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        vo_r2 = f"episodes/{episode_id}/audio/{node.id}/vo_48k.wav"
        sfx_r2 = f"episodes/{episode_id}/audio/{node.id}/sfx_48k.wav"
        payload = {
            "voiceR2Key": vo_r2,
            "voiceLocalPath": str(vo_wav),
            "voiceId": voice_id,
            "sfxR2Keys": [sfx_r2],
            "sfxLocalPath": str(sfx_wav),
            "sfxLicenseMode": "COMMERCIAL_SAFE",
            "bgmR2Key": None,
            "srtR2Key": None,
            "narrationLines": narration_lines,
            "durationSec": total_sec,
            "perShotDurationsSec": per_shot_durs,
            "perShotRecommendedFrames": per_shot_frames,
            "audioFirstMode": audio_first_mode,
            "targetLufs": float(node.config.get("target_lufs", -14.0)),
        }
        return NodeExecutionOutput(
            outputs={"out_aud": payload},
            preview={
                "backend_mode": "LOCAL_FFMPEG_PLACEHOLDER",
                "is_sample_media": True,
                "sfx_license_mode": "COMMERCIAL_SAFE",
                "voice_r2_key": vo_r2,
                "voice_id": voice_id,
                "duration_sec": total_sec,
                "audio_first_mode": audio_first_mode,
                "per_shot_recommended_frames": per_shot_frames,
            },
            gpu_cost_usd=0.0,
            duration_ms=110,
        )


class DAGNodeRunners:
    """Bộ điều phối thực thi cho toàn bộ 9 loại khối trong NODE_CATALOG."""

    def __init__(
        self,
        settings: Settings,
        *,
        llm_adapter: LLMProviderAdapter | None = None,
        gpu_backend: GPUMediaBackend | None = None,
        work_dir: Path | None = None,
    ) -> None:
        self.settings = settings
        self.llm_adapter = llm_adapter
        self.work_dir = (work_dir or (REPO_ROOT / ".scratch" / "dag_runtime")).resolve()
        self.gpu_backend = gpu_backend or LocalArtifactGPUBackend(self.work_dir)

    async def run_node(
        self,
        session: AsyncSession,
        episode: Episode,
        node: DAGNode,
        resolved_inputs: dict[str, Any],
        *,
        previous_output: dict[str, Any] | None = None,
    ) -> NodeExecutionOutput:
        dispatch = {
            "script": self._run_script,
            "stylepack": self._run_stylepack,
            "ref_image": self._run_ref_image,
            "prompt_card": self._run_prompt_card,
            "ai_director": self._run_ai_director,
            "gen_keyframe": self._run_gen_keyframe,
            "gen_video": self._run_gen_video,
            "gen_audio": self._run_gen_audio,
            "post_export": self._run_post_export,
        }
        handler = dispatch[node.type]
        return await handler(session, episode, node, resolved_inputs, previous_output)

    async def _run_script(
        self,
        session: AsyncSession,
        episode: Episode,
        node: DAGNode,
        _inputs: dict[str, Any],
        _previous_output: dict[str, Any] | None,
    ) -> NodeExecutionOutput:
        raw_text = str(node.config.get("raw_script_vi") or episode.raw_script_vi or "").strip()
        title_vi = str(node.config.get("title_vi") or episode.title_vi or "").strip()
        # Chỉ đọc các cảnh gốc do người dùng/seed tạo (source_node_id IS NULL) để cắt vòng lặp ẩn với ai_director
        shots = list(
            (
                await session.execute(
                    select(Shot)
                    .where(Shot.episode_id == episode.id, Shot.source_node_id.is_(None))
                    .order_by(Shot.shot_index.asc())
                )
            ).scalars()
        )
        word_count = len(raw_text.split())
        shots_list = [
            {
                "shot_index": sh.shot_index,
                "duration_sec": float(sh.duration_sec),
                "shot_type": sh.shot_type,
                "camera_motion": sh.camera_motion,
                "scene_desc_vi": sh.scene_desc_vi,
                "narration_line_vi": sh.narration_line_vi,
                "sfx_cue_vi": sh.sfx_cue_vi,
            }
            for sh in shots
        ]
        payload = {
            "title": title_vi,
            "text": raw_text,
            "wordCount": word_count,
            "shots": shots_list,
            "dynamicBriefValues": episode.dynamic_brief_values or {},
            "narrationLines": [sh["narration_line_vi"] for sh in shots_list if sh["narration_line_vi"]],
        }
        return NodeExecutionOutput(
            outputs={"out_script": payload},
            preview={"title_vi": title_vi, "word_count": word_count, "shot_count": len(shots_list)},
        )

    async def _run_stylepack(
        self,
        session: AsyncSession,
        episode: Episode,
        node: DAGNode,
        _inputs: dict[str, Any],
        _previous_output: dict[str, Any] | None,
    ) -> NodeExecutionOutput:
        ver_id = str(node.config.get("style_pack_version_id") or episode.style_pack_version_id)
        ver = (
            await session.execute(
                select(StylePackVersion).where(StylePackVersion.id == ver_id)
            )
        ).scalar_one_or_none()
        if ver is None:
            raise ValueError(f"Không tìm thấy Phiên bản Phong Cách '{ver_id}'.")

        pack = (
            await session.execute(select(StylePack).where(StylePack.id == ver.style_pack_id))
        ).scalar_one()
        theme = (
            await session.execute(select(Theme).where(Theme.id == pack.theme_id))
        ).scalar_one()
        assets = list(
            (
                await session.execute(
                    select(StylePackAsset).where(
                        StylePackAsset.style_pack_version_id == ver.id
                    )
                )
            ).scalars()
        )
        ont_rows = list(
            (
                await session.execute(
                    select(PromptOntology)
                    .where(
                        PromptOntology.style_pack_version_id == ver.id,
                        PromptOntology.is_active.is_(True),
                    )
                    .order_by(PromptOntology.id.asc())
                )
            ).scalars()
        )
        ont_fingerprint = compute_shot_hash(
            {
                "guardrails": list(theme.default_guardrails_json or []),
                "ontologies": [
                    {
                        "id": o.id,
                        "category": o.category,
                        "vi_keyword": o.vi_keyword,
                        "en_visual_expansion": o.en_visual_expansion,
                        "negative_terms": o.negative_terms,
                        "priority": o.priority,
                    }
                    for o in ont_rows
                ],
            }
        )

        # Bảo vệ IP (Rule 01 #2): KHÔNG lộ raw r2_key của tài sản is_secret_ip ra payload preview công khai
        # Chỉ đưa LoRA ở trạng thái 'trained' / 'validated' vào loraRefs để không nạp nhầm LoRA đang 'planned'/'training'.
        lifecycle_rank = {"planned": 0, "training": 1, "trained": 2, "validated": 3}
        lora_status_summary: dict[str, str] = {"image_lora": "planned", "video_lora": "planned"}
        lora_refs: list[dict[str, Any]] = []
        lut_ref: dict[str, Any] | None = None
        sfx_ambience_refs: list[dict[str, Any]] = []
        for asset in assets:
            if asset.asset_type in ("IMAGE_LORA", "VIDEO_LORA"):
                st = str(asset.lifecycle_status or "planned")
                summary_key = "image_lora" if asset.asset_type == "IMAGE_LORA" else "video_lora"
                if lifecycle_rank.get(st, 0) > lifecycle_rank.get(lora_status_summary[summary_key], 0):
                    lora_status_summary[summary_key] = st
                if st in ("trained", "validated"):
                    lora_refs.append(
                        {
                            "assetId": asset.id,
                            "assetType": asset.asset_type,
                            "nameVi": asset.name_vi,
                            "isSecretIp": asset.is_secret_ip,
                            "lifecycleStatus": st,
                            "ramDiskFilename": f"{asset.id}.safetensors",
                        }
                    )
            elif asset.asset_type == "COLOR_LUT" and lut_ref is None:
                lut_ref = {
                    "assetId": asset.id,
                    "nameVi": asset.name_vi,
                    "localSeedPath": (asset.metadata_json or {}).get("local_seed_path"),
                    "r2Key": None if asset.is_secret_ip else asset.r2_key,
                }
            elif asset.asset_type == "SFX_AMBIENCE":
                sfx_ambience_refs.append(
                    {
                        "assetId": asset.id,
                        "nameVi": asset.name_vi,
                        "localSeedPath": (asset.metadata_json or {}).get("local_seed_path"),
                        "r2Key": None if asset.is_secret_ip else asset.r2_key,
                    }
                )

        visual_cfg = ver.visual_config_json or {}
        trigger = str(visual_cfg.get("trigger_token") or f"{pack.slug}_style")
        lora_strength = float(node.config.get("lora_strength", 0.85))
        payload = {
            "packVersionId": ver.id,
            "packSlug": pack.slug,
            "packNameVi": pack.name_vi,
            "versionTag": ver.version_tag,
            "trigger": trigger,
            "loraStrength": lora_strength,
            "loraRefs": lora_refs,
            "loraStatusSummary": lora_status_summary,
            "lutRef": lut_ref,
            "sfxAmbienceRefs": sfx_ambience_refs,
            "voiceProfile": (ver.post_preset_json or {}).get("voice_id", "default"),
            "ontologyFingerprint": ont_fingerprint,
            "ontologyCount": len(ont_rows),
        }
        return NodeExecutionOutput(
            outputs={"out_style": payload},
            preview={
                "style_pack_vi": pack.name_vi,
                "version_tag": ver.version_tag,
                "lora_strength": lora_strength,
                "lora_status_summary": lora_status_summary,
                "ontology_count": len(ont_rows),
                "secret_lora_count": sum(1 for a in lora_refs if a["isSecretIp"]),
                "sfx_ambience_count": len(sfx_ambience_refs),
            },
        )

    async def _run_ref_image(
        self,
        _session: AsyncSession,
        _episode: Episode,
        node: DAGNode,
        _inputs: dict[str, Any],
        _previous_output: dict[str, Any] | None,
    ) -> NodeExecutionOutput:
        keys = list(node.config.get("ref_r2_keys") or [])
        frames = [
            {"shotIndex": i + 1, "r2Key": k, "presignedUrl": None, "seed": None, "qaScore": None}
            for i, k in enumerate(keys)
        ]
        payload = {"count": len(frames), "frames": frames}
        return NodeExecutionOutput(
            outputs={"out_img": payload},
            preview={"ref_count": len(frames)},
        )

    async def _run_prompt_card(
        self,
        _session: AsyncSession,
        _episode: Episode,
        node: DAGNode,
        _inputs: dict[str, Any],
        _previous_output: dict[str, Any] | None,
    ) -> NodeExecutionOutput:
        shot_index = int(node.config.get("shot_index", 1))
        scene_desc_vi = str(node.config.get("scene_desc_vi") or node.config.get("prompt_vi") or "").strip()
        camera_motion = str(node.config.get("camera_motion", "SLOW_PAN"))
        shot_type = str(node.config.get("shot_type", "WIDE"))
        narration_vi = str(node.config.get("narration_line_vi", ""))
        payload = {
            "title": node.label_vi or f"Thẻ Cảnh {shot_index}",
            "text": scene_desc_vi,
            "shots": [
                {
                    "shot_index": shot_index,
                    "source_node_id": node.id,
                    "duration_sec": float(node.config.get("duration_sec", 5.0)),
                    "shot_type": shot_type,
                    "camera_motion": camera_motion,
                    "scene_desc_vi": scene_desc_vi,
                    "compiled_image_prompt": str(node.config.get("compiled_image_prompt") or scene_desc_vi),
                    "compiled_video_prompt": str(node.config.get("compiled_video_prompt") or scene_desc_vi),
                    "compiled_negative_prompt": str(node.config.get("compiled_negative_prompt") or ""),
                    "narration_line_vi": narration_vi,
                    "sfx_cue_vi": str(node.config.get("sfx_cue_vi", "")),
                }
            ],
            "enPrompts": [str(node.config.get("compiled_image_prompt") or scene_desc_vi)],
            "narrationLines": [narration_vi] if narration_vi else [],
        }
        return NodeExecutionOutput(
            outputs={"out_prompt": payload},
            preview={"shot_index": shot_index, "shot_type": shot_type},
        )

    async def _run_ai_director(
        self,
        session: AsyncSession,
        episode: Episode,
        node: DAGNode,
        inputs: dict[str, Any],
        _previous_output: dict[str, Any] | None,
    ) -> NodeExecutionOutput:
        script_in: dict[str, Any] = inputs["in_script"]
        style_in: dict[str, Any] = inputs["in_style"]
        extra_in: dict[str, Any] | None = inputs.get("in_extra")

        ver_id = str(style_in["packVersionId"])
        ver = (
            await session.execute(select(StylePackVersion).where(StylePackVersion.id == ver_id))
        ).scalar_one()
        pack = (
            await session.execute(select(StylePack).where(StylePack.id == ver.style_pack_id))
        ).scalar_one()
        theme = (
            await session.execute(select(Theme).where(Theme.id == pack.theme_id))
        ).scalar_one()
        series = (
            await session.execute(select(Series).where(Series.id == episode.series_id))
        ).scalar_one()
        ont_rows = list(
            (
                await session.execute(
                    select(PromptOntology).where(
                        PromptOntology.style_pack_version_id == ver.id,
                        PromptOntology.is_active.is_(True),
                    )
                )
            ).scalars()
        )

        shot_count = max(1, min(12, int(node.config.get("shot_count", 4))))
        use_llm = bool(node.config.get("use_llm", False)) and (self.llm_adapter is not None)
        raw_shots = list(script_in.get("shots") or [])
        if not raw_shots:
            text_vi = str(script_in.get("text") or episode.raw_script_vi or episode.title_vi)
            if use_llm and self.llm_adapter is not None:
                llm_shots = _split_script_with_llm(
                    self.llm_adapter,
                    text_vi,
                    shot_count,
                    float(series.target_duration_sec),
                    ver.director_system_prompt or "",
                )
                raw_shots = llm_shots or split_script_into_shots(
                    text_vi, shot_count, float(series.target_duration_sec)
                )
            else:
                raw_shots = split_script_into_shots(
                    text_vi, shot_count, float(series.target_duration_sec)
                )

        extra_note = str((extra_in or {}).get("text") or "").strip()
        shot_seeds: list[ShotSeed] = []
        cursor_sec = 0.0
        for idx, s in enumerate(raw_shots, start=1):
            dur_f = float(s.get("duration_sec", 5.0))
            start_s = int(round(cursor_sec))
            cursor_sec += dur_f
            end_s = int(round(cursor_sec))
            tw = f"{start_s:02d}-{end_s:02d}s"
            desc_vi = str(s.get("scene_desc_vi", ""))
            if extra_note:
                desc_vi = f"{desc_vi}. {extra_note}".strip()
            shot_seeds.append(
                ShotSeed(
                    shot_index=int(s.get("shot_index", idx)),
                    time_window=tw,
                    duration_sec=dur_f,
                    shot_type=str(s.get("shot_type", "WIDE")),
                    camera_motion=str(s.get("camera_motion", "SLOW_PAN")),
                    scene_desc_vi=desc_vi,
                    narration_line_vi=str(s.get("narration_line_vi", "")),
                    sfx_cue_vi=str(s.get("sfx_cue_vi", "")),
                )
            )

        visual_cfg = ver.visual_config_json or {}
        bundle = LoadedStylePackBundle(
            seed_dir="<db>",
            theme=ThemeConfig(
                slug=theme.slug,
                name_vi=theme.name_vi,
                description_vi=theme.description_vi or "",
                brief_schema_json=BriefSchema.model_validate(theme.brief_schema_json),
                default_guardrails_json=list(theme.default_guardrails_json or []),
            ),
            style_pack=StylePackVersionConfig(
                theme_slug=theme.slug,
                slug=pack.slug,
                name_vi=pack.name_vi,
                version_tag=ver.version_tag,
                status=ver.status,  # type: ignore[arg-type]
                description_vi=pack.description_vi or "",
                trigger_token=str(visual_cfg.get("trigger_token") or f"{pack.slug}_style"),
                max_character_focus_pct=int(visual_cfg.get("max_character_focus_pct", 20)),
                visual_config_json=visual_cfg,
                post_preset_json=ver.post_preset_json or {},
                director_system_prompt=ver.director_system_prompt or "",
            ),
            ontologies=[
                PromptOntologyEntry(
                    category=o.category,  # type: ignore[arg-type]
                    vi_keyword=o.vi_keyword,
                    en_visual_expansion=o.en_visual_expansion,
                    negative_terms=o.negative_terms or "",
                    priority=o.priority,
                    is_active=o.is_active,
                )
                for o in ont_rows
            ],
            episode=EpisodeSeed(
                episode_number=episode.episode_number,
                title_vi=episode.title_vi,
                aspect_ratio=series.aspect_ratio,  # type: ignore[arg-type]
                target_duration_sec=series.target_duration_sec,
                dynamic_brief_values=episode.dynamic_brief_values or {},
                raw_script_vi=str(script_in.get("text") or episode.raw_script_vi),
                shots=shot_seeds,
            ),
        )

        compiler = DataDrivenPromptCompiler(llm_adapter=self.llm_adapter)
        compiled = compiler.compile_episode(
            bundle,
            use_llm=use_llm,
            series_continuity_config=series.continuity_config_json or {},
        )
        continuity_dict = (
            compiled.continuity_bible.model_dump() if compiled.continuity_bible is not None else None
        )

        raw_shots_out = [
            {**s.model_dump(), "source_node_id": node.id}
            for s in compiled.shots
        ]
        fps_hint = int(node.config.get("fps", 16))
        tail_trim_hint = float(node.config.get("tail_trim_sec", 0.3))
        audio_first_auto_fit = bool(node.config.get("audio_first_auto_fit", False))
        timing_info = compute_audio_first_shot_timings(
            raw_shots_out,
            fps=fps_hint,
            tail_trim_sec=tail_trim_hint,
        )
        shots_out: list[dict[str, Any]] = []
        for s_dict, t_item in zip(raw_shots_out, timing_info["per_shot"]):
            enriched = dict(s_dict)
            enriched["word_count"] = t_item["word_count"]
            enriched["estimated_voice_sec"] = t_item["estimated_voice_sec"]
            enriched["recommended_duration_sec"] = t_item["recommended_duration_sec"]
            enriched["recommended_frames"] = t_item["recommended_frames"]
            enriched["overflow_warning_vi"] = t_item["overflow_warning_vi"]
            if audio_first_auto_fit and t_item["is_overflow"]:
                enriched["duration_sec"] = t_item["recommended_duration_sec"]
            shots_out.append(enriched)

        narration_lines = [str(s.get("narration_line_vi") or "") for s in shots_out if s.get("narration_line_vi")]
        out_shots_payload = {
            "title": episode.title_vi,
            "text": "\n".join(str(s.get("compiled_image_prompt") or "") for s in shots_out),
            "shots": shots_out,
            "enPrompts": [str(s.get("compiled_image_prompt") or "") for s in shots_out],
            "narrationLines": narration_lines,
            "continuityBible": continuity_dict,
        }
        out_narration_payload = {
            "title": episode.title_vi,
            "text": " ".join(narration_lines),
            "shots": shots_out,
            "enPrompts": [],
            "narrationLines": narration_lines,
        }
        return NodeExecutionOutput(
            outputs={
                "out_shots": out_shots_payload,
                "out_narration": out_narration_payload,
            },
            preview={
                "mode": compiled.mode,
                "shot_count": len(shots_out),
                "total_narration_words": timing_info["total_words"],
                "total_recommended_sec": timing_info["total_recommended_sec"],
                "has_narration_overflow": timing_info["has_overflow"],
                "timing_warnings": timing_info["warnings_vi"],
                "audio_first_auto_fit": audio_first_auto_fit,
                "continuity_bible": continuity_dict,
                "opening_hook_warning_vi": (
                    continuity_dict.get("opening_hook_warning_vi") if continuity_dict else None
                ),
            },
            llm_cost_usd=compiled.estimated_llm_cost_usd,
        )

    async def _run_gen_keyframe(
        self,
        _session: AsyncSession,
        episode: Episode,
        node: DAGNode,
        inputs: dict[str, Any],
        previous_output: dict[str, Any] | None,
    ) -> NodeExecutionOutput:
        prompt_in: dict[str, Any] = inputs["in_prompt"]
        shots_payload = list(prompt_in.get("shots") or [])
        prompt_src_by_idx = {
            int(s.get("shot_index", i)): s.get("source_node_id")
            for i, s in enumerate(shots_payload, start=1)
        }
        prev_frames = list(((previous_output or {}).get("out_kf") or {}).get("frames") or [])
        res = await self.gpu_backend.generate_keyframes(
            episode_id=episode.id,
            node=node,
            shots_payload=shots_payload,
            style_payload=inputs.get("in_style"),
            ref_payload=inputs.get("in_ref"),
            previous_frames=prev_frames,
        )
        for frame in (res.outputs.get("out_kf") or {}).get("frames") or []:
            s_idx = int(frame.get("shotIndex", 1))
            if prompt_src_by_idx.get(s_idx) and not frame.get("promptSourceNodeId"):
                frame["promptSourceNodeId"] = prompt_src_by_idx[s_idx]
        return res

    async def _run_gen_video(
        self,
        session: AsyncSession,
        episode: Episode,
        node: DAGNode,
        inputs: dict[str, Any],
        previous_output: dict[str, Any] | None,
    ) -> NodeExecutionOutput:
        kf_payload = dict(inputs["in_kf"] or {})
        raw_frames = [dict(f) for f in (kf_payload.get("frames") or [])]

        # Nối kết quả Cổng Duyệt 1 ngược vào Graph (an toàn theo nhánh source_node_id cho Mẫu 2)
        if raw_frames:
            shots = list(
                (
                    await session.execute(select(Shot).where(Shot.episode_id == episode.id))
                ).scalars()
            )
            shots_by_src_idx = {(sh.source_node_id, sh.shot_index): sh for sh in shots}
            shots_by_idx_list: dict[int, list[Shot]] = {}
            for sh in shots:
                shots_by_idx_list.setdefault(sh.shot_index, []).append(sh)

            selected_ids = [sh.selected_keyframe_render_id for sh in shots if sh.selected_keyframe_render_id]
            renders_by_id: dict[str, ShotRender] = {}
            if selected_ids:
                render_rows = (
                    await session.execute(
                        select(ShotRender).where(ShotRender.id.in_(selected_ids))
                    )
                ).scalars()
                renders_by_id = {r.id: r for r in render_rows}

            for frame in raw_frames:
                s_idx = int(frame.get("shotIndex", 1))
                kf_src = frame.get("sourceNodeId")
                prompt_src = frame.get("promptSourceNodeId")
                sh = (
                    shots_by_src_idx.get((kf_src, s_idx))
                    or shots_by_src_idx.get((prompt_src, s_idx))
                    or shots_by_src_idx.get((None, s_idx))
                )
                if sh is None:
                    candidates = shots_by_idx_list.get(s_idx) or []
                    if len(candidates) == 1:
                        sh = candidates[0]
                if sh is None or not sh.selected_keyframe_render_id:
                    continue
                selected_sr = renders_by_id.get(sh.selected_keyframe_render_id)
                if selected_sr is None:
                    continue
                frame["selectedRenderId"] = selected_sr.id
                if selected_sr.r2_key and selected_sr.r2_key != frame.get("r2Key"):
                    frame["r2Key"] = selected_sr.r2_key
                    snap = selected_sr.params_snapshot_json or {}
                    snap_local = snap.get("local_path") or snap.get("localPath")
                    if snap_local and Path(str(snap_local)).is_file():
                        frame["localPath"] = str(snap_local)
                    frame["approvedOverride"] = True

        kf_payload["frames"] = raw_frames
        prev_clips = list(((previous_output or {}).get("out_vid") or {}).get("clips") or [])
        return await self.gpu_backend.generate_videos(
            episode_id=episode.id,
            node=node,
            keyframes_payload=kf_payload,
            prompt_payload=inputs.get("in_prompt"),
            style_payload=inputs.get("in_style"),
            audio_payload=inputs.get("in_aud"),
            previous_clips=prev_clips,
        )

    async def _run_gen_audio(
        self,
        _session: AsyncSession,
        episode: Episode,
        node: DAGNode,
        inputs: dict[str, Any],
        _previous_output: dict[str, Any] | None,
    ) -> NodeExecutionOutput:
        raw_vid = inputs.get("in_vid")
        merged_video_payload: dict[str, Any] | None = None
        if isinstance(raw_vid, list):
            merged_clips: list[dict[str, Any]] = []
            for vp in raw_vid:
                if isinstance(vp, dict):
                    merged_clips.extend(vp.get("clips") or [])
            merged_clips.sort(key=lambda c: (int(c.get("shotIndex", 0)), str(c.get("sourceNodeId", ""))))
            total_sec = round(sum(float(c.get("durationSec", 0.0)) for c in merged_clips), 3)
            merged_video_payload = {
                "clipCount": len(merged_clips),
                "totalSec": total_sec,
                "clips": merged_clips,
            }
        elif isinstance(raw_vid, dict):
            merged_video_payload = raw_vid

        return await self.gpu_backend.generate_audio(
            episode_id=episode.id,
            node=node,
            text_payload=inputs["in_text"],
            video_payload=merged_video_payload,
            style_payload=inputs.get("in_style"),
        )

    async def _run_post_export(
        self,
        _session: AsyncSession,
        episode: Episode,
        node: DAGNode,
        inputs: dict[str, Any],
        _previous_output: dict[str, Any] | None,
    ) -> NodeExecutionOutput:
        # in_vid và in_aud đều có allow_multiple=True (Fan-In đồng đều cho Mẫu 2)
        vid_inputs_raw = inputs["in_vid"]
        vid_payloads = vid_inputs_raw if isinstance(vid_inputs_raw, list) else [vid_inputs_raw]
        aud_inputs_raw = inputs.get("in_aud")
        aud_payloads = (
            [a for a in aud_inputs_raw if isinstance(a, dict)]
            if isinstance(aud_inputs_raw, list)
            else ([aud_inputs_raw] if isinstance(aud_inputs_raw, dict) else [])
        )
        style_payload: dict[str, Any] | None = inputs.get("in_style")

        merged_clips: list[dict[str, Any]] = []
        for vp in vid_payloads:
            if isinstance(vp, dict):
                merged_clips.extend(vp.get("clips") or [])
        merged_clips.sort(key=lambda c: (int(c.get("shotIndex", 0)), str(c.get("sourceNodeId", ""))))

        local_clip_paths = [
            Path(c["localPath"])
            for c in merged_clips
            if c.get("localPath") and Path(c["localPath"]).is_file()
        ]
        narration_lines: list[str] = []
        vo_paths: list[Path] = []
        sfx_paths: list[Path] = []
        for ap in aud_payloads:
            narration_lines.extend(ap.get("narrationLines") or [])
            vp_local = ap.get("voiceLocalPath")
            if vp_local and Path(vp_local).is_file():
                vo_paths.append(Path(vp_local))
            sp_local = ap.get("sfxLocalPath")
            if sp_local and Path(sp_local).is_file():
                sfx_paths.append(Path(sp_local))

        tail_trim_sec = float(node.config.get("tail_trim_sec", 0.3))
        export_mode = str(node.config.get("export_mode", "LOSSLESS"))

        out_dir = self.work_dir / episode.id / node.id
        out_dir.mkdir(parents=True, exist_ok=True)
        srt_path = out_dir / "subtitles.srt"
        out_mp4 = out_dir / f"episode_{export_mode.lower()}.mp4"

        vo_local_path: Path | None = None
        if len(vo_paths) == 1:
            vo_local_path = vo_paths[0]
        elif len(vo_paths) > 1:
            vo_local_path = out_dir / "merged_vo_48k.wav"
            _concat_audio_files_ffmpeg(vo_paths, vo_local_path)

        sfx_local_path: Path | None = None
        if len(sfx_paths) == 1:
            sfx_local_path = sfx_paths[0]
        elif len(sfx_paths) > 1:
            sfx_local_path = out_dir / "merged_sfx_48k.wav"
            _concat_audio_files_ffmpeg(sfx_paths, sfx_local_path)

        if local_clip_paths:
            segments = build_trimmed_segments(
                local_clip_paths, narration_lines, tail_trim_sec=tail_trim_sec
            )
            generate_forced_aligned_srt(segments, srt_path)
            lut_seed_path = ((style_payload or {}).get("lutRef") or {}).get("localSeedPath")
            lut_path = Path(lut_seed_path) if lut_seed_path and Path(lut_seed_path).is_file() else None

            if export_mode == "MASTER_RENDER" and vo_local_path is not None and vo_local_path.is_file():
                exp_res = export_master(
                    segments,
                    out_mp4,
                    vo_audio_path=vo_local_path,
                    sfx_audio_path=sfx_local_path if sfx_local_path and sfx_local_path.is_file() else None,
                    lut_cube_path=lut_path,
                    subtitle_srt_path=srt_path if narration_lines else None,
                    grain_strength=7,
                    subtitle_font_size=14,
                    safe_zone_margin_v=75,
                    safe_zone_margin_r=40,
                )
            else:
                exp_res = export_lossless(
                    segments,
                    out_mp4,
                    subtitle_srt_path=srt_path if narration_lines else None,
                )

            keyframes_idx = probe_media(out_mp4).keyframes_index
            seg_dicts = [s.model_dump() for s in segments]
            output_r2_key = f"exports/{episode.id}/{out_mp4.name}"
            srt_r2_key = f"exports/{episode.id}/{srt_path.name}" if srt_path.is_file() else None
            r2_uploaded = False
            if self.settings.has_r2:
                try:
                    r2 = R2StorageClient(self.settings)
                    r2.upload_file(self.settings.r2_bucket_vault, output_r2_key, out_mp4)
                    if srt_r2_key and srt_path.is_file():
                        r2.upload_file(self.settings.r2_bucket_vault, srt_r2_key, srt_path)
                    r2_uploaded = True
                except Exception:
                    r2_uploaded = False

            preview = {
                "export_mode": exp_res.export_mode,
                "output_video_r2_key": output_r2_key,
                "subtitle_srt_r2_key": srt_r2_key,
                "r2_uploaded": r2_uploaded,
                "local_video_path": str(out_mp4),
                "subtitle_srt_path": str(srt_path) if srt_path.is_file() else None,
                "duration_sec": exp_res.duration_sec,
                "render_time_ms": exp_res.render_time_ms,
                "measured_lufs": exp_res.measured_lufs,
                "ffmpeg_command_used": exp_res.ffmpeg_command_used,
                "segments": seg_dicts,
                "keyframes_index": keyframes_idx,
                "merged_clip_count": len(merged_clips),
                "merged_audio_count": len(aud_payloads),
            }
            return NodeExecutionOutput(
                outputs={},
                preview=preview,
                duration_ms=exp_res.render_time_ms,
            )

        seg_dicts = [
            {
                "id": f"seg_{idx}_keep",
                "label": f"Cảnh {c.get('shotIndex', idx)}",
                "source_r2_key": c.get("r2Key", ""),
                "start": 0.0,
                "end": max(0.2, round(float(c.get("durationSec", 5.0)) - tail_trim_sec, 3)),
                "keep": True,
                "order": idx - 1,
                "subtitle_vi": narration_lines[idx - 1] if idx - 1 < len(narration_lines) else "",
            }
            for idx, c in enumerate(merged_clips, start=1)
        ]
        return NodeExecutionOutput(
            outputs={},
            preview={
                "export_mode": export_mode,
                "output_video_r2_key": f"exports/{episode.id}/pending_render.mp4",
                "segments": seg_dicts,
                "merged_clip_count": len(merged_clips),
                "merged_audio_count": len(aud_payloads),
            },
            duration_ms=15,
        )
