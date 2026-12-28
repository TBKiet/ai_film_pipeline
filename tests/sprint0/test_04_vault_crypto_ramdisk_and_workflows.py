"""Tests mã hóa AES-256-GCM IP Vault, bảo vệ RAM-Disk /dev/shm và 5 ComfyUI Workflow JSON."""

from __future__ import annotations

import asyncio
import base64
import json
import os
from pathlib import Path

import pytest
from cryptography.exceptions import InvalidTag

from apps.api.config import REPO_ROOT
from apps.api.modules.comfy_client.workflow_loader import build_workflow_payload
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto
from apps.api.modules.vast_ssh.ssh_tunnel import RamDiskSecurityError, VastSSHTunnelManager


def test_vault_crypto_aes256_gcm_roundtrip_and_tamper_detection() -> None:
    key_b64 = base64.b64encode(os.urandom(32)).decode("ascii")
    crypto = VaultCrypto(key_b64)
    plaintext = b"SAFE_TENSOR_BINARY_PAYLOAD_MOCK"
    aad = b"style-packs/demo/v0.1/lora.safetensors"

    encrypted = crypto.encrypt_bytes(plaintext, aad=aad)
    assert encrypted.startswith(b"VNVAULT1")
    assert plaintext not in encrypted
    assert crypto.decrypt_bytes(encrypted, aad=aad) == plaintext

    with pytest.raises(InvalidTag):
        crypto.decrypt_bytes(encrypted, aad=b"wrong-aad")

    corrupted = bytearray(encrypted)
    corrupted[-1] ^= 0xFF
    with pytest.raises(InvalidTag):
        crypto.decrypt_bytes(bytes(corrupted), aad=aad)


class _FakeRemoteExecutor:
    def __init__(self, *, is_tmpfs: bool = True) -> None:
        self.is_tmpfs = is_tmpfs
        self.files: dict[str, bytes] = {}
        self.commands: list[str] = []

    async def run_command(self, cmd: str) -> str:
        self.commands.append(cmd)
        if "mount | grep" in cmd:
            return "tmpfs on /dev/shm type tmpfs (rw,nosuid,nodev)" if self.is_tmpfs else ""
        if "rm -rf" in cmd:
            self.files.clear()
            return ""
        if "wc -l" in cmd:
            return str(len(self.files))
        return ""

    async def write_bytes(self, remote_path: str, data: bytes) -> None:
        self.files[remote_path] = data

    async def close(self) -> None:
        return None


def test_ramdisk_rejects_non_tmpfs_and_non_shm_path() -> None:
    with pytest.raises(RamDiskSecurityError):
        VastSSHTunnelManager(remote_ramdisk_dir="/data/loras")

    mgr = VastSSHTunnelManager()
    fake_disk = _FakeRemoteExecutor(is_tmpfs=False)
    with pytest.raises(RamDiskSecurityError):
        asyncio.run(mgr.stream_lora_to_ramdisk(fake_disk, "test.safetensors", b"abc"))
    assert fake_disk.files == {}


def test_ramdisk_stream_and_safe_stop_wipe() -> None:
    mgr = VastSSHTunnelManager()
    fake = _FakeRemoteExecutor(is_tmpfs=True)
    remote = asyncio.run(mgr.stream_lora_to_ramdisk(fake, "vn_test.safetensors", b"lora-bytes"))
    assert remote == "/dev/shm/vault_loras/vn_test.safetensors"
    assert len(fake.files) == 1

    stopped = False

    def _stop_cb() -> str:
        nonlocal stopped
        assert len(fake.files) == 0, "Phải xóa sạch RAM-Disk trước khi gọi STOP!"
        stopped = True
        return "stopped"

    res = asyncio.run(mgr.safe_stop_with_wipe(fake, _stop_cb))
    assert stopped is True
    assert res["wipe"]["wiped"] is True
    assert res["wipe"]["remaining_files"] == 0


