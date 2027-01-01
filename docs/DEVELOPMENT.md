# Hướng Dẫn Phát Triển (Development Guide)

Tài liệu này tổng hợp quy trình cài đặt, cấu hình và các lệnh phát triển đã được **xác minh trực tiếp từ cấu hình hiện tại của repo** (`apps/api/pyproject.toml`, `apps/api/alembic.ini`, `apps/api/config.py`, `apps/web/package.json`, `.env.example`).

---

## 1. Yêu Cầu Môi Trường

- **Python:** `>= 3.11` (xem `apps/api/pyproject.toml`).
- **Node.js & pnpm:** Node.js tương thích Next.js 15 / React 19 và `pnpm` (khóa bằng `apps/web/pnpm-lock.yaml`).
- **PostgreSQL 16:** Phục vụ vận hành Backend thật (`DATABASE_URL`). Lưu ý: bộ unit/e2e test Backend dùng `aiosqlite` in-memory nên không cần PostgreSQL đang chạy.
- **FFmpeg & FFprobe:** Bắt buộc cài sẵn trong `PATH` cho module `editor_ffmpeg`, `video_qa` và `vision_video_qa`.

---

## 2. Cài Đặt Dependencies

Từ thư mục gốc repo:

```bash
# 1. Cài đặt Backend API + dev dependencies (pytest, pytest-asyncio)
pip install -e "./apps/api[dev]"

# 2. Cài đặt Frontend Studio
cd apps/web && pnpm install
```

---

## 3. Cấu Hình Biến Môi Trường (`.env`)

Khởi tạo nhanh bằng script wizard tương tác (tạo khóa SSH `ed25519`, sinh khóa AES-256 và ghi `.env` theo mẫu `.env.example`):

```bash
./scripts/setup-env-wizard.sh
```

Hoặc sao chép `.env.example` sang `.env` và điền giá trị. Toàn bộ biến được đọc tại `apps/api/config.py`:

| Nhóm | Biến môi trường | Mặc định / Ghi chú |
| :--- | :--- | :--- |
| **Database & Queue** | `DATABASE_URL`, `REDIS_URL` | `postgresql+asyncpg://postgres:postgres@localhost:5432/vnfilm_studio`, `redis://localhost:6379/0` |
| **LLM Provider** | `LLM_PROVIDER`, `OPENAI_API_KEY`, `OPENAI_MODEL_FAST`, `OPENAI_MODEL_DIRECTOR` | Mặc định `openai` (`gpt-4.1-mini` / `gpt-4.1`). Dự phòng: `GEMINI_API_KEY`, `GEMINI_MODEL_FAST`, `GEMINI_MODEL_DIRECTOR`. |
| **Cloudflare R2** | `R2_ACCOUNT_ID`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_MODELS`, `R2_BUCKET_VAULT`, `R2_ENDPOINT_URL` | 2 buckets: `vnfilm-models-mirror` và `vnfilm-studio-vault`. |
| **Vast.ai A100 SSH** | `VAST_API_KEY`, `VAST_WORKER_IMAGE`, `VAST_SSH_PRIVATE_KEY_PATH`, `VAST_DEFAULT_DISK_GB`, `VAST_IDLE_TIMEOUT_MIN`, `VAST_DAILY_BUDGET_CAP_USD` | Worker image mặc định `baokiet/vnfilm-a100-comfy:v1`, disk `250`, idle `15` phút, budget cap `$20.00`. |
| **IP Vault** | `VAULT_AES256_MASTER_KEY` | Khóa AES-256 giải mã LoRA vào RAM-disk `/dev/shm/vault_loras`. |
| **Script Stage** *(tùy chọn, trong `config.py`)* | `USE_SCRIPT_STAGE`, `SCRIPT_EPISODES_DIR`, `SCRIPT_MIN_TOTAL_WORDS`, `SCRIPT_MAX_TOTAL_WORDS`, `SCRIPT_MAX_WORDS_PER_SCENE`, `SCRIPT_MAX_SCENE_SEC`, `SCRIPT_MAX_TOTAL_SEC`, `VNFILM_VIENEU_PYTHON` | `USE_SCRIPT_STAGE=false` mặc định; giới hạn mặc định `0..45` từ, `<=12` từ/cảnh, `5.0s`/cảnh, `20.0s`/tập. |

> **An toàn bí mật:** Tuyệt đối không commit `.env`, SSH private keys hay in API keys ra log.

---

## 4. Database Migration & Seed Dữ Liệu

Chạy Alembic từ thư mục gốc repo (vì `apps/api/alembic.ini` cấu hình `script_location = apps/api/alembic` và `prepend_sys_path = .`):

```bash
# Nâng cấp schema PostgreSQL 16 lên phiên bản mới nhất (head)
alembic -c apps/api/alembic.ini upgrade head

