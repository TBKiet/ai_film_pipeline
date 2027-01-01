# PROJECT_RULES.md — Bộ Quy Tắc Kỹ Thuật Bắt Buộc

Tài liệu này là quy chuẩn kỹ thuật chính thức cho kho mã nguồn **Phim Trường AI Việt (`AI_film_pipeline`)**.

**Quy ước mức độ yêu cầu:**
- **MUST / MUST NOT:** Bắt buộc tuân thủ; vi phạm coi là lỗi chặn merge/hoàn thành.
- **SHOULD / SHOULD NOT:** Khuyến nghị mạnh; chỉ bỏ qua khi có lý do kỹ thuật rõ ràng.
- **MAY:** Tùy chọn linh hoạt theo ngữ cảnh.

**Phân loại trạng thái quy tắc:**
- **`[Enforced]`** — Đang được áp dụng trong mã nguồn, cấu hình hoặc test tự động hiện tại.
- **`[Recommended]`** — Cải tiến kỹ thuật nên áp dụng dần khi chạm tới code liên quan.
- **`[Proposed]`** — Đề xuất chưa áp dụng (chưa có tooling/CI cưỡng chế trong repo).

---

## 1. Technology Stack

- `[Enforced]` **Backend MUST** dùng Python `>= 3.11`, FastAPI (`>=0.111`), Pydantic v2 (`>=2.7`), SQLAlchemy 2.0 Async (`>=2.0`), Alembic (`>=1.13`), `asyncpg` (PostgreSQL 16), `aiosqlite` (test), `httpx`, `boto3` (Cloudflare R2 S3-compatible), `cryptography` (AES-256-GCM), `asyncssh` và `ffmpeg`/`ffprobe` (`apps/api/pyproject.toml`).
- `[Enforced]` **Frontend MUST** dùng Next.js 15 (App Router), React 19, TypeScript (`strict: true`, `noImplicitAny: true`), Tailwind CSS v4, Zustand, `@xyflow/react` và `lucide-react`, quản lý gói bằng `pnpm` (`apps/web/package.json`, `apps/web/tsconfig.json`).
- `[Enforced]` **LLM Orchestration MUST** đi qua `LLMProviderAdapter` (`apps/api/modules/llm_director/adapter.py`). Cấu hình mặc định hiện tại là `LLM_PROVIDER="openai"` (`gpt-4.1-mini` / `gpt-4.1`, xem `ADR-009` & `apps/api/config.py`), giữ `GeminiRESTAdapter` làm phương án dự phòng.
- `[Enforced]` **Cloud GPU & Models MUST** chạy trên Vast.ai NVIDIA A100 80GB qua SSH Tunnel với worker image mặc định `baokiet/vnfilm-a100-comfy:v1` (`ADR-013`), ưu tiên Base Models giấy phép thương mại sạch Apache 2.0/MIT (`Wan 2.2 A14B`, `Qwen-Image v1`, `Qwen-Image-Edit-2511`, `InfiniteTalk`, `VieNeu-TTS v3`).
- `[Enforced]` **Weights Non-Commercial MUST NOT** được bật làm mặc định cho luồng sản xuất thương mại: `MMAudio` (`weights_license: CC-BY-NC-4.0`) chỉ chạy khi bật tường minh `sfx_mode="MMAUDIO_NONCOMMERCIAL"` (`ADR-010`); `FLUX.1 [dev]` chỉ dùng đối chứng non-commercial.

---

## 2. Project Structure

- `[Enforced]` Kho mã nguồn **MUST** giữ cấu trúc monorepo hiện tại:
  - `apps/api/` — Backend FastAPI, ORM (`db/`), migrations (`alembic/`), routers (`routers/`), nghiệp vụ chia theo domain (`modules/`), CLI (`cli/`).
  - `apps/web/` — Frontend Next.js App Router (`src/app/(studio)/`, `src/components/`, `src/lib/`, `src/store/`, `src/types/`).
  - `packages/shared-schemas/` — JSON Schemas dùng chung giữa Backend & Frontend (`dag_graph.schema.json`, `dynamic_brief.schema.json`, `edit_segments.schema.json`).
  - `workers/vast-a100-comfy/` — `Dockerfile`, `models_manifest.json`, ComfyUI API `workflows/`, `scripts/`.
  - `seeds/` — Dữ liệu mẫu theo từng chủ đề (`pilot_dien_bien_phu_1954/`, `demo_other_themes/`).
  - `tests/` — Kiểm thử tự động tổ chức theo `sprint0/` → `sprint5/`.
  - `outputs/` — Thư mục lưu toàn bộ file output sinh ra (được `.gitignore` bỏ qua trừ `outputs/.gitkeep`, xem Rule 07).
