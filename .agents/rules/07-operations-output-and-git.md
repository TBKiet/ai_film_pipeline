---
trigger: always_on
description: Quy tắc vận hành bắt buộc về vòng đời máy Vast.ai (chỉ STOP, không tự DESTROY), nơi lưu file output trong repo (`outputs/`) và quy trình Git commit + push sau mỗi thay đổi.
---

# Rule 07 — Quy Tắc Vận Hành, Lưu Trữ Output & Git

Mọi AI Agent làm việc trên dự án **BẮT BUỘC** tuân thủ 3 quy tắc sau:

1. **Máy Vast.ai: Chỉ `STOP`, Tuyệt Đối Không Tự Ý `DESTROY`:**
   - Khi hoàn thành công việc, hết phiên chạy hoặc máy rảnh trên Vast.ai, **LUÔN thực hiện `STOP`** instance thay vì `DESTROY` để giữ lại môi trường/cache setup, tránh tốn công cấu hình lại.
   - Trước khi `STOP`, vẫn bắt buộc xóa trắng RAM-disk `/dev/shm/vault_loras` (nếu có nạp LoRA mật).
   - **KHÔNG BAO GIỜ tự ý gọi `DESTROY`** — chủ dự án sẽ tự quyết định và tự tay `DESTROY` khi không còn nhu cầu sử dụng.

2. **Lưu File Output Vào Thư Mục `outputs/` Trong Repo:**
   - Mọi file output được sinh ra (video render, bản dựng cuối, ảnh xuất, audio xuất, file phụ đề xuất, báo cáo export...) **phải được lưu vào thư mục `outputs/` nằm trong repo** (nên tổ chức theo thư mục con như `outputs/<project_or_episode>/`).
   - **KHÔNG lưu file output ra bên ngoài repo** (như `~/Downloads`, `~/Desktop`, `/tmp`...).
   - Thư mục `outputs/` đã được cấu hình trong `.gitignore` (chỉ giữ `outputs/.gitkeep`) để tránh đẩy các file media dung lượng lớn lên Git.

3. **Cập Nhật Docs/Memory, Commit Và Push Sau Mỗi Thay Đổi:**
   - Trước khi commit mỗi thay đổi (sửa code, thêm tính năng, đổi schema/API/DAG/workflow, cập nhật rule/tài liệu, sửa lỗi...), **kiểm tra và cập nhật các file docs và `.agents/memory/` bị ảnh hưởng theo Rule 06**.
   - Sau khi đã kiểm tra hoạt động ổn định, **luôn thực hiện `git commit` và `git push`** lên remote ngay sau đó.
   - Chỉ stage (`git add`) đúng các file thuộc phạm vi thay đổi hiện tại; kiểm tra `git status` để chắc chắn không commit nhầm file bí mật (`.env`, SSH key...) hoặc file media nặng.
