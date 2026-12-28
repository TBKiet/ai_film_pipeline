"""Tests OpenAIRESTAdapter (JSON mode, fallback model, Vision PNG & FFmpeg Video MP4 QA)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import httpx
from pydantic import SecretStr

from apps.api.config import Settings
from apps.api.modules.llm_director.adapter import (
    GeminiRESTAdapter,
    OpenAIRESTAdapter,
    create_llm_adapter,
)


def test_openai_secret_redaction_and_factory_switching() -> None:
    s_openai = Settings(
        llm_provider="openai",
        openai_api_key=SecretStr("sk-proj-TestFakeOpenAISecret12345"),
    )
    assert s_openai.has_active_llm is True
    assert "sk-proj-TestFakeOpenAISecret12345" not in s_openai.redact_secrets(
        "err=sk-proj-TestFakeOpenAISecret12345"
    )
    assert isinstance(create_llm_adapter(s_openai), OpenAIRESTAdapter)

    s_gemini = Settings(
        llm_provider="gemini",
        gemini_api_key=SecretStr("AIzaTestFakeGeminiSecret99999"),
    )
    assert s_gemini.has_active_llm is True
    assert isinstance(create_llm_adapter(s_gemini), GeminiRESTAdapter)


def test_openai_json_mode_injects_json_word_and_falls_back_on_404() -> None:
    seen_models: list[str] = []
    seen_user_texts: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_models.append(body["model"])
        seen_user_texts.append(body["messages"][-1]["content"])
        if body["model"] == "gpt-4.1-mini":
            return httpx.Response(404, json={"error": {"message": "model not found"}})
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"status":"ok"}'}}],
                "usage": {"prompt_tokens": 20, "completion_tokens": 10},
            },
        )

    adapter = OpenAIRESTAdapter(
        "sk-fake",
        default_model="gpt-4.1-mini",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    res = adapter.generate_text("Trả trạng thái kiểm thử", json_mode=True)
    assert seen_models == ["gpt-4.1-mini", "gpt-4o-mini"]
    assert "json" in seen_user_texts[0].lower()
    assert res.model == "gpt-4o-mini"
    assert res.estimated_cost_usd > 0
    assert json.loads(res.text) == {"status": "ok"}


def test_openai_analyze_media_extracts_4_jpeg_frames_from_real_mp4(tmp_path: Path) -> None:
    video_path = tmp_path / "sample.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", "color=c=0x5c3a28:s=360x640:r=24:d=2.0",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video_path),
        ],
        check=True,
    )

    captured_payloads: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_payloads.append(json.loads(request.content.decode("utf-8")))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": '{"rating_score":4,"passed":true,"failure_tags":[],"summary_vi":"Ổn","prompt_fix_suggestion_en":""}'
                        }
                    }
                ],
                "usage": {"prompt_tokens": 400, "completion_tokens": 40},
            },
        )

    adapter = OpenAIRESTAdapter(
        "sk-fake",
        default_model="gpt-4.1-mini",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    res = adapter.analyze_media(video_path, "video/mp4", "Inspect video quality.")
    assert json.loads(res.text)["passed"] is True

    content = captured_payloads[0]["messages"][-1]["content"]
    image_blocks = [b for b in content if b.get("type") == "image_url"]
    assert len(image_blocks) == 4
    assert all(b["image_url"]["url"].startswith("data:image/jpeg;base64,") for b in image_blocks)
