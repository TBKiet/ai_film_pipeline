# Thiết Kế Kiến Trúc Hệ Thống Chi Tiết (System Design Blueprint)
## Nền Tảng Sản Xuất Phim Ngắn AI Thuần Việt Đa Chủ Đề (15–20s) — Kiến Trúc Bảo Vệ IP & Tối Ưu Vast.ai A100 80GB

> [!IMPORTANT]
> **Tài liệu này khóa toàn bộ thiết kế kỹ thuật trước khi viết code**, giải quyết đồng thời 4 bài toán chiến lược đã chốt:
> 1. **Nội bộ sản xuất hàng loạt hôm nay → Sẵn sàng bán thương mại ngày mai** mà không vướng bẫy giấy phép (Clean-room codebase, kiến trúc multi-tenant sẵn từ DB).
> 2. **Bảo vệ "Con hào IP" (Style Pack DB Vault):** Người dùng mua nền tảng sau này chỉ có thể *gọi sử dụng* các Gói Phong Cách Việt Nam đã tune của bạn thông qua máy chủ thực thi — **tuyệt đối không thể tải hay xem lén file LoRA, Workflow JSON, hay Prompt Ontology gốc**.
> 3. **Kiến trúc tổng quát (Domain-Agnostic, 0% Hardcode chủ đề):** Mọi chủ đề (*Thời chiến*, *Học đường*, *Đời sống*, *Cổ trang*...) đều được điều khiển 100% bởi dữ liệu trong DB. **"Trận Điện Biên Phủ (1954)"** sẽ là bản ghi dữ liệu mẫu đầu tiên (**Pilot Pack #1**) để kiểm chứng toàn hệ thống.
> 4. **Khai thác tối đa sức mạnh Vast.ai NVIDIA A100 80GB VRAM qua SSH:** Quy hoạch VRAM không cần swap model + nạp LoRA bí mật vào RAM-disk (`tmpfs`) chống rò rỉ dữ liệu trên host P2P.

---

## 1. Chiến Lược Phần Mềm, Bản Quyền & Mô Hình Bảo Vệ IP

### 1.1. Tại sao KHÔNG fork trực tiếp DramaClaw mà xây "Clean-room lấy cảm hứng DramaClaw"?

| Tiêu chí | Fork từ DramaClaw | Tự xây Clean-room (Lấy cảm hứng UX/Kiến trúc) |
| :--- | :--- | :--- |
| **Bán cho người dùng sau này (SaaS / Subscription)** | **BỊ CẤM** bởi giấy phép Elastic License 2.0 (chỉ cho dùng nội bộ, cấm cung cấp dịch vụ hosted cho người khác). | **100% toàn quyền thương mại**, tự do định giá theo gói/credit hoặc bán quyền dùng Style Pack. |
| **Bảo vệ DB dữ liệu đã tune (IP Vault)** | DramaClaw thiết kế để người dùng tự giữ toàn bộ prompt/workflow minh bạch trên máy họ. | Thiết kế sẵn cơ chế **Server-side Prompt Compilation + Ephemeral RAM-disk LoRA Injection** ngay từ ngày đầu. |
| **Mức độ dễ dùng cho người Việt** | Canvas vô tận 18 loại node + 3D Previz khá rối với biên kịch/editor phổ thông. | Tinh gọn thành **5 bước tuyến tính trực quan 100% Tiếng Việt** + Thanh Trợ lý Đạo diễn AI (như Xia Director). |
| **Tối ưu Vast.ai A100 80GB SSH** | Phải viết lại tầng quản lý SSH/GPU/Vast.ai API phức tạp trên codebase lạ. | Tích hợp Vast.ai API + SSH Tunnel + Cost Tracker + Auto-Stop gọn gàng ngay trong lõi Backend. |

### 1.2. Kiến trúc "Con hào IP" — Tách biệt Công cụ (Tool) và Dữ liệu Phong cách (Style Vault)

Khi bạn mở bán nền tảng cho người dùng ngoài trong tương lai, người dùng sẽ chỉ thấy **Vỏ ngoài (Public Interface)** của Style Pack (tên gói, ảnh minh họa, các thanh trượt/tùy chọn đơn giản), còn toàn bộ **Bí quyết đã tune (Secret IP)** nằm hoàn toàn phía sau tường lửa của Backend:

```mermaid
flowchart LR
    subgraph ClientSide["Trình Duyệt Người Dùng (Untrusted Zone)"]
        U_Int["Admin / Đội Nội Bộ\n(Thấy cả Studio + Phòng Lab Tuning)"]
        U_Ext["Khách Hàng Sau Này\n(Chỉ thấy Studio + Chọn Style Pack đã mua)"]
    end

    subgraph ControlPlane["Máy Chủ Trung Tâm (Trusted Control Plane)"]
        Auth["Phân Quyền & Gói Thuê Bao\n(RBAC + Entitlement Check)"]
        Compiler["Bộ Biên Dịch Bí Mật\n(Prompt Ontology + Guardrails + Workflow Injector)"]
        VaultDB[("PostgreSQL\nStyle Pack DB + Dynamic Schemas")]
        VaultR2[("Cloudflare R2 Private Vault\nLoRA Mã Hóa AES-256 + LUT + Refs")]
    end

    subgraph WorkerPlane["Vast.ai A100 80GB (Ephemeral Execution Zone)"]
        RAM["RAM-Disk /dev/shm/vault\n(Chứa LoRA tạm trong bộ nhớ RAM)"]
        Comfy["ComfyUI Headless Engine\n(Chỉ nhận lệnh qua SSH Tunnel)"]
    end

    U_Int --> Auth
    U_Ext --> Auth
    Auth -- "Chỉ trả về ID gói, tên, ảnh mẫu, kết quả MP4/PNG" --> U_Ext
    Auth --> Compiler
    Compiler <--> VaultDB
    Compiler <--> VaultR2
    Compiler == "SSH Tunnel + Đẩy LoRA trực tiếp vào RAM" ==> RAM
    RAM --> Comfy
    Comfy == "Trả ảnh/video đầu ra về R2" ==> VaultR2
```

> [!CAUTION]
> **Quy tắc vàng bảo mật IP trên API:** API trả về cho khách hàng ngoài **TUYỆT ĐỐI KHÔNG BAO GIỜ** trả các trường `compiled_english_prompt`, `negative_prompt`, `lora_file_path`, `comfyui_workflow_json`, hoặc `seed_recipe`. Mọi dữ liệu đó chỉ được xử lý nội bộ trên Server (trừ khi user có vai trò `INTERNAL_TUNER` / `ADMIN`).

### 1.3. Chuẩn hóa Giấy phép Thương mại Sạch (Commercial-Safe Stack)

Để khi chuyển từ nội bộ sang thương mại hóa không phải vứt bỏ LoRA đã mất công train (vì LoRA gắn chặt với Base Model!), cần chốt Base Model sạch ngay từ Phase 0:

| Hạng mục | Lựa chọn Sạch 100% Thương mại (Khuyên dùng) | Giấy phép | Lưu ý quan trọng |
| :--- | :--- | :--- | :--- |
| **Video Base Model** | **Wan 2.2 A14B (MoE)** & **Wan 2.2 TI2V-5B** | **Apache 2.0** | Thoải mái train LoRA, self-host & bán dịch vụ tạo video thương mại. |
| **Video Draft / Nhanh** | **LTX-2.5** | LTX Community | Miễn phí thương mại cho doanh nghiệp có doanh thu dưới \$10M/năm. |
| **Image Base Model** | **Qwen-Image (v1 gốc)** hoặc **FLUX.1 [schnell]** / **Z-Image-Turbo** *(hoặc mua license FLUX.1 dev nếu cần)* | **Apache 2.0** | **Tránh train LoRA thương mại trên `FLUX.1 [dev]`** khi chưa mua license BFL, và lưu ý kiểm tra bản `Qwen-Image` phải là bản Apache 2.0 (không dùng bản 2.1+ Research License). |
| **TTS Tiếng Việt** | **VieNeu-TTS v3 Turbo** (+ adapter tùy chọn Vbee/FPT.AI/ElevenLabs) | Open-source | Chạy trực tiếp trên A100; dễ mở rộng thêm giọng bản quyền cao cấp. |
| **SFX Đồng bộ Video** | **MMAudio** | MIT | Sinh âm thanh hiện trường theo từng clip video. |
| **Video Render Hậu kỳ** | **FFmpeg** (Server-side render) + **Canvas/WebCodecs hoặc Remotion** | LGPL/MIT | Lưu ý: **Remotion** cần mua Company License nếu vận hành SaaS thương mại công ty >3 người; để 100% miễn phí license khi thương mại hóa, có thể dùng **Custom HTML5 Video/Canvas Player (Preview) + Native FFmpeg (Export)** hoặc mua Remotion license khi có doanh thu. |

---

## 2. Thiết Kế Cơ Sở Dữ Liệu Tổng Quát (Data-Driven, Không Hardcode Chủ Đề)

### 2.1. Sơ đồ Quan hệ Thực thể (ER Diagram)

```mermaid
erDiagram
    ORGANIZATIONS ||--o{ USERS : has
    ORGANIZATIONS ||--o{ SERIES : owns
    ORGANIZATIONS ||--o{ PACK_ENTITLEMENTS : licenses

    THEMES ||--o{ STYLE_PACKS : categorizes
    STYLE_PACKS ||--o{ STYLE_PACK_VERSIONS : versions
    STYLE_PACKS ||--o{ PACK_ENTITLEMENTS : grants
    STYLE_PACK_VERSIONS ||--o{ STYLE_PACK_ASSETS : contains
    STYLE_PACK_VERSIONS ||--o{ PROMPT_ONTOLOGIES : defines
    STYLE_PACK_VERSIONS ||--o{ LORA_TRAINING_JOBS : produced_by

    SERIES ||--o{ EPISODES : contains
    STYLE_PACK_VERSIONS ||--o{ EPISODES : styles
    EPISODES ||--o{ SHOTS : breaks_into
    SHOTS ||--o{ SHOT_RENDERS : generates
    SHOT_RENDERS ||--o{ TUNING_EVALUATIONS : rated_by

    EPISODES ||--o| EDIT_TIMELINES : edited_in
    EDIT_TIMELINES ||--o{ EXPORTS : outputs

    GPU_INSTANCES ||--o{ RENDER_JOBS : executes
    SHOT_RENDERS ||--o| RENDER_JOBS : tracked_by
    LORA_TRAINING_JOBS ||--o| GPU_INSTANCES : runs_on
```

### 2.2. Đặc tả Chi tiết 12 Nhóm Bảng PostgreSQL

#### Nhóm A: Hệ thống Đa tổ chức & Phân quyền (Multi-tenant & IP Protection)
1. **`organizations` & `users`**:
   - `organizations(id, name, plan_tier, is_internal_owner, credit_balance, created_at)`
   - `users(id, org_id, email, full_name, role)` — `role` gồm `OWNER_ADMIN`, `INTERNAL_TUNER`, `INTERNAL_CREATOR`, `EXTERNAL_CUSTOMER`.
2. **`pack_entitlements`** *(Cổng kiếm tiền từ DB Style Pack sau này)*:
   - `(id, org_id, style_pack_id, access_level ['USE_ONLY' | 'INSPECT_AND_TUNE'], valid_from, valid_until, max_episodes_per_month)`
   - Khách hàng ngoài chỉ có `USE_ONLY` (được tạo phim bằng Style Pack của bạn, không xem được tài sản bí mật bên trong).

#### Nhóm B: Chủ đề Động & Kho Dữ liệu Phong cách (Core IP Vault — 0% Hardcode)
3. **`themes`** *(Chủ đề hoàn toàn điều khiển bằng dữ liệu)*:
   - `id`, `slug` (VD: `lich-su-thoi-chien`, `hoc-duong-vn`, `doi-song-hang-ngay`), `name_vi`, `description_vi`, `cover_url`
   - **`brief_schema_json` (JSONB)**: Định nghĩa các trường nhập liệu động sẽ tự động render thành Form trên giao diện Web!
   - **`default_guardrails_json` (JSONB)**: Bộ quy tắc kiểm duyệt/chống sai lệch mặc định của chủ đề.
4. **`style_packs`**:
   - `id`, `theme_id`, `slug` (VD: `vn-dien-bien-phu-1954`), `name_vi`, `description_vi`, `visibility` (`PRIVATE_INTERNAL`, `MARKETPLACE_PAID`, `PUBLIC_FREE`), `active_golden_version_id`, `thumbnail_urls JSONB`, `demo_video_url`.
5. **`style_pack_versions`** *(Đóng băng mọi dữ liệu đã tune theo phiên bản để sản xuất hàng loạt ổn định)*:
   - `id`, `style_pack_id`, `version_tag` (VD: `v0.1-alpha`, `v1.0-golden`), `status` (`TUNING`, `GOLDEN`, `ARCHIVED`)
   - **`visual_config_json` (JSONB)**: Base Image Model, Base Video Model, danh sách LoRA IDs + trọng số (`strength`), sampler, steps, CFG, resolution mặc định (`720x1280` hoặc `1280x720`), hệ số IP-Adapter/ControlNet.
   - **`post_preset_json` (JSONB)**: LUT mặc định, cường độ hạt phim, cấu hình giọng đọc mặc định, phong cách phụ đề tiếng Việt, nhạc nền mặc định, mức Audio Ducking.
   - **`director_system_prompt` (TEXT — Bí mật)**: System prompt riêng cho LLM Biên kịch & Đạo diễn khi làm phim theo phong cách này (VD: cách đặt góc máy, nhịp cắt, cách viết lời dẫn truyền cảm).
   - `quality_score_avg`, `notes_vi`, `created_by`, `promoted_at`.
6. **`style_pack_assets`** *(Kho file tài sản gắn vào phiên bản Style Pack)*:
   - `id`, `style_pack_version_id`, `asset_type` (`IMAGE_LORA`, `VIDEO_LORA`, `REF_SCENE`, `REF_PROP`, `REF_COSTUME`, `REF_LIGHTING`, `WORKFLOW_IMAGE_JSON`, `WORKFLOW_VIDEO_JSON`, `COLOR_LUT`, `VOICE_SAMPLE`, `BGM_TRACK`, `SFX_AMBIENCE`, `OVERLAY_ASSET`)
   - `name_vi`, `tags JSONB` (VD: `["đồi đất đỏ", "sương sớm", "giao thông hào"]`), `storage_uri` (đường dẫn Cloudflare R2), `sha256_hash`, `file_size_bytes`
   - **`is_secret_ip` (BOOLEAN)**: `true` với LoRA, Workflow JSON, Prompt rules; `false` với ảnh đại diện preview.
   - **`encryption_key_ref` (TEXT)**: Tham chiếu khóa giải mã AES-256 trên server cho các file LoRA độc quyền.
7. **`prompt_ontologies`** *(Từ điển dịch & khóa văn hóa Việt Nam — Chìa khóa trị bệnh "lai Tàu/lai Mỹ")*:
   - `id`, `style_pack_version_id`, `category` (`LANDSCAPE`, `ARCHITECTURE`, `PROP`, `COSTUME`, `WEATHER`, `CAMERA`, `NEGATIVE_GUARDRAIL`)
   - `vi_keyword` (VD: `"mũ nan bọc lưới"`, `"giao thông hào"`, `"lòng chảo Mường Thanh"`)
   - `en_visual_expansion` (Mô tả thị giác tiếng Anh chính xác về chất liệu, hình dáng, màu sắc để model AI hiểu tuyệt đối)
   - `negative_terms` (Từ khóa cấm bắt buộc chèn khi từ này xuất hiện)
   - `priority` (độ ưu tiên khi biên dịch).

#### Nhóm C: Quản lý Sản xuất Phim Nhiều Tập (Series → Episode → Shot)
8. **`series`**:
   - `id`, `org_id`, `theme_id`, `default_style_pack_version_id`, `title_vi`, `synopsis_vi`, `aspect_ratio` (`9:16` hoặc `16:9`), `target_duration_sec` (`15`–`20`), `series_continuity_json` (lưu các yếu tố xuyên suốt nhiều tập: màu chủ đạo, bối cảnh cố định, giọng người kể chuyện).
9. **`episodes`**:
   - `id`, `series_id`, `episode_number`, `title_vi`, `style_pack_version_id`
   - `raw_script_vi` (Kịch bản/ý tưởng người dùng nhập), `user_ref_asset_ids JSONB` (Ảnh ref người dùng tải lên nếu có)
   - **`dynamic_brief_values` (JSONB)**: Giá trị điền từ form động của Theme (VD: `{"character_presence": 20, "weather": "sương sớm", "pacing": "trầm lắng"}`)
   - `narration_script_vi` (Toàn bộ lời dẫn đã duyệt), `status` (`DRAFT`, `STORYBOARDING`, `GATE1_KEYFRAME_REVIEW`, `VIDEO_GENERATING`, `GATE2_VIDEO_REVIEW`, `EDITING`, `EXPORTED`), `total_gpu_cost_usd`.
10. **`shots` & `shot_renders`**:
    - `shots(id, episode_id, shot_index, duration_sec, shot_type, camera_motion, scene_desc_vi, narration_line_vi, sfx_cue_vi, compiled_image_prompt_secret, compiled_video_prompt_secret, compiled_negative_secret, selected_keyframe_render_id, selected_video_render_id)`
    - `shot_renders(id, shot_id, render_stage ['KEYFRAME' | 'VIDEO_DRAFT' | 'VIDEO_FINAL' | 'AUDIO_SFX'], version_no, storage_uri, seed, params_snapshot_json, status, duration_ms, gpu_cost_usd, created_at)`
    - *Lợi ích:* Mỗi cảnh giữ lại toàn bộ lịch sử các lần gen (`v1`, `v2`, `v3`), người dùng chọn bản đẹp nhất bằng 1 click, hoặc quay lại chỉ gen riêng 1 cảnh hỏng mà không ảnh hưởng các cảnh khác!

#### Nhóm D: Vòng lặp Tinh chỉnh (Tuning Lab) & Hạ tầng GPU SSH & Hậu kỳ
11. **`tuning_evaluations` & `lora_training_jobs`**:
    - `tuning_evaluations(id, shot_render_id, rating_score [1..5], is_dataset_candidate, failure_tags JSONB, notes_vi, reviewer_id)`
      - `failure_tags` chuẩn hóa: `["lai_trung_quoc", "lai_hollywood", "sai_thoi_ky", "sai_trang_phuc", "meo_vat_ly", "mau_khong_dong_nhat", "dat_chuan_vn"]`.
    - `lora_training_jobs(id, source_style_pack_version_id, target_style_pack_version_id, target_model ['IMAGE_LORA' | 'VIDEO_LORA'], dataset_manifest_json, hyperparams_json, gpu_instance_id, status, loss_curve_json, output_asset_id, cost_usd)`.
12. **`gpu_instances`, `render_jobs`, `edit_timelines`, `exports`**:
    - `gpu_instances(id, provider ['VAST_AI' | 'MANUAL_SSH'], external_instance_id, gpu_model, vram_gb, ssh_host, ssh_port, ssh_user, hourly_price_usd, disk_gb, status ['PROVISIONING' | 'BOOTSTRAPPING' | 'READY' | 'BUSY' | 'STOPPED' | 'DESTROYED'], idle_timeout_min, last_active_at, accumulated_cost_usd)`.
    - `render_jobs(id, job_type, episode_id, shot_id, gpu_instance_id, comfy_prompt_id, phase_group, progress_pct, status, retry_count, error_log, started_at, finished_at)`.
    - `edit_timelines(id, episode_id, timeline_state_json, audio_mix_json, subtitle_tracks_json, overlay_tracks_json, updated_at)`.
    - `exports(id, episode_id, timeline_id, aspect_ratio, resolution, output_video_uri, subtitle_srt_uri, loudness_lufs, qa_report_json, created_at)`.

### 2.3. Minh họa Cơ chế Không Hardcode (`brief_schema_json` trong bảng `themes`)

Cùng 1 giao diện Web, chỉ cần đổi bản ghi trong DB là Form Nhập liệu tự biến hình theo chủ đề:

```json
// Ví dụ 1: Theme "Lịch sử & Thời chiến Việt Nam"
{
  "fields": [
    { "key": "historical_moment", "label_vi": "Giai đoạn / Sự kiện", "type": "select", "options": ["Điện Biên Phủ 1954", "Việt Bắc 1947", "Trường Sơn 1968", "Hà Nội 1972"] },
    { "key": "region", "label_vi": "Vùng miền bối cảnh", "type": "select", "options": ["Tây Bắc núi rừng", "Đồng bằng Bắc Bộ", "Trung Bộ đất đỏ", "Nam Bộ sông nước"] },
    { "key": "atmosphere", "label_vi": "Không khí / Thời tiết", "type": "select", "options": ["Sương sớm mù dày", "Khói lửa chập tối", "Mưa rừng tầm tã", "Hoàng hôn tĩnh lặng"] },
    { "key": "character_focus", "label_vi": "Tỷ lệ xuất hiện con người (%)", "type": "slider", "min": 0, "max": 60, "default": 20 }
  ]
}

// Ví dụ 2: Sau này thêm Theme "Học đường Việt Nam" — KHÔNG SỬA 1 DÒNG CODE NÀO!
{
  "fields": [
    { "key": "era_decade", "label_vi": "Thập niên", "type": "select", "options": ["Thập niên 90", "2000s Hoài niệm", "Hiện đại 2020s"] },
    { "key": "school_setting", "label_vi": "Không gian chính", "type": "select", "options": ["Sân trường phượng vĩ", "Hành lang lớp học", "Quán cóc cổng trường", "Con đường đạp xe tan học"] },
    { "key": "time_of_day", "label_vi": "Thời điểm trong ngày", "type": "select", "options": ["Nắng sáng đầu giờ", "Mưa rào mùa hạ", "Chiều tà tan trường"] },
    { "key": "character_focus", "label_vi": "Tỷ lệ xuất hiện con người (%)", "type": "slider", "min": 0, "max": 60, "default": 25 }
  ]
}
```

---

## 3. Kiến Trúc Hạ Tầng Vast.ai NVIDIA A100 80GB Qua SSH

### 3.1. Lợi thế Khổng lồ của A100 80GB: Chiến lược "Zero-Swap VRAM Residency"

Khác với GPU 24GB (phải tắt/mở model liên tục làm tốn thêm 40–60 giây mỗi lần chuyển pha), **NVIDIA A100 80GB** cho phép **giữ nóng đồng thời** toàn bộ chuỗi tạo phim trong VRAM mà vẫn dư bộ nhớ an toàn:

| Thành phần nạp trên A100 80GB | Định dạng tối ưu | VRAM tiêu thụ | Tốc độ xử lý ước tính trên A100 |
| :--- | :---: | :---: | :--- |
| **Image Model** (`Qwen-Image v1` hoặc `FLUX`) + Image LoRA VN | BF16 / FP8 | ~16–20 GB | ~4–6 giây / ảnh Keyframe (1024px) |
| **Video Model** (`Wan 2.2 A14B MoE` — High & Low noise) + Video LoRA | FP8 / BF16 | ~24–28 GB | ~40–65 giây / clip 5 giây (720p@24fps) |
| **Text Encoder (`T5-XXL` / `UMT5`) + CLIP Vision + VAE** | FP16 / FP8 | ~11 GB | < 1 giây |
| **Audio Stack** (`VieNeu-TTS v3` + `MMAudio`) | FP16 | ~5 GB | ~3–5 giây / tập |
| **Vùng đệm Activation & Batching (Chống OOM)** | Dynamic | ~16–24 GB trống | Đảm bảo ổn định 100%, không crash |
| **TỔNG CỘNG** | **Full Residency** | **~56–64 / 80 GB** | **~3.5 – 5 phút GPU / tập 20 giây!** |

> [!TIP]
> **Chi phí thực tế trên Vast.ai A100 80GB (~\$0.65–\$0.85/giờ):**
> - **1 tập phim 15–20 giây** (4 cảnh, hệ số reroll trung bình 1.8x): tốn ~4–6 phút GPU → chỉ **~\$0.05 – \$0.09 / tập** *(~1.300 – 2.300 VNĐ/tập)*!
> - **Huấn luyện 1 Image LoRA** (60 ảnh, 1.500–2.000 steps): chỉ mất **~18–25 phút** trên A100 → tốn chưa đến **\$0.35 / lần train**!
> - **Huấn luyện 1 Wan 2.2 Video LoRA** (`musubi-tuner`): mất **~2–3 giờ** → chỉ khoảng **\$1.50 – \$2.50 / lần train**!

### 3.2. Bộ lọc Chuẩn Tìm Máy Vast.ai & Quản lý Vòng đời (Stop vs. Destroy)

Vì Vast.ai là chợ GPU phi tập trung và **ổ cứng local gắn cứng theo máy, không resize được sau khi tạo**, SSH Orchestrator cần tuân thủ 4 quy tắc kỹ thuật bắt buộc:

1. **Bộ lọc Offer tự động qua Vast.ai API:**
   - `gpu_name = "A100"` và `gpu_ram >= 80000` (ưu tiên A100 SXM4 80GB nhanh hơn PCIe ~20–30%).
   - `reliability >= 0.97` và `verified = true` (tránh host rớt mạng giữa chừng).
   - `disk_space >= 250` GB NVMe (cấp cố định **250–300 GB** ngay lúc khởi tạo để chứa đủ bộ Base Models + Cache + Dataset Train LoRA).
   - `inet_down >= 800` Mbps và `inet_down_cost <= 0.01`, `inet_up_cost <= 0.01` (`$/GB`) — **tránh bẫy host giá GPU rẻ nhưng chém phí băng thông tải model!**
   - `direct_port_count >= 1` (`use_ssh: true`, `ssh_direct: true`).
2. **Chiến lược Khởi tạo Siêu tốc (Custom Docker Template + R2 Mirror):**
   - Dựng 1 Docker Image sẵn (`ghcr.io/<your-org>/vnfilm-worker-a100:latest`) chứa sẵn CUDA, PyTorch, ComfyUI, toàn bộ Custom Nodes cố định phiên bản (`WanVideoWrapper`, `IPAdapter`, `ControlNet`, `VideoHelperSuite`, `MMAudio`, `VieNeu-TTS`), `ai-toolkit`, `musubi-tuner`, `rclone`, `aria2c`.
   - Lưu bản sao Base Models trên **Cloudflare R2** (phí egress \$0) → khi tạo máy Vast.ai mới, script `onstart` chạy `rclone copy --transfers 16` kéo model vào `/data/models` chỉ trong **2–4 phút**.
3. **Cơ chế Bảo vệ IP Độc quyền trên Host P2P (`RAM-Disk Vault`):**
   - Các host Vast.ai thuộc sở hữu của bên thứ 3. Do đó **TUYỆT ĐỐI KHÔNG** lưu các file LoRA đã tune của bạn xuống ổ đĩa vật lý `/data`!
   - Thay vào đó, container cấp 1 phân vùng RAM-disk **8GB** tại `/dev/shm/vault_loras` (máy A100 80GB luôn có 128–256GB RAM hệ thống) và trỏ `extra_model_paths.yaml` của ComfyUI vào đó.
   - Orchestrator giải mã LoRA từ R2 Vault → đẩy qua luồng SSH stream trực tiếp vào `/dev/shm/vault_loras` → chạy xong hoặc dừng máy là **xóa trắng bộ nhớ RAM ngay lập tức, 0 dấu vết trên ổ cứng host P2P!**
4. **Chiến lược Tiết kiệm Chi phí (Stop trong tuần — Destroy khi nghỉ dài):**
   - Trong đợt sản xuất trong tuần: Khi hàng đợi trống quá **15 phút**, hệ thống tự xóa RAM-disk và gọi Vast.ai API **STOP** instance (tiền GPU = \$0, chỉ tốn phí giữ ổ 250GB khoảng ~\$0.02/giờ; khi bật lại chỉ mất **30 giây** vì Base Models vẫn còn nguyên trên `/data`!).
   - Kết thúc đợt sản xuất dài ngày: Bấm **DESTROY** ngay trên giao diện Web Tiếng Việt để cắt chi phí về đúng **\$0**.

### 3.3. Luồng Tương tác Chi tiết qua SSH Tunnel (Sequence Diagram)

```mermaid
sequenceDiagram
    actor User as Đạo diễn / Người dùng (Web UI VN)
    participant API as Backend Orchestrator (FastAPI)
    participant Vault as Style Pack DB & R2 Vault
    participant SSH as SSH Tunnel Manager (AsyncSSH)
    participant Vast as Vast.ai A100 80GB (ComfyUI + RAM-Disk)

    User->>API: 1. Nhập Script + Brief + Chọn Style Pack -> Bấm "Tạo Storyboard"
    API->>Vault: 2. Kiểm tra quyền (Entitlement) & lấy Style Pack Version + Ontology
    API->>API: 3. LLM Đạo diễn chia 3-5 cảnh + Biên dịch Prompt VN + Guardrails (Server-side)
    API->>SSH: 4. Kiểm tra A100 Worker (Tự Start hoặc Tạo mới từ Template nếu chưa chạy)
    SSH->>Vast: 5. Mở SSH Tunnel bảo mật (Local:18188 -> Remote:127.0.0.1:8188)
    Vault-->>SSH: 6. Giải mã LoRA bí mật của Style Pack
    SSH->>Vast: 7. Stream LoRA trực tiếp vào RAM-disk (/dev/shm/vault_loras)
    SSH->>Vast: 8. Nộp Workflow JSON Keyframe qua HTTP (/prompt) & lắng nghe WebSocket (/ws)
    Vast-->>API: 9. Stream tiến độ % theo thời gian thực -> Cập nhật thanh tiến độ Web UI
    Vast-->>API: 10. Trả ảnh Keyframe về R2 Storage -> Trình duyệt hiển thị ở CỔNG DUYỆT 1
    User->>API: 11. Duyệt ảnh đạt (hoặc bấm "Tạo lại cảnh 2") -> Bấm "Quay Video AI"
    SSH->>Vast: 12. Chạy Batch Wan 2.2 I2V (4 cảnh) + MMAudio + VieNeu-TTS trên cùng VRAM
    Vast-->>API: 13. Trả Video Clip + Audio về R2 -> Tự động FFmpeg Auto-Assembly bản dựng thô
    API->>User: 14. Mở Phòng Dựng Phim (Timeline Editor) để tinh chỉnh phụ đề/âm thanh/nền & Xuất MP4
    Note over SSH,Vast: Sau 15 phút rảnh: Xóa sạch /dev/shm/vault_loras & Tự động STOP GPU Vast.ai
```

---

## 4. Thiết Kế Trải Nghiệm Người Dùng (UX/UI) — "DramaClaw Thuần Việt & Tinh Gọn"

Giao diện được thiết kế **100% tiếng Việt tự nhiên**, chia làm **2 Không gian làm việc (Workspaces)** tách biệt rõ quyền truy cập:

### 4.1. Không gian 1: Studio Làm Phim (Dành cho đội sản xuất & khách hàng tương lai)

Thay vì ép người dùng nối hàng chục dây node trên canvas phức tạp, giao diện kết hợp **Thanh quy trình 5 bước trên cùng** + **Cửa sổ làm việc trung tâm** + **Trợ lý Đạo diễn AI (Cột phải — lấy cảm hứng từ Xia Director nhưng tối giản thao tác)**:

| Bước | Tên màn hình (Tiếng Việt) | Chức năng chính & Thao tác người dùng | Điểm "dễ dùng" tối ưu cho người Việt |
| :---: | :--- | :--- | :--- |
| **1** | **Ý tưởng & Kịch bản** | - Chọn **Chủ đề** & **Gói Phong Cách** (có ảnh/video xem trước).<br>- Điền **Form Động** của chủ đề đó (VD: tỷ lệ nhân vật, bối cảnh, thời tiết, định dạng 9:16 / 16:9).<br>- Dán ý tưởng ngắn, kịch bản từng cảnh, hoặc nhập hàng loạt 10 tập.<br>- Upload ảnh Ref riêng (nếu có) hoặc để trống để dùng Kho Ảnh Chuẩn của Gói Phong Cách.<br>- Bấm **"AI Phân Cảnh & Viết Lời Dẫn"** → hiện bảng 3–5 cảnh (Cảnh 1..4, thời lượng 4–5s, mô tả hình ảnh tiếng Việt, góc quay, câu lời dẫn). | - Cho phép sửa trực tiếp từng câu mô tả tiếng Việt hoặc chat với Trợ lý Đạo diễn bên phải (*"Cảnh 2 làm tối và nhiều khói hơn, bỏ cận mặt nhân vật"*).<br>- Tự đếm số từ lời dẫn so với thời lượng 15–20s (cảnh báo ngay nếu lời dẫn quá dài, đọc không kịp!). |
| **2** | **Xưởng Khung Hình (Cổng Duyệt 1)** | - Hiển thị lưới 3–5 **Ảnh Khung Hình Đầu (Keyframe)** song song.<br>- Mỗi cảnh có nút: `Duyệt`, `Tạo lại cảnh này`, `Đổi góc máy (Rộng/Trung/Cận đạo cụ)`, `Sửa vùng nhỏ (Inpaint)`, hoặc `Tải ảnh khác lên`.<br>- Có lịch sử các phiên bản ảnh (`v1`, `v2`, `v3`) để bấm so sánh. | - Thanh trượt thân thiện: *Độ giống ảnh mẫu* · *Ánh sáng* (ẩn hoàn toàn CFG/Steps/Seed ở chế độ thường).<br>- Khóa nút "Quay Video" cho tới khi tất cả cảnh đã được Duyệt → không bao giờ lãng phí GPU! |
| **3** | **Phòng Quay Video AI (Cổng Duyệt 2)** | - Bấm **"Quay toàn bộ tập"** (hoặc quay từng cảnh).<br>- Theo dõi thanh tiến độ từng cảnh theo thời gian thực + thanh trạng thái GPU Vast.ai ở góc trên (`A100 80GB • Đang chạy • ~2.100đ`).<br>- Xem phát nối tiếp cả 4 clip thô (có nút lặp lại từng cảnh).<br>- Cảnh nào chuyển động bị méo → bấm **"Quay lại riêng cảnh này"** (có thể chỉnh mức độ chuyển động: *Tĩnh lặng / Chậm điện ảnh / Kịch tính*). | - Hỗ trợ chế độ **"Quay Nháp Nhanh (LTX-2.5)"** giá siêu rẻ để kiểm tra nhịp cắt trước khi bấm **"Quay Chuẩn Điện Ảnh (Wan 2.2)"**. |
| **4** | **Phòng Dựng Phim (Post-Production)** | - Khi vào màn hình này, hệ thống đã **Tự lắp ráp sẵn 90%** (nối cảnh + áp màu LUT + hạt phim + tạo giọng đọc VieNeu-TTS + SFX MMAudio + Nhạc nền Auto-Ducking + Phụ đề tiếng Việt khớp từng chữ bằng Forced Alignment).<br>- **Timeline 5 dòng trực quan:**<br>  1. `Video` (cắt/ghép/tốc độ/chuyển cảnh/Ken Burns)<br>  2. `Lớp phủ & Nền` (viền điện ảnh, nền mờ đổi tỷ lệ 9:16↔16:9, tiêu đề tập, logo kênh)<br>  3. `Phụ đề Tiếng Việt` (sửa chữ, chọn font Việt chuẩn dấu, bật/tắt **Lưới Vùng An Toàn TikTok/Reels**)<br>  4. `Lời dẫn (VO)` (đổi giọng Bắc/Trung/Nam, chỉnh tốc độ/tạm ngưng)<br>  5. `SFX & Nhạc nền` (chỉnh thanh âm lượng từng lớp, chọn nhạc từ kho của Style Pack). | - Bấm 1 nút **"Chuẩn hóa âm lượng -14 LUFS"**.<br>- Nếu phát hiện 1 cảnh dựng lên không hợp → bấm ngay nút **"Đổi/Quay lại cảnh"** ngay tại track timeline không cần quay ra màn hình cũ. |
| **5** | **Xuất Bản & Lô Hàng Loạt** | - Xuất MP4 `1080p` / `4K` (9:16 và/hoặc 16:9 cùng lúc) + file phụ đề `.srt` + file dự án thô.<br>- **Chế độ Sản xuất Hàng loạt (Batch Mode):** Tải file Excel/CSV hoặc dán danh sách 10–20 tập → Chọn 1 Style Pack Chuẩn → Duyệt hàng loạt toàn bộ Keyframe trên 1 trang lưới → Bấm **"Render qua đêm toàn bộ lô"** (tự động tắt GPU Vast.ai khi xong tập cuối!). | - Gắn thẻ tự động cho từng tập; lưu trữ đồng bộ về kho dự án. |

### 4.2. Không gian 2: Phòng Lab Tinh Chỉnh & Kho IP (Chỉ dành cho Admin Nội bộ)

Đây là **"nhà máy tạo ra giá trị cốt lõi"** giúp bạn tinh chỉnh dần dần cho tới khi ra đúng chất Việt Nam:

1. **Quản lý Chủ đề & Form Động:** Tạo/sửa chủ đề mới và cấu hình các trường nhập liệu (`brief_schema_json`) không cần đụng code.
2. **Trình Quản lý Gói Phong Cách (Style Pack Versioning):** Tạo nhánh mới (`v0.1` → `v0.2` → `v1.0-Golden`), chỉnh sửa trọng số từng LoRA, nạp file ComfyUI Workflow JSON, nạp LUT `.cube`, âm thanh, giọng mẫu.
3. **Từ điển Văn hóa & Luật Cấm (Prompt Ontology Editor):** Bảng quản lý cặp `Từ tiếng Việt ↔ Mô tả hình ảnh tiếng Anh + Từ khóa cấm` (hỗ trợ test thử nhanh 1 câu tiếng Việt xem bộ biên dịch ra prompt tiếng Anh như thế nào).
4. **Phòng Chấm Điểm & Huấn luyện LoRA (Tuning Loop):**
   - Duyệt toàn bộ ảnh/video đã sinh ra trong quá trình thử nghiệm, gắn nhanh nhãn `Đạt chuẩn VN` hoặc các nhãn lỗi (`Lai Trung Quốc`, `Sai thời kỳ`, `Sai kiến trúc`...).
   - Lọc ra các ảnh `Đạt chuẩn VN` + cho phép tải thêm ảnh tư liệu thực tế để tạo **Dataset (30–80 ảnh)**, AI tự động viết caption tiếng Anh chuẩn cho từng ảnh → bấm **"Huấn luyện LoRA trên Vast.ai A100"** → theo dõi biểu đồ Loss và ảnh mẫu từng Epoch ngay trên Web!
   - Khi đạt chuẩn → bấm **"Chốt Bản Chuẩn (Promote to Golden)"** và thiết lập quyền cấp phép nếu muốn mở bán gói đó sau này.
5. **Trạm Điều khiển Cloud GPU Vast.ai:** Quản lý API Key Vast.ai, xem danh sách instance, cấu hình Auto-Idle Stop, giới hạn ngân sách ngày (`Daily Budget Cap`), xem biểu đồ chi phí thực tế theo từng tập phim và từng lần train LoRA.

---

## 5. Thiết Kế Dữ Liệu Mẫu Pilot Pack #1: "Trận Điện Biên Phủ (1954)"

> [!NOTE]
> Toàn bộ đặc tả dưới đây được nhập **100% dưới dạng bản ghi dữ liệu trong DB** (không hardcode trong code), đóng vai trò vừa là **bài kiểm chứng thiết kế tổng quát**, vừa là **kim chỉ nam cho Phase 0 trên Vast.ai A100 80GB**.

### 5.1. Ranh giới Thẩm mỹ & Lịch sử Bắt buộc (Tránh nhầm lẫn 1954 vs 1968 vs Trung Quốc)

Khán giả Việt Nam cực kỳ tinh mắt với bối cảnh lịch sử. Bộ Ontology của gói `vn-dien-bien-phu-1954` phải khóa chặt 2 mặt đối lập:

| Yếu tố | Phải xuất hiện (Authentic 1954 Điện Biên Phủ) | Cấm tuyệt đối (Negative Guardrails) |
| :--- | :--- | :--- |
| **Địa hình & Cảnh quan** | Lòng chảo Mường Thanh rộng lớn bao quanh bởi núi rừng Tây Bắc trùng điệp, sương mù buổi sớm, đồi đất đỏ bazan (đồi A1, Him Lam), rừng tre nứa, suối núi, bầu trời u ám có tia sáng xuyên mây khói. | Rừng dừa Nam Bộ, đầm lầy sông Mê Kông, sa mạc, rừng thông châu Âu, nhà cao tầng/cột điện hiện đại. |
| **Công sự & Kiến trúc** | Giao thông hào đào sâu trong đất đỏ bùn lầy có kè tre/gỗ, hầm chữ A mái lợp đất và cành cây ngụy trang, lán trại tre nứa lá cọ, nhà sàn gỗ lợp tranh của đồng bào Thái vùng Tây Bắc. | Mái ngói cong kiến trúc Trung Hoa, đèn lồng đỏ, chữ Hán trên biển hiệu, tường gạch châu Âu. |
| **Đạo cụ & Phương tiện** | Xe đạp thồ chở bao gạo buộc cọc tre, pháo mặt đất kéo tay bằng dây thừng lên sườn dốc bùn, đèn dầu/bếp Hoàng Cầm ẩn khói, bi đông nước, ba lô cóc vải bạt, băng đạn vải. | Trực thăng Huey (thời 1968), xe tăng Abrams/Patton hiện đại, súng M16, máy bay phản lực hiện đại. |
| **Con người (xuất hiện ít, góc xa/bóng lưng)** | Bộ đội Việt Minh mặc áo trấn thủ chần bông hoặc quân phục vải kaki sờn màu xanh cỏ úa/nâu đất, **mũ nan đan bọc lưới cài lá cây ngụy trang**, dép cao su, dáng người mảnh gầy gánh gạo hoặc đẩy pháo trong sương khói. | Quân phục xanh sáng kiểu hiện đại, mũ sắt Mỹ trơn, quân phục Hồng quân TQ kiểu phim cổ trang, gương mặt phương Tây. |
| **Ánh sáng & Màu phim** | Tông phim nhựa 35mm cổ điển: đất đỏ trầm, xanh rêu sẫm, khói xám bạc, ánh sáng tự nhiên ngược sáng qua sương và khói pháo, hạt phim mịn (film grain). | Màu neon bão hòa cao, kiểu CGI game sáng bóng, màu HDR quá rực, da người láng mịn như nhựa. |

### 5.2. Công thức Xây dựng Dataset & Tune LoRA v0.1 trên A100 80GB

1. **Tập ảnh huấn luyện (50–70 ảnh chất lượng cao, đa góc nhìn — tập trung 80% bối cảnh & đạo cụ):**
   - 20 ảnh địa hình Tây Bắc, đồi đất đỏ, mây mù lòng chảo, rừng tre nứa.
   - 15 ảnh giao thông hào bùn đất, hầm kè gỗ, lán trại trong rừng.
   - 15 ảnh đạo cụ đặc trưng: xe đạp thồ, mũ nan bọc lưới cài lá, áo trấn thủ, bếp Hoàng Cầm, pháo kéo tay (ảnh tư liệu phục dựng màu chất lượng cao / ảnh bảo tàng / ảnh tĩnh chất lượng tốt đã xử lý phục chế độ nét).
   - 10–15 ảnh toàn cảnh/trung cảnh bóng lưng bộ đội hành quân trong sương núi (không cận mặt).
2. **Quy trình Train trên Vast.ai A100 80GB:**
   - **Image LoRA (`ai-toolkit`, 18–25 phút):** Train với trigger token riêng (VD: `vn_dbp1954_style`), rank 32, alpha 16, caption chi tiết bằng VLM (tự động loại bỏ các chi tiết không mong muốn khỏi caption để LoRA học đúng chất liệu đất, sương, quân phục, màu phim).
   - **Video LoRA (Tùy chọn ở v0.2 sau khi Image LoRA đã đẹp — `musubi-tuner` cho Wan 2.2):** Train trên 20–30 clip chuyển động chậm (sương trôi qua núi, khói bốc lên từ hào đất, mưa rơi trên tán rừng, lá ngụy trang rung trong gió, máy quay dolly chậm) để khóa chất chuyển động điện ảnh thay vì bị giật AI.

### 5.3. Kịch bản Test Mẫu 20 Giây (4 Cảnh × 5 Giây — Ưu tiên Cảnh)

*Chủ đề tập mẫu:* **"Đêm trước giờ nổ súng — Đồi A1 (1954)"** (`9:16` hoặc `16:9`)

- **Cảnh 1 `[00–05s]` — Toàn cảnh (Extreme Wide, Slow Drone/Pan):** Sương sớm dày đặc phủ xuống lòng chảo Mường Thanh và những dãy núi Tây Bắc trùng điệp, xa xa vài dải khói mảnh bốc lên từ đồi đất đỏ dưới ánh bình minh mờ xám. *(Lời dẫn: "Tháng Ba năm năm tư... lòng chảo Mường Thanh chìm trong sương lạnh.")*
- **Cảnh 2 `[05–10s]` — Trung cảnh (Medium Wide, Slow Tracking):** Một con đường hào đất đỏ ẩm ướt chạy ngoằn ngoèo xuyên qua triền đồi, thành hào kè tre nứa, vài bóng lưng bộ đội đội mũ nan cài lá ngụy trang bước lặng lẽ trong làn sương mờ hướng về phía trước. *(Lời dẫn: "Hàng trăm cây số hào đất đỏ âm thầm tiến sát chân đồi.")*
- **Cảnh 3 `[10–15s]` — Cận cảnh đạo cụ (Close-up Atmospheric, Static/Subtle Handheld):** Cận cảnh chiếc đèn dầu nhỏ cháy leo lắt trong căn hầm chữ A kè gỗ, ánh sáng ấm hắt lên chiếc mũ nan bọc lưới và đôi bàn tay gầy đang kiểm tra dây buộc chiếc xe đạp thồ lấm bùn đất. *(Lời dẫn: "Dưới ánh đèn dầu trong hầm đất, từng vòng xe thồ vẫn nối dài qua đêm rừng.")*
- **Cảnh 4 `[15–20s]` — Góc thấp hướng lên (Low-angle Wide, Slow Tilt Up):** Khung cảnh sườn đồi đất đỏ lúc chập tối, gió thổi mạnh qua bụi cỏ cháy và cành tre, phía chân trời ánh chớp pháo sáng lóe lên từ xa làm nổi bật bóng dáng ngọn đồi A1 sừng sững trong màn khói. *(Lời dẫn: "Và từ ngọn đồi đất đỏ ấy... lịch sử đã sang trang.")*

---

## 6. Cấu Trúc Mã Nguồn (Monorepo) & Lộ Trình Thực Thi Kỹ Thuật

### 6.1. Cấu trúc Dự án Đề xuất

```text
vn-film-studio/
├── apps/
│   ├── web/                          # Next.js 15 + React + TypeScript + Tailwind (100% Tiếng Việt)
│   │   ├── src/app/(studio)/         # 5 bước làm phim (Kịch bản, Keyframe, Video, Dựng phim, Batch)
│   │   ├── src/app/(lab)/            # Phòng Lab Tuning (Chỉ Admin: Theme, Style Pack, Ontology, LoRA Lab)
│   │   ├── src/components/editor/    # Timeline Video Editor + Safe Zone TikTok + Subtitle Align UI
│   │   └── src/components/dynamic/   # Dynamic Form Renderer đọc từ themes.brief_schema_json
│   └── api/                          # Python FastAPI Orchestrator + SQLAlchemy + Alembic
│       ├── modules/auth/             # Multi-tenant RBAC + Style Pack Entitlement Guard
│       ├── modules/vault/            # Style Pack Versioning + AES-256 Asset Crypto + Prompt Compiler
│       ├── modules/director/         # LLM Biên kịch & Phân cảnh 15-20s (Gemini/Claude/OpenAI adapter)
│       ├── modules/gpu_ssh/          # Vast.ai API Client + AsyncSSH Tunnel + RAM-disk Sync + Auto-Stop
│       ├── modules/pipeline/         # Phase-Batched Job Queue + Checkpointing + ComfyUI WS Client
│       └── modules/postprod/         # FFmpeg Auto-Assembler + LUT + Forced Align Subtitles + -14 LUFS
├── workers/
│   └── vast-a100-comfy/              # Dockerfile + onstart.sh + RAM-disk setup + ComfyUI Workflows chuẩn
│       ├── Dockerfile                # Image dựng sẵn ComfyUI + Wan 2.2 + Qwen/Flux + VieNeu-TTS + MMAudio
│       ├── scripts/bootstrap.sh      # Kéo Base Models siêu tốc từ R2 vào /data/models
│       ├── scripts/train_lora.py     # Wrapper chạy ai-toolkit / musubi-tuner & đẩy log tiến độ về API
│       └── workflows/                # ComfyUI API JSON templates (Image Keyframe, Wan 2.2 I2V, MMAudio)
├── packages/
│   └── shared-schemas/               # JSON Schemas dùng chung giữa Backend & Frontend (Timeline, Brief, Pack)
└── seeds/
    └── pilot_dien_bien_phu_1954/     # Dữ liệu mẫu kiểm chứng Pilot #1 (Theme JSON, Ontology, Kịch bản test)
```

### 6.2. Lộ trình Triển khai Theo Sprint (Thiết kế kỹ → Kiểm chứng hình ảnh → Xây hệ thống)

| Sprint | Thời lượng | Trọng tâm | Sản phẩm bàn giao cụ thể |
| :--- | :---: | :--- | :--- |
| **Sprint 0: Kiểm chứng Hình ảnh & Vast.ai A100** | Tuần 1 | **Chứng minh chất Việt Nam trên A100 80GB trước khi code UI** | - Dựng `Dockerfile` & `bootstrap.sh` cho Vast.ai A100 80GB + ComfyUI + Wan 2.2 + Qwen-Image v1 + VieNeu-TTS + MMAudio.<br>- Gom 50–70 ảnh tư liệu **Điện Biên Phủ 1954**, train **Image LoRA v0.1** (~20 phút trên A100).<br>- Chạy thử kịch bản mẫu 20s ("Đồi A1 1954") → **Xuất ra 1–2 video mẫu đạt chuẩn chất Việt Nam** & chốt chính thức bộ Workflow JSON + Base Model sạch thương mại. |
| **Sprint 1: Khung Lõi DB, Vault & SSH Engine** | Tuần 2–3 | Xây Backend nền tảng + Kết nối Vast.ai SSH hoàn chỉnh | - Khởi tạo Monorepo + PostgreSQL Schema đầy đủ 12 bảng + Seed Theme/Style Pack mẫu.<br>- Xây **Vast.ai API + AsyncSSH Tunnel + RAM-disk LoRA Vault + Auto-Idle Stop**.<br>- Xây **Prompt Compiler** (đọc Ontology từ DB) & **ComfyUI Headless Runner** chạy end-to-end qua CLI/API. |
| **Sprint 2: Studio Tiếng Việt (Bước 1 → 3)** | Tuần 4–5 | Giao diện thuần Việt cho quy trình Duyệt 2 Cổng | - Dựng **Dynamic Form Renderer** (tự sinh giao diện nhập theo `themes.brief_schema_json`).<br>- Màn hình Biên kịch AI + Trợ lý Đạo diễn cột phải.<br>- Màn hình **Cổng Duyệt 1 (Keyframe)** & **Cổng Duyệt 2 (Video AI)** + Bảng theo dõi GPU & chi phí thực tế. |
| **Sprint 3: Phòng Dựng Phim & Auto-Assembly** | Tuần 6–7 | Module Edit Video tích hợp hoàn chỉnh | - Xây **FFmpeg Auto-Assembler** (LUT + Grain + VieNeu-TTS + MMAudio + Auto-Ducking -14 LUFS + Forced Alignment phụ đề tiếng Việt).<br>- Dựng **Timeline Editor** trên Web (5 track: Video, Nền/Overlay, Phụ đề + Safe Zone 9:16, Voiceover, SFX/BGM) + xuất MP4 1080p/4K & `.srt`. |
| **Sprint 4: Phòng Lab Tuning & LoRA 1-Click** | Tuần 8–9 | Hoàn thiện vòng lặp Tinh chỉnh → Đóng gói Style Pack | - Màn hình chấm điểm `Đạt/Lỗi`, gom Dataset tự động, gắn caption và bấm **Train LoRA từ xa trên Vast.ai A100**.<br>- Quản lý phiên bản Style Pack (`v0.1` → `v1.0-Golden`), đóng gói & khóa IP.<br>- Tinh chỉnh gói `vn-dien-bien-phu-1954` lên bản **v1.0 Golden**. |
| **Sprint 5: Sản xuất Hàng loạt & Mở rộng Chủ đề** | Tuần 10–11 | Batch Factory + Sẵn sàng mở rộng đa chủ đề & thương mại | - Chế độ **Batch Mode** (chạy lô 10–20 tập nối tiếp, Phase-Batching GPU, chạy đêm tự tắt máy).<br>- Tạo thêm **Theme & Style Pack #2** (VD: *Đời sống hằng ngày VN* hoặc *Học đường VN*) để chứng minh kiến trúc General hoạt động không cần sửa code.<br>- Hoàn thiện màn hình Phân quyền Khách hàng (`USE_ONLY`) để sẵn sàng mở bán gói Style Pack khi cần. |

---

## 7. Checklist Rà Soát Cuối Trước Khi Bắt Đầu Triển Khai

1. **Chốt Base Image Model cho Sprint 0:** Kiểm thử song song **Qwen-Image (v1 Apache 2.0)** vs **FLUX.1 [dev]** (nếu chấp nhận phương án mua license BFL khi thương mại hóa sau này) ngay ngày đầu Sprint 0 trên cùng 10 prompt Điện Biên Phủ để chọn ra model có chất phim & khả năng học LoRA tốt nhất.
2. **Chốt Object Storage (Cloudflare R2):** Tạo 1 bucket Private (lưu LoRA mã hóa, Dataset, Output video) và 1 bucket Model Mirror (chứa Base Model ~60GB giúp khởi tạo máy Vast.ai A100 mới trong 2–4 phút với phí tải ra **\$0**).
3. **Chốt Nguồn LLM cho Trợ lý Đạo diễn & Prompt Compiler:** Chọn 1 nhà cung cấp chính (VD: Gemini 2.5 Pro/Flash hoặc Claude) — chi phí LLM cho mỗi tập 15–20s cực rẻ (< **\$0.005/tập**).
4. **Chốt Định dạng Đầu ra mặc định khi làm Pilot Điện Biên Phủ:** Làm thử song song cả `9:16` (TikTok/Reels) và `16:9` (YouTube) hay tập trung `9:16` trước để tối ưu khung hình cho tập 15–20s?
