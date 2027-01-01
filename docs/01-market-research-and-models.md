# 01. Nghiên Cứu Thị Trường, Công Cụ, Model AI & Bài Toán Chi Phí

Tài liệu này tổng hợp kết quả phân tích thị trường công cụ làm phim AI, các hệ sinh thái mã nguồn mở/thương mại và cơ sở lựa chọn stack công nghệ cho dự án **Phim Trường AI Việt**.

---

## 1. Đánh giá 6 Công cụ & Dự án Tham khảo Chính

| Dự án / Công cụ | Bản chất & Tech Stack | Điểm mạnh cốt lõi | Hạn chế với bài toán VN | Giấy phép | Quyết định áp dụng |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **[ComfyUI](https://github.com/comfyanonymous/ComfyUI)** | Engine tạo ảnh/video/audio dạng Node (Python + Headless REST/WS API) | Nạp được **custom LoRA Việt Nam**, IP-Adapter, ControlNet, First/Last-frame I2V; **0% kiểm duyệt nội dung chiến tranh**; chạy hoàn hảo trên Cloud GPU qua SSH. | Giao diện kỹ thuật phức tạp (hàng chục cổng tensor/latent/sampler), không phù hợp người dùng sáng tạo. | GPL-3.0 (đầu ra tự do thương mại) | **Dùng làm Inference Engine chạy ẩn trên Vast.ai A100**; bọc phía trên bằng Node Graph tinh gọn 100% tiếng Việt. |
| **[DramaClaw](https://github.com/dramaclaw/dramaclaw)** (~5.5k ⭐) | Hệ thống làm phim ngắn AI self-host (Python + Web UI + Docker + Gateway) | Kiến trúc đủ chuỗi từ kịch bản → storyboard → video → hậu kỳ; có Agent *Xia Director*, Canvas *XiaHua*, 3D Previz và hỗ trợ ComfyUI. | Quá nặng/rườm rà; không tối ưu riêng cho Vast.ai SSH RAM-disk bảo vệ IP LoRA. | **Elastic License 2.0** *(CẤM bọc làm SaaS bán cho người khác)* | **Không fork mã nguồn.** Học tư duy UX Đạo diễn AI + Studio, tự xây Clean-room Codebase để toàn quyền thương mại sau này. |
| **[Moyin Creator](https://github.com/MemeCalculate/moyin-creator)** (~4.9k ⭐) | Desktop App (Electron + React + TS) theo luồng 5 bước tuyến tính | Luồng rõ ràng (`Kịch bản → Nhân vật → Bối cảnh → Đạo diễn → S-Class`); có Character Bible và Multi-view Scene. | Phụ thuộc nặng vào API thương mại TQ (Seedance, MAGI-2); giao diện Trung/Anh. | **AGPL-3.0** *(Copyleft chặt)* | **Tham khảo mô hình Asset Bible & Multi-view Reference** cho kho Style Pack. |
| **[Cinecode](https://github.com/sarpstar/cinecode)** (~3.5k ⭐) | AI Agent viết phim bằng code thuần (Three.js/Canvas + FFmpeg) | Quy trình đạo diễn rất thông minh: duyệt 2 khung hình mẫu trước khi render, lưu format series, chuẩn hóa âm thanh **-14 LUFS**, Auto QA. | Không dùng diffusion model → không tạo được phim lịch sử/đời sống tả thực. | MIT | **Áp dụng quy trình Cổng Duyệt 2 bước, chuẩn hóa -14 LUFS & đóng gói Style Format.** |
| **[Awesome-Seedance](https://github.com/ZeroLu/awesome-seedance)** (~2.9k ⭐) | Kho mẫu prompt đa cảnh cho Seedance 2.0/2.5 | Cấu trúc prompt chia mốc giây (`[00-05s] Shot 1...`) cực chuẩn cho clip 15–20s. | Chỉ là kho tài liệu prompt, không phải phần mềm. | MIT | **Áp dụng cú pháp chia cảnh theo mốc giây** vào bộ Prompt Compiler. |
| **[LosslessCut](https://github.com/mifi/lossless-cut)** (~47.4k ⭐) | Trình cắt dựng video/audio siêu tốc bao quanh FFmpeg (Electron + TS) | Cắt nối **không re-encode (`-c copy`)** trong 1 giây, Smart Cut theo Keyframe, quản lý Danh sách Phân đoạn (Giữ/Bỏ), quản lý Luồng (Streams/Tracks), Chụp Snapshot PNG và hiện **Lệnh FFmpeg trực tiếp**. | Là ứng dụng Desktop GPL-2.0, không tích hợp sẵn Web pipeline AI & burn-in phụ đề tự động. | **GPL-2.0** *(Không copy code)* | **Lấy làm hình mẫu kiến trúc cho Module Phòng Cắt Dựng (Tab 4)** trên nền Web + FastAPI FFmpeg. |

---

## 2. Tại sao Bắt buộc Self-Host trên Cloud GPU Thay vì Chỉ Gọi API Video Thương mại?

1. **Bẫy kiểm duyệt chủ đề Thời chiến (Safety/Violence Filters):** Các API thương mại (Seedance, Kling, Veo, Runway, Sora) thường xuyên từ chối prompt chứa từ khóa *chiến tranh, bom đạn, khói lửa, giao thông hào, pháo, súng*. Self-host model mã nguồn mở trên ComfyUI có tỷ lệ chặn **0%**.
2. **Bẫy thiên kiến văn hóa ("Lai Trung Quốc / Lai Hollywood"):** Model gốc chưa tune thường biến bối cảnh Việt Nam thành mái ngói cong Trung Hoa hoặc cảnh lính Mỹ/trực thăng kiểu phim Hollywood 1968. Chỉ khi self-host mới nạp được **Custom LoRA Việt Nam + Negative Guardrails + IP-Adapter** từ DB riêng của bạn.
3. **Chi phí sản xuất hàng loạt rẻ hơn 40–100 lần:** Xem bảng tính ở Mục 5 bên dưới.

---

## 3. Lựa chọn Hệ Model Inference Sạch Bản Quyền (Chạy trên Vast.ai A100 80GB)

| Tầng xử lý | Model lựa chọn | Giấy phép | Lý do chọn & Ghi chú thương mại |
| :--- | :--- | :--- | :--- |
| **Video Final (I2V)** | **Wan 2.2 A14B (MoE)** | **Apache 2.0** | Chất lượng điện ảnh tốt nhất phân khúc open-weight; giữ bối cảnh từ Keyframe cực chắc; train Video LoRA mượt qua `musubi-tuner`. |
| **Video Draft / Nhanh** | **Wan 2.2 TI2V-5B** / **LTX-2.5** | Apache 2.0 / Community (<$10M rev) | Dùng khi cần quay nháp siêu tốc kiểm tra nhịp cắt. |
| **Image Keyframe & Ref** | **Qwen-Image (v1 gốc)** *(test đối chứng với FLUX.1 dev trong Sprint 0)* | **Apache 2.0** *(chú ý chỉ dùng bản v1 gốc, tránh bản 2.1+ Research License)* | Bản v1 sạch thương mại 100%, hiển thị chữ tiếng Việt tốt; nếu dùng `FLUX.1 [dev]` cho thương mại sau này cần mua license BFL. |
| **Voiceover Tiếng Việt** | **VieNeu-TTS v3 Turbo** | Open-source | Do cộng đồng VN phát triển, 48kHz, đủ giọng **Bắc – Trung – Nam**, clone giọng nhanh, chạy trực tiếp trên A100 với chi phí `$0`. |
| **SFX Đồng bộ Video** | **Tài sản `SFX_AMBIENCE` sạch bản quyền / FFmpeg Ambient** *(tùy chọn test nội bộ: `MMAudio`)* | **CC0 / Thương mại sạch** *(MMAudio: Code MIT / Weights CC-BY-NC-4.0 — Phi thương mại)* | Checkpoint pretrained của `MMAudio` phát hành theo giấy phép **CC-BY-NC-4.0** (cấm thương mại). Mặc định pipeline chạy chế độ `COMMERCIAL_SAFE` bằng `SFX_AMBIENCE` hoặc nền ambient FFmpeg; chỉ bật `MMAUDIO_NONCOMMERCIAL` khi thử nghiệm nội bộ. |
| **LoRA Training** | **ai-toolkit** (Ảnh) & **musubi-tuner** (Video Wan 2.2) | MIT / Apache 2.0 | Chuẩn cộng đồng, hỗ trợ FP8/BF16 chạy cực nhanh trên A100 80GB. |

---

## 4. Nghiên cứu & Chốt LLM API (Biên kịch, Prompt Compiler & Vision QA)

| Tiêu chí | **Google Gemini API (CHỌN #1)** | Anthropic Claude API | OpenAI API |
| :--- | :--- | :--- | :--- |
| **Model tiêu biểu & Giá (/1M token)** | `Gemini 3.8 Flash` ($0.75–$1.50 / $3.75–$7.50)<br>`Gemini 4 Hydrogen` ($1.50 / $7.50, có Free Tier)<br>`Gemini 3.1 Pro` ($2.00 / $12.00) | `Claude Haiku 5.5` ($0.10 / $0.50)<br>`Claude Sonnet 5.5/5.6` ($2.00 / $10.00) | `GPT-6 Luna` ($0.10 / $0.50)<br>`GPT-6.1 Terra` ($1.00 / $5.00)<br>`GPT-6.2 Sol` ($2.00 / $10.00) |
| **Đọc Video MP4 trực tiếp (Native Video QA)** | **Có (Duy nhất đọc thẳng video + audio gốc)** | Không (phải tách frame) | Không (phải tách frame) |
| **Auto-Caption 60 ảnh Dataset LoRA** | Rất nhanh & siêu rẻ | Chính xác, giá cao hơn trên Sonnet | Tốt |
| **Ngữ cảnh dài (Series 20–50 tập + Tư liệu)** | 1M+ token, giá mềm | 1M token | Có hệ số tăng giá vượt ngưỡng context |
| **Ước tính chi phí / 1 tập 20 giây** | **~$0.002 – $0.006 / tập** | ~$0.008 – $0.020 / tập | ~$0.005 – $0.015 / tập |

**Chốt kiến trúc:** Thiết kế toàn bộ tầng LLM qua `LLMProviderAdapter`. Ban đầu chọn **Google Gemini API** (`ADR-006`), sau đó từ Sprint 0 chuyển mặc định vận hành sang **OpenAI API** (`gpt-4.1-mini` / `gpt-4.1`, tách 4 frame FFmpeg cho Video QA — xem `ADR-009`), đồng thời vẫn giữ nguyên `GeminiRESTAdapter` làm phương án dự phòng. Về Lip-Sync, đã chốt **InfiniteTalk** (Apache-2.0, `ADR-014`) làm mặc định; về SFX, `MMAudio` (`CC-BY-NC-4.0`) chỉ bật ở chế độ `MMAUDIO_NONCOMMERCIAL` (`ADR-010`).

---

## 5. Bài toán Chi phí Sản xuất (Vast.ai A100 80GB vs Commercial API)

Giả định 1 tập phim **15–20 giây** = **4 cảnh × 5 giây**, ưu tiên cảnh/đạo cụ → hệ số reroll trung bình **1.8x**:

| Hạng mục | Self-host Vast.ai A100 80GB (~$0.65–$0.85/giờ) | API Video Thương mại (Seedance / Kling / Veo) |
| :--- | :--- | :--- |
| **Thời gian / Tập 20s** | ~4–6 phút GPU (nhờ giữ nóng toàn bộ model trên 80GB VRAM) | 20s × reroll 3x = 60s video API |
| **Chi phí GPU / API mỗi tập** | **~$0.05 – $0.09 / tập** *(~1.300 – 2.300 VNĐ)* | **~$6.00 – $24.00 / tập** *(~150.000 – 600.000 VNĐ)* |
| **Chi phí Train Image LoRA (60 ảnh)** | ~20 phút trên A100 → **~$0.30 / lần train** | Không hỗ trợ train LoRA riêng |
| **Chi phí Train Video LoRA (Wan 2.2)** | ~2–3 giờ trên A100 → **~$1.80 – $2.50 / lần train** | Không hỗ trợ |
| **Lưu trữ Cloudflare R2 (100GB, Egress $0)** | **~$1.50 / tháng** | — |
