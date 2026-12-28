#!/usr/bin/env bash
set -euo pipefail

COMFYUI_DIR="${COMFYUI_DIR:-/opt/ComfyUI}"
DATA_MODELS_DIR="${DATA_MODELS_DIR:-/data/models}"
R2_BUCKET_MODELS="${R2_BUCKET_MODELS:-vnfilm-models-mirror}"

# Dùng biến môi trường tạm cho rclone (không lưu credential R2 thành file cấu hình xuống ổ /data)
: "${R2_ENDPOINT_URL:?Thiếu R2_ENDPOINT_URL}"
: "${R2_ACCESS_KEY_ID:?Thiếu R2_ACCESS_KEY_ID}"
: "${R2_SECRET_ACCESS_KEY:?Thiếu R2_SECRET_ACCESS_KEY}"

export RCLONE_CONFIG_R2_TYPE="s3"
export RCLONE_CONFIG_R2_PROVIDER="Cloudflare"
export RCLONE_CONFIG_R2_ACCESS_KEY_ID="${R2_ACCESS_KEY_ID}"
export RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="${R2_SECRET_ACCESS_KEY}"
export RCLONE_CONFIG_R2_ENDPOINT="${R2_ENDPOINT_URL}"
export RCLONE_CONFIG_R2_ACL="private"

echo "[1/3] Đang gắn RAM-Disk Vault (/dev/shm/vault_loras)..."
/opt/vnfilm/scripts/setup_ramdisk.sh

echo "[2/3] Đang kéo Base Models từ Cloudflare R2 (${R2_BUCKET_MODELS}) về ${DATA_MODELS_DIR}..."
start_ts=$(date +%s)
rclone copy "r2:${R2_BUCKET_MODELS}" "${DATA_MODELS_DIR}" \
  --transfers 16 \
  --checkers 16 \
  --fast-list \
  --exclude "benchmark_noncommercial/**" \
  --stats 15s
end_ts=$(date +%s)
echo "[OK] Đồng bộ Base Models xong trong $((end_ts - start_ts)) giây."

# Xóa credential khỏi môi trường trước khi khởi động tiến trình ComfyUI
unset RCLONE_CONFIG_R2_ACCESS_KEY_ID RCLONE_CONFIG_R2_SECRET_ACCESS_KEY R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY

trap '/opt/vnfilm/scripts/wipe_ramdisk.sh || true' EXIT INT TERM

echo "[3/3] Khởi chạy ComfyUI Headless nội bộ tại 127.0.0.1:8188 (--highvram Zero-Swap)..."
python "${COMFYUI_DIR}/main.py" \
  --listen 127.0.0.1 \
  --port 8188 \
  --highvram \
  --disable-auto-launch \
  --extra-model-paths-config "${COMFYUI_DIR}/extra_model_paths.yaml"
