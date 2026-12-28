"""Tests Đợt 1: bản quyền MMAudio/SFX sạch, Audio-First timing, vòng đời LoRA & cost_ledger."""

from __future__ import annotations

import asyncio
import base64
import json
import subprocess
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from apps.api.config import REPO_ROOT, Settings
from apps.api.db.models import CostLedgerEntry, GPUInstance, StylePackAsset
from apps.api.db.seed import seed_all_discovered_bundles
from apps.api.main import create_app
from apps.api.modules.dag_engine.audio_timing import (
    compute_audio_first_shot_timings,
    estimate_vietnamese_narration_duration_sec,
    snap_wan_frame_count,
)
from apps.api.modules.dag_engine.live_gpu_backend import LiveStudioGPUBackend
from apps.api.modules.dag_engine.runners import (
    LocalArtifactGPUBackend,
    NodeExecutionOutput,
)
from apps.api.modules.dag_engine.validator import DAGNode
from apps.api.modules.editor_ffmpeg.assembler import probe_media
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto
from apps.api.modules.vast_ssh.orchestrator import VastGPUOrchestrator


@pytest.mark.asyncio
async def test_live_backend_defaults_to_commercial_safe_sfx_without_mmaudio(tmp_path: Path) -> None:
    clip1 = tmp_path / "c1.mp4"
    vo_wav = tmp_path / "vo.wav"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#223344:s=240x426:r=16:d=2.0",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(clip1),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=260:sample_rate=48000:duration=1.5",
            str(vo_wav),
        ],
        check=True,
    )

    queued: list[dict[str, Any]] = []
    fake_comfy = MagicMock()
    fake_comfy.queue_prompt.side_effect = lambda p: (queued.append(p) or f"pid-{len(queued)}")
    fake_comfy.wait_for_outputs.return_value = {
        "outputs": {"3": {"audio": [{"filename": "vo.wav", "subfolder": "", "type": "output"}]}},
        "gpu_cost_usd": 0.002,
    }
    fake_comfy.download_output_file.return_value = vo_wav.read_bytes()

    backend = LiveStudioGPUBackend(
        Settings(), work_dir=tmp_path / "out", real_media_dir=tmp_path / "none", upload_to_r2=False
    )
    backend._try_live_comfy_client = lambda: fake_comfy  # type: ignore[method-assign]

    aud_node = DAGNode(id="aud_safe", type="gen_audio", config={"voice_id": ""})
    aud_out = await backend.generate_audio(
        episode_id="ep_safe",
        node=aud_node,
        text_payload={"narrationLines": ["Ánh sáng sớm phủ trên cánh đồng."]},
        video_payload={"totalSec": 2.0, "clips": [{"shotIndex": 1, "localPath": str(clip1), "durationSec": 2.0}]},
        style_payload={"voiceProfile": "default"},
    )
    # Mặc định COMMERCIAL_SAFE: KHÔNG gọi MMAudio (chỉ gọi VieNeu-TTS 1 lần)
    assert len(queued) == 1
    assert fake_comfy.upload_video.call_count == 0
    assert aud_out.preview["sfx_license_mode"] == "COMMERCIAL_SAFE"
    assert aud_out.outputs["out_aud"]["sfxLicenseMode"] == "COMMERCIAL_SAFE"
    sfx_path = Path(aud_out.outputs["out_aud"]["sfxLocalPath"])
    assert sfx_path.is_file()
    assert probe_media(sfx_path).duration_sec >= 1.8


def test_audio_timing_overflow_detection_and_pilot_narration_budget() -> None:
    assert snap_wan_frame_count(3.0, fps=16) == 49
    assert (snap_wan_frame_count(4.4, fps=16) - 1) % 4 == 0
    assert (snap_wan_frame_count(6.8, fps=16) - 1) % 4 == 0
    assert snap_wan_frame_count(12.0, fps=16) == 129

    # Phát hiện tràn lời khi câu dài 17 từ nhét vào clip 5s (usable 4.7s)
    overflow = compute_audio_first_shot_timings(
        [
            {
                "shot_index": 3,
                "duration_sec": 5.0,
                "narration_line_vi": "một hai ba bốn năm sáu bảy tám chín mười mười một hai ba bốn năm sáu bảy",
            }
        ],
        fps=16,
        tail_trim_sec=0.3,
        words_per_sec=2.5,
    )
    assert overflow["has_overflow"] is True
    assert "Cảnh 3" in overflow["warnings_vi"][0]

    # Kiểm chứng lời dẫn Pilot #1 nằm trong 38..48 từ và không cảnh nào tràn clip 5s
    pilot_path = REPO_ROOT / "seeds" / "pilot_dien_bien_phu_1954" / "episode_doi_a1_20s.json"
    pilot = json.loads(pilot_path.read_text(encoding="utf-8"))
    timings = compute_audio_first_shot_timings(pilot["shots"], fps=16, tail_trim_sec=0.3)
    assert 38 <= timings["total_words"] <= 48, f"Tổng từ pilot hiện là {timings['total_words']}"
    assert timings["has_overflow"] is False, f"Lời dẫn pilot còn tràn: {timings['warnings_vi']}"
    assert estimate_vietnamese_narration_duration_sec("")["word_count"] == 0


