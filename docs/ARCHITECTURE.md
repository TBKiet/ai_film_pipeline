# Kiến Trúc Hệ Thống — Phim Trường AI Việt

Tài liệu này mô tả **kiến trúc thực tế hiện có trong mã nguồn** của dự án **Phim Trường AI Việt (`AI_film_pipeline`)**. Các đặc tả thiết kế chuyên sâu theo từng phân hệ vẫn được lưu tại `docs/01` → `docs/08` (xem mục [Tài liệu tham chiếu](#8-tài-liệu-tham-chiếu)).

---

## 1. Tổng Quan Hệ Thống

Phim Trường AI Việt là nền tảng sản xuất phim ngắn AI nhiều tập (**15–20 giây/tập**, chuẩn 9:16 & 16:9) hoàn toàn data-driven (**0% hardcode chủ đề**). Hệ thống kết hợp:
1. **Web Studio 100% tiếng Việt (`apps/web`)**: 7 màn hình làm việc (Kịch Bản, Bảng Luồng Node Graph, Cổng Duyệt 1–2, Phòng Cắt Dựng kiểu LosslessCut, Phong Cách & Lab, Kho Tài Nguyên, Sản Xuất Lô).
2. **Backend Orchestrator (`apps/api`)**: FastAPI bất đồng bộ quản lý PostgreSQL 16 (16 bảng), DAG Dataflow Engine (13 loại node), Persistent Job Queue, WebSocket Replay Hub, FFmpeg Editor & Deterministic Video QA.
3. **Cloud GPU Worker (`workers/vast-a100-comfy`)**: Chạy ComfyUI Headless trên Vast.ai NVIDIA A100 80GB qua SSH Tunnel, đồng bộ Base Models từ Cloudflare R2 và nạp LoRA bí mật độc quyền vào RAM-disk `/dev/shm/vault_loras`.

---

## 2. Kiến Trúc Cấp Cao

```mermaid
flowchart TB
    subgraph Client["Frontend — Next.js 15 Studio (apps/web)"]
        UI_Graph["Bảng Luồng Node Graph (@xyflow/react)"]
        UI_Editor["Phòng Cắt Dựng (LosslessCut Web UI)"]
        UI_Studio["Kịch Bản / Cổng Duyệt / Lab / Assets / Batch"]
        Store["Zustand Store + WS Client (last_seq replay)"]
    end

    subgraph Backend["Backend Orchestrator — FastAPI (apps/api)"]
        Routers["REST API /api/v1 (6 routers) + WS /ws/episodes/{id}"]
        DAG["DAG Dataflow Engine (13 node types + PersistentJobQueue)"]
        Director["LLM Director & Script Stage (Prompt Compiler, Continuity, QA)"]
        Media["Cinematic Editor + Video QA (OpenCV/FFprobe) + FFmpeg Assembler"]
        LipSync["Lip-Sync Backend (InfiniteTalk)"]
        Vault["Themes/Packs + AES-256-GCM Vault + R2 Client"]
        VastOrch["Vast.ai SSH Orchestrator + GPU VRAM Manager"]
    end

    subgraph Data["Lưu Trữ & Hàng Đợi"]
        PG[("PostgreSQL 16 (16 tables, Alembic)")]
        R2_Models[("Cloudflare R2: vnfilm-models-mirror")]
        R2_Vault[("Cloudflare R2: vnfilm-studio-vault")]
        LocalOut[("Local outputs/ & .scratch/")]
    end

    subgraph External["Dịch Vụ Ngoài & Cloud GPU"]
        LLM["OpenAI API (mặc định) / Gemini API (dự phòng)"]
        VastAPI["Vast.ai Control API"]
        subgraph A100["Vast.ai NVIDIA A100 80GB (SSH Tunnel 127.0.0.1:8188)"]
            Comfy["ComfyUI Headless (Qwen-Image, Wan 2.2, InfiniteTalk, VieNeu-TTS)"]
            RAMDisk["RAM-Disk /dev/shm/vault_loras (0 byte trên disk)"]
        end
    end

    UI_Graph & UI_Editor & UI_Studio --> Store
    Store -->|REST / WS| Routers
    Routers --> DAG & Media & Vault & VastOrch
    DAG --> Director & Media & LipSync & VastOrch
    Director --> LLM
    DAG & Routers --> PG
    Vault --> R2_Vault
    VastOrch --> VastAPI
    VastOrch -->|SSH Tunnel + Stream AES-decrypted LoRA| A100
    R2_Models -->|rclone multi-thread, Egress $0| Comfy
    Media --> LocalOut
```

---

## 3. Các Thành Phần Chính & Trách Nhiệm

### 3.1. Backend (`apps/api/`)

| Thành phần | Đường dẫn | Trách nhiệm chính |
| :--- | :--- | :--- |
| **App Factory & WS Hub** | `apps/api/main.py`, `ws_manager.py`, `config.py` | Khởi tạo FastAPI, gắn 6 routers `/api/v1`, global error handler có `redact_secrets()`, quản lý WebSocket có `seq` tăng dần và ring-buffer 500 event/tập để replay. |
| **Database Layer** | `apps/api/db/models.py`, `session.py`, `seed.py`, `apps/api/alembic/` | 16 bảng SQLAlchemy 2.0 Async + 3 migrations (`0001_initial_schema`, `0002_wave1_cost_lora`, `0003_wave3_job_reliability`) + generic seeder nạp dữ liệu từ `seeds/`. |
| **REST Routers (6)** | `apps/api/routers/` | `themes_packs.py`, `episodes_dag.py`, `editor.py`, `gpu_vast.py`, `costs.py`, `jobs.py`. |
| **DAG Dataflow Engine** | `apps/api/modules/dag_engine/` | `catalog.py` (13 node types, 5 màu cổng), `validator.py` (chặn sai màu/cycle/data_kind), `executor.py` (Lazy Upstream, SHA-256 `input_hash`, BFS `STALE`, gom pha GPU, selective shot regeneration), `runners.py`, `live_gpu_backend.py`, `job_queue.py` (lease/heartbeat/retry/dead-letter), `audio_timing.py` (Audio-First `4k+1` frames). |
| **LLM Director** | `apps/api/modules/llm_director/` | `adapter.py` (`OpenAIRESTAdapter`, `GeminiRESTAdapter`), `prompt_compiler.py` (biên dịch Ontology VN→EN ở server), `continuity.py` (Continuity Bible & Hook 3s), `structured_qa.py` (QA 6 trục), `vision_video_qa.py`. |
| **Script Stage** | `apps/api/modules/script_stage/` | Quy trình biên kịch có cổng duyệt người dùng `G0/G1/G2` khóa SHA-256 (`schemas.py`, `checks.py`, `gate.py`, `tts_timing.py`, `bridge.py`, `pipeline.py`, `cli.py`), bật qua cờ `USE_SCRIPT_STAGE`. |
| **Cinematic Editor** | `apps/api/modules/cinematic_editor/` | Lập kế hoạch 8 loại góc máy, nhịp dựng phi đồng đều, chuyển động máy quay vật lý (`motion_prompts.py`), chọn kiểu chuyển cảnh (`planner.py`). |
| **Video QA** | `apps/api/modules/video_qa/` | Phân tích tất định bằng OpenCV/NumPy/FFprobe (`temporal_analyzer.py`, `subtitle_qa.py`) và hợp nhất kết quả đánh giá (`evaluator.py`). |
| **Lip-Sync** | `apps/api/modules/lip_sync/` | Điều phối đồng bộ khẩu hình tiếng Việt, mặc định `InfiniteTalk` (`ADR-014`). |
| **Editor FFmpeg** | `apps/api/modules/editor_ffmpeg/assembler.py` | Trích I-frames & Audio Waveform Peaks, xuất `LOSSLESS` (`-c copy`), `SMART_CUT` và `MASTER_RENDER` (LUT `.cube`, grain, phụ đề `.SRT`/`.ASS` Safe Zone, J-cut, chuẩn âm lượng `-14 LUFS`, AAC `48000 Hz`). |
| **ComfyUI Client** | `apps/api/modules/comfy_client/` | HTTP client gửi workflow JSON, upload ảnh/video lên ComfyUI, tự bypass node tùy chọn (`workflow_loader.py`), theo dõi VRAM và giải phóng bộ nhớ. |
| **Vast.ai SSH & VRAM** | `apps/api/modules/vast_ssh/` | Tìm/thuê/dừng máy A100 theo bộ lọc Rule 03 (`vast_client.py`), SSH Local Port Forwarding (`ssh_tunnel.py`), stream LoRA vào RAM-disk + Auto-Idle Stop (`orchestrator.py`), giám sát VRAM (`gpu_memory.py`). |
| **Themes, Packs & Vault** | `apps/api/modules/themes_packs/` | Validate dynamic brief schema, mã hóa/giải mã AES-256-GCM (`vault_crypto.py`), quản lý R2 2-bucket (`r2_storage.py`), tải seed (`loader.py`). |
| **LoRA Trainer** | `apps/api/modules/lora_trainer/` | Thu thập dataset (`collector.py`) và sinh cấu hình huấn luyện `ai-toolkit`/`musubi-tuner` xuất về `/dev/shm/vault_loras` (`pipeline.py`). |

### 3.2. Frontend (`apps/web/`)

- **App Router Routes (`apps/web/src/app/(studio)/`):**
  - `/brief` — Kịch Bản & Form Động (`DynamicBriefForm` sinh từ `themes.brief_schema_json`).
  - `/graph` — Bảng Luồng Node Graph (`@xyflow/react`, `StudioNodeCard`, `NodeInspectorPanel`, `DirectorChatDrawer`).
  - `/review` — Cổng Duyệt 1 (Keyframe) & Cổng Duyệt 2 (Video Clip) + báo cáo Structured QA.
  - `/editor` — Phòng Cắt Dựng kiểu LosslessCut (`SafeZonePreview`, `LosslessTimeline`, `StreamsAndExportPanel`).
  - `/lab` — Phòng Lab Tinh Chỉnh (`OntologyEditorPanel`, `EvaluationPanel`, `LoraTrainingPanel`, chốt `GOLDEN`).
  - `/assets` — Kho Tài Nguyên tập trung theo tập phim & Style Pack.
  - `/batch` — Sản Xuất Lô 10–20 tập, Sổ Chi Phí Thực (`cost_ledger`), Crash Recovery hàng đợi job.
- **Shared State & Transport:** `useStudioStore.ts` (Zustand), `api.ts` (REST client + WebSocket auto-reconnect kèm `last_seq`), `StudioShell.tsx`, `EpisodeSwitcher.tsx`, `GpuControlBar.tsx`.

### 3.3. Shared Schemas & Workers

- `packages/shared-schemas/`: `dag_graph.schema.json`, `dynamic_brief.schema.json`, `edit_segments.schema.json`.
- `workers/vast-a100-comfy/`: `Dockerfile` (`baokiet/vnfilm-a100-comfy:v1`), `models_manifest.json`, 7 ComfyUI API workflows (`workflows/*.json`), và scripts (`bootstrap.sh`, `seed_r2_from_hf.sh`, `setup_ramdisk.sh`, `wipe_ramdisk.sh`).

---

## 4. Luồng Dữ Liệu Chính (DAG Dataflow)

Hệ thống hiện hỗ trợ **13 loại node** trong `apps/api/modules/dag_engine/catalog.py`, liên kết qua 5 loại cổng màu (`text`, `style`, `image`, `video`, `audio`):

```mermaid
flowchart LR
    script["script (Kịch bản)"] -->|text| ai_director["ai_director (AI Phân Cảnh)"]
    stylepack["stylepack (Gói Phong Cách)"] -->|style| ai_director
    stylepack -->|style| gen_keyframe
    stylepack -->|style| gen_video
    stylepack -->|style| gen_audio
    ref_image["ref_image (Ảnh Mẫu)"] -->|image| gen_keyframe["gen_keyframe (P1_IMAGE)"]
    prompt_card["prompt_card (Thẻ Prompt)"] -.->|text| gen_keyframe

    ai_director -->|text: prompts| gen_keyframe
    ai_director -->|text: motion| gen_video["gen_video (P2_VIDEO)"]
    ai_director -->|text: narration| gen_audio["gen_audio (P3_AUDIO)"]

    gen_keyframe -->|image: keyframes| gen_video
    gen_audio -.->|audio: Audio-First timing| gen_video
    gen_video -->|video| lip_sync["lip_sync (InfiniteTalk)"]
    gen_audio -->|audio| lip_sync

    lip_sync -->|video| shot_qa["shot_qa (QA từng cảnh)"]
    shot_qa -->|video| cinematic_edit["cinematic_edit (Lập kế hoạch dựng)"]
    cinematic_edit -->|video| post_export["post_export (P4_FFMPEG)"]
    gen_audio -->|audio| post_export
    post_export -->|video| episode_qa["episode_qa (QA toàn tập)"]
```

**Cơ chế thực thi cốt lõi:**
1. **Lazy Upstream:** Chạy 1 node bất kỳ sẽ kiểm tra và chạy đệ quy các node cha chưa có output hoặc đang `STALE` theo thứ tự tô-pô.
2. **Cache `input_hash`:** Băm SHA-256 từ config node + `input_hash` các cổng vào + `external_context` (brief, ontology đang bật, keyframe đã duyệt); trùng cache `DONE` thì bỏ qua GPU.
3. **Lan truyền `STALE` (BFS):** Chỉnh config, sửa dây nối hoặc đổi ảnh duyệt ở Cổng 1 sẽ đánh dấu `STALE` toàn bộ node hậu duệ (giữ nguyên node đang `ERROR` và bộ đếm retry).
4. **Gom pha GPU:** `run-all` / `batch-run` gom thực thi theo `P0_LLM → P1_IMAGE → P2_VIDEO → P3_AUDIO → P4_FFMPEG`.

---

## 5. Tích Hợp Bên Ngoài

| Hệ thống | Mục đích | Điểm tích hợp trong mã nguồn |
| :--- | :--- | :--- |
| **OpenAI API / Gemini API** | Phân cảnh, biên dịch prompt, Auto-Caption, Vision/Video QA | `apps/api/modules/llm_director/adapter.py` |
| **Vast.ai API & SSH** | Tìm/thuê/dừng instance A100 80GB, mở SSH Local Port Forwarding | `apps/api/modules/vast_ssh/{vast_client,ssh_tunnel,orchestrator}.py` |
| **ComfyUI Headless** | Chạy `Qwen-Image`, `Wan 2.2`, `InfiniteTalk`, `VieNeu-TTS`, `MMAudio` | `apps/api/modules/comfy_client/client.py`, `workers/vast-a100-comfy/workflows/` |
| **Cloudflare R2** | Mirror Base Models (`vnfilm-models-mirror`) & IP Vault (`vnfilm-studio-vault`) | `apps/api/modules/themes_packs/r2_storage.py`, `workers/.../bootstrap.sh` |
| **PostgreSQL 16** | Lưu trữ 16 bảng dữ liệu dự án, DAG state, job queue, cost ledger | `apps/api/db/{models,session}.py`, `apps/api/alembic/` |
| **FFmpeg / FFprobe** | I-frame/waveform probe, cắt ghép Lossless/SmartCut, Master Render `-14 LUFS` | `apps/api/modules/editor_ffmpeg/assembler.py`, `apps/api/modules/video_qa/` |

---

## 6. Các Quyết Định Kiến Trúc Quan Trọng (Tóm Tắt ADR)

Chi tiết đầy đủ nằm tại [.agents/memory/project-context.md](../.agents/memory/project-context.md):
- **ADR-001 / ADR-002:** Self-host ComfyUI trên Cloud GPU + viết Clean-room (không fork Elastic 2.0 / AGPL / GPL).
- **ADR-003 / ADR-004:** 0% hardcode chủ đề; V1 single-owner nội bộ nhưng giữ sẵn nền móng IP Vault (`is_secret_ip`).
- **ADR-005 / ADR-013:** Vast.ai A100 80GB + RAM-Disk `/dev/shm/vault_loras` + Cloudflare R2 + pre-built Docker image `baokiet/vnfilm-a100-comfy:v1` (dynamic VRAM mặc định, bỏ `--highvram`).
- **ADR-007 / ADR-008:** DAG Node Graph Dataflow thực sự + Phòng Cắt Dựng kiểu LosslessCut không phá hủy.
- **ADR-009 / ADR-010:** OpenAI API mặc định qua `LLMProviderAdapter`; tách bản quyền `MMAudio` (`COMMERCIAL_SAFE` mặc định), Audio-First, LoRA lifecycle và `cost_ledger`.
- **ADR-011 / ADR-012 / ADR-014:** Continuity Bible + Structured QA 6 trục; Persistent Job Queue + WS `seq` replay + OOM recovery; chốt `InfiniteTalk` + giọng Miền Bắc (`VieNeu-TTS v3`) làm mặc định lip-sync/đối thoại.

---

## 7. Hạn Chế Đã Biết (Known Limitations)

- **Phạm vi V1 Single-Owner:** Chưa có hệ thống xác thực đa người dùng (Auth/RBAC), billing hay multi-tenant; `CORSMiddleware` hiện cho phép `allow_origins=["*"]` cho môi trường cục bộ.
- **Redis Queue chưa thay thế hoàn toàn SQL Queue:** Biến `REDIS_URL` đã được khai báo trong `.env.example` & `config.py`, nhưng hàng đợi job bền bỉ hiện tại (`PersistentJobQueue`) vận hành trực tiếp trên bảng `render_jobs` của PostgreSQL/SQLite.
- **Không có CI/CD tự động trong repo:** Hiện chưa có thư mục `.github/workflows/`; việc chạy `pytest` và `pnpm typecheck` được thực hiện cục bộ.
- **Frontend chưa có bộ test tự động & linter:** `apps/web/package.json` hiện chỉ có `dev`, `build`, `start`, `typecheck` (chưa cấu hình ESLint/Vitest/Playwright).
- **Lệch tài liệu spec cũ vs thực tế:** Một số tài liệu thiết kế ban đầu (`docs/01`..`05`) ghi nhận 9 khối DAG, 10 bảng DB hoặc Gemini mặc định, trong khi mã nguồn hiện tại đã mở rộng lên **13 khối DAG**, **16 bảng ORM** và **OpenAI mặc định** (`ADR-009` → `ADR-014`).

---

## 8. Tài Liệu Tham Chiếu

- [docs/01-market-research-and-models.md](01-market-research-and-models.md) — Nghiên cứu model & bài toán chi phí.
- [docs/02-system-architecture.md](02-system-architecture.md) — Hạ tầng R2, A100 VRAM & RAM-disk.
- [docs/03-node-graph-dataflow-engine.md](03-node-graph-dataflow-engine.md) — Đặc tả DAG Node Graph.
- [docs/04-database-and-api-spec.md](04-database-and-api-spec.md) — Schema DB & API Contracts.
- [docs/05-video-editor-losslesscut-spec.md](05-video-editor-losslesscut-spec.md) — Đặc tả Phòng Cắt Dựng & FFmpeg.
- [docs/06-pilot-dien-bien-phu-1954.md](06-pilot-dien-bien-phu-1954.md) & [docs/08-pilot-thi-tu-tai-dai-viet.md](08-pilot-thi-tu-tai-dai-viet.md) — Dữ liệu Pilot #1 & Pilot Thi Tú Tài.
- [docs/07-implementation-roadmap.md](07-implementation-roadmap.md) — Lộ trình Sprint 0 → Sprint 5.
