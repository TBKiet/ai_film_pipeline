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

---

## 4. Bài Học Thực Chiến Chủ Đề #2: Thi Tú Tài — Khoa Cử Đại Việt (9:16 Full-Color, `2026-12-28`)

- **Ảnh tư liệu đen trắng vs Phim có màu:** Tuyệt đối **KHÔNG** đưa ảnh tư liệu 1897 đen trắng/sepia qua `VAEEncode` (img2img) hoặc `ReferenceLatent` khi sinh Keyframe — luôn dùng `Qwen-Image v1` T2I có mô tả màu sắc cụ thể từng chất liệu + negative chặn `black and white, monochrome, grayscale, sepia tone, faded daguerreotype`. (Hàm `extract_ref_color_lighting_descriptor` cũng đã xử lý `sat < 0.08` trả mô tả colorization 35mm sống động.)
- **Lỗi cổ phục dễ gặp trên `Qwen-Image v1` & cách trị ngay trong prompt:**
  - Cụm `"winged black phoc dau cap"` bị vẽ thành **cánh chim lông vũ thật** trên mũ! **Cách trị:** mô tả rõ *"black horsehair official gauze caps with two plain smooth flat horizontal oblong side-bars (NOT bird wings, NOT feathers)"* → vẽ chuẩn **`mũ cánh chuồn`** Đại Việt 100%.
  - Cụm `"hair topknot"` đi cùng bối cảnh có từ `"conical hat"` khiến model ghép búi tóc lên đỉnh `nón lá`. **Cách trị:** tách rạch ròi từng nhân vật (lính canh đội `nón lá`, sĩ tử nhìn sau chỉ ghi rõ `nón lá` sạch hoặc không nhắc `topknot`).
- **Kinh nghiệm vận hành ComfyUI + Wan 2.2 14B MoE trên Vast.ai A100 80GB:**
  - **KHÔNG dùng `--highvram`** khi chuyển preset `QUALITY_NEGATIVE_GUARD` ↔ `FAST_4STEP` (dễ giữ cả bản high/low-noise + LoRA trong VRAM dẫn đến `torch.OutOfMemoryError`).
  - **KHÔNG truyền `--normalvram`** ở bản ComfyUI mới nhất (bị `unrecognized arguments`). Chạy **không cờ VRAM** để ComfyUI tự bật dynamic VRAM mặc định: cả 3 clip `FAST_4STEP` (`480×832`, `73f @ 16fps`) chạy mượt ở **`42.6%` VRAM (`45.5 GB` trống)**, tốc độ **`71.9–93.5s`/clip (`$0.021–$0.027`/clip)** trên A100 SXM4 `$1.0561/hr`.
  - Khi render lại riêng Wan 2.2 (`--wan-only`), loại trừ `*qwen*` và `audio/**` khi kéo từ R2 giúp giảm dung lượng kéo từ `64 GB` → **`36 GB`** (cắt gần một nửa thời gian cold-start).
  - **Cỡ chữ phụ đề `libass` FFmpeg trên `1080×1920`:** Với `PlayResY=288` mặc định của `subtitles=`, `FontSize=20` bị phóng quá to (~133px). Dùng **`FontSize=11`, `MarginV=46`, `MarginR=28`** cho phụ đề TikTok/Reels 9:16 gọn đẹp, không che hình ảnh chính.
- **Benchmark thực tế tập 18.125s (`ep01_thi_tu_tai_9x16`):**
  - `Qwen-Image v1` (`720×1280`, 20 steps): `19.33–19.65s`/ảnh warm (`~$0.0057`/ảnh).
  - `Wan 2.2 14B MoE` (`480×832`, `73f @ 16fps`): `QUALITY_NEGATIVE_GUARD` (8 steps, `cfg=3.5`) = `158.55s` (`$0.0465`); `FAST_4STEP` = `71.92–93.49s` (`$0.0211–$0.0274`).
  - `VieNeu-TTS v3 Turbo` (ONNX CPU, giọng kể `Thiện Minh`): 4 câu tổng `10.24s` thoại chạy trong ~11s (`$0.00` GPU).
  - Tổng thực chi cả phiên + retry cold-start (Vast.ai): `$9.07` → **`$7.68`** (**`$1.39`**).

