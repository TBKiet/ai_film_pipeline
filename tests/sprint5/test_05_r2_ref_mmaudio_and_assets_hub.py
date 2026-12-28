"""Tests cho R2 ref download, MMAudio theo từng clip & API Kho Tài Nguyên (/assets)."""

from __future__ import annotations

import asyncio
import base64
import subprocess
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from apps.api.config import Settings
from apps.api.db.seed import seed_all_discovered_bundles
from apps.api.main import create_app
from apps.api.modules.dag_engine.live_gpu_backend import LiveStudioGPUBackend
from apps.api.modules.dag_engine.validator import DAGNode
from apps.api.modules.editor_ffmpeg.assembler import probe_media
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto
from apps.api.routers.themes_packs import PROTECTED_R2_PLACEHOLDER


@pytest.mark.asyncio
async def test_live_backend_downloads_r2_ref_and_runs_per_clip_mmaudio(tmp_path: Path) -> None:
    ref_src = tmp_path / "r2_ref.png"
    clip1 = tmp_path / "c1.mp4"
    clip2 = tmp_path / "c2.mp4"
    vo_wav = tmp_path / "vo.wav"
    sfx1_wav = tmp_path / "s1.wav"
    sfx2_wav = tmp_path / "s2.wav"

    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=#334422:s=240x426:d=0.1",
            "-frames:v", "1", str(ref_src),
        ],
        check=True,
    )
    for out_p, dur in ((clip1, 2.0), (clip2, 3.0)):
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", f"color=c=#223344:s=240x426:r=16:d={dur}",
                "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(out_p),
            ],
            check=True,
        )
    for out_a, freq, dur in ((vo_wav, 300, 1.0), (sfx1_wav, 220, 2.0), (sfx2_wav, 330, 3.0)):
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", f"sine=frequency={freq}:sample_rate=48000:duration={dur}",
                str(out_a),
            ],
            check=True,
        )

    fake_r2 = MagicMock()

    def _download(bucket: str, key: str, local_dest: Path) -> Path:
        local_dest.parent.mkdir(parents=True, exist_ok=True)
        local_dest.write_bytes(ref_src.read_bytes())
        return local_dest

    fake_r2.download_file.side_effect = _download

    queued: list[dict[str, Any]] = []
    fake_comfy = MagicMock()
    fake_comfy.upload_image.return_value = "uploaded_r2_ref.png"
    fake_comfy.upload_video.side_effect = ["remote_c1.mp4", "remote_c2.mp4"]
    fake_comfy.queue_prompt.side_effect = lambda p: (queued.append(p) or f"pid-{len(queued)}")
    fake_comfy.wait_for_outputs.side_effect = [
        {"outputs": {"11": {"images": [{"filename": "kf.png", "subfolder": "", "type": "output"}]}}, "gpu_cost_usd": 0.002},
        {"outputs": {"3": {"audio": [{"filename": "vo.wav", "subfolder": "", "type": "output"}]}}, "gpu_cost_usd": 0.002},
        {"outputs": {"4": {"audio": [{"filename": "s1.wav", "subfolder": "", "type": "output"}]}}, "gpu_cost_usd": 0.002},
        {"outputs": {"4": {"audio": [{"filename": "s2.wav", "subfolder": "", "type": "output"}]}}, "gpu_cost_usd": 0.002},
    ]
    fake_comfy.download_output_file.side_effect = [
        ref_src.read_bytes(),
        vo_wav.read_bytes(),
        sfx1_wav.read_bytes(),
        sfx2_wav.read_bytes(),
    ]

    backend = LiveStudioGPUBackend(
        Settings(), work_dir=tmp_path / "out", real_media_dir=tmp_path / "none", upload_to_r2=False
    )
    backend._r2 = fake_r2  # type: ignore[assignment]
    backend._try_live_comfy_client = lambda: fake_comfy  # type: ignore[method-assign]

    # 1. Ref nằm trên R2 (không có localPath) -> tự download rồi upload lên ComfyUI
    kf_node = DAGNode(id="kf1", type="gen_keyframe", config={"steps": 20})
    kf_out = await backend.generate_keyframes(
        episode_id="ep_r2",
        node=kf_node,
        shots_payload=[{"shot_index": 1, "compiled_image_prompt": "dawn valley"}],
        style_payload=None,
        ref_payload={"frames": [{"shotIndex": 1, "r2Key": "refs/boi_canh_01.png"}]},
    )
    assert kf_out.preview["backend_mode"] == "LIVE_VAST_A100"
    fake_r2.download_file.assert_called_once()
    fake_comfy.upload_image.assert_called_once()
    assert queued[0]["12"]["inputs"]["image"] == "uploaded_r2_ref.png"
    assert queued[0]["9"]["inputs"]["latent_image"] == ["13", 0]

    # 2. MMAudio live (chế độ thử nghiệm phi thương mại) chạy cho TỪNG clip (2.0s + 3.0s) rồi ghép thành sfx_48k.wav ~5.0s
    aud_node = DAGNode(
        id="aud1",
        type="gen_audio",
        config={"voice_id": "", "sfx_mode": "MMAUDIO_NONCOMMERCIAL"},
    )
    aud_out = await backend.generate_audio(
        episode_id="ep_r2",
        node=aud_node,
        text_payload={"narrationLines": ["Dòng 1", "Dòng 2"]},
        video_payload={
            "totalSec": 5.0,
            "clips": [
                {"shotIndex": 1, "localPath": str(clip1), "durationSec": 2.0},
                {"shotIndex": 2, "localPath": str(clip2), "durationSec": 3.0},
            ],
        },
        style_payload={"voiceProfile": "Giọng B"},
    )
    assert aud_out.preview["backend_mode"] == "LIVE_VAST_A100"
    assert fake_comfy.upload_video.call_count == 2
    assert queued[2]["3"]["inputs"]["duration"] == 2.0
    assert queued[3]["3"]["inputs"]["duration"] == 3.0
    sfx_path = Path(aud_out.outputs["out_aud"]["sfxLocalPath"])
    assert sfx_path.is_file()
    assert 4.8 <= probe_media(sfx_path).duration_sec <= 5.2


