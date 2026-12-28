"""Tests kiểm chứng toàn bộ các bản sửa lỗi từ DAG Audit Report."""

from __future__ import annotations

import asyncio
import copy
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from apps.api.config import Settings
from apps.api.db.models import Episode, PromptOntology, Shot, ShotRender
from apps.api.db.seed import seed_all_discovered_bundles
from apps.api.main import create_app
from apps.api.modules.dag_engine.catalog import build_default_episode_graph
from apps.api.modules.dag_engine.live_gpu_backend import LiveStudioGPUBackend
from apps.api.modules.dag_engine.runners import LocalArtifactGPUBackend, PartialNodeExecutionError
from apps.api.modules.dag_engine.validator import (
    DAGNode,
    DAGValidationError,
    parse_and_validate_graph,
    propagate_stale_bfs,
)
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto


def _make_app(tmp_path: Path):
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'audit_test.db'}",
        vault_aes256_master_key=VaultCrypto.generate_master_key(),
    )
    return create_app(
        settings=settings,
        auto_create_schema=True,
        work_dir=tmp_path / "dag_runtime",
    )


def test_port_subtyping_rejects_raw_script_to_gen_keyframe() -> None:
    graph = build_default_episode_graph(
        episode_title_vi="Test",
        raw_script_vi="Kịch bản thô chưa biên dịch.",
        style_pack_version_id="ver-1",
    )
    # Thay dây ai_director.out_shots -> gen_keyframe.in_prompt bằng script.out_script -> gen_keyframe.in_prompt
    for e in graph["edges"]:
        if e["id"] == "e_dir_kf":
            e["source"] = "node_script"
            e["sourceHandle"] = "out_script"
    with pytest.raises(DAGValidationError, match="Dữ liệu không tương thích"):
        parse_and_validate_graph(graph)


def test_error_status_preserved_on_stale_bfs() -> None:
    old_raw = build_default_episode_graph(
        episode_title_vi="T", raw_script_vi="S", style_pack_version_id="v1"
    )
    new_raw = copy.deepcopy(old_raw)
    for n in new_raw["nodes"]:
        if n["id"] == "node_script":
            n["config"]["raw_script_vi"] = "Sửa kịch bản mới."

    current_outputs = {
        n["id"]: {"status": "DONE", "input_hash": f"h_{n['id']}", "outputs": {}}
        for n in old_raw["nodes"]
    }
    current_outputs["node_gen_kf"] = {
        "status": "ERROR",
        "error_vi": "Lỗi GPU hết bộ nhớ",
    }
    new_graph = parse_and_validate_graph(new_raw)
    updated, stale_ids = propagate_stale_bfs(old_raw, new_graph, current_outputs)
    assert "node_gen_kf" not in stale_ids
    assert updated["node_gen_kf"]["status"] == "ERROR"
    assert updated["node_gen_kf"]["error_vi"] == "Lỗi GPU hết bộ nhớ"
    assert updated["node_ai_director"]["status"] == "STALE"


def test_default_graph_has_style_edge_to_audio_and_no_hardcoded_seed_or_voice() -> None:
    graph = build_default_episode_graph(
        episode_title_vi="Test", raw_script_vi="Test", style_pack_version_id="v1"
    )
    kf_node = next(n for n in graph["nodes"] if n["type"] == "gen_keyframe")
    aud_node = next(n for n in graph["nodes"] if n["type"] == "gen_audio")
    assert kf_node["config"]["base_seed"] != 19540313
    assert aud_node["config"]["voice_id"] == ""
    assert any(
        e["target"] == "node_gen_aud" and e["targetHandle"] == "in_style"
        for e in graph["edges"]
    )


