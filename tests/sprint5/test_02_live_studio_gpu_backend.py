"""Tests kiểm chứng LiveStudioGPUBackend: tự dùng media thật khi có & fallback an toàn khi chưa có."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from apps.api.config import Settings
from apps.api.modules.dag_engine.live_gpu_backend import LiveStudioGPUBackend
from apps.api.modules.dag_engine.validator import DAGNode


@pytest.mark.asyncio
async def test_live_studio_backend_uses_real_media_and_falls_back_cleanly(tmp_path: Path) -> None:
    real_dir = tmp_path / "real_media"
    (real_dir / "keyframes_baseline").mkdir(parents=True)
    (real_dir / "videos_raw").mkdir(parents=True)
    (real_dir / "audio").mkdir(parents=True)

    kf_src = real_dir / "keyframes_baseline" / "shot_01.png"
    vid_src = real_dir / "videos_raw" / "shot_01.mp4"
    vo_src = real_dir / "audio" / "vo_01.wav"
    sfx_src = real_dir / "audio" / "sfx_01.flac"

    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#334433:s=240x426:d=0.1",
            "-frames:v", "1", str(kf_src),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#334433:s=240x426:r=16:d=1.2",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(vid_src),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=1.2",
            str(vo_src),
        ],
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "anoisesrc=color=pink:sample_rate=48000:duration=1.2:amplitude=0.05",
            str(sfx_src),
        ],
        check=True,
    )

    backend = LiveStudioGPUBackend(
        Settings(),
        work_dir=tmp_path / "out",
        real_media_dir=real_dir,
        comfy_port=59999,  # Không có ComfyUI A100 đang bật -> chạy REAL_STUDIO_HYBRID
        upload_to_r2=False,
    )

    kf_node = DAGNode(id="node_gen_kf", type="gen_keyframe")
    kf_out = await backend.generate_keyframes(
        episode_id="ep_live_test",
        node=kf_node,
        shots_payload=[{"shot_index": 1}],
        style_payload=None,
        ref_payload=None,
    )
    assert kf_out.preview["backend_mode"] == "REAL_STUDIO_HYBRID"
    assert Path(kf_out.outputs["out_kf"]["frames"][0]["localPath"]).is_file()

    vid_node = DAGNode(id="node_gen_vid", type="gen_video")
    vid_out = await backend.generate_videos(
        episode_id="ep_live_test",
        node=vid_node,
        keyframes_payload=kf_out.outputs["out_kf"],
        prompt_payload=None,
        style_payload=None,
    )
    assert vid_out.preview["backend_mode"] == "REAL_STUDIO_HYBRID"
    assert vid_out.outputs["out_vid"]["clipCount"] == 1

    aud_node = DAGNode(id="node_gen_aud", type="gen_audio")
    aud_out = await backend.generate_audio(
        episode_id="ep_live_test",
        node=aud_node,
        text_payload={"narrationLines": ["Câu kiểm thử"]},
        video_payload=vid_out.outputs["out_vid"],
    )
    assert aud_out.preview["backend_mode"] == "REAL_STUDIO_HYBRID"
    assert Path(aud_out.outputs["out_aud"]["voiceLocalPath"]).is_file()
    assert Path(aud_out.outputs["out_aud"]["sfxLocalPath"]).is_file()

    # Fallback an toàn khi thư mục media rỗng
    empty_backend = LiveStudioGPUBackend(
        Settings(),
        work_dir=tmp_path / "out_empty",
        real_media_dir=tmp_path / "does_not_exist",
        comfy_port=59999,
        upload_to_r2=False,
    )
    fb_kf = await empty_backend.generate_keyframes(
        episode_id="ep_fb",
        node=kf_node,
        shots_payload=[{"shot_index": 1}],
        style_payload=None,
        ref_payload=None,
    )
    assert fb_kf.outputs["out_kf"]["count"] == 1
