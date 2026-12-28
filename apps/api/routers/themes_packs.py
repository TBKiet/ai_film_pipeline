"""Router /api/v1 cho Themes, Style Packs, Versions, Assets (bảo vệ IP), Ontologies & Tuning."""

from __future__ import annotations

import base64
import hashlib
from datetime import datetime, timezone
from typing import Any, Literal

from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.db.models import (
    LoraTrainingJob,
    PromptOntology,
    Shot,
    ShotRender,
    StylePack,
    StylePackAsset,
    StylePackVersion,
    Theme,
    TuningEvaluation,
)
from apps.api.modules.lora_trainer.pipeline import build_aitoolkit_config
from apps.api.modules.themes_packs.schemas import (
    BriefSchema,
    OntologyCategory,
    StylePackVersionConfig,
)

router = APIRouter(tags=["themes-and-style-packs"])

PROTECTED_R2_PLACEHOLDER = "[PROTECTED_SECRET_IP_VAULT]"


async def get_db(request: Request) -> AsyncSession:
    session_factory = request.app.state.session_factory
    async with session_factory() as session:
        yield session


def serialize_asset_safe(asset: StylePackAsset) -> dict[str, Any]:
    """Tuyệt đối không lộ đường dẫn r2_key hoặc metadata nội bộ nếu is_secret_ip=True (Rule 01 #2)."""
    return {
        "id": asset.id,
        "style_pack_version_id": asset.style_pack_version_id,
        "asset_type": asset.asset_type,
        "name_vi": asset.name_vi,
        "tags_json": asset.tags_json,
        "r2_bucket": None if asset.is_secret_ip else asset.r2_bucket,
        "r2_key": PROTECTED_R2_PLACEHOLDER if asset.is_secret_ip else asset.r2_key,
        "sha256_hash": asset.sha256_hash,
        "file_size_bytes": asset.file_size_bytes,
        "is_secret_ip": asset.is_secret_ip,
        "lifecycle_status": asset.lifecycle_status or "planned",
        "is_simulated": bool((asset.metadata_json or {}).get("simulated", False)),
    }


class ThemeCreateRequest(BaseModel):
    slug: str = Field(min_length=2, max_length=100)
    name_vi: str = Field(min_length=2, max_length=200)
    description_vi: str = ""
    brief_schema_json: BriefSchema = Field(default_factory=BriefSchema)
    default_guardrails_json: list[str] = Field(default_factory=list)


class StylePackCreateRequest(BaseModel):
    theme_id: str
    slug: str = Field(min_length=2, max_length=120)
    name_vi: str = Field(min_length=2, max_length=200)
    description_vi: str = ""
    is_locked_ip: bool = True


class StylePackVersionCreateRequest(BaseModel):
    version_tag: str = Field(min_length=1, max_length=50)
    visual_config_json: dict[str, Any] = Field(default_factory=dict)
    post_preset_json: dict[str, Any] = Field(default_factory=dict)
    director_system_prompt: str = ""
    changelog_vi: str = ""


class AssetUploadRequest(BaseModel):
    asset_type: Literal[
        "IMAGE_LORA",
        "VIDEO_LORA",
        "REF_SCENE",
        "REF_PROP",
        "REF_COSTUME",
        "REF_LIGHTING",
        "WORKFLOW_IMAGE_JSON",
        "WORKFLOW_VIDEO_JSON",
        "COLOR_LUT",
        "VOICE_SAMPLE",
        "BGM_TRACK",
        "SFX_AMBIENCE",
        "OVERLAY_ASSET",
    ]
    name_vi: str
    r2_key: str
    tags_json: list[str] = Field(default_factory=list)
    is_secret_ip: bool = False
    lifecycle_status: Literal["planned", "training", "trained", "validated"] | None = None
    content_base64: str | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class AssetLifecyclePatchRequest(BaseModel):
    lifecycle_status: Literal["planned", "training", "trained", "validated"]
    validation_note_vi: str = ""


