"""Client Vast.ai REST API tuân thủ nghiêm bộ lọc chống bẫy giá (Rule 03)."""

from __future__ import annotations

from typing import Any

import httpx
from pydantic import BaseModel

MIN_VRAM_MB = 80000
MIN_RELIABILITY = 0.97
MIN_DISK_GB = 250
MIN_INET_DOWN_MBPS = 800
MAX_INET_COST_PER_GB = 0.01


class VastOfferSummary(BaseModel):
    offer_id: int
    gpu_name: str
    num_gpus: int = 1
    gpu_ram_mb: int
    reliability: float
    verified: bool
    disk_space_gb: float
    inet_down_mbps: float
    inet_down_cost_usd_per_gb: float
    inet_up_cost_usd_per_gb: float
    dph_total_usd: float
    estimated_1hr_total_usd: float = 0.0
    ssh_direct: bool
    geolocation: str = ""


def _has_ssh_direct(offer: dict[str, Any]) -> bool:
    if "ssh_direct" in offer:
        return bool(offer.get("ssh_direct"))
    return int(offer.get("direct_port_count") or 0) >= 1


def filter_safe_a100_offers(
    offers: list[dict[str, Any]],
    *,
    min_disk_gb: int = MIN_DISK_GB,
) -> list[VastOfferSummary]:
    """Lọc danh sách máy Vast.ai 1x A100 80GB đạt chuẩn độ tin cậy & chống bẫy băng thông."""
    safe: list[VastOfferSummary] = []
    for raw in offers:
        num_gpus = int(raw.get("num_gpus") or 1)
        if num_gpus != 1:
            continue
        gpu_name = str(raw.get("gpu_name") or "")
        if "A100" not in gpu_name.upper():
            continue
        gpu_ram = int(raw.get("gpu_ram") or 0)
        reliability = float(raw.get("reliability") or raw.get("reliability2") or 0.0)
        verified = bool(raw.get("verification") == "verified" or raw.get("verified") is True)
        disk_gb = float(raw.get("disk_space") or 0.0)
        inet_down = float(raw.get("inet_down") or 0.0)
        inet_down_cost = float(
            raw.get("inet_down_cost") if raw.get("inet_down_cost") is not None else 999.0
        )
        inet_up_cost = float(
            raw.get("inet_up_cost") if raw.get("inet_up_cost") is not None else 999.0
        )
        ssh_direct = _has_ssh_direct(raw)

        if not (
            gpu_ram >= MIN_VRAM_MB
            and reliability >= MIN_RELIABILITY
            and verified
            and disk_gb >= min_disk_gb
            and inet_down >= MIN_INET_DOWN_MBPS
            and inet_down_cost <= MAX_INET_COST_PER_GB
            and inet_up_cost <= MAX_INET_COST_PER_GB
            and ssh_direct
        ):
            continue

        dph_total = float(raw.get("dph_total") or 0.0)
        est_1hr = dph_total + 120.0 * inet_down_cost + 65.0 * inet_up_cost
        safe.append(
            VastOfferSummary(
                offer_id=int(raw.get("id", 0)),
                gpu_name=gpu_name,
                num_gpus=num_gpus,
                gpu_ram_mb=gpu_ram,
                reliability=round(reliability, 4),
                verified=verified,
                disk_space_gb=round(disk_gb, 1),
                inet_down_mbps=round(inet_down, 1),
                inet_down_cost_usd_per_gb=round(inet_down_cost, 4),
                inet_up_cost_usd_per_gb=round(inet_up_cost, 4),
                dph_total_usd=round(dph_total, 4),
                estimated_1hr_total_usd=round(est_1hr, 4),
                ssh_direct=ssh_direct,
                geolocation=str(raw.get("geolocation") or ""),
            )
        )

    safe.sort(key=lambda o: (o.estimated_1hr_total_usd, o.dph_total_usd, -o.inet_down_mbps))
    return safe


class DailyBudgetExceededError(RuntimeError):
    """Ném khi chi phí GPU trong ngày chạm trần an toàn."""


def check_daily_budget(spent_today_usd: float, daily_cap_usd: float) -> None:
    """Chặn cấp thêm job GPU khi vượt trần ngân sách ngày."""
    if spent_today_usd >= daily_cap_usd:
        raise DailyBudgetExceededError(
            f"Đã chạm trần ngân sách GPU ngày (${spent_today_usd:.2f} / ${daily_cap_usd:.2f})."
        )


