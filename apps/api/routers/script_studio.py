"""Router /api/v1/script-studio cho Phòng Biên Kịch AI Human-in-the-Loop (G0 → G1 → G2) và tạo kịch bản độc lập không cần Style Pack."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import time
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.config import REPO_ROOT, Settings
from apps.api.db.models import Episode, Series, Shot, StylePack, StylePackVersion, Theme
from apps.api.modules.dag_engine.catalog import (
    GraphTemplateId,
    build_episode_graph_from_template,
)
from apps.api.modules.llm_director.adapter import LLMProviderAdapter, create_llm_adapter
from apps.api.modules.script_stage.bridge import screenplay_to_shot_seeds
from apps.api.modules.script_stage.checks import check_facts, check_screenplay, check_timing
from apps.api.modules.script_stage.gate import (
    EpisodeRejected,
    NeedsReview,
    decide,
    gate_files,
    latest_decision,
    read_review_log,
    require_approval,
    snapshot_history,
)
from apps.api.modules.script_stage.pipeline import run_script_stage
from apps.api.modules.script_stage.schemas import (
    Beat,
    Brief,
    Concept,
    Fact,
    Screenplay,
    ScriptThresholds,
    TimingReport,
)
from apps.api.modules.script_stage.tts_timing import (
    VoiceResolutionError,
    compute_lines_hash,
    measure_screenplay_timing,
)
from apps.api.routers.themes_packs import get_db

router = APIRouter(prefix="/script-studio", tags=["script-studio-hitl"])

_SESSION_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_-]{1,63}$")
_NEUTRAL_THEME_SLUG = "tu-do-khong-style-pack"
_NEUTRAL_PACK_SLUG = "tu-do-mac-dinh"


class CreateScriptSessionRequest(BaseModel):
    session_id: str | None = None
    topic: str = Field(min_length=3, max_length=500)
    audience: str = Field(default="khán giả Việt", max_length=200)
    target_duration_sec: float = Field(default=20.0, ge=10.0, le=60.0)
    needs_facts: bool = False
    default_voice: str = Field(default="", max_length=120)
    notes: str = Field(default="", max_length=2000)
    auto_run: bool = False


class UpdateFactsRequest(BaseModel):
    facts: list[Fact]


class SelectConceptRequest(BaseModel):
    concept: Concept


class UpdateScreenplayRequest(BaseModel):
    screenplay: Screenplay


class GateDecideRequest(BaseModel):
    gate: Literal["G0", "G1", "G2"]
    action: Literal["approve", "revise", "reject"]
    reviewer: str = Field(default="Đạo diễn", min_length=1, max_length=80)
    note: str = Field(default="", max_length=2000)
    auto_run: bool = True


class PromoteScriptRequest(BaseModel):
    title_vi: str | None = Field(default=None, min_length=2, max_length=250)
    style_pack_version_id: str | None = None
    aspect_ratio: Literal["9:16", "16:9", "1:1"] = "9:16"
    graph_template: GraphTemplateId = "cinematic_11"


def _root_dir(request: Request) -> Path:
    cfg: Settings = request.app.state.settings
    p = Path(cfg.script_episodes_dir)
    p.mkdir(parents=True, exist_ok=True)
    return p


def _session_dir(request: Request, session_id: str) -> Path:
    if not _SESSION_ID_RE.match(session_id):
        raise HTTPException(
            status_code=422,
            detail="Mã phiên kịch bản chỉ được chứa chữ cái, số, gạch dưới hoặc gạch ngang (2–64 ký tự).",
        )
    return _root_dir(request) / session_id


def _slugify_session_id(topic: str) -> str:
    ascii_part = re.sub(r"[^a-zA-Z0-9]+", "_", topic.lower()).strip("_")[:24]
    prefix = ascii_part if ascii_part and ascii_part[0].isalnum() else "script"
    return f"{prefix}_{int(time.time()) % 100000}"


def _read_json_if_exists(path: Path) -> Any:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _resolve_llm(request: Request) -> LLMProviderAdapter:
    existing = getattr(request.app.state, "llm_adapter", None)
    if existing is not None:
        return existing
    cfg: Settings = request.app.state.settings
    try:
        return create_llm_adapter(cfg)
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Chưa cấu hình API Key LLM hợp lệ để chạy biên kịch AI: {cfg.redact_secrets(str(exc))}",
        ) from exc


def _inspect_session_state(ep_dir: Path, cfg: Settings) -> dict[str, Any]:
    brief_raw = _read_json_if_exists(ep_dir / "brief.json")
    if brief_raw is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên kịch bản này.")
    brief = Brief.model_validate(brief_raw)
    thresholds = ScriptThresholds.from_settings(cfg)

    facts_raw = _read_json_if_exists(ep_dir / "facts.json") or []
    facts = [Fact.model_validate(x) for x in facts_raw]
    concepts_raw = _read_json_if_exists(ep_dir / "concepts.json") or []
    concept_raw = _read_json_if_exists(ep_dir / "concept.json")
    beats_raw = _read_json_if_exists(ep_dir / "story_beats.json") or []
    sp_raw = _read_json_if_exists(ep_dir / "screenplay.json")
    timing_raw = _read_json_if_exists(ep_dir / "timing.json")

    reviews = {
        "G0": read_review_log(ep_dir, "G0"),
        "G1": read_review_log(ep_dir, "G1"),
        "G2": read_review_log(ep_dir, "G2"),
    }

    validation_errors: list[str] = []
    if brief.needs_facts:
        validation_errors.extend(check_facts(brief, facts))
    if concept_raw and beats_raw and sp_raw:
        c_obj = Concept.model_validate(concept_raw)
        b_objs = [Beat.model_validate(x) for x in beats_raw]
        sp_obj = Screenplay.model_validate(sp_raw)
        validation_errors.extend(check_screenplay(sp_obj, c_obj, facts, b_objs, brief, thresholds))
    if timing_raw:
        t_obj = TimingReport.model_validate(timing_raw)
        validation_errors.extend(check_timing(t_obj, thresholds))

    stage_status = "DRAFT"
    next_gate: str | None = None
    gate_reason = ""

    def _gate_ok(gate: str) -> bool:
        nonlocal stage_status, next_gate, gate_reason
        try:
            require_approval(ep_dir, gate, gate_files(gate, brief.needs_facts))
            return True
        except EpisodeRejected as exc:
            stage_status = "REJECTED"
            next_gate = gate
            gate_reason = exc.note
            return False
        except NeedsReview as exc:
            stage_status = f"NEEDS_{gate}"
            next_gate = gate
            gate_reason = exc.reason
            return False

    if brief.needs_facts and not _gate_ok("G0"):
        pass
    elif not concepts_raw and concept_raw is None:
        stage_status = "DRAFT"
        next_gate = "G1"
        gate_reason = "Chưa sinh 3 phương án Concept. Bấm 'Chạy AI bước tiếp theo'."
    elif not _gate_ok("G1"):
        pass
    elif sp_raw is None:
        stage_status = "READY_FOR_SCREENPLAY"
        next_gate = "G2"
        gate_reason = "Đã duyệt Concept G1. Bấm 'Chạy AI bước tiếp theo' để viết phân cảnh & đo thời lượng."
    elif not _gate_ok("G2"):
        pass
    else:
        stage_status = "APPROVED_G2"
        next_gate = None
        gate_reason = "Kịch bản đã duyệt G2 — sẵn sàng đẩy sang Bảng Luồng (/graph)."

    history_dir = ep_dir / "history"
    history_count = len(list(history_dir.iterdir())) if history_dir.is_dir() else 0

    return {
        "session_id": brief.episode_id,
        "stage_status": stage_status,
        "next_gate": next_gate,
        "gate_reason": gate_reason,
        "brief": brief.model_dump(),
        "facts": facts_raw,
        "concepts": concepts_raw,
        "concept": concept_raw,
        "beats": beats_raw,
        "screenplay": sp_raw,
        "timing": timing_raw,
        "reviews": reviews,
        "validation_errors": validation_errors,
        "history_count": history_count,
    }


async def _ensure_neutral_style_pack(session: AsyncSession) -> tuple[Theme, StylePackVersion]:
    """Tự động tìm hoặc tạo Gói Phong Cách trung tính 'Tự do — Không áp Style Pack' (0 LoRA, 0 ontology)."""
    theme = (
        await session.execute(select(Theme).where(Theme.slug == _NEUTRAL_THEME_SLUG))
    ).scalar_one_or_none()
    if theme is None:
        theme = Theme(
            slug=_NEUTRAL_THEME_SLUG,
            name_vi="Tự do (Không ràng buộc chủ đề)",
            description_vi="Chủ đề trung tính dành cho kịch bản mới hoàn toàn không áp dụng Gói Phong Cách cố định.",
            brief_schema_json={"fields": []},
            default_guardrails_json=[],
        )
        session.add(theme)
        await session.flush()

    pack = (
        await session.execute(select(StylePack).where(StylePack.slug == _NEUTRAL_PACK_SLUG))
    ).scalar_one_or_none()
    if pack is None:
        pack = StylePack(
            theme_id=theme.id,
            slug=_NEUTRAL_PACK_SLUG,
            name_vi="Tự do — Không áp Style Pack",
            description_vi="Gói trung tính không chèn từ điển phong cách, không LoRA và không LUT màu cố định.",
            is_locked_ip=False,
        )
        session.add(pack)
        await session.flush()

    ver = (
        await session.execute(
            select(StylePackVersion).where(
                StylePackVersion.style_pack_id == pack.id,
                StylePackVersion.version_tag == "v1.0-neutral",
            )
        )
    ).scalar_one_or_none()
    if ver is None:
        ver = StylePackVersion(
            style_pack_id=pack.id,
            version_tag="v1.0-neutral",
            status="GOLDEN",
            visual_config_json={},
            post_preset_json={},
            director_system_prompt="",
            changelog_vi="Gói trung tính mặc định cho kịch bản tự do.",
        )
        session.add(ver)
        await session.flush()

    return theme, ver


_VOICE_PREVIEW_DIR = REPO_ROOT / "assets" / "voice_previews" / "vieneu_v3"


def _load_voice_catalog() -> list[dict[str, Any]]:
    cat_path = _VOICE_PREVIEW_DIR / "catalog.json"
    if not cat_path.is_file():
        return []
    try:
        data = json.loads(cat_path.read_text(encoding="utf-8"))
        return data.get("voices", []) if isinstance(data.get("voices"), list) else []
    except Exception:
        return []


@router.get("/voices")
async def list_preset_voices() -> list[dict[str, Any]]:
    """Danh sách giọng đọc preset VieNeu-TTS v3 kèm đường dẫn nghe thử MP3."""
    voices = _load_voice_catalog()
    out: list[dict[str, Any]] = []
    for v in voices:
        fname = str(v.get("filename") or "").strip()
        out.append(
            {
                "voice_id": str(v.get("voice_id") or "").strip(),
                "label": str(v.get("label") or v.get("voice_id") or "").strip(),
                "featured": bool(v.get("featured", False)),
                "gender": str(v.get("gender") or ""),
                "region": str(v.get("region") or ""),
                "style": str(v.get("style") or ""),
                "duration_sec": float(v.get("duration_sec") or 0.0),
                "preview_url": (
                    f"/script-studio/voices/audio/{fname}"
                    if fname and (_VOICE_PREVIEW_DIR / fname).is_file()
                    else None
                ),
            }
        )
    return out


@router.get("/voices/audio/{filename}")
async def get_voice_preview_audio(filename: str) -> FileResponse:
    """Phát file MP3 nghe thử giọng đọc (chỉ cho phép tệp có trong catalog.json)."""
    allowed = {str(v.get("filename") or "") for v in _load_voice_catalog()}
    if filename not in allowed:
        raise HTTPException(status_code=404, detail="Không tìm thấy file nghe thử giọng đọc.")
    target = (_VOICE_PREVIEW_DIR / filename).resolve()
    if not target.is_file() or target.parent != _VOICE_PREVIEW_DIR.resolve():
        raise HTTPException(status_code=404, detail="File nghe thử không tồn tại trên đĩa.")
    return FileResponse(path=str(target), media_type="audio/mpeg", filename=filename)


@router.get("/sessions")
async def list_script_sessions(request: Request) -> list[dict[str, Any]]:
    root = _root_dir(request)
    cfg: Settings = request.app.state.settings
    items: list[dict[str, Any]] = []
    for child in sorted(root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if not child.is_dir() or not (child / "brief.json").is_file():
            continue
        try:
            st = _inspect_session_state(child, cfg)
            items.append(
                {
                    "session_id": st["session_id"],
                    "topic": st["brief"]["topic"],
                    "target_duration_sec": st["brief"]["target_duration_sec"],
                    "needs_facts": st["brief"]["needs_facts"],
                    "stage_status": st["stage_status"],
                    "next_gate": st["next_gate"],
                    "history_count": st["history_count"],
                }
            )
        except Exception:
            continue
    return items


@router.post("/sessions", status_code=201)
async def create_script_session(
    req: CreateScriptSessionRequest, request: Request
) -> dict[str, Any]:
    sid = req.session_id.strip() if req.session_id else _slugify_session_id(req.topic)
    ep_dir = _session_dir(request, sid)
    if (ep_dir / "brief.json").is_file():
        raise HTTPException(status_code=409, detail=f"Phiên kịch bản '{sid}' đã tồn tại.")

    brief = Brief(
        episode_id=sid,
        topic=req.topic.strip(),
        audience=req.audience.strip() or "khán giả Việt",
        target_duration_sec=req.target_duration_sec,
        needs_facts=req.needs_facts,
        default_voice=req.default_voice.strip(),
        notes=req.notes.strip(),
    )
    _write_json(ep_dir / "brief.json", brief.model_dump())

    cfg: Settings = request.app.state.settings
    paused_at_gate: str | None = None
    reason_vi = ""
    if req.auto_run:
        llm = _resolve_llm(request)
        synthesizer = getattr(request.app.state, "script_tts_synthesizer", None)
        try:
            await asyncio.to_thread(
                run_script_stage, ep_dir, llm=llm, settings=cfg, synthesizer=synthesizer
            )
        except NeedsReview as exc:
            paused_at_gate = exc.gate
            reason_vi = exc.reason

    state = _inspect_session_state(ep_dir, cfg)
    return {**state, "paused_at_gate": paused_at_gate, "reason_vi": reason_vi}


@router.get("/sessions/{session_id}")
async def get_script_session(session_id: str, request: Request) -> dict[str, Any]:
    ep_dir = _session_dir(request, session_id)
    return _inspect_session_state(ep_dir, request.app.state.settings)


@router.delete("/sessions/{session_id}")
async def delete_script_session(session_id: str, request: Request) -> dict[str, Any]:
    """Xóa hoàn toàn một phiên kịch bản nháp / chờ duyệt khỏi thư mục script_episodes_dir."""
    ep_dir = _session_dir(request, session_id)
    root = _root_dir(request).resolve()
    resolved = ep_dir.resolve()
    if not resolved.is_dir() or resolved.parent != root:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên kịch bản để xóa.")
    shutil.rmtree(resolved)
    return {"deleted": True, "session_id": session_id}


@router.post("/sessions/{session_id}/run")
async def run_script_session(session_id: str, request: Request) -> dict[str, Any]:
    ep_dir = _session_dir(request, session_id)
    if not (ep_dir / "brief.json").is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên kịch bản.")

    cfg: Settings = request.app.state.settings
    llm = _resolve_llm(request)
    synthesizer = getattr(request.app.state, "script_tts_synthesizer", None)

    paused_at_gate: str | None = None
    reason_vi = ""
    try:
        await asyncio.to_thread(
            run_script_stage, ep_dir, llm=llm, settings=cfg, synthesizer=synthesizer
        )
    except NeedsReview as exc:
        paused_at_gate = exc.gate
        reason_vi = exc.reason
    except EpisodeRejected as exc:
        raise HTTPException(status_code=409, detail=f"Phiên đã bị từ chối ở {exc.gate}: {exc.note}") from exc
    except VoiceResolutionError as exc:
        raise HTTPException(
            status_code=422,
            detail=(
                "Giọng đọc trong Concept chưa khớp preset VieNeu-TTS. "
                "Vui lòng chọn lại giọng từ danh sách preset ở Cổng G1 rồi lưu lại. "
                f"({exc})"
            ),
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=422, detail=f"Lỗi khi chạy biên kịch AI: {cfg.redact_secrets(str(exc))}"
        ) from exc

    state = _inspect_session_state(ep_dir, cfg)
    return {**state, "paused_at_gate": paused_at_gate, "reason_vi": reason_vi}


@router.put("/sessions/{session_id}/facts")
async def update_session_facts(
    session_id: str, req: UpdateFactsRequest, request: Request
) -> dict[str, Any]:
    ep_dir = _session_dir(request, session_id)
    if not (ep_dir / "brief.json").is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên kịch bản.")
    snapshot_history(ep_dir, "manual_facts", ["facts.json"])
    _write_json(ep_dir / "facts.json", [f.model_dump() for f in req.facts])
    return _inspect_session_state(ep_dir, request.app.state.settings)


@router.put("/sessions/{session_id}/concept")
async def select_or_edit_concept(
    session_id: str, req: SelectConceptRequest, request: Request
) -> dict[str, Any]:
    ep_dir = _session_dir(request, session_id)
    if not (ep_dir / "brief.json").is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên kịch bản.")
    snapshot_history(ep_dir, "manual_concept", ["concept.json"])
    _write_json(ep_dir / "concept.json", req.concept.model_dump())
    return _inspect_session_state(ep_dir, request.app.state.settings)


@router.put("/sessions/{session_id}/screenplay")
async def update_session_screenplay(
    session_id: str, req: UpdateScreenplayRequest, request: Request
) -> dict[str, Any]:
    ep_dir = _session_dir(request, session_id)
    if not (ep_dir / "brief.json").is_file():
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên kịch bản.")
    snapshot_history(ep_dir, "manual_screenplay", ["screenplay.json"])
    _write_json(ep_dir / "screenplay.json", req.screenplay.model_dump())

    cfg: Settings = request.app.state.settings
    concept_raw = _read_json_if_exists(ep_dir / "concept.json")
    if concept_raw is not None:
        brief = Brief.model_validate(_read_json_if_exists(ep_dir / "brief.json"))
        concept = Concept.model_validate(concept_raw)
        thresholds = ScriptThresholds.from_settings(cfg)
        timing_raw = _read_json_if_exists(ep_dir / "timing.json")
        new_hash = compute_lines_hash(req.screenplay, concept, brief)
        if timing_raw is None or timing_raw.get("lines_hash") != new_hash:
            synthesizer = getattr(request.app.state, "script_tts_synthesizer", None)
            await asyncio.to_thread(
                measure_screenplay_timing,
                ep_dir,
                req.screenplay,
                concept,
                brief,
                thresholds,
                synthesizer=synthesizer,
                settings=cfg,
            )

    return _inspect_session_state(ep_dir, cfg)


@router.post("/sessions/{session_id}/decide")
async def decide_script_gate(
    session_id: str, req: GateDecideRequest, request: Request
) -> dict[str, Any]:
    ep_dir = _session_dir(request, session_id)
    brief_raw = _read_json_if_exists(ep_dir / "brief.json")
    if brief_raw is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên kịch bản.")
    brief = Brief.model_validate(brief_raw)
    cfg: Settings = request.app.state.settings

    try:
        record = decide(
            ep_dir,
            req.gate,
            gate_files(req.gate, brief.needs_facts),
            req.action,
            req.reviewer,
            req.note,
        )
    except (ValueError, NeedsReview) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    paused_at_gate: str | None = None
    reason_vi = ""
    if req.auto_run and req.action in {"approve", "revise"}:
        # Approve G0/G1 hoặc Revise G1/G2 -> tự chạy tiếp AI để người dùng thấy kết quả ngay
        should_run = (req.action == "revise" and req.gate in {"G1", "G2"}) or (
            req.action == "approve" and req.gate in {"G0", "G1"}
        )
        if should_run:
            llm = _resolve_llm(request)
            synthesizer = getattr(request.app.state, "script_tts_synthesizer", None)
            try:
                await asyncio.to_thread(
                    run_script_stage, ep_dir, llm=llm, settings=cfg, synthesizer=synthesizer
                )
            except NeedsReview as exc:
                paused_at_gate = exc.gate
                reason_vi = exc.reason
            except VoiceResolutionError as exc:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        "Giọng đọc trong Concept chưa khớp preset VieNeu-TTS. "
                        "Vui lòng chọn lại giọng từ danh sách preset ở Cổng G1 rồi bấm Duyệt lại. "
                        f"({exc})"
                    ),
                ) from exc
            except Exception as exc:
                raise HTTPException(
                    status_code=422,
                    detail=f"Lỗi khi chạy AI sau quyết định {req.gate}: {cfg.redact_secrets(str(exc))}",
                ) from exc

    state = _inspect_session_state(ep_dir, cfg)
    return {
        **state,
        "decision": record,
        "paused_at_gate": paused_at_gate,
        "reason_vi": reason_vi,
    }


@router.post("/sessions/{session_id}/promote", status_code=201)
async def promote_script_to_episode(
    session_id: str,
    req: PromoteScriptRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Chuyển kịch bản đã duyệt G2 thành Episode + DAG Graph (hỗ trợ có hoặc không có Style Pack)."""
    ep_dir = _session_dir(request, session_id)
    brief_raw = _read_json_if_exists(ep_dir / "brief.json")
    if brief_raw is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy phiên kịch bản.")
    brief = Brief.model_validate(brief_raw)
    cfg: Settings = request.app.state.settings

    try:
        shot_seeds, _bible = screenplay_to_shot_seeds(
            ep_dir, thresholds=ScriptThresholds.from_settings(cfg)
        )
    except (NeedsReview, EpisodeRejected, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if req.style_pack_version_id:
        ver = (
            await session.execute(
                select(StylePackVersion).where(StylePackVersion.id == req.style_pack_version_id)
            )
        ).scalar_one_or_none()
        if ver is None:
            raise HTTPException(status_code=404, detail="Không tìm thấy phiên bản Gói Phong Cách.")
        pack = (
            await session.execute(select(StylePack).where(StylePack.id == ver.style_pack_id))
        ).scalar_one()
        theme = (
            await session.execute(select(Theme).where(Theme.id == pack.theme_id))
        ).scalar_one()
    else:
        theme, ver = await _ensure_neutral_style_pack(session)

    # Tìm hoặc tạo Series cho Theme này
    series = (
        await session.execute(
            select(Series).where(Series.theme_id == theme.id).order_by(Series.created_at.asc())
        )
    ).scalars().first()
    if series is None:
        series = Series(
            theme_id=theme.id,
            default_pack_version_id=ver.id,
            title_vi=f"Bộ phim: {theme.name_vi}",
            aspect_ratio=req.aspect_ratio,
            target_duration_sec=int(round(brief.target_duration_sec)),
        )
        session.add(series)
        await session.flush()

    max_ep_num = (
        await session.execute(
            select(func.coalesce(func.max(Episode.episode_number), 0)).where(
                Episode.series_id == series.id
            )
        )
    ).scalar_one()

    title_vi = (req.title_vi or brief.topic).strip()[:240]
    raw_lines = [
        (s.narration_line_vi or "").strip()
        for s in shot_seeds
        if (s.narration_line_vi or "").strip()
    ]
    raw_script_vi = "\n".join(raw_lines) if raw_lines else brief.topic

    has_lip_sync = any(s.lip_sync_required for s in shot_seeds)
    template_id: GraphTemplateId = (
        "lipsync_12" if (has_lip_sync and req.graph_template == "cinematic_11") else req.graph_template
    )

    dag_graph = build_episode_graph_from_template(
        template_id,
        episode_title_vi=title_vi,
        raw_script_vi=raw_script_vi,
        style_pack_version_id=ver.id,
        voice_id=brief.default_voice,
    )

    ep = Episode(
        series_id=series.id,
        episode_number=int(max_ep_num) + 1,
        title_vi=title_vi,
        style_pack_version_id=ver.id,
        raw_script_vi=raw_script_vi,
        narration_script_vi=raw_script_vi,
        dynamic_brief_values={"script_session_id": session_id},
        dag_graph_json=dag_graph,
        dag_node_outputs_json={},
        status="DRAFT",
    )
    session.add(ep)
    await session.flush()

    for seed in shot_seeds:
        session.add(
            Shot(
                episode_id=ep.id,
                source_node_id=None,
                shot_index=seed.shot_index,
                duration_sec=seed.duration_sec,
                shot_type=seed.shot_type,
                camera_motion=seed.camera_motion,
                scene_desc_vi=seed.scene_desc_vi,
                narration_line_vi=seed.narration_line_vi or "",
                sfx_cue_vi=getattr(seed, "sfx_cue_vi", "") or "",
                compiled_image_prompt=None,
                compiled_video_prompt=None,
                compiled_negative_prompt=None,
            )
        )

    await session.commit()
    await session.refresh(ep)
    return {
        "episode_id": ep.id,
        "title_vi": ep.title_vi,
        "style_pack_version_id": ep.style_pack_version_id,
        "used_neutral_style_pack": req.style_pack_version_id is None,
        "graph_template": template_id,
        "shot_count": len(shot_seeds),
    }
