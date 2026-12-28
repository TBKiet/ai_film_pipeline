# Project Memory — Tri Thức Miền Việt Nam & Kinh Nghiệm Tinh Chỉnh AI

> File bộ nhớ tích lũy các bài học thực chiến về văn hóa/lịch sử Việt Nam, kỹ thuật prompt/LoRA và các lỗi phổ biến cần tránh khi chạy AI Video Pipeline. Cập nhật file này mỗi khi phát hiện lỗi hoặc công thức tune mới hiệu quả!

---

## 1. Công Thức Vàng Cho Phim Ngắn AI Việt Nam (15–20 Giây)

- **Cấu trúc thời lượng tối ưu:** 15–20 giây = **3–4 cảnh × 5 giây** (điểm ngọt ổn định nhất của Wan 2.2 I2V).
- **Nhịp lời dẫn tiếng Việt:** Trung bình **2.4 – 2.6 từ/giây** cho giọng kể trầm ấm điện ảnh → Tập 20 giây lý tưởng chỉ nên dài **38 – 48 từ** để có khoảng thở cho âm thanh hiện trường & nhạc nền.
- **Chiến lược ưu tiên cảnh (Nhân vật ≤ 20%):**
  - Ưu tiên Extreme Wide (toàn cảnh thiên nhiên/kiến trúc), Medium Wide (bóng lưng/góc xa hòa vào bối cảnh), Atmospheric Close-up (đạo cụ, bàn tay, ánh sáng đèn dầu, giọt mưa, khói).
  - Tránh cận mặt đối thoại trực diện (giảm mạnh rủi ro méo mặt, uncanny valley và lỗi lip-sync).
- **Quy tắc Keyframe-First I2V:** Luôn sinh ảnh Keyframe sắc nét bằng Image Model + LoRA VN trước, duyệt đạt ở Cổng 1 rồi mới chạy Wan 2.2 I2V. Không dùng Text-to-Video thuần cho cảnh lịch sử VN.
- **Quy tắc Tỉa Đuôi Clip AI (LosslessCut):** Video AI 5 giây thường hay xuất hiện biến dạng nhẹ ở `0.3–0.6s` cuối → mặc định cấu hình cắt tỉa `0.3s` cuối trên LosslessCut Editor trước khi nối cảnh.

---

## 2. Bệnh Kinh Niên Của Model Gốc Với Bối Cảnh Việt Nam & Cách Trị

| Lỗi thường gặp (Failure Tag) | Nguyên nhân | Biện pháp phòng trị bắt buộc |
| :--- | :--- | :--- |
| **`lai_trung_quoc`** | Model gốc TQ (Wan/Qwen) mặc định vẽ mái đao cong, đèn lồng đỏ, biển hiệu chữ Hán, quân phục cổ trang TQ. | Bắt buộc chèn Negative Prompt (`Chinese curved pagoda roof, red lanterns, Chinese characters, hanzi, modern Chinese uniform`) + Dùng Từ điển Ontology mô tả vật liệu VN + Train Image LoRA từ ảnh VN sạch. |
| **`sai_thoi_ky_1968`** | Model phương Tây nghe "Vietnam War" tự động vẽ trực thăng Huey, súng M16, lính Mỹ, rừng dừa Nam Bộ (nhầm 1968 vào 1954). | Tách rạch ròi từng giai đoạn trong Style Pack; với **Điện Biên Phủ 1954** phải mô tả rõ địa hình Tây Bắc, đất đỏ, hầm chữ A kè gỗ, mũ nan bọc lưới cài lá, xe đạp thồ và cấm tuyệt đối khí tài 1968. |
| **`mau_khong_dong_nhat`** | 4 cảnh sinh độc lập có tông màu & độ tương phản lệch nhau khi ghép lại. | Dùng chung 1 ảnh mỏ neo màu (IP-Adapter nhẹ) khi gen 4 Keyframe + áp chung 1 file **Color LUT (`.cube`) + Film Grain** ở bước hậu kỳ FFmpeg. |
| **`phu_de_sai_dau_vn`** | Dùng ASR thuần nhận diện lại giọng TTS đôi khi sai dấu/tên riêng lịch sử (VD: "Mường Thanh", "Hoàng Cầm"). | Dùng **Forced Alignment** khớp trực tiếp văn bản kịch bản gốc đã duyệt với file WAV của VieNeu-TTS để lấy timestamp chính xác từng từ (0% sai chính tả). |
| **`chu_bi_tiktok_che`** | Đặt phụ đề quá sát đáy hoặc quá sát mép phải bị nút tim/comment/caption TikTok che mất. | Bắt buộc giữ phụ đề trong **Safe Zone 9:16** (`MarginV >= 75px` ở độ phân giải chuẩn, tránh 15% đáy và 15% mép phải dưới). |

---

## 3. Ghi Chú Kỹ Thuật Đặc Thù Cho Pilot #1: Trận Điện Biên Phủ (1954)

