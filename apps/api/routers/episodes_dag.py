"""Router /api/v1 cho Series, Episodes, Bảng Luồng DAG Node Graph, Trợ lý Đạo diễn & Cổng Duyệt 1-2."""

from __future__ import annotations

import base64
import copy
import mimetypes
import re
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.db.models import (
    Episode,
    GPUInstance,
    Series,
    Shot,
    ShotRender,
    StylePack,
    StylePackAsset,
    StylePackVersion,
    Theme,
)
from apps.api.modules.llm_director.structured_qa import evaluate_episode_structured_qa
from apps.api.modules.dag_engine.catalog import (
    GRAPH_TEMPLATES,
    NODE_CATALOG,
    PORT_TYPE_COLORS,
    GraphTemplateId,
    PhaseGroup,
    build_default_episode_graph,
    build_episode_graph_from_template,
)
from apps.api.modules.dag_engine.executor import mark_downstream_stale_from_nodes
from apps.api.modules.dag_engine.validator import (
    DAGValidationError,
    MissingRequiredPortError,
)
from apps.api.modules.themes_packs.r2_storage import R2StorageClient
from apps.api.modules.themes_packs.schemas import BriefSchema, ThemeConfig
from apps.api.routers.themes_packs import PROTECTED_R2_PLACEHOLDER, get_db

router = APIRouter(tags=["episodes-and-dag-graph"])


class SeriesCreateRequest(BaseModel):
    theme_id: str
    default_pack_version_id: str | None = None
    title_vi: str = Field(min_length=2, max_length=250)
    synopsis_vi: str = ""
    aspect_ratio: Literal["9:16", "16:9", "1:1"] = "9:16"
    target_duration_sec: int = Field(default=20, ge=10, le=60)


class EpisodeCreateRequest(BaseModel):
    series_id: str
    episode_number: int = Field(default=1, ge=1)
    title_vi: str = Field(min_length=2, max_length=250)
    style_pack_version_id: str
    raw_script_vi: str = ""
    dynamic_brief_values: dict[str, Any] = Field(default_factory=dict)
    graph_template: GraphTemplateId = "fast_8"


class ApplyGraphTemplateRequest(BaseModel):
    template_id: GraphTemplateId = "cinematic_11"


class EpisodeUpdateRequest(BaseModel):
    title_vi: str | None = Field(default=None, min_length=2, max_length=250)
    raw_script_vi: str | None = None
    style_pack_version_id: str | None = None
    dynamic_brief_values: dict[str, Any] | None = None


class RunNodeRequest(BaseModel):
    force: bool = False
    stop_after_phase: PhaseGroup | None = None


class DirectorChatRequest(BaseModel):
    message_vi: str = Field(min_length=1)
    target_node_id: str | None = None


class GateApprovalRequest(BaseModel):
    approved: bool = True
    selected_render_id: str | None = None


class BatchEpisodeInput(BaseModel):
    episode_number: int = Field(ge=1)
    title_vi: str = Field(min_length=2, max_length=250)
    raw_script_vi: str = ""
    dynamic_brief_values: dict[str, Any] = Field(default_factory=dict)


class BatchCreateEpisodesRequest(BaseModel):
    style_pack_version_id: str
    require_golden: bool = False
    episodes: list[BatchEpisodeInput] = Field(min_length=1, max_length=20)


class BatchRunEpisodesRequest(BaseModel):
    episode_ids: list[str] = Field(min_length=1, max_length=20)
    mode: Literal["KEYFRAME_ONLY", "FULL_PIPELINE"] = "KEYFRAME_ONLY"
    auto_stop_gpu_after: bool = True
    force_stop_ready_gpu: bool = False


@router.get("/dag/catalog")
async def get_dag_catalog() -> dict[str, Any]:
    return {
        "port_types": PORT_TYPE_COLORS,
        "nodes": {k: v.model_dump() for k, v in NODE_CATALOG.items()},
        "templates": GRAPH_TEMPLATES,
    }