def test_episode_assets_hub_upload_list_serve_delete_and_ip_redaction(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'assets.db'}",
        vault_aes256_master_key=VaultCrypto.generate_master_key(),
    )
    app = create_app(settings=settings, auto_create_schema=True, work_dir=tmp_path / "rt")

    with TestClient(app) as client:
        async def _seed():
            async with app.state.session_factory() as s:
                return await seed_all_discovered_bundles(s)

        seeded = asyncio.run(_seed())[0]
        ep_id = seeded["episode_id"]
        pack_id = seeded["style_pack_id"]
        ver_id = seeded["style_pack_version_id"]

        # Thêm tài sản IP bí mật vào Style Pack -> /assets KHÔNG được lộ raw r2_key
        raw_secret = "loras/secret/my_top_secret.safetensors.enc"
        assert (
            client.post(
                f"/api/v1/style-packs/{pack_id}/versions/{ver_id}/assets",
                json={
                    "asset_type": "IMAGE_LORA",
                    "name_vi": "LoRA Bí mật",
                    "r2_key": raw_secret,
                    "is_secret_ip": True,
                    "content_base64": base64.b64encode(b"secret-bytes").decode("ascii"),
                },
            ).status_code
            == 201
        )

        # Upload ảnh Ref và tự gắn vào khối ref_image
        up_resp = client.post(
            f"/api/v1/episodes/{ep_id}/assets/upload",
            json={
                "category": "ref",
                "filename": "boi_canh_mau.png",
                "content_base64": base64.b64encode(b"\x89PNG\r\n\x1a\nfakepng").decode("ascii"),
                "attach_to_ref_node": True,
            },
        )
        assert up_resp.status_code == 201
        assert up_resp.json()["attached_ref_node_id"] == "node_ref"

        # Upload kịch bản phụ
        assert (
            client.post(
                f"/api/v1/episodes/{ep_id}/assets/upload",
                json={
                    "category": "script",
                    "filename": "ghi_chu_dao_dien.txt",
                    "content_base64": base64.b64encode("Cảnh mở đầu chậm.".encode("utf-8")).decode("ascii"),
                },
            ).status_code
            == 201
        )

        # Liệt kê Kho Tài Nguyên
        listing = client.get(f"/api/v1/episodes/{ep_id}/assets")
        assert listing.status_code == 200
        body = listing.json()
        assert raw_secret not in str(body)
        assert body["counts"]["ref"] >= 1
        assert body["counts"]["script"] >= 2
        assert body["counts"]["style_pack"] >= 1
        secret_item = next(i for i in body["items"] if i["is_secret_ip"])
        assert secret_item["r2_key"] == PROTECTED_R2_PLACEHOLDER

        # Phục vụ file upload & xóa file upload
        serve = client.get(f"/api/v1/episodes/{ep_id}/assets/files/ref/boi_canh_mau.png")
        assert serve.status_code == 200
        assert serve.content.startswith(b"\x89PNG")

        delete_resp = client.delete(
            f"/api/v1/episodes/{ep_id}/assets/files/ref/boi_canh_mau.png"
        )
        assert delete_resp.status_code == 200
        assert delete_resp.json()["deleted"] is True
        assert (
            client.get(f"/api/v1/episodes/{ep_id}/assets/files/ref/boi_canh_mau.png").status_code
            == 404
        )

        # Kiểm chứng PATCH /episodes/{id} đồng bộ ngược vào node_script trên Bảng Luồng
        patch_resp = client.patch(
            f"/api/v1/episodes/{ep_id}",
            json={
                "title_vi": "Tiêu đề đã cập nhật",
                "raw_script_vi": "Kịch bản mới đồng bộ thẳng từ Tab 1 Kịch Bản.",
            },
        )
        assert patch_resp.status_code == 200
        assert patch_resp.json()["title_vi"] == "Tiêu đề đã cập nhật"
        det = client.get(f"/api/v1/episodes/{ep_id}").json()
        script_node = next(
            n for n in det["dag_graph_json"]["nodes"] if n["type"] == "script"
        )
        assert script_node["config"]["title_vi"] == "Tiêu đề đã cập nhật"
        assert (
            script_node["config"]["raw_script_vi"]
            == "Kịch bản mới đồng bộ thẳng từ Tab 1 Kịch Bản."
        )
