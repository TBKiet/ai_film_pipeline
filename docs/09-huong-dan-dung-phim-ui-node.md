# Hướng Dẫn Từng Bước Dựng 1 Bộ Phim Trên Giao Diện Node (Phim Trường AI Việt)

Tài liệu này hướng dẫn quy trình thực chiến từ đầu tới cuối để dựng 1 tập phim ngắn **15–20 giây (9:16)** trực tiếp trên giao diện Web Studio (`/brief` → `/graph` → `/review` → `/editor`) theo đúng chuẩn **V7 Audio-First + QA + Lip-Sync**.

---

## Bước 0 — Khởi động Backend & Frontend Local

Mở 2 tab terminal tại thư mục gốc repo `AI_film_pipeline`:

```bash
# Terminal 1 — Backend FastAPI (cổng 8000)
uvicorn apps.api.main:app --reload --port 8000

# Terminal 2 — Frontend Next.js (cổng 3000)
cd apps/web && pnpm dev
```

Mở trình duyệt tại **http://localhost:3000/brief**. Kiểm tra góc trên phải hiện **Trực tuyến** (chấm xanh WebSocket).

---

## Bước 1 — Tạo Kịch Bản Mới (Tab `1. Kịch Bản`)

Tab `1. Kịch Bản` hỗ trợ **2 chế độ**:
- **Biên kịch AI có duyệt (G0 → G1 → G2) *(Khuyên dùng cho kịch bản hoàn toàn mới)*:**
  1. Bấm **`+ Kịch bản hoàn toàn mới`** → nhập ý tưởng tự do, thời lượng (`15–20s`), giọng đọc mặc định (tùy chọn) — **không bắt buộc chọn Gói Phong Cách**.
  2. Bấm **`Tạo & Chạy AI sinh 3 Concept`** → AI sinh 3 phương án và dừng tại **Cổng G1**.
  3. Tại **Cổng G1**: chọn 1 Concept, có thể sửa trực tiếp tên/giọng nhân vật hoặc nhập nhận xét bấm **`Góp ý viết lại (Revise)`**. Khi ưng ý, bấm **`Duyệt G1 & Viết Kịch Bản`**.
  4. Tại **Cổng G2**: kiểm tra phân cảnh, câu thoại, tick **`Lip-Sync`** cho câu thoại trên hình và xem thời lượng đo được. Có thể sửa tay trực tiếp, **`Góp ý sửa kịch bản (Revise)`** hoặc bấm **`Duyệt Kịch Bản G2`**.
  5. Chọn **`Không dùng Gói Phong Cách (Tự do)`** hoặc chọn một Gói Phong Cách có sẵn + chọn mẫu luồng (`11/12/8` khối) → bấm **`Tạo Tập Phim & Mở Bảng Luồng (/graph)`**.
- **Sửa nhanh tập đang mở:** Dùng khi bạn đã có tập phim và chỉ muốn sửa nhanh lời dẫn hoặc tạo tập nhanh không qua vòng duyệt G1/G2.

---

## Bước 2 — Nạp Ảnh Mẫu & Chạy Phân Cảnh + Giọng Đọc (`$0 GPU`)

Trên Tab `2. Bảng Luồng`, quan sát **Thanh dẫn hướng 6 bước** nằm ngay trên Canvas:

1. *(Tùy chọn)* Bấm chọn khối **`Ảnh Mẫu (Ref)`** → trong bảng Inspector bên phải, bấm **`Tải ảnh từ máy`** (hoặc **`Từ Kho Tài Nguyên`**) để nạp ảnh nhân vật / bối cảnh / đạo cụ → bấm **`Lưu cấu hình`**.
2. Bấm chọn khối **`Giọng Đọc & Âm Thanh`** → nhập tên giọng đọc tiếng Việt (hoặc để trống theo Gói Phong Cách), giữ **`Nguồn tiếng động (SFX) = Sạch bản quyền thương mại`** → bấm **`Lưu cấu hình`**.
3. Bấm nút **`Chạy Phân cảnh & Giọng ($0 GPU)`** trên Thanh dẫn hướng (hoặc bấm nút `▶` trực tiếp trên khối `Giọng Đọc & Âm Thanh`).
   - Hệ thống tự chạy ngược (Lazy Upstream) `Kịch Bản` → `Gói Phong Cách` → `AI Phân Cảnh` → `Giọng Đọc & Âm Thanh`.
   - Nghe thử giọng đọc ngay trên thẻ khối và kiểm tra thời lượng từng cảnh **trước khi tốn 1 xu GPU**.

---

## Bước 3 — Bật GPU Vast.ai A100 & Tạo Ảnh Khung Hình (P1)

1. Trên thanh **Trạm Điều Khiển GPU** ở góc trên phải:
   - Nếu đang có máy đã lưu cache model (trạng thái **`Đã tạm dừng`**, ví dụ instance `69012887`), bấm nút **`Bật`** (chỉ mất ~1–2 phút, không phải kéo lại 70 GB model).
   - Nếu chưa có máy, bấm **`Tìm A100`** → chọn 1 máy đạt chuẩn → thuê và chờ trạng thái chuyển sang **`Sẵn sàng`** (chấm xanh).