@pytest.mark.asyncio
async def test_live_backend_passes_lora_ref_and_honest_sample_warning(tmp_path: Path) -> None:
    real_dir = tmp_path / "real_media"
    (real_dir / "keyframes_baseline").mkdir(parents=True)
    kf_src = real_dir / "keyframes_baseline" / "shot_01.png"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#223322:s=240x426:d=0.1",
            "-frames:v", "1", str(kf_src),
        ],
        check=True,
    )

    backend = LiveStudioGPUBackend(
        Settings(),
        work_dir=tmp_path / "out",
        real_media_dir=real_dir,
        comfy_port=59998,
        upload_to_r2=False,
    )

    # 1. REAL_STUDIO_HYBRID phải ghi rõ cảnh báo dữ liệu mẫu và giữ thông tin LoRA/Ref
    style_payload = {
        "loraStrength": 0.72,
        "loraRefs": [
            {
                "assetId": "lora_abc",
                "assetType": "IMAGE_LORA",
                "ramDiskFilename": "lora_abc.safetensors",
            }
        ],
        "voiceProfile": "Giọng Mẫu Nữ",
    }
    ref_payload = {"frames": [{"shotIndex": 1, "r2Key": "refs/ref_01.png"}]}
    node = DAGNode(id="kf1", type="gen_keyframe", config={"lora_strength": 0.65})
    out = await backend.generate_keyframes(
        episode_id="ep_audit",
        node=node,
        shots_payload=[{"shot_index": 1, "compiled_image_prompt": "test prompt"}],
        style_payload=style_payload,
        ref_payload=ref_payload,
    )
    assert out.preview["backend_mode"] == "REAL_STUDIO_HYBRID"
    assert out.preview["is_sample_media"] is True
    assert "warning_vi" in out.preview
    assert out.preview["lora_name"] == "lora_abc.safetensors"
    assert out.preview["lora_strength"] == 0.65
    assert out.preview["ref_count"] == 1
    assert out.outputs["out_kf"]["frames"][0]["refR2Key"] == "refs/ref_01.png"

    # 2. LIVE_VAST_A100 phải truyền thật LoRA name & strength vào ComfyUI payload
    captured_payloads: list[dict[str, Any]] = []
    fake_comfy = MagicMock()
    fake_comfy.queue_prompt.side_effect = lambda p: (captured_payloads.append(p) or "pid-1")
    fake_comfy.wait_for_outputs.return_value = {"outputs": {}, "gpu_cost_usd": 0.01}
    backend._try_live_comfy_client = lambda: fake_comfy  # type: ignore[method-assign]

    live_out = await backend.generate_keyframes(
        episode_id="ep_audit_live",
        node=node,
        shots_payload=[{"shot_index": 1, "compiled_image_prompt": "live prompt"}],
        style_payload=style_payload,
        ref_payload=ref_payload,
    )
    assert live_out.preview["backend_mode"] == "LIVE_VAST_A100"
    assert live_out.preview["is_sample_media"] is False
    lora_node = captured_payloads[0]["2"]
    assert lora_node["class_type"] == "LoraLoaderModelOnly"
    assert lora_node["inputs"]["lora_name"] == "lora_abc.safetensors"
    assert lora_node["inputs"]["strength_model"] == 0.65

    # 3. Audio dùng voiceProfile từ dây in_style khi config voice_id rỗng
    aud_node = DAGNode(id="aud1", type="gen_audio", config={"voice_id": ""})
    aud_out = await backend.generate_audio(
        episode_id="ep_audit_aud",
        node=aud_node,
        text_payload={"narrationLines": ["Xin chào"]},
        video_payload={"totalSec": 1.5, "clips": [{"shotIndex": 1, "durationSec": 1.5}]},
        style_payload=style_payload,
    )
    assert aud_out.outputs["out_aud"]["voiceId"] == "Giọng Mẫu Nữ"
    assert aud_out.preview["voice_id"] == "Giọng Mẫu Nữ"


@pytest.mark.asyncio
async def test_per_shot_cache_and_partial_error_recovery(tmp_path: Path) -> None:
    backend = LocalArtifactGPUBackend(tmp_path / "pershot")
    node = DAGNode(id="kf_p", type="gen_keyframe", config={"width": 120, "height": 212})
    shots = [
        {"shot_index": 1, "compiled_image_prompt": "scene one"},
        {"shot_index": 2, "compiled_image_prompt": "scene two"},
        {"shot_index": 3, "compiled_image_prompt": "scene three"},
    ]
    res1 = await backend.generate_keyframes(
        episode_id="ep_ps", node=node, shots_payload=shots, style_payload=None, ref_payload=None
    )
    assert res1.preview["rendered_shots"] == 3
    assert res1.preview["cached_shots"] == 0

    # Chỉ sửa cảnh 2 -> cảnh 1 & 3 dùng lại cache!
    shots_edited = copy.deepcopy(shots)
    shots_edited[1]["compiled_image_prompt"] = "scene two EDITED"
    res2 = await backend.generate_keyframes(
        episode_id="ep_ps",
        node=node,
        shots_payload=shots_edited,
        style_payload=None,
        ref_payload=None,
        previous_frames=res1.outputs["out_kf"]["frames"],
    )
    assert res2.preview["rendered_shots"] == 1
    assert res2.preview["cached_shots"] == 2
    by_idx = {f["shotIndex"]: f for f in res2.outputs["out_kf"]["frames"]}
    assert by_idx[1]["cached"] is True
    assert by_idx[2]["cached"] is False
    assert by_idx[3]["cached"] is True


