"""LLMProviderAdapter: OpenAIRESTAdapter (mặc định) & GeminiRESTAdapter (dự phòng)."""

from __future__ import annotations

import base64
import json
import subprocess
import tempfile
import time
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel

from apps.api.config import Settings

# Bảng giá tham chiếu (USD / 1M token)
MODEL_PRICING_USD_PER_1M: dict[str, tuple[float, float]] = {
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.00),
    "gemini-3.8-flash": (0.75, 3.75),
    "gemini-4-hydrogen": (1.50, 7.50),
    "gemini-3.1-pro": (2.00, 12.00),
}

_OPENAI_FALLBACKS: dict[str, str] = {
    "gpt-4.1-mini": "gpt-4o-mini",
    "gpt-4.1": "gpt-4o",
}


class LLMResponse(BaseModel):
    text: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0


def estimate_cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    """Tính chi phí LLM ước tính (USD) dựa trên số token vào/ra."""
    in_price, out_price = MODEL_PRICING_USD_PER_1M.get(model, (1.50, 7.50))
    return round((input_tokens / 1_000_000) * in_price + (output_tokens / 1_000_000) * out_price, 6)


def _extract_video_sample_frames(
    video_path: Path, output_dir: Path, fractions: tuple[float, ...] = (0.10, 0.35, 0.65, 0.85)
) -> list[tuple[float, Path]]:
    """Tách các khung hình JPEG đại diện bằng ffprobe/ffmpeg cho provider không đọc trực tiếp MP4."""
    probe = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    duration = max(0.2, float((probe.stdout or "1.0").strip()))
    frames: list[tuple[float, Path]] = []
    for idx, frac in enumerate(fractions, start=1):
        ts = min(max(0.0, duration * frac), max(0.0, duration - 0.05))
        out_jpg = output_dir / f"frame_{idx:02d}.jpg"
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{ts:.3f}",
                "-i",
                str(video_path),
                "-frames:v",
                "1",
                "-vf",
                "scale='min(768,iw)':-2",
                "-q:v",
                "4",
                str(out_jpg),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        if out_jpg.exists():
            frames.append((round(ts, 2), out_jpg))
    return frames


