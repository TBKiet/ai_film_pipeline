#!/usr/bin/env bash
# Chạy TRỰC TIẾP trên máy thuê Vast.ai (mạng datacenter >= 800 Mbps)
# để đồng bộ Base Models sạch bản quyền từ HuggingFace thẳng lên Cloudflare R2
# (vnfilm-models-mirror) mà KHÔNG tốn dung lượng ổ cứng hay băng thông máy Mac cá nhân.
set -euo pipefail

DATA_MODELS_DIR="${DATA_MODELS_DIR:-/data/models}"
MANIFEST_PATH="${MANIFEST_PATH:-/opt/vnfilm/models_manifest.json}"
R2_BUCKET_MODELS="${R2_BUCKET_MODELS:-vnfilm-models-mirror}"

: "${R2_ENDPOINT_URL:?Thiếu R2_ENDPOINT_URL}"
: "${R2_ACCESS_KEY_ID:?Thiếu R2_ACCESS_KEY_ID}"
: "${R2_SECRET_ACCESS_KEY:?Thiếu R2_SECRET_ACCESS_KEY}"

export HF_XET_HIGH_PERFORMANCE=1
export RCLONE_CONFIG_R2_TYPE="s3"
export RCLONE_CONFIG_R2_PROVIDER="Cloudflare"
export RCLONE_CONFIG_R2_ACCESS_KEY_ID="${R2_ACCESS_KEY_ID}"
export RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="${R2_SECRET_ACCESS_KEY}"
export RCLONE_CONFIG_R2_ENDPOINT="${R2_ENDPOINT_URL}"
export RCLONE_CONFIG_R2_ACL="private"

echo "[1/2] Đang đọc manifest ${MANIFEST_PATH} và tải Base Models Apache 2.0/MIT vào ${DATA_MODELS_DIR}..."
python3 - <<'PY'
import json
import os
import shutil
from pathlib import Path
from huggingface_hub import hf_hub_download

manifest = json.loads(Path(os.environ.get("MANIFEST_PATH", "/opt/vnfilm/models_manifest.json")).read_text(encoding="utf-8"))
models_root = Path(os.environ.get("DATA_MODELS_DIR", "/data/models"))

for entry in manifest.get("models", []):
    if entry.get("optional_benchmark_only"):
        print(f"[SKIP] Bỏ qua model đối chứng non-commercial: {entry['id']}")
        continue
    target_dir = models_root / entry["local_subdir"]
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / entry["filename"]
    if target_file.exists() and target_file.stat().st_size > 1024 * 1024:
        print(f"[EXISTS] {target_file} ({target_file.stat().st_size / 1e9:.2f} GB)")
        continue
    hf_file = entry.get("hf_filename", entry["filename"])
    print(f"[DOWNLOAD] {entry['id']}: {entry['source_repo']} :: {hf_file}")
    downloaded = Path(
        hf_hub_download(
            repo_id=entry["source_repo"],
            filename=hf_file,
            local_dir=str(target_dir),
        )
    )
    if downloaded.resolve() != target_file.resolve():
        shutil.move(str(downloaded), str(target_file))
        # Dọn thư mục con tạm split_files/ nếu còn rỗng
        split_dir = target_dir / "split_files"
        if split_dir.exists():
            shutil.rmtree(split_dir, ignore_errors=True)
    print(f"[OK] {target_file} ({target_file.stat().st_size / 1e9:.2f} GB)")
PY

echo "[2/2] Đang đẩy Base Models còn thiếu từ ${DATA_MODELS_DIR} lên Cloudflare R2 (r2:${R2_BUCKET_MODELS})..."
rclone copy "${DATA_MODELS_DIR}" "r2:${R2_BUCKET_MODELS}" \
  --ignore-existing \
  --transfers 4 \
  --s3-upload-concurrency 16 \
  --s3-chunk-size 64M \
  --checkers 16 \
  --fast-list \
  --exclude "benchmark_noncommercial/**" \
  --exclude ".cache/**" \
  --stats 15s \
  --stats-one-line

unset RCLONE_CONFIG_R2_ACCESS_KEY_ID RCLONE_CONFIG_R2_SECRET_ACCESS_KEY R2_ACCESS_KEY_ID R2_SECRET_ACCESS_KEY
echo "[OK] Hoàn tất seed Cloudflare R2 (${R2_BUCKET_MODELS})."
