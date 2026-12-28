"""Mã hóa & giải mã AES-256-GCM trong bộ nhớ cho tài sản IP bí mật (LoRA)."""

from __future__ import annotations

import base64
import hashlib
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC_HEADER = b"VNVAULT1"
NONCE_SIZE = 12


class VaultCrypto:
    """Bảo vệ tệp LoRA bí mật trước khi đẩy lên Cloudflare R2 Studio Vault."""

    @staticmethod
    def generate_master_key() -> str:
        """Sinh khóa bí mật AES-256 ngẫu nhiên 32-byte dạng Base64."""
        return base64.b64encode(os.urandom(32)).decode("ascii")

    def __init__(self, master_key_b64: str) -> None:
        raw_key = base64.b64decode(master_key_b64.strip())
        if len(raw_key) != 32:
            raise ValueError(
                f"VAULT_AES256_MASTER_KEY phải giải mã ra đúng 32 bytes (nhận được {len(raw_key)} bytes)."
            )
        self._aesgcm = AESGCM(raw_key)

    def encrypt_bytes(self, plaintext: bytes, aad: bytes = b"") -> bytes:
        """Mã hóa AES-256-GCM trả về [VNVAULT1][12-byte nonce][ciphertext+tag]."""
        nonce = os.urandom(NONCE_SIZE)
        ciphertext = self._aesgcm.encrypt(nonce, plaintext, aad or None)
        return MAGIC_HEADER + nonce + ciphertext

    def decrypt_bytes(self, payload: bytes, aad: bytes = b"") -> bytes:
        """Giải mã payload trong bộ nhớ, xác thực header & GCM tag."""
        min_len = len(MAGIC_HEADER) + NONCE_SIZE + 16
        if len(payload) < min_len or not payload.startswith(MAGIC_HEADER):
            raise ValueError("Payload Vault không hợp lệ hoặc sai định dạng header VNVAULT1.")
        nonce = payload[len(MAGIC_HEADER) : len(MAGIC_HEADER) + NONCE_SIZE]
        ciphertext = payload[len(MAGIC_HEADER) + NONCE_SIZE :]
        return self._aesgcm.decrypt(nonce, ciphertext, aad or None)

    @staticmethod
    def sha256_hex(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()