- `[Enforced]` **MUST NOT** lưu file output (video, ảnh, audio, phụ đề, báo cáo export) ra ngoài repo như `~/Downloads`, `~/Desktop` hay `/tmp`.
- `[Enforced]` File tạm phục vụ nghiên cứu/chạy thử cục bộ **SHOULD** đặt trong `.scratch/` (đã có trong `.gitignore`).

---

## 3. Architecture Principles

- `[Enforced]` **0% Hardcode Chủ Đề (`ADR-003`):** Mã nguồn trong `apps/api/` và `apps/web/src/` **MUST NOT** hardcode tên chủ đề, sự kiện lịch sử, trang phục đặc thù, tên nhân vật hay tên giọng đọc cố định. Mọi cấu hình theo chủ đề **MUST** nằm trong DB/JSON (`themes.brief_schema_json`, `style_packs`, `prompt_ontologies`, `seeds/`).
- `[Enforced]` **Clean-Room Licensing (`ADR-002`):** **MUST NOT** sao chép mã nguồn từ DramaClaw (Elastic 2.0), Moyin Creator (AGPL-3.0) hoặc LosslessCut (GPL-2.0).
- `[Enforced]` **V1 Nội Bộ — Nền Móng Bảo Vệ IP (`ADR-004`):** **MUST NOT** xây dựng SaaS billing/multi-tenant RBAC phức tạp ở V1 khi chưa được yêu cầu, nhưng **MUST** giữ nguyên cờ `is_secret_ip` trên `style_pack_assets` và biên dịch Prompt Ontology + giải mã LoRA 100% ở phía Server.
- `[Enforced]` **DAG Dataflow Thực Thi Độc Lập (`ADR-007`):** Mỗi node trong đồ thị **MUST** tuân theo hợp đồng `Input → Execute → Output → Feed`, hỗ trợ Lazy Upstream, caching theo `input_hash` SHA-256 và lan truyền trạng thái `STALE` theo BFS khi config hoặc dây nối thay đổi.
- `[Enforced]` **Audio-First & Non-Destructive Editing (`ADR-008`, `ADR-010`):** Thời lượng clip video **SHOULD** bám theo độ dài lời dẫn thực đo (`snap_wan_frame_count` dạng `4k+1`). Mọi thao tác cắt dựng trong `edit_projects` **MUST** là không phá hủy (chỉ cập nhật JSON, không ghi đè media gốc).

---

## 4. Module Boundaries

- `[Enforced]` Backend chia thành 11 domain modules độc lập dưới `apps/api/modules/`:
  - `themes_packs` (Theme, StylePack, R2 storage, AES-256 Vault)
  - `dag_engine` (Catalog 13 node types, Validator, Executor, Runners, Live GPU Backend, Persistent Job Queue, Audio Timing)
  - `llm_director` (LLM Adapter, Data-Driven Prompt Compiler, Continuity Bible, Structured QA 6 trục, Vision/Video QA)
  - `script_stage` (Cổng duyệt G0/G1/G2, kiểm định độ dài/nhịp, bridge sang `ShotSeed`, đo `VieNeu-TTS`)
  - `cinematic_editor` (8 loại góc máy, nhịp dựng, motion prompts, chọn chuyển cảnh)
  - `video_qa` (Phân tích temporal OpenCV/NumPy/FFprobe, subtitle QA, unified evaluator)
  - `lip_sync` (Backend lip-sync mặc định `InfiniteTalk` — `ADR-014`)
  - `comfy_client` (ComfyUI Headless HTTP client, upload ảnh/video, workflow loader & bypass node tùy chọn)
  - `vast_ssh` (Vast.ai API client, SSH Tunnel `asyncssh`, RAM-disk orchestrator, GPU VRAM manager)
  - `editor_ffmpeg` (FFprobe I-frames/waveform, Lossless `-c copy`, Smart Cut, Master Render `-14 LUFS`, phụ đề `.SRT`/`.ASS`)
  - `lora_trainer` (Thu thập dataset, sinh config `ai-toolkit`/`musubi-tuner` trỏ output về `/dev/shm/vault_loras`)
