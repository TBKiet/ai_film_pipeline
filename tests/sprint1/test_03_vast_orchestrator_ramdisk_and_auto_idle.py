"""Tests cho VastGPUOrchestrator: Daily Budget Cap, RAM-Disk LoRA Sync & Auto-Idle Stop."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from apps.api.config import Settings
from apps.api.db.models import GPUInstance, StylePack, StylePackAsset, StylePackVersion, Theme
from apps.api.db.session import create_db_engine, create_session_factory, init_db_schema
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto
from apps.api.modules.vast_ssh.orchestrator import VastGPUOrchestrator
from apps.api.modules.vast_ssh.vast_client import DailyBudgetExceededError


class _FakeRemoteExecutor:
    def __init__(self) -> None:
        self.commands: list[str] = []
        self.files: dict[str, bytes] = {}
        self.closed = False

    async def run_command(self, cmd: str) -> str:
        self.commands.append(cmd)
        if "mount | grep" in cmd:
            return "tmpfs on /dev/shm type tmpfs (rw,nosuid,nodev)"
        if "rm -rf /dev/shm/vault_loras/*" in cmd:
            self.files.clear()
            return ""
        if "wc -l" in cmd:
            return str(len(self.files))
        return ""

    async def write_bytes(self, remote_path: str, data: bytes) -> None:
        self.files[remote_path] = data

    async def close(self) -> None:
        self.closed = True


class _FakeVastClient:
    def __init__(self) -> None:
        self.events: list[str] = []

    def create_instance(self, offer_id: int, **_kwargs: Any) -> dict[str, Any]:
        self.events.append(f"create:{offer_id}")
        return {"new_contract": 778899}

    def stop_instance(self, instance_id: int) -> dict[str, Any]:
        self.events.append(f"stop:{instance_id}")
        return {"success": True}

    def destroy_instance(self, instance_id: int) -> dict[str, Any]:
        self.events.append(f"destroy:{instance_id}")
        return {"success": True}


class _FakeR2Client:
    def __init__(self, encrypted_store: dict[str, bytes]) -> None:
        self._store = encrypted_store

    def download_decrypted_lora(self, r2_key: str, crypto: VaultCrypto) -> bytes:
        return crypto.decrypt_bytes(self._store[r2_key], aad=r2_key.encode("utf-8"))


@pytest.mark.asyncio
async def test_ramdisk_lora_sync_and_auto_idle_stop_wipes_before_stopping(tmp_path: Path) -> None:
    engine = create_db_engine(f"sqlite+aiosqlite:///{tmp_path / 'gpu_test.db'}")
    await init_db_schema(engine)
    sf = create_session_factory(engine)

    master_key = VaultCrypto.generate_master_key()
    crypto = VaultCrypto(master_key)
    secret_r2_key = "loras/test_pack/v0.1.safetensors.enc"
    plain_lora = b"REAL_DECRYPTED_SAFETENSORS_WEIGHTS"
    encrypted_store = {secret_r2_key: crypto.encrypt_bytes(plain_lora, aad=secret_r2_key.encode("utf-8"))}

    fake_vast = _FakeVastClient()
    fake_exec = _FakeRemoteExecutor()
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'gpu_test.db'}",
        vast_daily_budget_cap_usd=5.0,
        vast_idle_timeout_min=15,
        vault_aes256_master_key=master_key,
    )
    orch = VastGPUOrchestrator(
        settings,
        vast_client=fake_vast,  # type: ignore[arg-type]
        r2_client=_FakeR2Client(encrypted_store),  # type: ignore[arg-type]
        vault_crypto=crypto,
        executor_factory=lambda _inst: fake_exec,
    )

    async with sf() as session:
        theme = Theme(slug="demo-theme", name_vi="Chủ đề mẫu")
        session.add(theme)
        await session.flush()
        pack = StylePack(theme_id=theme.id, slug="demo-pack", name_vi="Gói mẫu")
        session.add(pack)
        await session.flush()
        ver = StylePackVersion(style_pack_id=pack.id, version_tag="v0.1")
        session.add(ver)
        await session.flush()
        asset = StylePackAsset(
            style_pack_version_id=ver.id,
            asset_type="IMAGE_LORA",
            name_vi="LoRA Mẫu",
            r2_key=secret_r2_key,
            is_secret_ip=True,
        )
        session.add(asset)
        await session.commit()

        # 1. Provision instance
        inst = await orch.provision_instance(session, offer_id=12345, hourly_price_usd=0.88)
        assert inst.external_instance_id == "778899"
        inst.status = "READY"
        await session.commit()

        # 2. Stream giải mã LoRA vào /dev/shm/vault_loras (0 byte lên /data)
        paths = await orch.sync_style_pack_loras_to_ramdisk(session, inst, ver.id)
        assert len(paths) == 1
        assert paths[0].startswith("/dev/shm/vault_loras/")
        assert fake_exec.files[paths[0]] == plain_lora
        assert ver.id in inst.ram_disk_loaded_packs

        # 3. Auto-Idle Stop sau 20 phút rảnh -> PHẢI xóa sạch /dev/shm/vault_loras rồi mới STOP Vast.ai
        future_now = datetime.now(timezone.utc) + timedelta(minutes=20)
        stopped_ids = await orch.enforce_auto_idle_stop(session, now_utc=future_now)
        assert stopped_ids == [inst.id]
        assert fake_exec.files == {}
        assert "stop:778899" in fake_vast.events
        assert inst.status == "STOPPED"
        assert inst.ram_disk_loaded_packs == []

        # 4. Daily Budget Cap chặn tạo máy mới khi đã chạm trần $5.00
        inst.accumulated_cost_usd = Decimal("5.5000")
        await session.commit()
        with pytest.raises(DailyBudgetExceededError):
            await orch.provision_instance(session, offer_id=54321)

    await engine.dispose()
