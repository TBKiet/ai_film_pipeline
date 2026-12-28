"""Headless ComfyUI REST Client kết nối qua SSH Tunnel 127.0.0.1."""

from __future__ import annotations

import mimetypes
import time
from pathlib import Path
from typing import Any

import httpx


class ComfyHeadlessClient:
    """Gửi workflow JSON và theo dõi kết quả qua cổng SSH tunnel cục bộ."""

    def __init__(
        self,
        local_port: int = 18188,
        *,
        hourly_gpu_price_usd: float = 0.76,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.base_url = f"http://127.0.0.1:{local_port}"
        self.hourly_gpu_price_usd = hourly_gpu_price_usd
        self._client = http_client or httpx.Client(timeout=120.0)

    def estimate_gpu_cost_usd(self, elapsed_sec: float) -> float:
        return round((elapsed_sec / 3600.0) * self.hourly_gpu_price_usd, 5)

    def health_check(self) -> dict[str, Any]:
        resp = self._client.get(f"{self.base_url}/system_stats")
        resp.raise_for_status()
        return resp.json()

    def upload_image(
        self,
        local_path: Path,
        *,
        subfolder: str = "",
        overwrite: bool = True,
    ) -> str:
        """Tải ảnh từ máy điều khiển lên thư mục input/ của ComfyUI remote qua /upload/image."""
        mime = mimetypes.guess_type(local_path.name)[0] or "image/png"
        with local_path.open("rb") as fh:
            resp = self._client.post(
                f"{self.base_url}/upload/image",
                files={"image": (local_path.name, fh, mime)},
                data={
                    "type": "input",
                    "subfolder": subfolder,
                    "overwrite": "true" if overwrite else "false",
                },
            )
        resp.raise_for_status()
        body = resp.json()
        name = str(body.get("name") or local_path.name)
        sub = str(body.get("subfolder") or "").strip("/")
        return f"{sub}/{name}" if sub else name

    def upload_video(
        self,
        local_path: Path,
        *,
        subfolder: str = "",
        overwrite: bool = True,
    ) -> str:
        """Tải video MP4 lên thư mục input/ của ComfyUI remote để VHS_LoadVideo đọc được."""
        mime = mimetypes.guess_type(local_path.name)[0] or "video/mp4"
        with local_path.open("rb") as fh:
            resp = self._client.post(
                f"{self.base_url}/upload/image",
                files={"image": (local_path.name, fh, mime)},
                data={
                    "type": "input",
                    "subfolder": subfolder,
                    "overwrite": "true" if overwrite else "false",
                },
            )
        resp.raise_for_status()
        body = resp.json()
        name = str(body.get("name") or local_path.name)
        sub = str(body.get("subfolder") or "").strip("/")
        return f"{sub}/{name}" if sub else name

    def queue_prompt(self, workflow_payload: dict[str, Any]) -> str:
        resp = self._client.post(
            f"{self.base_url}/prompt",
            json={"prompt": workflow_payload},
        )
        resp.raise_for_status()
        return str(resp.json()["prompt_id"])

    def wait_for_outputs(
        self, prompt_id: str, *, timeout_sec: float = 300.0, poll_interval_sec: float = 2.0
    ) -> dict[str, Any]:
        started = time.monotonic()
        while (time.monotonic() - started) < timeout_sec:
            resp = self._client.get(f"{self.base_url}/history/{prompt_id}")
            resp.raise_for_status()
            history = resp.json()
            if prompt_id in history:
                elapsed = time.monotonic() - started
                return {
                    "prompt_id": prompt_id,
                    "outputs": history[prompt_id].get("outputs", {}),
                    "elapsed_sec": round(elapsed, 2),
                    "gpu_cost_usd": self.estimate_gpu_cost_usd(elapsed),
                }
            time.sleep(poll_interval_sec)
        raise TimeoutError(f"Quá thời gian chờ ComfyUI prompt '{prompt_id}' ({timeout_sec}s).")

    def download_output_file(self, filename: str, subfolder: str = "", file_type: str = "output") -> bytes:
        resp = self._client.get(
            f"{self.base_url}/view",
            params={"filename": filename, "subfolder": subfolder, "type": file_type},
        )
        resp.raise_for_status()
        return resp.content
