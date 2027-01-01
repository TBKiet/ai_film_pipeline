# 02. Kiến Trúc Hệ Thống Tổng Thể, Cloudflare R2 & Vast.ai A100 SSH

Tài liệu này mô tả kiến trúc phân tầng của hệ thống **Phim Trường AI Việt**, tối ưu cho giai đoạn **V1 nội bộ sử dụng ngay**, đồng thời giữ sẵn ranh giới bảo mật tài sản IP (**Style Pack Vault**) để mở rộng thương mại trong tương lai mà không phải viết lại lõi.

---

## 1. Sơ đồ Kiến trúc Tổng thể (System Topology)

> **Đồng bộ hiện tại:** Sơ đồ chi tiết theo mã nguồn mới nhất (11 backend modules, 13 khối DAG, 16 bảng PostgreSQL, 7 màn hình Web Studio) xem tại [docs/ARCHITECTURE.md](ARCHITECTURE.md).

```mermaid
flowchart LR
    subgraph ClientZone["Giao Diện Web 100% Tiếng Việt (Next.js + React)"]
        UI_Graph["Tab 1: Node Graph Dataflow\n(@xyflow/react kiểu ComfyUI tinh gọn)"]
        UI_Brief["Tab 2: Kịch Bản & Form Chủ Đề Động"]
        UI_Gates["Tab 3: Cổng Duyệt 1 (Ảnh) & 2 (Video)"]
        UI_Editor["Tab 4: Phòng Cắt Dựng Kiểu LosslessCut"]
        UI_Lab["Tab 5: Phòng Lab Tuning & Style Pack"]
    end

    subgraph ControlPlane["Control Plane (Local / VPS nhẹ — FastAPI)"]
        API["FastAPI REST + WebSocket Hub"]
        DAG["DAG Dataflow Executor\n(Lazy Upstream + Cache Hash + Stale)"]
        Director["LLM Adapter (OpenAI mặc định / Gemini dự phòng)\nBiên kịch + Prompt Compiler + Vision QA"]
        VaultSvc["Style Pack Vault Service\n(Versioning + Mã hóa AES-256 LoRA)"]
        PostSvc["FFmpeg / FFprobe Engine\n(Lossless -c copy + Smart Cut + Master LUT/-14 LUFS)"]
        SSHMgr["Vast.ai API & AsyncSSH Manager\n(Tunnel + RAM-Disk Sync + Auto-Stop)"]
        DB[("PostgreSQL 16\n16 Bảng Data-Driven (Alembic)")]
    end

    subgraph StoragePlane["Cloudflare R2 (Egress $0)"]
        R2Models[("Bucket 1: vnfilm-models-mirror\nBase Models ~60-80GB")]
        R2Vault[("Bucket 2: vnfilm-studio-vault\nLoRA Mã Hóa + Refs + Renders + Exports")]
    end

    subgraph WorkerPlane["Inference Plane — Vast.ai NVIDIA A100 80GB"]
        RAM["RAM-Disk /dev/shm/vault_loras\n(Chứa LoRA giải mã tạm trong RAM)"]
        Disk["Local NVMe /data/models (250-300GB)\nCache Base Models khi Stop"]
        Comfy["ComfyUI Headless API (:8188)\nWan 2.2 + Qwen-Image + InfiniteTalk + VieNeu-TTS"]
        Trainer["LoRA Trainer\n(ai-toolkit / musubi-tuner)"]
    end

    UI_Graph & UI_Brief & UI_Gates & UI_Editor & UI_Lab <--> API
    API <--> DAG & Director & VaultSvc & PostSvc & SSHMgr
    DAG & VaultSvc & PostSvc <--> DB
    VaultSvc & PostSvc <--> R2Vault
    SSHMgr == "SSH Port Forwarding (-L :18188 -> :8188)" ==> Comfy
    SSHMgr == "Stream giải mã LoRA trực tiếp vào RAM" ==> RAM
    SSHMgr -. "Chạy job train khi ở Phòng Lab" .-> Trainer
    R2Models == "rclone 16 luồng (2-4 phút cold-start)" ==> Disk
    RAM & Disk --> Comfy
    Comfy == "Upload ảnh/video kết quả" ==> R2Vault
```

---

## 2. Kiến trúc Lưu trữ Cloudflare R2 (2-Bucket, Egress $0)

