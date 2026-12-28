# Kế Hoạch & Kiến Trúc Pipeline Sản Xuất Phim AI Ngắn (15–20s) Đậm Chất Việt Nam

> [!IMPORTANT]
> **Định vị chiến lược cốt lõi:** Tập trung sản xuất phim ngắn nhiều tập (15–20 giây/tập), **ưu tiên bối cảnh/không gian điện ảnh** (ít tập trung cận mặt nhân vật), khởi đầu bằng **chủ đề Thời chiến Việt Nam**, vận hành inference trên **Cloud GPU qua SSH (ComfyUI + Open-weight Models + Custom LoRA)** và đóng gói toàn bộ thông số/tài sản đã tinh chỉnh thành **"Gói Phong Cách Việt Nam" (Vietnam Style Pack)** để sản xuất hàng loạt trên giao diện **100% tiếng Việt**.

---

## 1. Nghiên Cứu Thị Trường: Công Cụ, Model, Chất Lượng & Chi Phí

### 1.1. Đánh giá 5 nguồn tham khảo chính

| Công cụ / Repo | Bản chất & Kiến trúc | Điểm mạnh nổi bật | Điểm yếu / Rào cản với dự án | Giấy phép (License) | Bài học áp dụng cho Pipeline của ta |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **[ComfyUI](https://github.com/comfyanonymous/ComfyUI)** | Engine tạo ảnh/video/âm thanh dạng Node (Python, có Headless REST/WebSocket API) | Chuẩn công nghiệp cho self-host; nạp được **LoRA Việt Nam**, IP-Adapter, ControlNet, First/Last-Frame I2V; **không bị kiểm duyệt nội dung chiến tranh**; chạy cực tốt trên Cloud GPU qua SSH. | Giao diện Node kỹ thuật rất khó dùng cho biên kịch/editor không chuyên; không có sẵn quản lý series hay timeline hậu kỳ. | GPL-3.0 (Miễn phí thương mại cho sản phẩm đầu ra) | **Dùng làm lõi Inference Engine** chạy ẩn trên Cloud GPU, ẩn hoàn toàn Node phức tạp sau giao diện Web Tiếng Việt. |
| **[DramaClaw](https://github.com/dramaclaw/dramaclaw)** (~5.5k ⭐) | Hệ thống sản xuất phim ngắn AI tự host (Python + Web UI + Docker + `dramaclaw-gateway`) | Rất hoàn chỉnh: có Agent đạo diễn (*Xia Director*), Canvas vô tận (*XiaHua*), **3D Previz Stage**, luồng nhiều tập (*XiaJi*), đã hỗ trợ **ComfyUI + API thương mại** và có bản dịch `README_vi.md`. | Kiến trúc lớn/nặng (canvas tự do hơi phức tạp cho quy trình đóng khuôn sản xuất hàng loạt); tối ưu theo thói quen làm "manju/truyện tranh động" Trung Quốc. | **Elastic License 2.0** (Dùng nội bộ làm phim bán được, **CẤM** đóng gói bán lại dạng SaaS cho bên thứ 3) | **Tham khảo kiến trúc Gateway & Asset Library.** Có thể dựng thử trong Phase 0 để học UX, nhưng nếu muốn toàn quyền sở hữu & tối ưu SSH GPU + Style Pack VN thì nên tự xây Web Studio gọn nhẹ. |
| **[Moyin Creator](https://github.com/MemeCalculate/moyin-creator)** (~4.9k ⭐) | Ứng dụng Desktop (Electron + React + TS + Tailwind) theo luồng tuyến tính 5 bước | Luồng làm việc cực rõ ràng: `Kịch bản → Nhân vật → Bối cảnh → Đạo diễn → S-Class`; có **Character Bible (6 lớp neo danh tính)**, tạo bối cảnh đa góc nhìn, ghép lưới khung hình đầu (N×N). | Phụ thuộc nặng vào API thương mại TQ (Seedance 2.5, MAGI-2, SkyReels-V4); không tối ưu cho self-host ComfyUI SSH; giao diện Trung/Anh. | **AGPL-3.0** (Copyleft chặt: sửa đổi & vận hành mạng phải mở mã nguồn hoặc mua license thương mại) | **Học trọn vẹn luồng tuyến tính 5–6 bước & cơ chế Bible/Multi-view Scene** — dễ dùng hơn hẳn dạng canvas tự do cho đội ngũ vận hành tại Việt Nam. |
| **[Cinecode](https://github.com/sarpstar/cinecode)** (~3.5k ⭐) | Bộ công cụ để AI Coding Agent viết phim bằng code thuần (Three.js/Canvas + Headless Chrome + FFmpeg) | Render xác định 100% (không lỗi biến dạng AI); cực kỳ thông minh về quy trình đạo diễn: **duyệt 2 Style Frame trước khi render**, **lưu format series để làm tập sau**, **mastering âm thanh -14 LUFS**, kiểm duyệt tự động (Cold-eye QA). | Không dùng model diffusion tạo ảnh/video → **không tạo được cảnh chiến tranh điện ảnh tả thực**. Chỉ hợp motion graphics, explainer, infographic. | MIT | **Học tư duy quy trình:** Cổng duyệt 2 khung hình mẫu, lưu Format/Style Pack cho series, tự động mastering âm thanh -14 LUFS và bộ kiểm lỗi hậu kỳ bằng FFmpeg. |
| **[Awesome-Seedance](https://github.com/ZeroLu/awesome-seedance)** (~2.9k ⭐) | Thư viện tổng hợp Prompt & kỹ thuật điều khiển Seedance 2.0/2.5 | Kho mẫu prompt chia cảnh theo mốc giây cực chuẩn cho clip 15s (VD: `[00-05s] Shot 1... [05-10s] Shot 2... [10-15s] Shot 3`), cú pháp máy quay điện ảnh, điều khiển ánh sáng & cảm xúc. | Không phải phần mềm chạy pipeline; chỉ là tài liệu prompt và danh sách nhà cung cấp API trung gian. | MIT | **Học cấu trúc Prompt đa cảnh (Timestamped Director Prompt)** để xây bộ **Prompt Compiler** tự động chia kịch bản 15–20s thành 3–5 shot nhất quán. |

---

### 1.2. So sánh Hệ sinh thái Model AI (Hình ảnh, Video, Giọng nói, Âm thanh)

> [!WARNING]
> **Hai "cái bẫy" chí mạng với chủ đề Thời chiến Việt Nam nếu dùng API thương mại (Seedance, Kling, Veo, Runway, Sora):**
> 1. **Bẫy kiểm duyệt (Safety/Violence Filter):** Các API thương mại thường xuyên từ chối hoặc làm mờ prompt chứa yếu tố chiến tranh (bom đạn, khói lửa, súng, hầm hào, bộ đội, tàn tích). Self-host mô hình mã nguồn mở trên ComfyUI + Cloud GPU giúp **0% bị chặn kiểm duyệt**.
> 2. **Bẫy thiên kiến văn hóa ("Lai Tàu / Lai Hollywood"):** Model gốc chưa tune khi nhận từ khóa "Vietnam war" sẽ tạo lính Mỹ/trực thăng kiểu Hollywood (model phương Tây) hoặc mái ngói cong/lồng đèn/quân phục Trung Quốc (model Trung Quốc). Chỉ có **Self-host + Train LoRA Việt Nam riêng** mới giải quyết triệt để được chất Việt Nam!

#### A. Video Generation Models (Ưu tiên Self-host trên Cloud GPU qua SSH)

| Model | Loại | Chất lượng & Thế mạnh | Yêu cầu VRAM | Chi phí ước tính | Giấy phép | Khuyến nghị cho Pipeline |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Wan 2.2 A14B (MoE)** | Open-weight (ComfyUI) | **Vua chất lượng điện ảnh mã nguồn mở**; kiến trúc 2 chuyên gia (High/Low noise), Image-to-Video (I2V) giữ bối cảnh siêu tốt, train LoRA mượt qua `musubi-tuner`. | 24GB (FP8/GGUF) / **48GB (L40S chuẩn nhất)** | ~\$0.50–\$1.09/giờ GPU | **Apache 2.0** (Thương mại thoải mái) | **Lựa chọn chính (Final Render)** cho các cảnh điện ảnh 5 giây. |
| **Wan 2.2 TI2V-5B** | Open-weight (ComfyUI) | Nhanh, nhẹ, hỗ trợ cả Text-to-Video & Image-to-Video 720p@24fps. | 12–16GB (chạy mượt trên RTX 4090) | ~\$0.35–\$0.46/giờ GPU | **Apache 2.0** | **Lựa chọn phụ (Draft / Batch tốc độ cao)** khi test nhịp phim. |
| **LTX-2.5 (22B / Distilled)** | Open-weight (ComfyUI) | Tốc độ render nhanh gấp 2–3 lần; hỗ trợ **sinh âm thanh đồng bộ (native audio)** và multi-shot. | 16–24GB (Quantized) / 32GB+ | ~\$0.45–\$1.00/giờ GPU | Community License (Miễn phí thương mại nếu doanh thu < \$10M/năm) | **Rất hợp làm Previz / Nháp động nhanh** trước khi chốt render Wan 2.2. |
| **HunyuanVideo 1.5 (8.3B)** | Open-weight (ComfyUI) | Vật lý chuyển động và tuân thủ prompt rất tốt, có module upscale 1080p. | 16–24GB | ~\$0.35–\$0.74/giờ GPU | Custom Tencent (cần kiểm tra giới hạn lãnh thổ/thương mại) | Dự phòng nếu cần cảnh chuyển động vật lý phức tạp. |
| **Seedance 2.5 / 2.6** | Commercial API | Mạch truyện đa cảnh 15s rất mượt, hỗ trợ 4K, âm thanh gốc. | Không cần GPU | **\$0.10 – \$0.62 / giây** (Flash đến 1080p) | Thương mại API | **Adapter tùy chọn (Hybrid)** cho các cảnh đời sống/học đường không dính filter chiến tranh. |
| **Veo 3.1 / Lite & Kling 3.0/4.0** | Commercial API | Veo 3.1 Lite rẻ (\$0.03–\$0.05/s) & vật lý tốt; Kling mạnh về hành động. | Không cần GPU | **\$0.03 – \$0.40 / giây** | Thương mại API | Chỉ dùng bổ trợ, không làm lõi chính vì không nạp được LoRA VN & dễ dính filter. |

#### B. Image Generation Models (Tạo Keyframe & Ảnh Ref chất Việt Nam)

> [!TIP]
> **Chiến lược "Ảnh chuẩn trước, Video sau" (Keyframe-First I2V):** Thay vì tạo video thẳng từ chữ (Text-to-Video rất dễ sai bối cảnh VN và tốn GPU để quay lại), ta dùng Image Model + **LoRA bối cảnh Việt Nam** để tạo từng **Khung hình đầu (Keyframe)** sắc nét, người dùng duyệt đạt 100% chất Việt Nam rồi mới đưa vào Wan 2.2 I2V để thổi chuyển động!

| Model tạo ảnh | Điểm mạnh | Lưu ý bản quyền thương mại | Vai trò đề xuất |
| :--- | :--- | :--- | :--- |
| **FLUX.1 [dev]** | Tả thực xuất sắc, hệ sinh thái LoRA (`ai-toolkit`, `Kohya`), ControlNet, Kontext mạnh nhất. | **Lưu ý:** Mặc định là *Non-Commercial License* khi tự host kinh doanh (cần mua license từ Black Forest Labs nếu vận hành thương mại quy mô lớn). | Dùng trong **Phase 0 R&D / Nội bộ** hoặc mua license BFL nếu chốt làm model chủ lực. |
| **Qwen-Image (v1 / Edit)** | Tốt vượt trội về **bố cục và hiển thị chữ tiếng Việt** (rất quan trọng nếu cảnh thời chiến có khẩu hiệu, bảng hiệu cũ, thư tay!). | Bản phát hành **v1 gốc là Apache 2.0** (thương mại tự do); lưu ý các bản 2.1+ chuyển sang Research License. | Rất mạnh cho **chỉnh sửa bối cảnh (Image Edit)** và cảnh có chữ/biển hiệu Việt Nam. |
| **FLUX.1 [schnell] / Z-Image-Turbo** | Sinh ảnh siêu nhanh (4–8 steps), chi phí GPU gần như bằng 0. | **Apache 2.0** | Dùng tạo nhanh bản phác thảo storyboard/ref trước khi nâng cấp chất lượng. |

#### C. Giọng đọc tiếng Việt (TTS) & Âm thanh (SFX / BGM)

| Thành phần | Công cụ đề xuất | Đặc điểm cho thị trường Việt Nam | Chi phí |
| :--- | :--- | :--- | :--- |
| **Voiceover (Tự host / Miễn phí)** | **VieNeu-TTS v3 Turbo** | Do cộng đồng VN phát triển; chuẩn âm thanh 48kHz, hỗ trợ đủ **giọng Bắc – Trung – Nam**, clone giọng nhanh, có API chuẩn OpenAI, chạy được trên cùng Cloud GPU. | Miễn phí (chỉ tốn vài giây GPU) |
| **Voiceover (Tự host dự phòng)** | **F5-TTS Vietnamese** | Clone giọng zero-shot tự nhiên, giữ dấu thanh điệu tốt (cần kiểm tra license từng checkpoint fine-tune). | Miễn phí |
| **Voiceover (Thương mại cao cấp)** | **Vbee / FPT.AI / ElevenLabs** | Vbee & FPT.AI rất chuẩn ngữ điệu phát thanh/tài liệu Việt Nam; ElevenLabs mạnh về biểu cảm điện ảnh. | ~\$5 – \$22/tháng hoặc trả theo ký tự |
| **SFX đồng bộ hình ảnh** | **MMAudio** (Open-source trên ComfyUI) | Nhận trực tiếp clip video vừa gen → tự tạo âm thanh hiện trường khớp khung hình (mưa rừng, lửa cháy, bước chân bùn, tiếng gió, bom nổ xa). | Miễn phí (chạy trên Cloud GPU) |
| **Nhạc nền (BGM)** | Kho nhạc nền bản quyền sạch (Sáo trúc, Đàn bầu, Dây trầm) + AI Music (ACE-Step / Suno) | Chủ đề thời chiến VN cần nhạc cụ dân tộc/giao hưởng tinh tế; nên lưu sẵn 15–30 bản nhạc sạch trong Style Pack để tái sử dụng, tránh bị dính bản quyền YouTube/TikTok. | Miễn phí / Mua đứt 1 lần |

---

### 1.3. Bài toán Kinh tế: So sánh Chi phí Sản xuất 1 Tập Phim (15–20 giây)

Giả định 1 tập phim **15–20 giây** gồm **4 cảnh × 5 giây** (ưu tiên cảnh/không gian, ít cận mặt nhân vật → tỷ lệ phải quay lại / reroll thấp, khoảng **1.8x – 2.5x** thay vì 5–8x như phim tập trung thoại nhân vật):

| Hạng mục | Phương án A: Self-host ComfyUI trên Cloud GPU (SSH) | Phương án B: Dùng API Thương mại (Seedance / Kling / Veo) |
| :--- | :--- | :--- |
| **Hạ tầng thuê** | **Vast.ai / RunPod L40S (48GB)**: ~\$0.55 – \$1.09/giờ *(hoặc RTX 4090 ~\$0.35 – \$0.46/giờ)* | Không thuê GPU, trả tiền theo mỗi giây video gen ra |
| **Thời gian / Số lượt gen mỗi tập** | ~8–12 phút GPU/tập (8–10 ảnh Keyframe + 8 clip 5s Wan 2.2 + Upscale + MMAudio + VieNeu-TTS) | 20s × hệ số reroll 3x = 60 giây video API + chi phí tạo ảnh & TTS |
| **Chi phí ước tính / 1 tập (15–20s)** | **~\$0.12 – \$0.25 / tập** *(~3.000 – 6.500 VNĐ/tập)* | **~\$6.00 – \$24.00 / tập** *(~150.000 – 600.000 VNĐ/tập)* |
| **Chi phí sản xuất lô 100 tập** | **~\$15 – \$25** (+ ~\$20–\$50 chi phí train LoRA ban đầu) | **~\$600 – \$2.400** |
| **Khả năng tune chất Việt Nam** | **Tuyệt đối** (LoRA riêng + Negative Prompt + ControlNet) | Rất hạn chế (chỉ dựa vào prompt + ảnh ref) |
| **Rủi ro bị chặn cảnh chiến tranh** | **0%** | **Cao** (đặc biệt với cháy nổ, bom đạn, vũ khí) |

> [!TIP]
> **Kết luận chiến lược:** Chạy **Self-host ComfyUI trên Cloud GPU (L40S 48GB trên Vast.ai hoặc RunPod Network Volume) qua SSH** tiết kiệm gấp **30–80 lần** chi phí cho sản xuất hàng loạt, đồng thời là con đường duy nhất để **sở hữu tài sản phong cách Việt Nam (LoRA + Style Pack)** và **không bị kiểm duyệt nội dung chiến tranh**.

---

## 2. Phân Tích Yêu Cầu & Gợi Ý Bổ Sung Đầu Vào (Input Specification)

### 2.1. Phân tích các lợi thế chiến lược từ yêu cầu của bạn
1. **Độ dài 15–20 giây/tập:** Đây là "điểm ngọt" (sweet spot) hoàn hảo cho TikTok, Facebook Reels, YouTube Shorts và cực kỳ khớp với năng lực của AI Video hiện tại (1 clip AI ổn định nhất ở 4–5 giây → 1 tập chỉ cần đúng **3–4 cảnh** nối nhau mượt mà!).
2. **Ưu tiên cảnh nhiều, ít tập trung nhân vật:** Quyết định cực kỳ thông minh! Cảnh thiên nhiên, kiến trúc, đạo cụ, bóng lưng nhân vật từ xa hoặc chi tiết bàn tay giúp:
   - Loại bỏ gần như hoàn toàn lỗi biến dạng khuôn mặt và lệch khẩu hình (lip-sync).
   - Giảm tỷ lệ reroll xuống dưới 2 lần/cảnh → cực rẻ khi sản xuất hàng loạt.
   - Tạo phong cách nghệ thuật điện ảnh giàu cảm xúc (environmental storytelling — kể chuyện qua không gian và lời dẫn).
3. **Bắt đầu từ Thời chiến → mở rộng sang Đời sống, Học đường:** Nếu thiết kế tốt khái niệm **Style Pack (Gói Phong Cách)** ngay từ đầu, việc chuyển từ *Thời chiến* sang *Học đường VN (áo dài trắng, phượng vĩ, bảng xanh phấn trắng, xe đạp)* hay *Đời sống hằng ngày (ngõ nhỏ Hà Nội, cà phê vỉa hè Sài Gòn)* chỉ đơn giản là **tạo thêm 1 Style Pack mới**, không phải sửa bất kỳ dòng code nào của pipeline!

### 2.2. Gợi ý bổ sung Input cho bước "Nhận Script + Ảnh Ref"

Nếu chỉ nhận vào *1 đoạn Script + vài ảnh Ref*, hệ thống sẽ thường xuyên sinh sai giai đoạn lịch sử, sai vùng miền hoặc sai tông cảm xúc. Đề xuất thiết kế biểu mẫu nhập liệu (**Phiếu Đạo Diễn / Creative Brief**) gồm 3 nhóm:

#### Nhóm 1: Đầu vào cốt lõi (Bắt buộc)
1. **Kịch bản / Ý tưởng (Script Input):** Hỗ trợ 3 chế độ nhập:
   - *Ý tưởng ngắn (1–3 câu):* AI Biên kịch tự triển khai thành kịch bản phân cảnh 15–20s.
   - *Kịch bản chi tiết từng cảnh:* Người dùng tự ghi rõ Cảnh 1, 2, 3, 4 và lời dẫn.
   - *Kịch bản nguyên Series (nhiều tập):* Hệ thống tự chia nhỏ thành danh sách các tập 15–20s liên kết mạch truyện.
2. **Ảnh tham chiếu (Reference Images — Tùy chọn):**
   - Upload ảnh theo từng thẻ phân loại: `Bối cảnh chính`, `Trang phục/Đạo cụ`, `Bảng màu/Ánh sáng`.
   - Nếu **chưa có ảnh**, hệ thống tự động gọi **Bộ tạo ảnh Ref chuẩn Việt Nam** (sử dụng Style Pack đã chọn) để sinh ra 3–4 phương án cho người dùng chọn/chỉnh trước khi đi tiếp.

#### Nhóm 2: Đầu vào "Định danh Việt Nam" (Đề xuất bổ sung — cực kỳ quan trọng)
3. **Chủ đề & Giai đoạn lịch sử (Theme & Era Preset):**
   - *Ví dụ với chủ đề Thời chiến:* Phải tách rõ **1945–1954 (Kháng chiến chống Pháp — Việt Bắc, Điện Biên Phủ, áo trấn thủ, mũ nan bọc lưới)** vs. **1965–1975 (Kháng chiến chống Mỹ — Đường Trường Sơn, mũ cối, dép cao su, hầm chữ A, áo bà ba khăn rằn Nam Bộ, Hà Nội 1972)**. Tránh tuyệt đối lỗi lịch sử khiến khán giả VN phản ứng.
4. **Vùng miền địa lý (Region Context):**
   - `Bắc Bộ` (lũy tre làng, đồng lúa, nhà ngói/nhà tranh vách đất, núi đá vôi, sương mù).
   - `Trung Bộ / Trường Sơn` (đất đỏ bazan, rừng già nhiệt đới, suối đá, mưa rừng, cầu tre).
   - `Nam Bộ` (sông nước kênh rạch, rừng tràm/đước, xuồng ba lá, bưng biền).
   - *Tự động đồng bộ cả hình ảnh lẫn vùng giọng đọc Voiceover!*
5. **Mức độ xuất hiện nhân vật (Character Focus Slider):**
   - `Mức 0`: Thuần phong cảnh & tĩnh vật/đạo cụ (đèn dầu, lá thư tay, đôi dép cao su, vệt khói trên đồng).
   - `Mức 1 (Khuyên dùng)`: Nhân vật phụ trợ trong cảnh rộng (bóng lưng đi trong sương, góc quay từ xa, cận cảnh bàn tay).
   - `Mức 2`: Nhân vật trung cảnh có hành động nhẹ, không thoại trực diện.
6. **Phong cách điện ảnh & Chất liệu phim (Visual Look):**
   - `Phim nhựa 35mm cổ điển` (màu ám ấm/xanh rêu, hạt phim nhẹ, độ tương phản điện ảnh).
   - `Tư liệu lịch sử / Hoài niệm` (độ bão hòa thấp, ánh sáng tự nhiên mộc mạc).
   - `Tả thực hiện đại (Cinematic Realism)` (sắc nét, ánh sáng volumetric qua tán rừng/khói).
7. **Quy tắc chống sai lệch văn hóa (Cultural Guardrails — Checkbox bật sẵn):**
   - Tự động chèn Negative Prompt & ràng buộc kiểm duyệt: *Cấm chữ Trung Quốc/Nhật trên bảng hiệu*, *Cấm mái đao cong kiểu Hoa*, *Cấm lồng đèn đỏ*, *Cấm công trình hiện đại/dây điện cao thế trong cảnh thời chiến*, *Cấm quân phục/xe tăng sai phe/sai thời kỳ*.

#### Nhóm 3: Đầu vào Kỹ thuật & Phát hành
8. **Định dạng & Nền tảng đích (Format & Aspect Ratio):** `9:16 Dọc (TikTok / Reels / Shorts)` hoặc `16:9 Ngang (YouTube)`.
9. **Nhịp phim & Độ dài mục tiêu:** `15 giây (3 cảnh × 5s)` hoặc `20 giây (4 cảnh × 5s)`; nhịp `Trầm lắng / Hoài niệm` hoặc `Căng thẳng / Hào hùng`.
10. **Cấu hình Lời dẫn & Âm thanh:** Có Voiceover hay không? Chọn giọng (Nam/Nữ, Bắc/Trung/Nam, nhịp chậm/nhanh), chọn nhóm nhạc nền (Đàn bầu/Sáo trúc/Giao hưởng trầm/Chỉ tiếng hiện trường).
11. **Liên kết Series (Continuity Mode):** Chọn `Tập độc lập` hoặc `Tập N thuộc Series X` (tự động khóa bảng màu, bối cảnh tái diễn và hiển thị tiêu đề tập đồng nhất).

---

## 3. Kiến Trúc "Gói Phong Cách Việt Nam" (Vietnam Style Pack) Cho Sản Xuất Hàng Loạt

Để giải quyết yêu cầu **"lưu lại dữ liệu đã tune như ý muốn để sản xuất hàng loạt"**, hệ thống không lưu rải rác prompt hay file rời rạc, mà đóng gói thành thực thể có phiên bản gọi là **Style Pack** (VD: `VN_ThoiChien_TruongSon_v1.2`).

### Cấu trúc dữ liệu của 1 Style Pack (`style_pack.json` + Assets)

```json
{
  "pack_id": "vn-thoichien-truongson-1968",
  "name": "Thời Chiến - Đường Trường Sơn (1968)",
  "version": "1.2.0",
  "theme": "wartime",
  "era": "1965-1975",
  "region": "truong_son_central",
  "visual_dna": {
    "image_base_model": "qwen_image_v1_fp8.safetensors",
    "image_loras": [
      { "file": "vn_wartime_jungle_village_v2.safetensors", "strength": 0.78 },
      { "file": "film_35mm_warm_grain_v1.safetensors", "strength": 0.45 }
    ],
    "video_base_model": "wan2.2_i2v_a14b_fp8.safetensors",
    "video_loras": [
      { "file": "wan22_vn_cinematic_atmosphere_v1.safetensors", "strength": 0.65 }
    ],
    "locked_workflows": {
      "image_workflow": "workflows/keyframe_vn_i2i_v2.json",
      "video_workflow": "workflows/wan22_i2v_5s_v2.json"
    }
  },
  "prompt_rules": {
    "style_prefix": "Cinematic 35mm archival film photography of 1968 Vietnam, humid tropical mist, muted olive and warm sepia tones, authentic natural textures...",
    "vn_dictionary_file": "dictionaries/vn_wartime_terms.json",
    "negative_guardrails": "chinese architecture, curved pagoda roof, red lanterns, modern buildings, neon lights, anime, plastic skin, hollywood helicopter stereotype, distorted text..."
  },
  "reference_bank": [
    { "id": "ref_jungle_trail", "tag": "bối cảnh", "path": "refs/truongson_trail.png" },
    { "id": "ref_mud_cottage", "tag": "kiến trúc", "path": "refs/nha_tranh_vach_dat.png" },
    { "id": "ref_pith_helmet", "tag": "đạo cụ", "path": "refs/mu_coi_dep_caosu.png" }
  ],
  "post_production_preset": {
    "color_lut": "luts/vn_1968_kodak_muted.cube",
    "film_grain_opacity": 0.18,
    "voice_profile": { "engine": "vieneu_tts_v3", "speaker_ref": "voices/bac_nam_tram_am.wav", "speed": 0.95 },
    "bgm_pool": ["bgm/sao_truc_tram_01.wav", "bgm/dan_bau_hoai_niem_02.wav"],
    "ambience_pool": ["sfx/mua_rung_dem.wav", "sfx/gio_tre_lang.wav"],
    "subtitle_style": { "font": "Merriweather-Bold", "color": "#F5EEDB", "stroke": "#1A1815", "safe_zone": "tiktok_9_16" }
  }
}
```

### Quy trình "Tinh chỉnh → Chốt Chuẩn → Sản xuất Hàng loạt" (Tuning-to-Scale Loop)

1. **Vòng tinh chỉnh (Tuning Lab):**
   - Sinh thử nghiệm 10–20 ảnh bối cảnh/đạo cụ Việt Nam.
   - Người dùng đánh giá ngay trên UI: `Đạt chuẩn VN` / `Lỗi lai nước ngoài` / `Sai lịch sử` / `Sai ánh sáng`.
   - Các ảnh `Đạt` (kèm ảnh tư liệu thật đã qua chọn lọc) được gom vào **Dataset Nội Bộ (30–80 ảnh)** → Bấm **"Huấn luyện LoRA trên Cloud GPU"** (`ai-toolkit` cho ảnh / `musubi-tuner` cho Wan 2.2) → Tự động cập nhật Style Pack lên phiên bản `v1.1`, `v1.2`...
2. **Chốt bản chuẩn (Promote to Production):**
   - Khi test ra 3 tập mẫu liên tiếp đạt yêu cầu thẩm mỹ và văn hóa → Đánh dấu trạng thái **Đã chốt chuẩn (Golden Pack)**.
3. **Sản xuất hàng loạt (Batch Factory):**
   - Khóa toàn bộ model, LoRA, workflow, LUT, font chữ, giọng đọc → Nạp 10–30 kịch bản tập ngắn → Pipeline tự động xếp hàng gen hàng loạt với cùng 1 chất phim đồng nhất!

---

## 4. Thiết Kế Luồng Làm Việc (End-to-End Workflow) & Kiến Trúc Kỹ Thuật

### 4.1. Luồng sản xuất 8 bước (Có 2 Cổng Duyệt chống đốt tiền GPU)

```mermaid
flowchart TD
    S1["1. Nhập Liệu & Chọn Gói Phong Cách\n(Kịch bản + Ảnh Ref + Thời kỳ/Vùng miền)"]
    S2["2. AI Đạo Diễn Phân Cảnh\n(Chia 3-5 cảnh 15-20s + Dịch Prompt chuẩn VN + Lời dẫn)"]
    S3["3. Tạo Ảnh Ref & Keyframe Từng Cảnh\n(Cloud GPU: Image Model + LoRA VN + IP-Adapter)"]
    G1{"CỔNG DUYỆT 1\nẢnh đúng chất VN\nvà lịch sử chưa?"}
    S4["4. Tạo Video Chuyển Động 4-5s/Cảnh\n(Cloud GPU: Wan 2.2 I2V + Video LoRA + Upscale)"]
    G2{"CỔNG DUYỆT 2\nChuyển động mượt,\nkhông lỗi vật lý?"}
    S5["5. Tạo Âm Thanh 3 Lớp\n(VieNeu-TTS Lời dẫn + MMAudio SFX + BGM VN)"]
    S6["6. Tự Động Lắp Ráp Bản Dựng Thô\n(FFmpeg: Nối cảnh + LUT màu + Phụ đề + -14 LUFS)"]
    S7["7. Phòng Dựng Phim Trực Quan\n(Sửa phụ đề, cân bằng âm, nền/overlay, đổi cảnh)"]
    S8["8. Xuất Phim 9:16 / 16:9 & Lưu Dữ Liệu\n(Cập nhật ảnh/clip đẹp ngược lại vào Style Pack)"]

    S1 --> S2 --> S3 --> G1
    G1 -- "Chưa đạt: Sửa prompt / Tạo lại đúng cảnh lỗi" --> S3
    G1 -- "Đạt 100%" --> S4 --> G2
    G2 -- "Cảnh nào lỗi: Chỉ tạo lại cảnh đó" --> S4
    G2 -- "Đạt" --> S5 --> S6 --> S7 --> S8
```

> [!NOTE]
> **Tại sao bắt buộc có 2 Cổng Duyệt (Gate 1 & Gate 2)?**
> - Tạo 1 ảnh Keyframe chỉ mất **3–6 giây GPU** (gần như miễn phí). Tạo 1 clip video 5s Wan 2.2 mất **60–120 giây GPU**.
> - Nếu duyệt kỹ Keyframe ở **Cổng Duyệt 1**, sai sót về kiến trúc/trang phục/ánh sáng Việt Nam được chặn đứng trước khi tốn tiền gen video → **giảm 60–70% chi phí GPU**!
> - Khi đã chuyển sang **Chế độ Hàng loạt (Batch Mode)** với Style Pack đã chín muồi, người dùng có thể chọn chế độ "Duyệt hàng loạt Keyframe của 10 tập cùng lúc" rồi bấm 1 nút để GPU chạy đêm tự render video toàn bộ 10 tập.

---

### 4.2. Kiến trúc Hệ thống: Web Studio Tiếng Việt ↔ SSH Tunnel ↔ Cloud GPU

```mermaid
flowchart LR
    subgraph LocalOrVPS["Control Plane (Máy cá nhân / VPS nhẹ)"]
        UI["Giao Diện Web 100% Tiếng Việt\n(Next.js + React + Timeline Editor)"]
        API["Backend Orchestrator\n(FastAPI + SQLite/Postgres)"]
        LLM["LLM Biên Kịch & Prompt Compiler\n(Gemini / Claude / GPT API)"]
        Queue["Hàng Đợi Tác Vụ & Quản Lý Phiên Bản\n(Job Queue + Style Pack Store)"]
        SSH["SSH Tunnel & GPU Lifecycle Manager\n(AsyncSSH + Auto-Reconnect + Auto-Stop)"]
        Post["Engine Hậu Kỳ\n(FFmpeg + Remotion Preview + Whisper Align)"]
        Storage["Kho Lưu Trữ Tài Sản\n(Local Disk / Cloudflare R2 / S3)"]
    end

    subgraph CloudGPU["Inference Plane (Cloud GPU: RunPod / Vast.ai)"]
        Tunnel["SSH Port Forwarding\n(127.0.0.1:8188)"]
        Comfy["ComfyUI Headless Server\n(REST API + WebSocket Tiến Độ)"]
        Models["Model & LoRA Storage\n(Network Volume: Wan 2.2, Qwen/Flux, MMAudio, VieNeu-TTS)"]
        Trainer["LoRA Training Runner\n(ai-toolkit / musubi-tuner)"]
    end

    UI <--> API
    API <--> LLM
    API <--> Queue
    API <--> Post
    API <--> Storage
    Queue <--> SSH
    SSH <== "SSH Tunnel Bảo Mật + Rsync LoRA/Output" ==> Tunnel
    Tunnel <--> Comfy
    Comfy <--> Models
    SSH -. "Kích hoạt khi Tune LoRA" .-> Trainer
    Trainer --> Models
```

### 4.3. Thiết kế Chi tiết Kết nối Cloud GPU qua SSH (Bền bỉ & Tiết kiệm chi phí)

1. **Kết nối SSH Tunnel ổn định thay vì mở public port:**
   - Backend dùng `asyncssh` (hoặc `autossh`) mở đường hầm bảo mật: `ssh -N -L 18188:127.0.0.1:8188 -p <GPU_PORT> root@<GPU_IP>` dùng SSH Key mã hóa.
   - Mọi giao tiếp với ComfyUI (nộp workflow JSON qua `/prompt`, nhận tiến độ từng step theo thời gian thực qua WebSocket `/ws`, tải file kết quả qua `/view` hoặc `rsync/sftp`) đều đi qua đường hầm nội bộ an toàn.
2. **Chiến lược giảm Cold-Start từ 30 phút xuống còn ~2 phút:**
   - Sử dụng **Docker Image dựng sẵn** (đã cài ComfyUI + toàn bộ custom nodes: `WanVideoWrapper`, `ControlNet`, `IPAdapter`, `MMAudio`, `VideoHelperSuite`) kết hợp **Network Volume** (trên RunPod) để lưu cố định các file model nặng 20–50GB (Wan 2.2, Flux/Qwen-Image).
   - Mỗi khi bật GPU mới, chỉ cần `rsync` các file LoRA nhỏ (~50–200MB) của Style Pack lên volume là chạy ngay.
3. **Tối ưu lịch chạy theo Pha (Phase-Batched VRAM Scheduling):**
   - Không chạy xen kẽ Ảnh → Video → Ảnh → Video (rất tốn thời gian load/unload model 20GB vào VRAM).
   - Queue tự động gom: **Pha 1** gen hết toàn bộ Keyframes của tập/lô → giải phóng VRAM → **Pha 2** nạp Wan 2.2 gen hết toàn bộ Video Clips → giải phóng VRAM → **Pha 3** Upscale + MMAudio + VieNeu-TTS.
4. **Cơ chế chống "quên tắt GPU gây cháy ví":**
   - Hiển thị đồng hồ chi phí theo thời gian thực ngay trên thanh tiêu đề Web UI (VD: `GPU L40S đang chạy • 18 phút • Ước tính: 5.200đ`).
   - **Auto-Idle Stop:** Tự động cảnh báo và gọi API dừng/tắt instance Cloud GPU sau 15 phút (tùy chỉnh) nếu hàng đợi trống.
   - **Checkpoint từng cảnh:** Nếu mạng rớt hoặc GPU bị gián đoạn (Vast.ai spot), hệ thống tự nối lại và chỉ chạy tiếp từ cảnh chưa hoàn thành.

---

## 5. Thiết Kế Module Hậu Kỳ (Post-Production) & Giao Diện 100% Tiếng Việt

### 5.1. Module Edit Video tích hợp (2 cấp độ sử dụng)

1. **Cấp độ 1 — Tự động hoàn thiện 1 chạm (Auto-Assembly Engine bằng FFmpeg):**
   - Tự động cắt/nối các clip 4–5s theo nhịp kịch bản (Cut thẳng, Crossfade 0.3s, hoặc Dip-to-Black mang hơi hướng tư liệu lịch sử).
   - Tự động áp dụng **Color LUT (`.cube`)** + **Lớp hạt phim (Film Grain)** + **Vignette nhẹ** để 4 clip sinh rời rạc có chung 1 tông màu đồng nhất như quay từ 1 ống kính.
   - Tự động hòa âm 3 lớp: **Voiceover (ưu tiên cao nhất)** + **SFX hiện trường** + **Nhạc nền có Auto-Ducking** (tự giảm nhạc xuống -18dB khi có giọng đọc) → chuẩn hóa âm lượng đầu ra đạt chuẩn **-14 LUFS** (chuẩn TikTok/YouTube).
   - Tự động tạo phụ đề tiếng Việt **không sai chính tả**: dùng *Forced Alignment* (khớp thẳng văn bản kịch bản gốc với file âm thanh Voiceover để lấy timestamp chính xác từng từ, tránh lỗi nhận diện sai dấu tiếng Việt của ASR thuần).

2. **Cấp độ 2 — Trình Dựng Phim Trực Quan trên Web (React + Remotion Player + FFmpeg Export):**
   - **Track Video:** Kéo thả đổi thứ tự cảnh, cắt ngắn/kéo dài (speed ramp 0.8x–1.2x), thêm hiệu ứng Ken Burns (zoom/pan chậm cho ảnh tĩnh nếu cần), nút **"Tạo lại cảnh này"** ngay trên timeline nếu phát hiện lỗi.
   - **Track Phụ đề tiếng Việt:** Chỉnh sửa trực tiếp từng dòng chữ, chọn preset kiểu phụ đề (phụ đề điện ảnh đáy màn hình hoặc phụ đề nổi bật TikTok), có **lưới vùng an toàn (Safe Zone Overlay)** hiển thị vị trí nút tim/comment của TikTok/Reels để chữ không bao giờ bị che!
   - **Track Âm thanh (3 dòng tách biệt):** Kéo chỉnh âm lượng & điểm bắt đầu của *Lời dẫn*, *Tiếng động SFX*, *Nhạc nền*, bấm chọn nhanh từ kho âm thanh Việt Nam tích hợp.
   - **Track Nền & Lớp phủ (Background / Overlay):** Khung viền điện ảnh (letterbox 2.39:1), nền mờ (blur background) khi chuyển đổi qua lại giữa 16:9 và 9:16, khung tiêu đề tập (Title Card: *"Tập 01: Đêm Trường Sơn"*), logo kênh/watermark.
   - **Xuất mở rộng:** Xuất trực tiếp MP4 (1080p/4K), xuất kèm file `.srt` riêng và tùy chọn tải gói tài nguyên thô để chỉnh thêm bằng CapCut/Premiere khi cần.

### 5.2. Triết lý Giao diện 100% Tiếng Việt (Tối ưu cho người Việt)

- **Ẩn thuật ngữ AI phức tạp ở màn hình chính:** Thay vì hiển thị `CFG Scale`, `Steps`, `Denoise`, `Sampler`, giao diện chế độ **Đạo diễn (Mặc định)** dùng ngôn ngữ dễ hiểu:
  - *Độ bám sát kịch bản* · *Độ giống ảnh mẫu* · *Mức độ chuyển động máy quay* · *Chọn Gói Phong Cách* · *Độ nhiễu hạt phim cổ*.
- **Chế độ Kỹ thuật (Nâng cao / Tuning Mode):** Một nút gạt để đội ngũ kỹ thuật mở toàn bộ tham số ComfyUI, trọng số từng LoRA, Seed, SSH Terminal Log và công cụ gán nhãn train LoRA.
- **6 Màn hình chính của ứng dụng:**
  1. **Quản lý Series & Tập phim:** Danh sách bộ phim, tiến độ từng tập (Nháp → Duyệt ảnh → Đang quay AI → Hậu kỳ → Hoàn thành).
  2. **Phòng Biên kịch & Nhập liệu:** Form Brief mở rộng (như Mục 2.2), AI chia phân cảnh 15–20s, chỉnh sửa kịch bản và lời dẫn tiếng Việt.
  3. **Xưởng Ảnh Mẫu & Storyboard (Cổng Duyệt 1):** Xem lưới 3–5 cảnh Keyframe, so sánh phiên bản, chọn góc quay, bấm tạo lại từng ảnh chưa đúng chất VN.
  4. **Phòng Quay AI & Trạm GPU SSH (Cổng Duyệt 2):** Hàng đợi render video theo từng cảnh, xem trạng thái kết nối SSH, VRAM, tốc độ, chi phí tạm tính và nút Bật/Tắt GPU.
  5. **Phòng Dựng Phim (Timeline Editor):** Chỉnh phụ đề, âm thanh 3 lớp, màu/nền/overlay, xem trước tức thời và xuất file thành phẩm.
  6. **Kho Phong Cách & Phòng Tinh Chỉnh (Style Pack & LoRA Lab):** Quản lý các gói *Thời chiến*, *Đời sống*, *Học đường*, quản lý thư viện ảnh mẫu chuẩn, từ điển prompt VN và kích hoạt huấn luyện LoRA phiên bản mới.

---

## 6. Bảng Kế Hoạch Triển Khai Chi Tiết (Roadmap 10–12 Tuần)

> [!IMPORTANT]
> **Nguyên tắc sống còn:** **Validate chất lượng hình ảnh Việt Nam trước, viết phần mềm sau!** Không code giao diện đồ sộ trước khi tự tay kiểm chứng được rằng tổ hợp Model + LoRA có thể tạo ra 1 tập phim Thời chiến 15–20 giây đẹp và đúng chất Việt Nam.

| Giai đoạn | Thời gian | Mục tiêu chính | Hạng mục công việc cụ thể | Tiêu chí nghiệm thu (Definition of Done) |
| :--- | :---: | :--- | :--- | :--- |
| **Phase 0: R&D & Kiểm chứng Chất Việt Nam** | Tuần 1 | Chứng minh đầu ra hình ảnh & video Thời chiến VN đạt chuẩn | - Thuê thử 1 GPU L40S (RunPod/Vast.ai), cài ComfyUI.<br>- Test so sánh Flux/Qwen-Image + Wan 2.2 A14B trên 10 bối cảnh thời chiến VN (làng quê, rừng Trường Sơn, hầm hào, bến đò).<br>- Xây bộ **Từ điển Prompt VN + Negative Guardrails** đầu tiên.<br>- Gom 40–60 ảnh tư liệu/ảnh chọn lọc, train thử **LoRA Thời chiến VN v0.1** (`ai-toolkit`).<br>- Test giọng **VieNeu-TTS v3** và **MMAudio**. | Xuất thủ công được **2 tập mẫu (15–20s)** có cảnh Việt Nam chân thực, không bị lai kiến trúc TQ/Mỹ, màu phim đẹp, giọng đọc tự nhiên. |
| **Phase 1: Core Pipeline & SSH GPU Engine (MVP)** | Tuần 2–3 | Tự động hóa luồng từ Script → Video qua SSH | - Xây Backend **FastAPI + SQLite + Job Queue**.<br>- Xây **LLM Prompt Compiler** (chuyển kịch bản tiếng Việt → JSON phân cảnh 3–5 shot + English visual prompt + negative guardrails).<br>- Xây **SSH Tunnel Manager** kết nối ComfyUI Headless API + quản lý file qua SFTP/Rsync.<br>- Xây **FFmpeg Auto-Assembler** (nối clip + LUT + VieNeu-TTS + phụ đề Forced Alignment + BGM Auto-Ducking -14 LUFS). | Chạy lệnh nạp 1 kịch bản tiếng Việt → tự động gọi GPU qua SSH → ra được 1 tập MP4 15–20s hoàn chỉnh không cần thao tác tay trong ComfyUI. |
| **Phase 2: Web Studio Tiếng Việt & Cổng Duyệt 2 Bước** | Tuần 4–6 | Giao diện thuần Việt cho quy trình sản xuất thật | - Dựng Web App **Next.js + Tailwind (100% tiếng Việt)**.<br>- Màn hình Quản lý Series/Tập & Form Nhập liệu mở rộng (Thời kỳ, Vùng miền, Mức nhân vật, Guardrails).<br>- Màn hình **Cổng Duyệt 1 (Keyframe)** & **Cổng Duyệt 2 (Clip thô)** cho phép tạo lại từng cảnh lỗi.<br>- Bảng điều khiển **Cloud GPU SSH** (kết nối, theo dõi tiến độ real-time, đồng hồ chi phí, Auto-Idle Stop). | Người không biết code/ComfyUI có thể tự vào web tiếng Việt nhập kịch bản, duyệt ảnh, duyệt video và tạo xong 1 tập phim trong < 15 phút. |
| **Phase 3: Hệ Thống Style Pack & Phòng Dựng Phim** | Tuần 7–9 | Đóng gói dữ liệu đã tune & Hoàn thiện Module Edit | - Xây dựng **Style Pack Manager** (lưu/versioning LoRA, Workflow, Ref Bank, Dictionary, LUT, Voice, BGM).<br>- Xây dựng **LoRA Tuning Lab** (gắn nhãn ảnh đạt/lỗi, gom dataset, bấm train LoRA ngay trên Cloud GPU).<br>- Tích hợp **Timeline Video Editor** trên Web (Remotion Player + FFmpeg Export): sửa phụ đề tiếng Việt + Safe Zone 9:16, chỉnh âm thanh 3 lớp, ghép nền/overlay/title card. | Đóng gói thành công `VN_ThoiChien_v1.0`; có thể sửa phụ đề, đổi nhạc, đổi nền và xuất bản final 1080p ngay trong web mà không cần mở app ngoài. |
| **Phase 4: Sản Xuất Hàng Loạt & Mở Rộng Chủ Đề** | Tuần 10–12 | Tối ưu quy mô công nghiệp & nhân bản chủ đề mới | - Xây **Batch Production Mode**: nạp 10–20 kịch bản dùng chung Style Pack → tự gom pha GPU (Phase-Batching) tối ưu chi phí.<br>- Tự động QA cơ bản (cảnh báo mất âm thanh, lệch thời lượng, khung hình đen).<br>- Bổ sung Adapter tùy chọn cho API ngoài (Hybrid Mode khi cần).<br>- Tune & đóng gói thêm **Style Pack #2 (Đời sống hằng ngày VN)** và **Style Pack #3 (Học đường VN)**. | Sản xuất được lô **10 tập liên tiếp** cùng 1 phong cách với chi phí < **\$0.25/tập** và thời gian vận hành trung bình < 5 phút thao tác người/tập. |

---

## 7. Quản Trị Rủi Ro & Điểm Cần Lưu Ý Đặc Biệt

| Rủi ro | Mức độ | Giải pháp phòng ngừa ngay từ thiết kế |
| :--- | :---: | :--- |
| **Sai lệch lịch sử / Văn hóa nhạy cảm (Chủ đề Thời chiến)** | Rất cao | Tách rõ giai đoạn (1945–1954 vs 1965–1975); bắt buộc duyệt Keyframe ở Cổng 1; xây bộ quy chuẩn kiểm tra hình ảnh (quân phục, cờ, vũ khí, kiến trúc vùng miền) trước khi đưa vào sản xuất hàng loạt. |
| **Hình ảnh bị "lai Trung Quốc" hoặc "rập khuôn Hollywood"** | Cao | Dùng ảnh tư liệu Việt Nam sạch để train Image LoRA riêng; dùng Từ điển Prompt mô tả chi tiết vật liệu/kiến trúc VN; khóa Negative Prompt chặt; ưu tiên I2V từ Keyframe đã duyệt. |
| **Rủi ro bản quyền Model khi thương mại hóa** | Cao | Ưu tiên các model giấy phép sạch **Apache 2.0** cho vận hành thương mại (`Wan 2.2`, `Qwen-Image v1`, `FLUX.1 schnell`, `VieNeu-TTS`). Nếu dùng `FLUX.1 [dev]` cho sản phẩm thương mại cần kiểm tra/mua license từ Black Forest Labs. Tránh dùng mã nguồn `DramaClaw` làm SaaS bán lại (Elastic 2.0 cấm) hoặc đóng mã `Moyin Creator` (AGPL-3.0). |
| **Cháy ngân sách vì quên tắt Cloud GPU hoặc đứt SSH** | Trung bình | Cài cơ chế **Auto-Idle Shutdown** (tự dừng pod sau 15 phút rảnh), **Job Checkpointing** (đứt mạng tự nối lại từ cảnh đang dở), và đặt hạn mức chi tiêu theo ngày ngay trên Dashboard. |
| **Màu sắc giữa 4 cảnh bị chênh lệch (nhấp nháy)** | Trung bình | Trong cùng 1 tập, dùng chung 1 ảnh mỏ neo màu (Color Reference / IP-Adapter nhẹ) khi gen Keyframe, kết hợp áp 1 **Color LUT + Film Grain** thống nhất toàn tập ở bước Hậu kỳ. |

---

## 8. Đề Xuất Tech Stack Chuẩn Gọn Nhẹ (Để Triển Khai Nhanh & Dễ Bảo Trì)

- **Frontend (Giao diện Tiếng Việt + Timeline Editor):** Next.js (React + TypeScript) + Tailwind CSS + Zustand + Remotion Player (xem trước timeline trực tiếp trên trình duyệt).
- **Backend Orchestrator:** Python (FastAPI) + SQLite (giai đoạn đầu) / PostgreSQL (khi chạy nhiều user) + Huey hoặc Redis/Celery cho Job Queue + `asyncssh` cho SSH Tunnel & GPU management.
- **Post-Production Render:** FFmpeg (native trên server/local) + Forced Alignment (WhisperX / CTC aligner cho phụ đề tiếng Việt chuẩn từng từ).
- **Cloud GPU Inference Worker:** Docker image ComfyUI chạy trên **RunPod** (khuyên dùng giai đoạn đầu vì có **Network Volume** ổn định, không mất model khi tắt pod) hoặc **Vast.ai** (tối ưu giá rẻ nhất khi chạy batch lớn) với GPU **L40S 48GB** hoặc **RTX 4090 24GB**.
- **Lưu trữ Tài sản & Style Packs:** Local SSD kết hợp đồng bộ Cloudflare R2 / S3 (phí lưu trữ rẻ, không tính phí băng thông tải ra).
