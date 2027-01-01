---
trigger: model_decision
description: Kích hoạt khi thiết kế, lập trình hoặc sửa đổi Bảng Luồng Node Graph (Tab 1), @xyflow/react, kéo thả khối, nối dây giữa các node, hoặc Backend DAG Dataflow Execution Engine.
---

# Rule 02 — Quy Chuẩn DAG Node Graph Dataflow (Kiểu ComfyUI Tinh Gọn)

Tham chiếu đầy đủ: `docs/03-node-graph-dataflow-engine.md`.

1. **5 Loại Cổng Định Kiểu Màu Cố Định (Typed Ports):**
   - Chỉ được phép nối dây giữa 2 cổng có cùng `port_type` (hỗ trợ kéo 2 chiều `Output → Input` và `Input → Output`, chặn nối vòng tròn cycle và chặn nối vào chính mình):
     - `text` (`#a855f7` — Tím): Kịch bản / Prompt / Lời dẫn
     - `style` (`#10b981` — Xanh ngọc): Style Pack DNA
     - `image` (`#3b82f6` — Xanh dương): Ảnh Mẫu / Ảnh Khung Hình
     - `video` (`#f97316` — Cam): Video Clip (MP4)
     - `audio` (`#eab308` — Vàng): Giọng đọc & Âm thanh 3 lớp
2. **Mỗi Khối Đều Là Một Đơn Vị Thực Thi Độc Lập (`Input → Execute → Output → Feed`):**
   - Mỗi khối trên Canvas phải có nút **`▶ Chạy`** riêng, hiển thị trạng thái rõ ràng (`IDLE`, `RUNNING`, `DONE`, `STALE`, `ERROR`) và xem trước **Output thật** ngay trên thẻ khối + bảng Inspector 3 tầng (*1. Input Đang Nhận → 2. Cấu Hình → 3. Output Sinh Ra*).
   - Thiếu cổng bắt buộc (`required: true`) phải báo lỗi tiếng Việt rõ ràng ngay trên khối thay vì crash ngầm.
3. **Thực Thi Đệ Quy Cha & Caching Tiết Kiệm GPU (Lazy Upstream + `input_hash`):**
   - Khi chạy 1 khối bất kỳ (`POST /graph/nodes/{id}/run`), DAG Executor phải tự kiểm tra và chạy đệ quy các khối cha chưa có Output hoặc đang `STALE` theo thứ tự tô-pô.
   - Luôn tính `input_hash` (băm từ config khối + `input_hash` của toàn bộ đầu vào đang nối). Nếu trùng cache `DONE` → bỏ qua không chạy lại GPU!
   - Bất kỳ chỉnh sửa config hay thêm/cắt dây nối nào đều phải lan truyền trạng thái `STALE` (BFS) xuống toàn bộ nhánh con phía sau.
4. **Hỗ Trợ Rẽ Nhánh Song Song (Fan-Out / Fan-In) & Gom Pha GPU:**
   - Cổng `in_vid` của khối `post_export` phải hỗ trợ nhận **nhiều dây Video song song** từ các nhánh độc lập.
   - Khi chạy `run-all`, gom thứ tự theo pha (`P0_LLM` → `P1_IMAGE` → `P2_VIDEO` → `P3_AUDIO` → `P4_FFMPEG`) để tối ưu throughput trên A100.
5. **Đơn Giản Cho Đạo Diễn:**
   - Không tách nhỏ thành các node kỹ thuật kiểu ComfyUI thô (`KSampler`, `VAEDecode`, `CLIPTextEncode`). Giữ mức khối sáng tạo cao (**13 khối chuẩn** gồm 9 khối lõi + 4 khối mở rộng `lip_sync`, `shot_qa`, `cinematic_edit`, `episode_qa` trong `catalog.py`); chỉ hiện Seed/Steps/LoRA Strength khi người dùng bật **Chế độ Kỹ thuật**.
