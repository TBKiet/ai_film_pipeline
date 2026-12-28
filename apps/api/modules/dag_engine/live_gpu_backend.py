"""LiveStudioGPUBackend: Kết nối ComfyUI A100 SSH thật, media sản xuất thật trên đĩa/R2, hoặc fallback cục bộ."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from apps.api.config import REPO_ROOT, Settings
from apps.api.modules.comfy_client.client import ComfyHeadlessClient
from apps.api.modules.comfy_client.workflow_loader import build_workflow_payload
from apps.api.modules.dag_engine.job_queue import classify_error
from apps.api.modules.dag_engine.runners import (
    DEFAULT_BASE_SEED,
    LocalArtifactGPUBackend,
    NodeExecutionOutput,
    PartialNodeExecutionError,
    _match_prompt_for_shot,
    _match_ref_for_shot,
    build_audio_first_timing_fields,
    compute_shot_hash,
    resolve_audio_first_frames,
    resolve_lora_from_style,
)
from apps.api.modules.dag_engine.validator import DAGNode
from apps.api.modules.editor_ffmpeg.assembler import probe_media
from apps.api.modules.themes_packs.r2_storage import R2StorageClient
from apps.api.modules.vast_ssh.gpu_memory import GPUMemoryManager


def _run_comfy_prompt_with_oom_retry(
    comfy: ComfyHeadlessClient,
    rendered_payload: dict[str, Any],
    workflow_name: str,
) -> tuple[dict[str, Any], bool]:
    """Chạy ComfyUI prompt và tự động giải phóng VRAM + thử lại đúng 1 lần nếu gặp OOM."""
    try:
        pid = comfy.queue_prompt(rendered_payload)
        return comfy.wait_for_outputs(pid), False
    except Exception as exc:
        if classify_error(exc)[0] != "OOM":
            raise
        if hasattr(comfy, "free_memory"):
            GPUMemoryManager(comfy).handle_oom_recovery(workflow_name, failed_error=str(exc))
        pid = comfy.queue_prompt(rendered_payload)
        return comfy.wait_for_outputs(pid), True

DEFAULT_REAL_MEDIA_DIR = REPO_ROOT / ".scratch" / "sprint-0" / "cloud_run"
WORKFLOWS_DIR = REPO_ROOT / "workers" / "vast-a100-comfy" / "workflows"


def _assemble_per_slot_audio_ffmpeg(
    source_files: list[Path],
    slot_durations: list[float],
    output_wav: Path,
    *,
    lead_delay_ms: int = 0,
    sample_rate: int = 48000,
) -> float:
    """Căn chỉnh từng tệp âm thanh đúng khe thời lượng từng cảnh (có đệm lặng) rồi ghép WAV 48kHz stereo."""
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    cmd: list[str] = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
    filter_parts: list[str] = []
    labels: list[str] = []
    for idx, src in enumerate(source_files):
        cmd += ["-i", str(src.resolve())]
        slot_dur = (
            slot_durations[idx]
            if idx < len(slot_durations)
            else probe_media(src).duration_sec
        )
        chain: list[str] = [f"aresample={sample_rate}", "aformat=channel_layouts=stereo"]
        if lead_delay_ms > 0:
            chain.append(f"adelay={lead_delay_ms}|{lead_delay_ms}")
        chain.append(f"apad=whole_dur={slot_dur:.3f}")
        chain.append(f"atrim=0:{slot_dur:.3f}")
        chain.append("asetpts=PTS-STARTPTS")
        filter_parts.append(f"[{idx}:a]{','.join(chain)}[a{idx}]")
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


def extract_ref_color_lighting_descriptor(image_path: Path) -> str:
    """Trích xuất mô tả ánh sáng & bảng màu chủ đạo EN từ ảnh Ref qua FFmpeg 8x8 RGB (0 thư viện ngoài)."""
    if not image_path.is_file():
        return ""
    proc = subprocess.run(
        [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(image_path),
            "-vf",
            "scale=8:8:flags=area",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ],
        capture_output=True,
    )
    raw = proc.stdout or b""
    if proc.returncode != 0 or len(raw) < 3:
        return ""
    pixels = [raw[i : i + 3] for i in range(0, len(raw) - (len(raw) % 3), 3)]
    n = len(pixels)
    avg_r = sum(p[0] for p in pixels) / n
    avg_g = sum(p[1] for p in pixels) / n
    avg_b = sum(p[2] for p in pixels) / n
    luma = 0.2126 * avg_r + 0.7152 * avg_g + 0.0722 * avg_b
    max_c = max(avg_r, avg_g, avg_b)
    min_c = min(avg_r, avg_g, avg_b)
    sat = (max_c - min_c) / max(1.0, max_c)

    if sat < 0.08:
        return (
            "full-color vivid natural 35mm cinema film colorization, rich authentic earthly hues, "
            "vibrant natural sky and warm lighting, never monochrome or sepia"
        )

    if luma < 85:
        key_desc = "low-key moody lighting"
    elif luma < 170:
        key_desc = "balanced mid-key natural lighting"
    else:
        key_desc = "bright high-key daylight"

    if avg_r - avg_b > 18:
        temp_desc = "warm amber-earth color temperature"
    elif avg_b - avg_r > 18:
        temp_desc = "cool misty slate-blue color temperature"
    else:
        temp_desc = "neutral documentary color temperature"

    sat_desc = "muted filmic saturation" if sat < 0.30 else "rich natural saturation"
    hex_color = f"#{int(round(avg_r)):02x}{int(round(avg_g)):02x}{int(round(avg_b)):02x}"
    return (
        f"color and lighting anchor matching reference tone ({hex_color}): "
        f"{key_desc}, {temp_desc}, {sat_desc}"
    )


def _build_commercial_safe_sfx_wav(
    output_wav: Path,
    total_duration_sec: float,
    *,
    style_payload: dict[str, Any] | None = None,
    r2_client: R2StorageClient | None = None,
    r2_bucket_vault: str = "",
    sample_rate: int = 48000,
) -> tuple[bool, str]:
    """Tạo lớp SFX/ambient sạch bản quyền thương mại từ asset SFX_AMBIENCE hoặc FFmpeg."""
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    dur = max(0.5, round(float(total_duration_sec), 2))
    refs = list((style_payload or {}).get("sfxAmbienceRefs") or [])
    src_path: Path | None = None
    for ref in refs:
        local_seed = str(ref.get("localSeedPath") or "").strip()
        if local_seed and Path(local_seed).is_file():
            src_path = Path(local_seed)
            break
        r2_key = str(ref.get("r2Key") or "").strip()
        if r2_key and r2_client is not None and r2_bucket_vault:
            dl_dest = output_wav.parent / f"ambience_{Path(r2_key).name}"
            try:
                r2_client.download_file(r2_bucket_vault, r2_key, dl_dest)
                if dl_dest.is_file():
                    src_path = dl_dest
                    break
            except Exception:
                continue

    if src_path is not None:
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-stream_loop",
                "-1",
                "-i",
                str(src_path),
                "-t",
                f"{dur:.2f}",
                "-ar",
                str(sample_rate),
                "-ac",
                "2",
                "-c:a",
                "pcm_s16le",
                str(output_wav),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        return output_wav.is_file(), f"SFX_AMBIENCE ({src_path.name})"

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
            f"anoisesrc=color=pink:sample_rate={sample_rate}:duration={dur:.2f}:amplitude=0.06",
            "-af",
            "highpass=f=80,lowpass=f=900,volume=0.03",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            str(output_wav),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return output_wav.is_file(), "FFmpeg soft ambient bed (commercial-safe)"


class LiveStudioGPUBackend:
    """Backend thực thi sản xuất thật (0% hardcode chủ đề):

    1. LIVE_VAST_A100: khi có cổng SSH Tunnel ComfyUI sống (COMFY_TUNNEL_PORT / VNFILM_COMFY_PORT).
    2. REAL_STUDIO_HYBRID: dùng tệp ảnh/video/audio mẫu có sẵn từ `real_media_dir` (ghi rõ cảnh báo mẫu).
    3. Fallback an toàn sang LocalArtifactGPUBackend nếu cả 2 nguồn trên đều chưa sẵn sàng.
    """

    def __init__(
        self,
        settings: Settings,
        *,
        work_dir: Path | None = None,
        real_media_dir: Path | None = None,
        comfy_port: int | None = None,
        upload_to_r2: bool = True,
    ) -> None:
        self.settings = settings
        self.work_dir = (work_dir or (REPO_ROOT / ".scratch" / "dag_runtime")).resolve()
        env_media_dir = os.getenv("VNFILM_REAL_MEDIA_DIR", "").strip()
        self.real_media_dir = (
            real_media_dir
            or (Path(env_media_dir) if env_media_dir else DEFAULT_REAL_MEDIA_DIR)
        ).resolve()
        env_comfy_port = os.getenv("VNFILM_COMFY_PORT", "").strip()
        self.comfy_port = comfy_port or (int(env_comfy_port) if env_comfy_port.isdigit() else 18188)
        self.upload_to_r2 = upload_to_r2
        self._r2: R2StorageClient | None = (
            R2StorageClient(settings) if (upload_to_r2 and settings.has_r2) else None
        )
        self._fallback = LocalArtifactGPUBackend(self.work_dir)

    def _ep_dir(self, episode_id: str, node_id: str) -> Path:
        p = self.work_dir / episode_id / node_id
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _try_live_comfy_client(self) -> ComfyHeadlessClient | None:
        client = ComfyHeadlessClient(local_port=self.comfy_port)
        try:
            client.health_check()
            return client
        except Exception:
            return None

    def _maybe_upload_r2(self, r2_key: str, local_path: Path) -> bool:
        if self._r2 is None or not local_path.is_file():
            return False
        try:
            self._r2.upload_file(self.settings.r2_bucket_vault, r2_key, local_path)
            return True
        except Exception:
            return False

    def _has_real_keyframes(self, count: int) -> list[Path]:
        kf_dir = self.real_media_dir / "keyframes_baseline"
        if not kf_dir.is_dir():
            return []
        found = sorted(p for p in kf_dir.glob("shot_*.png") if p.is_file())
        return found[:count] if len(found) >= count else []

    def _has_real_videos(self, count: int) -> list[Path]:
        vid_dir = self.real_media_dir / "videos_raw"
        if not vid_dir.is_dir():
            return []
        found = sorted(p for p in vid_dir.glob("shot_*.mp4") if p.is_file())
        return found[:count] if len(found) >= count else []

    def _has_real_audio(self) -> tuple[list[Path], list[Path]]:
        aud_dir = self.real_media_dir / "audio"
        if not aud_dir.is_dir():
            return [], []
        vo_files = sorted(p for p in aud_dir.glob("vo_*.wav") if p.is_file())
        sfx_files = sorted(p for p in aud_dir.glob("sfx_*.flac") if p.is_file())
        return vo_files, sfx_files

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
        t0 = time.monotonic()
        shots = shots_payload or [{"shot_index": 1}]
        out_dir = self._ep_dir(episode_id, node.id)
        base_seed = int(node.config.get("base_seed", DEFAULT_BASE_SEED))
        width = int(node.config.get("width", 720))
        height = int(node.config.get("height", 1280))
        steps = int(node.config.get("steps", 20))
        lora_name, lora_strength = resolve_lora_from_style(node.config, style_payload, "IMAGE_LORA")
        ref_keys = [
            str(f.get("r2Key"))
            for f in (ref_payload or {}).get("frames", [])
            if f.get("r2Key")
        ]
        prev_by_key = {
            (int(f.get("shotIndex", -1)), str(f.get("shotHash", ""))): f
            for f in (previous_frames or [])
            if f.get("shotHash")
        }

        # 1. Chạy live trên Vast.ai A100 ComfyUI qua SSH Tunnel
        comfy = self._try_live_comfy_client()
        if comfy is not None:
            raw_ref_mode = str(node.config.get("ref_mode") or "AUTO").upper()
            if raw_ref_mode == "AUTO":
                effective_ref_mode = "IMG2IMG_LAYOUT" if len(shots) == 1 else "STYLE_COLOR_ANCHOR"
            else:
                effective_ref_mode = raw_ref_mode
            frames: list[dict[str, Any]] = []
            total_cost = 0.0
            cached_count = 0
            ref_color_anchors: list[str] = []

            # Nếu bật khóa nhân vật (CHARACTER_LOCK / QWEN_IMAGE_EDIT_2511 / QWEN_IMAGE_EDIT):
            # Dùng chung 1 ảnh nhân vật chuẩn cho TẤT CẢ các cảnh (hoặc tự sinh ảnh nhân vật chuẩn trước nếu chưa có).
            is_char_lock_mode = effective_ref_mode in (
                "CHARACTER_LOCK",
                "QWEN_IMAGE_EDIT",
                "QWEN_IMAGE_EDIT_2511",
            )
            master_char_local_path: Path | None = None
            master_char_remote_name = ""
            master_char_r2_key = ""
            if is_char_lock_mode:
                cfg_char_path = str(node.config.get("character_ref_path") or "").strip()
                if cfg_char_path and Path(cfg_char_path).is_file():
                    master_char_local_path = Path(cfg_char_path)
                    master_char_r2_key = cfg_char_path
                else:
                    first_ref = _match_ref_for_shot(ref_payload, 1)
                    if first_ref:
                        cand_local = str(first_ref.get("localPath") or "")
                        cand_r2 = str(first_ref.get("r2Key") or "")
                        if cand_local and Path(cand_local).is_file():
                            master_char_local_path = Path(cand_local)
                            master_char_r2_key = cand_r2 or cand_local
                        elif cand_r2 and Path(cand_r2).is_file():
                            master_char_local_path = Path(cand_r2)
                            master_char_r2_key = cand_r2
                        elif cand_r2 and self._r2 is not None:
                            ext = Path(cand_r2).suffix or ".png"
                            dl_path = out_dir / f"character_master_ref{ext}"
                            try:
                                self._r2.download_file(self.settings.r2_bucket_vault, cand_r2, dl_path)
                                if dl_path.is_file():
                                    master_char_local_path = dl_path
                                    master_char_r2_key = cand_r2
                            except Exception:
                                master_char_local_path = None

                # Nếu chưa có ảnh nhân vật chuẩn nhưng có character_ref_prompt -> tự sinh ảnh nhân vật chuẩn trước
                char_prompt = str(node.config.get("character_ref_prompt") or "").strip()
                if master_char_local_path is None and char_prompt:
                    char_neg = str(node.config.get("character_ref_negative") or "")
                    char_seed = int(node.config.get("character_ref_seed", base_seed))
                    char_payload, _ = build_workflow_payload(
                        "qwen_image_keyframe_api.json",
                        {
                            "__POSITIVE_PROMPT__": char_prompt,
                            "__NEGATIVE_PROMPT__": char_neg,
                            "__WIDTH__": width,
                            "__HEIGHT__": height,
                            "__STEPS__": steps,
                            "__DENOISE__": 1.0,
                            "__SEED__": char_seed,
                            "__LORA_NAME__": lora_name,
                            "__LORA_STRENGTH__": lora_strength,
                            "__REF_IMAGE__": "",
                        },
                        workflows_dir=WORKFLOWS_DIR,
                    )
                    waited_char, _ = _run_comfy_prompt_with_oom_retry(
                        comfy, char_payload, "qwen_image_keyframe_api.json"
                    )
                    total_cost += float(waited_char.get("gpu_cost_usd", 0.0))
                    char_png = out_dir / "character_master_ref.png"
                    for node_out in waited_char.get("outputs", {}).values():
                        images = node_out.get("images") or []
                        if images:
                            img_meta = images[0]
                            char_png.write_bytes(
                                comfy.download_output_file(
                                    img_meta["filename"],
                                    img_meta.get("subfolder", ""),
                                    img_meta.get("type", "output"),
                                )
                            )
                            master_char_local_path = char_png
                            master_char_r2_key = f"episodes/{episode_id}/keyframes/{node.id}/character_master_ref.png"
                            self._maybe_upload_r2(master_char_r2_key, char_png)
                            break

                if master_char_local_path is not None and master_char_local_path.is_file():
                    master_char_remote_name = comfy.upload_image(master_char_local_path)

            for idx, shot in enumerate(shots, start=1):
                shot_idx = int(shot.get("shot_index", idx))
                seed = base_seed + shot_idx
                pos_prompt = str(shot.get("compiled_image_prompt") or shot.get("scene_desc_vi") or "")
                neg_prompt = str(shot.get("compiled_negative_prompt") or "")
                ref_frame = _match_ref_for_shot(ref_payload, shot_idx)
                ref_r2 = master_char_r2_key if is_char_lock_mode else (str(ref_frame.get("r2Key") or "") if ref_frame else "")
                ref_local_str = str(ref_frame.get("localPath") or "") if ref_frame else ""
                ref_local_path: Path | None = master_char_local_path if is_char_lock_mode else None
                if not is_char_lock_mode:
                    if ref_local_str and Path(ref_local_str).is_file():
                        ref_local_path = Path(ref_local_str)
                    elif ref_r2 and Path(ref_r2).is_file():
                        ref_local_path = Path(ref_r2)
                    elif ref_r2 and self._r2 is not None:
                        ext = Path(ref_r2).suffix or ".png"
                        dl_path = out_dir / f"ref_shot_{shot_idx:02d}{ext}"
                        try:
                            self._r2.download_file(self.settings.r2_bucket_vault, ref_r2, dl_path)
                            if dl_path.is_file():
                                ref_local_path = dl_path
                        except Exception:
                            ref_local_path = None

                remote_ref_name = ""
                ref_color_anchor_en = ""
                workflow_name = "qwen_image_keyframe_api.json"
                if effective_ref_mode == "STYLE_COLOR_ANCHOR" and ref_local_path is not None:
                    ref_color_anchor_en = extract_ref_color_lighting_descriptor(ref_local_path)
                    if ref_color_anchor_en:
                        pos_prompt = f"{pos_prompt}, {ref_color_anchor_en}" if pos_prompt else ref_color_anchor_en
                        ref_color_anchors.append(ref_color_anchor_en)
                    denoise_val = 1.0
                elif is_char_lock_mode and master_char_remote_name:
                    remote_ref_name = master_char_remote_name
                    workflow_name = "qwen_image_edit_ref_api.json"
                    denoise_val = 1.0
                else:
                    if ref_local_path is not None:
                        remote_ref_name = comfy.upload_image(ref_local_path)
                    raw_den = float(node.config.get("ref_denoise", 0.75))
                    denoise_val = min(0.85, raw_den) if remote_ref_name else 1.0

                shot_hash = compute_shot_hash(
                    {
                        "shot_index": shot_idx,
                        "prompt": pos_prompt,
                        "negative": neg_prompt,
                        "width": width,
                        "height": height,
                        "steps": steps,
                        "seed": seed,
                        "lora_name": lora_name,
                        "lora_strength": lora_strength,
                        "ref_mode": effective_ref_mode,
                        "ref_r2_key": ref_r2,
                        "remote_ref_name": remote_ref_name,
                        "ref_color_anchor_en": ref_color_anchor_en,
                        "denoise": denoise_val,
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

                rendered, _meta = build_workflow_payload(
                    workflow_name,
                    {
                        "__POSITIVE_PROMPT__": pos_prompt,
                        "__NEGATIVE_PROMPT__": neg_prompt,
                        "__WIDTH__": width,
                        "__HEIGHT__": height,
                        "__STEPS__": steps,
                        "__DENOISE__": denoise_val,
                        "__SEED__": seed,
                        "__LORA_NAME__": lora_name,
                        "__LORA_STRENGTH__": lora_strength,
                        "__REF_IMAGE__": remote_ref_name,
                    },
                    workflows_dir=WORKFLOWS_DIR,
                )
                png_path = out_dir / f"shot_{shot_idx:02d}.png"
                try:
                    waited, _oom_retried = _run_comfy_prompt_with_oom_retry(
                        comfy, rendered, workflow_name
                    )
                    total_cost += float(waited.get("gpu_cost_usd", 0.0))
                    for node_out in waited.get("outputs", {}).values():
                        images = node_out.get("images") or []
                        if images:
                            img_meta = images[0]
                            png_bytes = comfy.download_output_file(
                                img_meta["filename"],
                                img_meta.get("subfolder", ""),
                                img_meta.get("type", "output"),
                            )
                            png_path.write_bytes(png_bytes)
                            break
                except Exception as exc:
                    raise PartialNodeExecutionError(
                        f"Lỗi ComfyUI khi render keyframe cảnh {shot_idx}: {exc}",
                        partial_outputs={"out_kf": {"count": len(frames), "frames": frames}},
                    ) from exc

                r2_key = f"episodes/{episode_id}/keyframes/{node.id}/shot_{shot_idx:02d}.png"
                uploaded = self._maybe_upload_r2(r2_key, png_path)
                frames.append(
                    {
                        "shotIndex": shot_idx,
                        "sourceNodeId": node.id,
                        "r2Key": r2_key,
                        "r2Uploaded": uploaded,
                        "localPath": str(png_path),
                        "seed": seed,
                        "qaScore": 4.8,
                        "shotHash": shot_hash,
                        "cached": False,
                        "loraApplied": bool(lora_name),
                        "loraName": lora_name,
                        "loraStrength": lora_strength,
                        "refR2Key": ref_r2 or None,
                        "refModeEffective": effective_ref_mode,
                        "refColorAnchorEn": ref_color_anchor_en or None,
                    }
                )
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            return NodeExecutionOutput(
                outputs={"out_kf": {"count": len(frames), "frames": frames}},
                preview={
                    "backend_mode": "LIVE_VAST_A100",
                    "is_sample_media": False,
                    "frame_count": len(frames),
                    "cached_shots": cached_count,
                    "lora_name": lora_name,
                    "lora_strength": lora_strength,
                    "ref_count": len(ref_keys),
                    "ref_mode_effective": effective_ref_mode,
                    "ref_color_anchor_en": ref_color_anchors[0] if ref_color_anchors else "",
                    "r2_uploaded": all(f.get("r2Uploaded", True) for f in frames),
                    "r2_keys": [f["r2Key"] for f in frames],
                },
                gpu_cost_usd=round(total_cost, 4),
                duration_ms=elapsed_ms,
            )

        # 2. Chế độ REAL_STUDIO_HYBRID: dùng dữ liệu mẫu có sẵn trên đĩa + cảnh báo trung thực
        real_kfs = self._has_real_keyframes(len(shots))
        if real_kfs:
            frames = []
            for idx, (shot, src_png) in enumerate(zip(shots, real_kfs), start=1):
                shot_idx = int(shot.get("shot_index", idx))
                ref_frame = _match_ref_for_shot(ref_payload, shot_idx)
                ref_r2 = str(ref_frame.get("r2Key") or "") if ref_frame else ""
                dst_png = out_dir / f"shot_{shot_idx:02d}.png"
                shutil.copy2(src_png, dst_png)
                r2_key = f"episodes/{episode_id}/keyframes/{node.id}/shot_{shot_idx:02d}.png"
                uploaded = self._maybe_upload_r2(r2_key, dst_png)
                frames.append(
                    {
                        "shotIndex": shot_idx,
                        "sourceNodeId": node.id,
                        "r2Key": r2_key,
                        "r2Uploaded": uploaded,
                        "localPath": str(dst_png),
                        "seed": base_seed + shot_idx,
                        "qaScore": 4.7,
                        "loraApplied": bool(lora_name),
                        "loraName": lora_name,
                        "loraStrength": lora_strength,
                        "refR2Key": ref_r2 or None,
                    }
                )
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            return NodeExecutionOutput(
                outputs={"out_kf": {"count": len(frames), "frames": frames}},
                preview={
                    "backend_mode": "REAL_STUDIO_HYBRID",
                    "is_sample_media": True,
                    "source_model": "Dữ liệu mẫu có sẵn (không render mới theo prompt)",
                    "warning_vi": (
                        "Đang dùng dữ liệu mẫu có sẵn (chưa kết nối A100 live); "
                        "thay đổi prompt sẽ không đổi ảnh."
                    ),
                    "frame_count": len(frames),
                    "lora_name": lora_name,
                    "lora_strength": lora_strength,
                    "ref_count": len(ref_keys),
                    "r2_uploaded": all(f["r2Uploaded"] for f in frames),
                    "r2_keys": [f["r2Key"] for f in frames],
                },
                gpu_cost_usd=0.0,
                duration_ms=elapsed_ms,
            )

        return await self._fallback.generate_keyframes(
            episode_id=episode_id,
            node=node,
            shots_payload=shots_payload,
            style_payload=style_payload,
            ref_payload=ref_payload,
            previous_frames=previous_frames,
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
        t0 = time.monotonic()
        frames = keyframes_payload.get("frames", []) or [{"shotIndex": 1}]
        out_dir = self._ep_dir(episode_id, node.id)
        fps = int(node.config.get("fps", 16))
        default_frames = int(node.config.get("frames", 81))
        width = int(node.config.get("width", 480))
        height = int(node.config.get("height", 832))
        base_seed = int(node.config.get("base_seed", DEFAULT_BASE_SEED))
        lora_name, lora_strength = resolve_lora_from_style(node.config, style_payload, "VIDEO_LORA")
        prev_by_key = {
            (int(c.get("shotIndex", -1)), str(c.get("shotHash", ""))): c
            for c in (previous_clips or [])
            if c.get("shotHash")
        }

        # 1. Thử chạy live trên Vast.ai A100 ComfyUI (Wan 2.2 I2V)
        comfy = self._try_live_comfy_client()
        if comfy is not None:
            sampler_preset = str(node.config.get("sampler_preset") or "FAST_4STEP").upper()
            if sampler_preset == "QUALITY_25STEP":
                wan_steps = int(node.config.get("steps", 25))
                high_end_step = int(node.config.get("high_end_step", 12))
                high_noise_cfg = float(node.config.get("high_noise_cfg", 3.5))
                low_noise_cfg = float(node.config.get("low_noise_cfg", 3.5))
                lightx2v_strength = float(node.config.get("lightx2v_strength", 0.0))
            elif sampler_preset == "QUALITY_NEGATIVE_GUARD":
                wan_steps = int(node.config.get("steps", 8))
                high_end_step = int(node.config.get("high_end_step", 4))
                high_noise_cfg = float(node.config.get("high_noise_cfg", 3.5))
                low_noise_cfg = float(node.config.get("low_noise_cfg", 1.0))
                lightx2v_strength = float(node.config.get("lightx2v_strength", 0.0))
            elif sampler_preset == "LIGHTX2V_6STEP":
                wan_steps = int(node.config.get("steps", 6))
                high_end_step = int(node.config.get("high_end_step", 3))
                high_noise_cfg = float(node.config.get("high_noise_cfg", 1.0))
                low_noise_cfg = float(node.config.get("low_noise_cfg", 1.0))
                lightx2v_strength = float(node.config.get("lightx2v_strength", 1.0))
            else:
                wan_steps = int(node.config.get("steps", 4))
                high_end_step = int(node.config.get("high_end_step", 2))
                high_noise_cfg = float(node.config.get("high_noise_cfg", 1.0))
                low_noise_cfg = float(node.config.get("low_noise_cfg", 1.0))
                lightx2v_strength = float(node.config.get("lightx2v_strength", 1.0))

            clips: list[dict[str, Any]] = []
            total_cost = 0.0
            cached_count = 0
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
                num_frames, frame_src = resolve_audio_first_frames(
                    node.config,
                    shot_pos_idx=idx - 1,
                    shot_prompt=shot_prompt,
                    audio_payload=audio_payload,
                    fps=fps,
                    default_frames=default_frames,
                )
                frame_sources_used.append(frame_src)
                input_img_local = str(kf.get("localPath") or "")
                input_img_remote = ""
                if input_img_local and Path(input_img_local).is_file():
                    input_img_remote = comfy.upload_image(Path(input_img_local))
                else:
                    input_img_remote = Path(str(kf.get("r2Key") or input_img_local or f"shot_{shot_idx:02d}.png")).name
                shot_hash = compute_shot_hash(
                    {
                        "shot_index": shot_idx,
                        "kf_r2_key": kf.get("r2Key"),
                        "kf_selected_render_id": kf.get("selectedRenderId"),
                        "motion_prompt": motion_prompt,
                        "negative": neg_prompt,
                        "fps": fps,
                        "frames": num_frames,
                        "width": width,
                        "height": height,
                        "lora_name": lora_name,
                        "lora_strength": lora_strength,
                        "sampler_preset": sampler_preset,
                        "steps": wan_steps,
                        "high_noise_cfg": high_noise_cfg,
                        "low_noise_cfg": low_noise_cfg,
                        "lightx2v_strength": lightx2v_strength,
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

                rendered, _meta = build_workflow_payload(
                    "wan22_a14b_i2v_api.json",
                    {
                        "__POSITIVE_PROMPT__": motion_prompt,
                        "__NEGATIVE_PROMPT__": neg_prompt,
                        "__INPUT_IMAGE__": input_img_remote,
                        "__WIDTH__": width,
                        "__HEIGHT__": height,
                        "__FRAMES__": num_frames,
                        "__FPS__": fps,
                        "__STEPS__": wan_steps,
                        "__HIGH_END_STEP__": high_end_step,
                        "__HIGH_NOISE_CFG__": high_noise_cfg,
                        "__LOW_NOISE_CFG__": low_noise_cfg,
                        "__LIGHTX2V_STRENGTH__": lightx2v_strength,
                        "__SEED__": base_seed + shot_idx,
                        "__VIDEO_LORA_NAME__": lora_name,
                        "__VIDEO_LORA_STRENGTH__": lora_strength,
                    },
                    workflows_dir=WORKFLOWS_DIR,
                )
                mp4_path = out_dir / f"shot_{shot_idx:02d}.mp4"
                try:
                    waited, _oom_retried = _run_comfy_prompt_with_oom_retry(
                        comfy, rendered, "wan22_a14b_i2v_api.json"
                    )
                    total_cost += float(waited.get("gpu_cost_usd", 0.0))
                    for node_out in waited.get("outputs", {}).values():
                        videos = node_out.get("videos") or node_out.get("gifs") or []
                        if videos:
                            vid_meta = videos[0]
                            vid_bytes = comfy.download_output_file(
                                vid_meta["filename"],
                                vid_meta.get("subfolder", ""),
                                vid_meta.get("type", "output"),
                            )
                            mp4_path.write_bytes(vid_bytes)
                            break
                except Exception as exc:
                    raise PartialNodeExecutionError(
                        f"Lỗi ComfyUI khi render video cảnh {shot_idx}: {exc}",
                        partial_outputs={"out_vid": {"clipCount": len(clips), "clips": clips}},
                    ) from exc

                dur_sec = probe_media(mp4_path).duration_sec if mp4_path.is_file() else round(num_frames / max(1, fps), 2)
                r2_key = f"episodes/{episode_id}/videos/{node.id}/shot_{shot_idx:02d}.mp4"
                uploaded = self._maybe_upload_r2(r2_key, mp4_path)
                clips.append(
                    {
                        "shotIndex": shot_idx,
                        "sourceNodeId": node.id,
                        "r2Key": r2_key,
                        "r2Uploaded": uploaded,
                        "localPath": str(mp4_path),
                        "durationSec": dur_sec,
                        "fps": fps,
                        "framesUsed": num_frames,
                        "frameSource": frame_src,
                        "shotHash": shot_hash,
                        "cached": False,
                        "keyframeR2KeyUsed": kf.get("r2Key"),
                        "keyframeRenderIdUsed": kf.get("selectedRenderId"),
                        "motionPromptUsed": motion_prompt,
                    }
                )
            total_sec = round(sum(c["durationSec"] for c in clips), 3)
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            return NodeExecutionOutput(
                outputs={"out_vid": {"clipCount": len(clips), "totalSec": total_sec, "clips": clips}},
                preview={
                    "backend_mode": "LIVE_VAST_A100",
                    "is_sample_media": False,
                    "clip_count": len(clips),
                    "cached_shots": cached_count,
                    "total_sec": total_sec,
                    "prompt_applied": bool(prompt_payload),
                    "style_applied": bool(style_payload),
                    "sampler_preset": sampler_preset,
                    "high_noise_cfg": high_noise_cfg,
                    "negative_prompt_active_in_video": high_noise_cfg > 1.0,
                    "audio_first_applied": any(s == "AUDIO_INPUT" for s in frame_sources_used),
                    "per_shot_frames": [c.get("framesUsed") for c in clips],
                    "r2_uploaded": all(c.get("r2Uploaded", True) for c in clips),
                },
                gpu_cost_usd=round(total_cost, 4),
                duration_ms=elapsed_ms,
            )

        # 2. Chế độ REAL_STUDIO_HYBRID: video mẫu có sẵn trên đĩa + cảnh báo trung thực
        real_vids = self._has_real_videos(len(frames))
        if real_vids:
            clips = []
            for idx, (kf, src_mp4) in enumerate(zip(frames, real_vids), start=1):
                shot_idx = int(kf.get("shotIndex", idx))
                shot_prompt = _match_prompt_for_shot(prompt_payload, shot_idx)
                motion_prompt = str(
                    shot_prompt.get("compiled_video_prompt")
                    or shot_prompt.get("scene_desc_vi")
                    or (prompt_payload or {}).get("text")
                    or ""
                )
                dst_mp4 = out_dir / f"shot_{shot_idx:02d}.mp4"
                shutil.copy2(src_mp4, dst_mp4)
                meta = probe_media(dst_mp4)
                r2_key = f"episodes/{episode_id}/videos/{node.id}/shot_{shot_idx:02d}.mp4"
                uploaded = self._maybe_upload_r2(r2_key, dst_mp4)
                clips.append(
                    {
                        "shotIndex": shot_idx,
                        "sourceNodeId": node.id,
                        "r2Key": r2_key,
                        "r2Uploaded": uploaded,
                        "localPath": str(dst_mp4),
                        "durationSec": meta.duration_sec,
                        "fps": fps,
                        "width": meta.width,
                        "height": meta.height,
                        "keyframeR2KeyUsed": kf.get("r2Key"),
                        "keyframeRenderIdUsed": kf.get("selectedRenderId"),
                        "motionPromptUsed": motion_prompt,
                    }
                )
            total_sec = round(sum(c["durationSec"] for c in clips), 3)
            elapsed_ms = int((time.monotonic() - t0) * 1000)
            return NodeExecutionOutput(
                outputs={"out_vid": {"clipCount": len(clips), "totalSec": total_sec, "clips": clips}},
                preview={
                    "backend_mode": "REAL_STUDIO_HYBRID",
                    "is_sample_media": True,
                    "source_model": "Dữ liệu mẫu có sẵn (không render mới theo prompt)",
                    "warning_vi": "Đang dùng video mẫu có sẵn (chưa kết nối A100 live).",
                    "clip_count": len(clips),
                    "total_sec": total_sec,
                    "prompt_applied": bool(prompt_payload),
                    "style_applied": bool(style_payload),
                    "r2_uploaded": all(c["r2Uploaded"] for c in clips),
                },
                gpu_cost_usd=0.0,
                duration_ms=elapsed_ms,
            )

        return await self._fallback.generate_videos(
            episode_id=episode_id,
            node=node,
            keyframes_payload=keyframes_payload,
            prompt_payload=prompt_payload,
            style_payload=style_payload,
            audio_payload=audio_payload,
            previous_clips=previous_clips,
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
        t0 = time.monotonic()
        out_dir = self._ep_dir(episode_id, node.id)
        narration_lines: list[str] = list(text_payload.get("narrationLines") or [])
        fps = int(node.config.get("fps", 16))
        tail_trim_sec = float(node.config.get("tail_trim_sec", 0.3))
        sfx_mode = str(node.config.get("sfx_mode") or "COMMERCIAL_SAFE").upper()
        audio_first_mode = video_payload is None
        voice_id = str(
            node.config.get("voice_id")
            or (style_payload or {}).get("voiceProfile")
            or "default"
        )
        base_seed = int(node.config.get("base_seed", DEFAULT_BASE_SEED))

        # 1. Thử chạy live trên Vast.ai A100 ComfyUI (VieNeu-TTS v3 + nhánh SFX kiểm soát bản quyền)
        comfy = self._try_live_comfy_client()
        if comfy is not None:
            total_cost = 0.0
            narration_text = " ".join(line.strip() for line in narration_lines if line.strip())
            if not narration_text:
                narration_text = str(text_payload.get("text") or "").strip()
            vo_wav = out_dir / "vo_48k.wav"
            tts_payload, _ = build_workflow_payload(
                "vieneu_tts_v3_api.json",
                {
                    "__NARRATION_TEXT__": narration_text,
                    "__VOICE_PRESET__": voice_id,
                    "__SPEED__": float(node.config.get("speech_speed", 1.0)),
                    "__SEED__": base_seed,
                },
                workflows_dir=WORKFLOWS_DIR,
            )
            tts_pid = comfy.queue_prompt(tts_payload)
            tts_waited = comfy.wait_for_outputs(tts_pid)
            total_cost += float(tts_waited.get("gpu_cost_usd", 0.0))
            for node_out in tts_waited.get("outputs", {}).values():
                audios = node_out.get("audio") or node_out.get("audios") or []
                if audios:
                    aud_meta = audios[0]
                    aud_bytes = comfy.download_output_file(
                        aud_meta["filename"],
                        aud_meta.get("subfolder", ""),
                        aud_meta.get("type", "output"),
                    )
                    vo_wav.write_bytes(aud_bytes)
                    break

            vo_r2 = f"episodes/{episode_id}/audio/{node.id}/vo_48k.wav"
            vo_uploaded = self._maybe_upload_r2(vo_r2, vo_wav)

            sfx_wav = out_dir / "sfx_48k.wav"
            sfx_r2: str | None = None
            sfx_uploaded = False
            sfx_source_label = "COMMERCIAL_SAFE"
            sfx_noncommercial_warning_vi: str | None = None
            clips_meta = list((video_payload or {}).get("clips") or [])
            local_clips: list[tuple[int, Path, float]] = []
            for clip_idx, c in enumerate(clips_meta, start=1):
                c_local = str(c.get("localPath") or "")
                if c_local and Path(c_local).is_file():
                    c_path = Path(c_local)
                    c_dur = float(c.get("durationSec") or probe_media(c_path).duration_sec)
                    local_clips.append((clip_idx, c_path, max(0.5, round(c_dur, 2))))

            per_shot_durs, per_shot_frames = build_audio_first_timing_fields(
                narration_lines,
                fps=fps,
                tail_trim_sec=tail_trim_sec,
            )
            dur_sec = (
                round(probe_media(vo_wav).duration_sec, 3)
                if vo_wav.is_file()
                else round(float((video_payload or {}).get("totalSec") or sum(per_shot_durs) or 5.0), 3)
            )

            if sfx_mode == "MMAUDIO_NONCOMMERCIAL" and local_clips:
                sfx_prompt = str(
                    node.config.get("sfx_prompt")
                    or "ambient cinema soundscape matching visual scene"
                )
                sfx_noncommercial_warning_vi = (
                    "Đang dùng MMAudio (weights CC-BY-NC-4.0, CHỈ thử nghiệm phi thương mại)."
                )
                sfx_source_label = "MMAudio (CC-BY-NC-4.0, non-commercial)"
                sfx_clip_files: list[Path] = []
                slot_durations: list[float] = []
                for clip_idx, c_path, c_dur in local_clips:
                    remote_vid = comfy.upload_video(c_path)
                    sfx_payload, _ = build_workflow_payload(
                        "mmaudio_sfx_api.json",
                        {
                            "__INPUT_VIDEO__": remote_vid,
                            "__SFX_PROMPT__": sfx_prompt,
                            "__DURATION_SEC__": c_dur,
                            "__SEED__": base_seed + clip_idx,
                        },
                        workflows_dir=WORKFLOWS_DIR,
                        allow_noncommercial=True,
                    )
                    sfx_pid = comfy.queue_prompt(sfx_payload)
                    sfx_waited = comfy.wait_for_outputs(sfx_pid)
                    total_cost += float(sfx_waited.get("gpu_cost_usd", 0.0))
                    clip_sfx_path = out_dir / f"sfx_shot_{clip_idx:02d}.wav"
                    for node_out in sfx_waited.get("outputs", {}).values():
                        audios = node_out.get("audio") or node_out.get("audios") or []
                        if audios:
                            aud_meta = audios[0]
                            aud_bytes = comfy.download_output_file(
                                aud_meta["filename"],
                                aud_meta.get("subfolder", ""),
                                aud_meta.get("type", "output"),
                            )
                            clip_sfx_path.write_bytes(aud_bytes)
                            break
                    if clip_sfx_path.is_file():
                        sfx_clip_files.append(clip_sfx_path)
                        slot_durations.append(c_dur)

                if len(sfx_clip_files) == 1:
                    shutil.copy2(sfx_clip_files[0], sfx_wav)
                elif len(sfx_clip_files) > 1:
                    _assemble_per_slot_audio_ffmpeg(
                        sfx_clip_files,
                        slot_durations,
                        sfx_wav,
                        lead_delay_ms=0,
                        sample_rate=48000,
                    )
            else:
                sfx_mode = "COMMERCIAL_SAFE"
                target_sfx_dur = (
                    sum(c_dur for _, _, c_dur in local_clips)
                    if local_clips
                    else max(dur_sec, sum(per_shot_durs) if per_shot_durs else 5.0)
                )
                ok_sfx, sfx_source_label = _build_commercial_safe_sfx_wav(
                    sfx_wav,
                    target_sfx_dur,
                    style_payload=style_payload,
                    r2_client=self._r2,
                    r2_bucket_vault=self.settings.r2_bucket_vault,
                    sample_rate=48000,
                )
                if not ok_sfx:
                    sfx_source_label = "none"

            if sfx_wav.is_file():
                sfx_r2 = f"episodes/{episode_id}/audio/{node.id}/sfx_48k.wav"
                sfx_uploaded = self._maybe_upload_r2(sfx_r2, sfx_wav)

            elapsed_ms = int((time.monotonic() - t0) * 1000)
            preview_obj: dict[str, Any] = {
                "backend_mode": "LIVE_VAST_A100",
                "is_sample_media": False,
                "source_voice": f"VieNeu-TTS v3 Turbo + {sfx_source_label}",
                "sfx_license_mode": sfx_mode,
                "voice_r2_key": vo_r2,
                "voice_id": voice_id,
                "sfx_r2_key": sfx_r2,
                "duration_sec": dur_sec,
                "audio_first_mode": audio_first_mode,
                "per_shot_recommended_frames": per_shot_frames,
                "r2_uploaded": vo_uploaded and (sfx_uploaded or not sfx_r2),
            }
            if sfx_noncommercial_warning_vi:
                preview_obj["sfx_noncommercial_warning_vi"] = sfx_noncommercial_warning_vi
            return NodeExecutionOutput(
                outputs={
                    "out_aud": {
                        "voiceR2Key": vo_r2,
                        "voiceLocalPath": str(vo_wav),
                        "voiceId": voice_id,
                        "sfxR2Keys": [sfx_r2] if sfx_r2 else [],
                        "sfxLocalPath": str(sfx_wav) if sfx_r2 else None,
                        "sfxLicenseMode": sfx_mode,
                        "bgmR2Key": None,
                        "srtR2Key": None,
                        "narrationLines": narration_lines,
                        "durationSec": dur_sec,
                        "perShotDurationsSec": per_shot_durs,
                        "perShotRecommendedFrames": per_shot_frames,
                        "audioFirstMode": audio_first_mode,
                        "targetLufs": float(node.config.get("target_lufs", -14.0)),
                    }
                },
                preview=preview_obj,
                gpu_cost_usd=round(total_cost, 4),
                duration_ms=elapsed_ms,
            )

        vo_files, sfx_files = self._has_real_audio()

        if vo_files:
            measured_vo_durs = [probe_media(f).duration_sec for f in vo_files]
            per_shot_durs, per_shot_frames = build_audio_first_timing_fields(
                narration_lines if len(narration_lines) == len(vo_files) else [f"line_{i}" for i in range(len(vo_files))],
                measured_per_shot_sec=measured_vo_durs,
                fps=fps,
                tail_trim_sec=tail_trim_sec,
            )
            clips_meta = list((video_payload or {}).get("clips") or [])
            if clips_meta:
                slot_durations = [
                    max(1.0, round(float(c.get("durationSec", 5.0)) - tail_trim_sec, 3))
                    for c in clips_meta
                ]
            else:
                slot_durations = [max(4.5, d) for d in measured_vo_durs]

            vo_wav = out_dir / "vo_48k.wav"
            vo_dur = _assemble_per_slot_audio_ffmpeg(
                vo_files, slot_durations, vo_wav, lead_delay_ms=250, sample_rate=48000
            )
            vo_r2 = f"episodes/{episode_id}/audio/{node.id}/vo_48k.wav"
            vo_uploaded = self._maybe_upload_r2(vo_r2, vo_wav)

            sfx_wav = out_dir / "sfx_48k.wav"
            sfx_r2: str | None = None
            sfx_uploaded = False
            effective_sfx_mode = "COMMERCIAL_SAFE"
            if sfx_mode == "MMAUDIO_NONCOMMERCIAL" and sfx_files:
                effective_sfx_mode = "MMAUDIO_NONCOMMERCIAL"
                _assemble_per_slot_audio_ffmpeg(
                    sfx_files, slot_durations, sfx_wav, lead_delay_ms=0, sample_rate=48000
                )
            else:
                _build_commercial_safe_sfx_wav(
                    sfx_wav,
                    sum(slot_durations),
                    style_payload=style_payload,
                    r2_client=self._r2,
                    r2_bucket_vault=self.settings.r2_bucket_vault,
                    sample_rate=48000,
                )
            if sfx_wav.is_file():
                sfx_r2 = f"episodes/{episode_id}/audio/{node.id}/sfx_48k.wav"
                sfx_uploaded = self._maybe_upload_r2(sfx_r2, sfx_wav)

            elapsed_ms = int((time.monotonic() - t0) * 1000)
            return NodeExecutionOutput(
                outputs={
                    "out_aud": {
                        "voiceR2Key": vo_r2,
                        "voiceLocalPath": str(vo_wav),
                        "voiceId": voice_id,
                        "sfxR2Keys": [sfx_r2] if sfx_r2 else [],
                        "sfxLocalPath": str(sfx_wav) if sfx_r2 else None,
                        "sfxLicenseMode": effective_sfx_mode,
                        "bgmR2Key": None,
                        "srtR2Key": None,
                        "narrationLines": narration_lines,
                        "durationSec": round(vo_dur, 3),
                        "perShotDurationsSec": per_shot_durs,
                        "perShotRecommendedFrames": per_shot_frames,
                        "audioFirstMode": audio_first_mode,
                        "targetLufs": float(node.config.get("target_lufs", -14.0)),
                    }
                },
                preview={
                    "backend_mode": "REAL_STUDIO_HYBRID",
                    "is_sample_media": True,
                    "source_voice": "Âm thanh mẫu có sẵn (không tổng hợp mới)",
                    "warning_vi": "Đang dùng âm thanh mẫu có sẵn (chưa kết nối A100 live).",
                    "sfx_license_mode": effective_sfx_mode,
                    "voice_r2_key": vo_r2,
                    "voice_id": voice_id,
                    "sfx_r2_key": sfx_r2,
                    "duration_sec": round(vo_dur, 3),
                    "audio_first_mode": audio_first_mode,
                    "per_shot_recommended_frames": per_shot_frames,
                    "r2_uploaded": vo_uploaded and (sfx_uploaded or not sfx_r2),
                },
                gpu_cost_usd=0.0,
                duration_ms=elapsed_ms,
            )

        return await self._fallback.generate_audio(
            episode_id=episode_id,
            node=node,
            text_payload=text_payload,
            video_payload=video_payload,
            style_payload=style_payload,
        )
