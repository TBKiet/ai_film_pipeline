#!/usr/bin/env bash
set -euo pipefail

COMFYUI_DIR="${COMFYUI_DIR:-/opt/ComfyUI}"
DATA_MODELS_DIR="${DATA_MODELS_DIR:-/data/models}"
VAULT_RAMDISK_DIR="${VAULT_RAMDISK_DIR:-/dev/shm/vault_loras}"

# Bắt buộc xác minh /dev/shm là tmpfs (RAM thật), tuyệt đối không ghi LoRA bí mật xuống đĩa vật lý P2P
if ! mount | grep -E " on /dev/shm type tmpfs " >/dev/null 2>&1; then
  echo "[LỖI] /dev/shm không phải phân vùng tmpfs RAM! Từ chối gắn RAM-Disk Vault." >&2
  exit 1
fi

mkdir -p "${VAULT_RAMDISK_DIR}"
chmod 700 "${VAULT_RAMDISK_DIR}"

mkdir -p \
  "${DATA_MODELS_DIR}/diffusion_models" \
  "${DATA_MODELS_DIR}/base_loras" \
  "${DATA_MODELS_DIR}/text_encoders" \
  "${DATA_MODELS_DIR}/clip_vision" \
  "${DATA_MODELS_DIR}/vae" \
  "${DATA_MODELS_DIR}/audio/vieneu_tts_v3" \
  "${DATA_MODELS_DIR}/audio/mmaudio"

cat > "${COMFYUI_DIR}/extra_model_paths.yaml" <<YAML
vnfilm_vault:
  base_path: /
  # DUY NHẤT RAM-Disk chứa LoRA IP bí mật giải mã tạm (0 byte ghi xuống /data)
  loras: ${VAULT_RAMDISK_DIR}

vnfilm_base_models:
  base_path: ${DATA_MODELS_DIR}
  diffusion_models: diffusion_models
  unet: diffusion_models
  loras: base_loras
  text_encoders: text_encoders
  clip: text_encoders
  clip_vision: clip_vision
  vae: vae
YAML

echo "[OK] Đã gắn RAM-Disk Vault tại ${VAULT_RAMDISK_DIR} (mode 700) và cập nhật extra_model_paths.yaml."