def test_audio_first_dag_flow_passes_recommended_frames_to_gen_video(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'af.db'}",
        vault_aes256_master_key=VaultCrypto.generate_master_key(),
    )
    app = create_app(
        settings=settings,
        auto_create_schema=True,
        gpu_backend=LocalArtifactGPUBackend(tmp_path / "rt"),
        work_dir=tmp_path / "rt",
    )

    with TestClient(app) as client:
        async def _seed():
            async with app.state.session_factory() as s:
                return await seed_all_discovered_bundles(s)

        seeded = asyncio.run(_seed())[0]
        ep_id = seeded["episode_id"]
        ep = client.get(f"/api/v1/episodes/{ep_id}").json()
        graph = ep["dag_graph_json"]

        # Chuyển dây sang Audio-First: ngắt e_vid_aud, nối e_aud_vid (gen_audio.out_aud -> gen_video.in_aud)
        graph["edges"] = [e for e in graph["edges"] if e["id"] != "e_vid_aud"]
        graph["edges"].append(
            {
                "id": "e_aud_vid",
                "source": "node_gen_aud",
                "sourceHandle": "out_aud",
                "target": "node_gen_vid",
                "targetHandle": "in_aud",
                "portType": "audio",
            }
        )
        save_resp = client.put(f"/api/v1/episodes/{ep_id}/graph", json=graph)
        assert save_resp.status_code == 200

        # Chạy riêng gen_audio trước (không có in_vid -> audioFirstMode=True)
        aud_run = client.post(
            f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_aud/run", json={"force": True}
        )
        assert aud_run.status_code == 200
        aud_out = aud_run.json()["node_outputs"]["node_gen_aud"]["outputs"]["out_aud"]
        assert aud_out["audioFirstMode"] is True
        rec_frames = aud_out["perShotRecommendedFrames"]
        assert len(rec_frames) == 4
        assert all((f - 1) % 4 == 0 for f in rec_frames)

        # Chạy gen_video nhận in_aud -> sử dụng đúng perShotRecommendedFrames
        vid_run = client.post(
            f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_vid/run", json={"force": True}
        )
        assert vid_run.status_code == 200
        vid_prev = vid_run.json()["node_outputs"]["node_gen_vid"]["preview"]
        assert vid_prev["audio_first_applied"] is True
        assert vid_prev["per_shot_frames"] == rec_frames


def test_lora_lifecycle_status_guards_and_stylepack_filtering(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'lc.db'}",
        vault_aes256_master_key=VaultCrypto.generate_master_key(),
    )
    app = create_app(
        settings=settings,
        auto_create_schema=True,
        gpu_backend=LocalArtifactGPUBackend(tmp_path / "rt"),
        work_dir=tmp_path / "rt",
    )

    with TestClient(app) as client:
        async def _seed():
            async with app.state.session_factory() as s:
                return await seed_all_discovered_bundles(s)

        seeded = asyncio.run(_seed())[0]
        ep_id = seeded["episode_id"]
        pack_id = seeded["style_pack_id"]
        ver_id = seeded["style_pack_version_id"]

        # 1. Tạo asset IMAGE_LORA trạng thái 'planned' -> KHÔNG được nạp vào loraRefs
        planned_resp = client.post(
            f"/api/v1/style-packs/{pack_id}/versions/{ver_id}/assets",
            json={
                "asset_type": "IMAGE_LORA",
                "name_vi": "LoRA chờ huấn luyện",
                "r2_key": "loras/planned.safetensors.enc",
                "is_secret_ip": True,
                "lifecycle_status": "planned",
            },
        )
        assert planned_resp.status_code == 201
        assert planned_resp.json()["lifecycle_status"] == "planned"

        run_style_1 = client.post(
            f"/api/v1/episodes/{ep_id}/graph/nodes/node_style/run", json={"force": True}
        )
        assert run_style_1.status_code == 200
        style_out_1 = run_style_1.json()["node_outputs"]["node_style"]["outputs"]["out_style"]
        assert style_out_1["loraRefs"] == []
        assert style_out_1["loraStatusSummary"]["image_lora"] == "planned"

        # 2. Job mô phỏng tạo asset 'trained' với is_simulated=True -> chặn nâng lên 'validated'
        sim_job = client.post(
            "/api/v1/tuning/lora-jobs",
            json={
                "source_pack_version_id": ver_id,
                "target_type": "IMAGE_LORA",
                "trainer_engine": "ai-toolkit",
                "simulate_progress": True,
            },
        )
        assert sim_job.status_code == 201
        sim_asset = sim_job.json()["output_asset"]
        assert sim_asset["lifecycle_status"] == "trained"
        assert sim_asset["is_simulated"] is True

        blocked = client.patch(
            f"/api/v1/style-packs/{pack_id}/versions/{ver_id}/assets/{sim_asset['id']}/lifecycle",
            json={"lifecycle_status": "validated"},
        )
        assert blocked.status_code == 400

        # 3. Upload checkpoint thật -> cho phép chuyển trained -> validated và xuất hiện trong loraRefs
        real_resp = client.post(
            f"/api/v1/style-packs/{pack_id}/versions/{ver_id}/assets",
            json={
                "asset_type": "IMAGE_LORA",
                "name_vi": "LoRA thật v1",
                "r2_key": "loras/real_v1.safetensors.enc",
                "is_secret_ip": True,
                "content_base64": base64.b64encode(b"real-checkpoint").decode("ascii"),
            },
        )
        assert real_resp.status_code == 201
        real_asset_id = real_resp.json()["id"]
        assert real_resp.json()["lifecycle_status"] == "trained"

        ok_val = client.patch(
            f"/api/v1/style-packs/{pack_id}/versions/{ver_id}/assets/{real_asset_id}/lifecycle",
            json={"lifecycle_status": "validated", "validation_note_vi": "Đạt bộ kiểm thử."},
        )
        assert ok_val.status_code == 200
        assert ok_val.json()["lifecycle_status"] == "validated"

        packs = client.get("/api/v1/style-packs").json()
        ver_item = next(v for p in packs if p["id"] == pack_id for v in p["versions"] if v["id"] == ver_id)
        assert ver_item["lora_status_summary"]["image_lora"] == "validated"


