# GLOSSARY.md — Từ Điển Thuật Ngữ Miền Dự Án (Ubiquitous Language)

> Tài liệu chuẩn hóa tên gọi dùng chung giữa **Chủ dự án**, **UI Tiếng Việt**, **PostgreSQL Schema**, **API** và **AI Agent**. Mọi tên biến, tên bảng, tên file và prompt phải bám sát bộ thuật ngữ này để tránh mơ hồ (đặc biệt là tránh nhầm lẫn giữa *Keyframe ảnh AI* vs *I-Frame FFmpeg*, hay *Shot* vs *Segment*).

---

## 1. Kiến Trúc Chủ Đề & Phong Cách (Style Pack Domain)

| Thuật ngữ chuẩn | Tên Tiếng Việt (UI) | Mã định danh (Code/DB) | Định nghĩa chính xác |
| :--- | :--- | :--- | :--- |
| **Theme** | Chủ đề | `themes` / `theme_id` | Nhóm nội dung lớn (*Lịch sử & Thời chiến*, *Học đường VN*, *Đời sống*). Không bao giờ hardcode trong code; mang `brief_schema_json` để sinh form động. |
| **Style Pack** | Gói Phong Cách | `style_packs` | Tập tài sản phong cách cụ thể thuộc 1 Theme (VD: `vn-dien-bien-phu-1954`). Dùng để tái sản xuất hàng loạt nhiều bộ phim đồng nhất. |
| **Style Pack Version** | Phiên bản Phong Cách | `style_pack_versions` | Ảnh chụp bất biến (immutable snapshot) của 1 Style Pack (`v0.1-alpha`, `v1.0-golden`). Trạng thái gồm `TUNING`, `GOLDEN`, `ARCHIVED`. |
| **Golden Pack** | Bản Chuẩn | `status = 'GOLDEN'` | Phiên bản Style Pack đã tinh chỉnh đạt chuẩn chất Việt Nam, được khóa để chạy sản xuất hàng loạt (Batch Mode). |
| **Prompt Ontology** | Từ điển Văn hóa | `prompt_ontologies` | Bảng ánh xạ từ khóa tiếng Việt → mô tả thị giác EN chính xác + luật cấm (`negative_terms`) nhằm trị lỗi *lai Trung Quốc / nhầm thời kỳ*. |
| **Secret IP Asset** | Tài sản IP Bí mật | `is_secret_ip = true` | File LoRA, Workflow JSON, Prompt Ontology lưu mã hóa AES-256 trên R2 Vault và chỉ được giải mã phía Server / RAM-Disk, không lộ ra trình duyệt. |

---

## 2. Sản Xuất Phim & DAG Node Graph

| Thuật ngữ chuẩn | Tên Tiếng Việt (UI) | Mã định danh (Code/DB) | Định nghĩa chính xác |
| :--- | :--- | :--- | :--- |
| **Series** | Bộ phim / Series | `series` | Chuỗi nhiều tập phim ngắn 15–20s dùng chung tỷ lệ khung hình, giọng đọc và tông màu xuyên suốt (`continuity_config_json`). |
| **Episode** | Tập phim | `episodes` | Một phim ngắn hoàn chỉnh 15–20 giây (thường gồm 3–5 Shots). |
| **Shot** | Phân cảnh | `shots` | Một cảnh quay logic trong kịch bản (~4–5 giây), có mô tả hình ảnh, lời dẫn, lịch sử render `shot_renders` và trạng thái duyệt ở Cổng 1 & 2. |
| **Keyframe (AI)** | Ảnh Khung Hình Đầu | `render_stage = 'KEYFRAME'` | Ảnh tĩnh chất lượng cao sinh bởi Image Model + LoRA VN để làm khung hình đầu đưa vào Wan 2.2 I2V. *(Phân biệt rõ với **I-Frame** của FFmpeg!)* |
| **Gate 1 / Gate 2** | Cổng Duyệt 1 / 2 | `is_keyframe_approved` / `is_video_approved` | Hai chốt duyệt của con người: Cổng 1 duyệt Ảnh Keyframe (chặn đốt GPU), Cổng 2 duyệt Clip Video thô trước khi dựng. |
| **DAG Node** | Khối (Node) | `dag_graph_json.nodes[]` | Một đơn vị xử lý trên Bảng Luồng Kiểu ComfyUI tinh gọn (`script`, `stylepack`, `ref_image`, `prompt_card`, `ai_director`, `gen_keyframe`, `gen_video`, `gen_audio`, `post_export`). |
| **Typed Port** | Cổng định kiểu màu | `port_type` | Đầu vào/ra của DAG Node thuộc đúng 1 trong 5 kiểu: `text` (tím), `style` (xanh lá), `image` (xanh dương), `video` (cam), `audio` (vàng). |
| **Lazy Upstream** | Kéo chạy ngược tự động | `execute_node()` | Khi chạy riêng 1 Node, engine tự động chạy đệ quy các Node cha chưa có Output hoặc đang `STALE` theo thứ tự tô-pô. |
| **STALE Propagation** | Lan truyền Cần chạy lại | `status = 'STALE'` | Khi 1 Node cha đổi cấu hình hoặc đổi dây nối, toàn bộ nhánh con phía sau tự chuyển trạng thái `STALE`. |
| **Input Hash** | Mã băm đầu vào | `input_hash` | Mã SHA-256 tính từ cấu hình Node + `input_hash` của mọi dây nối vào; trùng cache thì bỏ qua không tốn tiền chạy lại GPU. |

