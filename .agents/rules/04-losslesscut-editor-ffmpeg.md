---
trigger: model_decision
description: Kích hoạt khi thiết kế, lập trình hoặc sửa đổi Phòng Cắt Dựng Video (Tab 4), giao diện kiểu LosslessCut, Timeline, FFmpeg, FFprobe, xử lý phụ đề tiếng Việt (.SRT) hoặc hòa âm -14 LUFS.
---

# Rule 04 — Quy Chuẩn Module Video Editor Kiểu LosslessCut & FFmpeg

Tham chiếu đầy đủ: `docs/05-video-editor-losslesscut-spec.md`.

1. **Cắt Dựng Không Phá Hủy (`edit_projects`):**
   - Mọi thao tác cắt, tỉa đuôi AI (mặc định tỉa `0.3s` cuối clip AI hay bị méo), tách đoạn (`Split`), Giữ/Bỏ (`keep: true/false`), đổi thứ tự đoạn đều chỉ cập nhật JSON (`segments_json`, `streams_json`) — tuyệt đối không ghi đè file video gốc trên R2.
2. **Trải Nghiệm Chuẩn LosslessCut Trên Web:**
   - Khởi tạo dự án phải chạy `ffprobe` để trích xuất chỉ mục **I-Frames (Keyframes)** và **Audio Waveform Peaks** hiển thị trên Timeline có hỗ trợ Zoom (`1x–4x`).
   - Hỗ trợ đầy đủ phím tắt: `Space` (Phát/Dừng), `I` (Đặt điểm Vào), `O` (Đặt điểm Ra), `← / →` (Nhảy từng bước frame).
   - Cung cấp nút **Chụp Khung Hình (`Snapshot PNG`)** độ phân giải gốc tại mốc Playhead hiện tại để lưu thẳng vào Kho Ảnh Mẫu (`REF_SCENE`) của Style Pack hoặc Dataset LoRA.
   - Luôn hiển thị hộp **Lệnh FFmpeg Tự Sinh (Live FFmpeg Command Preview)** minh bạch ở giao diện.
3. **2 Chế Độ Xuất Bắt Buộc:**
   - **`LOSSLESS` (`-c copy`) / `SMART_CUT`:** Dùng khi chỉ cắt tỉa, nối đoạn, đảo thứ tự, bật/tắt stream hoặc gắn soft-sub `.srt` — phải có cờ `-avoid_negative_ts make_zero -movflags +faststart`, xuất xong trong vài giây.
   - **`MASTER_RENDER`:** Dùng khi áp **Color LUT (`.cube`) + Hạt phim 35mm**, chuyển tỷ lệ `9:16 ↔ 16:9` (có nền mờ), **đốt phụ đề tiếng Việt**, **Sidechain Auto-Ducking** nhạc nền và chuẩn hóa âm lượng **-14.0 LUFS (`loudnorm=I=-14:TP=-1.5:LRA=11`)**.
4. **Chuẩn Phụ Đề Tiếng Việt & Vùng An Toàn TikTok/Reels:**
   - Sinh `.SRT` bằng **Forced Alignment** từ văn bản kịch bản tiếng Việt gốc khớp với file WAV giọng đọc (tránh dùng ASR thuần gây sai dấu tên riêng/địa danh VN).
   - Luôn có lớp phủ **Lưới An Toàn TikTok 9:16 (Safe Zone Overlay)** và canh phụ đề tránh 15% vùng đáy & 15% mép phải dưới.
   - Dùng font hỗ trợ đầy đủ dấu tiếng Việt (VD: `Merriweather`, `Be Vietnam Pro`, `Noto Serif`).
5. **Clean-Room:** Tuyệt đối không copy code từ `mifi/lossless-cut` (GPL-2.0).