# Kiểm tra trạng thái revision hiện tại
alembic -c apps/api/alembic.ini current

# Nạp dữ liệu mẫu đa chủ đề (idempotent, 0% hardcode)
python3 -m apps.api.db.seed
```

---

## 5. Chạy Local

### Backend API (FastAPI — port `8000`)

Từ thư mục gốc repo:

```bash
uvicorn apps.api.main:app --reload --port 8000
```

Kiểm tra nhanh trạng thái dịch vụ:

```bash
curl http://127.0.0.1:8000/api/v1/health
```

### Frontend Studio (Next.js 15 — port `3000`)

```bash
cd apps/web && pnpm dev
```

Mở trình duyệt tại `http://localhost:3000` (các route chính: `/brief`, `/graph`, `/review`, `/editor`, `/lab`, `/assets`, `/batch`).

---

## 6. Build, Type Checking, Linting & Testing

### Lệnh đã xác minh trong repo

| Tác vụ | Lệnh thực thi | Phạm vi |
| :--- | :--- | :--- |
| **Chạy unit & e2e test Backend** | `pytest -c apps/api/pyproject.toml -q -m "not integration"` | 104 tests (không gọi TTS/GPU thật) |
| **Chạy 1 file test cụ thể** | `pytest -c apps/api/pyproject.toml -q tests/sprint0/test_01_security_and_vast_filters.py` | Kiểm tra nhanh 1 module |
| **Typecheck Frontend** | `cd apps/web && pnpm typecheck` | `tsc --noEmit` (`strict: true`) |
| **Build production Frontend** | `cd apps/web && pnpm build` | Next.js production build |
| **Chạy bản build Frontend** | `cd apps/web && pnpm start` | Serve Next.js trên port `3000` |

### Linting & Formatting (Trạng thái hiện tại)

- **Chưa cấu hình trong repo:** Hiện tại `apps/api/pyproject.toml` chưa khai báo `ruff`/`flake8`/`black`/`mypy` và `apps/web/package.json` chưa có script `lint` hay `format`.
- Khi sửa code, tuân thủ các tiêu chuẩn mã nguồn tại [PROJECT_RULES.md](../PROJECT_RULES.md) và đảm bảo `pnpm typecheck` + `pytest` đều xanh.

---

## 7. Gỡ Lỗi (Debugging)

- **FastAPI lỗi 500 hoặc sai contract:** Kiểm tra log `uvicorn`; lưu ý global exception handler tự che bí mật bằng `Settings.redact_secrets()`.
- **DAG Node không chạy hoặc luôn `STALE`:** Kiểm tra `input_hash` và `external_context` trong `apps/api/modules/dag_engine/executor.py`, cũng như quy tắc `port_type` / `data_kind` trong `catalog.py` & `validator.py`.
- **Lỗi WebSocket mất sự kiện khi reconnect:** Kiểm tra `last_seq` query param tại `/ws/episodes/{episode_id}` (`apps/api/ws_manager.py` & `apps/web/src/lib/api.ts`).
- **Lỗi FFmpeg / phụ đề / AV-sync:** Dùng `POST /api/v1/episodes/{id}/editor/preview-command` để xem chính xác lệnh FFmpeg sinh ra và kiểm tra kết quả phân tích của `apps/api/modules/video_qa/temporal_analyzer.py`.
- **Lỗi Vast.ai SSH / ComfyUI VRAM:** Kiểm tra `GET /api/v1/gpu/vram`, đảm bảo ComfyUI không bật `--highvram`, và luôn gọi `STOP` (không `DESTROY`) sau khi dọn `/dev/shm/vault_loras`.

---

## 8. Quy Trình Phát Triển Phổ Biến

1. **Thêm chủ đề (Theme) / Gói Phong Cách (Style Pack) mới:** Tạo bộ JSON trong `seeds/demo_other_themes/<slug>/` hoặc tạo qua UI `/lab` (`ThemePackCreatorModal.tsx`) — **không sửa code**.
2. **Thay đổi DB Schema:** Sửa `apps/api/db/models.py` → tạo migration mới trong `apps/api/alembic/versions/` (revision ID `< 32` ký tự) → chạy `alembic -c apps/api/alembic.ini upgrade head` → cập nhật `docs/04-database-and-api-spec.md`.
3. **Thay đổi DAG Node:** Cập nhật đồng bộ `apps/api/modules/dag_engine/catalog.py`, `validator.py`, `runners.py`, `packages/shared-schemas/dag_graph.schema.json`, `apps/web/src/types/studio.ts` và `StudioNodeCard.tsx`.
4. **Lưu output chạy thử:** Lưu mọi video/ảnh/audio xuất ra vào thư mục `outputs/<project_or_episode>/` trong repo (xem Rule 07).