---

## 3. Hạ Tầng Cloud GPU Vast.ai A100 & Lưu Trữ R2

| Thuật ngữ chuẩn | Tên Tiếng Việt (UI) | Mã định danh (Code/DB) | Định nghĩa chính xác |
| :--- | :--- | :--- | :--- |
| **Zero-Swap Residency** | Giữ nóng 80GB VRAM | `gpu_instances` | Quy hoạch nạp đồng thời Qwen-Image v1 + Wan 2.2 A14B + T5/CLIP + VieNeu-TTS + MMAudio (~58/80GB VRAM A100) không cần tải lại giữa các pha. |
| **RAM-Disk Vault** | Kho RAM tạm LoRA | `/dev/shm/vault_loras` | Phân vùng RAM 8GB trên máy Vast.ai chứa LoRA đã giải mã trong phiên chạy — **0 byte ghi xuống ổ đĩa P2P**, xóa trắng khi Stop/Destroy. |
| **Models Mirror** | Kho Base Model R2 | `vnfilm-models-mirror` | Bucket Cloudflare R2 (Egress `$0`) chứa ~60–80GB Base Models công khai để máy Vast.ai mới kéo về trong 2–4 phút. |
| **Studio Vault** | Kho Tài sản Riêng R2 | `vnfilm-studio-vault` | Bucket Cloudflare R2 Private chứa LoRA mã hóa AES-256, Refs, Renders và Exports. |
| **Auto-Idle Stop** | Tự Tạm Dừng GPU | `idle_timeout_min` | Tự xóa RAM-disk và gọi Vast.ai `STOP` sau 15 phút không có job (`$0` compute, giữ cache `/data` để Resume trong 30 giây). |

---

## 4. Phòng Cắt Dựng Kiểu LosslessCut & FFmpeg

| Thuật ngữ chuẩn | Tên Tiếng Việt (UI) | Mã định danh (Code/DB) | Định nghĩa chính xác |
| :--- | :--- | :--- | :--- |
| **Segment** | Phân đoạn cắt | `edit_projects.segments_json[]` | Khoảng thời gian `[start, end]` không phá hủy trên Timeline có cờ `keep: true/false` (dùng tỉa đuôi AI lỗi hoặc tách/đảo cảnh). |
| **Stream / Track** | Luồng dữ liệu | `edit_projects.streams_json[]` | Luồng Video, VO, SFX, BGM hoặc Subtitle `.SRT` có thể bật/tắt, thay thế hoặc trích xuất độc lập. |
| **I-Frame (FFmpeg)** | Mốc Keyframe cắt | `keyframes_index_json` | Mốc khung hình độc lập trích từ `ffprobe` để cắt Lossless `-c copy` không bị lỗi hình. *(Không nhầm với Keyframe ảnh AI!)* |
| **Lossless / Smart Cut** | Xuất Siêu Tốc | `export_mode = 'LOSSLESS'` / `'SMART_CUT'` | Cắt nối dùng `-c copy` (~1 giây, giữ 100% chất lượng gốc); Smart Cut chỉ re-encode đúng vùng biên nếu điểm cắt lệch I-Frame. |
| **Master Render** | Xuất Hoàn Thiện | `export_mode = 'MASTER_RENDER'` | Render FFmpeg 1 lần cuối cùng áp Color LUT `.cube`, Hạt phim 35mm, đốt phụ đề tiếng Việt, Auto-Ducking nhạc nền và chuẩn hóa **-14.0 LUFS**. |
| **Snapshot-to-Ref** | Chụp Frame làm Mẫu | `POST /editor/snapshot` | Trích xuất 1 ảnh PNG độ phân giải gốc tại mốc Playhead để lưu trực tiếp vào Kho Ảnh Mẫu Style Pack hoặc Dataset LoRA. |
| **Safe Zone 9:16** | Lưới An Toàn TikTok | `subtitle_style_json.safe_zone` | Vùng hiển thị an toàn tránh 15% đáy và 15% cạnh phải dưới bị nút tim/bình luận/caption TikTok & Reels che chữ. |
