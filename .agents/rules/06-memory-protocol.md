---
trigger: always_on
description: Giao thức đọc và cập nhật Bộ Nhớ Dự Án (.agents/memory/) bắt buộc cho mọi AI Agent để giữ ngữ cảnh xuyên suốt nhiều phiên làm việc.
---

# Rule 06 — Giao Thức Quản Lý Bộ Nhớ AI Agent (Memory Protocol)

Để đảm bảo mọi phiên làm việc tiếp theo luôn nắm chính xác ngữ cảnh dự án mà không lặp lại sai lầm hay quên quyết định cũ:

1. **Khi Bắt Đầu Phiên Mới:**
   - Đọc `.agents/memory/current-state.md` để biết đang ở Sprint nào, việc nào vừa xong và việc tiếp theo cần làm.
   - Chỉ đọc thêm `.agents/memory/project-context.md` hoặc `.agents/memory/domain-vietnam-knowledge.md` khi tác vụ liên quan đến quyết định kiến trúc hoặc tinh chỉnh nội dung/LoRA Việt Nam.
2. **Khi Hoàn Thành Một Cột Mốc / Tính Năng / Thay Đổi Quan Trọng:**
   - **Cập nhật `.agents/memory/current-state.md`:** Đánh dấu `[x]` các hạng mục đã xong, cập nhật ngày và ghi rõ bước tiếp theo + blocker (nếu có).
   - **Cập nhật `.agents/memory/project-context.md`:** Thêm dòng **ADR mới** (VD: `ADR-009`) nếu chủ dự án chốt thay đổi về tech stack, model, schema hoặc kiến trúc.
   - **Cập nhật `.agents/memory/domain-vietnam-knowledge.md`:** Ghi lại các kết quả benchmark thực tế trên Vast.ai A100 (tốc độ, chi phí, tham số LoRA tốt nhất, lỗi lai văn hóa mới phát hiện và cách xử lý) để tích lũy tri thức sản xuất cho các chủ đề sau.
3. **Giữ Bộ Nhớ Gọn, Sắc Nét:**
   - Chỉ lưu sự thật đã kiểm chứng, quyết định đã chốt và bài học thực chiến — không copy nguyên văn đoạn chat dài hay dữ liệu nháp thừa vào memory.
   - Không bao giờ ghi mật khẩu, API key hoặc thông tin nhạy cảm vào các file memory.
