"""Router /api/v1 cho Phòng Cắt Dựng Kiểu LosslessCut & Xuất Bản FFmpeg (Tab 4)."""

from __future__ import annotations

import shlex
import subprocess
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.config import REPO_ROOT
from apps.api.db.models import EditProject, Episode, ExportRecord, StylePackAsset
from apps.api.modules.editor_ffmpeg.assembler import (
    Segment,
    build_trimmed_segments,
    capture_snapshot_png,
    export_lossless,
    export_master,
    export_smart_cut,
    extract_waveform_peaks,
    generate_forced_aligned_srt,
    probe_media,
)
from apps.api.routers.themes_packs import get_db, serialize_asset_safe

router = APIRouter(tags=["losslesscut-video-editor"])


class EditorInitRequest(BaseModel):
    tail_trim_sec: float = Field(default=0.3, ge=0.0, le=2.0)


class EditorSaveRequest(BaseModel):
    segments_json: list[dict[str, Any]]
    streams_json: list[dict[str, Any]] = Field(default_factory=list)
    visual_filters_json: dict[str, Any] = Field(default_factory=dict)
    subtitle_style_json: dict[str, Any] = Field(default_factory=dict)
    cut_mode: Literal["LOSSLESS_KEYFRAME", "SMART_CUT", "MASTER_FILTER"] = "SMART_CUT"


class SnapshotRequest(BaseModel):
    timestamp_sec: float = Field(default=0.5, ge=0.0)
    source_video_path: str | None = None
    save_to_style_pack: bool = False
    asset_name_vi: str = "Ảnh chụp khung hình (Snapshot)"


class PreviewCommandRequest(BaseModel):
    export_mode: Literal["LOSSLESS", "SMART_CUT", "MASTER_RENDER"] = "LOSSLESS"


class EditorExportRequest(BaseModel):
    export_mode: Literal["LOSSLESS", "SMART_CUT", "MASTER_RENDER"] = "LOSSLESS"
    aspect_ratio: Literal["9:16", "16:9", "1:1"] = "9:16"


def _collect_episode_local_media(episode: Episode) -> tuple[list[Path], str | None, str | None, list[str]]:
    outputs = episode.dag_node_outputs_json or {}
    clips: list[dict[str, Any]] = []
    vo_local: str | None = None
    sfx_local: str | None = None
    narrations: list[str] = []

    for entry in outputs.values():
        node_type = entry.get("node_type")
        node_out = entry.get("outputs") or {}
        if node_type == "gen_video":
            vid_p = node_out.get("out_vid") or {}
            clips.extend(vid_p.get("clips") or [])
        elif node_type == "gen_audio":
            aud_p = node_out.get("out_aud") or {}
            vo_local = aud_p.get("voiceLocalPath") or vo_local
            sfx_local = aud_p.get("sfxLocalPath") or sfx_local
            narrations = list(aud_p.get("narrationLines") or narrations)

    clips.sort(key=lambda c: int(c.get("shotIndex", 0)))
    clip_paths = [
        Path(c["localPath"])
        for c in clips
        if c.get("localPath") and Path(c["localPath"]).is_file()
    ]
    return clip_paths, vo_local, sfx_local, narrations


