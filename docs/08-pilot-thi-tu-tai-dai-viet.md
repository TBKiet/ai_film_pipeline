# 08. Hồ Sơ Sản Xuất Chủ Đề: "Thi Tú Tài — Khoa Cử Đại Việt (9:16 Dọc, 20 Giây)"

> Gói dữ liệu mẫu hoàn toàn **Data-Driven (0% hardcode trong mã nguồn)** nằm tại `seeds/demo_other_themes/khoa_cu_dai_viet/`, tận dụng toàn bộ nâng cấp V2 (Audio-First, Hook 3s, Continuity Bible, `STYLE_COLOR_ANCHOR`, `QUALITY_NEGATIVE_GUARD` `cfg=3.5`, `COMMERCIAL_SAFE` SFX, hậu kỳ 1080p/32fps/J-cut).

---

## 1. Cấu Hình Chung
- **Theme:** `lich-su-phong-kien-dai-viet` (*Lịch sử Phong kiến Đại Việt*)
- **Style Pack:** `dai-viet-thi-huong-tu-tai` (*Thi Hương — Tú Tài Đại Việt 9:16 Điện Ảnh*)
- **Version:** `v2.0-audio-first-9x16` · Trigger LoRA dự kiến: `vn_khoacu_tutai_style` (`lifecycle_status: planned` — chưa train)
- **Tập mới #1:** *"Đêm Mưa Lều Chõng — Kỳ Thi Tú Tài (Đại Việt)"* (`9:16` · `20 giây` · `4 cảnh × 5s` · **40 từ lời dẫn**, 0 tràn thời lượng)
- **Mô-típ xuyên suốt:** **`lều chõng tre`** (+ `bút lông giấy dó` / `đèn dầu đêm trường thi`)
- **LUT màu 35mm:** `seeds/demo_other_themes/khoa_cu_dai_viet/assets/dai_viet_35mm_warm.cube`

---

## 2. Kịch Bản 4 Cảnh (Cấu trúc Hook 3s → Căng thẳng → Chi tiết con người → Cao trào)

| Cảnh | Mốc | Góc máy & chuyển động | Lời dẫn (10 từ ≈ 4.0s) |
| :--- | :--- | :--- | :--- |
| **1 (Hook)** | `00–05s` | `ATMOSPHERIC_CLOSE` · `SUBTLE_PUSH_IN` | *"Đêm mưa lều chõng... một đời đèn sách đặt cược."* |
| **2 (Tension)** | `05–10s` | `MEDIUM_WIDE` · `SLOW_DOLLY_IN` | *"Hàng vạn sĩ tử gánh lều chõng vào trường thi."* |
| **3 (Human)** | `10–15s` | `MEDIUM_CLOSE` · `SUBTLE_HANDHELD` | *"Ba trường gian khổ, nét bút gửi trọn chí lớn."* |
| **4 (Climax)** | `15–20s` | `LOW_WIDE` · `SLOW_CRANE_UP` | *"Trống xướng danh vang rền... bảng vàng tên Tú Tài."* |

---

## 3. Bộ 8 Ảnh Tư Liệu Đã Có (`seeds/demo_other_themes/khoa_cu_dai_viet/refs/`)

| Tệp | Vai trò | Giấy phép |
| :--- | :--- | :--- |
| `01_hoang_thanh_thang_long.jpg` | Bối cảnh kinh thành Thăng Long | CC BY 2.0 |
| `02_van_mieu_quoc_tu_giam.jpg` | Kiến trúc sân gạch cổ & cột gỗ | CC BY-SA |
| `03_truong_thi_ha_nam_1897_toan_canh.jpg` | **Ref Cảnh 2** — toàn cảnh trường thi Hương 1897 | Public Domain |
| `04_truong_thi_nam_dinh_1897_choi_canh.jpg` | Chòi canh gỗ & nhà Thập Đạo | Public Domain |
| `05_thi_huong_1888_leu_chong.jpg` | Hàng lều chõng san sát | Public Domain |
| `06_nho_sinh_leu_chong_the_ky_19.jpg` | **Ref Cảnh 1** — nho sinh trong lều chõng thế kỷ 19 | Public Domain |
| `07_giang_hoc_do_co_phuc_le.png` | **Ref Cảnh 3** — cổ phục áo giao lĩnh thời Lê | Public Domain |
| `08_tan_khoa_mu_ao_xung_danh.jpg` | **Ref Cảnh 4** — mũ áo tân khoa Nam Định | Public Domain |

---

## 4. Guardrails Bắt Buộc & Checklist Thu Thập Dataset LoRA (`vn_khoacu_tutai_style`)

- **Cấm tuyệt đối:** đầu cạo đuôi sam nhà Thanh (`Manchu queue shaved forehead braid`), mũ chóp lông công thời Thanh, mái ngói vàng Tử Cấm Thành, đèn lồng đỏ TQ, chữ Hán neon, kiếm hiệp bay lượn (`wuxia`), anime, kính cận/bê tông/dây điện hiện đại.
- **Thu thập thêm 40–50 ảnh sạch (mục tiêu tổng ~55 ảnh để train `Image LoRA v0.1` trên A100 ~20 phút):**
  - 15 ảnh kiến trúc Bắc Bộ / Văn Miếu / sân gạch Bát Tràng / mái ngói mũi hài rêu phong.
  - 15 ảnh lều chõng tre, nghiên mực đá, bút lông, giấy dó, đèn dầu gốm cổ, trống gỗ đình làng.
  - 15 ảnh phục dựng cổ phục áo giao lĩnh / viên lĩnh / khăn vấn đen / mũ phốc đầu chuẩn Đại Việt (ưu tiên góc nghiêng/bóng lưng, không cận mặt).
  - 10 ảnh đồng quê Bắc Bộ mờ sương / mưa đêm rơm rạ tre nứa.

---

## 5. Lệnh Vận Hành Nhanh
1. Nạp lại workspace idempotent bất cứ lúc nào:
   ```bash
   PYTHONPATH=. python3 scripts/prepare_thi_tu_tai_workspace.py
   ```
2. Kiểm tra A/B cơ chế Ref & `cfg > 1.0` trước khi render hàng loạt trên Vast.ai A100:
   ```bash
   python3 scripts/ab_test_ref_and_wan_cfg.py --comfy-url http://127.0.0.1:18188 --mode all
   ```
3. Mở Studio → chọn tập **“Đêm Mưa Lều Chõng — Kỳ Thi Tú Tài (Đại Việt)”** → bấm **Chạy tới Cổng 1** → duyệt 4 ảnh Keyframe → chạy Video + Audio + Xuất bản `MASTER_RENDER` (`1080×1920 @ 32fps`, `J-cut 0.35s`, `ambient bed`, `-14 LUFS`).
