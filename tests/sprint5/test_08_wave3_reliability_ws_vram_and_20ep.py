"""Tests Đợt 3: Persistent Job Queue, WS sequence replay, GPU VRAM Manager & Benchmark 20 tập."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from apps.api.config import REPO_ROOT, Settings
from apps.api.db.models import RenderJob
from apps.api.db.seed import seed_all_discovered_bundles
from apps.api.main import create_app
from apps.api.modules.dag_engine.job_queue import PersistentJobQueue, classify_error
from apps.api.modules.dag_engine.live_gpu_backend import LiveStudioGPUBackend
from apps.api.modules.dag_engine.validator import DAGNode
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto
from apps.api.modules.vast_ssh.gpu_memory import GPUMemoryManager


def test_persistent_job_queue_idempotency_retry_dead_letter_and_recovery(tmp_path: Path) -> None:
    assert classify_error("CUDA out of memory") == ("OOM", True)
    assert classify_error("request timeout") == ("TIMEOUT", True)
    assert classify_error(PermissionError("Non-Commercial")) == ("VALIDATION", False)
    assert classify_error("503 connection reset") == ("TRANSIENT", True)

    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'jq.db'}",
        vault_aes256_master_key=VaultCrypto.generate_master_key(),
    )
    app = create_app(settings=settings, auto_create_schema=True, work_dir=tmp_path / "rt")

    with TestClient(app) as client:
        async def _exercise():
            q = PersistentJobQueue()
            async with app.state.session_factory() as s:
                j1, created1 = await q.enqueue_or_get_idempotent(
                    s,
                    job_type="DAG_GEN_KEYFRAME",
                    idempotency_key="idem-1",
                    max_retries=2,
                )
                j2, created2 = await q.enqueue_or_get_idempotent(
                    s,
                    job_type="DAG_GEN_KEYFRAME",
                    idempotency_key="idem-1",
                    max_retries=2,
                )
                assert created1 is True
                assert created2 is False
                assert j1.id == j2.id

                await q.acquire_lease(s, j1.id, "worker-a", lease_sec=60)
                assert await q.renew_heartbeat(s, j1.id, "worker-a", lease_sec=60) is True
                assert await q.renew_heartbeat(s, j1.id, "wrong-worker", lease_sec=60) is False

                # Lỗi retryable lần 1 -> về QUEUED; lần 2 đạt max_retries -> DEAD_LETTER
                after_1 = await q.fail_job_with_policy(s, j1.id, "CUDA out of memory")
                assert after_1.status == "QUEUED"
                assert after_1.error_category == "OOM"
                after_2 = await q.fail_job_with_policy(s, j1.id, "CUDA out of memory")
                assert after_2.status == "DEAD_LETTER"

                # Tạo job RUNNING quá hạn lease để kiểm chứng crash recovery
                stale = RenderJob(
                    job_type="DAG_GEN_VIDEO",
                    status="RUNNING",
                    worker_id="crashed-worker",
                    lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=10),
                    max_retries=3,
                )
                s.add(stale)
                await s.commit()
                await s.refresh(stale)
                return j1.id, stale.id

        dead_id, stale_id = asyncio.run(_exercise())

        # API /jobs/recover khôi phục job treo
        rec = client.post("/api/v1/jobs/recover")
        assert rec.status_code == 200
        assert stale_id in rec.json()["requeued_ids"]

        listing = client.get("/api/v1/jobs").json()
        assert listing["summary"]["dead_letter"] == 1
        assert listing["summary"]["queued"] >= 1

        # API requeue job DEAD_LETTER về QUEUED
        req_resp = client.post(f"/api/v1/jobs/{dead_id}/requeue")
        assert req_resp.status_code == 200
        assert req_resp.json()["status"] == "QUEUED"
        assert req_resp.json()["retry_count"] == 0


def test_websocket_sequence_numbers_and_replay_on_reconnect(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'ws.db'}",
        vault_aes256_master_key=VaultCrypto.generate_master_key(),
    )
    app = create_app(settings=settings, auto_create_schema=True, work_dir=tmp_path / "rt")

    with TestClient(app) as client:
        async def _emit_three():
            await app.state.ws_hub.broadcast("ep_ws_1", {"event": "node_status", "node_id": "n1", "status": "RUNNING"})
            await app.state.ws_hub.broadcast("ep_ws_1", {"event": "node_status", "node_id": "n1", "status": "DONE"})
            await app.state.ws_hub.broadcast("ep_ws_1", {"event": "node_status", "node_id": "n2", "status": "DONE"})

        asyncio.run(_emit_three())

        with client.websocket_connect("/ws/episodes/ep_ws_1?last_seq=1") as ws:
            hello = ws.receive_json()
            assert hello["event"] == "connected"
            assert hello["latest_seq"] == 3
            m2 = ws.receive_json()
            m3 = ws.receive_json()
            assert m2["seq"] == 2 and m2["replayed"] is True and m2["node_id"] == "n1"
            assert m3["seq"] == 3 and m3["replayed"] is True and m3["node_id"] == "n2"


@pytest.mark.asyncio
async def test_gpu_memory_manager_and_live_oom_auto_recovery(tmp_path: Path) -> None:
    fake_comfy = MagicMock()
    fake_comfy.get_vram_stats.side_effect = [
        {"device_name": "A100-80GB", "vram_total_gb": 80.0, "vram_free_gb": 8.0, "vram_used_gb": 72.0, "utilization_pct": 90.0},
        {"device_name": "A100-80GB", "vram_total_gb": 80.0, "vram_free_gb": 64.0, "vram_used_gb": 16.0, "utilization_pct": 20.0},
        {"device_name": "A100-80GB", "vram_total_gb": 80.0, "vram_free_gb": 64.0, "vram_used_gb": 16.0, "utilization_pct": 20.0},
    ]
    mgr = GPUMemoryManager(fake_comfy)
    cap = mgr.ensure_capacity(min_free_gb=18.0)
    assert cap["unload_triggered"] is True
    assert cap["capacity_ok"] is True
    assert cap["freed_gb"] == pytest.approx(56.0, abs=0.1)

    rec = mgr.handle_oom_recovery("wan22_a14b_i2v_api.json", failed_error="CUDA out of memory")
    assert rec["free_memory_called"] is True
    assert rec["recovered_free_gb"] == 64.0

    # LiveStudioGPUBackend tự retry 1 lần sau OOM
    png = tmp_path / "kf.png"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#334422:s=128x128:d=0.1",
            "-frames:v", "1", str(png),
        ],
        check=True,
    )
    fake_comfy.queue_prompt.side_effect = ["p1", "p2"]
    fake_comfy.wait_for_outputs.side_effect = [
        RuntimeError("CUDA out of memory"),
        {"outputs": {"11": {"images": [{"filename": "kf.png", "subfolder": "", "type": "output"}]}}, "gpu_cost_usd": 0.002},
    ]
    fake_comfy.download_output_file.return_value = png.read_bytes()
    fake_comfy.get_vram_stats.side_effect = None
    fake_comfy.get_vram_stats.return_value = {
        "device_name": "A100-80GB", "vram_total_gb": 80.0, "vram_free_gb": 64.0, "vram_used_gb": 16.0, "utilization_pct": 20.0
    }

    backend = LiveStudioGPUBackend(
        Settings(), work_dir=tmp_path / "out", real_media_dir=tmp_path / "none", upload_to_r2=False
    )
    backend._try_live_comfy_client = lambda: fake_comfy  # type: ignore[method-assign]
    out = await backend.generate_keyframes(
        episode_id="ep_oom",
        node=DAGNode(id="kf1", type="gen_keyframe"),
        shots_payload=[{"shot_index": 1, "compiled_image_prompt": "dawn"}],
        style_payload=None,
        ref_payload=None,
    )
    assert out.preview["backend_mode"] == "LIVE_VAST_A100"
    assert fake_comfy.queue_prompt.call_count == 2


def test_benchmark_production_20_episodes_script() -> None:
    script = REPO_ROOT / "scripts" / "benchmark_production_20ep.py"
    proc = subprocess.run(
        [sys.executable, str(script), "--episodes", "20"],
        check=True,
        capture_output=True,
        text=True,
    )
    report = json.loads(proc.stdout)
    assert report["succeeded_count"] == 20
    assert report["lost_jobs"] == 0
    assert report["stale_isolation_ok"] is True
    assert report["partial_shot_reuse_ok"] is True
    assert report["crash_recovery_ok"] is True
    assert report["oom_recovery_ok"] is True
