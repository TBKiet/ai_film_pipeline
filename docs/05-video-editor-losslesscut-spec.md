# 05. Thiết Kế Module Video Editor Lấy Cảm Hứng Từ LosslessCut

> Tham khảo triết lý kỹ thuật từ **[mifi/lossless-cut](https://github.com/mifi/lossless-cut)** (47k+ ⭐) — **tái thiết kế 100% Clean-room trên nền Web (React + FastAPI + FFmpeg/FFprobe)** để không dính giấy phép GPL-2.0, tối ưu chuyên biệt cho hậu kỳ phim ngắn AI 15–20 giây bằng tiếng Việt.

---

## 1. Tại sao Kiến trúc LosslessCut Phù Hợp Hoàn Hảo Cho Phim AI?

Khi sản xuất phim ngắn AI (4 clip × 5 giây từ Wan 2.2), 80% nhu cầu hậu kỳ thực tế là:
1. **Cắt bỏ 0.3–0.8 giây cuối (hoặc đầu) clip AI hay bị biến dạng/méo hình** mà không phải tốn tiền quay lại cả cảnh.
2. **Đổi thứ tự cảnh, ghép nối mượt 4 clip và thay/tắt/mở từng luồng âm thanh** (Lời dẫn VieNeu-TTS, SFX MMAudio, Nhạc nền BGM).
3. **Chụp ngay 1 khung hình cực đẹp từ clip video để lưu làm Ảnh Mẫu (Ref)** cho tập sau hoặc đưa vào Dataset train LoRA!
4. **Thêm phụ đề tiếng Việt chuẩn dấu (Safe Zone TikTok 9:16), áp 1 Color LUT 35mm đồng nhất 4 cảnh và chuẩn hóa âm thanh -14 LUFS.**

Thay vì xây 1 trình dựng phim nặng nề phức tạp kiểu Adobe Premiere trên trình duyệt (chậm, hay lag, khó dùng), kiến trúc kiểu **LosslessCut** giải quyết trọn vẹn cả 4 bài toán trên với **tốc độ xuất tính bằng giây** và **giao diện siêu rõ ràng**.

---

## 2. Bố Cục Giao Diện 4 Vùng (100% Tiếng Việt)

```text
┌────────────────────────────────────────────────────────────────────────────┐
│ [Tóm tắt: Giữ 4 đoạn · 18.8s / 20s] [Lưới TikTok] [9:16/16:9]              │
│                        [⚡ Xuất Lossless ~1s]  [🎬 Xuất Master (-14 LUFS)] │
├──────────────────┬─────────────────────────────┬───────────────────────────┤
│ DANH SÁCH        │     KHUNG XEM TRƯỚC         │ QUẢN LÝ LUỒNG (STREAMS)   │
│ PHÂN ĐOẠN        │    (9:16 hoặc 16:9)         │ ☑ Video H.264 1080p       │
│                  │   + Phụ đề VN trực tiếp     │ ☑ Lời dẫn VieNeu-TTS      │
│ ■ Đoạn 1 (4.7s)  │   + Lưới An Toàn TikTok     │ ☑ SFX MMAudio             │
│   [↑][↓][Giữ/Bỏ] │                             │ ☑ Nhạc nền Sáo (-18dB)    │
│ ■ Đoạn 2 (4.8s)  │ ─────────────────────────── │ ☑ Phụ đề VN (.SRT)        │
│   [↑][↓][Giữ/Bỏ] │ [◀-0.2s][▶ Phát][+0.2s▶]    │ ───────────────────────── │
│ ■ Đoạn 3 (4.6s)  │ [[ Vào (I)] [Ra (O) ]]      │ Sửa phụ đề & LUT/Hạt phim │
│ ■ Đoạn 4 (4.7s)  │ [✂ Tách] [📷 Chụp làm Ref] │ ───────────────────────── │
│                  │                             │ LỆNH FFMPEG TRỰC TIẾP     │
├──────────────────┴─────────────────────────────┴───────────────────────────┤
│ TIMELINE ZOOMABLE (1x – 4x) · Mốc Keyframe (◆) · Thanh Đoạn Giữ/Bỏ         │
│ ▓▓▓▓ Đoạn 1 ▓▓▓▓░ ▓▓▓▓ Đoạn 2 ▓▓▓▓░ ▓▓▓▓ Đoạn 3 ▓▓▓▓░ ▓▓▓▓ Đoạn 4 ▓▓▓▓░    │
│ ▁▃▆█▅▂▃▇█▆▃▁▂▆█▇▅▃▁▄▇█▅▃▂▄▆█▇▅▃▂▁ (Audio Waveform + Thanh Playhead đỏ)     │
└────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Các Tính Năng Cốt Lõi Học Từ LosslessCut & Nâng Cấp Cho Phim AI VN

### 3.1. Quản lý Phân đoạn Không phá hủy (`segments_json` — Non-destructive)
- **Tách đoạn (`Split`) & Điểm Vào/Ra (`I` / `O`):** Kéo playhead tới đúng khung hình clip AI bắt đầu bị méo → bấm `O` để cắt gọn đuôi, hoặc bấm `✂ Tách` để chia đôi 1 cảnh thành 2 đoạn.
- **Chế độ Giữ / Loại bỏ (`Keep / Discard`):** Một đoạn có thể bật/tắt trạng thái `Giữ` hoặc `Bỏ` (vùng bị bỏ sẽ hiển thị sọc chéo trên timeline & hiện nhãn *"Đoạn bị loại bỏ"* khi chạy qua) — dữ liệu gốc trên R2 không bao giờ bị xóa.
- **Kéo đổi thứ tự đoạn (`↑` / `↓`):** Dễ dàng đảo Cảnh 4 lên làm Hook mở đầu (3 giây đầu câu view TikTok!) mà không cần render lại AI.
- **Phím tắt chuyên nghiệp:** `Space` (Phát/Dừng), `I` (Đặt điểm Vào), `O` (Đặt điểm Ra), `← / →` (Nhảy từng bước frame).

### 3.2. Timeline Hiển thị Keyframe (`◆`) & Sóng Âm (`Waveform`)
- Ngay khi khởi tạo dự án dựng (`POST /editor/init`), Backend chạy **`ffprobe`** một lần để:
  1. Lấy danh sách mốc **I-frame (Keyframe)** chính xác → hiển thị dấu kim cương `◆` trên thước thời gian, hỗ trợ tính năng **Hít vào Keyframe (Snap to Keyframe)** cho chế độ cắt Lossless không lỗi hình.
  2. Trích xuất mảng **Waveform Peaks** (từ track giọng đọc + SFX) để người dựng nhìn thấy rõ khoảng nghỉ giữa các câu lời dẫn mà cắt chuyển cảnh đúng nhịp nói!
  3. Hỗ trợ **Zoom Timeline (`1.0x` – `4.0x`)** để chỉnh chính xác tới `0.1 giây`.

### 3.3. Quản lý Luồng (Streams & Tracks Manager)
- Hiển thị rõ từng luồng độc lập giống bảng *Tracks* của LosslessCut:
  - `Video Stream` (gốc từ Wan 2.2)
  - `Audio Track 1 — Lời dẫn Tiếng Việt (VieNeu-TTS)`
  - `Audio Track 2 — SFX Hiện trường (MMAudio)`
  - `Audio Track 3 — Nhạc nền BGM (có tùy chọn Auto-Ducking)`
  - `Subtitle Track — Phụ đề Tiếng Việt (.SRT sinh từ Forced Alignment — 0 lỗi chính tả)`
- Cho phép **bật/tắt từng luồng**, **thay thế file âm thanh/nhạc nền ngoài**, **trích xuất riêng file `.wav` hoặc `.srt`**, hoặc chèn thêm track nhạc bản quyền mới.

### 3.4. Chụp Khung Hình Tức Thì → Đưa Ngược Vào Style Pack (`Snapshot-to-Ref`)
- Kế thừa công cụ *Capture Snapshot* của LosslessCut: bấm **📷 Chụp Ref** tại bất kỳ khung hình đẹp nào đang dừng trên video → Backend trích xuất 1 ảnh PNG độ phân giải gốc (`ffmpeg -ss <t> -i <src> -frames:v 1`) và cho phép **lưu thẳng vào Kho Ảnh Mẫu (`REF_SCENE`) của Style Pack** hoặc đưa vào **Dataset Train LoRA**!

### 3.5. Hai Chế Độ Xuất FFmpeg & Hộp Lệnh Minh Bạch (Live FFmpeg Console)

Mọi thay đổi trên giao diện đều biên dịch thành câu lệnh FFmpeg rõ ràng ở góc dưới bên phải để kiểm soát tuyệt đối:

#### Chế độ A — Xuất Siêu Tốc Không Mất Chất Lượng (`LOSSLESS` / `SMART_CUT`)
- Dùng khi chỉ tỉa đoạn thừa, đảo thứ tự cảnh, ghép âm thanh hoặc gắn phụ đề rời (`soft-sub`).
- **Tốc độ:** **~0.5 – 2 giây**, giữ nguyên 100% chất lượng gốc, không suy hao do nén lại.
```bash
ffmpeg -hide_banner -f concat -safe 0 -i segments_kept.txt \
  -i vo_vieneu.wav -i sfx_mmaudio.wav -i sub_vn.srt \
  -map 0:v:0 -map 1:a:0 -map 2:a:0 -map 3:s:0 \
  -c:v copy -c:a aac -c:s mov_text \
  -avoid_negative_ts make_zero -movflags +faststart \
  output_lossless.mp4
```
- *(Nếu cắt ở vị trí không nằm trên I-frame, bật **Smart Cut**: chỉ re-encode đúng ~0.5s vùng biên chuyển tiếp, phần thân clip vẫn `-c copy` nguyên bản).*

#### Chế độ B — Xuất Bản Hoàn Thiện Điện Ảnh (`MASTER_RENDER`)
- Dùng khi xuất file cuối đăng TikTok/Reels/YouTube:
  - Áp **Color LUT (`.cube`) + Hạt phim 35mm** đồng nhất màu cả 4 cảnh.
  - Đổi khung hình thông minh (`9:16 ↔ 16:9` có nền mờ hoặc crop tâm an toàn).
  - **Đốt cứng phụ đề Tiếng Việt** (font Việt chuẩn dấu, canh chuẩn trong **Vùng An Toàn TikTok/Reels**).
  - Hòa âm 3 lớp có **Sidechain Auto-Ducking** (tự giảm nhạc nền xuống `-18dB` khi có giọng đọc) và chuẩn hóa độ lớn âm thanh **-14.0 LUFS** (`loudnorm`).
  - **Nâng cấp Đợt 2 (tùy chọn bật trên bảng Hậu Kỳ Điện Ảnh):** **J-cut âm thanh (`0.35s`)** dịch lớp SFX/ambient vào sớm mượt, **lớp nền ambient xuyên suốt toàn tập**, **Upscale Full HD `1080p` (`lanczos + unsharp`)** và **nội suy mượt `32fps` (`minterpolate`)** cho màn hình điện thoại.
```bash
ffmpeg -hide_banner -f concat -safe 0 -i segments_kept.txt \
  -i vo.wav -i sfx.wav -i bgm.wav \
  -filter_complex "\
    [0:v]lut3d=kodak1954.cube:interp=trilinear,noise=alls=8:allf=t+u,\
    subtitles=tap01.srt:force_style='FontName=Merriweather,FontSize=20,MarginV=75'[vout];\
    [3:a][1:a]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=250[bgm_duck];\
    [1:a][2:a][bgm_duck]amix=inputs=3:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11[aout]" \
  -map "[vout]" -map "[aout]" -c:v libx264 -crf 18 -preset medium -c:a aac -b:a 192k \
  -movflags +faststart output_master_9x16.mp4
```
