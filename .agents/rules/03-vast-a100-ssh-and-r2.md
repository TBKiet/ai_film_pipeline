---
trigger: model_decision
description: Kích hoạt khi viết code hoặc cấu hình liên quan đến Vast.ai, NVIDIA A100 80GB, SSH Tunnel, ComfyUI Worker, Docker, Cloudflare R2, tải model, hoặc huấn luyện LoRA (ai-toolkit / musubi-tuner).
---

# Rule 03 — Quy Chuẩn Hạ Tầng Vast.ai A100 80GB SSH & Cloudflare R2

Tham chiếu đầy đủ: `docs/02-system-architecture.md`.

1. **Quy Tắc Thuê Máy Vast.ai A100 80GB (Chống Lỗi & Chống Bẫy Giá):**
   - Bộ lọc bắt buộc khi gọi Vast.ai API: `gpu_name` chứa `A100`, `gpu_ram >= 80000`, `reliability >= 0.97`, `verified = true`, `disk_space >= 250` (cấp cố định **250–300 GB** ngay khi tạo vì Vast.ai không resize được ổ đĩa!), `inet_down >= 800` Mbps, **`inet_down_cost <= 0.01` & `inet_up_cost <= 0.01`** ($/GB), `ssh_direct = true`.
2. **Bảo Vệ Tuyệt Đối IP LoRA Bằng RAM-Disk (`/dev/shm/vault_loras`):**
   - KHÔNG BAO GIỜ lưu các file LoRA đã tune (`is_secret_ip = true`) xuống ổ cứng vật lý `/data` trên máy Vast.ai P2P.
   - Luôn mount/tạo thư mục trong RAM `/dev/shm/vault_loras`, trỏ `extra_model_paths.yaml` của ComfyUI vào đó, giải mã LoRA từ Cloudflare R2 trên máy chủ điều khiển rồi stream qua SSH vào RAM-disk.
   - Bắt buộc chạy lệnh xóa sạch `/dev/shm/vault_loras` trước mọi thao tác `STOP` hoặc `DESTROY` instance.
3. **Kết Nối SSH Tunnel An Toàn & Bền Bỉ:**
   - KHÔNG mở public port `8188` của ComfyUI ra Internet công khai.
   - Luôn giao tiếp qua SSH Port Forwarding (`AsyncSSH` `-L local_port:127.0.0.1:8188`) có cơ chế heartbeat kiểm tra kết nối, tự reconnect và checkpoint theo từng cảnh/node để không mất công nếu mạng gián đoạn.
4. **Tối Ưu Chi Phí & Vòng Đời GPU (Chỉ `STOP`, Không Tự Ý `DESTROY`):**
   - **TUYỆT ĐỐI KHÔNG tự ý `DESTROY` instance Vast.ai.** Luôn chỉ dùng **`STOP`** khi xong việc hoặc khi rảnh để giữ lại toàn bộ môi trường setup và cache Base Model trên `/data` (resume trong ~30 giây, chi phí GPU = `$0`). Chủ dự án sẽ tự `DESTROY` máy khi không cần nữa.
   - Phải luôn có cơ chế **Auto-Idle Stop** (mặc định 15 phút rảnh → xóa RAM-disk → gọi Vast.ai API `STOP`) và kiểm tra **Daily Budget Cap** trước khi khởi động job mới.
   - Khai thác **80GB VRAM Zero-Swap Residency** (giữ nóng đồng thời Qwen-Image v1 + Wan 2.2 A14B FP8 + T5/CLIP + VieNeu-TTS + MMAudio ~58/80GB).
5. **Cloudflare R2 (2-Bucket Convention, Egress `$0`):**
   - Bucket `vnfilm-models-mirror`: Chỉ chứa Base Models công khai (~60–80GB), worker kéo bằng `rclone copy --transfers 16` trong `bootstrap.sh`.
   - Bucket `vnfilm-studio-vault`: Chứa LoRA mã hóa AES-256, Ảnh Ref, LUT, Renders, Exports; trình duyệt chỉ đọc qua **Presigned URL ngắn hạn**.