Vì **Vast.ai** là chợ GPU phi tập trung (không có Network Volume chia sẻ xuyên các host vật lý khác nhau), **Cloudflare R2** đóng vai trò nguồn sự thật (Source of Truth) bền vững với **chi phí băng thông tải ra = $0**:

1. **Bucket 1 — `vnfilm-models-mirror` (Read-Only cho Worker):**
   - Chứa cố định các Base Model công khai (~60–80GB): `wan2.2_i2v_a14b_fp8`, `wan2.2_ti2v_5b`, `qwen_image_v1`, `t5_xxl`, `clip_vision`, `vae`, `vieneu_tts_v3`, `mmaudio`.
   - Khi khởi tạo 1 máy Vast.ai A100 mới, script `bootstrap.sh` kéo toàn bộ model bằng `rclone copy --transfers 16` về `/data/models` chỉ mất **2–4 phút** (với host có mạng `>= 800 Mbps`).
2. **Bucket 2 — `vnfilm-studio-vault` (Private Vault):**
   - `/style-packs/{pack_id}/{version}/loras/` — Các file LoRA đã tune được mã hóa AES-256 trước khi lưu (`is_secret_ip = true`).
   - `/style-packs/{pack_id}/{version}/assets/` — Ảnh mẫu Ref, Color LUT `.cube`, Voice Sample, kho SFX/BGM bản quyền sạch, ComfyUI Workflow JSON.
   - `/episodes/{episode_id}/nodes/{node_id}/` — Output Artifact thực tế của từng khối trên Node Graph (PNG, MP4, WAV).
   - `/exports/{episode_id}/` — Video thành phẩm (Lossless & Master 1080p/4K) + file phụ đề `.srt`.
   - Web UI phát xem ảnh/video trực tiếp qua **Presigned URL** (hết hạn sau 1 giờ) để không tốn băng thông máy chủ Backend.

---

## 3. Khai thác Tối đa Vast.ai NVIDIA A100 80GB VRAM qua SSH

### 3.1. Quy hoạch 80GB VRAM: Chiến lược "Zero-Swap Residency"

Với **80GB VRAM**, A100 đủ sức giữ đồng thời toàn bộ bộ máy tạo phim trên VRAM mà không phải nạp/xả model liên tục giữa các bước:

| Model nạp đồng thời trên A100 80GB | Precision | VRAM chiếm | Tốc độ xử lý ước tính |
| :--- | :---: | :---: | :--- |
| Image Model (`Qwen-Image v1` / `FLUX`) + LoRA VN | BF16 / FP8 | ~16–20 GB | ~4–6 giây / ảnh Keyframe 1024px |
| Video Model (`Wan 2.2 A14B MoE`) + Video LoRA | FP8 | ~24–28 GB | ~40–65 giây / clip 5s (720p@24fps) |
| Text Encoders (`UMT5/T5-XXL`) + CLIP Vision + VAE | FP16 / FP8 | ~11 GB | < 1 giây |
| Audio Stack (`VieNeu-TTS v3` + `MMAudio`) | FP16 | ~5 GB | ~3–5 giây / tập |
| Vùng đệm Activation & Batching (Headroom chống OOM) | Dynamic | ~16–24 GB trống | Ổn định tuyệt đối |
| **Tổng cộng** | **Full Residency** | **~56–64 / 80 GB** | **~4–6 phút GPU / tập 20 giây** |

### 3.2. Bộ lọc Chuẩn Tìm Máy Vast.ai Tự động (Tránh bẫy giá ẩn)

Khi Backend gọi Vast.ai API tìm máy A100 80GB, bắt buộc áp dụng các ràng buộc sau:
- `gpu_name = "A100"` (ưu tiên `A100 SXM4 80GB`) và `gpu_ram >= 80000`.
- `reliability >= 0.97` và `verified = true`.
- `disk_space >= 250` GB NVMe *(lưu ý đặc thù Vast.ai: ổ cứng local gắn cứng lúc tạo, **không resize được sau khi tạo** → cấp sẵn **250–300 GB** ngay từ đầu)*.
- `inet_down >= 800` Mbps và **`inet_down_cost <= 0.01`, `inet_up_cost <= 0.01` ($/GB)** để tránh bẫy host giá GPU rẻ nhưng chém phí băng thông tải 60GB model.
- `direct_port_count >= 1`, `use_ssh = true`, `ssh_direct = true`.

