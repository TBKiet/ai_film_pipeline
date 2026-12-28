#!/usr/bin/env bash
set -euo pipefail

VAULT_RAMDISK_DIR="${VAULT_RAMDISK_DIR:-/dev/shm/vault_loras}"

if [[ -d "${VAULT_RAMDISK_DIR}" ]]; then
  if command -v shred >/dev/null 2>&1; then
    find "${VAULT_RAMDISK_DIR}" -type f -exec shred -u -n 1 {} + 2>/dev/null || true
  fi
  rm -rf "${VAULT_RAMDISK_DIR:?}"/*
  remaining=$(find "${VAULT_RAMDISK_DIR}" -type f | wc -l | tr -d ' ')
  if [[ "${remaining}" != "0" ]]; then
    echo "[LỖI] Vẫn còn ${remaining} tệp trong ${VAULT_RAMDISK_DIR}!" >&2
    exit 1
  fi
fi

echo "[OK] Đã xóa sạch RAM-Disk Vault (${VAULT_RAMDISK_DIR}: 0 tệp còn lại)."
