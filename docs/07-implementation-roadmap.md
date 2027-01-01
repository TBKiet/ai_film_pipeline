# 07. Cấu Trúc Dự Án (Monorepo) & Lộ Trình Triển Khai (Sprint 0 → Sprint 5)

---

## 1. Cấu Trúc Thư Mục Monorepo Dự Kiến

```text
vn-film-studio/
├── README.md
├── docs/                                # Bộ tài liệu kiến trúc (01 -> 07)
├── apps/
│   ├── web/                             # Next.js (React + TS + Tailwind — 100% Tiếng Việt)
│   │   ├── src/app/(studio)/
│   │   │   ├── graph/                   # Tab 1: DAG Node Graph (@xyflow/react kiểu ComfyUI tinh gọn)
│   │   │   ├── brief/                   # Tab 2: Kịch bản & Dynamic Form theo themes.brief_schema_json
│   │   │   ├── review/                  # Tab 3: Cổng Duyệt 1 (Ảnh) & Cổng Duyệt 2 (Video)
│   │   │   ├── editor/                  # Tab 4: Phòng Cắt Dựng Kiểu LosslessCut (Segments + Streams + FFmpeg)
│   │   │   └── lab/                     # Tab 5: Phòng Lab Tuning, Ontology & Huấn luyện LoRA A100
│   │   └── src/components/
│   │       ├── graph/                   # Custom Node Cards, Typed Ports, Wire Execution Animation
│   │       ├── editor/                  # Zoomable Keyframe/Waveform Timeline, Safe Zone TikTok 9:16
│   │       └── gpu/                     # Trạm Điều Khiển Vast.ai A100 SSH & Đồng hồ Chi phí
│   └── api/                             # Python FastAPI Orchestrator
│       ├── alembic/                     # PostgreSQL Migrations (0001_initial_schema.sql)
│       ├── modules/
│       │   ├── themes_packs/            # CRUD Chủ đề động, Style Pack Versioning, AES-256 R2 Vault
│       │   ├── dag_engine/              # Topological Executor, Lazy Upstream, input_hash Cache, Stale BFS
│       │   ├── llm_director/            # Google Gemini Adapter (Script, Prompt Compiler, Vision/Video QA)
│       │   ├── vast_ssh/                # Vast.ai API, AsyncSSH Tunnel, RAM-Disk Vault, Auto-Idle Stop
│       │   ├── comfy_client/            # Headless ComfyUI REST/WebSocket Runner
│       │   ├── editor_ffmpeg/           # FFprobe I-frame/Waveform, Lossless -c copy, Smart Cut, Master -14 LUFS
│       │   └── lora_trainer/            # Gemini Auto-Caption + Remote ai-toolkit / musubi-tuner Runner
├── workers/
│   └── vast-a100-comfy/                 # Hạ tầng chạy trên Vast.ai NVIDIA A100 80GB
│       ├── Dockerfile                   # CUDA + ComfyUI + Nodes + VieNeu-TTS + MMAudio + ai-toolkit + rclone
│       ├── scripts/bootstrap.sh         # Kéo Base Models từ Cloudflare R2 vào /data/models (2-4 phút)
│       ├── scripts/setup_ramdisk.sh     # Gắn /dev/shm/vault_loras & extra_model_paths.yaml
│       └── workflows/                   # ComfyUI API JSON chuẩn (Qwen-Image, Wan 2.2 I2V, MMAudio)
├── packages/
│   └── shared-schemas/                  # JSON Schemas dùng chung (DAG Graph, Segments, Dynamic Brief)
└── seeds/
    ├── pilot_dien_bien_phu_1954/        # Dữ liệu mẫu Pilot #1 (Theme, Ontology, Kịch bản 20s)
    └── demo_other_themes/               # Dữ liệu mẫu Học đường 90s & Ngõ nhỏ Hà Nội (kiểm chứng 0% hardcode)
```

---

> **Trạng thái hiện tại:** Toàn bộ **Sprint 0 → Sprint 5** cùng các đợt gia cố Đợt 1–3, `script_stage`, `cinematic_editor`, `video_qa` và `InfiniteTalk` đã hoàn tất (xem chi tiết tại [.agents/memory/current-state.md](../.agents/memory/current-state.md) và hướng dẫn chạy hiện tại tại [docs/DEVELOPMENT.md](DEVELOPMENT.md)).

