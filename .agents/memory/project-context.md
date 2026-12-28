# Project Memory — Bối Cảnh Dự Án & Nhật Ký Quyết Định (ADR Log)

> File bộ nhớ dài hạn lưu các quyết định kiến trúc đã được chủ dự án chốt. Mọi AI Agent phải tôn trọng các ADR này trừ khi chủ dự án chủ động yêu cầu thay đổi.

---

## 1. Tóm Tắt Sản Phẩm

- **Tên dự án:** Phim Trường AI Việt (`AI_film_pipeline`)
- **Mục tiêu:** Xây dựng pipeline end-to-end thuần tiếng Việt sản xuất phim ngắn AI nhiều tập (**15–20 giây/tập**) đậm chất Việt Nam, ưu tiên bối cảnh/không gian điện ảnh (nhân vật ≤ 20%).
- **Chiến lược sản phẩm:**
  - **Giai đoạn V1:** Phục vụ chủ dự án / đội ngũ nội bộ tự tinh chỉnh phong cách (Style Pack) và sản xuất hàng loạt phim ngắn.
  - **Tầm nhìn dài hạn:** Có thể bán nền tảng/dịch vụ cho người dùng ngoài, trong đó **lợi thế cạnh tranh (IP Moat)** nằm ở **DB Dữ liệu Phong Cách đã tune (Style Pack Vault)** — khách muốn tạo phim đẹp giống chất Việt Nam của bạn phải sử dụng Style Pack thông qua máy chủ thực thi của bạn.
- **Pilot Kiểm chứng #1:** Chủ đề **"Trận Điện Biên Phủ (1954)"** (được nạp hoàn toàn như 1 bản ghi dữ liệu mẫu, 0% hardcode).

---

## 2. Tech Stack Đã Chốt

| Lớp | Công nghệ |
| :--- | :--- |
| **Frontend** | Next.js + React + TypeScript + Tailwind CSS + Zustand + `@xyflow/react` (Node Graph) + HTML5/Canvas Player (LosslessCut Web Editor) |
| **Backend** | Python FastAPI + PostgreSQL 16 + SQLAlchemy/Alembic + Redis/Huey + `asyncssh` + FFmpeg/FFprobe |
| **LLM API** | **OpenAI API** (`gpt-4.1-mini` / `gpt-4.1`, fallback `gpt-4o-mini` / `gpt-4o`) — chuyển từ Gemini qua `LLMProviderAdapter` (giữ `GeminiRESTAdapter` dự phòng) |
| **Cloud GPU** | **Vast.ai NVIDIA A100 80GB VRAM** kết nối qua SSH Tunnel (ComfyUI Headless) |
| **Models (Self-host A100)** | Video: `Wan 2.2 A14B (MoE)` (Apache 2.0) + `LTX-2.5` (nháp); Ảnh: `Qwen-Image v1` (Apache 2.0, đối chứng với FLUX trong Sprint 0); TTS: `VieNeu-TTS v3`; SFX: `MMAudio`; Train LoRA: `ai-toolkit` & `musubi-tuner` |
| **Storage** | **Cloudflare R2** — 2 Buckets (`vnfilm-models-mirror` + `vnfilm-studio-vault`), phí Egress `$0` |

---

## 3. Nhật Ký Quyết Định Kiến Trúc (ADR Log)

| Mã | Ngày | Quyết định | Lý do cốt lõi |
| :--- | :---: | :--- | :--- |
| **ADR-001** | 2026-12-22 | Self-host ComfyUI trên Cloud GPU qua SSH thay vì dùng API video thương mại làm lõi chính | API thương mại bị chặn kiểm duyệt cảnh chiến tranh, không nạp được LoRA Việt Nam riêng và đắt gấp 40–100 lần (~$6–$24/tập vs ~$0.08/tập trên A100). |
| **ADR-002** | 2026-12-22 | Tự xây Clean-room Codebase thay vì fork DramaClaw / Moyin / LosslessCut | Tránh khóa giấy phép khi thương mại hóa sau này (DramaClaw Elastic 2.0 cấm làm SaaS; Moyin AGPL-3.0; LosslessCut GPL-2.0) và tối ưu toàn diện cho Vast.ai SSH + IP Vault. |
| **ADR-003** | 2026-12-22 | Kiến trúc 0% hardcode chủ đề (`themes.brief_schema_json` + `style_packs`) | Dự án sẽ mở rộng dần nhiều chủ đề (*Thời chiến*, *Học đường*, *Đời sống*...); Trận Điện Biên Phủ 1954 chỉ là Pilot Pack #1 dưới dạng dữ liệu DB. |
| **ADR-004** | 2026-12-22 | Giai đoạn V1 thiết kế cho Single-Owner nội bộ trước, giữ cờ IP sẵn cho tương lai | Giảm 40% độ phức tạp thừa (chưa làm billing/multi-tenant) để ra sản phẩm nhanh, nhưng vẫn giữ `is_secret_ip` & server-side execution để nâng cấp dễ dàng. |
| **ADR-005** | 2026-12-22 | Chọn Vast.ai NVIDIA A100 80GB + RAM-Disk `/dev/shm/vault_loras` + Cloudflare R2 | 80GB VRAM chạy Zero-Swap Residency (~4.5 phút/tập 20s); R2 Egress `$0` kéo 60GB model trong 2–4 phút; RAM-Disk đảm bảo 0 byte LoRA bí mật nằm trên ổ đĩa host P2P. |
| **ADR-006** | 2026-12-22 | Chọn Google Gemini API làm LLM mặc định (qua Adapter) | Duy nhất đọc trực tiếp video MP4 gốc để Vision/Video QA lỗi văn hóa/chuyển động, 1M+ context, auto-caption 60 ảnh dataset siêu rẻ (~$0.004/tập). |
| **ADR-007** | 2026-12-22 | Tab 1 là DAG Node Graph Dataflow thực sự kiểu ComfyUI tinh gọn | Mỗi khối nhận Input thật từ dây nối (5 màu cổng), có nút chạy riêng để tự triển khai Output, lan truyền `STALE` và feed thẳng sang khối tiếp theo. |
| **ADR-008** | 2026-12-22 | Tab 4 là Phòng Cắt Dựng kiểu LosslessCut trên nền Web + FFmpeg | Cắt bỏ 0.3–0.5s đuôi AI méo siêu tốc (`-c copy` / Smart Cut ~1s), quản lý Segments Keep/Discard + Streams + Keyframe/Waveform + Snapshot-to-Ref + xuất Master `-14 LUFS`. |
| **ADR-009** | 2026-12-22 | Chuyển LLM mặc định đang vận hành sang **OpenAI API** qua `LLMProviderAdapter` | Chủ dự án cung cấp khóa OpenAI thay cho Gemini trong Sprint 0; `OpenAIRESTAdapter` dùng FFmpeg tách 4 khung hình JPEG đại diện để thực hiện Video MP4 QA, vẫn giữ nguyên `GeminiRESTAdapter` làm phương án dự phòng. |
