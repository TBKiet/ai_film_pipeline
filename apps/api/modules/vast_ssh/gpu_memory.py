"""GPU Memory Manager: theo dõi VRAM, kiểm tra dung lượng trống và phục hồi OOM cho ComfyUI."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

from apps.api.modules.comfy_client.client import ComfyHeadlessClient


class VRAMSnapshot(BaseModel):
    device_name: str
    vram_total_gb: float
    vram_free_gb: float
    vram_used_gb: float
    utilization_pct: float
    pressure_level: Literal["OK", "HIGH", "CRITICAL"]


class GPUMemoryManager:
    """Quản lý bộ nhớ GPU VRAM qua ComfyUI /system_stats & /free."""

    def __init__(self, comfy_client: ComfyHeadlessClient) -> None:
        self._comfy = comfy_client

    def snapshot(self) -> VRAMSnapshot:
        stats = self._comfy.get_vram_stats()
        total_gb = float(stats.get("vram_total_gb", 0.0))
        free_gb = float(stats.get("vram_free_gb", 0.0))
        used_gb = float(stats.get("vram_used_gb", max(0.0, total_gb - free_gb)))
        util = float(stats.get("utilization_pct", 0.0))
        if util >= 90.0:
            pressure: Literal["OK", "HIGH", "CRITICAL"] = "CRITICAL"
        elif util >= 75.0:
            pressure = "HIGH"
        else:
            pressure = "OK"
        return VRAMSnapshot(
            device_name=str(stats.get("device_name") or "GPU"),
            vram_total_gb=round(total_gb, 2),
            vram_free_gb=round(free_gb, 2),
            vram_used_gb=round(used_gb, 2),
            utilization_pct=round(util, 1),
            pressure_level=pressure,
        )

    def ensure_capacity(self, min_free_gb: float = 18.0) -> dict[str, Any]:
        before = self.snapshot()
        unload_triggered = False
        after = before
        if before.vram_free_gb < float(min_free_gb):
            unload_triggered = True
            self._comfy.free_memory(unload_models=True, free_memory=True)
            after = self.snapshot()
        return {
            "capacity_ok": after.vram_free_gb >= float(min_free_gb),
            "min_free_gb": float(min_free_gb),
            "unload_triggered": unload_triggered,
            "freed_gb": round(max(0.0, after.vram_free_gb - before.vram_free_gb), 2),
            "before": before.model_dump(),
            "after": after.model_dump(),
        }

    def handle_oom_recovery(
        self,
        workflow_name: str,
        *,
        failed_error: str,
    ) -> dict[str, Any]:
        freed_called = False
        recovered_free_gb = 0.0
        try:
            self._comfy.free_memory(unload_models=True, free_memory=True)
            freed_called = True
        except Exception:
            freed_called = False
        try:
            recovered_free_gb = self.snapshot().vram_free_gb
        except Exception:
            recovered_free_gb = 0.0

        return {
            "workflow_name": workflow_name,
            "failed_error": failed_error,
            "free_memory_called": freed_called,
            "recovered_free_gb": recovered_free_gb,
            "fallback_hints": [
                "Chuyển sang staged loading (tải từng pha model, không giữ đồng thời Image + Video).",
                "Giảm số frame mỗi clip hoặc giảm tạm độ phân giải render rồi upscale ở hậu kỳ.",
                "Kiểm tra bộ nhớ cache của ComfyUI trước khi thử lại.",
            ],
        }