class VastAPIClient:
    """Giao tiếp REST API chính thức của Vast.ai (tự động gắn SSH public key)."""

    BASE_URL = "https://console.vast.ai/api/v0"

    def __init__(
        self,
        api_key: str,
        *,
        daily_budget_cap_usd: float = 20.0,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key:
            raise ValueError("Thiếu VAST_API_KEY để khởi tạo VastAPIClient.")
        self._api_key = api_key
        self.daily_budget_cap_usd = daily_budget_cap_usd
        self._client = http_client or httpx.Client(timeout=30.0)

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    def search_a100_offers(
        self, *, min_disk_gb: int = MIN_DISK_GB, limit: int = 100
    ) -> list[VastOfferSummary]:
        """Truy vấn danh sách máy 1x A100 80GB (chỉ đọc, không tạo máy tính phí)."""
        query: dict[str, Any] = {
            "verified": {"eq": True},
            "external": {"eq": False},
            "rentable": {"eq": True},
            "num_gpus": {"eq": 1},
            "gpu_ram": {"gte": MIN_VRAM_MB},
            "reliability": {"gte": MIN_RELIABILITY},
            "disk_space": {"gte": min_disk_gb},
            "inet_down": {"gte": MIN_INET_DOWN_MBPS},
            "inet_down_cost": {"lte": MAX_INET_COST_PER_GB},
            "inet_up_cost": {"lte": MAX_INET_COST_PER_GB},
            "direct_port_count": {"gte": 1},
            "type": "on-demand",
            "order": [["dph_total", "asc"]],
            "limit": limit,
        }
        resp = self._client.post(
            f"{self.BASE_URL}/bundles/",
            headers=self._headers(),
            json=query,
        )
        resp.raise_for_status()
        offers = resp.json().get("offers", [])
        return filter_safe_a100_offers(offers, min_disk_gb=min_disk_gb)

    def get_account_balance(self) -> dict[str, Any]:
        """Đọc số dư tài khoản Vast.ai (chỉ trả credit/balance, không trả email hay bí mật)."""
        resp = self._client.get(f"{self.BASE_URL}/users/current/", headers=self._headers())
        resp.raise_for_status()
        data = resp.json()
        raw_credit = data.get("credit")
        raw_balance = data.get("balance")
        credit = round(float(raw_credit), 2) if raw_credit is not None else 0.0
        balance = round(float(raw_balance), 2) if raw_balance is not None else credit
        return {"credit_usd": credit, "balance_usd": balance}

    def list_ssh_keys(self) -> list[dict[str, Any]]:
        resp = self._client.get(f"{self.BASE_URL}/ssh/", headers=self._headers())
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list):
            return data
        return data.get("keys", []) or data.get("ssh_keys", []) or []

    def ensure_ssh_key_registered(self, pub_key_str: str) -> dict[str, Any]:
        """Tự kiểm tra và đăng ký SSH public key lên tài khoản Vast.ai nếu chưa có."""
        clean_pub = pub_key_str.strip()
        if not clean_pub.startswith("ssh-"):
            raise ValueError("Chuỗi SSH public key không hợp lệ.")
        key_body = clean_pub.split()[1] if len(clean_pub.split()) >= 2 else clean_pub

        existing = self.list_ssh_keys()
        for item in existing:
            raw_existing = str(item.get("public_key") or item.get("ssh_key") or "")
            if key_body in raw_existing:
                return {"action": "already_registered", "ok": True}

        resp = self._client.post(
            f"{self.BASE_URL}/ssh/",
            headers=self._headers(),
            json={"ssh_key": clean_pub},
        )
        resp.raise_for_status()
        return {"action": "registered", "ok": True}

    def list_instances(self) -> list[dict[str, Any]]:
        """Lấy danh sách máy thuê hiện có trên tài khoản Vast.ai (API v1)."""
        resp = self._client.get("https://console.vast.ai/api/v1/instances/", headers=self._headers())
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list):
            return data
        instances = data.get("instances", [])
        return instances if isinstance(instances, list) else []

    def get_instance(self, instance_id: int) -> dict[str, Any]:
        """Lấy trạng thái & thông tin SSH của một máy thuê Vast.ai."""
        resp = self._client.get(
            f"{self.BASE_URL}/instances/{instance_id}/",
            headers=self._headers(),
        )
        resp.raise_for_status()
        data = resp.json()
        return data.get("instances", data) if isinstance(data, dict) else {}

    def create_instance(
        self,
        offer_id: int,
        *,
        image: str = "baokiet/vnfilm-a100-comfy:v1",
        disk_gb: int = 250,
        onstart_cmd: str = "",
    ) -> dict[str, Any]:
        """Khởi tạo 1 máy thuê duy nhất (chặn bật trùng nếu đang có máy chưa hủy)."""
        active = [
            inst
            for inst in self.list_instances()
            if str(inst.get("actual_status") or "").lower() not in ("destroyed",)
            and str(inst.get("intended_status") or "").lower() not in ("destroyed",)
        ]
        if active:
            existing_ids = [inst.get("id") for inst in active]
            raise RuntimeError(
                f"Đã có máy Vast.ai đang tồn tại trên tài khoản ({existing_ids}). "
                "Từ chối tạo thêm máy để tránh tính phí trùng."
            )
        payload: dict[str, Any] = {
            "image": image,
            "disk": disk_gb,
            "runtype": "ssh",
            "ssh_direct": True,
        }
        if onstart_cmd:
            payload["onstart"] = onstart_cmd
        resp = self._client.put(
            f"{self.BASE_URL}/asks/{offer_id}/",
            headers=self._headers(),
            json=payload,
        )
        resp.raise_for_status()
        return resp.json()

    def start_instance(self, instance_id: int) -> dict[str, Any]:
        resp = self._client.put(
            f"{self.BASE_URL}/instances/{instance_id}/",
            headers=self._headers(),
            json={"state": "running"},
        )
        resp.raise_for_status()
        return resp.json()

    def stop_instance(self, instance_id: int) -> dict[str, Any]:
        resp = self._client.put(
            f"{self.BASE_URL}/instances/{instance_id}/",
            headers=self._headers(),
            json={"state": "stopped"},
        )
        resp.raise_for_status()
        return resp.json()

    def destroy_instance(self, instance_id: int) -> dict[str, Any]:
        resp = self._client.delete(
            f"{self.BASE_URL}/instances/{instance_id}/",
            headers=self._headers(),
        )
        resp.raise_for_status()
        return resp.json()