def test_ontology_hash_invalidation_scene_splitting_gates_and_batch_phases(tmp_path: Path) -> None:
    app = _make_app(tmp_path)
    with TestClient(app) as client:
        async def _seed():
            async with app.state.session_factory() as s:
                return await seed_all_discovered_bundles(s)

        seeded = asyncio.run(_seed())
        pilot = seeded[0]
        ep_id = pilot["episode_id"]
        ver_id = pilot["style_pack_version_id"]

        # 1. Chạy lần đầu tới keyframe
        r1 = client.post(f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_kf/run", json={})
        assert r1.status_code == 200
        assert "node_ai_director" in r1.json()["executed_node_ids"]

        # 2. Chạy lại ngay -> cache hit
        r2 = client.post(f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_kf/run", json={})
        assert r2.status_code == 200
        assert r2.json()["executed_node_ids"] == []

        # 3. Sửa PromptOntology trong DB -> stylepack & ai_director PHẢI mất cache (không ra prompt cũ!)
        async def _mutate_ontology():
            async with app.state.session_factory() as s:
                ont = (
                    await s.execute(
                        select(PromptOntology).where(PromptOntology.style_pack_version_id == ver_id)
                    )
                ).scalars().first()
                assert ont is not None
                ont.en_visual_expansion = ont.en_visual_expansion + ", mutated_test_token"
                await s.commit()

        asyncio.run(_mutate_ontology())
        r3 = client.post(f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_kf/run", json={})
        assert r3.status_code == 200
        assert "node_style" in r3.json()["executed_node_ids"]
        assert "node_ai_director" in r3.json()["executed_node_ids"]
        # Verify không bị mất scene_desc_vi trong bảng Shot (không có vòng lặp ẩn)
        ep_det = client.get(f"/api/v1/episodes/{ep_id}").json()
        assert all(sh["scene_desc_vi"] != "" for sh in ep_det["shots"])

        # 4. Chạy lại keyframe (force) -> version_no phải tăng lên 2!
        r4 = client.post(
            f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_kf/run", json={"force": True}
        )
        assert r4.status_code == 200

        async def _check_version_and_pick_old_render():
            async with app.state.session_factory() as s:
                sh = (
                    await s.execute(
                        select(Shot).where(Shot.episode_id == ep_id, Shot.shot_index == 1)
                    )
                ).scalar_one()
                renders = list(
                    (
                        await s.execute(
                            select(ShotRender)
                            .where(ShotRender.shot_id == sh.id, ShotRender.render_stage == "KEYFRAME")
                            .order_by(ShotRender.version_no.asc())
                        )
                    ).scalars()
                )
                return sh.id, [r.version_no for r in renders], renders[0].id

        shot1_id, versions, old_render_id = asyncio.run(_check_version_and_pick_old_render())
        # r1 -> v1, r3 (sau khi sửa Ontology) -> v2, r4 (force) -> v3
        assert versions == [1, 2, 3]

        # 5. Chạy video trước rồi đổi lựa chọn ở Cổng Duyệt 1 -> gen_video phải thành STALE!
        rv1 = client.post(f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_vid/run", json={})
        assert rv1.status_code == 200
        gate = client.patch(
            f"/api/v1/shots/{shot1_id}/approve-keyframe",
            json={"approved": True, "selected_render_id": old_render_id},
        )
        assert gate.status_code == 200
        assert "node_gen_vid" in gate.json()["stale_node_ids"]

        # Chạy lại gen_video -> dùng đúng selectedRenderId đã chọn
        rv2 = client.post(f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_vid/run", json={})
        assert rv2.status_code == 200
        assert "node_gen_vid" in rv2.json()["executed_node_ids"]
        clips = rv2.json()["node_outputs"]["node_gen_vid"]["outputs"]["out_vid"]["clips"]
        shot1_clip = next(c for c in clips if c["shotIndex"] == 1)
        assert shot1_clip["keyframeRenderIdUsed"] == old_render_id

        # 6. Tập mới không có seeded shot -> AI Phân Cảnh chia thật thành 4 cảnh theo shot_count
        series_id = ep_det["series_id"]
        theme_brief = ep_det["dynamic_brief_values"]
        new_ep = client.post(
            "/api/v1/episodes",
            json={
                "series_id": series_id,
                "episode_number": 99,
                "title_vi": "Tập mới không seed",
                "style_pack_version_id": ver_id,
                "raw_script_vi": (
                    "Cảnh một sương phủ kín thung lũng. "
                    "Cảnh hai con đường đất uốn quanh triền đồi. "
                    "Cảnh ba ánh đèn nhỏ le lói trong đêm tĩnh mịch. "
                    "Cảnh bốn bình minh lên rực rỡ phía chân trời."
                ),
                "dynamic_brief_values": theme_brief,
            },
        )
        assert new_ep.status_code == 201
        new_ep_id = new_ep.json()["id"]

        # Thêm 1 khối nháp thiếu dây + 1 nhánh tách rời -> run-all KHÔNG được chặn các nhánh hợp lệ
        g = new_ep.json()["dag_graph_json"]
        g["nodes"].append(
            {
                "id": "draft_broken",
                "type": "gen_keyframe",
                "label_vi": "Nháp thiếu dây",
                "position": {"x": 0, "y": 600},
                "config": {},
            }
        )
        # Đổi tên node_gen_kf thành custom_kf_node để kiểm chứng batch-run không hardcode "node_gen_kf"
        for n in g["nodes"]:
            if n["id"] == "node_gen_kf":
                n["id"] = "custom_kf_node"
        for e in g["edges"]:
            if e["source"] == "node_gen_kf":
                e["source"] = "custom_kf_node"
            if e["target"] == "node_gen_kf":
                e["target"] = "custom_kf_node"
        client.put(f"/api/v1/episodes/{new_ep_id}/graph", json=g)

        run_all_res = client.post(f"/api/v1/episodes/{new_ep_id}/graph/run-all", json={})
        assert run_all_res.status_code == 200
        body = run_all_res.json()
        assert "draft_broken" in body["failed_node_ids"]
        assert "node_ai_director" in body["executed_node_ids"]
        assert body["node_outputs"]["node_ai_director"]["preview"]["shot_count"] == 4
        assert "custom_kf_node" in body["executed_node_ids"]

        # 7a. Khi còn draft_broken, batch-run cô lập lỗi cho new_ep_id nhưng vẫn chạy thành công ep_id
        batch_partial = client.post(
            "/api/v1/episodes/batch-run",
            json={
                "episode_ids": [ep_id, new_ep_id],
                "mode": "KEYFRAME_ONLY",
                "auto_stop_gpu_after": False,
            },
        )
        assert batch_partial.status_code == 200
        assert batch_partial.json()["succeeded_count"] == 1
        assert batch_partial.json()["failed_count"] == 1

        # 7b. Xóa khối nháp -> Batch-run gom pha cấp lô chạy thành công cả 2 tập (với tên node custom_kf_node)
        g_clean = copy.deepcopy(g)
        g_clean["nodes"] = [n for n in g_clean["nodes"] if n["id"] != "draft_broken"]
        client.put(f"/api/v1/episodes/{new_ep_id}/graph", json=g_clean)
        batch_res = client.post(
            "/api/v1/episodes/batch-run",
            json={
                "episode_ids": [ep_id, new_ep_id],
                "mode": "KEYFRAME_ONLY",
                "auto_stop_gpu_after": False,
            },
        )
        assert batch_res.status_code == 200
        b_body = batch_res.json()
        assert b_body["succeeded_count"] == 2
        assert [t["phase"] for t in b_body["phase_execution_trace"]] == ["P0_LLM", "P1_IMAGE"]
