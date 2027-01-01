---
description: Quy tắc tổng thể và bản đồ bộ nhớ cho mọi AI Agent làm việc trên dự án Phim Trường AI Việt (AI Film Pipeline).
---

# AGENTS.md — Phim Trường AI Việt (AI Film Pipeline)

Chào mừng AI Agent! Đây là kho mã nguồn của **Phim Trường AI Việt** — nền tảng end-to-end thuần tiếng Việt sản xuất phim ngắn AI nhiều tập (**15–20 giây/tập**) mang đậm chất Việt Nam, chạy inference trên **Vast.ai NVIDIA A100 80GB qua SSH**, lưu trữ trên **Cloudflare R2**, kết nối **Node Graph Dataflow kiểu ComfyUI tinh gọn** và cắt dựng video kiểu **LosslessCut**.

---

## 1. Quy Trình Khởi Động Phiên Làm Việc (Bắt Buộc)

Trước khi lên kế hoạch hoặc viết code trong bất kỳ phiên mới nào:
1. **Đọc Bộ Nhớ Dự Án** trong `.agents/memory/`:
   - `.agents/memory/current-state.md` — Trạng thái Sprint hiện tại, việc đã xong, API keys đang có/thiếu và bước kế tiếp.
   - `.agents/memory/project-context.md` — Các quyết định kiến trúc đã chốt (ADR Log) để không hỏi lại hay đi ngược thiết kế.
   - `.agents/memory/domain-vietnam-knowledge.md` — Tri thức đặc thù về văn hóa/lịch sử Việt Nam, kinh nghiệm tune LoRA và vận hành Vast.ai A100.
   - `GLOSSARY.md` — Từ điển thuật ngữ chuẩn hóa (Ubiquitous Language) cho tên biến, bảng DB và giao tiếp kỹ thuật.
2. **Tham chiếu Đặc Tả Kiến Trúc** trong `docs/` theo đúng mảng việc đang chạm tới:
   - `docs/01-market-research-and-models.md` — Model stack & bài toán chi phí.
   - `docs/02-system-architecture.md` — Kiến trúc hệ thống, Cloudflare R2 & Vast.ai A100 SSH RAM-Disk.
   - `docs/03-node-graph-dataflow-engine.md` — Thiết kế DAG Node Graph (5 màu cổng, chạy từng khối, Lazy Upstream, STALE).
   - `docs/04-database-and-api-spec.md` — PostgreSQL Schema 10 bảng & REST/WS API Contracts.
   - `docs/05-video-editor-losslesscut-spec.md` — Phòng Cắt Dựng kiểu LosslessCut + FFmpeg 2 chế độ.
   - `docs/06-pilot-dien-bien-phu-1954.md` — Dữ liệu mẫu Pilot #1: Trận Điện Biên Phủ (1954).
   - `docs/07-implementation-roadmap.md` — Monorepo & Lộ trình Sprint 0 → Sprint 5.

---

## 2. Nguyên Tắc Bất Biến Cốt Lõi (Non-Negotiable Invariants)

1. **V1 làm cho chủ dự án tự xài nội bộ trước**, chưa xây SaaS billing/multi-tenant cồng kềnh — nhưng **phải giữ nguyên nền móng bảo vệ IP** (`is_secret_ip`, `style_pack_versions`, biên dịch Prompt & nạp LoRA 100% ở phía Server) để sẵn sàng thương mại hóa sau này.
2. **0% Hardcode Chủ Đề:** Tuyệt đối không hardcode các trường đặc thù của "Thời chiến" hay "Điện Biên Phủ" vào code hay SQL columns. Mọi chủ đề (*Thời chiến*, *Học đường*, *Đời sống*...) đều là bản ghi dữ liệu trong `themes.brief_schema_json` và `style_packs`.
3. **Clean-Room & Bản Quyền Sạch:** Tuyệt đối **không sao chép mã nguồn** từ DramaClaw (Elastic 2.0), Moyin Creator (AGPL-3.0) hay LosslessCut (GPL-2.0). Chỉ tham khảo ý tưởng kiến trúc & UX. Ưu tiên Base Models giấy phép Apache 2.0 (`Wan 2.2 A14B`, `Qwen-Image v1`, `VieNeu-TTS v3`, `MMAudio`).
4. **Bảo vệ LoRA trên Vast.ai P2P:** Không bao giờ ghi file LoRA đã tune xuống ổ cứng vật lý `/data` của máy thuê Vast.ai; luôn stream giải mã trực tiếp vào RAM-disk `/dev/shm/vault_loras` qua SSH Tunnel và xóa trắng khi Stop/Destroy.
5. **Giao tiếp & Giao diện 100% Tiếng Việt tự nhiên:** Trao đổi với người dùng bằng tiếng Việt rõ ràng; trên UI mặc định (Chế độ Đơn giản / Đạo diễn) ẩn toàn bộ thuật ngữ kỹ thuật AI rối rắm (chỉ hiện khi bật Chế độ Kỹ thuật).
6. **An toàn Bảo mật:** Không bao giờ hardcode hoặc commit `GEMINI_API_KEY`, `VAST_API_KEY`, Cloudflare R2 keys, SSH private keys hoặc `VAULT_AES256_MASTER_KEY`.

---

## 3. Bộ Quy Tắc Chuyên Sâu (`.agents/rules/`)

- `.agents/rules/01-architecture-invariants.md` *(always_on)* — Ràng buộc kiến trúc, bản quyền và bảo mật IP.
- `.agents/rules/02-dag-node-graph-rules.md` *(model_decision)* — Luật thiết kế & lập trình DAG Node Graph Dataflow.
- `.agents/rules/03-vast-a100-ssh-and-r2.md` *(model_decision)* — Luật vận hành Vast.ai A100 80GB SSH, RAM-Disk & Cloudflare R2.
- `.agents/rules/04-losslesscut-editor-ffmpeg.md` *(model_decision)* — Luật thiết kế Phòng Cắt Dựng kiểu LosslessCut & FFmpeg `-14 LUFS`.
- `.agents/rules/05-vietnamese-ui-and-coding-style.md` *(model_decision)* — Quy chuẩn UI Tiếng Việt, Next.js/TS & Python/FastAPI.
- `.agents/rules/06-memory-protocol.md` *(always_on)* — Quy trình đọc và cập nhật bộ nhớ sau mỗi cột mốc.
- `.agents/rules/07-operations-output-and-git.md` *(always_on)* — Quy tắc vận hành Vast.ai (chỉ `STOP`, không tự `DESTROY`), lưu output vào `outputs/` trong repo và commit + push sau mỗi thay đổi.
