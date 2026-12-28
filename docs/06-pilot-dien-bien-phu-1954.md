# 06. Đặc Tả Dữ Liệu Mẫu Pilot Pack #1: "Trận Điện Biên Phủ (1954)"

> **Nguyên tắc kiến trúc:** Toàn bộ đặc tả trong tài liệu này được nạp **100% dưới dạng bản ghi dữ liệu trong PostgreSQL & Cloudflare R2** (0% hardcode trong mã nguồn), vừa đóng vai trò bài kiểm chứng kiến trúc tổng quát, vừa là bộ chuẩn cho **Sprint 0** trên **Vast.ai A100 80GB**.

---

## 1. Cấu hình Chủ đề (`themes`) & Gói Phong Cách (`style_packs`)

- **Theme slug:** `lich-su-thoi-chien` — *"Lịch sử & Thời chiến Việt Nam"*
- **Style Pack slug:** `vn-dien-bien-phu-1954` — *"Trận Điện Biên Phủ (1954)"*
- **Trigger Token LoRA:** `vn_dbp1954_style`
- **Mức tập trung nhân vật mặc định:** `<= 20%` (ưu tiên cảnh quan lòng chảo, giao thông hào, đạo cụ lịch sử, bóng lưng từ xa; không cận mặt thoại).

### Dynamic Brief Schema (`themes.brief_schema_json`)
```json
{
  "fields": [
    { "key": "historical_moment", "label_vi": "Sự kiện / Giai đoạn", "type": "select", "options": ["Trận Điện Biên Phủ (1954)", "Chiến dịch Việt Bắc (1947)", "Đường Trường Sơn (1968)", "Hà Nội 12 Ngày Đêm (1972)"] },
    { "key": "region", "label_vi": "Vùng miền bối cảnh", "type": "select", "options": ["Tây Bắc núi rừng & lòng chảo", "Đồng bằng Bắc Bộ", "Trung Bộ đất đỏ", "Nam Bộ sông nước"] },
    { "key": "weather", "label_vi": "Thời tiết / Không khí", "type": "select", "options": ["Sương sớm mù dày", "Chập tối khói pháo", "Mưa rừng bùn lầy", "Bình minh tĩnh lặng"] },
    { "key": "film_stock", "label_vi": "Chất liệu màu phim", "type": "select", "options": ["Phim nhựa 35mm Kodak cổ", "Tư liệu độ bão hòa thấp", "Điện ảnh tả thực"] }
  ]
}
```

---

## 2. Ranh Giới Lịch Sử & Thẩm Mỹ Bắt Buộc (Tránh Nhầm 1968 & Lai Trung Hoa)

| Hạng mục | Phải xuất hiện (Chuẩn 1954 Điện Biên Phủ) | Luật Cấm Tuyệt Đối (Negative Guardrails) |
| :--- | :--- | :--- |
| **Địa hình** | Lòng chảo Mường Thanh rộng lớn bao quanh bởi núi đá vôi & rừng Tây Bắc trùng điệp, sương mù dày buổi sớm, đồi đất đỏ bazan (đồi A1, Him Lam, Độc Lập), rừng tre nứa. | Rừng dừa Nam Bộ, kênh rạch sông Mê Kông, sa mạc, nhà cao tầng/cột điện hiện đại. |
| **Công sự & Kiến trúc** | Giao thông hào đào sâu trong đất đỏ bùn lầy có kè tre nứa/gỗ rừng, hầm chữ A mái lợp đất và cành cây ngụy trang, lán trại lá cọ, nhà sàn gỗ vùng Tây Bắc. | Mái đao cong kiểu Trung Hoa, đèn lồng đỏ, chữ Hán trên biển hiệu, tường gạch châu Âu. |
| **Đạo cụ & Khí tài** | Xe đạp thồ chở bao gạo buộc cọc tre, pháo mặt đất kéo tay bằng dây thừng lên dốc bùn, đèn dầu/bếp Hoàng Cầm ẩn khói, bi đông, ba lô cóc vải bạt. | Trực thăng Huey (thời 1968), súng M16, xe tăng hiện đại, máy bay phản lực. |
| **Con người (≤ 20%)** | Dáng mảnh từ xa/bóng lưng: bộ đội Việt Minh mặc áo trấn thủ chần bông hoặc vải kaki sờn màu xanh cỏ úa/nâu đất, **mũ nan đan bọc lưới cài lá ngụy trang**, dép cao su. | Quân phục xanh tươi hiện đại, mũ sắt Mỹ trơn, quân phục Hồng quân TQ kiểu phim cổ trang, gương mặt phương Tây. |
| **Ánh sáng & Màu phim** | Phim nhựa 35mm cổ điển: đất đỏ trầm, xanh rêu sẫm, khói xám bạc, ánh sáng tự nhiên xuyên sương sớm hoặc đèn dầu ấm trong hầm tối, hạt phim mịn. | Màu neon, CGI game bóng loáng, HDR rực quá mức, da nhựa. |

---

## 3. Bộ Từ Điển Văn Hóa Lõi (`prompt_ontologies` Seed)