class LLMProviderAdapter(ABC):
    """Giao diện chuẩn để dễ đổi giữa OpenAI API và Google Gemini API."""

    @abstractmethod
    def generate_text(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        raise NotImplementedError

    @abstractmethod
    def analyze_media(
        self,
        media_path: Path,
        mime_type: str,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
        json_mode: bool = True,
    ) -> LLMResponse:
        raise NotImplementedError

    def smoke_check(self) -> dict[str, Any]:
        """Kiểm thử nhanh API key bằng một prompt siêu ngắn."""
        res = self.generate_text(
            'Trả về đúng chuỗi JSON: {"status":"ok"}',
            json_mode=True,
        )
        parsed = json.loads(res.text)
        return {
            "ok": parsed.get("status") == "ok",
            "model": res.model,
            "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens,
            "estimated_cost_usd": res.estimated_cost_usd,
        }


class OpenAIRESTAdapter(LLMProviderAdapter):
    """Adapter gọi trực tiếp OpenAI Chat Completions API (hỗ trợ Vision + FFmpeg Video QA)."""

    BASE_URL = "https://api.openai.com/v1/chat/completions"

    def __init__(
        self,
        api_key: str,
        default_model: str = "gpt-4.1-mini",
        timeout_sec: float = 90.0,
        max_retries: int = 3,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("Thiếu OPENAI_API_KEY để khởi tạo OpenAIRESTAdapter.")
        self._api_key = api_key
        self.default_model = default_model
        self.max_retries = max_retries
        self._client = http_client or httpx.Client(timeout=timeout_sec)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    def _ensure_json_word(self, text: str) -> str:
        if "json" not in text.lower():
            return f"{text}\nReturn a valid JSON object."
        return text

    def _post_with_retry(self, payload: dict[str, Any]) -> tuple[dict[str, Any], str]:
        model = str(payload["model"])
        last_err: Exception | None = None
        last_status: int | None = None
        tried_fallback = False

        for attempt in range(self.max_retries):
            try:
                resp = self._client.post(
                    self.BASE_URL,
                    headers=self._headers(),
                    json={**payload, "model": model},
                )
                last_status = resp.status_code
                if (
                    resp.status_code in (400, 404)
                    and not tried_fallback
                    and model in _OPENAI_FALLBACKS
                ):
                    model = _OPENAI_FALLBACKS[model]
                    tried_fallback = True
                    continue
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries - 1:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                resp.raise_for_status()
                return resp.json(), model
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                if attempt < self.max_retries - 1 and last_status not in (401, 403):
                    time.sleep(1.0 * (attempt + 1))
                    continue
                break
        detail = f"HTTP {last_status}" if last_status is not None else type(last_err).__name__
        raise RuntimeError(f"Gọi OpenAI API thất bại ({detail}).")

    def _parse_response(self, data: dict[str, Any], model: str) -> LLMResponse:
        choices = data.get("choices") or []
        text = ""
        if choices:
            content = choices[0].get("message", {}).get("content", "")
            text = content if isinstance(content, str) else "".join(
                part.get("text", "") for part in content if isinstance(part, dict)
            )
        usage = data.get("usage") or {}
        in_tok = int(usage.get("prompt_tokens", 0))
        out_tok = int(usage.get("completion_tokens", 0))
        return LLMResponse(
            text=text,
            model=model,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=estimate_cost_usd(model, in_tok, out_tok),
        )

    def generate_text(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        target_model = model or self.default_model
        user_text = self._ensure_json_word(prompt) if json_mode else prompt
        messages: list[dict[str, Any]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": user_text})

        payload: dict[str, Any] = {"model": target_model, "messages": messages}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        data, used_model = self._post_with_retry(payload)
        return self._parse_response(data, used_model)

    def analyze_media(
        self,
        media_path: Path,
        mime_type: str,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
        json_mode: bool = True,
    ) -> LLMResponse:
        """Gửi ảnh trực tiếp hoặc tự tách 4 khung hình JPEG bằng FFmpeg nếu là video MP4."""
        target_model = model or self.default_model
        user_text = self._ensure_json_word(prompt) if json_mode else prompt
        content_blocks: list[dict[str, Any]] = []

        if mime_type == "video/mp4":
            with tempfile.TemporaryDirectory() as tmp_dir:
                sampled = _extract_video_sample_frames(media_path, Path(tmp_dir))
                ts_labels = ", ".join(f"{ts:.2f}s" for ts, _ in sampled)
                content_blocks.append(
                    {
                        "type": "text",
                        "text": (
                            f"{user_text}\n\n"
                            f"(Video MP4 sampled into {len(sampled)} sequential JPEG frames at: {ts_labels}.)"
                        ),
                    }
                )
                for ts, frame_path in sampled:
                    encoded = base64.b64encode(frame_path.read_bytes()).decode("ascii")
                    content_blocks.append({"type": "text", "text": f"Frame @ {ts:.2f}s:"})
                    content_blocks.append(
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{encoded}"},
                        }
                    )
        else:
            encoded = base64.b64encode(media_path.read_bytes()).decode("ascii")
            content_blocks.append({"type": "text", "text": user_text})
            content_blocks.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{mime_type};base64,{encoded}"},
                }
            )

        messages: list[dict[str, Any]] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": content_blocks})

        payload: dict[str, Any] = {"model": target_model, "messages": messages}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        data, used_model = self._post_with_retry(payload)
        return self._parse_response(data, used_model)


class GeminiRESTAdapter(LLMProviderAdapter):
    """Adapter gọi trực tiếp Google Gemini REST API (dự phòng khi cấu hình LLM_PROVIDER=gemini)."""

    BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(
        self,
        api_key: str,
        default_model: str = "gemini-3.8-flash",
        timeout_sec: float = 60.0,
        max_retries: int = 3,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("Thiếu GEMINI_API_KEY để khởi tạo GeminiRESTAdapter.")
        self._api_key = api_key
        self.default_model = default_model
        self.max_retries = max_retries
        self._client = http_client or httpx.Client(timeout=timeout_sec)

    def _post_with_retry(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            try:
                resp = self._client.post(
                    url,
                    params={"key": self._api_key},
                    json=payload,
                )
                if resp.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries - 1:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                resp.raise_for_status()
                return resp.json()
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                if attempt < self.max_retries - 1:
                    time.sleep(1.0 * (attempt + 1))
                    continue
        raise RuntimeError(
            f"Gọi Gemini API thất bại sau {self.max_retries} lần thử: {type(last_err).__name__}"
        )

    def _parse_response(self, data: dict[str, Any], model: str) -> LLMResponse:
        candidates = data.get("candidates") or []
        text = ""
        if candidates:
            parts = candidates[0].get("content", {}).get("parts", [])
            text = "".join(p.get("text", "") for p in parts)
        usage = data.get("usageMetadata") or {}
        in_tok = int(usage.get("promptTokenCount", 0))
        out_tok = int(usage.get("candidatesTokenCount", 0))
        return LLMResponse(
            text=text,
            model=model,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd=estimate_cost_usd(model, in_tok, out_tok),
        )

    def generate_text(
        self,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
        json_mode: bool = False,
    ) -> LLMResponse:
        target_model = model or self.default_model
        payload: dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": prompt}]}]
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        if json_mode:
            payload["generationConfig"] = {"responseMimeType": "application/json"}
        url = f"{self.BASE_URL}/models/{target_model}:generateContent"
        data = self._post_with_retry(url, payload)
        return self._parse_response(data, target_model)

    def analyze_media(
        self,
        media_path: Path,
        mime_type: str,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
        json_mode: bool = True,
    ) -> LLMResponse:
        """Đọc trực tiếp ảnh (PNG/JPEG) hoặc video ngắn (MP4) qua inlineData base64."""
        target_model = model or self.default_model
        raw = media_path.read_bytes()
        encoded = base64.b64encode(raw).decode("ascii")
        payload: dict[str, Any] = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"inlineData": {"mimeType": mime_type, "data": encoded}},
                        {"text": prompt},
                    ],
                }
            ]
        }
        if system_prompt:
            payload["systemInstruction"] = {"parts": [{"text": system_prompt}]}
        if json_mode:
            payload["generationConfig"] = {"responseMimeType": "application/json"}
        url = f"{self.BASE_URL}/models/{target_model}:generateContent"
        data = self._post_with_retry(url, payload)
        return self._parse_response(data, target_model)


def create_llm_adapter(
    settings: Settings,
    *,
    role: str = "fast",
    http_client: httpx.Client | None = None,
) -> LLMProviderAdapter:
    """Factory tạo LLMProviderAdapter theo LLM_PROVIDER trong .env."""
    provider = settings.llm_provider.strip().lower()
    if provider == "openai":
        model = (
            settings.openai_model_director if role == "director" else settings.openai_model_fast
        )
        return OpenAIRESTAdapter(
            settings.openai_api_key.get_secret_value(),
            default_model=model,
            http_client=http_client,
        )
    if provider == "gemini":
        model = (
            settings.gemini_model_director if role == "director" else settings.gemini_model_fast
        )
        return GeminiRESTAdapter(
            settings.gemini_api_key.get_secret_value(),
            default_model=model,
            http_client=http_client,
        )
    raise ValueError(f"LLM_PROVIDER không được hỗ trợ: '{settings.llm_provider}'.")
