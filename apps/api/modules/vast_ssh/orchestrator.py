"""AsyncSSH RemoteExecutor & VastGPUOrchestrator (SSH Tunnel, RAM-Disk LoRA Sync & Auto-Idle Stop)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import asyncssh
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.config import Settings
from apps.api.db.models import CostLedgerEntry, GPUInstance, StylePackAsset
from apps.api.modules.themes_packs.r2_storage import R2StorageClient
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto
from apps.api.modules.vast_ssh.ssh_tunnel import (
    COMFY_INTERNAL_HOST,
    COMFY_INTERNAL_PORT,
    RemoteExecutor,
    VastSSHTunnelManager,
)
from apps.api.modules.vast_ssh.vast_client import VastAPIClient, check_daily_budget


class AsyncSSHRemoteExecutor:
    """Thực thi lệnh SSH bất đồng bộ & mở Local Port Forwarding tới 127.0.0.1:8188."""

    def __init__(
        self,
        conn: asyncssh.SSHClientConnection,
        listener: asyncssh.SSHListener | None = None,
    ) -> None:
        self._conn = conn
        self._listener = listener

    @classmethod
    async def connect(
        cls,
        *,
        ssh_host: str,
        ssh_port: int,
        ssh_user: str,
        private_key_path: Path,
        local_tunnel_port: int | None = None,
    ) -> AsyncSSHRemoteExecutor:
        conn = await asyncssh.connect(
            ssh_host,
            port=ssh_port,
            username=ssh_user,
            client_keys=[str(private_key_path)],
            known_hosts=None,
            keepalive_interval=30,
            keepalive_count_max=3,
        )
        listener: asyncssh.SSHListener | None = None
        if local_tunnel_port is not None:
            listener = await conn.forward_local_port(
                "127.0.0.1",
                local_tunnel_port,
                COMFY_INTERNAL_HOST,
                COMFY_INTERNAL_PORT,
            )
        return cls(conn, listener)

    async def run_command(self, cmd: str) -> str:
        res = await self._conn.run(cmd, check=True)
        return str(res.stdout or "")

    async def write_bytes(self, remote_path: str, data: bytes) -> None:
        async with self._conn.start_sftp_client() as sftp:
            async with sftp.open(remote_path, "wb") as f:
                await f.write(data)

    async def close(self) -> None:
        if self._listener is not None:
            self._listener.close()
            await self._listener.wait_closed()
        self._conn.close()
        await self._conn.wait_closed()


class VastGPUOrchestrator:
    """Quản lý trọn vòng đời máy Vast.ai A100 80GB gắn với bảng gpu_instances."""

    def __init__(
        self,
        settings: Settings,
        *,
        vast_client: VastAPIClient | None = None,
        r2_client: R2StorageClient | None = None,
        vault_crypto: VaultCrypto | None = None,
        executor_factory: Callable[[GPUInstance], Any] | None = None,
    ) -> None:
        self.settings = settings
        self.vast_client = vast_client or (
            VastAPIClient(
                settings.vast_api_key.get_secret_value(),
                daily_budget_cap_usd=settings.vast_daily_budget_cap_usd,
            )
            if settings.has_vast
            else None
        )
        self.r2_client = r2_client or (R2StorageClient(settings) if settings.has_r2 else None)
        self.vault_crypto = vault_crypto or (
            VaultCrypto(settings.vault_aes256_master_key.get_secret_value())
            if settings.has_vault_key
            else None
        )
        self._executor_factory = executor_factory

    async def _get_spent_today_usd(self, session: AsyncSession) -> float:
        today_start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        total = (
            await session.execute(
                select(func.coalesce(func.sum(GPUInstance.accumulated_cost_usd), 0)).where(
                    GPUInstance.created_at >= today_start
                )
            )
        ).scalar_one()
        return float(total or 0.0)

    def search_offers(self, *, min_disk_gb: int | None = None) -> list[dict[str, Any]]:
        if self.vast_client is None:
            raise RuntimeError("Chưa cấu hình VAST_API_KEY trong .env.")
        offers = self.vast_client.search_a100_offers(
            min_disk_gb=min_disk_gb or self.settings.vast_default_disk_gb
        )
        return [o.model_dump() for o in offers]

    async def provision_instance(
        self,
        session: AsyncSession,
        *,
        offer_id: int,
        hourly_price_usd: float = 0.88,
        disk_gb: int | None = None,
        local_tunnel_port: int = 18188,
    ) -> GPUInstance:
        spent_today = await self._get_spent_today_usd(session)
        check_daily_budget(spent_today, self.settings.vast_daily_budget_cap_usd)

        if self.vast_client is None:
            raise RuntimeError("Chưa cấu hình VAST_API_KEY để thuê máy Vast.ai.")

        resp = self.vast_client.create_instance(
            offer_id,
            image=self.settings.vast_worker_image,
            disk_gb=disk_gb or self.settings.vast_default_disk_gb,
        )
        ext_id = str(resp.get("new_contract") or resp.get("id") or offer_id)
        inst = GPUInstance(
            provider="VAST_AI",
            external_instance_id=ext_id,
            gpu_model="A100_80GB",
            vram_gb=80,
            disk_gb=disk_gb or self.settings.vast_default_disk_gb,
            local_tunnel_port=local_tunnel_port,
            hourly_price_usd=Decimal(f"{hourly_price_usd:.4f}"),
            status="PROVISIONING",
            idle_timeout_min=self.settings.vast_idle_timeout_min,
            daily_budget_cap_usd=Decimal(f"{self.settings.vast_daily_budget_cap_usd:.2f}"),
            last_active_at=datetime.now(timezone.utc),
        )
        session.add(inst)
        await session.commit()
        await session.refresh(inst)
        return inst

    async def _open_executor(self, inst: GPUInstance) -> RemoteExecutor | None:
        if self._executor_factory is not None:
            res = self._executor_factory(inst)
            if hasattr(res, "__await__"):
                return await res
            return res
        if inst.ssh_host and inst.ssh_port:
            return await AsyncSSHRemoteExecutor.connect(
                ssh_host=inst.ssh_host,
                ssh_port=inst.ssh_port,
                ssh_user=inst.ssh_user,
                private_key_path=self.settings.expanded_ssh_private_key_path,
                local_tunnel_port=inst.local_tunnel_port,
            )
        return None

    async def sync_style_pack_loras_to_ramdisk(
        self,
        session: AsyncSession,
        inst: GPUInstance,
        style_pack_version_id: str,
        *,
        executor: RemoteExecutor | None = None,
    ) -> list[str]:
        """Giải mã AES-256 LoRA trong RAM máy điều khiển rồi đẩy thẳng vào /dev/shm/vault_loras."""
        lora_assets = list(
            (
                await session.execute(
                    select(StylePackAsset).where(
                        StylePackAsset.style_pack_version_id == style_pack_version_id,
                        StylePackAsset.asset_type.in_(("IMAGE_LORA", "VIDEO_LORA")),
                    )
                )
            ).scalars()
        )
        if not lora_assets:
            return []
        if self.r2_client is None or self.vault_crypto is None:
            raise RuntimeError("Thiếu R2 hoặc VAULT_AES256_MASTER_KEY để giải mã LoRA bí mật.")

        own_exec = executor is None
        active_exec = executor or await self._open_executor(inst)
        if active_exec is None:
            raise RuntimeError("Máy GPU chưa có thông tin SSH để nạp RAM-Disk LoRA.")

        tunnel = VastSSHTunnelManager(
            local_tunnel_port=inst.local_tunnel_port or 18188,
            idle_timeout_min=inst.idle_timeout_min,
        )
        remote_paths: list[str] = []
        try:
            for asset in lora_assets:
                plain_bytes = self.r2_client.download_decrypted_lora(
                    asset.r2_key, self.vault_crypto
                )
                remote_path = await tunnel.stream_lora_to_ramdisk(
                    active_exec,
                    f"{asset.id}.safetensors",
                    plain_bytes,
                )
                remote_paths.append(remote_path)
        finally:
            if own_exec:
                await active_exec.close()

        loaded = list(inst.ram_disk_loaded_packs or [])
        if style_pack_version_id not in loaded:
            loaded.append(style_pack_version_id)
        inst.ram_disk_loaded_packs = loaded
        inst.last_active_at = datetime.now(timezone.utc)
        await session.commit()
        return remote_paths

    async def stop_instance_safely(
        self,
        session: AsyncSession,
        inst: GPUInstance,
        *,
        destroy: bool = False,
        executor: RemoteExecutor | None = None,
    ) -> dict[str, Any]:
        """Xóa trắng /dev/shm/vault_loras TRƯỚC khi gọi lệnh STOP hoặc DESTROY trên Vast.ai."""
        own_exec = executor is None
        active_exec = executor or await self._open_executor(inst)
        tunnel = VastSSHTunnelManager(
            local_tunnel_port=inst.local_tunnel_port or 18188,
            idle_timeout_min=inst.idle_timeout_min,
        )
        wipe_info: dict[str, Any] = {"wiped": False, "skipped_no_ssh": True}
        if active_exec is not None:
            try:
                wipe_info = await tunnel.wipe_ramdisk(active_exec)
            finally:
                if own_exec:
                    await active_exec.close()

        vast_res: dict[str, Any] = {"simulated": True}
        if self.vast_client is not None and inst.external_instance_id:
            ext_int = int(inst.external_instance_id)
            if destroy:
                vast_res = self.vast_client.destroy_instance(ext_int)
            else:
                vast_res = self.vast_client.stop_instance(ext_int)

        now_utc = datetime.now(timezone.utc)
        prev_status = str(inst.status or "")
        overhead_cost_usd = Decimal("0.00000")
        if prev_status in ("READY", "PROVISIONING", "BOOTSTRAPPING") and inst.last_active_at is not None:
            last_act = inst.last_active_at
            if last_act.tzinfo is None:
                last_act = last_act.replace(tzinfo=timezone.utc)
            elapsed_sec = max(0.0, (now_utc - last_act).total_seconds())
            if elapsed_sec > 0:
                overhead_cost_usd = Decimal(
                    f"{(elapsed_sec / 3600.0) * float(inst.hourly_price_usd):.5f}"
                )
                if overhead_cost_usd > 0:
                    cat = (
                        "GPU_STARTUP"
                        if prev_status in ("PROVISIONING", "BOOTSTRAPPING")
                        else "GPU_IDLE"
                    )
                    inst.accumulated_cost_usd = Decimal(
                        str(inst.accumulated_cost_usd or 0)
                    ) + overhead_cost_usd.quantize(Decimal("0.0001"))
                    session.add(
                        CostLedgerEntry(
                            gpu_instance_id=inst.id,
                            cost_category=cat,
                            provider=inst.provider,
                            duration_sec=Decimal(f"{elapsed_sec:.2f}"),
                            amount_usd=overhead_cost_usd,
                            is_retry=False,
                            metadata_json={"previous_status": prev_status, "destroy": destroy},
                        )
                    )

        inst.ram_disk_loaded_packs = []
        inst.status = "DESTROYED" if destroy else "STOPPED"
        inst.last_active_at = now_utc
        await session.commit()
        return {
            "instance_id": inst.id,
            "status": inst.status,
            "overhead_cost_usd": float(overhead_cost_usd),
            "ramdisk_wipe": wipe_info,
            "provider_result": vast_res,
        }

    async def enforce_auto_idle_stop(
        self,
        session: AsyncSession,
        *,
        now_utc: datetime | None = None,
    ) -> list[str]:
        """Tự động xóa RAM-Disk và Tạm dừng (STOP) các máy rảnh quá idle_timeout_min."""
        current = now_utc or datetime.now(timezone.utc)
        candidates = list(
            (
                await session.execute(
                    select(GPUInstance).where(GPUInstance.status == "READY")
                )
            ).scalars()
        )
        stopped_ids: list[str] = []
        for inst in candidates:
            last_act = inst.last_active_at or inst.created_at
            if last_act.tzinfo is None:
                last_act = last_act.replace(tzinfo=timezone.utc)
            if current - last_act >= timedelta(minutes=inst.idle_timeout_min):
                await self.stop_instance_safely(session, inst, destroy=False)
                stopped_ids.append(inst.id)
        return stopped_ids
