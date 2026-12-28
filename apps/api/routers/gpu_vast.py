"""Router /api/v1 cho Trạm Điều Khiển Vast.ai A100 SSH, RAM-Disk & Auto-Idle Stop."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.db.models import GPUInstance
from apps.api.modules.comfy_client.client import ComfyHeadlessClient
from apps.api.modules.vast_ssh.gpu_memory import GPUMemoryManager
from apps.api.modules.vast_ssh.vast_client import DailyBudgetExceededError
from apps.api.routers.themes_packs import get_db

router = APIRouter(prefix="/gpu", tags=["vast-a100-gpu"])


class ProvisionGPURequest(BaseModel):
    offer_id: int
    hourly_price_usd: float = Field(default=0.88, gt=0)
    disk_gb: int = Field(default=250, ge=250)
    local_tunnel_port: int = Field(default=18188, ge=1024, le=65535)


@router.get("/vast/offers")
async def get_vast_a100_offers(
    request: Request, min_disk_gb: int = 250
) -> dict[str, Any]:
    orchestrator = request.app.state.gpu_orchestrator
    try:
        offers = orchestrator.search_offers(min_disk_gb=min_disk_gb)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"count": len(offers), "offers": offers}


@router.get("/instances")
async def list_gpu_instances(session: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    rows = (
        await session.execute(select(GPUInstance).order_by(GPUInstance.created_at.desc()))
    ).scalars()
    return [
        {
            "id": g.id,
            "provider": g.provider,
            "external_instance_id": g.external_instance_id,
            "gpu_model": g.gpu_model,
            "vram_gb": g.vram_gb,
            "disk_gb": g.disk_gb,
            "hourly_price_usd": float(g.hourly_price_usd),
            "status": g.status,
            "ram_disk_loaded_packs": g.ram_disk_loaded_packs,
            "idle_timeout_min": g.idle_timeout_min,
            "daily_budget_cap_usd": float(g.daily_budget_cap_usd),
            "accumulated_cost_usd": float(g.accumulated_cost_usd),
        }
        for g in rows
    ]


@router.post("/instances/provision", status_code=201)
async def provision_gpu_instance(
    req: ProvisionGPURequest,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    orchestrator = request.app.state.gpu_orchestrator
    try:
        inst = await orchestrator.provision_instance(
            session,
            offer_id=req.offer_id,
            hourly_price_usd=req.hourly_price_usd,
            disk_gb=req.disk_gb,
            local_tunnel_port=req.local_tunnel_port,
        )
    except DailyBudgetExceededError as exc:
        raise HTTPException(status_code=402, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "id": inst.id,
        "external_instance_id": inst.external_instance_id,
        "status": inst.status,
        "hourly_price_usd": float(inst.hourly_price_usd),
    }


@router.post("/instances/{instance_id}/start")
async def start_gpu_instance(
    instance_id: str, session: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    inst = (
        await session.execute(select(GPUInstance).where(GPUInstance.id == instance_id))
    ).scalar_one_or_none()
    if inst is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy máy GPU.")
    if inst.status == "DESTROYED":
        raise HTTPException(status_code=409, detail="Máy GPU đã hủy không thể khởi động lại.")
    inst.status = "READY"
    inst.last_active_at = datetime.now(timezone.utc)
    await session.commit()
    return {"id": inst.id, "status": inst.status}


@router.post("/instances/{instance_id}/stop")
async def stop_gpu_instance(
    instance_id: str,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    inst = (
        await session.execute(select(GPUInstance).where(GPUInstance.id == instance_id))
    ).scalar_one_or_none()
    if inst is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy máy GPU.")
    orchestrator = request.app.state.gpu_orchestrator
    return await orchestrator.stop_instance_safely(session, inst, destroy=False)


@router.post("/instances/{instance_id}/destroy")
async def destroy_gpu_instance(
    instance_id: str,
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    inst = (
        await session.execute(select(GPUInstance).where(GPUInstance.id == instance_id))
    ).scalar_one_or_none()
    if inst is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy máy GPU.")
    orchestrator = request.app.state.gpu_orchestrator
    return await orchestrator.stop_instance_safely(session, inst, destroy=True)


@router.post("/instances/auto-idle-check")
async def trigger_auto_idle_check(
    request: Request,
    session: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    orchestrator = request.app.state.gpu_orchestrator
    stopped_ids = await orchestrator.enforce_auto_idle_stop(session)
    return {"auto_stopped_instance_ids": stopped_ids, "count": len(stopped_ids)}


@router.get("/vram")
async def get_gpu_vram_telemetry(local_port: int = 18188) -> dict[str, Any]:
    """Đo mức sử dụng VRAM trực tiếp từ ComfyUI qua SSH Tunnel cục bộ."""
    try:
        mgr = GPUMemoryManager(ComfyHeadlessClient(local_port=local_port))
        snap = mgr.snapshot()
        return {"connected": True, "snapshot": snap.model_dump()}
    except Exception as exc:
        return {
            "connected": False,
            "snapshot": None,
            "detail_vi": f"Chưa kết nối được ComfyUI tại 127.0.0.1:{local_port}: {exc}",
        }


@router.post("/vram/free")
async def free_gpu_vram(
    local_port: int = 18188,
    min_free_gb: float = 18.0,
) -> dict[str, Any]:
    """Kiểm tra dung lượng VRAM và chủ động giải phóng model/cache khi thiếu bộ nhớ."""
    mgr = GPUMemoryManager(ComfyHeadlessClient(local_port=local_port))
    try:
        return {"connected": True, **mgr.ensure_capacity(min_free_gb=min_free_gb)}
    except Exception as exc:
        return {
            "connected": False,
            "capacity_ok": False,
            "detail_vi": f"Chưa kết nối được ComfyUI tại 127.0.0.1:{local_port}: {exc}",
        }