def test_all_comfy_workflows_valid_and_flux_requires_noncommercial_flag() -> None:
    wf_dir = REPO_ROOT / "workers" / "vast-a100-comfy" / "workflows"
    expected_files = [
        "qwen_image_keyframe_api.json",
        "flux_dev_keyframe_noncommercial_api.json",
        "wan22_a14b_i2v_api.json",
        "vieneu_tts_v3_api.json",
        "mmaudio_sfx_api.json",
    ]
    for name in expected_files:
        raw = json.loads((wf_dir / name).read_text(encoding="utf-8"))
        assert "_meta" in raw

    payload, meta = build_workflow_payload(
        "qwen_image_keyframe_api.json",
        {
            "__POSITIVE_PROMPT__": "test prompt",
            "__NEGATIVE_PROMPT__": "bad",
            "__SEED__": 42,
            "__WIDTH__": 768,
            "__HEIGHT__": 1344,
            "__LORA_NAME__": "demo.safetensors",
            "__LORA_STRENGTH__": 0.8,
        },
    )
    assert meta["commercial_allowed"] is True
    assert payload["6"]["inputs"]["text"] == "test prompt"
    assert payload["9"]["inputs"]["seed"] == 42

    # Khi chạy Baseline không nạp LoRA: tự bỏ node LoraLoaderModelOnly và nối thẳng UNET -> AuraFlow
    base_payload, _ = build_workflow_payload(
        "qwen_image_keyframe_api.json",
        {
            "__POSITIVE_PROMPT__": "baseline prompt",
            "__NEGATIVE_PROMPT__": "bad",
            "__SEED__": 7,
            "__WIDTH__": 768,
            "__HEIGHT__": 1344,
            "__LORA_NAME__": "",
            "__LORA_STRENGTH__": 0.0,
        },
    )
    assert "2" not in base_payload
    assert base_payload["3"]["inputs"]["model"] == ["1", 0]

    # Wan 2.2 14B MoE I2V dùng đúng 2 UNET High/Low + 2 KSamplerAdvanced
    wan_payload, wan_meta = build_workflow_payload(
        "wan22_a14b_i2v_api.json",
        {
            "__POSITIVE_PROMPT__": "slow pan",
            "__NEGATIVE_PROMPT__": "blurry",
            "__SEED__": 99,
            "__WIDTH__": 480,
            "__HEIGHT__": 832,
            "__INPUT_IMAGE__": "kf.png",
            "__FRAMES__": 81,
        },
    )
    assert wan_meta["commercial_allowed"] is True
    assert wan_payload["13"]["class_type"] == "KSamplerAdvanced"
    assert wan_payload["14"]["class_type"] == "KSamplerAdvanced"
    assert wan_payload["17"]["class_type"] == "SaveVideo"

    with pytest.raises(PermissionError):
        build_workflow_payload("flux_dev_keyframe_noncommercial_api.json", {})

    _, flux_meta = build_workflow_payload(
        "flux_dev_keyframe_noncommercial_api.json",
        {"__POSITIVE_PROMPT__": "bench"},
        allow_noncommercial=True,
    )
    assert flux_meta["commercial_allowed"] is False

    # MMAudio weights là CC-BY-NC-4.0 -> phải chặn mặc định khi chưa bật allow_noncommercial=True
    with pytest.raises(PermissionError):
        build_workflow_payload("mmaudio_sfx_api.json", {})

    _, mm_meta = build_workflow_payload(
        "mmaudio_sfx_api.json",
        {"__INPUT_VIDEO__": "shot.mp4", "__SFX_PROMPT__": "wind", "__DURATION_SEC__": 4.0, "__SEED__": 1},
        allow_noncommercial=True,
    )
    assert mm_meta["commercial_allowed"] is False
    assert mm_meta["code_license"] == "MIT"
    assert mm_meta["weights_license"] == "CC-BY-NC-4.0"
