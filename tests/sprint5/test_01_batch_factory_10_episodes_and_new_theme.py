"""Tests Sprint 5: Tạo Chủ đề mới 0% hardcode, Lô 10 tập Golden Pack & Batch Run + Auto-Idle Stop."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.config import Settings
from apps.api.main import create_app
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto


def test_sprint5_new_theme_via_api_and_batch_10_episodes(tmp_path: Path) -> None:
    db_file = tmp_path / "sprint5.db"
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
        # 1. Tạo Chủ đề hoàn toàn mới (#3) qua API với 2 trường form động (0% sửa code!)
        theme_resp = client.post(
            "/api/v1/themes",
            json={
                "slug": "am-thuc-duong-pho",
                "name_vi": "Ẩm thực đường phố",
                "description_vi": "Kiểm chứng mở rộng đa chủ đề 0% hardcode",
                "brief_schema_json": {
                    "fields": [
                        {
                            "key": "khung_gio",
                            "label_vi": "Khung giờ",
                            "type": "select",
                            "required": True,
                            "options": ["Sáng sớm", "Chiều muộn", "Đêm khuya"],
                        },
                        {
                            "key": "mon_chinh",
                            "label_vi": "Món ăn chính",
                            "type": "text",
                            "required": True,
                            "options": [],
                        },
                    ]
                },
                "default_guardrails_json": ["watermark", "blurry"],
            },
        )
        assert theme_resp.status_code == 201
        theme_id = theme_resp.json()["id"]

        pack_resp = client.post(
            "/api/v1/style-packs",
            json={
                "theme_id": theme_id,
                "slug": "street-food-pack",
                "name_vi": "Gói Ẩm Thực Đêm",
            },
        )
        assert pack_resp.status_code == 201
        pack_id = pack_resp.json()["id"]

        ver_resp = client.post(
            f"/api/v1/style-packs/{pack_id}/versions",
            json={
                "version_tag": "v1.0",
                "visual_config_json": {"trigger_token": "vn_streetfood_style"},
            },
        )
        assert ver_resp.status_code == 201
        ver_id = ver_resp.json()["id"]

        # Chốt Bản Chuẩn (GOLDEN)
        promo = client.post(f"/api/v1/style-packs/{pack_id}/versions/{ver_id}/promote")
        assert promo.status_code == 200 and promo.json()["status"] == "GOLDEN"

        series_resp = client.post(
            "/api/v1/series",
            json={
                "theme_id": theme_id,
                "default_pack_version_id": ver_id,
                "title_vi": "Series Kiểm Chứng 10 Tập",
                "aspect_ratio": "9:16",
                "target_duration_sec": 20,
            },
        )
        assert series_resp.status_code == 201
        series_id = series_resp.json()["id"]

        # 2. Tạo lô 10 tập liên tiếp yêu cầu Golden Pack
        batch_create = client.post(
            f"/api/v1/series/{series_id}/episodes/batch-create",
            json={
                "style_pack_version_id": ver_id,
                "require_golden": True,
                "episodes": [
                    {
                        "episode_number": i,
                        "title_vi": f"Tập thử nghiệm #{i}",
                        "raw_script_vi": f"Cảnh khói bếp ấm áp số {i}.",
                        "dynamic_brief_values": {
                            "khung_gio": "Đêm khuya",
                            "mon_chinh": f"Món số {i}",
                        },
                    }
                    for i in range(1, 11)
                ],
            },
        )
        assert batch_create.status_code == 201
        assert batch_create.json()["created_count"] == 10
        ep_ids = [e["id"] for e in batch_create.json()["created_episodes"]]

        # 3. Chạy gom pha KEYFRAME_ONLY cho cả 10 tập liên tiếp + Auto-Idle Stop
        batch_run = client.post(
            "/api/v1/episodes/batch-run",
            json={
                "episode_ids": ep_ids,
                "mode": "KEYFRAME_ONLY",
                "auto_stop_gpu_after": True,
            },
        )
        assert batch_run.status_code == 200
        report = batch_run.json()
        assert report["total_episodes"] == 10
        assert report["succeeded_count"] == 10
        assert report["failed_count"] == 0
        assert report["avg_cost_per_episode_usd"] < 0.10
