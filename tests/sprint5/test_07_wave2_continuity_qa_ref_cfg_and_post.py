"""Tests Đợt 2: Continuity Bible, Structured AI QA 6 trục, Ref Anchor/Edit, Wan cfg > 1.0 & hậu kỳ."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from apps.api.config import REPO_ROOT, Settings
from apps.api.db.seed import seed_all_discovered_bundles
from apps.api.main import create_app
from apps.api.modules.dag_engine.live_gpu_backend import (
    LiveStudioGPUBackend,
    extract_ref_color_lighting_descriptor,
)
from apps.api.modules.dag_engine.runners import LocalArtifactGPUBackend
from apps.api.modules.dag_engine.validator import DAGNode
from apps.api.modules.editor_ffmpeg.assembler import Segment, export_master, probe_media
from apps.api.modules.llm_director.prompt_compiler import DataDrivenPromptCompiler
from apps.api.modules.themes_packs.loader import load_seed_bundle
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto


def test_continuity_bible_detects_weak_hook_and_injects_motif() -> None:
    bundle = load_seed_bundle(REPO_ROOT / "seeds" / "pilot_dien_bien_phu_1954")
    compiler = DataDrivenPromptCompiler()
    res = compiler.compile_episode(bundle, use_llm=False)

    assert res.continuity_bible is not None
    bible = res.continuity_bible
    assert bible.lighting_and_palette_en
    assert bible.central_motif_vi
    assert bible.opening_hook_warning_vi is not None
    assert "3 giây đầu" in bible.opening_hook_warning_vi
    assert len(bible.shot_transitions) == len(bundle.episode.shots) - 1
    assert all("transition hint:" in s.compiled_video_prompt for s in res.shots[:-1])


def test_structured_ai_qa_endpoint_detects_six_axes_and_persists(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'qa.db'}",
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

        all_seeded = asyncio.run(_seed())
        # Chọn tập có Cảnh 1 mở đầu góc rộng trôi chậm để kiểm chứng phát hiện WEAK_OPENING_HOOK
        ep_id = all_seeded[0]["episode_id"]
        for cand in all_seeded:
            det = client.get(f"/api/v1/episodes/{cand['episode_id']}").json()
            shots_det = det.get("shots") or []
            if shots_det and shots_det[0].get("shot_type") == "EXTREME_WIDE":
                ep_id = cand["episode_id"]
                break

        # Chạy AI Phân Cảnh + Keyframe để có Continuity Bible và ShotRender thật
        kf_run = client.post(
            f"/api/v1/episodes/{ep_id}/graph/nodes/node_gen_kf/run", json={"force": False}
        )
        assert kf_run.status_code == 200

        # Chạy QA 6 trục
        qa_resp = client.post(f"/api/v1/episodes/{ep_id}/qa/run")
        assert qa_resp.status_code == 200
        report = qa_resp.json()
        assert 1.0 <= report["overall_score"] <= 5.0
        assert set(report["by_category_counts"].keys()) == {
            "VISUAL",
            "CULTURAL",
            "TEMPORAL",
            "MOTION",
            "AUDIO",
            "TECHNICAL",
        }
        codes = {iss["code"] for iss in report["issues"]}
        assert "VIDEO_NEGATIVE_PROMPT_INACTIVE_CFG1" in codes
        assert "LOW_RES_OR_LOW_FPS_OUTPUT" in codes
        assert "WEAK_OPENING_HOOK" in codes


@pytest.mark.asyncio
async def test_ref_color_anchor_qwen_edit_and_wan_cfg_guard(tmp_path: Path) -> None:
    warm_png = tmp_path / "warm.png"
    cool_png = tmp_path / "cool.png"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#cc5522:s=128x128:d=0.1",
            "-frames:v", "1", str(warm_png),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#113355:s=128x128:d=0.1",
            "-frames:v", "1", str(cool_png),
        ],
        check=True,
    )
    desc_warm = extract_ref_color_lighting_descriptor(warm_png)
    desc_cool = extract_ref_color_lighting_descriptor(cool_png)
    assert "warm amber" in desc_warm
    assert "cool misty" in desc_cool
    assert desc_warm != desc_cool

    queued: list[dict[str, Any]] = []
    fake_comfy = MagicMock()
    fake_comfy.upload_image.return_value = "uploaded_ref.png"
    fake_comfy.queue_prompt.side_effect = lambda p: (queued.append(p) or f"pid-{len(queued)}")
    fake_comfy.wait_for_outputs.return_value = {
        "outputs": {"11": {"images": [{"filename": "kf.png", "subfolder": "", "type": "output"}]}},
        "gpu_cost_usd": 0.002,
    }
    fake_comfy.download_output_file.return_value = warm_png.read_bytes()

    backend = LiveStudioGPUBackend(
        Settings(), work_dir=tmp_path / "out", real_media_dir=tmp_path / "none", upload_to_r2=False
    )
    backend._try_live_comfy_client = lambda: fake_comfy  # type: ignore[method-assign]

    # 1. STYLE_COLOR_ANCHOR: không đưa vào VAEEncode, chỉ bơm mô tả màu vào prompt
    anchor_node = DAGNode(id="kf_anchor", type="gen_keyframe", config={"ref_mode": "STYLE_COLOR_ANCHOR"})
    anchor_res = await backend.generate_keyframes(
        episode_id="ep_w2",
        node=anchor_node,
        shots_payload=[{"shot_index": 1, "compiled_image_prompt": "wide landscape"}],
        style_payload=None,
        ref_payload={"frames": [{"shotIndex": 1, "localPath": str(warm_png), "r2Key": "warm.png"}]},
    )
    assert anchor_res.preview["ref_mode_effective"] == "STYLE_COLOR_ANCHOR"
    assert "warm amber" in queued[0]["6"]["inputs"]["text"]
    assert "12" not in queued[0]
    assert "13" not in queued[0]

    # 2. QWEN_IMAGE_EDIT: dùng Qwen-Image-Edit-2511 (TextEncodeQwenImageEditPlus) với denoise=1.0
    edit_node = DAGNode(id="kf_edit", type="gen_keyframe", config={"ref_mode": "QWEN_IMAGE_EDIT"})
    edit_res = await backend.generate_keyframes(
        episode_id="ep_w2",
        node=edit_node,
        shots_payload=[{"shot_index": 1, "compiled_image_prompt": "same character in valley"}],
        style_payload=None,
        ref_payload={"frames": [{"shotIndex": 1, "localPath": str(cool_png), "r2Key": "cool.png"}]},
    )
    assert edit_res.preview["ref_mode_effective"] == "QWEN_IMAGE_EDIT"
    assert queued[1]["8"]["class_type"] == "TextEncodeQwenImageEditPlus"
    assert queued[1]["12"]["inputs"]["denoise"] == 1.0

    # 3. Wan 2.2 QUALITY_NEGATIVE_GUARD: steps=8, high_noise_cfg=3.5 và bypass LightX2V
    vid_node = DAGNode(
        id="vid_guard",
        type="gen_video",
        config={"sampler_preset": "QUALITY_NEGATIVE_GUARD", "frames": 49},
    )
    vid_res = await backend.generate_videos(
        episode_id="ep_w2",
        node=vid_node,
        keyframes_payload={"frames": [{"shotIndex": 1, "localPath": str(warm_png), "r2Key": "kf.png"}]},
        prompt_payload={"shots": [{"shot_index": 1, "compiled_video_prompt": "slow pan", "compiled_negative_prompt": "neon"}]},
        style_payload=None,
    )
    assert vid_res.preview["sampler_preset"] == "QUALITY_NEGATIVE_GUARD"
    assert vid_res.preview["high_noise_cfg"] == 3.5
    assert vid_res.preview["negative_prompt_active_in_video"] is True
    assert queued[2]["13"]["inputs"]["steps"] == 8
    assert queued[2]["13"]["inputs"]["cfg"] == 3.5
    assert "2" not in queued[2]
    assert "5" not in queued[2]


def test_ab_test_script_dry_run_exits_cleanly() -> None:
    script_path = REPO_ROOT / "scripts" / "ab_test_ref_and_wan_cfg.py"
    proc = subprocess.run(
        [sys.executable, str(script_path), "--dry-run"],
        check=True,
        capture_output=True,
        text=True,
    )
    parsed = json.loads(proc.stdout)
    assert parsed["dry_run"] is True
    assert parsed["variant_count"] == 9
    assert any(v["has_reference_latent"] for v in parsed["variants"])
    assert any(v["variant"] == "QUALITY_NEGATIVE_GUARD_steps8_cfg3.5" and not v["has_lightx2v"] for v in parsed["variants"])


def test_export_master_jcut_ambient_upscale_1080p_and_32fps(tmp_path: Path) -> None:
    src_mp4 = tmp_path / "src.mp4"
    vo_wav = tmp_path / "vo.wav"
    sfx_wav = tmp_path / "sfx.wav"
    amb_wav = tmp_path / "amb.wav"
    out_mp4 = tmp_path / "master_1080p_32fps.mp4"

    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#334433:s=320x568:r=16:d=2.0",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src_mp4),
        ],
        check=True,
    )
    for path, freq, dur in ((vo_wav, 280, 2.0), (sfx_wav, 140, 2.5), (amb_wav, 95, 1.5)):
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration={dur}",
                str(path),
            ],
            check=True,
        )

    res = export_master(
        [Segment(id="s1", label="Cảnh 1", source_path=str(src_mp4), start=0.0, end=2.0, keep=True, order=0)],
        out_mp4,
        vo_audio_path=vo_wav,
        sfx_audio_path=sfx_wav,
        ambient_audio_path=amb_wav,
        j_cut_sec=0.35,
        dip_to_black_sec=0.25,
        upscale_mode="LANCZOS_1080P",
        target_fps=32,
        interpolation_mode="BLEND",
        aspect_ratio="9:16",
        grain_strength=4,
    )
    assert out_mp4.is_file()
    info = probe_media(out_mp4)
    assert info.width == 1080
    assert info.height == 1920
    assert "minterpolate=fps=32" in res.ffmpeg_command_used
    assert "atrim=start=0.350" in res.ffmpeg_command_used
    assert res.measured_lufs is not None
    assert -18.0 <= res.measured_lufs <= -10.0

    # Xác nhận fps đầu ra đạt 32fps qua ffprobe
    fps_proc = subprocess.run(
        [
            "ffprobe", "-v", "error", "-select_streams", "v:0",
            "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0", str(out_mp4),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    num, den = fps_proc.stdout.strip().split("/")
    assert float(num) / float(den) >= 31.0