- **Trigger LoRA:** `vn_dbp1954_style`
- **4 trụ cột hình ảnh đặc trưng cần ưu tiên xuất hiện:**
  1. Địa hình lòng chảo Mường Thanh & đồi đất đỏ Tây Bắc trong sương sớm.
  2. Hệ thống giao thông hào đất đỏ kè tre nứa/gỗ rừng & hầm chữ A ánh đèn dầu.
  3. Đạo cụ biểu tượng 1954: xe đạp thồ buộc cọc tre, mũ nan bọc lưới cài lá, áo trấn thủ, bếp Hoàng Cầm, pháo kéo dây thừng.
  4. Ánh sáng phim nhựa 35mm cổ điển (đất đỏ trầm, xanh rêu sẫm, khói xám bạc, ngược sáng qua sương).
- **Nhật ký thử nghiệm thực tế (Benchmark Sprint 0 trên Vast.ai NVIDIA A100 80GB — 2026-12-27):**
  - **Hạ tầng & Cold-Start từ Cloudflare R2 (`vnfilm-models-mirror`):**
    - Đã đồng bộ đủ **11/11 Base Models sạch bản quyền Apache 2.0/MIT (`70.43 GB`)** lên R2.
    - Kéo `70.43 GB` từ R2 về `/data/models` trên A100 80GB bằng `rclone` đa luồng mất **`175.9s – 225.5s` (~2.9–3.7 phút, phí egress `$0.00`)**.
    - Lưu ý container: ComfyUI bản mới (`comfy_kitchen` dùng PEP-585 `list[int]` trong `@torch.library.custom_op`) yêu cầu **`pytorch/pytorch:2.8.0-cuda12.8-cudnn9-runtime`** (PyTorch 2.5.1 bị crash khi khởi động).
  - **Tốc độ & Chi phí thực tế (Steady-State trên A100 80GB `~$1.00/giờ`):**
    - **Biên dịch 4 Prompt (`OpenAI gpt-4.1-mini`):** **`$0.0046 / tập`**.
    - **4× `Qwen-Image v1` Keyframes (`720×1280`, 20 steps, `ModelSamplingAuraFlow shift=3.1`):** Cold frame đầu `97.99s` (nạp model vào VRAM), các frame giữ nóng VRAM chỉ **`22.48s – 27.30s / ảnh`** → 4 ảnh warm ≈ `96s` (**`~$0.0267 / tập`**). Chốt **`Qwen-Image v1` (Apache 2.0)** làm Image Base Model thương mại chính thức.
    - **4× `Wan 2.2 14B MoE I2V` + LightX2V 4-step (`480×832`, 81 frames @ 16fps ≈ `5.06s/clip`, `ModelSamplingSD3 shift=5.0`):** Clip 1 `74.81s` (`$0.0208`), Clip 2 `49.00s` (`$0.0137`), Clip 3 `52.82s` (`$0.0147`), Clip 4 `51.37s` (`$0.0143`) → tổng 4 clip = `228.0s` (**`$0.0635 / tập`**).
    - **Âm thanh (`MMAudio` 4 clip SFX hiện trường + `VieNeu-TTS v3 Turbo` 48kHz giọng Bắc `Thiện Minh`):** `VieNeu-TTS v3 Turbo` chạy ONNX mượt trực tiếp trên CPU/Mac (`$0.00` GPU, dùng venv riêng tránh xung đột `transformers`/`huggingface-hub` với ComfyUI); `MMAudio` trên A100 ~15s tổng (**`~$0.0040 / tập`**).
    - **Hậu kỳ FFmpeg cục bộ:** Bản `LOSSLESS` (`-c:v copy`, tự tỉa `0.3s` đuôi AI mỗi cảnh → `19.35s`) xuất trong **`84 ms`**; bản `MASTER_RENDER` (`kodak_35mm_warm_1954.cube` + hạt phim 35mm + phụ đề Forced Alignment `MarginV=75` + SFX sidechain ducking dưới giọng đọc + 2-pass `loudnorm`) xuất trong **`2117 ms`**, đạt **`-14.28 LUFS`**.
    - **Tổng chi phí Steady-State cho 1 tập 20 giây:** **`~$0.0988 / tập`** (**đạt chuẩn `< $0.10 / tập`**!).
  - **Quan sát văn hóa quan trọng trên Baseline `Qwen-Image v1` (chưa nạp LoRA v0.1):**
    - Khi có `Prompt Ontology` + Negative Guardrails, model gốc vẽ **rất chuẩn** địa hình sương mù lòng chảo núi đá vôi Tây Bắc, giao thông hào đất đỏ kè cọc tre, hầm chữ A lợp tre rêu, xe đạp thồ buộc cọc tre chở bao tải gạo, đèn dầu và áo trấn thủ chần bông (**`0%` mái đao/đèn lồng/chữ Hán TQ, `0%` trực thăng/M16 năm 1968**).
    - Tuy nhiên ở Cảnh 2 & 3, cụm *"hand-woven Vietnamese bamboo helmet camouflaged with forest leaves"* của model gốc bị trôi nhẹ sang dáng **nón đan mắt cáo hình chóp (`nón lá` thưa cài lá)** thay vì dáng **mũ nan đan vòm tròn kiểu Điện Biên 1954**. Đây chính là chi tiết đắt giá mà `Image LoRA v0.1` (huấn luyện từ bộ 55 ảnh tư liệu sạch đã chuẩn bị sẵn trên R2 `datasets/vn-dien-bien-phu-1954/v0.1-alpha/dataset_v01.tar.gz`) sẽ khóa chuẩn xác ở bước tiếp theo.
