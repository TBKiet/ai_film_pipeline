"""Tests Sprint 4: Ontology CRUD, Tuning Evaluations, LoRA Jobs (IP Vault) & Promote Golden Pack."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.config import Settings
from apps.api.db.seed import seed_all_discovered_bundles
from apps.api.main import create_app
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto
from apps.api.routers.themes_packs import PROTECTED_R2_PLACEHOLDER


def test_sprint4_lab_ontology_crud_evaluations_lora_and_golden_promote(tmp_path: Path) -> None:
    db_file = tmp_path / "sprint4.db"
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        vault_aes256_master_key=VaultCrypto.generate_master_key(),
    )
    app = create_app(
        settings=settings,
        auto_create_schema=True,
        work_dir=tmp_path / "dag_runtime",
    )

    with TestClient(app) as client:
        async def _seed() -> list[dict]:
            async with app.state.session_factory() as session:
                return await seed_all_discovered_bundles(session)

        seeded = asyncio.run(_seed())
        pilot = seeded[0]
        ep_id = pilot["episode_id"]
        pack_id = pilot["style_pack_id"]
        ver_id = pilot["style_pack_version_id"]

        # 1. CRUD Từ điển Văn hóa (POST -> GET -> PATCH -> DELETE)
        ont_add = client.post(
            f"/api/v1/versions/{ver_id}/ontologies",
            json={
                "category": "PROP",
                "vi_keyword": "đèn bão cũ",
                "en_visual_expansion": "weathered metal storm lantern",
                "negative_terms": "modern LED",
                "priority": 15,
            },
        )
        assert ont_add.status_code == 201
        ont_id = ont_add.json()["id"]

        ont_list = client.get(f"/api/v1/versions/{ver_id}/ontologies").json()
        assert any(o["id"] == ont_id for o in ont_list)

        ont_patch = client.patch(
            f"/api/v1/versions/{ver_id}/ontologies/{ont_id}",
            json={"is_active": False, "priority": 20},
        )
        assert ont_patch.status_code == 200
        assert ont_patch.json()["is_active"] is False

        ont_del = client.delete(f"/api/v1/versions/{ver_id}/ontologies/{ont_id}")
        assert ont_del.status_code == 200
        assert ont_del.json()["deleted"] is True

        # 2. Chạy Keyframe để có ShotRender -> Chấm điểm & Gom Dataset
        run_kf = client.post(f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_kf/run", json={})
        assert run_kf.status_code == 200
        ep_detail = client.get(f"/api/v1/episodes/{ep_id}").json()
        render_id = ep_detail["shots"][0]["selected_keyframe_render_id"]
        assert render_id is not None

        ev_resp = client.post(
            "/api/v1/tuning/evaluations",
            json={
                "shot_render_id": render_id,
                "rating_score": 5,
                "is_dataset_candidate": True,
                "failure_tags_json": [],
                "notes_vi": "Bố cục đạt chuẩn, ánh sáng đẹp",
            },
        )
        assert ev_resp.status_code == 201

        eval_list = client.get(
            f"/api/v1/tuning/evaluations?episode_id={ep_id}&dataset_only=true"
        ).json()
        assert eval_list["summary"]["dataset_candidate_count"] == 1
        assert eval_list["summary"]["avg_rating"] == 5.0
        assert len(eval_list["items"]) == 1

        # 3. Tạo Job train LoRA (QUEUED & simulated SUCCEEDED bảo vệ IP)
        queued_job = client.post(
            "/api/v1/tuning/lora-jobs",
            json={
                "source_pack_version_id": ver_id,
                "target_type": "IMAGE_LORA",
                "trainer_engine": "ai-toolkit",
                "rank": 16,
                "alpha": 16,
                "learning_rate": 0.0001,
                "steps": 1500,
                "simulate_progress": False,
            },
        )
        assert queued_job.status_code == 201
        assert queued_job.json()["status"] == "QUEUED"
        assert queued_job.json()["hyperparams_json"]["output_folder_remote"] == "/dev/shm/vault_loras"

        sim_job = client.post(
            "/api/v1/tuning/lora-jobs",
            json={
                "source_pack_version_id": ver_id,
                "target_type": "IMAGE_LORA",
                "trainer_engine": "ai-toolkit",
                "rank": 16,
                "alpha": 16,
                "learning_rate": 0.0001,
                "steps": 1200,
                "simulate_progress": True,
            },
        )
        assert sim_job.status_code == 201
        sim_body = sim_job.json()
        assert sim_body["status"] == "SUCCEEDED"
        assert sim_body["progress_pct"] == 100
        assert len(sim_body["loss_history_json"]) == 8
        assert sim_body["output_asset"]["is_secret_ip"] is True
        assert sim_body["output_asset"]["r2_key"] == PROTECTED_R2_PLACEHOLDER

        # 4. Chốt Bản Chuẩn (Promote Golden Pack)
        promote_res = client.post(f"/api/v1/style-packs/{pack_id}/versions/{ver_id}/promote")
        assert promote_res.status_code == 200
        assert promote_res.json()["status"] == "GOLDEN"
        assert promote_res.json()["active_golden_version_id"] == ver_id