### Bài học nâng cấp v2 (`2026-12-29` — `928×1664`, `720×1280`, `MCI + RealESRGAN`, `PlayResY=682`)
- **Tuyệt đối KHÔNG ghi danh từ cấm dạng phủ định (`NO palm trees`, `NO braid`, `NO conical hat`, `NO phoenix`, `NO bang vang`) trong Prompt dương của `Qwen-Image v1`:** Model vẫn bị *negation bleed* và vẽ ra đúng những thứ bị nhắc tên! Chỉ mô tả thuần vật thể **CÓ MẶT** trong cảnh (*"solid smooth plain crimson silk back"*, *"completely blank empty black-lacquered tablet"*, *"bareheaded young man with small crown bun wrapped in black cloth headband"*, *"dense bamboo hedges and gnarled banyan trees"*); đẩy toàn bộ từ cấm sang `negative_prompt`.
- **Benchmark Wan 2.2 14B `720×1280` trên A100 80GB PCIe (`$0.8022/hr`):**
  - `LIGHTX2V_6STEP` (`steps=6, high_end_step=3, cfg=1.0, lightx2v=1.0`, `73–81f`): **`218.6s–244.4s` / clip (`$0.0487–$0.0545`)**, VRAM đỉnh `42.6%`, hậu cảnh sắc nét hoàn toàn và chuyển động vật lý thật rõ khi prompt dùng động từ hành động cụ thể.
  - `QUALITY_25STEP` (`steps=25, high_end_step=12, high/low_cfg=3.5, lightx2v=0.0`, `77f`): đo thực tế **`68.67s/bước`** ở tầng high-noise → ước tính **`~28.5 phút` (`~$0.38/clip`)**, đắt và chậm gấp ~7× so với `LIGHTX2V_6STEP`.
- **Phụ đề dọc 9:16 với `libass`:** Không truyền `.srt` trực tiếp cho `subtitles=` (do mặc định `PlayResY=288` phóng chữ `FontSize=19` lên ~127px). Chuyển sang `.ass` với **`PlayResX=384, PlayResY=682`** + tách câu dài >9 từ thành cue ≤2 dòng: `FontSize=19`, `MarginV=95`, `MarginR=36` hiển thị sắc nét đúng ~53px chuẩn TikTok/Reels.
- **Tăng fps & upscale:** Luôn dùng **`MCI` (optical flow)** hoặc `RIFE` thay cho `blend` (hết bóng ma), kết hợp **`RealESRGAN_x2plus.pth` CUDA** trên GPU thay cho Lanczos (sắc nét vượt trội).
- **Tổng thực chi phiên v2:** **`$0.94`** (`$7.64 → $6.70`, gồm 14p cold-start, 7 ảnh `928×1664`, A/B test, 4 clip `720×1280`, GPU `MCI + RealESRGAN`).


### Bài học sản xuất v3 (`2026-12-29` — Chốt áo ngũ thân cổ đứng, Khử *negation bleed*, Bỏ MCI & RealESRGAN)
- **Chốt cổ phục theo triều đại:** Trong `seeds/demo_other_themes/khoa_cu_dai_viet/`, `style_pack` thời Nguyễn (TK19) dùng **áo ngũ thân cổ đứng cài khuy vải chéo bên phải + khăn vấn đen trùm kín tóc** (đã tắt mục `áo giao lĩnh nho sinh` ở gói thời Nguyễn; vẫn giữ trong seed cho các gói thời Lê).
- **Kinh nghiệm xương máu với *negation bleed* trên `Qwen-Image v1`:** Ghi `NO giant phoenix`, `NO white rubber soles`, `NO glass chimney`, `NO palm trees`, hoặc đặt từ tiếng Việt `(bang vang)` trong positive prompt sẽ khiến Qwen **vẽ chính vật đó** (ra phượng hoàng khổng lồ, giày đế trắng, chữ *"băng văng"*). Chỉ dùng câu **thuần khẳng định** trong positive prompt; mọi điều cấm để 100% ở `negative_prompt`. (Riêng khuy áo ngũ thân cài chéo bên phải vẫn hay bị Qwen vẽ dọc giữa ngực → cần train LoRA `vn_khoacu_tutai_style` để khóa chắc.)
- **RIFE vs `MCI` vs giữ nguyên `16fps`:** `MCI` (FFmpeg optical flow) tạo **bóng kép** rõ rệt ở vật chuyển động nhanh (đầu bút). Khi chưa có `flownet.pkl` đúng chuẩn cho `RIFE v4.25`, **giữ nguyên `16fps` gốc sạch hơn nhiều** so với nội suy giả.
- **`RealESRGAN_x2plus` vs `lanczos + unsharp + grain`:** `RealESRGAN_x2plus` làm mịn da và vải cotton như nhựa/tranh sơn dầu; đổi sang **`scale=1080:1920:flags=lanczos,unsharp=5:5:0.45:3:3:0.0`** kèm `grain=6` giữ nguyên thớ vải, đường may và chất da tự nhiên.
- **Per-shot SFX thay vì 1 nền noise suốt video:** Không kéo nền mưa sang cảnh đã tạnh; tách riêng mưa Cảnh 1–3 (fade out cuối Cảnh 3) và 2 nhịp trống đại lễ trầm hùng ở Cảnh 4. Lưu ý container `baokiet/vnfilm-a100-comfy:v1` chưa cài sẵn `accelerate`/`cv2` nên `ComfyUI-MMAudio` & `ComfyUI-VideoHelperSuite` import failed (cần bổ sung ở bản Docker image `v2` nếu muốn dùng MMAudio nội bộ `CC-BY-NC-4.0`).