- `[Enforced]` **Routers (`apps/api/routers/`) MUST** chỉ làm lớp HTTP/validation/orchestration mỏng, gọi sang `apps/api/modules/` và `apps/api/db/` — **MUST NOT** nhúng logic biên dịch prompt, FFmpeg hay SSH trực tiếp trong router.
- `[Enforced]` **Frontend (`apps/web/`) MUST** giao tiếp với Backend qua `apps/web/src/lib/api.ts` và chia sẻ kiểu dữ liệu qua `apps/web/src/types/studio.ts`; **MUST NOT** chứa logic biên dịch Prompt Ontology bí mật hay đường dẫn LoRA thô.

---

## 5. Naming Conventions

- `[Enforced]` Thuật ngữ domain trong tên biến, bảng DB và API **MUST** nhất quán với [GLOSSARY.md](GLOSSARY.md).
- `[Enforced]` **Python:** `snake_case` cho file, hàm, biến; `PascalCase` cho class/Pydantic schema/ORM model; `UPPER_SNAKE_CASE` cho hằng số và biến môi trường.
- `[Enforced]` **TypeScript / React:** `PascalCase` cho component (`StudioNodeCard.tsx`, `DynamicBriefForm.tsx`); `camelCase` cho hàm, biến, hook (`useStudioStore.ts`); `snake_case` hoặc khớp chính xác payload JSON của API trong `types/studio.ts`.
- `[Enforced]` **Database & API:** Tên bảng số nhiều `snake_case` (`style_pack_assets`, `cost_ledger`); endpoint REST đặt dưới prefix `/api/v1/...` dạng `kebab-case` (`batch-create`, `preview-command`).
- `[Enforced]` **Nhãn hiển thị UI:** 100% tiếng Việt tự nhiên theo ngôn ngữ làm phim (*Cảnh*, *Gói Phong Cách*, *Ảnh Khung Hình*, *Cổng Duyệt*).

---

## 6. Coding Standards

- `[Enforced]` **Python:** Dùng `from __future__ import annotations`, type hints đầy đủ, Pydantic v2 cho schema I/O, SQLAlchemy 2.0 `Mapped[]` / `mapped_column()` cho ORM.
- `[Enforced]` **TypeScript:** Tuân thủ `strict: true` và `noImplicitAny: true` (`apps/web/tsconfig.json`); không dùng `allowJs`.
- `[Enforced]` **UI 2 Chế Độ (Rule 05):** Chế độ Đạo diễn (mặc định) **MUST** ẩn thông số kỹ thuật ComfyUI (`CFG`, `Steps`, `Denoise`, `Sampler`, `Seed`, `Prompt EN`); chỉ hiển thị khi bật Chế độ Kỹ thuật. Mọi form nhập liệu theo chủ đề **MUST** dùng `<DynamicBriefForm />`.
- `[Enforced]` **DAG Typed Ports (Rule 02):** Kết nối dây giữa các node **MUST** kiểm tra khớp `port_type` (5 màu: `text`, `style`, `image`, `video`, `audio`), kiểm tra `data_kind`/`accepted_data_kinds`, kiểm tra `allow_multiple` và chặn chu trình (cycle) ở cả Backend (`validator.py`) và Frontend (`graph/page.tsx`).
- `[Recommended]` Nên giữ hàm ngắn, tách rõ logic thuần (pure function dễ test) khỏi tác vụ I/O (DB, SSH, FFmpeg, HTTP).
- `[Proposed]` Bổ sung cấu hình linter/formatter tự động (`ruff` cho Python và `eslint`/`prettier` cho `apps/web`) vào dự án và CI.