@router.post("/episodes/{episode_id}/editor/init")
async def init_episode_editor(
    episode_id: str,
    req: EditorInitRequest | None = None,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    tail_trim = req.tail_trim_sec if req else 0.3
    clip_paths, vo_local, sfx_local, narrations = _collect_episode_local_media(ep)

    keyframes_idx: list[float] = []
    segments_data: list[dict[str, Any]] = []
    if clip_paths:
        segs = build_trimmed_segments(clip_paths, narrations, tail_trim_sec=tail_trim)
        segments_data = [s.model_dump() for s in segs]
        cursor = 0.0
        for cp in clip_paths:
            meta = probe_media(cp)
            keyframes_idx.extend(round(cursor + kf, 3) for kf in meta.keyframes_index)
            cursor += meta.duration_sec

    waveform_source: Path | None = None
    if vo_local and Path(vo_local).is_file():
        waveform_source = Path(vo_local)
    elif sfx_local and Path(sfx_local).is_file():
        waveform_source = Path(sfx_local)
    elif clip_paths:
        waveform_source = clip_paths[0]
    waveform_peaks = extract_waveform_peaks(waveform_source, num_bins=120) if waveform_source else []

    streams_data: list[dict[str, Any]] = [
        {"id": "stream_video", "type": "video", "codec": "h264", "enabled": True},
    ]
    if vo_local:
        streams_data.append(
            {
                "id": "stream_vo",
                "type": "vo",
                "codec": "pcm_s16le",
                "local_path": vo_local,
                "enabled": True,
                "gain_db": 0.0,
            }
        )
    if sfx_local:
        streams_data.append(
            {
                "id": "stream_sfx",
                "type": "sfx",
                "codec": "pcm_s16le",
                "local_path": sfx_local,
                "enabled": True,
                "ducking": True,
            }
        )
    streams_data.append(
        {"id": "stream_sub", "type": "subtitle", "codec": "srt", "enabled": True}
    )

    proj = (
        await session.execute(select(EditProject).where(EditProject.episode_id == ep.id))
    ).scalar_one_or_none()
    if proj is None:
        proj = EditProject(
            episode_id=ep.id,
            segments_json=segments_data,
            streams_json=streams_data,
            keyframes_index_json=keyframes_idx,
            waveform_peaks_json=waveform_peaks,
            visual_filters_json={"apply_lut": True, "grain_strength": 7},
            subtitle_style_json={"safe_zone_margin_v": 75, "safe_zone_margin_r": 90, "font_size": 16},
            cut_mode="SMART_CUT",
        )
        session.add(proj)
    else:
        proj.segments_json = segments_data
        proj.streams_json = streams_data
        proj.keyframes_index_json = keyframes_idx
        proj.waveform_peaks_json = waveform_peaks

    ep.status = "EDITING"
    await session.commit()
    await session.refresh(proj)
    return {
        "id": proj.id,
        "episode_id": proj.episode_id,
        "cut_mode": proj.cut_mode,
        "segments_json": proj.segments_json,
        "streams_json": proj.streams_json,
        "keyframes_index_json": proj.keyframes_index_json,
        "waveform_peaks_json": proj.waveform_peaks_json,
        "visual_filters_json": proj.visual_filters_json,
        "subtitle_style_json": proj.subtitle_style_json,
    }


@router.get("/episodes/{episode_id}/editor")
async def get_episode_editor(
    episode_id: str, session: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    proj = (
        await session.execute(select(EditProject).where(EditProject.episode_id == episode_id))
    ).scalar_one_or_none()
    if proj is None:
        raise HTTPException(status_code=404, detail="Chưa khởi tạo Dự án Cắt Dựng cho tập này.")
    return {
        "id": proj.id,
        "episode_id": proj.episode_id,
        "cut_mode": proj.cut_mode,
        "segments_json": proj.segments_json,
        "streams_json": proj.streams_json,
        "keyframes_index_json": proj.keyframes_index_json,
        "waveform_peaks_json": proj.waveform_peaks_json,
        "visual_filters_json": proj.visual_filters_json,
        "subtitle_style_json": proj.subtitle_style_json,
    }


@router.put("/episodes/{episode_id}/editor")
async def update_episode_editor(
    episode_id: str,
    req: EditorSaveRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    proj = (
        await session.execute(select(EditProject).where(EditProject.episode_id == episode_id))
    ).scalar_one_or_none()
    if proj is None:
        proj = EditProject(episode_id=episode_id)
        session.add(proj)
    proj.segments_json = req.segments_json
    proj.streams_json = req.streams_json
    proj.visual_filters_json = req.visual_filters_json
    proj.subtitle_style_json = req.subtitle_style_json
    proj.cut_mode = req.cut_mode
    await session.commit()
    await session.refresh(proj)
    return {"id": proj.id, "cut_mode": proj.cut_mode, "segment_count": len(proj.segments_json)}


@router.get("/episodes/{episode_id}/editor/media")
async def stream_editor_preview_media(
    episode_id: str,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> FileResponse:
    """Phát trực tiếp tệp video MP4 hiện hành cho khung xem trước Phòng Cắt Dựng."""
    work_dir: Path = request.app.state.work_dir
    export_dir = (work_dir or (REPO_ROOT / ".scratch" / "dag_runtime")) / episode_id / "editor_exports"
    for candidate_name in ("export_master_render.mp4", "export_smart_cut.mp4", "export_lossless.mp4"):
        cand = export_dir / candidate_name
        if cand.is_file():
            return FileResponse(cand, media_type="video/mp4")

    proj = (
        await session.execute(select(EditProject).where(EditProject.episode_id == episode_id))
    ).scalar_one_or_none()
    if proj is not None:
        for seg in proj.segments_json or []:
            src = seg.get("source_path")
            if src and Path(src).is_file():
                return FileResponse(Path(src), media_type="video/mp4")

    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is not None:
        clip_paths, _, _, _ = _collect_episode_local_media(ep)
        if clip_paths:
            return FileResponse(clip_paths[0], media_type="video/mp4")

    raise HTTPException(status_code=404, detail="Chưa có tệp video MP4 cục bộ để xem trước.")


@router.post("/episodes/{episode_id}/editor/preview-command")
async def preview_ffmpeg_command(
    episode_id: str,
    req: PreviewCommandRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    proj = (
        await session.execute(select(EditProject).where(EditProject.episode_id == episode_id))
    ).scalar_one_or_none()
    if proj is None:
        raise HTTPException(status_code=404, detail="Chưa khởi tạo Dự án Cắt Dựng.")
    kept_count = sum(1 for s in (proj.segments_json or []) if s.get("keep", True))
    vf = proj.visual_filters_json or {}
    sub = proj.subtitle_style_json or {}
    grain = int(vf.get("grain_strength", 7))
    margin_v = int(sub.get("safe_zone_margin_v", 75))
    j_cut_sec = float(vf.get("j_cut_sec", 0.0) or 0.0)
    upscale_mode = str(vf.get("upscale_mode") or "NONE")
    target_fps = vf.get("target_fps")
    enable_ambient = bool(vf.get("enable_ambient_bed", False))

    if req.export_mode == "LOSSLESS":
        cmd = [
            "ffmpeg",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            f"episode_{episode_id}_segments.txt",
            "-c:v",
            "copy",
            "-c:a",
            "aac",
            "-avoid_negative_ts",
            "make_zero",
            "-movflags",
            "+faststart",
            f"exports/{episode_id}_lossless.mp4",
        ]
    elif req.export_mode == "SMART_CUT":
        cmd = [
            "ffmpeg",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            f"episode_{episode_id}_segments.txt",
            "-c:v",
            "libx264",
            "-crf",
            "18",
            "-preset",
            "veryfast",
            "-g",
            "16",
            "-c:a",
            "aac",
            "-avoid_negative_ts",
            "make_zero",
            "-movflags",
            "+faststart",
            f"exports/{episode_id}_smart_cut.mp4",
        ]
    else:
        extra_filters: list[str] = ["lut3d"]
        if upscale_mode == "LANCZOS_1080P":
            extra_filters.append("upscale=1080p:lanczos")
        if target_fps:
            extra_filters.append(f"minterpolate=fps={int(target_fps)}")
        extra_filters.append(f"noise=alls={grain}:allf=t+u")
        extra_filters.append(f"subtitles:MarginV={margin_v}")
        audio_notes = "loudnorm=I=-14.0:TP=-1.5:LRA=11"
        if j_cut_sec > 0:
            audio_notes = f"j_cut={j_cut_sec:.2f}s," + audio_notes
        if enable_ambient:
            audio_notes = "ambient_bed," + audio_notes
        cmd = [
            "ffmpeg",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            f"episode_{episode_id}_segments.txt",
            "-i",
            "vo_48k.wav",
            "-filter_complex",
            f"{','.join(extra_filters)};{audio_notes}",
            "-c:v",
            "libx264",
            "-crf",
            "18",
            "-movflags",
            "+faststart",
            f"exports/{episode_id}_master.mp4",
        ]
    return {
        "export_mode": req.export_mode,
        "kept_segments": kept_count,
        "ffmpeg_command": " ".join(shlex.quote(p) for p in cmd),
    }


@router.post("/episodes/{episode_id}/editor/snapshot", status_code=201)
async def snapshot_editor_frame(
    episode_id: str,
    req: SnapshotRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    src_video: Path | None = None
    if req.source_video_path and Path(req.source_video_path).is_file():
        src_video = Path(req.source_video_path)
    else:
        clip_paths, _, _, _ = _collect_episode_local_media(ep)
        if clip_paths:
            src_video = clip_paths[0]

    if src_video is None:
        raise HTTPException(status_code=422, detail="Không tìm thấy tệp video nguồn để chụp khung hình.")

    work_dir: Path = request.app.state.work_dir
    out_png = work_dir / episode_id / "snapshots" / f"snap_{int(req.timestamp_sec * 1000)}ms.png"
    capture_snapshot_png(src_video, req.timestamp_sec, out_png)
    r2_key = f"episodes/{episode_id}/snapshots/{out_png.name}"

    saved_asset: dict[str, Any] | None = None
    if req.save_to_style_pack:
        asset = StylePackAsset(
            style_pack_version_id=ep.style_pack_version_id,
            asset_type="REF_SCENE",
            name_vi=req.asset_name_vi,
            r2_key=r2_key,
            file_size_bytes=out_png.stat().st_size,
            metadata_json={"local_path": str(out_png), "timestamp_sec": req.timestamp_sec},
            is_secret_ip=False,
        )
        session.add(asset)
        await session.commit()
        await session.refresh(asset)
        saved_asset = serialize_asset_safe(asset)

    return {
        "episode_id": episode_id,
        "snapshot_path": str(out_png),
        "r2_key": r2_key,
        "saved_style_pack_asset": saved_asset,
    }


def _stream_enabled(streams: list[dict[str, Any]], stream_type: str, default: bool = True) -> bool:
    for st in streams:
        if st.get("type") == stream_type:
            return bool(st.get("enabled", default))
    return default


@router.post("/episodes/{episode_id}/editor/export", status_code=201)
async def export_episode_video(
    episode_id: str,
    req: EditorExportRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    proj = (
        await session.execute(select(EditProject).where(EditProject.episode_id == episode_id))
    ).scalar_one_or_none()
    if ep is None or proj is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim hoặc Dự án Cắt Dựng.")

    segments = [Segment.model_validate(s) for s in (proj.segments_json or []) if s.get("source_path")]
    if not segments:
        raise HTTPException(status_code=422, detail="Dự án cắt dựng chưa có phân đoạn video hợp lệ.")

    work_dir: Path = request.app.state.work_dir
    export_dir = (work_dir or (REPO_ROOT / ".scratch" / "dag_runtime")) / episode_id / "editor_exports"
    export_dir.mkdir(parents=True, exist_ok=True)
    srt_path = export_dir / "episode.srt"
    generate_forced_aligned_srt(segments, srt_path)
    out_mp4 = export_dir / f"export_{req.export_mode.lower()}.mp4"

    streams = list(proj.streams_json or [])
    use_vo = _stream_enabled(streams, "vo", True)
    use_sfx = _stream_enabled(streams, "sfx", True)
    use_sub = _stream_enabled(streams, "subtitle", True)
    srt_arg = (
        srt_path
        if use_sub and srt_path.exists() and srt_path.read_text(encoding="utf-8").strip()
        else None
    )

    _, vo_local, sfx_local, _ = _collect_episode_local_media(ep)
    vf = proj.visual_filters_json or {}
    sub_style = proj.subtitle_style_json or {}

    if req.export_mode == "MASTER_RENDER":
        lut_path: Path | None = None
        if vf.get("apply_lut", True):
            lut_row = (
                await session.execute(
                    select(StylePackAsset).where(
                        StylePackAsset.style_pack_version_id == ep.style_pack_version_id,
                        StylePackAsset.asset_type == "COLOR_LUT",
                    )
                )
            ).scalars().first()
            if lut_row:
                cand_lut = (lut_row.metadata_json or {}).get("local_seed_path")
                if cand_lut and Path(cand_lut).is_file():
                    lut_path = Path(cand_lut)

        ambient_path: Path | None = None
        if bool(vf.get("enable_ambient_bed", False)):
            amb_row = (
                await session.execute(
                    select(StylePackAsset).where(
                        StylePackAsset.style_pack_version_id == ep.style_pack_version_id,
                        StylePackAsset.asset_type == "SFX_AMBIENCE",
                    )
                )
            ).scalars().first()
            if amb_row:
                cand_amb = (amb_row.metadata_json or {}).get("local_seed_path")
                if cand_amb and Path(cand_amb).is_file():
                    ambient_path = Path(cand_amb)
            if ambient_path is None and sfx_local and Path(sfx_local).is_file():
                ambient_path = Path(sfx_local)
            if ambient_path is None:
                fallback_amb = export_dir / "ambient_bed.wav"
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
                        "anoisesrc=color=pink:sample_rate=48000:duration=4.0:amplitude=0.05",
                        "-af",
                        "highpass=f=80,lowpass=f=900,volume=0.04",
                        "-ac",
                        "2",
                        "-c:a",
                        "pcm_s16le",
                        str(fallback_amb),
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                ambient_path = fallback_amb

        raw_upscale = str(vf.get("upscale_mode") or "NONE").upper()
        if raw_upscale == "REAL_ESRGAN_1080P":
            upscale_mode_val: Literal["NONE", "LANCZOS_1080P", "REAL_ESRGAN_1080P"] = "REAL_ESRGAN_1080P"
        elif raw_upscale == "LANCZOS_1080P":
            upscale_mode_val = "LANCZOS_1080P"
        else:
            upscale_mode_val = "NONE"
        raw_interp = str(vf.get("interpolation_mode") or "RIFE").upper()
        if raw_interp == "RIFE":
            interp_val: Literal["BLEND", "MCI", "RIFE"] = "RIFE"
        elif raw_interp == "MCI":
            interp_val = "MCI"
        else:
            interp_val = "BLEND"
        raw_fps = vf.get("target_fps")
        target_fps_val = int(raw_fps) if raw_fps else None

        res = export_master(
            segments,
            out_mp4,
            vo_audio_path=Path(vo_local) if use_vo and vo_local and Path(vo_local).is_file() else None,
            sfx_audio_path=Path(sfx_local) if use_sfx and sfx_local and Path(sfx_local).is_file() else None,
            ambient_audio_path=ambient_path,
            j_cut_sec=float(vf.get("j_cut_sec", 0.0) or 0.0),
            dip_to_black_sec=float(vf.get("dip_to_black_sec", 0.0) or 0.0),
            upscale_mode=upscale_mode_val,
            target_fps=target_fps_val,
            interpolation_mode=interp_val,
            lut_cube_path=lut_path,
            subtitle_srt_path=srt_arg,
            aspect_ratio=req.aspect_ratio,
            grain_strength=int(vf.get("grain_strength", 7)),
            subtitle_font_size=int(sub_style.get("font_size", 20)),
            safe_zone_margin_v=int(sub_style.get("safe_zone_margin_v", 75)),
            safe_zone_margin_r=int(sub_style.get("safe_zone_margin_r", 90)),
        )
    elif req.export_mode == "SMART_CUT":
        res = export_smart_cut(segments, out_mp4, subtitle_srt_path=srt_arg)
    else:
        res = export_lossless(segments, out_mp4, subtitle_srt_path=srt_arg)

    r2_key = f"exports/{episode_id}/{out_mp4.name}"
    rec = ExportRecord(
        episode_id=ep.id,
        export_mode=res.export_mode,
        aspect_ratio=req.aspect_ratio,
        resolution="1080p",
        ffmpeg_command_used=res.ffmpeg_command_used,
        output_video_r2_key=r2_key,
        subtitle_srt_r2_key=f"exports/{episode_id}/episode.srt" if srt_arg else None,
        measured_lufs=Decimal(str(res.measured_lufs)) if res.measured_lufs is not None else None,
        duration_sec=Decimal(str(round(res.duration_sec, 2))),
        render_time_ms=res.render_time_ms,
    )
    session.add(rec)
    ep.status = "EXPORTED"
    await session.commit()
    await session.refresh(rec)
    return {
        "export_id": rec.id,
        "export_mode": res.export_mode,
        "output_video_path": res.output_video_path,
        "output_video_r2_key": r2_key,
        "duration_sec": res.duration_sec,
        "render_time_ms": res.render_time_ms,
        "measured_lufs": res.measured_lufs,
        "ffmpeg_command_used": res.ffmpeg_command_used,
    }
