"""Tests cho các bản vá LIVE ComfyUI A100, Gate Pause, Branch-Safe Gate & Node Media Preview."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from apps.api.config import REPO_ROOT, Settings
from apps.api.db.models import Shot, ShotRender
from apps.api.db.seed import seed_all_discovered_bundles
from apps.api.main import create_app
from apps.api.modules.comfy_client.workflow_loader import build_workflow_payload
from apps.api.modules.dag_engine.live_gpu_backend import LiveStudioGPUBackend
from apps.api.modules.dag_engine.validator import DAGNode
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto

WORKFLOWS_DIR = REPO_ROOT / "workers" / "vast-a100-comfy" / "workflows"


def test_qwen_and_wan_workflows_wire_optional_ref_steps_lora_and_fps() -> None:
    # 1. Qwen-Image không có ref & không có LoRA -> bypass cả node 2, 12, 13 và giữ steps tùy chỉnh
    q_base, _ = build_workflow_payload(
        "qwen_image_keyframe_api.json",
        {
            "__POSITIVE_PROMPT__": "scenic dawn",
            "__NEGATIVE_PROMPT__": "blur",
            "__SEED__": 7,
            "__WIDTH__": 720,
            "__HEIGHT__": 1280,
            "__STEPS__": 28,
            "__LORA_NAME__": "",
            "__LORA_STRENGTH__": 0.0,
            "__REF_IMAGE__": "",
        },
        workflows_dir=WORKFLOWS_DIR,
    )
    assert "2" not in q_base
    assert "12" not in q_base and "13" not in q_base
    assert q_base["9"]["inputs"]["steps"] == 28
    assert q_base["9"]["inputs"]["latent_image"] == ["8", 0]
    assert q_base["9"]["inputs"]["denoise"] == 1.0

    # 2. Qwen-Image có ref image -> nối VAEEncode (node 13) vào KSampler.latent_image
    q_ref, _ = build_workflow_payload(
        "qwen_image_keyframe_api.json",
        {
            "__POSITIVE_PROMPT__": "scenic dawn",
            "__NEGATIVE_PROMPT__": "blur",
            "__SEED__": 7,
            "__WIDTH__": 720,
            "__HEIGHT__": 1280,
            "__STEPS__": 24,
            "__REF_IMAGE__": "uploaded_ref.png",
            "__DENOISE__": 0.72,
        },
        workflows_dir=WORKFLOWS_DIR,
    )
    assert q_ref["12"]["inputs"]["image"] == "uploaded_ref.png"
    assert q_ref["9"]["inputs"]["latent_image"] == ["13", 0]
    assert q_ref["9"]["inputs"]["denoise"] == 0.72

    # 3. Wan 2.2 không có VIDEO_LORA -> bypass node 18, 19 và nhận fps động
    w_base, _ = build_workflow_payload(
        "wan22_a14b_i2v_api.json",
        {
            "__POSITIVE_PROMPT__": "slow pan",
            "__NEGATIVE_PROMPT__": "blur",
            "__SEED__": 11,
            "__WIDTH__": 480,
            "__HEIGHT__": 832,
            "__INPUT_IMAGE__": "uploaded_kf.png",
            "__FRAMES__": 81,
            "__FPS__": 24,
        },
        workflows_dir=WORKFLOWS_DIR,
    )
    assert "18" not in w_base and "19" not in w_base
    assert w_base["3"]["inputs"]["model"] == ["2", 0]
    assert w_base["6"]["inputs"]["model"] == ["5", 0]
    assert w_base["16"]["inputs"]["fps"] == 24

    # 4. Wan 2.2 có VIDEO_LORA -> giữ node 18 & 19 nối sau 2 & 5
    w_lora, _ = build_workflow_payload(
        "wan22_a14b_i2v_api.json",
        {
            "__POSITIVE_PROMPT__": "slow pan",
            "__NEGATIVE_PROMPT__": "blur",
            "__SEED__": 11,
            "__WIDTH__": 480,
            "__HEIGHT__": 832,
            "__INPUT_IMAGE__": "uploaded_kf.png",
            "__FRAMES__": 81,
            "__FPS__": 16,
            "__VIDEO_LORA_NAME__": "vid_style.safetensors",
            "__VIDEO_LORA_STRENGTH__": 0.8,
        },
        workflows_dir=WORKFLOWS_DIR,
    )
    assert w_lora["18"]["inputs"]["lora_name"] == "vid_style.safetensors"
    assert w_lora["19"]["inputs"]["strength_model"] == 0.8
    assert w_lora["3"]["inputs"]["model"] == ["18", 0]
    assert w_lora["6"]["inputs"]["model"] == ["19", 0]


@pytest.mark.asyncio
async def test_live_backend_uploads_media_for_wan_and_runs_live_audio(tmp_path: Path) -> None:
    kf_path = tmp_path / "shot_01.png"
    vid_path = tmp_path / "shot_01.mp4"
    wav_path = tmp_path / "sample.wav"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#223344:s=240x426:d=0.1",
            "-frames:v", "1", str(kf_path),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#223344:s=240x426:r=16:d=1.0",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(vid_path),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=0.5",
            str(wav_path),
        ],
        check=True,
    )

    queued: list[dict[str, Any]] = []
    fake_comfy = MagicMock()
    fake_comfy.upload_image.return_value = "remote_kf_01.png"
    fake_comfy.upload_video.return_value = "remote_vid_01.mp4"
    fake_comfy.queue_prompt.side_effect = lambda p: (queued.append(p) or f"pid-{len(queued)}")
    fake_comfy.wait_for_outputs.return_value = {
        "outputs": {"3": {"audio": [{"filename": "out.wav", "subfolder": "", "type": "output"}]}},
        "gpu_cost_usd": 0.005,
    }
    fake_comfy.download_output_file.return_value = wav_path.read_bytes()

    backend = LiveStudioGPUBackend(
        Settings(), work_dir=tmp_path / "out", real_media_dir=tmp_path / "none", upload_to_r2=False
    )
    backend._try_live_comfy_client = lambda: fake_comfy  # type: ignore[method-assign]

    # Video live phải gọi upload_image trước và truyền remote_kf_01.png (không phải local path)
    vid_node = DAGNode(id="v1", type="gen_video", config={"fps": 24, "frames": 49})
    vid_out = await backend.generate_videos(
        episode_id="ep_live",
        node=vid_node,
        keyframes_payload={"frames": [{"shotIndex": 1, "localPath": str(kf_path), "r2Key": "kf.png"}]},
        prompt_payload={"shots": [{"shot_index": 1, "compiled_video_prompt": "gentle breeze"}]},
        style_payload={
            "loraStrength": 0.7,
            "loraRefs": [{"assetId": "vidlora1", "assetType": "VIDEO_LORA", "ramDiskFilename": "vidlora1.safetensors"}],
        },
    )
    assert vid_out.preview["backend_mode"] == "LIVE_VAST_A100"
    fake_comfy.upload_image.assert_called_once()
    assert queued[0]["9"]["inputs"]["image"] == "remote_kf_01.png"
    assert queued[0]["16"]["inputs"]["fps"] == 24
    assert queued[0]["18"]["inputs"]["lora_name"] == "vidlora1.safetensors"

    # Audio live (bật rõ sfx_mode=MMAUDIO_NONCOMMERCIAL) phải gọi vieneu_tts_v3_api.json + mmaudio_sfx_api.json
    aud_node = DAGNode(
        id="a1",
        type="gen_audio",
        config={"voice_id": "", "sfx_mode": "MMAUDIO_NONCOMMERCIAL"},
    )
    aud_out = await backend.generate_audio(
        episode_id="ep_live",
        node=aud_node,
        text_payload={"narrationLines": ["Câu thuyết minh thử nghiệm."]},
        video_payload={"totalSec": 1.0, "clips": [{"shotIndex": 1, "localPath": str(vid_path), "durationSec": 1.0}]},
        style_payload={"voiceProfile": "Giọng Studio A"},
    )
    assert aud_out.preview["backend_mode"] == "LIVE_VAST_A100"
    assert aud_out.preview["is_sample_media"] is False
    assert aud_out.preview["voice_id"] == "Giọng Studio A"
    fake_comfy.upload_video.assert_called_once()
    # queued[1] là VieNeu-TTS, queued[2] là MMAudio
    assert queued[1]["2"]["class_type"] == "VieNeuTTSSynthesize"
    assert queued[1]["2"]["inputs"]["voice_preset"] == "Giọng Studio A"
    assert queued[2]["3"]["class_type"] == "MMAudioSampler"
    assert queued[2]["2"]["inputs"]["video"] == "remote_vid_01.mp4"


def test_gate_pause_node_media_stream_and_branch_safe_gate1(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'ux_test.db'}",
        vault_aes256_master_key=VaultCrypto.generate_master_key(),
    )
    app = create_app(settings=settings, auto_create_schema=True, work_dir=tmp_path / "dag_rt")

    with TestClient(app) as client:
        async def _seed():
            async with app.state.session_factory() as s:
                return await seed_all_discovered_bundles(s)

        ep_id = asyncio.run(_seed())[0]["episode_id"]

        # 1. Chạy tới Cổng 1 (stop_after_phase="P1_IMAGE") -> chỉ chạy P0 + P1, chưa chạy video/audio/export
        res = client.post(
            f"/api/v1/episodes/{ep_id}/graph/run-all",
            json={"stop_after_phase": "P1_IMAGE"},
        )
        assert res.status_code == 200
        body = res.json()
        assert body["paused_after_phase"] == "P1_IMAGE"
        assert "node_gen_kf" in body["executed_node_ids"]
        assert "node_gen_vid" not in body["executed_node_ids"]
        assert "node_gen_aud" not in body["executed_node_ids"]
        assert "node_post_export" not in body["executed_node_ids"]

        # 2. Endpoint media stream trả PNG thật của khối node_gen_kf
        media_resp = client.get(
            f"/api/v1/episodes/{ep_id}/nodes/node_gen_kf/media?index=0&kind=image"
        )
        assert media_resp.status_code == 200
        assert media_resp.headers["content-type"].startswith("image/png")
        assert len(media_resp.content) > 100

        # 3. Mẫu 2 rẽ nhánh song song: 2 nhánh prompt_card cùng shot_index=1 -> không đè Cổng Duyệt 1 lẫn nhau
        ep_det = client.get(f"/api/v1/episodes/{ep_id}").json()
        series_id = ep_det["series_id"]
        ver_id = ep_det["style_pack_version_id"]
        brief = ep_det["dynamic_brief_values"]
        ep2 = client.post(
            "/api/v1/episodes",
            json={
                "series_id": series_id,
                "episode_number": 55,
                "title_vi": "Test Mẫu 2 song song",
                "style_pack_version_id": ver_id,
                "raw_script_vi": "Test",
                "dynamic_brief_values": brief,
            },
        ).json()
        ep2_id = ep2["id"]
        parallel_graph = {
            "nodes": [
                {"id": "p_a", "type": "prompt_card", "label_vi": "Nhánh A", "position": {"x": 0, "y": 0}, "config": {"shot_index": 1, "scene_desc_vi": "A"}},
                {"id": "p_b", "type": "prompt_card", "label_vi": "Nhánh B", "position": {"x": 0, "y": 200}, "config": {"shot_index": 1, "scene_desc_vi": "B"}},
                {"id": "kf_a", "type": "gen_keyframe", "label_vi": "KF A", "position": {"x": 200, "y": 0}, "config": {"width": 120, "height": 212}},
                {"id": "kf_b", "type": "gen_keyframe", "label_vi": "KF B", "position": {"x": 200, "y": 200}, "config": {"width": 120, "height": 212}},
                {"id": "vid_a", "type": "gen_video", "label_vi": "VID A", "position": {"x": 400, "y": 0}, "config": {"clip_duration_sec": 1.0, "width": 120, "height": 212}},
                {"id": "vid_b", "type": "gen_video", "label_vi": "VID B", "position": {"x": 400, "y": 200}, "config": {"clip_duration_sec": 1.0, "width": 120, "height": 212}},
            ],
            "edges": [
                {"id": "e1", "source": "p_a", "sourceHandle": "out_prompt", "target": "kf_a", "targetHandle": "in_prompt", "portType": "text"},
                {"id": "e2", "source": "p_b", "sourceHandle": "out_prompt", "target": "kf_b", "targetHandle": "in_prompt", "portType": "text"},
                {"id": "e3", "source": "kf_a", "sourceHandle": "out_kf", "target": "vid_a", "targetHandle": "in_kf", "portType": "image"},
                {"id": "e4", "source": "kf_b", "sourceHandle": "out_kf", "target": "vid_b", "targetHandle": "in_kf", "portType": "image"},
            ],
        }
        assert client.put(f"/api/v1/episodes/{ep2_id}/graph", json=parallel_graph).status_code == 200
        run_p = client.post(f"/api/v1/episodes/{ep2_id}/graph/run-all", json={})
        assert run_p.status_code == 200
        clip_a = run_p.json()["node_outputs"]["vid_a"]["outputs"]["out_vid"]["clips"][0]
        clip_b = run_p.json()["node_outputs"]["vid_b"]["outputs"]["out_vid"]["clips"][0]
        assert clip_a["keyframeRenderIdUsed"] != clip_b["keyframeRenderIdUsed"]
        assert "kf_a" in clip_a["keyframeR2KeyUsed"]
        assert "kf_b" in clip_b["keyframeR2KeyUsed"]
