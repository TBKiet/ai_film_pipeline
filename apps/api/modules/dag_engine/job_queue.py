"""Persistent Job Queue bền bỉ: idempotency, lease/heartbeat, retry policy, dead-letter & crash recovery."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.db.models import RenderJob


def classify_error(exc_or_msg: Exception | str) -> tuple[str, bool]:
    """Phân loại lỗi để áp dụng chính sách thử lại hợp lý: trả (category, is_retryable)."""
    if isinstance(exc_or_msg, PermissionError):
        return "VALIDATION", False
    msg = str(exc_or_msg).lower()
    if "out of memory" in msg or "cuda oom" in msg or "oom" in msg:
        return "OOM", True
    if "timeout" in msg or "quá thời gian" in msg:
        return "TIMEOUT", True
    if (
        "thiếu cổng" in msg
        or "validation" in msg
        or "invalid" in msg
        or "permissionerror" in msg
        or "non-commercial" in msg
    ):
        return "VALIDATION", False
    if (
        "connection" in msg
        or "503" in msg
        or "502" in msg
        or "reset" in msg
        or "temporarily" in msg
    ):
        return "TRANSIENT", True
    return "FATAL", False


class PersistentJobQueue:
    """Quản lý vòng đời RenderJob bền bỉ trên PostgreSQL / SQLite."""

    async def enqueue_or_get_idempotent(
        self,
        session: AsyncSession,
        *,
        job_type: str,
        episode_id: str | None = None,
        node_id: str | None = None,
        phase_group: str = "P1_IMAGE",
        idempotency_key: str,
        max_retries: int = 3,
    ) -> tuple[RenderJob, bool]:
        existing = (
            await session.execute(
                select(RenderJob)
                .where(
                    RenderJob.idempotency_key == idempotency_key,
                    RenderJob.status.in_(("QUEUED", "RUNNING", "SUCCEEDED")),
                )
                .order_by(RenderJob.created_at.desc())
            )
        ).scalars().first()
        if existing is not None:
            return existing, False

        job = RenderJob(
            job_type=job_type,
            episode_id=episode_id,
            node_id=node_id,
            phase_group=phase_group,
            idempotency_key=idempotency_key,
            status="QUEUED",
            progress_pct=0,
            max_retries=max(1, int(max_retries)),
        )
        session.add(job)
        await session.flush()
        return job, True

    async def acquire_lease(
        self,
        session: AsyncSession,
        job_id: str,
        worker_id: str,
        *,
        lease_sec: int = 120,
    ) -> RenderJob:
        job = (
            await session.execute(select(RenderJob).where(RenderJob.id == job_id))
        ).scalar_one()
        now = datetime.now(timezone.utc)
        job.status = "RUNNING"
        job.worker_id = worker_id
        job.started_at = job.started_at or now
        job.heartbeat_at = now
        job.lease_expires_at = now + timedelta(seconds=max(5, int(lease_sec)))
        await session.flush()
        return job

    async def renew_heartbeat(
        self,
        session: AsyncSession,
        job_id: str,
        worker_id: str,
        *,
        lease_sec: int = 120,
    ) -> bool:
        job = (
            await session.execute(select(RenderJob).where(RenderJob.id == job_id))
        ).scalar_one_or_none()
        if job is None or job.status != "RUNNING" or job.worker_id != worker_id:
            return False
        now = datetime.now(timezone.utc)
        job.heartbeat_at = now
        job.lease_expires_at = now + timedelta(seconds=max(5, int(lease_sec)))
        await session.flush()
        return True

    async def complete_job(self, session: AsyncSession, job_id: str) -> RenderJob:
        job = (
            await session.execute(select(RenderJob).where(RenderJob.id == job_id))
        ).scalar_one()
        job.status = "SUCCEEDED"
        job.progress_pct = 100
        job.lease_expires_at = None
        job.finished_at = datetime.now(timezone.utc)
        await session.flush()
        return job

    async def fail_job_with_policy(
        self, session: AsyncSession, job_id: str, error_msg: str
    ) -> RenderJob:
        job = (
            await session.execute(select(RenderJob).where(RenderJob.id == job_id))
        ).scalar_one()
        cat, retryable = classify_error(error_msg)
        job.retry_count = int(job.retry_count or 0) + 1
        job.error_category = cat
        job.error_log = error_msg
        job.lease_expires_at = None
        job.worker_id = None
        if retryable and job.retry_count < int(job.max_retries or 3):
            job.status = "QUEUED"
        else:
            job.status = "DEAD_LETTER"
            job.dead_letter_reason = error_msg
            job.finished_at = datetime.now(timezone.utc)
        await session.flush()
        return job

    async def recover_stale_jobs(
        self, session: AsyncSession, *, now_utc: datetime | None = None
    ) -> dict[str, Any]:
        """Quét và khôi phục các job RUNNING bị quá hạn lease sau khi backend/worker crash."""
        now = now_utc or datetime.now(timezone.utc)
        running_jobs = list(
            (await session.execute(select(RenderJob).where(RenderJob.status == "RUNNING"))).scalars()
        )
        requeued_ids: list[str] = []
        dead_lettered_ids: list[str] = []
        for job in running_jobs:
            lease_exp = job.lease_expires_at
            if lease_exp is not None and lease_exp.tzinfo is None:
                lease_exp = lease_exp.replace(tzinfo=timezone.utc)
            if lease_exp is not None and lease_exp > now:
                continue

            job.retry_count = int(job.retry_count or 0) + 1
            job.error_category = "LEASE_EXPIRED"
            job.worker_id = None
            job.lease_expires_at = None
            if job.retry_count < int(job.max_retries or 3):
                job.status = "QUEUED"
                requeued_ids.append(job.id)
            else:
                job.status = "DEAD_LETTER"
                job.dead_letter_reason = "Vượt quá số lần thử lại sau khi mất heartbeat/lease."
                job.finished_at = now
                dead_lettered_ids.append(job.id)

        await session.commit()
        return {
            "scanned_running_count": len(running_jobs),
            "requeued_count": len(requeued_ids),
            "dead_lettered_count": len(dead_lettered_ids),
            "requeued_ids": requeued_ids,
            "dead_lettered_ids": dead_lettered_ids,
        }
