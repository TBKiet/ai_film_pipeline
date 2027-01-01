# Hướng Dẫn Kiểm Thử (Testing Guide)

Tài liệu này mô tả hệ thống kiểm thử thực tế hiện có trong kho mã nguồn **Phim Trường AI Việt**.

---

## 1. Framework & Cấu Hình Kiểm Thử

- **Backend:** `pytest` (`>=8.0`) + `pytest-asyncio` (`>=0.23`), cấu hình tập trung tại `apps/api/pyproject.toml`:
  ```toml
  [tool.pytest.ini_options]
  testpaths = ["../../tests"]
  pythonpath = ["../.."]
  asyncio_mode = "auto"
  markers = ["integration: integration tests calling real local TTS models"]
  ```
- **Frontend:** Chưa cài đặt framework unit/e2e test (chưa có Jest/Vitest/Playwright trong `apps/web/package.json`); hiện xác minh bằng TypeScript strict type-checking (`pnpm typecheck`) và Next.js production build (`pnpm build`).

---

## 2. Tổ Chức Bộ Test (`tests/`)

Hiện có **29 file test** với **105 test cases** (104 test chạy nhanh không phụ thuộc model thật + 1 integration test gắn marker `@pytest.mark.integration`), tổ chức theo các cột mốc Sprint:

| Thư mục | Số file | Trọng tâm kiểm thử |
| :--- | :---: | :--- |
| `tests/sprint0/` | 7 | Bảo mật secrets & bộ lọc Vast.ai, `models_manifest.json`, chống hardcode Prompt Compiler, AES-256 Vault + RAM-disk + ComfyUI workflows, OpenAI adapter, Dataset collector, FFmpeg Lossless & Master E2E. |
| `tests/sprint1/` | 3 | DAG Validator & BFS `STALE`, API E2E (DAG + Editor + WebSocket), Vast.ai Orchestrator + RAM-disk + Auto-Idle Stop. |
| `tests/sprint3/` | 1 | LosslessCut waveform peaks, `SMART_CUT`, và Editor API. |
| `tests/sprint4/` | 1 | Phòng Lab tinh chỉnh: Ontology CRUD, Evaluation, LoRA jobs & promote `GOLDEN`. |
| `tests/sprint5/` | 17 | Batch Factory 10–20 tập & tạo Theme mới 0% hardcode, Live Studio GPU backend, DAG audit fixes, ComfyUI upload/bypass & Graph UX, R2 Ref + Assets Hub, Wave 1 (MMAudio license, Audio-First, LoRA lifecycle, `cost_ledger`), Wave 2 (Continuity Bible, Structured QA 6 trục, Ref anchor, Wan CFG, hậu kỳ 1080p/32fps), Wave 3 (Persistent Job Queue, WS `seq` replay, VRAM OOM recovery), `script_stage` (unit + 1 TTS integration test), FFmpeg transitions, `cinematic_editor` & `video_qa`, Lip-Sync & `InfiniteTalk` default. |

---

## 3. Lệnh Chạy Kiểm Thử (Đã Xác Minh)

Luôn truyền `-c apps/api/pyproject.toml` khi chạy `pytest` từ thư mục gốc repo để đảm bảo `pythonpath` nhận đúng package `apps`:

```bash
# Chạy toàn bộ bộ test nhanh (104 tests, bỏ qua integration gọi TTS thật)
pytest -c apps/api/pyproject.toml -q -m "not integration"

# Chạy một file test cụ thể
pytest -c apps/api/pyproject.toml -q tests/sprint0/test_01_security_and_vast_filters.py

# Chạy một test case cụ thể theo tên
pytest -c apps/api/pyproject.toml -q -k "zero_hardcode"

# Chạy integration test gọi VieNeu-TTS local thật (chỉ chạy khi môi trường có VieNeu-TTS)
pytest -c apps/api/pyproject.toml -q -m "integration"
```

Kiểm tra tĩnh phía Frontend:

```bash
cd apps/web && pnpm typecheck
```

---

## 4. Quy Ước Viết Unit Test & API E2E Test

- **Cô lập Database:** Các test API và DAG sử dụng SQLite in-memory qua `aiosqlite` (`sqlite+aiosqlite:///:memory:`) cùng `create_app(..., auto_create_schema=True)` và `httpx.AsyncClient` / `ASGITransport` để chạy nhanh trong vài giây mà không cần PostgreSQL.
- **Cô lập Cloud GPU & LLM:** Truyền `llm_adapter` giả lập và `gpu_backend` giả lập vào `create_app(...)` hoặc `DAGNodeRunners(...)` — tuyệt đối không gọi Vast.ai, Cloudflare R2 hay OpenAI/Gemini tiêu tiền thật trong unit test.
- **Kiểm tra FFmpeg thật cục bộ:** Các test cho `editor_ffmpeg` và `video_qa` tự sinh video/audio tổng hợp bằng `ffmpeg` trong `tmp_path` (`pytest` fixture) rồi xác minh bằng `ffprobe` / OpenCV.
- **Kiểm thử 0% Hardcode Chủ Đề:** Các bài test quét mã nguồn (`test_03_zero_hardcode_prompt_compiler.py`, `test_01_batch_factory_10_episodes_and_new_theme.py`, `test_14_v6_continuity_voice_and_lipsync.py`, `test_15_infinitetalk_default_and_workflow.py`) đảm bảo không có từ khóa chủ đề, nhân vật hay tên giọng đọc cố định lọt vào `apps/api/` hoặc `apps/web/src/`.

---

## 5. Integration & End-to-End Testing

- **Local Integration Test (`@pytest.mark.integration`):** `tests/sprint5/test_10_script_stage_tts_integration.py` gọi trực tiếp mô hình `VieNeu-TTS` cục bộ để đo độ dài audio thực.
- **API E2E (In-Process):** `tests/sprint1/test_02_api_e2e_dag_editor_ws.py` và các bài test trong `tests/sprint5/` kiểm thử toàn luồng từ tạo Theme/StylePack/Episode → chạy DAG → Cổng Duyệt → Editor Export → WebSocket events.
- **Benchmark 20 tập:** `scripts/benchmark_production_20ep.py` (được bao phủ trong `tests/sprint5/test_08_wave3_reliability_ws_vram_and_20ep.py`) kiểm chứng độ ổn định hàng đợi, partial shot reuse, STALE isolation và OOM recovery.

---

## 6. Coverage & Hạn Chế Hiện Tại

- **Coverage:** Repo hiện **chưa** cài `pytest-cov` và chưa đặt ngưỡng coverage tối thiểu bắt buộc.
- **Hạn chế đã biết:**
  - Chưa có CI/CD tự động (`.github/workflows/` chưa tồn tại).
  - Chưa có unit test hoặc E2E browser test tự động cho Frontend (`apps/web`).
  - Các bài test `editor_ffmpeg` / `video_qa` yêu cầu máy chạy test có sẵn `ffmpeg` và `ffprobe` trong `PATH`.
  - Việc kiểm chứng migration trên PostgreSQL 16 thật (như `asyncpg` multi-statement) hiện thực hiện thủ công bằng `alembic -c apps/api/alembic.ini upgrade head` chứ chưa chạy tự động trong `pytest` mặc định.