@router.get("/series")
async def list_series(session: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    rows = (await session.execute(select(Series).order_by(Series.created_at.asc()))).scalars()
    return [
        {
            "id": s.id,
            "theme_id": s.theme_id,
            "default_pack_version_id": s.default_pack_version_id,
            "title_vi": s.title_vi,
            "aspect_ratio": s.aspect_ratio,
            "target_duration_sec": s.target_duration_sec,
        }
        for s in rows
    ]


@router.post("/series", status_code=201)
async def create_series(
    req: SeriesCreateRequest, session: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    s = Series(
        theme_id=req.theme_id,
        default_pack_version_id=req.default_pack_version_id,
        title_vi=req.title_vi,
        synopsis_vi=req.synopsis_vi,
        aspect_ratio=req.aspect_ratio,
        target_duration_sec=req.target_duration_sec,
    )
    session.add(s)
    await session.commit()
    await session.refresh(s)
    return {"id": s.id, "title_vi": s.title_vi, "aspect_ratio": s.aspect_ratio}


@router.get("/episodes")
async def list_episodes(session: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    rows = (await session.execute(select(Episode).order_by(Episode.created_at.asc()))).scalars()
    return [
        {
            "id": e.id,
            "series_id": e.series_id,
            "episode_number": e.episode_number,
            "title_vi": e.title_vi,
            "style_pack_version_id": e.style_pack_version_id,
            "status": e.status,
            "total_gpu_cost_usd": float(e.total_gpu_cost_usd),
            "total_llm_cost_usd": float(e.total_llm_cost_usd),
        }
        for e in rows
    ]


@router.post("/episodes", status_code=201)
async def create_episode(
    req: EpisodeCreateRequest, session: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    series = (
        await session.execute(select(Series).where(Series.id == req.series_id))
    ).scalar_one_or_none()
    if series is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Bộ phim (Series).")

    theme = (
        await session.execute(select(Theme).where(Theme.id == series.theme_id))
    ).scalar_one()
    theme_cfg = ThemeConfig(
        slug=theme.slug,
        name_vi=theme.name_vi,
        description_vi=theme.description_vi or "",
        brief_schema_json=BriefSchema.model_validate(theme.brief_schema_json),
        default_guardrails_json=list(theme.default_guardrails_json or []),
    )
    try:
        theme_cfg.validate_brief_values(req.dynamic_brief_values)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    default_graph = build_episode_graph_from_template(
        req.graph_template,
        episode_title_vi=req.title_vi,
        raw_script_vi=req.raw_script_vi,
        style_pack_version_id=req.style_pack_version_id,
    )
    ep = Episode(
        series_id=req.series_id,
        episode_number=req.episode_number,
        title_vi=req.title_vi,
        style_pack_version_id=req.style_pack_version_id,
        raw_script_vi=req.raw_script_vi,
        dynamic_brief_values=req.dynamic_brief_values,
        dag_graph_json=default_graph,
        dag_node_outputs_json={},
        status="DRAFT",
    )
    session.add(ep)
    await session.commit()
    await session.refresh(ep)
    return {
        "id": ep.id,
        "title_vi": ep.title_vi,
        "status": ep.status,
        "dag_graph_json": ep.dag_graph_json,
    }


@router.patch("/episodes/{episode_id}")
async def update_episode(
    episode_id: str,
    req: EpisodeUpdateRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Cập nhật tập đang mở và đồng bộ thẳng với khối Kịch Bản / Gói Phong Cách trên Bảng Luồng."""
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    if req.dynamic_brief_values is not None:
        series = (
            await session.execute(select(Series).where(Series.id == ep.series_id))
        ).scalar_one()
        theme = (
            await session.execute(select(Theme).where(Theme.id == series.theme_id))
        ).scalar_one()
        theme_cfg = ThemeConfig(
            slug=theme.slug,
            name_vi=theme.name_vi,
            description_vi=theme.description_vi or "",
            brief_schema_json=BriefSchema.model_validate(theme.brief_schema_json),
            default_guardrails_json=list(theme.default_guardrails_json or []),
        )
        try:
            theme_cfg.validate_brief_values(req.dynamic_brief_values)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        ep.dynamic_brief_values = req.dynamic_brief_values

    if req.title_vi is not None:
        ep.title_vi = req.title_vi
    if req.raw_script_vi is not None:
        ep.raw_script_vi = req.raw_script_vi
    if req.style_pack_version_id is not None:
        ver = (
            await session.execute(
                select(StylePackVersion).where(StylePackVersion.id == req.style_pack_version_id)
            )
        ).scalar_one_or_none()
        if ver is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy Phiên bản Phong Cách.")
        ep.style_pack_version_id = ver.id

    # Đồng bộ ngược vào khối script & stylepack trong dag_graph_json và lan truyền STALE
    graph_copy = copy.deepcopy(ep.dag_graph_json or {"nodes": [], "edges": []})
    for n in graph_copy.get("nodes", []):
        if not isinstance(n, dict):
            continue
        cfg = n.setdefault("config", {})
        if n.get("type") == "script":
            cfg["title_vi"] = ep.title_vi
            cfg["raw_script_vi"] = ep.raw_script_vi
        elif n.get("type") == "stylepack" and req.style_pack_version_id is not None:
            cfg["style_pack_version_id"] = ep.style_pack_version_id

    executor = request.app.state.dag_executor
    saved = await executor.save_graph_with_stale_propagation(session, ep, graph_copy)
    await session.refresh(ep)
    return {
        "id": ep.id,
        "title_vi": ep.title_vi,
        "raw_script_vi": ep.raw_script_vi,
        "style_pack_version_id": ep.style_pack_version_id,
        "dynamic_brief_values": ep.dynamic_brief_values,
        "status": ep.status,
        "stale_node_ids": saved["stale_node_ids"],
    }


@router.get("/episodes/{episode_id}")
async def get_episode_detail(
    episode_id: str, session: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")
    shots = list(
        (
            await session.execute(
                select(Shot).where(Shot.episode_id == ep.id).order_by(Shot.shot_index.asc())
            )
        ).scalars()
    )
    return {
        "id": ep.id,
        "series_id": ep.series_id,
        "episode_number": ep.episode_number,
        "title_vi": ep.title_vi,
        "style_pack_version_id": ep.style_pack_version_id,
        "raw_script_vi": ep.raw_script_vi,
        "dynamic_brief_values": ep.dynamic_brief_values,
        "dag_graph_json": ep.dag_graph_json,
        "dag_node_outputs_json": ep.dag_node_outputs_json,
        "status": ep.status,
        "total_gpu_cost_usd": float(ep.total_gpu_cost_usd),
        "total_llm_cost_usd": float(ep.total_llm_cost_usd),
        "shots": [
            {
                "id": sh.id,
                "shot_index": sh.shot_index,
                "duration_sec": float(sh.duration_sec),
                "shot_type": sh.shot_type,
                "camera_motion": sh.camera_motion,
                "scene_desc_vi": sh.scene_desc_vi,
                "narration_line_vi": sh.narration_line_vi,
                "is_keyframe_approved": sh.is_keyframe_approved,
                "is_video_approved": sh.is_video_approved,
                "selected_keyframe_render_id": sh.selected_keyframe_render_id,
                "selected_video_render_id": sh.selected_video_render_id,
            }
            for sh in shots
        ],
    }


@router.put("/episodes/{episode_id}/graph")
async def update_episode_graph(
    episode_id: str,
    graph_payload: dict[str, Any],
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    executor = request.app.state.dag_executor
    try:
        return await executor.save_graph_with_stale_propagation(session, ep, graph_payload)
    except DAGValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/episodes/{episode_id}/graph/apply-template")
async def apply_episode_graph_template(
    episode_id: str,
    req: ApplyGraphTemplateRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Đổi mẫu đồ thị (fast_8 / cinematic_11 / lipsync_12) nhưng giữ nguyên kịch bản, Style Pack, ảnh mẫu & giọng đọc."""
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    prev_nodes = (ep.dag_graph_json or {}).get("nodes", [])
    ref_r2_keys: list[str] = []
    voice_id = ""
    title_vi = ep.title_vi
    raw_script_vi = ep.raw_script_vi or ""
    style_pack_version_id = ep.style_pack_version_id

    for n in prev_nodes:
        if not isinstance(n, dict):
            continue
        cfg = n.get("config") or {}
        ntype = n.get("type")
        if ntype == "script":
            if cfg.get("title_vi"):
                title_vi = str(cfg["title_vi"])
            if cfg.get("raw_script_vi"):
                raw_script_vi = str(cfg["raw_script_vi"])
        elif ntype == "stylepack" and cfg.get("style_pack_version_id"):
            style_pack_version_id = str(cfg["style_pack_version_id"])
        elif ntype == "ref_image" and isinstance(cfg.get("ref_r2_keys"), list):
            ref_r2_keys = [str(k) for k in cfg["ref_r2_keys"] if str(k).strip()]
        elif ntype == "gen_audio" and cfg.get("voice_id"):
            voice_id = str(cfg["voice_id"])

    next_graph = build_episode_graph_from_template(
        req.template_id,
        episode_title_vi=title_vi,
        raw_script_vi=raw_script_vi,
        style_pack_version_id=style_pack_version_id,
        ref_r2_keys=ref_r2_keys,
        voice_id=voice_id,
    )
    executor = request.app.state.dag_executor
    saved = await executor.save_graph_with_stale_propagation(session, ep, next_graph)
    return {
        "template_id": req.template_id,
        "dag_graph_json": next_graph,
        **saved,
    }


@router.post("/episodes/{episode_id}/graph/nodes/{node_id}/run")
async def run_single_dag_node(
    episode_id: str,
    node_id: str,
    request: Request,
    req: RunNodeRequest | None = None,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    executor = request.app.state.dag_executor
    try:
        return await executor.execute_node(
            session, ep, node_id, force=bool(req.force if req else False)
        )
    except MissingRequiredPortError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "node_id": exc.node_id,
                "missing_handle": exc.handle,
                "message_vi": exc.message_vi,
            },
        ) from exc
    except DAGValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/episodes/{episode_id}/graph/run-all")
async def run_all_dag_nodes(
    episode_id: str,
    request: Request,
    req: RunNodeRequest | None = None,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    executor = request.app.state.dag_executor
    try:
        return await executor.execute_all(
            session,
            ep,
            force=bool(req.force if req else False),
            stop_after_phase=req.stop_after_phase if req else None,
        )
    except MissingRequiredPortError as exc:
        raise HTTPException(
            status_code=422,
            detail={
                "node_id": exc.node_id,
                "missing_handle": exc.handle,
                "message_vi": exc.message_vi,
            },
        ) from exc
    except DAGValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


class EpisodeAssetUploadRequest(BaseModel):
    category: Literal["ref", "audio", "script"]
    filename: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1)
    attach_to_ref_node: bool = False


def _sanitize_upload_filename(raw_name: str) -> str:
    base = Path(raw_name.replace("\\", "/")).name.strip()
    cleaned = re.sub(r"[^a-zA-Z0-9._\-\u00C0-\u024F\u1E00-\u1EFF]+", "_", base).strip("._")
    if not cleaned or cleaned in (".", ".."):
        raise HTTPException(status_code=422, detail="Tên tệp không hợp lệ.")
    return cleaned


def _episode_upload_dir(request: Request, episode_id: str, category: str) -> Path:
    work_root = request.app.state.dag_executor.runners.work_dir.resolve()
    target = (work_root / episode_id / "uploads" / category).resolve()
    try:
        target.relative_to(work_root)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Đường dẫn thư mục không hợp lệ.") from exc
    return target


@router.get("/episodes/{episode_id}/assets")
async def list_episode_assets(
    episode_id: str,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Tổng hợp toàn bộ tài nguyên của tập phim: kịch bản, phụ đề, ảnh Ref, audio, keyframe, video & Style Pack."""
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    items: list[dict[str, Any]] = []
    counts: dict[str, int] = {
        "script": 0,
        "ref": 0,
        "audio": 0,
        "image": 0,
        "video": 0,
        "style_pack": 0,
    }

    def _add(item: dict[str, Any]) -> None:
        cat = str(item["category"])
        counts[cat] = counts.get(cat, 0) + 1
        items.append(item)

    # 1. Kịch bản gốc của tập
    if (ep.raw_script_vi or "").strip():
        _add(
            {
                "id": f"script_raw_{ep.id}",
                "category": "script",
                "name": f"Kịch bản tập {ep.episode_number}: {ep.title_vi}",
                "source": "Tập phim",
                "mime_type": "text/plain",
                "size_bytes": len(ep.raw_script_vi.encode("utf-8")),
                "r2_key": None,
                "url": None,
                "text_preview": ep.raw_script_vi[:500],
                "is_secret_ip": False,
                "deletable": False,
                "upload_filename": None,
            }
        )

    # 2. Tệp đã tải lên (script, ref, audio)
    for cat in ("script", "ref", "audio"):
        up_dir = _episode_upload_dir(request, episode_id, cat)
        if not up_dir.is_dir():
            continue
        for f in sorted(up_dir.iterdir()):
            if not f.is_file():
                continue
            mime = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
            text_prev: str | None = None
            if cat == "script" and f.stat().st_size <= 100_000:
                try:
                    text_prev = f.read_text(encoding="utf-8", errors="ignore")[:500]
                except Exception:
                    text_prev = None
            _add(
                {
                    "id": f"upload_{cat}_{f.name}",
                    "category": cat,
                    "name": f.name,
                    "source": "Tải lên",
                    "mime_type": mime,
                    "size_bytes": f.stat().st_size,
                    "r2_key": f"episodes/{episode_id}/uploads/{cat}/{f.name}",
                    "local_path": str(f),
                    "url": f"/episodes/{episode_id}/assets/files/{cat}/{f.name}",
                    "text_preview": text_prev,
                    "is_secret_ip": False,
                    "deletable": True,
                    "upload_filename": f.name,
                }
            )

    # 3. Các ảnh Ref đã cấu hình trên khối ref_image (chưa trùng file upload)
    existing_ref_keys = {i.get("r2_key") for i in items if i["category"] == "ref"} | {
        i.get("local_path") for i in items if i["category"] == "ref"
    }
    for node in (ep.dag_graph_json or {}).get("nodes", []):
        if isinstance(node, dict) and node.get("type") == "ref_image":
            nid = str(node.get("id", "ref_image"))
            for idx, rk in enumerate((node.get("config") or {}).get("ref_r2_keys") or []):
                key_str = str(rk).strip()
                if not key_str or key_str in existing_ref_keys:
                    continue
                existing_ref_keys.add(key_str)
                _add(
                    {
                        "id": f"ref_node_{nid}_{idx}",
                        "category": "ref",
                        "name": Path(key_str).name or key_str,
                        "source": f"Khối {node.get('label_vi') or nid}",
                        "mime_type": "image/*",
                        "size_bytes": None,
                        "r2_key": key_str,
                        "url": None,
                        "text_preview": None,
                        "is_secret_ip": False,
                        "deletable": False,
                        "upload_filename": None,
                    }
                )

    # 4. Đầu ra sinh ra từ các khối DAG (gen_keyframe, gen_video, gen_audio, post_export)
    for nid, state in (ep.dag_node_outputs_json or {}).items():
        if not isinstance(state, dict) or state.get("status") != "DONE":
            continue
        node_type = str(state.get("node_type") or "")
        outputs = state.get("outputs") or {}
        preview = state.get("preview") or {}
        is_sample = bool(preview.get("is_sample_media"))
        updated_at = state.get("updated_at") or ""

        if node_type == "gen_keyframe":
            for idx, fr in enumerate((outputs.get("out_kf") or {}).get("frames") or []):
                lp = str(fr.get("localPath") or "")
                sz = Path(lp).stat().st_size if lp and Path(lp).is_file() else None
                _add(
                    {
                        "id": f"kf_{nid}_{idx}",
                        "category": "image",
                        "name": f"Ảnh khung hình — Cảnh {fr.get('shotIndex', idx + 1)}",
                        "source": f"Khối {nid}" + (" (Mẫu)" if is_sample else ""),
                        "mime_type": "image/png",
                        "size_bytes": sz,
                        "r2_key": fr.get("r2Key"),
                        "url": f"/episodes/{episode_id}/nodes/{nid}/media?index={idx}&kind=image&v={updated_at}",
                        "text_preview": None,
                        "is_secret_ip": False,
                        "deletable": False,
                        "upload_filename": None,
                    }
                )
        elif node_type == "gen_video":
            for idx, cl in enumerate((outputs.get("out_vid") or {}).get("clips") or []):
                lp = str(cl.get("localPath") or "")
                sz = Path(lp).stat().st_size if lp and Path(lp).is_file() else None
                _add(
                    {
                        "id": f"vid_{nid}_{idx}",
                        "category": "video",
                        "name": f"Video clip — Cảnh {cl.get('shotIndex', idx + 1)} ({cl.get('durationSec', '?')}s)",
                        "source": f"Khối {nid}" + (" (Mẫu)" if is_sample else ""),
                        "mime_type": "video/mp4",
                        "size_bytes": sz,
                        "r2_key": cl.get("r2Key"),
                        "url": f"/episodes/{episode_id}/nodes/{nid}/media?index={idx}&kind=video&v={updated_at}",
                        "text_preview": None,
                        "is_secret_ip": False,
                        "deletable": False,
                        "upload_filename": None,
                    }
                )
        elif node_type == "gen_audio":
            aud_out = outputs.get("out_aud") or {}
            if aud_out.get("voiceLocalPath"):
                vp = Path(str(aud_out["voiceLocalPath"]))
                _add(
                    {
                        "id": f"aud_vo_{nid}",
                        "category": "audio",
                        "name": f"Giọng đọc (VO) — {aud_out.get('voiceId') or 'default'}",
                        "source": f"Khối {nid}" + (" (Mẫu)" if is_sample else ""),
                        "mime_type": "audio/wav",
                        "size_bytes": vp.stat().st_size if vp.is_file() else None,
                        "r2_key": aud_out.get("voiceR2Key"),
                        "url": f"/episodes/{episode_id}/nodes/{nid}/media?index=0&kind=audio&v={updated_at}",
                        "text_preview": None,
                        "is_secret_ip": False,
                        "deletable": False,
                        "upload_filename": None,
                    }
                )
            if aud_out.get("sfxLocalPath"):
                sp = Path(str(aud_out["sfxLocalPath"]))
                _add(
                    {
                        "id": f"aud_sfx_{nid}",
                        "category": "audio",
                        "name": "Hiệu ứng âm thanh (SFX)",
                        "source": f"Khối {nid}" + (" (Mẫu)" if is_sample else ""),
                        "mime_type": "audio/wav",
                        "size_bytes": sp.stat().st_size if sp.is_file() else None,
                        "r2_key": (aud_out.get("sfxR2Keys") or [None])[0],
                        "url": f"/episodes/{episode_id}/nodes/{nid}/media?index=0&kind=sfx&v={updated_at}",
                        "text_preview": None,
                        "is_secret_ip": False,
                        "deletable": False,
                        "upload_filename": None,
                    }
                )
        elif node_type == "post_export":
            if preview.get("local_video_path"):
                mp = Path(str(preview["local_video_path"]))
                _add(
                    {
                        "id": f"exp_vid_{nid}",
                        "category": "video",
                        "name": f"Phim xuất ({preview.get('export_mode', 'MP4')})",
                        "source": f"Khối {nid}",
                        "mime_type": "video/mp4",
                        "size_bytes": mp.stat().st_size if mp.is_file() else None,
                        "r2_key": preview.get("output_video_r2_key"),
                        "url": f"/episodes/{episode_id}/nodes/{nid}/media?index=0&kind=video&v={updated_at}",
                        "text_preview": None,
                        "is_secret_ip": False,
                        "deletable": False,
                        "upload_filename": None,
                    }
                )
            if preview.get("subtitle_srt_path"):
                srt_p = Path(str(preview["subtitle_srt_path"]))
                if srt_p.is_file():
                    _add(
                        {
                            "id": f"exp_srt_{nid}",
                            "category": "script",
                            "name": "Phụ đề tiếng Việt (.SRT)",
                            "source": f"Khối {nid}",
                            "mime_type": "text/plain",
                            "size_bytes": srt_p.stat().st_size,
                            "r2_key": preview.get("subtitle_srt_r2_key"),
                            "url": None,
                            "text_preview": srt_p.read_text(encoding="utf-8", errors="ignore")[:500],
                            "is_secret_ip": False,
                            "deletable": False,
                            "upload_filename": None,
                        }
                    )

    # 5. Tài sản Gói Phong Cách đang gắn với tập (bảo vệ IP khi is_secret_ip=True)
    sp_assets = list(
        (
            await session.execute(
                select(StylePackAsset).where(
                    StylePackAsset.style_pack_version_id == ep.style_pack_version_id
                )
            )
        ).scalars()
    )
    for asset in sp_assets:
        _add(
            {
                "id": f"sp_{asset.id}",
                "category": "style_pack",
                "name": asset.name_vi,
                "source": asset.asset_type,
                "mime_type": "application/octet-stream",
                "size_bytes": None,
                "r2_key": PROTECTED_R2_PLACEHOLDER if asset.is_secret_ip else asset.r2_key,
                "url": None,
                "text_preview": None,
                "is_secret_ip": bool(asset.is_secret_ip),
                "deletable": False,
                "upload_filename": None,
            }
        )

    return {
        "episode_id": episode_id,
        "counts": counts,
        "total": len(items),
        "items": items,
    }


@router.post("/episodes/{episode_id}/assets/upload", status_code=201)
async def upload_episode_asset(
    episode_id: str,
    req: EpisodeAssetUploadRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Tải tệp Ảnh Ref / Audio / Kịch bản lên Kho Tài Nguyên của tập phim."""
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    safe_name = _sanitize_upload_filename(req.filename)
    try:
        raw_bytes = base64.b64decode(req.content_base64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=422, detail="Nội dung tệp base64 không hợp lệ.") from exc

    up_dir = _episode_upload_dir(request, episode_id, req.category)
    up_dir.mkdir(parents=True, exist_ok=True)
    dest = (up_dir / safe_name).resolve()
    dest.relative_to(up_dir)
    dest.write_bytes(raw_bytes)

    r2_key = f"episodes/{episode_id}/uploads/{req.category}/{safe_name}"
    r2_uploaded = False
    settings = request.app.state.settings
    if settings.has_r2:
        try:
            R2StorageClient(settings).upload_file(settings.r2_bucket_vault, r2_key, dest)
            r2_uploaded = True
        except Exception:
            r2_uploaded = False

    attached_node_id: str | None = None
    if req.category == "ref" and req.attach_to_ref_node:
        graph_copy = copy.deepcopy(ep.dag_graph_json or {"nodes": [], "edges": []})
        ref_node = next(
            (n for n in graph_copy.get("nodes", []) if isinstance(n, dict) and n.get("type") == "ref_image"),
            None,
        )
        if ref_node is not None:
            cfg = ref_node.setdefault("config", {})
            keys = list(cfg.get("ref_r2_keys") or [])
            val = r2_key if r2_uploaded else str(dest)
            if val not in keys:
                keys.append(val)
            cfg["ref_r2_keys"] = keys
            executor = request.app.state.dag_executor
            await executor.save_graph_with_stale_propagation(session, ep, graph_copy)
            attached_node_id = str(ref_node["id"])

    return {
        "episode_id": episode_id,
        "category": req.category,
        "filename": safe_name,
        "size_bytes": len(raw_bytes),
        "r2_key": r2_key,
        "r2_uploaded": r2_uploaded,
        "local_path": str(dest),
        "url": f"/episodes/{episode_id}/assets/files/{req.category}/{safe_name}",
        "attached_ref_node_id": attached_node_id,
    }


@router.get("/episodes/{episode_id}/assets/files/{category}/{filename}")
async def serve_episode_asset_file(
    episode_id: str,
    category: Literal["ref", "audio", "script"],
    filename: str,
    request: Request,
) -> FileResponse:
    safe_name = _sanitize_upload_filename(filename)
    up_dir = _episode_upload_dir(request, episode_id, category)
    target = (up_dir / safe_name).resolve()
    try:
        target.relative_to(up_dir)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Đường dẫn tệp không hợp lệ.") from exc
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp tài nguyên.")
    mime = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
    return FileResponse(path=str(target), media_type=mime, filename=target.name)


@router.delete("/episodes/{episode_id}/assets/files/{category}/{filename}")
async def delete_episode_asset_file(
    episode_id: str,
    category: Literal["ref", "audio", "script"],
    filename: str,
    request: Request,
) -> dict[str, Any]:
    safe_name = _sanitize_upload_filename(filename)
    up_dir = _episode_upload_dir(request, episode_id, category)
    target = (up_dir / safe_name).resolve()
    try:
        target.relative_to(up_dir)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Đường dẫn tệp không hợp lệ.") from exc
    if not target.is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp tài nguyên.")
    target.unlink()
    return {"deleted": True, "episode_id": episode_id, "category": category, "filename": safe_name}


@router.get("/episodes/{episode_id}/nodes/{node_id}/media")
async def stream_dag_node_media(
    episode_id: str,
    node_id: str,
    request: Request,
    index: int = 0,
    kind: Literal["auto", "image", "video", "audio", "sfx"] = "auto",
    session: AsyncSession = Depends(get_db),
) -> FileResponse:
    """Phục vụ xem trước ảnh/video/audio thật của từng khối ngay trên Bảng Luồng Node Graph."""
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    node_state = (ep.dag_node_outputs_json or {}).get(node_id)
    if not isinstance(node_state, dict):
        raise HTTPException(status_code=404, detail="Khối chưa có dữ liệu đầu ra.")

    outputs = node_state.get("outputs") or {}
    preview = node_state.get("preview") or {}
    node_type = str(node_state.get("node_type") or "")

    candidate_path: str | None = None
    media_type = "application/octet-stream"

    if kind == "image" or (kind == "auto" and node_type == "gen_keyframe"):
        frames = list((outputs.get("out_kf") or {}).get("frames") or [])
        if 0 <= index < len(frames):
            candidate_path = frames[index].get("localPath")
            media_type = "image/png"
    elif kind == "video" or (kind == "auto" and node_type in ("gen_video", "post_export")):
        if node_type == "post_export" or preview.get("local_video_path"):
            candidate_path = preview.get("local_video_path")
            media_type = "video/mp4"
        else:
            clips = list((outputs.get("out_vid") or {}).get("clips") or [])
            if 0 <= index < len(clips):
                candidate_path = clips[index].get("localPath")
                media_type = "video/mp4"
    elif kind == "sfx":
        candidate_path = (outputs.get("out_aud") or {}).get("sfxLocalPath")
        media_type = "audio/wav"
    elif kind == "audio" or (kind == "auto" and node_type == "gen_audio"):
        candidate_path = (outputs.get("out_aud") or {}).get("voiceLocalPath")
        media_type = "audio/wav"

    if not candidate_path:
        raise HTTPException(status_code=404, detail="Không tìm thấy tệp media cho khối này.")

    work_root = request.app.state.dag_executor.runners.work_dir.resolve()
    resolved = Path(str(candidate_path)).resolve()
    try:
        resolved.relative_to(work_root)
    except ValueError as exc:
        raise HTTPException(status_code=403, detail="Đường dẫn media nằm ngoài thư mục cho phép.") from exc
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="Tệp media không còn tồn tại trên đĩa.")

    return FileResponse(path=str(resolved), media_type=media_type, filename=resolved.name)


@router.post("/episodes/{episode_id}/director/chat")
async def chat_with_ai_director(
    episode_id: str,
    req: DirectorChatRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")
    ver = (
        await session.execute(
            select(StylePackVersion).where(StylePackVersion.id == ep.style_pack_version_id)
        )
    ).scalar_one()
    pack = (
        await session.execute(select(StylePack).where(StylePack.id == ver.style_pack_id))
    ).scalar_one()
    node_count = len((ep.dag_graph_json or {}).get("nodes", []))
    reply_vi = (
        f"Trợ lý Đạo diễn đã ghi nhận yêu cầu cho tập '{ep.title_vi}' "
        f"(Gói Phong Cách: {pack.name_vi}, đồ thị hiện có {node_count} khối): {req.message_vi}"
    )
    return {
        "episode_id": ep.id,
        "reply_vi": reply_vi,
        "target_node_id": req.target_node_id,
    }


@router.patch("/shots/{shot_id}/approve-keyframe")
async def approve_shot_keyframe(
    shot_id: str,
    req: GateApprovalRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    sh = (
        await session.execute(select(Shot).where(Shot.id == shot_id))
    ).scalar_one_or_none()
    if sh is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Phân cảnh (Shot).")
    prev_render_id = sh.selected_keyframe_render_id
    effective_render_id = req.selected_render_id if req.selected_render_id is not None else prev_render_id
    if req.approved and not effective_render_id:
        raise HTTPException(
            status_code=400,
            detail="QA Cổng 1 chặn duyệt: Phân cảnh chưa có ảnh Khung Hình Đầu (Keyframe).",
        )
    sh.is_keyframe_approved = req.approved
    stale_node_ids: list[str] = []
    if req.selected_render_id is not None and req.selected_render_id != prev_render_id:
        sh.selected_keyframe_render_id = req.selected_render_id
        ep = (
            await session.execute(select(Episode).where(Episode.id == sh.episode_id))
        ).scalar_one_or_none()
        if ep is not None:
            updated_out, stale_node_ids = mark_downstream_stale_from_nodes(
                ep.dag_graph_json,
                ep.dag_node_outputs_json or {},
                {"gen_video"},
            )
            ep.dag_node_outputs_json = updated_out
    await session.commit()
    if stale_node_ids:
        ws_mgr = getattr(request.app.state, "ws_manager", None)
        if ws_mgr is not None:
            await ws_mgr.broadcast_episode(
                sh.episode_id,
                {"event": "nodes_marked_stale", "node_ids": stale_node_ids},
            )
    return {
        "shot_id": sh.id,
        "is_keyframe_approved": sh.is_keyframe_approved,
        "selected_keyframe_render_id": sh.selected_keyframe_render_id,
        "stale_node_ids": stale_node_ids,
    }


@router.patch("/shots/{shot_id}/approve-video")
async def approve_shot_video(
    shot_id: str,
    req: GateApprovalRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    sh = (
        await session.execute(select(Shot).where(Shot.id == shot_id))
    ).scalar_one_or_none()
    if sh is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Phân cảnh (Shot).")
    prev_render_id = sh.selected_video_render_id
    sh.is_video_approved = req.approved
    stale_node_ids: list[str] = []
    if req.selected_render_id is not None and req.selected_render_id != prev_render_id:
        sh.selected_video_render_id = req.selected_render_id
        ep = (
            await session.execute(select(Episode).where(Episode.id == sh.episode_id))
        ).scalar_one_or_none()
        if ep is not None:
            updated_out, stale_node_ids = mark_downstream_stale_from_nodes(
                ep.dag_graph_json,
                ep.dag_node_outputs_json or {},
                {"post_export"},
            )
            ep.dag_node_outputs_json = updated_out
    await session.commit()
    if stale_node_ids:
        ws_mgr = getattr(request.app.state, "ws_manager", None)
        if ws_mgr is not None:
            await ws_mgr.broadcast_episode(
                sh.episode_id,
                {"event": "nodes_marked_stale", "node_ids": stale_node_ids},
            )
    return {
        "shot_id": sh.id,
        "is_video_approved": sh.is_video_approved,
        "selected_video_render_id": sh.selected_video_render_id,
        "stale_node_ids": stale_node_ids,
    }


@router.post("/series/{series_id}/episodes/batch-create", status_code=201)
async def batch_create_episodes(
    series_id: str,
    req: BatchCreateEpisodesRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    series = (
        await session.execute(select(Series).where(Series.id == series_id))
    ).scalar_one_or_none()
    if series is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Bộ phim (Series).")

    ver = (
        await session.execute(
            select(StylePackVersion).where(StylePackVersion.id == req.style_pack_version_id)
        )
    ).scalar_one_or_none()
    if ver is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Phiên bản Phong Cách.")
    if req.require_golden and ver.status != "GOLDEN":
        raise HTTPException(
            status_code=422,
            detail="Sản xuất hàng loạt yêu cầu Phiên bản Phong Cách đã chốt Bản Chuẩn (GOLDEN).",
        )

    theme = (
        await session.execute(select(Theme).where(Theme.id == series.theme_id))
    ).scalar_one()
    theme_cfg = ThemeConfig(
        slug=theme.slug,
        name_vi=theme.name_vi,
        description_vi=theme.description_vi or "",
        brief_schema_json=BriefSchema.model_validate(theme.brief_schema_json),
        default_guardrails_json=list(theme.default_guardrails_json or []),
    )

    created: list[dict[str, Any]] = []
    for item in req.episodes:
        try:
            theme_cfg.validate_brief_values(item.dynamic_brief_values)
        except ValueError as exc:
            raise HTTPException(
                status_code=422,
                detail=f"Tập {item.episode_number}: {exc}",
            ) from exc

        default_graph = build_default_episode_graph(
            episode_title_vi=item.title_vi,
            raw_script_vi=item.raw_script_vi,
            style_pack_version_id=ver.id,
        )
        ep = Episode(
            series_id=series.id,
            episode_number=item.episode_number,
            title_vi=item.title_vi,
            style_pack_version_id=ver.id,
            raw_script_vi=item.raw_script_vi,
            dynamic_brief_values=item.dynamic_brief_values,
            dag_graph_json=default_graph,
            dag_node_outputs_json={},
            status="DRAFT",
        )
        session.add(ep)
        await session.flush()
        created.append(
            {
                "id": ep.id,
                "episode_number": ep.episode_number,
                "title_vi": ep.title_vi,
                "status": ep.status,
            }
        )

    await session.commit()
    return {
        "series_id": series.id,
        "created_count": len(created),
        "created_episodes": created,
    }


@router.post("/episodes/batch-run")
async def batch_run_episodes(
    req: BatchRunEpisodesRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    executor = request.app.state.dag_executor
    orchestrator = request.app.state.gpu_orchestrator

    phases: list[PhaseGroup] = (
        ["P0_LLM", "P1_IMAGE"]
        if req.mode == "KEYFRAME_ONLY"
        else ["P0_LLM", "P1_IMAGE", "P2_VIDEO", "P3_AUDIO", "P4_FFMPEG"]
    )

    ep_map: dict[str, Episode] = {}
    ep_state: dict[str, dict[str, Any]] = {}
    for ep_id in req.episode_ids:
        ep = (
            await session.execute(select(Episode).where(Episode.id == ep_id))
        ).scalar_one_or_none()
        if ep is None:
            ep_state[ep_id] = {
                "episode_id": ep_id,
                "title_vi": "(Không tìm thấy)",
                "status": "FAILED",
                "executed_node_ids": [],
                "gpu_cost_usd": 0.0,
                "llm_cost_usd": 0.0,
                "error_vi": "Không tìm thấy tập phim.",
            }
        else:
            ep_map[ep_id] = ep
            ep_state[ep_id] = {
                "episode_id": ep.id,
                "title_vi": ep.title_vi,
                "status": "SUCCEEDED",
                "executed_node_ids": [],
                "gpu_cost_usd": float(ep.total_gpu_cost_usd or 0.0),
                "llm_cost_usd": float(ep.total_llm_cost_usd or 0.0),
                "error_vi": None,
            }

    # Gom pha GPU thực sự Ở CẤP LÔ: hoàn thành P0 cho mọi tập rồi mới sang P1, P2, P3, P4
    phase_execution_trace: list[dict[str, Any]] = []
    for phase in phases:
        phase_ran_for: list[str] = []
        for ep_id in req.episode_ids:
            ep = ep_map.get(ep_id)
            if ep is None or ep_state[ep_id]["status"] == "FAILED":
                continue
            target_ids: set[str] | None = None
            if req.mode == "KEYFRAME_ONLY" and phase == "P1_IMAGE":
                # Tìm động các khối gen_keyframe theo type (không hardcode "node_gen_kf")
                target_ids = {
                    str(n["id"])
                    for n in (ep.dag_graph_json or {}).get("nodes", [])
                    if isinstance(n, dict) and n.get("type") == "gen_keyframe"
                }
            try:
                res = await executor.execute_phase_nodes(
                    session, ep, phase, target_node_ids=target_ids
                )
                ep_state[ep_id]["executed_node_ids"].extend(res.get("executed_node_ids", []))
                ep_state[ep_id]["gpu_cost_usd"] = float(res.get("total_gpu_cost_usd", 0.0))
                ep_state[ep_id]["llm_cost_usd"] = float(res.get("total_llm_cost_usd", 0.0))
                if res.get("failed_node_ids"):
                    ep_state[ep_id]["status"] = "FAILED"
                    ep_state[ep_id]["error_vi"] = (
                        f"Lỗi tại pha {phase}: {', '.join(res['failed_node_ids'])}"
                    )
                else:
                    phase_ran_for.append(ep_id)
            except Exception as exc:
                ep_state[ep_id]["status"] = "FAILED"
                ep_state[ep_id]["error_vi"] = f"Lỗi pha {phase}: {exc}"
        phase_execution_trace.append({"phase": phase, "episode_ids": phase_ran_for})

    results = [ep_state[ep_id] for ep_id in req.episode_ids]
    succeeded = sum(1 for r in results if r["status"] == "SUCCEEDED")
    failed = len(results) - succeeded
    total_gpu = sum(float(r["gpu_cost_usd"]) for r in results)
    total_llm = sum(float(r["llm_cost_usd"]) for r in results)

    auto_stopped: list[str] = []
    if req.auto_stop_gpu_after:
        if req.force_stop_ready_gpu:
            ready_instances = list(
                (
                    await session.execute(
                        select(GPUInstance).where(GPUInstance.status == "READY")
                    )
                ).scalars()
            )
            for inst in ready_instances:
                await orchestrator.stop_instance_safely(session, inst, destroy=False)
                auto_stopped.append(inst.id)
        else:
            auto_stopped = await orchestrator.enforce_auto_idle_stop(session)

    total_n = len(req.episode_ids)
    avg_cost = round((total_gpu + total_llm) / total_n, 4) if total_n > 0 else 0.0
    return {
        "mode": req.mode,
        "total_episodes": total_n,
        "succeeded_count": succeeded,
        "failed_count": failed,
        "total_gpu_cost_usd": round(total_gpu, 4),
        "total_llm_cost_usd": round(total_llm, 4),
        "avg_cost_per_episode_usd": avg_cost,
        "auto_stopped_gpu_ids": auto_stopped,
        "phase_execution_trace": phase_execution_trace,
        "results": results,
    }


@router.post("/episodes/{episode_id}/qa/run")
async def run_episode_structured_qa(
    episode_id: str,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    series = (
        await session.execute(select(Series).where(Series.id == ep.series_id))
    ).scalar_one_or_none()
    theme = (
        (
            await session.execute(select(Theme).where(Theme.id == series.theme_id))
        ).scalar_one_or_none()
        if series is not None
        else None
    )
    shots = list(
        (
            await session.execute(
                select(Shot).where(Shot.episode_id == ep.id).order_by(Shot.shot_index.asc())
            )
        ).scalars()
    )
    shot_dicts = [
        {
            "id": sh.id,
            "shot_index": sh.shot_index,
            "duration_sec": float(sh.duration_sec),
            "shot_type": sh.shot_type,
            "camera_motion": sh.camera_motion,
            "scene_desc_vi": sh.scene_desc_vi,
            "narration_line_vi": sh.narration_line_vi,
            "compiled_image_prompt": sh.compiled_image_prompt,
            "compiled_video_prompt": sh.compiled_video_prompt,
            "compiled_negative_prompt": sh.compiled_negative_prompt,
            "selected_keyframe_render_id": sh.selected_keyframe_render_id,
            "selected_video_render_id": sh.selected_video_render_id,
        }
        for sh in shots
    ]

    report = evaluate_episode_structured_qa(
        episode_id=ep.id,
        shots=shot_dicts,
        dag_graph=ep.dag_graph_json or {},
        dag_node_outputs=ep.dag_node_outputs_json or {},
        style_guardrails=list(theme.default_guardrails_json or []) if theme else [],
    )

    # Lưu issue theo từng shot vào ShotRender.ai_vision_qa_json của bản render đang chọn
    render_ids: list[str] = []
    for sh in shots:
        if sh.selected_keyframe_render_id:
            render_ids.append(sh.selected_keyframe_render_id)
        if sh.selected_video_render_id:
            render_ids.append(sh.selected_video_render_id)
    if render_ids:
        renders = {
            sr.id: sr
            for sr in (
                await session.execute(select(ShotRender).where(ShotRender.id.in_(render_ids)))
            ).scalars()
        }
        for sh in shots:
            shot_issues = [
                iss.model_dump()
                for iss in report.issues
                if iss.shot_index is None or iss.shot_index == sh.shot_index
            ]
            payload = {
                "overall_score": report.overall_score,
                "pass_recommended": report.pass_recommended,
                "issues": shot_issues,
            }
            for rid in (sh.selected_keyframe_render_id, sh.selected_video_render_id):
                if rid and rid in renders:
                    renders[rid].ai_vision_qa_json = payload
        await session.commit()

    return report.model_dump()


class EpisodeEvaluateQARequest(BaseModel):
    master_video_path: str | None = None
    subtitle_srt_path: str | None = None
    measured_lufs: float | None = None
    enable_llm_eval: bool = False


class SelectiveRegenerateRequest(BaseModel):
    shot_indices: list[int] | None = None
    stage: Literal["video", "keyframe_and_video"] = "video"
    max_retries: int = Field(default=2, ge=1, le=5)
    seed_step: int = Field(default=100, ge=1, le=10000)
    run_downstream: bool = True


@router.post("/episodes/{episode_id}/qa/evaluate")
async def evaluate_episode_video_qa(
    episode_id: str,
    req: EpisodeEvaluateQARequest | None = None,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Chạy đánh giá chất lượng thống nhất (deterministic CV + narrative rules + optional LLM) cho tập phim."""
    from apps.api.modules.cinematic_editor import CinematicEditPlan
    from apps.api.modules.video_qa import VideoQAThresholds, evaluate_episode

    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    shots = list(
        (
            await session.execute(
                select(Shot).where(Shot.episode_id == ep.id).order_by(Shot.shot_index.asc())
            )
        ).scalars()
    )
    outputs = ep.dag_node_outputs_json or {}
    clips_by_idx: dict[int, Path] = {}
    master_path: Path | None = None
    srt_path: Path | None = None
    measured_lufs: float | None = None
    bible: dict[str, Any] | None = None
    edit_plan_obj: CinematicEditPlan | None = None

    for state in outputs.values():
        if not isinstance(state, dict):
            continue
        ntype = str(state.get("node_type") or "")
        out = state.get("outputs") or {}
        prev = state.get("preview") or {}
        if ntype == "ai_director":
            bible = (out.get("out_shots") or {}).get("continuityBible") or bible
        elif ntype == "gen_video":
            for cl in (out.get("out_vid") or {}).get("clips") or []:
                lp = cl.get("localPath")
                if lp and Path(str(lp)).is_file():
                    clips_by_idx[int(cl.get("shotIndex", 0))] = Path(str(lp))
        elif ntype == "cinematic_edit":
            ep_dict = out.get("out_edit_plan")
            if isinstance(ep_dict, dict) and "shots" in ep_dict:
                edit_plan_obj = CinematicEditPlan.model_validate(ep_dict)
        elif ntype == "post_export":
            if prev.get("local_video_path") and Path(str(prev["local_video_path"])).is_file():
                master_path = Path(str(prev["local_video_path"]))
            if prev.get("subtitle_srt_path") and Path(str(prev["subtitle_srt_path"])).is_file():
                srt_path = Path(str(prev["subtitle_srt_path"]))
            if prev.get("measured_lufs") is not None:
                measured_lufs = float(prev["measured_lufs"])

    if req is not None:
        if req.master_video_path and Path(req.master_video_path).is_file():
            master_path = Path(req.master_video_path)
        if req.subtitle_srt_path and Path(req.subtitle_srt_path).is_file():
            srt_path = Path(req.subtitle_srt_path)
        if req.measured_lufs is not None:
            measured_lufs = req.measured_lufs

    shot_dicts = [
        {
            "shot_index": sh.shot_index,
            "duration_sec": float(sh.duration_sec),
            "shot_type": sh.shot_type,
            "camera_motion": sh.camera_motion,
            "scene_desc_vi": sh.scene_desc_vi,
            "narration_line_vi": sh.narration_line_vi,
            "compiled_image_prompt": sh.compiled_image_prompt,
            "compiled_video_prompt": sh.compiled_video_prompt,
        }
        for sh in shots
    ]
    clip_paths: list[Path | None] = [clips_by_idx.get(s["shot_index"]) for s in shot_dicts]
    report = evaluate_episode(
        ep.id,
        shot_dicts,
        clip_paths=clip_paths if any(clip_paths) else None,
        master_video_path=master_path,
        subtitle_srt_path=srt_path,
        measured_lufs=measured_lufs,
        continuity_bible=bible,
        edit_plan=edit_plan_obj,
        thresholds=VideoQAThresholds(),
        enable_llm_eval=bool(req.enable_llm_eval if req else False),
    )
    return report.model_dump()


@router.post("/episodes/{episode_id}/shots/regenerate")
async def regenerate_episode_shots(
    episode_id: str,
    req: SelectiveRegenerateRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Tái sinh có chọn lọc các phân cảnh lỗi mà không chạy lại toàn bộ tập."""
    ep = (
        await session.execute(select(Episode).where(Episode.id == episode_id))
    ).scalar_one_or_none()
    if ep is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Tập phim.")

    executor = request.app.state.dag_executor
    try:
        return await executor.regenerate_shots(
            session,
            ep,
            shot_indices=req.shot_indices,
            stage=req.stage,
            max_retries=req.max_retries,
            seed_step=req.seed_step,
            run_downstream=req.run_downstream,
        )
    except DAGValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