### 3.3. Bảo vệ Tài sản IP LoRA trên Host P2P (`RAM-Disk Vault`)

Host trên Vast.ai thuộc sở hữu của bên thứ 3. Để bảo vệ tuyệt đối các file LoRA đã mất nhiều công sức tinh chỉnh:
1. Container cấp phân vùng RAM-disk **8GB** tại `/dev/shm/vault_loras` (máy A100 80GB luôn có 128–256GB RAM hệ thống).
2. `extra_model_paths.yaml` của ComfyUI trỏ thư mục `loras` trực tiếp vào `/dev/shm/vault_loras`.
3. Backend giải mã file LoRA từ Cloudflare R2 trong bộ nhớ → đẩy thẳng qua kênh **SSH SFTP/Stream** vào `/dev/shm/vault_loras` (**0 byte ghi xuống ổ cứng vật lý host P2P**).
4. Trước khi **Stop** hoặc **Destroy** instance (hoặc khi hết phiên idle), SSH Manager tự động xóa trắng `/dev/shm/vault_loras`.

### 3.4. Quy trình Kết nối SSH & Chống Quên Tắt Máy

> **Đồng bộ hiện tại:** Sơ đồ chi tiết theo mã nguồn mới nhất (11 backend modules, 13 khối DAG, 16 bảng PostgreSQL, 7 màn hình Web Studio) xem tại [docs/ARCHITECTURE.md](ARCHITECTURE.md).

```mermaid
sequenceDiagram
    participant API as Backend Orchestrator
    participant SSH as AsyncSSH Tunnel Manager
    participant Vast as Vast.ai A100 80GB
    participant R2 as Cloudflare R2

    API->>SSH: Yêu cầu chạy Node trên A100
    SSH->>Vast: Kiểm tra trạng thái (Start mất 30s nếu đang STOP; Provision mới nếu chưa có)
    SSH->>Vast: Mở SSH Port Forwarding (-L 18188:127.0.0.1:8188) + Heartbeat tự nối lại
    R2-->>SSH: Tải & giải mã AES-256 LoRA của Style Pack
    SSH->>Vast: Stream LoRA trực tiếp vào RAM-disk (/dev/shm/vault_loras)
    SSH->>Vast: Gửi Workflow JSON tới ComfyUI (/prompt) & theo dõi tiến độ (/ws)
    Vast-->>R2: Đẩy ảnh/video Output lên Bucket vnfilm-studio-vault
    Vast-->>API: Trả Node Output Artifact + chi phí GPU thực tế
    Note over SSH,Vast: Hết 15 phút rảnh: Xóa sạch /dev/shm/vault_loras -> Gọi API STOP máy ($0 GPU)
```

- **Trong tuần sản xuất:** Dùng **STOP** (chi phí GPU = `$0`, chỉ giữ ổ `/data` ~`$0.02/giờ`, bật lại mất **30 giây** do Base Model vẫn còn nguyên trên đĩa).
- **Nghỉ dài ngày:** Dùng **DESTROY** trên Web UI để đưa chi phí về đúng `$0`.
- **Giới hạn an toàn:** Cấu hình `idle_timeout_min = 15` và `daily_budget_cap_usd` để tự động cảnh báo & dừng máy nếu vượt ngân sách ngày.

---

## 4. Lộ trình Chuẩn bị Sẵn cho Thương mại hóa Sau này

Dù **V1 chỉ làm cho bạn tự vận hành nội bộ** (không xây billing/multi-tenant cồng kềnh), 3 thiết kế nền móng sau đã được cài sẵn:
1. Toàn bộ mã nguồn viết **Clean-room** (không dính GPL-2.0 của LosslessCut, AGPL-3.0 của Moyin, hay Elastic 2.0 của DramaClaw).
2. Mọi tài sản cốt lõi trong DB đã có cờ `is_secret_ip` và bảng `style_pack_versions` riêng biệt.
3. Mọi biên dịch Prompt Ontology & nạp LoRA đều diễn ra **100% ở phía Server** — trình duyệt khách hàng sau này sẽ không bao giờ chạm tới file LoRA hay Prompt bí mật.
