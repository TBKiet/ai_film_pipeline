---
trigger: always_on
description: Giao thức bắt buộc đọc và cập nhật đồng bộ Tài Liệu (docs/, README, PROJECT_RULES, rules) và Bộ Nhớ Dự Án (.agents/memory/) sau mỗi lần thay đổi.
---

# Rule 06 — Giao Thức Cập Nhật Tài Liệu (Docs) & Bộ Nhớ (Memory) Sau Mỗi Thay Đổi

Để tài liệu và bộ nhớ dự án không bao giờ bị lệch với mã nguồn thực tế, mọi AI Agent **BẮT BUỘC** tuân thủ quy trình sau:

1. **Khi Bắt Đầu Phiên Mới:**
   - Đọc `.agents/memory/current-state.md` để biết trạng thái hiện tại, việc vừa xong và bước tiếp theo.
   - Đọc thêm `.agents/memory/project-context.md` (ADR Log) hoặc `.agents/memory/domain-vietnam-knowledge.md` khi tác vụ liên quan đến kiến trúc, model hoặc nội dung/LoRA Việt Nam.

2. **Sau Mỗi Lần Thay Đổi (BẮT BUỘC Trước Khi Commit & Push):**
   - Rà soát và cập nhật ngay **các tài liệu (`docs/`, root docs, `.agents/rules/`) bị ảnh hưởng bởi thay đổi**:
     - Thay đổi module, luồng dữ liệu, DAG node types, tích hợp ngoài → cập nhật `docs/ARCHITECTURE.md` (và `docs/03-node-graph-dataflow-engine.md` / `.agents/rules/02-dag-node-graph-rules.md` nếu chạm DAG).
     - Thay đổi DB schema hoặc REST/WS API → cập nhật `docs/04-database-and-api-spec.md` và `docs/ARCHITECTURE.md`.
     - Thay đổi biến `.env`, lệnh cài đặt/chạy/build/migrate → cập nhật `docs/DEVELOPMENT.md` và `.env.example` (nếu thêm biến mới).
     - Thay đổi chiến lược test, marker, hoặc thêm nhóm test mới → cập nhật `docs/TESTING.md`.
     - Thay đổi quy tắc kỹ thuật, tech stack hoặc cấu trúc tổng thể → cập nhật `PROJECT_RULES.md`, `README.md` và rule chuyên sâu liên quan.
   - Rà soát và cập nhật **Bộ Nhớ Dự Án (`.agents/memory/`)** khi có thông tin mới cần lưu xuyên phiên:
     - **`.agents/memory/current-state.md`:** Cập nhật ngày, đánh dấu `[x]` việc vừa hoàn thành, cập nhật số test/trạng thái máy Vast.ai và bước tiếp theo.
     - **`.agents/memory/project-context.md`:** Thêm **ADR mới** (VD: `ADR-015`) nếu thay đổi quyết định kiến trúc, tech stack, model mặc định hoặc schema lõi.
     - **`.agents/memory/domain-vietnam-knowledge.md`:** Ghi lại kết quả benchmark thực tế trên Vast.ai A100, tham số LoRA/prompt hoặc kinh nghiệm văn hóa VN mới rút ra.

3. **Giữ Tài Liệu & Bộ Nhớ Gọn, Chính Xác, An Toàn:**
   - Chỉ ghi sự thật đã xác minh từ mã nguồn/lệnh chạy thực tế; không copy nhật ký chat dài dòng.
   - Tuyệt đối không ghi mật khẩu, API key hay thông tin nhạy cảm vào docs hoặc memory.
