# Phim Trường AI Việt — Pipeline Sản Xuất Phim Ngắn AI Nhiều Tập (15–20s)

> Nền tảng end-to-end thuần tiếng Việt giúp **tinh chỉnh phong cách Việt Nam (Style Pack)**, kết nối **Node Graph Dataflow kiểu ComfyUI tinh gọn**, chạy inference trên **Vast.ai NVIDIA A100 80GB qua SSH**, lưu trữ tài sản trên **Cloudflare R2**, và cắt dựng video siêu tốc lấy cảm hứng từ **LosslessCut**.

---

## 1. Mục tiêu Sản phẩm

- **Đầu ra mục tiêu:** Phim ngắn nhiều tập (**15–20 giây/tập**, chuẩn 9:16 TikTok/Reels/Shorts & 16:9 YouTube) mang đậm dấu ấn văn hóa, bối cảnh và con người Việt Nam.
- **Chiến lược sáng tạo:** Ưu tiên **kể chuyện bằng không gian, bối cảnh và đạo cụ** (tỷ lệ tập trung nhân vật thấp ≤ 20%) → giảm tối đa lỗi méo mặt/lệch khẩu hình, giảm chi phí quay lại (reroll) xuống dưới 2x và đạt tính điện ảnh cao.
- **Kiến trúc tổng quát (0% Hardcode chủ đề):** Hệ thống hoàn toàn data-driven theo từng **Chủ đề (`themes`)** và **Gói Phong Cách (`style_packs`)**. Bắt đầu kiểm chứng với **Pilot Pack #1: Trận Điện Biên Phủ (1954)**, sau đó mở rộng mượt sang *Đời sống hằng ngày*, *Học đường Việt Nam*, *Cổ trang*... chỉ bằng cách thêm dữ liệu mới mà không sửa code.
- **Đóng gói tài sản đã tune để sản xuất hàng loạt:** Toàn bộ LoRA, Từ điển văn hóa VN→EN, Ảnh Mẫu (Ref Bank), ComfyUI Workflow JSON, LUT màu, giọng đọc và kho âm thanh sau khi tinh chỉnh đạt chuẩn sẽ được khóa thành **Golden Style Pack** để sản xuất hàng loạt nhiều bộ phim đồng nhất phong cách (và sẵn sàng làm tài sản IP lõi nếu thương mại hóa trong tương lai).
- **Trải nghiệm 100% Tiếng Việt:**
  - **Node Graph Dataflow kiểu ComfyUI tinh gọn:** Các khối sáng tạo nối dây 2 chiều theo màu dữ liệu; mỗi khối tự nhận Input từ dây nối, tự chạy sinh Output và feed thẳng sang khối tiếp theo.
  - **Phòng Cắt Dựng kiểu LosslessCut:** Quản lý phân đoạn (Giữ/Bỏ đoạn đuôi AI lỗi, cắt `I/O`, tách đoạn, đổi thứ tự), quản lý Luồng (Video/VO/SFX/BGM/SRT), chụp khung hình làm Ảnh Ref, hỗ trợ **Xuất Lossless (`-c copy`)** trong ~1 giây hoặc **Xuất Master** (LUT + Đốt phụ đề VN + `-14 LUFS`).

---

## 2. Cấu trúc Bộ Tài liệu Kiến trúc (`docs/`)