---

## 7. Error Handling

- `[Enforced]` Global exception handler trong `apps/api/main.py` **MUST** chạy `cfg.redact_secrets(str(exc))` trước khi trả `JSONResponse` lỗi 500 để không rò rỉ bí mật.
- `[Enforced]` Lỗi trả ra UI / API **MUST** dùng thông báo tiếng Việt rõ nguyên nhân (ví dụ: thiếu cổng bắt buộc trên node, sai màu cổng, vượt Daily Budget Cap).
- `[Enforced]` Trong `dag_engine`, lỗi ở một nhánh độc lập khi chạy `run-all` **MUST NOT** làm hỏng kết quả của các nhánh độc lập khác; lỗi cục bộ cấp cảnh dùng `PartialNodeExecutionError` để giữ lại các cảnh đã hoàn tất.
- `[Enforced]` `PersistentJobQueue` (`job_queue.py`) **MUST** phân loại lỗi (`classify_error`) để áp dụng chính sách retry hoặc chuyển sang `DEAD_LETTER` kèm `dead_letter_reason`.

---

## 8. Logging and Observability

- `[Enforced]` Mọi chuỗi log hoặc lỗi có thể chứa credential **MUST** đi qua `Settings.redact_secrets()`.
- `[Enforced]` Tiến độ thực thi DAG theo thời gian thực **MUST** phát qua `EpisodeWebSocketHub` (`apps/api/ws_manager.py`) có gắn `seq` tăng dần và hỗ trợ replay qua `?last_seq=<n>`.
- `[Enforced]` Chi phí vận hành thực tế (`GPU_ACTIVE`, `GPU_IDLE`, `GPU_STARTUP`, `GPU_RETRY`, `LLM_API`, `STORAGE_R2`, `POST_CPU`) **MUST** được ghi nhận vào bảng `cost_ledger`.
- `[Enforced]` Tình trạng VRAM của ComfyUI trên A100 được theo dõi qua `GPUMemoryManager` (`GET /api/v1/gpu/vram`) và hỗ trợ tự giải phóng + thử lại 1 lần khi gặp OOM.
- `[Recommended]` Chuyển dần các `print`/log chuỗi rời rạc trong script vận hành sang Python `logging` có cấu trúc.

---

## 9. API Design

- `[Enforced]` Mọi HTTP API **MUST** nằm dưới `/api/v1` (trừ WebSocket `/ws/episodes/{episode_id}`) và định nghĩa Pydantic request/response schemas rõ ràng.
- `[Enforced]` Endpoint trả về `style_pack_assets` **MUST** che giấu `r2_key` khi `is_secret_ip=True`.
- `[Enforced]` Endpoint duyệt cảnh (`PATCH /shots/{id}/approve-*`) khi thay đổi `selected_render_id` **MUST** đánh dấu `STALE` các node hậu duệ và phát sự kiện WebSocket.
- `[Enforced]` Endpoint `GET /api/v1/health` **MUST** luôn sẵn sàng để kiểm tra trạng thái dịch vụ mà không cần gọi mạng ngoài.

---

## 10. Database and Data Management

- `[Enforced]` Mọi thay đổi schema PostgreSQL **MUST** cập nhật `apps/api/db/models.py` và đi kèm Alembic migration trong `apps/api/alembic/versions/` (revision ID **MUST** ngắn hơn 32 ký tự để vừa cột `alembic_version.version_num`).
- `[Enforced]` Migration SQL nhiều câu lệnh chạy qua `asyncpg` **MUST** được tách từng câu lệnh hoặc chạy tương thích với `asyncpg` (tránh lỗi multi-statement trong 1 `execute`).
- `[Enforced]` Cơ sở dữ liệu hiện gồm 16 bảng chuẩn hóa (`themes`, `style_packs`, `style_pack_versions`, `style_pack_assets`, `prompt_ontologies`, `series`, `episodes`, `shots`, `shot_renders`, `tuning_evaluations`, `gpu_instances`, `lora_training_jobs`, `render_jobs`, `edit_projects`, `exports`, `cost_ledger`).
- `[Enforced]` Dữ liệu `style_pack_assets` loại LoRA **MUST** tuân thủ vòng đời `lifecycle_status` (`planned` → `training` → `trained` → `validated`); hệ thống **MUST NOT** nạp LoRA chưa `trained`/`validated` hoặc cho phép đánh dấu `validated` đối với checkpoint mô phỏng.
- `[Enforced]` Cloudflare R2 tuân thủ quy ước 2 bucket: `vnfilm-models-mirror` (Base Models công khai) và `vnfilm-studio-vault` (LoRA mã hóa AES-256, Refs, Renders, Exports).

