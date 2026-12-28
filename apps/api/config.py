"""Quản lý cấu hình môi trường an toàn (0% lộ bí mật)."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field, SecretStr

REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseModel):
    """Cấu hình toàn hệ thống nạp từ biến môi trường / tệp .env."""

    # Database & Queue (chuẩn bị cho Sprint 1)
    database_url: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/vnfilm_studio"
    redis_url: str = "redis://localhost:6379/0"

    # LLM Provider (mặc định OpenAI, hỗ trợ chuyển đổi sang Gemini qua Adapter)
    llm_provider: str = "openai"
    openai_api_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    openai_model_fast: str = "gpt-4.1-mini"
    openai_model_director: str = "gpt-4.1"

    # Tùy chọn dự phòng: Google Gemini API
    gemini_api_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    gemini_model_fast: str = "gemini-3.8-flash"
    gemini_model_director: str = "gemini-3.1-pro"

    # Cloudflare R2 (2 buckets, Egress $0)
    r2_account_id: str = ""
    r2_access_key_id: str = ""
    r2_secret_access_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    r2_bucket_models: str = "vnfilm-models-mirror"
    r2_bucket_vault: str = "vnfilm-studio-vault"
    r2_endpoint_url: str = ""

    # Vast.ai NVIDIA A100 80GB SSH
    vast_api_key: SecretStr = Field(default_factory=lambda: SecretStr(""))
    vast_worker_image: str = "baokiet/vnfilm-a100-comfy:v1"
    vast_ssh_private_key_path: str = "~/.ssh/vnfilm_vast_ed25519"
    vast_default_disk_gb: int = 250
    vast_idle_timeout_min: int = 15
    vast_daily_budget_cap_usd: float = 20.0

    # IP Vault AES-256
    vault_aes256_master_key: SecretStr = Field(default_factory=lambda: SecretStr(""))

    @property
    def expanded_ssh_private_key_path(self) -> Path:
        return Path(os.path.expanduser(self.vast_ssh_private_key_path))

    @property
    def expanded_ssh_public_key_path(self) -> Path:
        priv = self.expanded_ssh_private_key_path
        return priv.with_suffix(priv.suffix + ".pub")

    @property
    def resolved_r2_endpoint(self) -> str:
        if self.r2_endpoint_url and "<R2_ACCOUNT_ID>" not in self.r2_endpoint_url:
            return self.r2_endpoint_url
        if self.r2_account_id:
            return f"https://{self.r2_account_id}.r2.cloudflarestorage.com"
        return ""

    @property
    def has_openai(self) -> bool:
        val = self.openai_api_key.get_secret_value().strip()
        return bool(val) and "..." not in val

    @property
    def has_gemini(self) -> bool:
        val = self.gemini_api_key.get_secret_value().strip()
        return bool(val) and "..." not in val

    @property
    def has_active_llm(self) -> bool:
        provider = self.llm_provider.strip().lower()
        if provider == "openai":
            return self.has_openai
        if provider == "gemini":
            return self.has_gemini
        return False

    @property
    def has_r2(self) -> bool:
        return bool(
            self.r2_account_id.strip()
            and self.r2_access_key_id.strip()
            and self.r2_secret_access_key.get_secret_value().strip()
            and self.resolved_r2_endpoint
        )

    @property
    def has_vast(self) -> bool:
        return bool(self.vast_api_key.get_secret_value().strip())

    @property
    def has_vault_key(self) -> bool:
        return bool(self.vault_aes256_master_key.get_secret_value().strip())

    def secret_values(self) -> list[str]:
        """Danh sách các giá trị bí mật khác rỗng để che trong log."""
        candidates = [
            self.openai_api_key.get_secret_value(),
            self.gemini_api_key.get_secret_value(),
            self.r2_secret_access_key.get_secret_value(),
            self.vast_api_key.get_secret_value(),
            self.vault_aes256_master_key.get_secret_value(),
        ]
        return [c for c in candidates if c and len(c) >= 6]

    def redact_secrets(self, text: str) -> str:
        """Che toàn bộ chuỗi bí mật khỏi thông báo lỗi hoặc log."""
        masked = text
        for secret in self.secret_values():
            masked = masked.replace(secret, "[REDACTED]")
        return masked


def load_settings(env_path: Path | None = None) -> Settings:
    """Nạp Settings từ tệp .env (mặc định tại gốc repo) và biến môi trường."""
    target = env_path or (REPO_ROOT / ".env")
    if target.exists():
        load_dotenv(target, override=env_path is not None)

    return Settings(
        database_url=os.getenv(
            "DATABASE_URL",
            "postgresql+asyncpg://postgres:postgres@localhost:5432/vnfilm_studio",
        ),
        redis_url=os.getenv("REDIS_URL", "redis://localhost:6379/0"),
        llm_provider=os.getenv("LLM_PROVIDER", "openai").strip().lower(),
        openai_api_key=SecretStr(os.getenv("OPENAI_API_KEY", "").strip()),
        openai_model_fast=os.getenv("OPENAI_MODEL_FAST", "gpt-4.1-mini").strip(),
        openai_model_director=os.getenv("OPENAI_MODEL_DIRECTOR", "gpt-4.1").strip(),
        gemini_api_key=SecretStr(os.getenv("GEMINI_API_KEY", "").strip()),
        gemini_model_fast=os.getenv("GEMINI_MODEL_FAST", "gemini-3.8-flash").strip(),
        gemini_model_director=os.getenv("GEMINI_MODEL_DIRECTOR", "gemini-3.1-pro").strip(),
        r2_account_id=os.getenv("R2_ACCOUNT_ID", "").strip(),
        r2_access_key_id=os.getenv("R2_ACCESS_KEY_ID", "").strip(),
        r2_secret_access_key=SecretStr(os.getenv("R2_SECRET_ACCESS_KEY", "").strip()),
        r2_bucket_models=os.getenv("R2_BUCKET_MODELS", "vnfilm-models-mirror").strip(),
        r2_bucket_vault=os.getenv("R2_BUCKET_VAULT", "vnfilm-studio-vault").strip(),
        r2_endpoint_url=os.getenv("R2_ENDPOINT_URL", "").strip(),
        vast_api_key=SecretStr(os.getenv("VAST_API_KEY", "").strip()),
        vast_worker_image=os.getenv("VAST_WORKER_IMAGE", "baokiet/vnfilm-a100-comfy:v1").strip(),
        vast_ssh_private_key_path=os.getenv(
            "VAST_SSH_PRIVATE_KEY_PATH", "~/.ssh/vnfilm_vast_ed25519"
        ).strip(),
        vast_default_disk_gb=int(os.getenv("VAST_DEFAULT_DISK_GB", "250")),
        vast_idle_timeout_min=int(os.getenv("VAST_IDLE_TIMEOUT_MIN", "15")),
        vast_daily_budget_cap_usd=float(os.getenv("VAST_DAILY_BUDGET_CAP_USD", "20.00")),
        vault_aes256_master_key=SecretStr(os.getenv("VAULT_AES256_MASTER_KEY", "").strip()),
    )
