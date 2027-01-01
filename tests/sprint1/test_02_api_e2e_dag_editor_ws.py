"""Tests End-to-End FastAPI /api/v1: Seed đa chủ đề, IP Vault Redaction, DAG 8 khối, Editor & WS."""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.config import Settings
from apps.api.db.seed import seed_all_discovered_bundles
from apps.api.main import create_app
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto
from apps.api.routers.themes_packs import PROTECTED_R2_PLACEHOLDER


def _make_test_app(tmp_path: Path):
    db_file = tmp_path / "vnfilm_test.db"
    master_key = VaultCrypto.generate_master_key()
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{db_file}",
        vault_aes256_master_key=master_key,
    )
    app = create_app(
        settings=settings,
        auto_create_schema=True,
        work_dir=tmp_path / "dag_runtime",
    )
    return app


def test_full_sprint1_studio_flow_dag_cache_stale_editor_and_ws(tmp_path: Path) -> None:
    app = _make_test_app(tmp_path)

    with TestClient(app) as client:
        # 1. Health & DAG Catalog (5 màu cổng + 13 khối gồm lip_sync, shot_qa, cinematic_edit, episode_qa)
        assert client.get("/api/v1/health").json()["status"] == "ok"
        catalog = client.get("/api/v1/dag/catalog").json()
        assert set(catalog["port_types"].keys()) == {"text", "style", "image", "video", "audio"}
        assert len(catalog["nodes"]) == 13
        assert {"lip_sync", "shot_qa", "cinematic_edit", "episode_qa"}.issubset(
            catalog["nodes"].keys()
        )

        # 2. Seed toàn bộ thư mục seeds/ không hardcode (phải nạp >= 2 chủ đề khác nhau)
        async def _seed() -> list[dict]:
            async with app.state.session_factory() as session:
                return await seed_all_discovered_bundles(session)

        seeded = asyncio.run(_seed())
        assert len(seeded) >= 2
        themes = client.get("/api/v1/themes").json()
        assert len(themes) >= 2

        pilot = seeded[0]
        ep_id = pilot["episode_id"]
        pack_id = pilot["style_pack_id"]
        ver_id = pilot["style_pack_version_id"]

        # 3. Bảo vệ IP (Rule 01 #2): upload LoRA bí mật -> API trả về KHÔNG bao giờ lộ raw r2_key
        raw_secret_r2_key = "loras/secret_vault/pilot_v01.safetensors.enc"
        upload_resp = client.post(
            f"/api/v1/style-packs/{pack_id}/versions/{ver_id}/assets",
            json={
                "asset_type": "IMAGE_LORA",
                "name_vi": "LoRA Phong cách v0.1",
                "r2_key": raw_secret_r2_key,
                "is_secret_ip": True,
                "content_base64": base64.b64encode(b"fake-safetensors-weights").decode("ascii"),
            },
        )
        assert upload_resp.status_code == 201
        asset_body = upload_resp.json()
        assert asset_body["is_secret_ip"] is True
        assert asset_body["r2_key"] == PROTECTED_R2_PLACEHOLDER
        assert raw_secret_r2_key not in str(asset_body)

        # 4. WebSocket kết nối sống (ping -> pong)
        with client.websocket_connect(f"/ws/episodes/{ep_id}") as ws:
            hello = ws.receive_json()
            assert hello["event"] == "connected"
            ws.send_text("ping")
            assert ws.receive_json()["event"] == "pong"

        # 5. Chạy riêng khối node_gen_kf -> Lazy Upstream tự kéo chạy 4 khối cha trước rồi chạy node_gen_kf
        run_kf = client.post(f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_kf/run", json={})
        assert run_kf.status_code == 200
        kf_data = run_kf.json()
        assert set(kf_data["executed_node_ids"]) == {
            "node_script",
            "node_style",
            "node_ref",
            "node_ai_director",
            "node_gen_kf",
        }
        assert kf_data["cached_node_ids"] == []
        assert kf_data["node_outputs"]["node_gen_kf"]["status"] == "DONE"

        # 6. Chạy lại đúng node_gen_kf -> 100% Cache Hit (0đ GPU, executed_node_ids == [])
        run_kf_cached = client.post(
            f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_kf/run", json={}
        )
        assert run_kf_cached.status_code == 200
        assert run_kf_cached.json()["executed_node_ids"] == []
        assert "node_gen_kf" in run_kf_cached.json()["cached_node_ids"]

        # 7. Sửa cấu hình node_gen_kf qua PUT /graph -> đánh dấu STALE đúng khối bị ảnh hưởng
        ep_detail = client.get(f"/api/v1/episodes/{ep_id}").json()
        modified_graph = ep_detail["dag_graph_json"]
        for node in modified_graph["nodes"]:
            if node["id"] == "node_gen_kf":
                node["config"]["base_seed"] = 19540507
            if node["id"] == "node_gen_vid":
                node["config"]["clip_duration_sec"] = 1.5
                node["config"]["width"] = 240
                node["config"]["height"] = 426

        put_res = client.put(f"/api/v1/episodes/{ep_id}/graph", json=modified_graph)
        assert put_res.status_code == 200
        assert "node_gen_kf" in put_res.json()["stale_node_ids"]
        assert put_res.json()["node_outputs"]["node_ai_director"]["status"] == "DONE"

        # 8. Chạy toàn bộ đồ thị (run-all): bỏ qua 4 khối cha đang DONE, chạy nốt 4 khối còn lại qua FFmpeg thật!
        run_all = client.post(f"/api/v1/episodes/{ep_id}/graph/run-all", json={})
        assert run_all.status_code == 200
        all_data = run_all.json()
        assert set(all_data["cached_node_ids"]) == {
            "node_script",
            "node_style",
            "node_ref",
            "node_ai_director",
        }
        assert all_data["executed_node_ids"] == [
            "node_gen_kf",
            "node_gen_vid",
            "node_gen_aud",
            "node_post_export",
        ]
        post_prev = all_data["node_outputs"]["node_post_export"]["preview"]
        assert Path(post_prev["local_video_path"]).is_file()
        assert post_prev["measured_lufs"] is not None

        # 9. Cổng Duyệt 1 & 2 trên Shot thật
        ep_after = client.get(f"/api/v1/episodes/{ep_id}").json()
        first_shot = ep_after["shots"][0]
        assert first_shot["selected_keyframe_render_id"] is not None
        assert first_shot["selected_video_render_id"] is not None
        g1 = client.patch(
            f"/api/v1/shots/{first_shot['id']}/approve-keyframe", json={"approved": True}
        )
        g2 = client.patch(
            f"/api/v1/shots/{first_shot['id']}/approve-video", json={"approved": True}
        )
        assert g1.status_code == 200 and g1.json()["is_keyframe_approved"] is True
        assert g2.status_code == 200 and g2.json()["is_video_approved"] is True

        # 10. Phòng Cắt Dựng LosslessCut API: init -> preview-command -> snapshot -> export LOSSLESS
        ed_init = client.post(f"/api/v1/episodes/{ep_id}/editor/init", json={"tail_trim_sec": 0.3})
        assert ed_init.status_code == 200
        assert len(ed_init.json()["segments_json"]) >= 4

        cmd_prev = client.post(
            f"/api/v1/episodes/{ep_id}/editor/preview-command",
            json={"export_mode": "LOSSLESS"},
        )
        assert cmd_prev.status_code == 200
        assert "-c:v copy" in cmd_prev.json()["ffmpeg_command"]

        snap = client.post(
            f"/api/v1/episodes/{ep_id}/editor/snapshot",
            json={"timestamp_sec": 0.4, "save_to_style_pack": True, "asset_name_vi": "Ảnh mẫu cảnh 1"},
        )
        assert snap.status_code == 201
        assert Path(snap.json()["snapshot_path"]).is_file()
        assert snap.json()["saved_style_pack_asset"]["asset_type"] == "REF_SCENE"

        exp = client.post(
            f"/api/v1/episodes/{ep_id}/editor/export",
            json={"export_mode": "LOSSLESS", "aspect_ratio": "9:16"},
        )
        assert exp.status_code == 201
        assert Path(exp.json()["output_video_path"]).is_file()
