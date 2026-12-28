"""Router /api/v1/jobs — Theo dõi hàng đợi job, dead-letter queue và crash recovery."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.db.models import RenderJob
from apps.api.modules.dag_engine.job_queue import PersistentJobQueue
from apps.api.routers.themes_packs import get_db

router = APIRouter(prefix="/jobs", tags=["persistent-job-queue"])


def _serialize_job(job: RenderJob) -> dict[str, Any]:
    return {
        "id": job.id,
        "job_type": job.job_type,
        "episode_id": job.episode_id,
        "node_id": job.node_id,
        "phase_group": job.phase_group,
        "idempotency_key": job.idempotency_key,
        "worker_id": job.worker_id,
        "status": job.status,
        "progress_pct": int(job.progress_pct or 0),
        "retry_count": int(job.retry_count or 0),
        "max_retries": int(job.max_retries or 3),
        "error_category": job.error_category,
        "dead_letter_reason": job.dead_letter_reason,
        "error_log": job.error_log,
        "lease_expires_at": job.lease_expires_at.isoformat() if job.lease_expires_at else None,
        "heartbeat_at": job.heartbeat_at.isoformat() if job.heartbeat_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "created_at": job.created_at.isoformat() if job.created_at else "",
    }


@router.get("")
async def list_render_jobs(
    episode_id: str | None = Query(default=None),
    status: str | None = Query(default=None),
    dead_letter_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    all_rows = list((await session.execute(select(RenderJob))).scalars())
    summary = {
        "queued": 0,
        "running": 0,
        "succeeded": 0,
        "failed": 0,
        "dead_letter": 0,
    }
    for r in all_rows:
        st = str(r.status or "").upper()
        if st == "QUEUED":
            summary["queued"] += 1
        elif st == "RUNNING":
            summary["running"] += 1
        elif st == "SUCCEEDED":
            summary["succeeded"] += 1
        elif st == "FAILED":
            summary["failed"] += 1
        elif st == "DEAD_LETTER":
            summary["dead_letter"] += 1

    stmt = select(RenderJob).order_by(RenderJob.created_at.desc()).limit(limit)
    if episode_id:
        stmt = stmt.where(RenderJob.episode_id == episode_id)
    if dead_letter_only:
        stmt = stmt.where(RenderJob.status == "DEAD_LETTER")
    elif status:
        stmt = stmt.where(RenderJob.status == status.upper())
    items = list((await session.execute(stmt)).scalars())

    return {
        "summary": summary,
        "total_items": len(items),
        "items": [_serialize_job(j) for j in items],
    }


@router.post("/recover")
async def recover_stale_render_jobs(
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    queue = PersistentJobQueue()
    return await queue.recover_stale_jobs(session)


@router.post("/{job_id}/requeue")
async def requeue_render_job(
    job_id: str,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    job = (
        await session.execute(select(RenderJob).where(RenderJob.id == job_id))
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy job.")
    if job.status not in ("FAILED", "DEAD_LETTER"):
        raise HTTPException(
            status_code=409,
            detail=f"Chỉ có thể đưa lại hàng đợi job FAILED/DEAD_LETTER (hiện là {job.status}).",
        )
    job.status = "QUEUED"
    job.retry_count = 0
    job.worker_id = None
    job.lease_expires_at = None
    job.dead_letter_reason = None
    job.error_category = None
    job.finished_at = None
    await session.commit()
    await session.refresh(job)
    return _serialize_job(job)
