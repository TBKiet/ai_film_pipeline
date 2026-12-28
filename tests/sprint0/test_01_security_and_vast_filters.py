"""Tests bảo mật cấu hình, bộ lọc chống bẫy giá Vast.ai A100 và tự gắn SSH key."""

from __future__ import annotations

import httpx
import pytest
from pydantic import SecretStr

from apps.api.config import Settings
from apps.api.modules.vast_ssh.vast_client import (
    DailyBudgetExceededError,
    VastAPIClient,
    check_daily_budget,
    filter_safe_a100_offers,
)


def test_secret_redaction_never_leaks_values() -> None:
    settings = Settings(
        gemini_api_key=SecretStr("AIzaFakeSecretKey1234567890"),
        r2_secret_access_key=SecretStr("R2SecretValue99999999"),
        vast_api_key=SecretStr("VastApiSecretABCDEFGH"),
        vault_aes256_master_key=SecretStr("VaultMasterBase64SecretKey=="),
    )
    leaked = (
        "gemini=AIzaFakeSecretKey1234567890 "
        "r2=R2SecretValue99999999 "
        "vast=VastApiSecretABCDEFGH "
        "vault=VaultMasterBase64SecretKey=="
    )
    masked = settings.redact_secrets(leaked)
    assert "AIzaFakeSecretKey1234567890" not in masked
    assert "R2SecretValue99999999" not in masked
    assert "VastApiSecretABCDEFGH" not in masked
    assert "VaultMasterBase64SecretKey==" not in masked
    assert masked.count("[REDACTED]") == 4


def test_filter_safe_a100_offers_enforces_all_rule03_constraints() -> None:
    offers = [
        # Đạt chuẩn A100 80GB SXM4
        {
            "id": 101,
            "gpu_name": "A100 SXM4",
            "gpu_ram": 81920,
            "reliability": 0.99,
            "verification": "verified",
            "disk_space": 300,
            "inet_down": 1200,
            "inet_down_cost": 0.005,
            "inet_up_cost": 0.005,
            "direct_port_count": 2,
            "dph_total": 0.79,
        },
        # Rẻ hơn nhưng bẫy phí băng thông cao -> PHẢI LOẠI
        {
            "id": 102,
            "gpu_name": "A100 PCIE",
            "gpu_ram": 81920,
            "reliability": 0.99,
            "verification": "verified",
            "disk_space": 300,
            "inet_down": 1500,
            "inet_down_cost": 0.05,
            "inet_up_cost": 0.05,
            "direct_port_count": 2,
            "dph_total": 0.55,
        },
        # Đĩa nhỏ hơn 250GB -> PHẢI LOẠI
        {
            "id": 103,
            "gpu_name": "A100 SXM4",
            "gpu_ram": 81920,
            "reliability": 0.99,
            "verification": "verified",
            "disk_space": 180,
            "inet_down": 1200,
            "inet_down_cost": 0.002,
            "inet_up_cost": 0.002,
            "direct_port_count": 1,
            "dph_total": 0.70,
        },
        # Reliability thấp -> PHẢI LOẠI
        {
            "id": 104,
            "gpu_name": "A100 SXM4",
            "gpu_ram": 81920,
            "reliability": 0.92,
            "verification": "verified",
            "disk_space": 300,
            "inet_down": 1200,
            "inet_down_cost": 0.002,
            "inet_up_cost": 0.002,
            "direct_port_count": 1,
            "dph_total": 0.65,
        },
        # Không phải A100 80GB (chỉ 40GB) -> PHẢI LOẠI
        {
            "id": 105,
            "gpu_name": "A100 PCIE",
            "gpu_ram": 40960,
            "reliability": 0.99,
            "verification": "verified",
            "disk_space": 300,
            "inet_down": 1200,
            "inet_down_cost": 0.002,
            "inet_up_cost": 0.002,
            "direct_port_count": 1,
            "dph_total": 0.50,
        },
        # Cụm 2x GPU -> PHẢI LOẠI để tránh thuê nhầm đắt gấp đôi
        {
            "id": 106,
            "gpu_name": "A100 SXM4",
            "num_gpus": 2,
            "gpu_ram": 81920,
            "reliability": 0.99,
            "verification": "verified",
            "disk_space": 500,
            "inet_down": 1200,
            "inet_down_cost": 0.002,
            "inet_up_cost": 0.002,
            "direct_port_count": 2,
            "dph_total": 0.60,
        },
    ]
    safe = filter_safe_a100_offers(offers)
    assert [o.offer_id for o in safe] == [101]
    assert safe[0].num_gpus == 1
    assert safe[0].estimated_1hr_total_usd > safe[0].dph_total_usd


def test_daily_budget_cap_blocks_overrun() -> None:
    check_daily_budget(12.50, 20.00)
    with pytest.raises(DailyBudgetExceededError):
        check_daily_budget(20.00, 20.00)


def test_vast_auto_register_ssh_key_skips_if_present_and_posts_if_missing() -> None:
    pub_key = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAITestKeyBody123456 vnfilm-vast-a100"
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        if request.method == "GET" and request.url.path == "/api/v0/ssh/":
            return httpx.Response(200, json={"keys": []})
        if request.method == "POST" and request.url.path == "/api/v0/ssh/":
            return httpx.Response(200, json={"success": True})
        return httpx.Response(404)

    client = VastAPIClient(
        "fake-key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    res = client.ensure_ssh_key_registered(pub_key)
    assert res == {"action": "registered", "ok": True}
    assert ("POST", "/api/v0/ssh/") in calls

    def handler_existing(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        return httpx.Response(200, json={"keys": [{"public_key": pub_key}]})

    calls.clear()
    client2 = VastAPIClient(
        "fake-key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler_existing)),
    )
    res2 = client2.ensure_ssh_key_registered(pub_key)
    assert res2 == {"action": "already_registered", "ok": True}
    assert ("POST", "/api/v0/ssh/") not in calls