## 2. Lộ Trình Triển Khai Chi Tiết Theo Sprint

| Sprint | Thời gian | Mục tiêu trọng tâm | Hạng mục triển khai cụ thể | Tiêu chí Nghiệm thu (DoD) |
| :--- | :---: | :--- | :--- | :--- |
| **Sprint 0: Kiểm chứng Chất lượng trên Vast.ai A100** | Tuần 1 | **Chứng minh chất Việt Nam & chốt Base Model sạch trước khi code Web UI** | - Dựng `workers/vast-a100-comfy/` (`Dockerfile`, `bootstrap.sh`, `setup_ramdisk.sh`).<br>- Đẩy Base Models (`Wan 2.2 A14B`, `Qwen-Image v1`, `VieNeu-TTS v3`, `MMAudio`) lên Bucket `vnfilm-models-mirror` của Cloudflare R2.<br>- Gom 50–60 ảnh tư liệu **Điện Biên Phủ 1954**, chạy Gemini Auto-Caption, train **Image LoRA v0.1** trên A100 (~20 phút).<br>- Chạy thử kịch bản mẫu 20s (*"Đồi A1 1954"*). | Xuất ra được **1–2 video mẫu 20s** đúng chất Điện Biên Phủ 1954 (0 lỗi lai 1968/Trung Quốc), chốt bộ ComfyUI Workflow JSON chuẩn và xác nhận chi phí < `$0.10/tập`. |
| **Sprint 1: Backend Lõi, DB & DAG Dataflow Engine** | Tuần 2–3 | Xây xương sống FastAPI + PostgreSQL + SSH Vast.ai + DAG Executor | - Khởi tạo Monorepo + chạy Migration 10 bảng PostgreSQL + Seed dữ liệu Điện Biên Phủ 1954.<br>- Xây **Vast.ai API + AsyncSSH Tunnel + RAM-Disk LoRA Sync + Auto-Idle Stop**.<br>- Xây **DAG Node Executor** (chạy từng khối, Lazy Upstream, `input_hash` cache, `STALE` propagation) + **Gemini Adapter**. | Gọi API chạy trọn vẹn đồ thị 8 khối qua Vast.ai A100 SSH → tự sinh 4 Keyframe + 4 clip Wan 2.2 + VieNeu-TTS + MMAudio lưu sạch lên Cloudflare R2. |
| **Sprint 2: Giao diện Node Graph (Tab 1) & Duyệt 2 Cổng (Tab 2–3)** | Tuần 4–5 | Dựng Studio 100% Tiếng Việt theo đúng bản UI Demo đã chốt | - Dựng **Tab 1 — Node Graph kiểu ComfyUI tinh gọn** bằng `@xyflow/react` (5 màu cổng, kéo dây 2 chiều, chạy từng khối, hiện Output trực tiếp, Inspector 3 tầng Input→Config→Output, Trợ lý Đạo diễn AI).<br>- Dựng **Tab 2 — Dynamic Brief Form** (0% hardcode) & **Tab 3 — Cổng Duyệt 1 & 2**.<br>- Dựng **Trạm Điều Khiển Vast.ai A100 SSH** (Bật/Stop/Hủy + đồng hồ chi phí). | Người dùng tạo trọn 1 tập 20s trên giao diện Web tiếng Việt mà không phải mở terminal hay giao diện ComfyUI gốc. |
| **Sprint 3: Phòng Cắt Dựng Kiểu LosslessCut (Tab 4)** | Tuần 6–7 | Hoàn thiện Module Edit Video siêu tốc + FFmpeg Engine | - Xây Backend `editor_ffmpeg`: `ffprobe` lấy I-frame/Waveform, **Lossless `-c copy`**, **Smart Cut**, **Master Render** (LUT + Grain + Burn-in Phụ đề VN Forced Alignment + Auto-Ducking `-14 LUFS`), **Snapshot PNG → Ref**.<br>- Dựng **Tab 4 UI kiểu LosslessCut** (Segments Keep/Discard/Reorder, phím tắt `I`/`O`/`Space`, Streams Manager, Lưới An Toàn TikTok 9:16, Live FFmpeg Command). | Tỉa đuôi lỗi clip AI và xuất **Lossless trong ~1–2 giây** hoặc xuất bản **Master 1080p -14 LUFS + `.srt`** trực tiếp từ trình duyệt. |
| **Sprint 4: Phòng Lab Tinh Chỉnh & LoRA 1-Click (Tab 5)** | Tuần 8–9 | Khép kín vòng lặp Tuning → Chốt Golden Pack | - Dựng **Tab 5 — Phòng Lab**: chấm điểm ảnh/video `Đạt/Lỗi`, quản lý Từ điển Ontology VN→EN, gom Dataset tự động.<br>- Tích hợp nút **Train LoRA từ xa trên Vast.ai A100** (stream biểu đồ Loss & ảnh mẫu từng epoch qua WebSocket).<br>- Chốt phiên bản `vn-dien-bien-phu-1954` lên **v1.0 Golden Pack**. | Chấm điểm & huấn luyện ra LoRA v0.2 ngay trên Web UI, đóng gói thành Golden Pack tái sử dụng hoàn toàn. |
| **Sprint 5: Sản Xuất Hàng Loạt & Mở Rộng Chủ Đề Mới** | Tuần 10–11 | Batch Factory + Kiểm chứng mở rộng đa chủ đề | - Xây **Chế độ Batch (10–20 tập/lô)**: duyệt lưới Keyframe hàng loạt → chạy đêm gom pha GPU → tự Stop Vast.ai khi xong.<br>- Tạo thêm **Theme & Style Pack #2** (*Học đường VN* hoặc *Đời sống hằng ngày VN*) chỉ bằng thao tác nhập dữ liệu trên Web UI (chứng minh 0% hardcode). | Chạy hoàn chỉnh lô **10 tập liên tiếp** cùng 1 Golden Pack với chi phí `< $0.10/tập` và tổng thời gian thao tác người `< 5 phút/tập`. |