| Tài liệu | Nội dung chính |
| :--- | :--- |
| [AGENTS.md](AGENTS.md) & [PROJECT_RULES.md](PROJECT_RULES.md) | Quy trình vận hành AI Coding Agent và bộ quy tắc kỹ thuật bắt buộc (16 mục). |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Bản đồ kiến trúc thực tế hiện tại (11 backend modules, 13 khối DAG, 16 bảng PostgreSQL, 7 routes Web Studio). |
| [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) & [docs/TESTING.md](docs/TESTING.md) | Cài đặt môi trường, `.env`, lệnh chạy local, typecheck, build và bộ test `pytest` (105 test cases). |
| [docs/01-market-research-and-models.md](docs/01-market-research-and-models.md) | Phân tích ComfyUI, DramaClaw, Moyin Creator, Cinecode, Awesome-Seedance, LosslessCut; so sánh Model (`Wan 2.2`, `Qwen-Image`, `InfiniteTalk`, `VieNeu-TTS`, `MMAudio`), chọn LLM Adapter và tính toán chi phí **Vast.ai A100 80GB**. |
| [docs/02-system-architecture.md](docs/02-system-architecture.md) | Kiến trúc tổng thể (Clean-room V1 nội bộ, sẵn sàng mở rộng bảo vệ IP), chiến lược **Cloudflare R2 (2 Buckets, Egress $0)**, quy hoạch **80GB VRAM** và **RAM-Disk LoRA Vault** qua SSH trên Vast.ai. |
| [docs/03-node-graph-dataflow-engine.md](docs/03-node-graph-dataflow-engine.md) | Thiết kế chi tiết **DAG Dataflow Node Graph**: 5 loại cổng định kiểu màu, **13 khối sáng tạo chuẩn**, Lazy Upstream Execution, lan truyền trạng thái `STALE`, caching theo `input_hash` và rẽ nhánh song song (Fan-out/Fan-in). |
| [docs/04-database-and-api-spec.md](docs/04-database-and-api-spec.md) | Toàn bộ **PostgreSQL Schema V1 (16 bảng ORM + 3 Alembic migrations)** không hardcode chủ đề (`brief_schema_json`) + **REST API & WebSocket Contracts**. |
| [docs/05-video-editor-losslesscut-spec.md](docs/05-video-editor-losslesscut-spec.md) | Kiến trúc **Module Edit Video lấy cảm hứng LosslessCut**: Segments List, Keyframe/Waveform Timeline, Stream Manager, Snapshot-to-Ref, Live FFmpeg Command và pipeline xuất 2 chế độ (Lossless vs Master `-14 LUFS`). |
| [docs/06-pilot-dien-bien-phu-1954.md](docs/06-pilot-dien-bien-phu-1954.md) & [docs/08-pilot-thi-tu-tai-dai-viet.md](docs/08-pilot-thi-tu-tai-dai-viet.md) | Đặc tả dữ liệu mẫu **Pilot Pack #1: Trận Điện Biên Phủ (1954)** và **Pilot Thi Tú Tài — Khoa Cử Đại Việt (9:16)**. |
| [docs/07-implementation-roadmap.md](docs/07-implementation-roadmap.md) | Cấu trúc thư mục Monorepo, lộ trình triển khai **Sprint 0 → Sprint 5** và danh sách biến môi trường / API Keys cần chuẩn bị. |

---

## 3. Tóm tắt Tech Stack Chốt cho V1

- **Frontend (100% Tiếng Việt):** Next.js 15 (App Router + React 19 + TypeScript strict) + Tailwind CSS v4 + Zustand + `@xyflow/react` (Node Graph kiểu ComfyUI) + Custom HTML5/Canvas Player (Phòng Cắt Dựng kiểu LosslessCut).
- **Backend Orchestrator:** Python 3.11+ / FastAPI + PostgreSQL 16 (16 bảng, SQLAlchemy 2.0 Async / Alembic) + Persistent SQL Job Queue + `asyncssh` (SSH Tunnel Vast.ai) + FFmpeg/FFprobe + OpenCV/NumPy Video QA.
- **LLM Đạo diễn, Prompt Compiler & Vision/Video QA:** **OpenAI API** (`gpt-4.1-mini` / `gpt-4.1`, mặc định theo `ADR-009`), giữ **Google Gemini API** làm phương án dự phòng thông qua `LLMProviderAdapter`.
- **Cloud GPU Inference & LoRA Training:** **Vast.ai NVIDIA A100 80GB VRAM** qua SSH (`baokiet/vnfilm-a100-comfy:v1`, ComfyUI Headless: `Wan 2.2 A14B`, `Qwen-Image v1`, `Qwen-Image-Edit-2511`, `InfiniteTalk` lip-sync mặc định, `VieNeu-TTS v3`, `ai-toolkit`, `musubi-tuner`; `MMAudio` chỉ dùng khi bật chế độ non-commercial).
- **Storage:** **Cloudflare R2** (2 Buckets: `vnfilm-models-mirror` + `vnfilm-studio-vault`, phí băng thông tải ra `$0`).

---

## 4. Khởi tạo Môi trường Nhanh (Sprint 0)

Chạy script wizard tương tác để tự động hướng dẫn lấy API key, tạo cặp khóa SSH `ed25519` cho Vast.ai A100, sinh khóa mã hóa AES-256 cục bộ và ghi an toàn vào `.env` (tham chiếu mẫu tại [.env.example](.env.example)):

```bash
./scripts/setup-env-wizard.sh
```