---

## 11. Security

- `[Enforced]` **Zero Secret Leaks:** **MUST NOT** hardcode, log hoặc commit `.env`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `VAST_API_KEY`, `R2_SECRET_ACCESS_KEY`, `VAULT_AES256_MASTER_KEY`, `*.pem`, `*.key`, `*_ed25519`.
- `[Enforced]` **RAM-Disk LoRA Vault (`ADR-005`):** LoRA thuộc `is_secret_ip=True` **MUST NOT** được ghi xuống ổ cứng vật lý `/data` của máy Vast.ai P2P; **MUST** giải mã AES-256-GCM trong RAM máy điều khiển, stream qua SSH vào `/dev/shm/vault_loras` và chạy `wipe_ramdisk.sh` xóa trắng trước khi `STOP`.
- `[Enforced]` **SSH Tunnel Only:** **MUST NOT** mở public port `8188` của ComfyUI ra Internet; luôn dùng SSH Local Port Forwarding (`127.0.0.1:<local_port> -> 127.0.0.1:8188`).
- `[Enforced]` **Vast.ai Lifecycle (Rule 07):** Agent **MUST** chỉ gọi **`STOP`** sau khi xóa RAM-disk và **MUST NOT** tự ý gọi **`DESTROY`** instance Vast.ai.
- `[Recommended]` `CORSMiddleware` trong `apps/api/main.py` hiện đang đặt `allow_origins=["*"]` cho V1 chạy nội bộ; khi triển khai ra ngoài mạng cục bộ **MUST** giới hạn `allow_origins` theo domain cụ thể.

---

## 12. Performance

- `[Enforced]` **DAG Caching:** Luôn tính `input_hash` (cả cấp node và cấp từng cảnh `shotHash`) để bỏ qua bước gọi GPU khi đầu vào không đổi.
- `[Enforced]` **Gom Pha GPU:** `run-all` và `batch-run` **MUST** gom thứ tự thực thi theo pha (`P0_LLM → P1_IMAGE → P2_VIDEO → P3_AUDIO → P4_FFMPEG`) để hạn chế nạp/xả model liên tục trên GPU.
- `[Enforced]` **Vast.ai Filter & VRAM (`ADR-013`):** Tìm máy A100 **MUST** lọc `gpu_ram >= 80000`, `reliability >= 0.97`, `verified = true`, `disk_space >= 250`, `inet_down >= 800`, `inet_down_cost <= 0.01`, `inet_up_cost <= 0.01`, `ssh_direct = true`. ComfyUI chạy chế độ dynamic VRAM mặc định (KHÔNG gắn `--highvram` gây OOM trên Wan 2.2 14B).
- `[Enforced]` **Auto-Idle Stop & Daily Budget Cap:** Kiểm tra `VAST_DAILY_BUDGET_CAP_USD` trước khi chạy job mới và tự động `STOP` sau `VAST_IDLE_TIMEOUT_MIN` phút rảnh.
- `[Enforced]` **FFmpeg Xuất 2 Chế Độ:** Dùng `LOSSLESS` (`-c copy -avoid_negative_ts make_zero -movflags +faststart`) khi chỉ cắt/nối để hoàn tất trong vài giây; dùng `MASTER_RENDER` (`-14 LUFS`, `48000 Hz` AAC stereo) khi cần LUT/phụ đề/hòa âm.

---

## 13. Testing Requirements

