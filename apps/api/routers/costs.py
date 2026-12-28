"""Router /api/v1/costs — Sổ chi phí thực (marginal / overhead / provider-billed)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.db.models import CostLedgerEntry, Episode
from apps.api.routers.themes_packs import get_db

router = APIRouter(prefix="/costs", tags=["cost-ledger"])

MARGINAL_CATEGORIES = {"GPU_ACTIVE", "LLM_API", "POST_CPU"}
OVERHEAD_CATEGORIES = {"GPU_IDLE", "GPU_STARTUP", "GPU_RETRY", "STORAGE_R2"}

CostCategory = Literal[
    "GPU_ACTIVE",
    "GPU_IDLE",
    "GPU_STARTUP",
    "GPU_RETRY",
    "LLM_API",
    "STORAGE_R2",
    "POST_CPU",
]


class CostEntryCreateRequest(BaseModel):
    episode_id: str | None = None
    shot_id: str | None = None
    render_job_id: str | None = None
    gpu_instance_id: str | None = None
    node_id: str | None = None
    cost_category: CostCategory
    provider: str = Field(default="VAST_AI", max_length=40)
    duration_sec: float = Field(default=0.0, ge=0.0)
    amount_usd: float = Field(default=0.0, ge=0.0)
    is_retry: bool = False
    metadata_json: dict[str, Any] = Field(default_factory=dict)


def _serialize_entry(entry: CostLedgerEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "episode_id": entry.episode_id,
        "shot_id": entry.shot_id,
        "render_job_id": entry.render_job_id,
        "gpu_instance_id": entry.gpu_instance_id,
        "node_id": entry.node_id,
        "cost_category": entry.cost_category,
        "provider": entry.provider,
        "duration_sec": float(entry.duration_sec or 0),
        "amount_usd": float(entry.amount_usd or 0),
        "is_retry": bool(entry.is_retry),
        "metadata_json": entry.metadata_json or {},
        "created_at": entry.created_at.isoformat() if entry.created_at else "",
    }


@router.get("/summary")
async def get_cost_summary(
    episode_id: str | None = Query(default=None),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    stmt = select(CostLedgerEntry).order_by(CostLedgerEntry.created_at.desc())
    if episode_id:
        stmt = stmt.where(CostLedgerEntry.episode_id == episode_id)
    entries = list((await session.execute(stmt)).scalars())

    breakdown: dict[str, float] = {
        "GPU_ACTIVE": 0.0,
        "GPU_IDLE": 0.0,
        "GPU_STARTUP": 0.0,
        "GPU_RETRY": 0.0,
        "LLM_API": 0.0,
        "STORAGE_R2": 0.0,
        "POST_CPU": 0.0,
    }
    marginal = 0.0
    overhead = 0.0
    for e in entries:
        amt = float(e.amount_usd or 0.0)
        breakdown[e.cost_category] = round(breakdown.get(e.cost_category, 0.0) + amt, 5)
        if e.cost_category in MARGINAL_CATEGORIES:
            marginal += amt
        elif e.cost_category in OVERHEAD_CATEGORIES:
            overhead += amt

    ep_stmt = select(Episode).where(Episode.status == "EXPORTED")
    if episode_id:
        ep_stmt = ep_stmt.where(Episode.id == episode_id)
    successful_episodes_count = len(list((await session.execute(ep_stmt)).scalars()))
    total_billed = marginal + overhead
    cost_per_success = (
        round(total_billed / successful_episodes_count, 5)
        if successful_episodes_count > 0
        else round(total_billed, 5)
    )

    return {
        "episode_id": episode_id,
        "marginal_cost_usd": round(marginal, 5),
        "overhead_cost_usd": round(overhead, 5),
        "provider_billed_total_usd": round(total_billed, 5),
        "breakdown_by_category": breakdown,
        "successful_episodes_count": successful_episodes_count,
        "cost_per_successful_episode_usd": cost_per_success,
        "entry_count": len(entries),
        "recent_entries": [_serialize_entry(e) for e in entries[:30]],
    }


@router.post("/entries", status_code=201)
async def create_cost_entry(
    req: CostEntryCreateRequest,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    entry = CostLedgerEntry(
        episode_id=req.episode_id,
        shot_id=req.shot_id,
        render_job_id=req.render_job_id,
        gpu_instance_id=req.gpu_instance_id,
        node_id=req.node_id,
        cost_category=req.cost_category,
        provider=req.provider,
        duration_sec=Decimal(f"{req.duration_sec:.2f}"),
        amount_usd=Decimal(f"{req.amount_usd:.5f}"),
        is_retry=req.is_retry or req.cost_category == "GPU_RETRY",
        metadata_json=req.metadata_json,
    )
    session.add(entry)
    await session.commit()
    await session.refresh(entry)
    return _serialize_entry(entry)
