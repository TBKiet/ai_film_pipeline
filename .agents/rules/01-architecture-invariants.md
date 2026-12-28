---
trigger: always_on
description: Các nguyên tắc bất biến về kiến trúc tổng quát (0% hardcode chủ đề), bản quyền sạch Clean-room và bảo vệ tài sản IP Style Pack Vault.
---

# Rule 01 — Ràng Buộc Kiến Trúc, Bản Quyền & Bảo Vệ IP

Mọi mã nguồn, schema, script và thiết kế thêm mới vào dự án **BẮT BUỘC** tuân thủ 5 nguyên tắc sau:

1. **0% Hardcode Chủ Đề (Data-Driven General Pipeline):**
   - TUYỆT ĐỐI không hardcode tên chủ đề, tên sự kiện lịch sử (như *"Điện Biên Phủ"*, *"thời chiến"*, *"mũ nan"*) hay các trường form đặc thù vào code TypeScript/Python hoặc cột SQL riêng.
   - Mọi thông số theo chủ đề phải nằm trong dữ liệu `themes.brief_schema_json`, `style_packs`, `style_pack_versions`, `prompt_ontologies` và `seeds/`.
2. **V1 Nội Bộ Trước — Nền Móng IP Sẵn Cho Tương Lai:**
   - Không tự ý xây dựng thêm tầng SaaS billing, subscription, hay multi-tenant RBAC phức tạp ở V1 khi chưa được yêu cầu.
   - Vẫn giữ nguyên cờ `is_secret_ip` trên `style_pack_assets` và thực hiện **100% biên dịch Prompt Ontology + giải mã LoRA ở phía Backend** — không bao giờ trả đường dẫn raw LoRA, raw Workflow JSON hay raw Ontology bí mật ra API công khai.
3. **Bản Quyền Sạch (Clean-Room Licensing Hygiene):**
   - KHÔNG sao chép mã nguồn từ các repo tham khảo có giấy phép ràng buộc thương mại: **DramaClaw** (Elastic License 2.0), **Moyin Creator** (AGPL-3.0), **LosslessCut** (GPL-2.0). Chỉ tham khảo ý tưởng kiến trúc & UX để viết sạch hoàn toàn.
   - Ưu tiên các Base Model giấy phép thương mại sạch (**Apache 2.0 / MIT**): `Wan 2.2 A14B`, `Wan 2.2 TI2V-5B`, `Qwen-Image (v1 gốc Apache 2.0 — KHÔNG dùng v2.1+ Research License)`, `VieNeu-TTS v3`, `MMAudio`.
   - Nếu dùng `FLUX.1 [dev]` để test đối chứng trong Sprint 0, phải gắn rõ ghi chú non-commercial trước khi chốt cho sản xuất thương mại.
4. **An Toàn Bí Mật (Zero Secret Leaks):**
   - Không bao giờ ghi cứng API key (`GEMINI_API_KEY`, `VAST_API_KEY`, R2 keys, AES master key, SSH private key) vào mã nguồn, log, hay file markdown. Luôn đọc từ biến môi trường (`.env`).
5. **Tôn Trọng Sơ Đồ Chuẩn:**
   - Mọi thay đổi DB/API phải đồng bộ cập nhật với `docs/04-database-and-api-spec.md` và ghi vào `.agents/memory/project-context.md` (ADR Log) nếu thay đổi quyết định kiến trúc.