- `[Enforced]` Mọi thay đổi ở Backend **MUST** chạy qua `pytest -c apps/api/pyproject.toml -q -m "not integration"` và đạt 100% pass.
- `[Enforced]` Mọi thay đổi ở Frontend **MUST** chạy qua `cd apps/web && pnpm typecheck` không có lỗi TypeScript.
- `[Enforced]` Tính năng mới hoặc bugfix ở Backend **MUST** đi kèm unit/integration test tương ứng trong `tests/` (dùng in-memory `aiosqlite` và mock/fake adapters để chạy nhanh, không tốn GPU/API tiền thật).
- `[Enforced]` Test gọi model TTS/GPU thật **MUST** gắn marker `@pytest.mark.integration` để không chặn luồng test nhanh mặc định.
- `[Enforced]` Các bài test quét chống hardcode chủ đề (`test_03_zero_hardcode_prompt_compiler.py`, `test_01_batch_factory_10_episodes_and_new_theme.py`, `test_14_*`, `test_15_*`) **MUST** luôn xanh.
- `[Proposed]` Thiết lập test tự động cho Frontend (Vitest/Playwright) và ngưỡng coverage tối thiểu cho Backend trong CI.

---

## 14. Dependency Management

- `[Enforced]` Dependency Backend khai báo tại `apps/api/pyproject.toml`; dependency Frontend khai báo tại `apps/web/package.json` và khóa bằng `apps/web/pnpm-lock.yaml`.
- `[Enforced]` **MUST NOT** thêm thư viện có giấy phép xung đột Clean-Room (GPL, AGPL, Elastic 2.0) vào mã nguồn ứng dụng.
- `[Enforced]` Mọi thay đổi Base Model trên GPU worker **MUST** cập nhật vào `workers/vast-a100-comfy/models_manifest.json` kèm thông tin `code_license`, `weights_license` và `commercial_allowed`.

---

## 15. Git and Version Control

- `[Enforced]` Sau mỗi thay đổi đã kiểm chứng ổn định, **MUST** stage đúng các file liên quan, commit và push lên remote (Rule 07).
- `[Enforced]` **MUST NOT** commit các file bị bỏ qua trong `.gitignore` (`.env`, SSH keys, `*.safetensors`, `*.mp4`, `outputs/*`, `.scratch/`). Ngoại lệ duy nhất được phép theo `.gitignore`: `assets/voice_previews/**/*.mp3` và `outputs/.gitkeep`.
- `[Enforced]` **MUST NOT** chỉnh sửa lịch sử Git (`rebase`, `amend` commit đã push, `push --force`) nếu không có yêu cầu rõ ràng từ chủ dự án.

---

## 16. Documentation Standards

- `[Enforced]` Sau **mỗi lần thay đổi** (code, schema, API, DAG node, workflow, lệnh chạy hoặc rule), agent **MUST** rà soát và cập nhật đồng bộ các tài liệu (`README.md`, `PROJECT_RULES.md`, `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/DEVELOPMENT.md`, `docs/TESTING.md`, `docs/01..08`, `.agents/rules/*`) và bộ nhớ (`.agents/memory/*`) bị ảnh hưởng trước khi commit & push (Rule 06 & Rule 07).
- `[Enforced]` Thay đổi quyết định kiến trúc, tech stack hoặc model mặc định **MUST** ghi thành mục ADR mới trong `.agents/memory/project-context.md` (Rule 06).
- `[Enforced]` Hoàn thành thay đổi có tác động tới trạng thái dự án hoặc cột mốc **MUST** cập nhật `.agents/memory/current-state.md`.
- `[Enforced]` Thay đổi bảng DB hoặc REST/WS API **MUST** đồng bộ với `docs/04-database-and-api-spec.md` và `docs/ARCHITECTURE.md`.
- `[Enforced]` Giữ tách biệt vai trò tài liệu: `AGENTS.md` (cách agent làm việc), `PROJECT_RULES.md` (luật kỹ thuật), `docs/` (kiến trúc, dev, test, spec chi tiết), `.agents/skills/` (quy trình tác vụ chuyên sâu).