2. *(Tùy chọn)* Bấm khối **`Tạo Ảnh Khung Hình`** kiểm tra cấu hình chuẩn V7 (`928×1664`, `20 steps`, cách dùng Ref `Neo tông màu & ánh sáng` hoặc `Khóa nhân vật đa ảnh Qwen-Image-Edit-2511`).
3. Bấm nút **`Chạy Ảnh tới Cổng 1`** trên Thanh dẫn hướng (hoặc nút **`Chạy tới Cổng 1`** trên thanh công cụ Canvas).
   - Hệ thống tự dừng ngay sau pha ảnh (`P1_IMAGE`) để bạn duyệt trước khi quay video.

---

## Bước 4 — Duyệt Ảnh Khung Hình ở Cổng Duyệt 1 (Tab `3. Cổng Duyệt`)

1. Bấm **`Mở Cổng Duyệt 1`** trên Thanh dẫn hướng (hoặc chuyển sang Tab `3. Cổng Duyệt`).
2. Kiểm tra từng ảnh khung hình: bố cục, cổ phục/đạo cụ, khuôn mặt, không lỗi chữ rác hay màu đen trắng.
3. Nếu cảnh nào chưa đạt: quay lại `2. Bảng Luồng`, chỉnh prompt / ảnh mẫu hoặc đổi seed rồi bấm `▶` riêng khối **`Tạo Ảnh Khung Hình`** (các cảnh đã đạt sẽ ăn **cache `$0`**, chỉ render lại cảnh đổi).
4. Tick **`Duyệt Ảnh`** cho đủ tất cả các cảnh.

---

## Bước 5 — Quay Video AI, Lip-Sync (nếu có) & QA Tự Động

1. Quay lại Tab `2. Bảng Luồng`.
2. *(Tùy chọn)* Bấm khối **`Quay Video AI`** kiểm tra cấu hình chuẩn V7:
   - Khung hình **`720×1280`**, Chế độ **`Chuẩn V7 — LightX2V 6 bước`**, **`16 fps`**, tick **`Tự khớp số frame theo Giọng đọc (Audio-First)`**.
3. Nếu dùng mẫu 12 khối, bấm khối **`Khớp Khẩu Hình (Lip-Sync)`** kiểm tra model **`InfiniteTalk + LightX2V (Chuẩn V7)`**.
4. Bấm nút **`Chạy Video & Lip-Sync`** (Bước 5 trên Thanh dẫn hướng).
5. Khi xong Bước 5, bấm **`Chạy QA & Xuất MP4`** (Bước 6 trên Thanh dẫn hướng):
   - Khối **`Kiểm Định Từng Cảnh (QA)`** kiểm tra frame đen, bóng ma, nhấp nháy.
   - Khối **`Dựng Điện Ảnh`** chọn nhịp cắt, khoảng thở kết phim (`1.6s`) & fade tắt (`0.6s`).
   - Khối **`Ghép Phim & Xuất MP4`** xuất bản Master chuẩn **`-14 LUFS`** vào thư mục `outputs/` trong repo.
   - Khối **`Kiểm Định Toàn Tập (QA)`** chấm điểm đồng bộ AV-sync, phụ đề & kết phim.

---

## Bước 6 — Dừng GPU (STOP) & Tinh Chỉnh Lần Cuối (Tab `4. Cắt Dựng & Xuất`)

1. **Quan trọng — Tiết kiệm chi phí:** Ngay khi video đã sinh xong, bấm nút **`Tạm dừng GPU`** (trên Thanh dẫn hướng hoặc góc trên phải). Hệ thống sẽ tự xóa trắng RAM-Disk `/dev/shm/vault_loras` và **STOP** máy về **`$0.00/giờ` GPU** (giữ nguyên cache model cho tập sau). **Không bấm nút Hủy máy (thùng rác)** trừ khi bạn chắc chắn muốn xóa hẳn máy.
2. Bấm **`Mở Phòng Cắt Dựng`** (Tab `4. Cắt Dựng & Xuất`) để xem bản dựng với **Lưới An Toàn TikTok 9:16**, chỉnh điểm vào/ra (phím `I` / `O`), sửa nhanh câu phụ đề `.SRT` nếu cần, và bấm **`Xuất Master`** hoặc **`Xuất Siêu Tốc (-c copy)`**.
3. Toàn bộ file xuất nằm trong thư mục `outputs/` của repo.

---

## Mẹo Dùng Nhanh Trên Bảng Luồng (`/graph`)

- **Đổi mẫu luồng bất cứ lúc nào:** Chọn hộp **`Mẫu: Điện ảnh V7 / Thoại Lip-Sync V7 / Nhanh`** trên thanh công cụ Canvas — toàn bộ kịch bản, Gói Phong Cách, ảnh mẫu và giọng đọc được giữ nguyên.
- **Thẻ bị rối hoặc chồng nhau:** Bấm nút **`Sắp xếp gọn`** trên thanh công cụ để tự động căn cột trái → phải.
- **Chế độ Đạo diễn vs Chế độ Kỹ thuật:** Công tắc ở góc trên phải cho phép bật JSON cấu hình gốc, Seed, `input_hash` khi cần tinh chỉnh sâu.
