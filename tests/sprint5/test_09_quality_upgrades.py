"""Tests nâng cấp chất lượng v2: QA chặn thiếu keyframe, underconverged steps, Wan presets & RIFE/ESRGAN."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from apps.api.config import Settings
from apps.api.modules.dag_engine.live_gpu_backend import LiveStudioGPUBackend
from apps.api.modules.dag_engine.validator import DAGNode
from apps.api.modules.editor_ffmpeg.assembler import (
    Segment,
    export_master,
    interpolate_video_rife,
    probe_media,
    upscale_video_realesrgan,
)
from apps.api.modules.llm_director.structured_qa import evaluate_episode_structured_qa


def test_qa_blocks_pass_when_keyframe_missing_and_flags_underconverged_steps() -> None:
    report = evaluate_episode_structured_qa(
        episode_id="ep_qa_v2",
        shots=[
            {
                "shot_index": 1,
                "narration_line_vi": "Đêm mưa trường thi lặng lẽ.",
                "compiled_image_prompt": "wide night courtyard",
                "compiled_video_prompt": "slow push in",
                "compiled_negative_prompt": "neon, modern building",
                "selected_keyframe_render_id": None,
            }
        ],
        dag_graph={
            "nodes": [
                {
                    "id": "node_gen_vid",
                    "type": "gen_video",
                    "label_vi": "Tạo Video",
                    "config": {
                        "sampler_preset": "QUALITY_NEGATIVE_GUARD",
                        "steps": 8,
                        "lightx2v_strength": 0.0,
                        "high_noise_cfg": 3.5,
                        "width": 720,
                        "fps": 16,
                    },
                }
            ]
        },
        dag_node_outputs={},
    )
    assert report.pass_recommended is False
    assert "MISSING_KEYFRAME_RENDER" in report.blocking_issues
    by_code = {i.code: i for i in report.issues}
    assert by_code["MISSING_KEYFRAME_RENDER"].severity == "CRITICAL"
    assert by_code["UNDERCONVERGED_VIDEO_STEPS"].severity == "HIGH"


def test_qa_blocks_when_no_shots_exist() -> None:
    report = evaluate_episode_structured_qa(
        episode_id="ep_empty",
        shots=[],
        dag_graph={"nodes": []},
        dag_node_outputs={},
    )
    assert report.pass_recommended is False
    assert "MISSING_KEYFRAME_RENDER" in report.blocking_issues


@pytest.mark.asyncio
async def test_character_lock_generates_master_ref_and_attaches_to_all_4_shots(tmp_path: Path) -> None:
    fake_png = tmp_path / "char.png"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#334455:s=128x128:d=0.1",
            "-frames:v", "1", str(fake_png),
        ],
        check=True,
    )
    png_bytes = fake_png.read_bytes()
    queued: list[dict[str, Any]] = []
    fake_comfy = MagicMock()
    fake_comfy.upload_image.return_value = "uploaded_master_char.png"
    fake_comfy.queue_prompt.side_effect = lambda p: (queued.append(p) or f"pid-{len(queued)}")
    fake_comfy.wait_for_outputs.return_value = {
        "outputs": {"14": {"images": [{"filename": "out.png", "subfolder": "", "type": "output"}]}},
        "gpu_cost_usd": 0.01,
    }
    fake_comfy.download_output_file.return_value = png_bytes

    backend = LiveStudioGPUBackend(
        Settings(), work_dir=tmp_path / "out", real_media_dir=tmp_path / "none", upload_to_r2=False
    )
    backend._try_live_comfy_client = lambda: fake_comfy  # type: ignore[method-assign]

    node = DAGNode(
        id="kf_char_lock",
        type="gen_keyframe",
        config={
            "ref_mode": "CHARACTER_LOCK",
            "width": 928,
            "height": 1664,
            "steps": 24,
            "character_ref_prompt": "master character studio portrait",
        },
    )
    shots = [{"shot_index": i, "compiled_image_prompt": f"scene {i}", "compiled_negative_prompt": "blur"} for i in range(1, 5)]
    res = await backend.generate_keyframes(
        episode_id="ep_char",
        node=node,
        shots_payload=shots,
        style_payload=None,
        ref_payload=None,
    )
    # 1 master portrait + 4 edit keyframes = 5 ComfyUI runs, uploaded ONCE
    assert len(queued) == 5
    assert fake_comfy.upload_image.call_count == 1
    assert queued[0]["1"]["inputs"]["unet_name"] == "qwen_image_fp8_e4m3fn.safetensors"
    for idx in range(1, 5):
        assert queued[idx]["1"]["inputs"]["unet_name"] == "qwen_image_edit_2511_fp8mixed.safetensors"
        assert queued[idx]["6"]["inputs"]["image"] == "uploaded_master_char.png"
    assert len(res.outputs["out_kf"]["frames"]) == 4


@pytest.mark.asyncio
async def test_wan_lightx2v_6step_and_quality_25step_presets(tmp_path: Path) -> None:
    kf_png = tmp_path / "kf.png"
    sample_mp4 = tmp_path / "sample.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#334455:s=128x128:d=0.1",
            "-frames:v", "1", str(kf_png),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#334455:s=128x128:r=16:d=0.5",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(sample_mp4),
        ],
        check=True,
    )
    queued: list[dict[str, Any]] = []
    fake_comfy = MagicMock()
    fake_comfy.upload_image.return_value = "uploaded_kf.png"
    fake_comfy.queue_prompt.side_effect = lambda p: (queued.append(p) or f"pid-{len(queued)}")
    fake_comfy.wait_for_outputs.return_value = {
        "outputs": {"17": {"videos": [{"filename": "out.mp4", "subfolder": "", "type": "output"}]}},
        "gpu_cost_usd": 0.02,
    }
    fake_comfy.download_output_file.return_value = sample_mp4.read_bytes()

    backend = LiveStudioGPUBackend(
        Settings(), work_dir=tmp_path / "out", real_media_dir=tmp_path / "none", upload_to_r2=False
    )
    backend._try_live_comfy_client = lambda: fake_comfy  # type: ignore[method-assign]

    n6 = DAGNode(id="v6", type="gen_video", config={"sampler_preset": "LIGHTX2V_6STEP", "width": 720, "height": 1280, "frames": 49})
    await backend.generate_videos(
        episode_id="ep_p",
        node=n6,
        keyframes_payload={"frames": [{"shotIndex": 1, "localPath": str(kf_png), "r2Key": "kf.png"}]},
        prompt_payload={"shots": [{"shot_index": 1, "compiled_video_prompt": "brush dips ink", "compiled_negative_prompt": "blur"}]},
        style_payload=None,
    )
    assert queued[0]["13"]["inputs"]["steps"] == 6
    assert queued[0]["13"]["inputs"]["end_at_step"] == 3
    assert queued[0]["13"]["inputs"]["cfg"] == 1.0
    assert "2" in queued[0] and queued[0]["2"]["inputs"]["strength_model"] == 1.0

    n25 = DAGNode(id="v25", type="gen_video", config={"sampler_preset": "QUALITY_25STEP", "width": 720, "height": 1280, "frames": 49})
    await backend.generate_videos(
        episode_id="ep_p",
        node=n25,
        keyframes_payload={"frames": [{"shotIndex": 1, "localPath": str(kf_png), "r2Key": "kf.png"}]},
        prompt_payload={"shots": [{"shot_index": 1, "compiled_video_prompt": "brush dips ink", "compiled_negative_prompt": "blur"}]},
        style_payload=None,
    )
    assert queued[1]["13"]["inputs"]["steps"] == 25
    assert queued[1]["13"]["inputs"]["end_at_step"] == 12
    assert queued[1]["13"]["inputs"]["cfg"] == 3.5
    assert queued[1]["14"]["inputs"]["cfg"] == 3.5
    assert "2" not in queued[1] and "5" not in queued[1]


def test_rife_esrgan_helpers_and_export_master_fallback(tmp_path: Path) -> None:
    src_mp4 = tmp_path / "src.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#223344:s=256x448:r=16:d=0.6",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(src_mp4),
        ],
        check=True,
    )
    rife_out, rife_mode = interpolate_video_rife(src_mp4, tmp_path / "rife.mp4", target_fps=32, rife_bin="")
    assert rife_out.is_file()
    assert rife_mode in ("RIFE_NCNN", "FFMPEG_MCI_FALLBACK")

    esr_out, esr_mode = upscale_video_realesrgan(
        rife_out, tmp_path / "esr.mp4", target_size=(540, 960), realesrgan_bin=""
    )
    assert esr_out.is_file()
    assert esr_mode in ("REAL_ESRGAN_NCNN", "FFMPEG_LANCZOS_FALLBACK")
    assert probe_media(esr_out).width == 540

    master_out = tmp_path / "master.mp4"
    res = export_master(
        [Segment(id="s1", label="Cảnh 1", source_path=str(src_mp4), start=0.0, end=0.6, keep=True, order=0)],
        master_out,
        upscale_mode="REAL_ESRGAN_1080P",
        target_fps=32,
        interpolation_mode="RIFE",
        aspect_ratio="9:16",
        grain_strength=2,
        subtitle_font_size=19,
    )
    assert master_out.is_file()
    assert "mi_mode=mci" in res.ffmpeg_command_used
    assert "mi_mode=blend" not in res.ffmpeg_command_used
    assert probe_media(master_out).width == 1080
