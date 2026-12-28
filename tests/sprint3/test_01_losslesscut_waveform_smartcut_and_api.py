"""Tests Sprint 3: Waveform Peaks, SMART_CUT, Master 16:9 nền mờ & API Editor LosslessCut."""

from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.config import Settings
from apps.api.db.seed import seed_all_discovered_bundles
from apps.api.main import create_app
from apps.api.modules.editor_ffmpeg.assembler import (
    build_trimmed_segments,
    export_smart_cut,
    extract_waveform_peaks,
    probe_media,
)
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto


def test_extract_waveform_peaks_and_smart_cut_real_ffmpeg(tmp_path: Path) -> None:
    wav_path = tmp_path / "tone.wav"
    clip_path = tmp_path / "clip.mp4"

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=440:sample_rate=48000:duration=2.0",
            "-af",
            "volume=0.5",
            str(wav_path),
        ],
        check=True,
    )
    peaks = extract_waveform_peaks(wav_path, num_bins=64)
    assert len(peaks) == 64
    assert max(peaks) > 0.8
    assert all(0.0 <= p <= 1.0 for p in peaks)

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=#2d3c2e:s=360x640:r=16:d=2.2",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-g",
            "16",
            "-pix_fmt",
            "yuv420p",
            str(clip_path),
        ],
        check=True,
    )
    segs = build_trimmed_segments([clip_path], ["Cảnh kiểm thử"], tail_trim_sec=0.3)
    smart_out = tmp_path / "smart_cut.mp4"
    res = export_smart_cut(segs, smart_out)
    assert res.export_mode == "SMART_CUT"
    assert smart_out.is_file()
    assert 1.5 <= res.duration_sec <= 2.1


def test_editor_sprint3_api_waveform_streams_smartcut_master_16x9_and_media(
    tmp_path: Path,
) -> None:
    db_file = tmp_path / "sprint3.db"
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
        ep_id = seeded[0]["episode_id"]

        # Chạy toàn đồ thị 8 khối để có clip/audio thật
        run_all = client.post(f"/api/v1/episodes/{ep_id}/graph/run-all", json={})
        assert run_all.status_code == 200

        # 1. Init trả đủ keyframes, waveform_peaks, subtitle stream
        init_res = client.post(
            f"/api/v1/episodes/{ep_id}/editor/init", json={"tail_trim_sec": 0.3}
        )
        assert init_res.status_code == 200
        proj = init_res.json()
        assert len(proj["waveform_peaks_json"]) == 120
        assert any(st["type"] == "subtitle" for st in proj["streams_json"])
        assert len(proj["segments_json"]) >= 4

        # 2. Đổi thứ tự không phá hủy qua PUT /editor
        reordered = list(reversed(proj["segments_json"]))
        for idx, s in enumerate(reordered):
            s["order"] = idx
        save_res = client.put(
            f"/api/v1/episodes/{ep_id}/editor",
            json={
                "segments_json": reordered,
                "streams_json": proj["streams_json"],
                "visual_filters_json": {"apply_lut": True, "grain_strength": 5},
                "subtitle_style_json": {"safe_zone_margin_v": 85, "safe_zone_margin_r": 90, "font_size": 16},
                "cut_mode": "SMART_CUT",
            },
        )
        assert save_res.status_code == 200

        # 3. Preview lệnh SMART_CUT
        prev_sc = client.post(
            f"/api/v1/episodes/{ep_id}/editor/preview-command",
            json={"export_mode": "SMART_CUT"},
        )
        assert prev_sc.status_code == 200
        assert "libx264" in prev_sc.json()["ffmpeg_command"]

        # 4. Xuất SMART_CUT thật
        sc_exp = client.post(
            f"/api/v1/episodes/{ep_id}/editor/export",
            json={"export_mode": "SMART_CUT", "aspect_ratio": "9:16"},
        )
        assert sc_exp.status_code == 201
        assert Path(sc_exp.json()["output_video_path"]).is_file()

        # 5. Xuất MASTER_RENDER đổi tỷ lệ sang 16:9 (nền mờ thông minh)
        m_exp = client.post(
            f"/api/v1/episodes/{ep_id}/editor/export",
            json={"export_mode": "MASTER_RENDER", "aspect_ratio": "16:9"},
        )
        assert m_exp.status_code == 201
        master_path = Path(m_exp.json()["output_video_path"])
        assert master_path.is_file()
        meta = probe_media(master_path)
        assert meta.width == 1280 and meta.height == 720

        # 6. Stream media preview trực tiếp trả HTTP 200 video/mp4
        media_resp = client.get(f"/api/v1/episodes/{ep_id}/editor/media")
        assert media_resp.status_code == 200
        assert "video/mp4" in media_resp.headers.get("content-type", "")