| Từ khóa Tiếng Việt | Mô tả thị giác EN (Bơm tự động bởi Prompt Compiler) | Luật cấm đi kèm |
| :--- | :--- | :--- |
| `lòng chảo Mường Thanh` | `vast Dien Bien Phu Muong Thanh valley basin ringed by steep misty Northwest Vietnam limestone mountains, low drifting dawn fog` | `desert, palm beach, skyscrapers` |
| `đồi đất đỏ A1` | `scarred red-clay Northwest Vietnamese hilltop (Hill A1) with burnt dry grass, muddy slopes, faint wisps of pale battlefield smoke` | `snowy mountain, clean golf hill` |
| `giao thông hào` | `deep muddy red-clay 1954 zigzag trench reinforced with rough bamboo stakes and timber logs winding across hillside` | `modern concrete trench, pristine walls` |
| `mũ nan bọc lưới` | `hand-woven Vietnamese bamboo helmet covered with twine camouflage netting and fresh jungle leaves` | `US M1 steel helmet, modern tactical helmet` |
| `xe đạp thồ` | `1950s heavy-duty modified cargo bicycle reinforced with bamboo poles carrying strapped canvas rice sacks on muddy forest trail` | `modern mountain bike, motorcycle` |
| `hầm chữ A` | `dim underground timber A-frame dugout bunker reinforced with rough wooden logs and packed red earth walls, warm flickering oil lamp glow` | `modern concrete room, fluorescent light` |
| `áo trấn thủ` | `faded olive-drab quilted cotton padded Vietnamese 1954 resistance vest worn over weathered khaki field shirt` | `modern digital camo, shiny costume` |

---

## 4. Công Thức Xây Dựng Dataset & Train LoRA v0.1 trên Vast.ai A100 80GB

### 4.1. Bộ ảnh huấn luyện mục tiêu: 60 ảnh chọn lọc (80% Cảnh & Đạo cụ)
- **20 ảnh địa hình:** Núi rừng Tây Bắc mây mù, lòng chảo Mường Thanh, sườn đồi đất đỏ, rừng tre nứa dưới mưa/sương sớm.
- **15 ảnh công sự & kiến trúc:** Giao thông hào đất đỏ kè tre, hầm chữ A kè gỗ, lán trại rừng, nhà sàn Tây Bắc.
- **15 ảnh đạo cụ đặc trưng:** Xe đạp thồ buộc cọc tre, mũ nan bọc lưới cài lá, đèn dầu trong hầm tối, bếp Hoàng Cầm, pháo kéo dây thừng (ảnh bảo tàng / tư liệu phục dựng chất lượng cao đã khử nhiễu sắc nét).
- **10 ảnh toàn cảnh/trung cảnh có bóng lưng bộ đội 1954** (không cận mặt).

### 4.2. Quy trình Train & Chi phí trên A100 80GB
1. **Auto-Caption bằng Gemini 3.8 Flash:** Tự sinh caption mô tả ánh sáng/góc máy/bố cục cho 60 ảnh + gắn đầu câu bằng trigger `vn_dbp1954_style` (loại bỏ các từ khóa cố định muốn LoRA tự ghi nhớ làm chất phong cách).
2. **Train Image LoRA v0.1 (`ai-toolkit`):** Rank `32`, Alpha `16`, LR `2e-4`, `1500` steps trên A100 80GB → **~18–25 phút (~$0.30)**.
3. **Train Video LoRA v0.2 (Sau khi có 20–30 clip đẹp từ v0.1 — `musubi-tuner` cho Wan 2.2):** Khóa chuyển động chậm điện ảnh (sương trôi, khói bốc lên từ hào đất, lá rung trong gió) → **~2–3 giờ (~$2.00)**.

---

## 5. Kịch Bản Kiểm Chứng Mẫu 20 Giây (Sprint 0 Benchmark)

**Tập 01: "Đêm trước giờ nổ súng — Đồi A1 (1954)"** (`9:16` & `16:9` · 4 cảnh × 5 giây)

1. **`[00–05s]` Cảnh 1 — Toàn cảnh (Extreme Wide, Flycam chậm):** Sương sớm dày đặc phủ xuống lòng chảo Mường Thanh và núi rừng Tây Bắc trùng điệp, xa xa vài dải khói mảnh bốc lên từ đồi đất đỏ dưới ánh bình minh xám ấm.
   - *Lời dẫn:* "Tháng Ba năm năm tư... lòng chảo Mường Thanh chìm trong sương lạnh."
2. **`[05–10s]` Cảnh 2 — Trung cảnh rộng (Medium Wide, Dolly tiến chậm):** Đường giao thông hào đất đỏ kè tre nứa chạy ngoằn ngoèo xuyên triền đồi, vài bóng lưng bộ đội đội mũ nan cài lá ngụy trang bước lặng lẽ vào màn sương mờ.
   - *Lời dẫn:* "Hàng trăm cây số hào đất đỏ âm thầm tiến sát chân đồi."
3. **`[10–15s]` Cảnh 3 — Cận cảnh đạo cụ (Atmospheric Close, Cầm tay rung nhẹ):** Chiếc đèn dầu nhỏ cháy leo lắt trong căn hầm chữ A kè gỗ, ánh sáng vàng ấm hắt lên chiếc mũ nan bọc lưới và vòng bánh xe đạp thồ lấm bùn đất.
   - *Lời dẫn:* "Dưới ánh đèn dầu trong hầm đất, từng vòng xe thồ vẫn nối dài qua đêm rừng."
4. **`[15–20s]` Cảnh 4 — Góc thấp hướng lên (Low Wide, Tilt chậm):** Sườn đồi đất đỏ lúc chập tối, gió thổi qua bụi cỏ cháy và khói mờ, phía chân trời ánh chớp pháo sáng lóe xa làm nổi bật bóng ngọn đồi A1 sừng sững.
   - *Lời dẫn:* "Và từ ngọn đồi đất đỏ ấy... lịch sử đã sang trang."