class OntologyCreateRequest(BaseModel):
    category: OntologyCategory
    vi_keyword: str = Field(min_length=1, max_length=200)
    en_visual_expansion: str = ""
    negative_terms: str = ""
    priority: int = 10
    is_active: bool = True


class OntologyPatchRequest(BaseModel):
    en_visual_expansion: str | None = None
    negative_terms: str | None = None
    priority: int | None = None
    is_active: bool | None = None


class TuningEvaluationCreateRequest(BaseModel):
    shot_render_id: str
    rating_score: int = Field(ge=1, le=5)
    is_dataset_candidate: bool = False
    failure_tags_json: list[str] = Field(default_factory=list)
    notes_vi: str = ""


@router.get("/themes")
async def list_themes(session: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    rows = (await session.execute(select(Theme).order_by(Theme.created_at.asc()))).scalars()
    return [
        {
            "id": t.id,
            "slug": t.slug,
            "name_vi": t.name_vi,
            "description_vi": t.description_vi,
            "brief_schema_json": t.brief_schema_json,
            "default_guardrails_json": t.default_guardrails_json,
        }
        for t in rows
    ]


@router.post("/themes", status_code=201)
async def create_theme(
    req: ThemeCreateRequest, session: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    existing = (
        await session.execute(select(Theme).where(Theme.slug == req.slug))
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(status_code=409, detail=f"Chủ đề '{req.slug}' đã tồn tại.")
    theme = Theme(
        slug=req.slug,
        name_vi=req.name_vi,
        description_vi=req.description_vi,
        brief_schema_json=req.brief_schema_json.model_dump(),
        default_guardrails_json=req.default_guardrails_json,
    )
    session.add(theme)
    await session.commit()
    await session.refresh(theme)
    return {
        "id": theme.id,
        "slug": theme.slug,
        "name_vi": theme.name_vi,
        "brief_schema_json": theme.brief_schema_json,
    }


@router.get("/style-packs")
async def list_style_packs(session: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    packs = list(
        (await session.execute(select(StylePack).order_by(StylePack.created_at.asc()))).scalars()
    )
    lifecycle_rank = {"planned": 0, "training": 1, "trained": 2, "validated": 3}
    result: list[dict[str, Any]] = []
    for p in packs:
        versions = list(
            (
                await session.execute(
                    select(StylePackVersion).where(StylePackVersion.style_pack_id == p.id)
                )
            ).scalars()
        )
        ver_ids = [v.id for v in versions]
        lora_assets_by_ver: dict[str, list[StylePackAsset]] = {}
        if ver_ids:
            lora_rows = list(
                (
                    await session.execute(
                        select(StylePackAsset).where(
                            StylePackAsset.style_pack_version_id.in_(ver_ids),
                            StylePackAsset.asset_type.in_(("IMAGE_LORA", "VIDEO_LORA")),
                        )
                    )
                ).scalars()
            )
            for la in lora_rows:
                lora_assets_by_ver.setdefault(la.style_pack_version_id, []).append(la)

        serialized_versions: list[dict[str, Any]] = []
        for v in versions:
            summary = {"image_lora": "planned", "video_lora": "planned"}
            for la in lora_assets_by_ver.get(v.id, []):
                st = str(la.lifecycle_status or "planned")
                key = "image_lora" if la.asset_type == "IMAGE_LORA" else "video_lora"
                if lifecycle_rank.get(st, 0) > lifecycle_rank.get(summary[key], 0):
                    summary[key] = st
            serialized_versions.append(
                {
                    "id": v.id,
                    "version_tag": v.version_tag,
                    "status": v.status,
                    "lora_status_summary": summary,
                }
            )

        result.append(
            {
                "id": p.id,
                "theme_id": p.theme_id,
                "slug": p.slug,
                "name_vi": p.name_vi,
                "description_vi": p.description_vi,
                "active_golden_version_id": p.active_golden_version_id,
                "is_locked_ip": p.is_locked_ip,
                "versions": serialized_versions,
            }
        )
    return result


@router.post("/style-packs", status_code=201)
async def create_style_pack(
    req: StylePackCreateRequest, session: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    theme = (
        await session.execute(select(Theme).where(Theme.id == req.theme_id))
    ).scalar_one_or_none()
    if theme is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Chủ đề (Theme).")
    pack = StylePack(
        theme_id=req.theme_id,
        slug=req.slug,
        name_vi=req.name_vi,
        description_vi=req.description_vi,
        is_locked_ip=req.is_locked_ip,
    )
    session.add(pack)
    await session.commit()
    await session.refresh(pack)
    return {"id": pack.id, "slug": pack.slug, "name_vi": pack.name_vi, "theme_id": pack.theme_id}


@router.post("/style-packs/{pack_id}/versions", status_code=201)
async def create_style_pack_version(
    pack_id: str,
    req: StylePackVersionCreateRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    pack = (
        await session.execute(select(StylePack).where(StylePack.id == pack_id))
    ).scalar_one_or_none()
    if pack is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Gói Phong Cách.")
    ver = StylePackVersion(
        style_pack_id=pack.id,
        version_tag=req.version_tag,
        status="TUNING",
        visual_config_json=req.visual_config_json,
        post_preset_json=req.post_preset_json,
        director_system_prompt=req.director_system_prompt,
        changelog_vi=req.changelog_vi,
    )
    session.add(ver)
    await session.commit()
    await session.refresh(ver)
    return {"id": ver.id, "style_pack_id": pack.id, "version_tag": ver.version_tag, "status": ver.status}


@router.get("/style-packs/{pack_id}/versions/{ver_id}/assets")
async def list_style_pack_assets(
    pack_id: str,
    ver_id: str,
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    ver = (
        await session.execute(
            select(StylePackVersion).where(
                StylePackVersion.id == ver_id, StylePackVersion.style_pack_id == pack_id
            )
        )
    ).scalar_one_or_none()
    if ver is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Phiên bản Phong Cách.")
    assets = (
        await session.execute(
            select(StylePackAsset).where(StylePackAsset.style_pack_version_id == ver_id)
        )
    ).scalars()
    return [serialize_asset_safe(a) for a in assets]


@router.post("/style-packs/{pack_id}/versions/{ver_id}/assets", status_code=201)
async def create_style_pack_asset(
    pack_id: str,
    ver_id: str,
    req: AssetUploadRequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ver = (
        await session.execute(
            select(StylePackVersion).where(
                StylePackVersion.id == ver_id, StylePackVersion.style_pack_id == pack_id
            )
        )
    ).scalar_one_or_none()
    if ver is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Phiên bản Phong Cách.")

    force_secret = req.is_secret_ip or req.asset_type in (
        "IMAGE_LORA",
        "VIDEO_LORA",
        "WORKFLOW_IMAGE_JSON",
        "WORKFLOW_VIDEO_JSON",
    )
    sha256_hex: str | None = None
    size_bytes: int | None = None
    meta = dict(req.metadata_json)

    if req.content_base64:
        raw_bytes = base64.b64decode(req.content_base64)
        sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
        size_bytes = len(raw_bytes)
        if force_secret:
            orchestrator = request.app.state.gpu_orchestrator
            if orchestrator.vault_crypto is not None:
                encrypted = orchestrator.vault_crypto.encrypt_bytes(
                    raw_bytes, aad=req.r2_key.encode("utf-8")
                )
                meta["aes256_gcm_encrypted"] = True
                meta["encrypted_size_bytes"] = len(encrypted)

    if req.asset_type in ("IMAGE_LORA", "VIDEO_LORA"):
        resolved_lifecycle = req.lifecycle_status or ("trained" if req.content_base64 else "planned")
    else:
        resolved_lifecycle = req.lifecycle_status or "validated"

    asset = StylePackAsset(
        style_pack_version_id=ver_id,
        asset_type=req.asset_type,
        name_vi=req.name_vi,
        tags_json=req.tags_json,
        r2_key=req.r2_key,
        sha256_hash=sha256_hex,
        file_size_bytes=size_bytes,
        metadata_json=meta,
        is_secret_ip=force_secret,
        lifecycle_status=resolved_lifecycle,
    )
    session.add(asset)
    await session.commit()
    await session.refresh(asset)
    return serialize_asset_safe(asset)


@router.patch("/style-packs/{pack_id}/versions/{ver_id}/assets/{asset_id}/lifecycle")
async def update_style_pack_asset_lifecycle(
    pack_id: str,
    ver_id: str,
    asset_id: str,
    req: AssetLifecyclePatchRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    asset = (
        await session.execute(
            select(StylePackAsset)
            .join(StylePackVersion, StylePackAsset.style_pack_version_id == StylePackVersion.id)
            .where(
                StylePackAsset.id == asset_id,
                StylePackAsset.style_pack_version_id == ver_id,
                StylePackVersion.style_pack_id == pack_id,
            )
        )
    ).scalar_one_or_none()
    if asset is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy tài sản trong Gói Phong Cách.")

    meta = dict(asset.metadata_json or {})
    if req.lifecycle_status == "validated" and meta.get("simulated") is True:
        raise HTTPException(
            status_code=400,
            detail="Không thể đánh dấu 'validated' cho checkpoint mô phỏng. Cần checkpoint huấn luyện thật.",
        )
    asset.lifecycle_status = req.lifecycle_status
    if req.validation_note_vi.strip():
        meta["validation_note_vi"] = req.validation_note_vi.strip()
        asset.metadata_json = meta
    await session.commit()
    await session.refresh(asset)
    return serialize_asset_safe(asset)


@router.get("/versions/{ver_id}/ontologies")
async def list_ontologies(
    ver_id: str, session: AsyncSession = Depends(get_db)
) -> list[dict[str, Any]]:
    rows = (
        await session.execute(
            select(PromptOntology)
            .where(PromptOntology.style_pack_version_id == ver_id)
            .order_by(PromptOntology.priority.desc())
        )
    ).scalars()
    return [
        {
            "id": o.id,
            "category": o.category,
            "vi_keyword": o.vi_keyword,
            "en_visual_expansion": o.en_visual_expansion,
            "negative_terms": o.negative_terms,
            "priority": o.priority,
            "is_active": o.is_active,
        }
        for o in rows
    ]


@router.post("/versions/{ver_id}/ontologies", status_code=201)
async def create_ontology(
    ver_id: str,
    req: OntologyCreateRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ont = PromptOntology(
        style_pack_version_id=ver_id,
        category=req.category,
        vi_keyword=req.vi_keyword,
        en_visual_expansion=req.en_visual_expansion,
        negative_terms=req.negative_terms,
        priority=req.priority,
        is_active=req.is_active,
    )
    session.add(ont)
    await session.commit()
    await session.refresh(ont)
    return {"id": ont.id, "vi_keyword": ont.vi_keyword, "category": ont.category}


@router.patch("/versions/{ver_id}/ontologies/{ontology_id}")
async def patch_ontology(
    ver_id: str,
    ontology_id: str,
    req: OntologyPatchRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ont = (
        await session.execute(
            select(PromptOntology).where(
                PromptOntology.id == ontology_id,
                PromptOntology.style_pack_version_id == ver_id,
            )
        )
    ).scalar_one_or_none()
    if ont is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy mục Từ điển Văn hóa.")
    if req.en_visual_expansion is not None:
        ont.en_visual_expansion = req.en_visual_expansion
    if req.negative_terms is not None:
        ont.negative_terms = req.negative_terms
    if req.priority is not None:
        ont.priority = req.priority
    if req.is_active is not None:
        ont.is_active = req.is_active
    await session.commit()
    return {"id": ont.id, "vi_keyword": ont.vi_keyword, "priority": ont.priority, "is_active": ont.is_active}


@router.delete("/versions/{ver_id}/ontologies/{ontology_id}")
async def delete_ontology(
    ver_id: str,
    ontology_id: str,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ont = (
        await session.execute(
            select(PromptOntology).where(
                PromptOntology.id == ontology_id,
                PromptOntology.style_pack_version_id == ver_id,
            )
        )
    ).scalar_one_or_none()
    if ont is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy mục Từ điển Văn hóa.")
    await session.delete(ont)
    await session.commit()
    return {"deleted": True, "id": ontology_id}


class LoraJobCreateRequest(BaseModel):
    source_pack_version_id: str
    target_type: Literal["IMAGE_LORA", "VIDEO_LORA"] = "IMAGE_LORA"
    trainer_engine: Literal["ai-toolkit", "musubi-tuner"] = "ai-toolkit"
    rank: int = Field(default=16, ge=4, le=128)
    alpha: int = Field(default=16, ge=4, le=128)
    learning_rate: float = Field(default=1e-4, gt=0)
    steps: int = Field(default=1500, ge=100, le=10000)
    target_version_tag: str | None = None
    simulate_progress: bool = False


def _serialize_lora_job(
    job: LoraTrainingJob, output_asset: StylePackAsset | None = None
) -> dict[str, Any]:
    return {
        "id": job.id,
        "source_pack_version_id": job.source_pack_version_id,
        "target_pack_version_id": job.target_pack_version_id,
        "target_type": job.target_type,
        "trainer_engine": job.trainer_engine,
        "status": job.status,
        "progress_pct": job.progress_pct,
        "dataset_manifest_json": job.dataset_manifest_json,
        "hyperparams_json": job.hyperparams_json,
        "loss_history_json": job.loss_history_json,
        "output_asset_id": job.output_asset_id,
        "output_asset": serialize_asset_safe(output_asset) if output_asset else None,
        "cost_usd": float(job.cost_usd or 0),
        "created_at": job.created_at.isoformat() if job.created_at else "",
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
    }


@router.get("/tuning/evaluations")
async def list_tuning_evaluations(
    episode_id: str | None = None,
    dataset_only: bool = False,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = (
        select(ShotRender, Shot)
        .join(Shot, ShotRender.shot_id == Shot.id)
        .order_by(Shot.shot_index.asc(), ShotRender.created_at.desc())
    )
    if episode_id:
        stmt = stmt.where(Shot.episode_id == episode_id)
    pairs = list((await session.execute(stmt)).all())

    render_ids = [sr.id for sr, _sh in pairs]
    latest_eval_by_render: dict[str, TuningEvaluation] = {}
    if render_ids:
        evals = list(
            (
                await session.execute(
                    select(TuningEvaluation)
                    .where(TuningEvaluation.shot_render_id.in_(render_ids))
                    .order_by(TuningEvaluation.created_at.desc())
                )
            ).scalars()
        )
        for ev in evals:
            if ev.shot_render_id not in latest_eval_by_render:
                latest_eval_by_render[ev.shot_render_id] = ev

    items: list[dict[str, Any]] = []
    ratings: list[int] = []
    candidate_count = 0
    tag_counts: dict[str, int] = {}

    for sr, sh in pairs:
        ev = latest_eval_by_render.get(sr.id)
        if ev is not None:
            ratings.append(ev.rating_score)
            if ev.is_dataset_candidate:
                candidate_count += 1
            for tag in ev.failure_tags_json or []:
                tag_counts[str(tag)] = tag_counts.get(str(tag), 0) + 1
        if dataset_only and not (ev and ev.is_dataset_candidate):
            continue
        items.append(
            {
                "shot_render_id": sr.id,
                "shot_id": sh.id,
                "episode_id": sh.episode_id,
                "shot_index": sh.shot_index,
                "render_stage": sr.render_stage,
                "status": sr.status,
                "seed": sr.seed,
                "latest_evaluation": (
                    {
                        "id": ev.id,
                        "rating_score": ev.rating_score,
                        "is_dataset_candidate": ev.is_dataset_candidate,
                        "failure_tags_json": ev.failure_tags_json or [],
                        "notes_vi": ev.notes_vi or "",
                    }
                    if ev is not None
                    else None
                ),
            }
        )

    avg_rating = round(sum(ratings) / len(ratings), 2) if ratings else None
    return {
        "summary": {
            "total_renders": len(pairs),
            "evaluated_count": len(ratings),
            "dataset_candidate_count": candidate_count,
            "avg_rating": avg_rating,
            "failure_tag_counts": tag_counts,
        },
        "items": items,
    }


@router.get("/tuning/lora-jobs")
async def list_lora_jobs(
    source_pack_version_id: str | None = None,
    session: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = select(LoraTrainingJob).order_by(LoraTrainingJob.created_at.desc())
    if source_pack_version_id:
        stmt = stmt.where(LoraTrainingJob.source_pack_version_id == source_pack_version_id)
    jobs = list((await session.execute(stmt)).scalars())

    out_ids = [j.output_asset_id for j in jobs if j.output_asset_id]
    assets_map: dict[str, StylePackAsset] = {}
    if out_ids:
        for a in (
            await session.execute(
                select(StylePackAsset).where(StylePackAsset.id.in_(out_ids))
            )
        ).scalars():
            assets_map[a.id] = a

    return [_serialize_lora_job(j, assets_map.get(j.output_asset_id or "")) for j in jobs]


@router.get("/tuning/lora-jobs/{job_id}")
async def get_lora_job(
    job_id: str,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    job = (
        await session.execute(select(LoraTrainingJob).where(LoraTrainingJob.id == job_id))
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Job huấn luyện LoRA.")
    asset = (
        (
            await session.execute(
                select(StylePackAsset).where(StylePackAsset.id == job.output_asset_id)
            )
        ).scalar_one_or_none()
        if job.output_asset_id
        else None
    )
    return _serialize_lora_job(job, asset)


@router.post("/tuning/lora-jobs", status_code=201)
async def create_lora_job(
    req: LoraJobCreateRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ver = (
        await session.execute(
            select(StylePackVersion).where(StylePackVersion.id == req.source_pack_version_id)
        )
    ).scalar_one_or_none()
    if ver is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Phiên bản Phong Cách nguồn.")
    pack = (
        await session.execute(select(StylePack).where(StylePack.id == ver.style_pack_id))
    ).scalar_one()
    theme = (
        await session.execute(select(Theme).where(Theme.id == pack.theme_id))
    ).scalar_one()

    ref_assets = list(
        (
            await session.execute(
                select(StylePackAsset).where(
                    StylePackAsset.style_pack_version_id == ver.id,
                    StylePackAsset.asset_type.in_(("REF_SCENE", "REF_PROP", "REF_COSTUME")),
                )
            )
        ).scalars()
    )
    candidate_evals = list(
        (
            await session.execute(
                select(TuningEvaluation).where(TuningEvaluation.is_dataset_candidate.is_(True))
            )
        ).scalars()
    )
    dataset_manifest = {
        "ref_asset_ids": [a.id for a in ref_assets],
        "candidate_render_ids": list({ev.shot_render_id for ev in candidate_evals}),
        "total_items": len(ref_assets) + len({ev.shot_render_id for ev in candidate_evals}),
    }

    visual_cfg = ver.visual_config_json or {}
    sp_cfg = StylePackVersionConfig(
        theme_slug=theme.slug,
        slug=pack.slug,
        name_vi=pack.name_vi,
        version_tag=req.target_version_tag or ver.version_tag,
        status=ver.status,  # type: ignore[arg-type]
        trigger_token=str(visual_cfg.get("trigger_token") or f"{pack.slug}_style"),
        visual_config_json=visual_cfg,
    )
    trainer_cfg = build_aitoolkit_config(
        sp_cfg,
        output_folder_remote="/dev/shm/vault_loras",
        rank=req.rank,
        alpha=req.alpha,
        learning_rate=req.learning_rate,
        steps=req.steps,
    )

    hyperparams = {
        "rank": req.rank,
        "alpha": req.alpha,
        "learning_rate": req.learning_rate,
        "steps": req.steps,
        "output_folder_remote": "/dev/shm/vault_loras",
        "trainer_config_preview": trainer_cfg,
    }

    loss_history: list[dict[str, float | int]] = []
    status = "QUEUED"
    progress_pct = 0
    finished_at: datetime | None = None
    output_asset: StylePackAsset | None = None
    cost_usd = Decimal("0.0000")

    if req.simulate_progress:
        points = 8
        for i in range(1, points + 1):
            step_val = int(round((req.steps * i) / points))
            loss_val = round(0.42 * (0.76 ** i) + 0.045, 4)
            loss_history.append({"step": step_val, "loss": loss_val})
        status = "SUCCEEDED"
        progress_pct = 100
        finished_at = datetime.now(timezone.utc)
        output_asset = StylePackAsset(
            style_pack_version_id=ver.id,
            asset_type=req.target_type,
            name_vi=f"{req.target_type} {ver.version_tag} (mô phỏng)",
            r2_key=f"loras/secret_vault/{pack.slug}/{ver.version_tag}_{req.target_type.lower()}.safetensors.enc",
            is_secret_ip=True,
            lifecycle_status="trained",
            metadata_json={"simulated": True, "rank": req.rank, "steps": req.steps},
        )
        session.add(output_asset)
        await session.flush()

    job = LoraTrainingJob(
        source_pack_version_id=ver.id,
        target_pack_version_id=ver.id,
        target_type=req.target_type,
        trainer_engine=req.trainer_engine,
        dataset_manifest_json=dataset_manifest,
        hyperparams_json=hyperparams,
        status=status,
        progress_pct=progress_pct,
        loss_history_json=loss_history,
        output_asset_id=output_asset.id if output_asset else None,
        cost_usd=cost_usd,
        finished_at=finished_at,
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    return _serialize_lora_job(job, output_asset)


@router.post("/tuning/evaluations", status_code=201)
async def create_tuning_evaluation(
    req: TuningEvaluationCreateRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    sr = (
        await session.execute(select(ShotRender).where(ShotRender.id == req.shot_render_id))
    ).scalar_one_or_none()
    if sr is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy bản render cảnh (ShotRender).")
    ev = TuningEvaluation(
        shot_render_id=req.shot_render_id,
        rating_score=req.rating_score,
        is_dataset_candidate=req.is_dataset_candidate,
        failure_tags_json=req.failure_tags_json,
        notes_vi=req.notes_vi,
    )
    session.add(ev)
    await session.commit()
    await session.refresh(ev)
    return {"id": ev.id, "rating_score": ev.rating_score, "is_dataset_candidate": ev.is_dataset_candidate}


@router.post("/style-packs/{pack_id}/versions/{ver_id}/promote")
async def promote_golden_pack(
    pack_id: str,
    ver_id: str,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    pack = (
        await session.execute(select(StylePack).where(StylePack.id == pack_id))
    ).scalar_one_or_none()
    ver = (
        await session.execute(
            select(StylePackVersion).where(
                StylePackVersion.id == ver_id, StylePackVersion.style_pack_id == pack_id
            )
        )
    ).scalar_one_or_none()
    if pack is None or ver is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy Gói hoặc Phiên bản Phong Cách.")
    ver.status = "GOLDEN"
    ver.promoted_at = datetime.now(timezone.utc)
    pack.active_golden_version_id = ver.id
    await session.commit()
    return {
        "style_pack_id": pack.id,
        "active_golden_version_id": ver.id,
        "version_tag": ver.version_tag,
        "status": ver.status,
    }