---

## 3. Danh Sách Biến Môi Trường & API Keys Cần Chuẩn Bị (`.env.example`)

```dotenv
# === 1. Database & Queue ===
DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/vnfilm_studio"
REDIS_URL="redis://localhost:6379/0"

# === 2. LLM API (Biên kịch, Prompt Compiler, Auto-Caption & Vision/Video QA) ===
LLM_PROVIDER="openai"
OPENAI_API_KEY=""
OPENAI_MODEL_FAST="gpt-4.1-mini"
OPENAI_MODEL_DIRECTOR="gpt-4.1"

# Dự phòng: Google Gemini API (qua cùng LLMProviderAdapter)
GEMINI_API_KEY=""
GEMINI_MODEL_FAST="gemini-3.8-flash"
GEMINI_MODEL_DIRECTOR="gemini-3.1-pro"

# === 3. Cloudflare R2 Storage (Egress $0 cho Vast.ai A100) ===
R2_ACCOUNT_ID="..."
R2_ACCESS_KEY_ID="..."
R2_SECRET_ACCESS_KEY="..."
R2_BUCKET_MODELS="vnfilm-models-mirror"
R2_BUCKET_VAULT="vnfilm-studio-vault"
R2_ENDPOINT_URL="https://<R2_ACCOUNT_ID>.r2.cloudflarestorage.com"

# === 4. Vast.ai NVIDIA A100 80GB SSH ===
VAST_API_KEY=""
VAST_WORKER_IMAGE="baokiet/vnfilm-a100-comfy:v1"
VAST_SSH_PRIVATE_KEY_PATH="~/.ssh/vnfilm_vast_ed25519"
VAST_DEFAULT_DISK_GB="250"
VAST_IDLE_TIMEOUT_MIN="15"
VAST_DAILY_BUDGET_CAP_USD="20.00"

# === 5. Bảo mật IP Vault (Mã hóa AES-256 LoRA trên R2) ===
VAULT_AES256_MASTER_KEY="<32-byte-base64-secret>"
```
