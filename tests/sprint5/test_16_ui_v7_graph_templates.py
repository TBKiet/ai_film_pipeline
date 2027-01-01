"""Tests cho 3 mẫu đồ thị V7 Audio-First & endpoint POST /episodes/{id}/graph/apply-template."""

from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.config import Settings
from apps.api.db.seed import seed_all_discovered_bundles
from apps.api.main import create_app
from apps.api.modules.dag_engine.catalog import (
    GRAPH_TEMPLATES,
    build_episode_graph_from_template,
)
from apps.api.modules.dag_engine.validator import (
    get_phase_grouped_topological_order,
    parse_and_validate_graph,
)
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto


def test_v7_templates_validate_audio_first_and_defaults() -> None:
    assert set(GRAPH_TEMPLATES.keys()) == {"fast_8", "cinematic_11", "lipsync_12"}

    g8 = build_episode_graph_from_template(
        "fast_8",
        episode_title_vi="Tập mẫu 8 khối",
        raw_script_vi="Lời dẫn ngắn gọn ba cảnh.",
        style_pack_version_id="ver-1",
    )
    assert len(parse_and_validate_graph(g8).nodes) == 8

    g11 = build_episode_graph_from_template(
        "cinematic_11",
        episode_title_vi="Tập Điện ảnh V7",
        raw_script_vi="Lời dẫn điện ảnh bốn cảnh.",
        style_pack_version_id="ver-1",
        ref_r2_keys=["refs/sample_01.png"],
        voice_id="Ngọc Huyền",
    )
    parsed11 = parse_and_validate_graph(g11)
    order11 = get_phase_grouped_topological_order(parsed11)
    assert len(order11) == 11
    # Audio-First: gen_audio phải chạy trước gen_video để tự khớp số frame
    assert order11.index("node_gen_aud") < order11.index("node_gen_vid")
    assert order11.index("node_gen_vid") < order11.index("node_shot_qa")
    assert order11.index("node_shot_qa") < order11.index("node_cinematic_edit")
    assert order11.index("node_cinematic_edit") < order11.index("node_post_export")
    assert order11.index("node_post_export") < order11.index("node_episode_qa")

    nodes11 = {n["id"]: n["config"] for n in g11["nodes"]}
    assert nodes11["node_gen_kf"]["width"] == 928
    assert nodes11["node_gen_kf"]["height"] == 1664
    assert nodes11["node_gen_vid"]["width"] == 720
    assert nodes11["node_gen_vid"]["video_preset"] == "LIGHTX2V_6STEP"
    assert nodes11["node_gen_aud"]["voice_id"] == "Ngọc Huyền"
    assert nodes11["node_gen_aud"]["sfx_mode"] == "COMMERCIAL_SAFE"
    assert nodes11["node_ref"]["ref_r2_keys"] == ["refs/sample_01.png"]

    g12 = build_episode_graph_from_template(
        "lipsync_12",
        episode_title_vi="Tập Thoại V7",
        raw_script_vi="Nhân vật đối thoại trực tiếp.",
        style_pack_version_id="ver-1",
    )
    parsed12 = parse_and_validate_graph(g12)
    order12 = get_phase_grouped_topological_order(parsed12)
    assert len(order12) == 12
    assert order12.index("node_gen_aud") < order12.index("node_lip_sync")
    assert order12.index("node_gen_vid") < order12.index("node_lip_sync")
    assert order12.index("node_lip_sync") < order12.index("node_shot_qa")
    nodes12 = {n["id"]: n["config"] for n in g12["nodes"]}
    assert nodes12["node_lip_sync"]["model_name"] == "infinitetalk_480p_lightx2v"


def test_api_apply_template_preserves_episode_inputs(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'templates.db'}",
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

        asyncio.run(_seed())
        catalog = client.get("/api/v1/dag/catalog").json()
        assert "cinematic_11" in catalog["templates"]

        themes = client.get("/api/v1/themes").json()
        packs = client.get("/api/v1/style-packs").json()
        theme = themes[0]
        ver_id = packs[0]["versions"][0]["id"]

        series = client.post(
            "/api/v1/series",
            json={
                "theme_id": theme["id"],
                "default_pack_version_id": ver_id,
                "title_vi": "Series Kiểm Thử Mẫu V7",
                "aspect_ratio": "9:16",
                "target_duration_sec": 20,
            },
        ).json()

        brief_vals = {}
        for f in theme.get("brief_schema_json", {}).get("fields", []):
            ftype = f.get("type")
            if ftype == "select" and f.get("options"):
                brief_vals[f["key"]] = f["options"][0]
            elif ftype == "boolean":
                brief_vals[f["key"]] = False
            elif ftype == "number":
                brief_vals[f["key"]] = 1
            else:
                brief_vals[f["key"]] = "Gia tri kiem thu"

        ep = client.post(
            "/api/v1/episodes",
            json={
                "series_id": series["id"],
                "episode_number": 1,
                "title_vi": "Tập 1 V7",
                "style_pack_version_id": ver_id,
                "raw_script_vi": "Ánh sáng sớm rọi qua ô cửa nhỏ. Không gian tĩnh lặng.",
                "dynamic_brief_values": brief_vals,
                "graph_template": "cinematic_11",
            },
        )
        assert ep.status_code == 201
        ep_data = ep.json()
        assert len(ep_data["dag_graph_json"]["nodes"]) == 11

        # Gắn ảnh mẫu & giọng đọc rồi đổi sang lipsync_12 -> phải giữ nguyên
        graph = ep_data["dag_graph_json"]
        for n in graph["nodes"]:
            if n["id"] == "node_ref":
                n["config"]["ref_r2_keys"] = ["refs/hero.png"]
            if n["id"] == "node_gen_aud":
                n["config"]["voice_id"] = "Hải Đăng"
        put_res = client.put(f"/api/v1/episodes/{ep_data['id']}/graph", json=graph)
        assert put_res.status_code == 200

        sw = client.post(
            f"/api/v1/episodes/{ep_data['id']}/graph/apply-template",
            json={"template_id": "lipsync_12"},
        )
        assert sw.status_code == 200
        sw_nodes = {n["id"]: n["config"] for n in sw.json()["dag_graph_json"]["nodes"]}
        assert len(sw_nodes) == 12
        assert sw_nodes["node_script"]["raw_script_vi"].startswith("Ánh sáng sớm")
        assert sw_nodes["node_ref"]["ref_r2_keys"] == ["refs/hero.png"]
        assert sw_nodes["node_gen_aud"]["voice_id"] == "Hải Đăng"
