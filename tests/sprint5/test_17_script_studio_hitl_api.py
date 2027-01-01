"""Tests API Phòng Biên Kịch AI Human-in-the-Loop (G0/G1/G2) và tạo kịch bản độc lập không cần Style Pack."""

from __future__ import annotations

import asyncio
import json
import wave
from pathlib import Path

from fastapi.testclient import TestClient

from apps.api.config import Settings
from apps.api.db.seed import seed_all_discovered_bundles
from apps.api.main import create_app
from apps.api.modules.llm_director.adapter import LLMProviderAdapter, LLMResponse
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto


class _StubScriptLLM(LLMProviderAdapter):
    """Stub LLM tất định cho S1 (3 concepts), S2 (beats), S3 (screenplay)."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    def generate_text(
        self, prompt: str, *, system_prompt: str = "", json_mode: bool = False
    ) -> LLMResponse:
        self.calls.append(prompt[:80])
        if "Viết đúng 3 concept" in prompt:
            payload = {
                "concepts": [
                    {
                        "id": f"c_{i}",
                        "logline": f"Phương án {i}: Quán nhỏ lúc rạng sáng và cuộc gặp bất ngờ.",
                        "message": "Sự tử tế nhỏ làm ấm lòng người.",
                        "conflict": "Nhân vật muốn rời đi nhưng một chi tiết nhỏ giữ lại.",
                        "characters": [
                            {
                                "id": "char_1",
                                "name": "Minh",
                                "appearance": "Nam 28 tuổi, dáng gầy",
                                "costume": "Áo khoác vải sẫm",
                                "voice": "Giọng nghiêm túc, hơi cứng nhắc.",
                                "appearance_en": "28yo Vietnamese man",
                                "costume_en": "dark cotton jacket",
                            }
                        ],
                        "locations": [
                            {
                                "id": "loc_1",
                                "description": "Góc phố vắng lúc trời tờ mờ sáng",
                                "lighting": "Ánh đèn vàng ấm pha sương sớm",
                                "lighting_en": "warm streetlamp light in early morning mist",
                            }
                        ],
                        "fact_ids": [],
                    }
                    for i in (1, 2, 3)
                ]
            }
            return LLMResponse(text=json.dumps(payload, ensure_ascii=False), model="stub")

        if "Chia concept thành 3–4 beat" in prompt:
            payload = {
                "beats": [
                    {"id": "b1", "role": "hook", "summary": "Mở cảnh phố sớm", "target_sec": 6.0},
                    {"id": "b2", "role": "tension", "summary": "Nhân vật chần chừ", "target_sec": 7.0},
                    {"id": "b3", "role": "payoff", "summary": "Nụ cười nhẹ cuối cảnh", "target_sec": 7.0},
                ]
            }
            return LLMResponse(text=json.dumps(payload, ensure_ascii=False), model="stub")

        req_json = json.loads(prompt)
        payload = {
            "episode_id": req_json.get("episode_id", "ep_stub"),
            "scenes": [
                {
                    "id": "sc_1",
                    "beat_id": "b1",
                    "location_id": "loc_1",
                    "character_ids": ["char_1"],
                    "entry_state": "Minh đứng dưới ánh đèn đường",
                    "action": "Minh bước chậm về phía góc quán nhỏ",
                    "emotion_visual": "Ánh mắt trầm lắng",
                    "exit_state": "Minh dừng trước cửa quán",
                    "transition_to_next": "CONTINUOUS",
                    "lines": [
                        {
                            "speaker": "char_1",
                            "text": "Sáng nay trời lạnh thật.",
                            "delivery": "nhẹ nhàng",
                            "is_on_screen": True,
                            "dialogue_type": "on_screen",
                            "lip_sync_required": False,
                        }
                    ],
                },
                {
                    "id": "sc_2",
                    "beat_id": "b2",
                    "location_id": "loc_1",
                    "character_ids": ["char_1"],
                    "entry_state": "Minh nhìn vào chiếc bàn trống",
                    "action": "Minh đặt chiếc ly giấy ấm lên bàn",
                    "emotion_visual": "Chút ngập ngừng rồi dịu lại",
                    "exit_state": "Minh khẽ gật đầu",
                    "transition_to_next": "MATCH_CUT",
                    "lines": [],
                },
                {
                    "id": "sc_3",
                    "beat_id": "b3",
                    "location_id": "loc_1",
                    "character_ids": ["char_1"],
                    "entry_state": "Hơi ấm bốc lên từ chiếc ly",
                    "action": "Minh mỉm cười nhìn ra con phố bắt đầu sáng",
                    "emotion_visual": "Bình yên",
                    "exit_state": "Ánh nắng sớm phủ nhẹ lên vai áo",
                    "transition_to_next": None,
                    "lines": [
                        {
                            "speaker": "char_1",
                            "text": "Cảm ơn vì đã ở đây.",
                            "delivery": "ấm áp",
                            "is_on_screen": True,
                            "dialogue_type": "on_screen",
                            "lip_sync_required": False,
                        }
                    ],
                },
            ]
        }
        return LLMResponse(text=json.dumps(payload, ensure_ascii=False), model="stub")

    def analyze_media(self, media_path: Path, prompt: str, *, system_prompt: str = "") -> LLMResponse:
        return LLMResponse(text="{}", model="stub")


def _fake_tts(text: str, voice: str, out_path: Path) -> bool:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        wf.writeframes(b"\x00\x00" * 16000)  # 1.0s WAV
    return True


def test_script_studio_hitl_full_flow_with_and_without_style_pack(tmp_path: Path) -> None:
    settings = Settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'script_studio.db'}",
        vault_aes256_master_key=VaultCrypto.generate_master_key(),
        script_episodes_dir=str(tmp_path / "script_episodes"),
    )
    app = create_app(
        settings=settings,
        auto_create_schema=True,
        llm_adapter=_StubScriptLLM(),
        work_dir=tmp_path / "dag_runtime",
    )
    app.state.script_tts_synthesizer = _fake_tts

    with TestClient(app) as client:
        # 0. Danh sách giọng đọc preset + preview MP3 (URL tương đối dưới /api/v1 không lặp prefix)
        voices_res = client.get("/api/v1/script-studio/voices")
        assert voices_res.status_code == 200
        voices = voices_res.json()
        assert len(voices) > 0
        assert voices[0]["preview_url"].startswith("/script-studio/voices/audio/")
        audio_res = client.get(f"/api/v1{voices[0]['preview_url']}")
        assert audio_res.status_code == 200
        assert len(audio_res.content) > 1000

        # 1. Tạo kịch bản hoàn toàn mới (không cần Theme / Style Pack) + auto_run -> dừng ở G1
        res = client.post(
            "/api/v1/script-studio/sessions",
            json={
                "topic": "Góc phố rạng sáng và ly trà ấm",
                "target_duration_sec": 20,
                "needs_facts": False,
                "auto_run": True,
            },
        )
        assert res.status_code == 201
        st = res.json()
        sid = st["session_id"]
        assert st["stage_status"] == "NEEDS_G1"
        assert len(st["concepts"]) == 3
        # LLM trả chuỗi mô tả tự do phải được tự chuẩn hóa về preset voice hợp lệ
        valid_ids = {v["voice_id"] for v in voices}
        assert st["concepts"][0]["characters"][0]["voice"] in valid_ids

        # 2. Góp ý Revise ở G1 -> lưu lịch sử và AI sinh lại 3 concept
        rev_g1 = client.post(
            f"/api/v1/script-studio/sessions/{sid}/decide",
            json={
                "gate": "G1",
                "action": "revise",
                "reviewer": "Đạo diễn",
                "note": "Tăng nhịp cảm xúc hơn",
                "auto_run": True,
            },
        )
        assert rev_g1.status_code == 200
        assert rev_g1.json()["history_count"] >= 1

        # 3. Chọn concept #1, sửa nhanh tên & giọng nhân vật trực tiếp rồi Approve G1 -> dừng ở G2
        picked = rev_g1.json()["concepts"][0]
        picked["characters"][0]["voice"] = "Ngọc Huyền"
        save_c = client.put(
            f"/api/v1/script-studio/sessions/{sid}/concept",
            json={"concept": picked},
        )
        assert save_c.status_code == 200

        app_g1 = client.post(
            f"/api/v1/script-studio/sessions/{sid}/decide",
            json={"gate": "G1", "action": "approve", "auto_run": True},
        )
        assert app_g1.status_code == 200
        st_g2 = app_g1.json()
        assert st_g2["stage_status"] == "NEEDS_G2"
        assert st_g2["screenplay"] is not None
        assert st_g2["timing"]["measured"] is True

        # 4. Sửa tay câu thoại & bật lip_sync_required ở G2 rồi Approve G2
        sp = st_g2["screenplay"]
        sp["scenes"][0]["lines"][0]["text"] = "Trời sớm se lạnh quá."
        sp["scenes"][0]["lines"][0]["lip_sync_required"] = True
        save_sp = client.put(
            f"/api/v1/script-studio/sessions/{sid}/screenplay",
            json={"screenplay": sp},
        )
        assert save_sp.status_code == 200

        app_g2 = client.post(
            f"/api/v1/script-studio/sessions/{sid}/decide",
            json={"gate": "G2", "action": "approve", "auto_run": False},
        )
        assert app_g2.status_code == 200
        assert app_g2.json()["stage_status"] == "APPROVED_G2"

        # 5. Đẩy sang Bảng Luồng KHÔNG dùng Style Pack -> tự gắn gói trung tính + nâng lên lipsync_12
        prom_free = client.post(
            f"/api/v1/script-studio/sessions/{sid}/promote",
            json={
                "title_vi": "Góc Phố Sáng (Tự Do)",
                "style_pack_version_id": None,
                "aspect_ratio": "9:16",
                "graph_template": "cinematic_11",
            },
        )
        assert prom_free.status_code == 201
        pf = prom_free.json()
        assert pf["used_neutral_style_pack"] is True
        assert pf["graph_template"] == "lipsync_12"
        assert pf["shot_count"] == 3

        ep_detail = client.get(f"/api/v1/episodes/{pf['episode_id']}").json()
        assert len(ep_detail["shots"]) == 3
        assert len(ep_detail["dag_graph_json"]["nodes"]) == 12

        # 6. Đẩy sang Bảng Luồng CÓ dùng Style Pack có sẵn
        async def _seed() -> list[dict]:
            async with app.state.session_factory() as session:
                return await seed_all_discovered_bundles(session)

        asyncio.run(_seed())
        packs = client.get("/api/v1/style-packs").json()
        real_pack = next(p for p in packs if p["slug"] != "tu-do-mac-dinh")
        real_ver_id = real_pack["versions"][0]["id"]

        prom_styled = client.post(
            f"/api/v1/script-studio/sessions/{sid}/promote",
            json={
                "title_vi": "Góc Phố Sáng (Có Style Pack)",
                "style_pack_version_id": real_ver_id,
                "aspect_ratio": "9:16",
                "graph_template": "fast_8",
            },
        )
        assert prom_styled.status_code == 201
        ps = prom_styled.json()
        assert ps["used_neutral_style_pack"] is False
        assert ps["style_pack_version_id"] == real_ver_id
        assert ps["graph_template"] == "fast_8"

        # 7. Xóa phiên kịch bản nháp / chờ duyệt
        del_res = client.delete(f"/api/v1/script-studio/sessions/{sid}")
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True
        assert client.get(f"/api/v1/script-studio/sessions/{sid}").status_code == 404