class _CostingStubGPUBackend(LocalArtifactGPUBackend):
    async def generate_keyframes(self, **kwargs: Any) -> NodeExecutionOutput:
        res = await super().generate_keyframes(**kwargs)
        res.gpu_cost_usd = 0.025
        res.duration_ms = 90000
        return res


def test_cost_ledger_records_active_retry_llm_idle_and_summary(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'cost.db'}",
        vault_aes256_master_key=VaultCrypto.generate_master_key(),
    )
    app = create_app(
        settings=settings,
        auto_create_schema=True,
        gpu_backend=_CostingStubGPUBackend(tmp_path / "rt"),
        work_dir=tmp_path / "rt",
    )

    with TestClient(app) as client:
        async def _seed():
            async with app.state.session_factory() as s:
                return await seed_all_discovered_bundles(s)

        seeded = asyncio.run(_seed())[0]
        ep_id = seeded["episode_id"]

        # Chạy lần 1 -> GPU_ACTIVE ($0.025)
        r1 = client.post(
            f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_kf/run", json={"force": False}
        )
        assert r1.status_code == 200

        # Chạy ép lần 2 -> GPU_RETRY ($0.025)
        r2 = client.post(
            f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_kf/run", json={"force": True}
        )
        assert r2.status_code == 200

        # Ghi thêm 1 bản ghi LLM_API và mô phỏng stop_instance_safely (15 phút idle @ $1.00/h = $0.25)
        assert (
            client.post(
                "/api/v1/costs/entries",
                json={
                    "episode_id": ep_id,
                    "cost_category": "LLM_API",
                    "provider": "LLM_API",
                    "amount_usd": 0.004,
                },
            ).status_code
            == 201
        )

        async def _simulate_idle_stop() -> float:
            orch = VastGPUOrchestrator(settings)
            async with app.state.session_factory() as s:
                inst = GPUInstance(
                    provider="VAST_AI",
                    external_instance_id=None,
                    hourly_price_usd=Decimal("1.0000"),
                    status="READY",
                    last_active_at=datetime.now(timezone.utc) - timedelta(minutes=15),
                )
                s.add(inst)
                await s.commit()
                await s.refresh(inst)
                res = await orch.stop_instance_safely(s, inst, destroy=False)
                return float(res["overhead_cost_usd"])

        idle_cost = asyncio.run(_simulate_idle_stop())
        assert 0.24 <= idle_cost <= 0.26

        summary = client.get("/api/v1/costs/summary").json()
        assert summary["breakdown_by_category"]["GPU_ACTIVE"] == pytest.approx(0.025, abs=1e-4)
        assert summary["breakdown_by_category"]["GPU_RETRY"] == pytest.approx(0.025, abs=1e-4)
        assert summary["breakdown_by_category"]["LLM_API"] == pytest.approx(0.004, abs=1e-4)
        assert summary["breakdown_by_category"]["GPU_IDLE"] == pytest.approx(idle_cost, abs=1e-4)
        assert summary["marginal_cost_usd"] == pytest.approx(0.029, abs=1e-4)
        assert summary["overhead_cost_usd"] == pytest.approx(0.025 + idle_cost, abs=1e-4)
        assert summary["provider_billed_total_usd"] == pytest.approx(
            summary["marginal_cost_usd"] + summary["overhead_cost_usd"], abs=1e-4
        )
