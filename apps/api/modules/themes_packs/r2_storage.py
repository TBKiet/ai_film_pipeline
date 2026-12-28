"""Wrapper Cloudflare R2 (S3-compatible, Egress $0) cho 2 bucket chuẩn."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from apps.api.config import Settings
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto


def load_models_manifest(manifest_path: Path) -> dict[str, Any]:
    """Đọc danh mục Base Models sạch bản quyền cho bucket vnfilm-models-mirror."""
    return json.loads(manifest_path.read_text(encoding="utf-8"))


class R2StorageClient:
    """Quản lý Models Mirror & Studio Vault trên Cloudflare R2."""

    def __init__(self, settings: Settings, s3_client: Any | None = None) -> None:
        self.settings = settings
        self.models_bucket = settings.r2_bucket_models
        self.vault_bucket = settings.r2_bucket_vault
        if s3_client is not None:
            self._s3 = s3_client
        else:
            if not settings.has_r2:
                raise RuntimeError("Thiếu thông tin cấu hình Cloudflare R2 trong .env.")
            self._s3 = boto3.client(
                "s3",
                endpoint_url=settings.resolved_r2_endpoint,
                aws_access_key_id=settings.r2_access_key_id,
                aws_secret_access_key=settings.r2_secret_access_key.get_secret_value(),
                region_name="auto",
                config=Config(signature_version="s3v4"),
            )

    def ensure_bucket_exists(self, bucket_name: str) -> str:
        """Kiểm tra bucket tồn tại; nếu 404/NoSuchBucket thì tự tạo mới."""
        try:
            self._s3.head_bucket(Bucket=bucket_name)
            return "exists"
        except ClientError as exc:
            code = str(exc.response.get("Error", {}).get("Code", ""))
            status = int(exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode", 0))
            if code in ("404", "NoSuchBucket", "NotFound") or status == 404:
                try:
                    self._s3.create_bucket(Bucket=bucket_name)
                    return "created"
                except ClientError as create_exc:
                    create_code = str(create_exc.response.get("Error", {}).get("Code", ""))
                    if create_code in ("403", "AccessDenied"):
                        raise PermissionError(
                            f"Bucket '{bucket_name}' chưa tồn tại và R2 API Token hiện tại không có quyền tạo bucket (Admin Read & Write)."
                        ) from create_exc
                    raise
            raise

    def smoke_test_bucket(self, bucket_name: str) -> dict[str, Any]:
        """Đảm bảo bucket tồn tại, ghi/đọc đối chiếu và xóa tệp kiểm thử nhỏ."""
        bucket_state = self.ensure_bucket_exists(bucket_name)
        probe_key = f"_smoke_check/{uuid.uuid4().hex}.txt"
        probe_body = b"vnfilm-r2-smoke-ok"
        self._s3.put_object(Bucket=bucket_name, Key=probe_key, Body=probe_body)
        resp = self._s3.get_object(Bucket=bucket_name, Key=probe_key)
        fetched = resp["Body"].read()
        self._s3.delete_object(Bucket=bucket_name, Key=probe_key)
        return {
            "bucket": bucket_name,
            "bucket_state": bucket_state,
            "ok": fetched == probe_body,
            "probe_key_deleted": True,
        }

    def list_bucket_keys(self, bucket_name: str, prefix: str = "") -> set[str]:
        keys: set[str] = set()
        token: str | None = None
        while True:
            kwargs: dict[str, Any] = {"Bucket": bucket_name, "Prefix": prefix}
            if token:
                kwargs["ContinuationToken"] = token
            resp = self._s3.list_objects_v2(**kwargs)
            for obj in resp.get("Contents", []):
                keys.add(obj["Key"])
            if not resp.get("IsTruncated"):
                break
            token = resp.get("NextContinuationToken")
        return keys

    def verify_models_mirror(
        self, manifest_path: Path, include_noncommercial: bool = False
    ) -> dict[str, Any]:
        """Đối chiếu các Base Models bắt buộc đã có đủ trên bucket Models Mirror chưa."""
        manifest = load_models_manifest(manifest_path)
        existing_keys = self.list_bucket_keys(self.models_bucket)
        present: list[str] = []
        missing: list[str] = []
        for entry in manifest.get("models", []):
            if entry.get("optional_benchmark_only") and not include_noncommercial:
                continue
            r2_key = f"{entry['r2_prefix'].rstrip('/')}/{entry['filename']}"
            if r2_key in existing_keys:
                present.append(r2_key)
            else:
                missing.append(r2_key)
        return {
            "bucket": self.models_bucket,
            "present": present,
            "missing": missing,
            "ready": len(missing) == 0,
        }

    def upload_file(self, bucket_name: str, r2_key: str, local_path: Path) -> str:
        self._s3.upload_file(str(local_path), bucket_name, r2_key)
        return r2_key

    def download_file(self, bucket_name: str, r2_key: str, local_path: Path) -> Path:
        local_path.parent.mkdir(parents=True, exist_ok=True)
        self._s3.download_file(bucket_name, r2_key, str(local_path))
        return local_path

    def upload_encrypted_lora(
        self, r2_key: str, plaintext_bytes: bytes, crypto: VaultCrypto
    ) -> dict[str, Any]:
        """Mã hóa AES-256-GCM trong RAM trước khi đẩy LoRA lên Studio Vault."""
        encrypted = crypto.encrypt_bytes(plaintext_bytes, aad=r2_key.encode("utf-8"))
        sha256_plain = crypto.sha256_hex(plaintext_bytes)
        self._s3.put_object(Bucket=self.vault_bucket, Key=r2_key, Body=encrypted)
        return {
            "bucket": self.vault_bucket,
            "r2_key": r2_key,
            "encrypted_size_bytes": len(encrypted),
            "plain_sha256": sha256_plain,
        }

    def download_decrypted_lora(self, r2_key: str, crypto: VaultCrypto) -> bytes:
        """Tải và giải mã LoRA 100% trong RAM để stream thẳng vào /dev/shm/vault_loras."""
        resp = self._s3.get_object(Bucket=self.vault_bucket, Key=r2_key)
        encrypted = resp["Body"].read()
        return crypto.decrypt_bytes(encrypted, aad=r2_key.encode("utf-8"))

    def create_presigned_url(
        self, r2_key: str, bucket_name: str | None = None, expires_in_sec: int = 3600
    ) -> str:
        return self._s3.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket_name or self.vault_bucket, "Key": r2_key},
            ExpiresIn=expires_in_sec,
        )
