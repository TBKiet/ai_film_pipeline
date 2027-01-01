# 04. Đặc Tả Cơ Sở Dữ Liệu (PostgreSQL V1) & REST / WebSocket API

Hệ thống cơ sở dữ liệu V1 hiện gồm **16 bảng ORM chuẩn hóa** (khởi tạo từ **10 nhóm bảng lõi** ở `0001_initial_schema`, mở rộng thêm `cost_ledger` & `style_pack_assets.lifecycle_status` ở `0002_wave1_cost_lora`, cùng các cột reliability cho `render_jobs` ở `0003_wave3_job_reliability` — xem `apps/api/db/models.py` và [docs/ARCHITECTURE.md](ARCHITECTURE.md)), thiết kế **100% Data-Driven (0% Hardcode chủ đề)**, hỗ trợ lưu trữ trực tiếp **DAG Node Graph + Output Cache**, **Style Pack Versioning** và **Dự án cắt dựng kiểu LosslessCut**.

---

## 1. Sơ đồ Quan hệ Thực thể (ER Diagram)

```mermaid
erDiagram
    THEMES ||--o{ STYLE_PACKS : categorizes
    STYLE_PACKS ||--o{ STYLE_PACK_VERSIONS : versions
    STYLE_PACK_VERSIONS ||--o{ STYLE_PACK_ASSETS : contains
    STYLE_PACK_VERSIONS ||--o{ PROMPT_ONTOLOGIES : defines
    STYLE_PACK_VERSIONS ||--o{ LORA_TRAINING_JOBS : produced_by

    THEMES ||--o{ SERIES : scopes
    SERIES ||--o{ EPISODES : contains
    STYLE_PACK_VERSIONS ||--o{ EPISODES : styles
    EPISODES ||--o{ SHOTS : breaks_into
    SHOTS ||--o{ SHOT_RENDERS : generates
    SHOT_RENDERS ||--o{ TUNING_EVALUATIONS : rated_by

    EPISODES ||--o| EDIT_PROJECTS : edited_in
    EDIT_PROJECTS ||--o{ EXPORTS : outputs

    GPU_INSTANCES ||--o{ RENDER_JOBS : executes
    GPU_INSTANCES ||--o{ LORA_TRAINING_JOBS : trains_on
```

---

## 2. PostgreSQL DDL Migration V1 (`0001_initial_schema.sql`)

```sql
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. THEMES: Chủ đề động (Form nhập liệu tự sinh từ brief_schema_json, 0% hardcode)
CREATE TABLE themes (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    slug                    VARCHAR(100) UNIQUE NOT NULL,
    name_vi                 VARCHAR(200) NOT NULL,
    description_vi          TEXT,
    cover_r2_key            TEXT,
    brief_schema_json       JSONB NOT NULL DEFAULT '{"fields":[]}',
    default_guardrails_json JSONB NOT NULL DEFAULT '[]',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. STYLE PACKS & VERSIONS: Kho dữ liệu đã tune (sẵn sàng sản xuất hàng loạt)
CREATE TABLE style_packs (
    id                       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    theme_id                 UUID NOT NULL REFERENCES themes(id) ON DELETE RESTRICT,
    slug                     VARCHAR(120) UNIQUE NOT NULL,
    name_vi                  VARCHAR(200) NOT NULL,
    description_vi           TEXT,
    cover_r2_key             TEXT,
    active_golden_version_id UUID,
    is_locked_ip             BOOLEAN NOT NULL DEFAULT TRUE,
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE style_pack_versions (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    style_pack_id           UUID NOT NULL REFERENCES style_packs(id) ON DELETE CASCADE,
    version_tag             VARCHAR(50) NOT NULL,
    status                  VARCHAR(20) NOT NULL DEFAULT 'TUNING'
                            CHECK (status IN ('TUNING', 'GOLDEN', 'ARCHIVED')),
    visual_config_json      JSONB NOT NULL DEFAULT '{}',
    post_preset_json        JSONB NOT NULL DEFAULT '{}',
    director_system_prompt  TEXT,
    avg_quality_score       NUMERIC(3,2),
    changelog_vi            TEXT,
    promoted_at             TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (style_pack_id, version_tag)
);

ALTER TABLE style_packs
    ADD CONSTRAINT fk_style_packs_golden
    FOREIGN KEY (active_golden_version_id) REFERENCES style_pack_versions(id) ON DELETE SET NULL;

-- 3. STYLE PACK ASSETS: LoRA (AES-256), Ảnh Ref, Workflow JSON, LUT, Voice, BGM/SFX
CREATE TABLE style_pack_assets (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    style_pack_version_id   UUID NOT NULL REFERENCES style_pack_versions(id) ON DELETE CASCADE,
    asset_type              VARCHAR(40) NOT NULL CHECK (asset_type IN (
                                'IMAGE_LORA', 'VIDEO_LORA',
                                'REF_SCENE', 'REF_PROP', 'REF_COSTUME', 'REF_LIGHTING',
                                'WORKFLOW_IMAGE_JSON', 'WORKFLOW_VIDEO_JSON',
                                'COLOR_LUT', 'VOICE_SAMPLE', 'BGM_TRACK', 'SFX_AMBIENCE', 'OVERLAY_ASSET'
                            )),
    name_vi                 VARCHAR(200) NOT NULL,
    tags_json               JSONB NOT NULL DEFAULT '[]',
    r2_bucket               VARCHAR(80) NOT NULL DEFAULT 'vnfilm-studio-vault',
    r2_key                  TEXT NOT NULL,
    sha256_hash             VARCHAR(64),
    file_size_bytes         BIGINT,
    metadata_json           JSONB NOT NULL DEFAULT '{}',
    is_secret_ip            BOOLEAN NOT NULL DEFAULT FALSE,
    lifecycle_status        VARCHAR(20) NOT NULL DEFAULT 'planned'
                            CHECK (lifecycle_status IN ('planned', 'training', 'trained', 'validated')),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_pack_assets_ver_type ON style_pack_assets(style_pack_version_id, asset_type);

-- 4. PROMPT ONTOLOGIES: Từ điển văn hóa VN -> Visual EN + Negative Guardrails
CREATE TABLE prompt_ontologies (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    style_pack_version_id   UUID NOT NULL REFERENCES style_pack_versions(id) ON DELETE CASCADE,
    category                VARCHAR(40) NOT NULL CHECK (category IN (
                                'LANDSCAPE', 'ARCHITECTURE', 'PROP', 'COSTUME',
                                'WEATHER', 'CAMERA', 'LIGHTING', 'NEGATIVE_GUARDRAIL'
                            )),
    vi_keyword              VARCHAR(200) NOT NULL,
    en_visual_expansion     TEXT NOT NULL,
    negative_terms          TEXT,
    priority                INT NOT NULL DEFAULT 10,
    is_active               BOOLEAN NOT NULL DEFAULT TRUE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 5. SERIES & EPISODES (bao gồm lưu DAG Node Graph + Node Output Cache)
CREATE TABLE series (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    theme_id                UUID NOT NULL REFERENCES themes(id) ON DELETE RESTRICT,
    default_pack_version_id UUID REFERENCES style_pack_versions(id) ON DELETE SET NULL,
    title_vi                VARCHAR(250) NOT NULL,
    synopsis_vi             TEXT,
    aspect_ratio            VARCHAR(10) NOT NULL DEFAULT '9:16' CHECK (aspect_ratio IN ('9:16', '16:9', '1:1')),
    target_duration_sec     INT NOT NULL DEFAULT 20 CHECK (target_duration_sec BETWEEN 10 AND 60),
    continuity_config_json  JSONB NOT NULL DEFAULT '{}',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE episodes (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    series_id               UUID NOT NULL REFERENCES series(id) ON DELETE CASCADE,
    episode_number          INT NOT NULL DEFAULT 1,
    title_vi                VARCHAR(250) NOT NULL,
    style_pack_version_id   UUID NOT NULL REFERENCES style_pack_versions(id) ON DELETE RESTRICT,
    raw_script_vi           TEXT NOT NULL DEFAULT '',
    narration_script_vi     TEXT NOT NULL DEFAULT '',
    dynamic_brief_values    JSONB NOT NULL DEFAULT '{}',
    dag_graph_json          JSONB NOT NULL DEFAULT '{"nodes":[],"edges":[]}',  -- Đồ thị kéo thả ComfyUI tinh gọn
    dag_node_outputs_json   JSONB NOT NULL DEFAULT '{}',                        -- Cache Output & input_hash của từng node
    status                  VARCHAR(30) NOT NULL DEFAULT 'DRAFT' CHECK (status IN (
                                'DRAFT', 'STORYBOARDING', 'GATE1_KEYFRAME',
                                'VIDEO_GEN', 'GATE2_VIDEO', 'EDITING', 'EXPORTED'
                            )),
    total_gpu_cost_usd      NUMERIC(10,4) NOT NULL DEFAULT 0,
    total_llm_cost_usd      NUMERIC(10,4) NOT NULL DEFAULT 0,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (series_id, episode_number)
);

-- 6. SHOTS & SHOT RENDERS (Cổng Duyệt 1 & 2, lịch sử các bản v1/v2/v3)
CREATE TABLE shots (
    id                          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    episode_id                  UUID NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
    source_node_id              VARCHAR(64),                                    -- Node trên DAG đã sinh cảnh này
    shot_index                  INT NOT NULL,
    duration_sec                NUMERIC(4,1) NOT NULL DEFAULT 5.0,
    shot_type                   VARCHAR(40) NOT NULL DEFAULT 'WIDE',
    camera_motion               VARCHAR(80) NOT NULL DEFAULT 'SLOW_PAN',
    scene_desc_vi               TEXT NOT NULL DEFAULT '',
    narration_line_vi           TEXT NOT NULL DEFAULT '',
    sfx_cue_vi                  TEXT NOT NULL DEFAULT '',
    compiled_image_prompt       TEXT,
    compiled_video_prompt       TEXT,
    compiled_negative_prompt    TEXT,
    is_keyframe_approved        BOOLEAN NOT NULL DEFAULT FALSE,
    is_video_approved           BOOLEAN NOT NULL DEFAULT FALSE,
    selected_keyframe_render_id UUID,
    selected_video_render_id    UUID,
    created_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at                  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE shot_renders (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shot_id                 UUID NOT NULL REFERENCES shots(id) ON DELETE CASCADE,
    render_stage            VARCHAR(20) NOT NULL CHECK (render_stage IN (
                                'KEYFRAME', 'VIDEO_DRAFT', 'VIDEO_FINAL', 'AUDIO_SFX', 'AUDIO_VO', 'SNAPSHOT_REF'
                            )),
    version_no              INT NOT NULL DEFAULT 1,
    r2_key                  TEXT,
    seed                    BIGINT,
    params_snapshot_json    JSONB NOT NULL DEFAULT '{}',
    ai_vision_qa_json       JSONB,
    status                  VARCHAR(20) NOT NULL DEFAULT 'QUEUED'
                            CHECK (status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED')),
    duration_ms             INT,
    gpu_cost_usd            NUMERIC(10,5) DEFAULT 0,
    error_message           TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE shots
    ADD CONSTRAINT fk_shots_kf FOREIGN KEY (selected_keyframe_render_id) REFERENCES shot_renders(id) ON DELETE SET NULL,
    ADD CONSTRAINT fk_shots_vid FOREIGN KEY (selected_video_render_id) REFERENCES shot_renders(id) ON DELETE SET NULL;

-- 7. TUNING EVALUATIONS & LORA TRAINING JOBS
CREATE TABLE tuning_evaluations (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    shot_render_id          UUID NOT NULL REFERENCES shot_renders(id) ON DELETE CASCADE,
    rating_score            INT NOT NULL CHECK (rating_score BETWEEN 1 AND 5),
    is_dataset_candidate    BOOLEAN NOT NULL DEFAULT FALSE,
    failure_tags_json       JSONB NOT NULL DEFAULT '[]',
    notes_vi                TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 8. GPU INSTANCES (Vast.ai A100 SSH), LORA JOBS & RENDER JOBS
CREATE TABLE gpu_instances (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    provider                VARCHAR(20) NOT NULL DEFAULT 'VAST_AI' CHECK (provider IN ('VAST_AI', 'MANUAL_SSH')),
    external_instance_id    VARCHAR(100),
    gpu_model               VARCHAR(80) NOT NULL DEFAULT 'A100_SXM4_80GB',
    vram_gb                 INT NOT NULL DEFAULT 80,
    disk_gb                 INT NOT NULL DEFAULT 250,
    ssh_host                VARCHAR(120),
    ssh_port                INT,
    ssh_user                VARCHAR(50) NOT NULL DEFAULT 'root',
    local_tunnel_port       INT,
    hourly_price_usd        NUMERIC(8,4) NOT NULL DEFAULT 0.76,
    status                  VARCHAR(25) NOT NULL DEFAULT 'STOPPED' CHECK (status IN (
                                'PROVISIONING', 'BOOTSTRAPPING', 'READY', 'BUSY', 'STOPPING', 'STOPPED', 'DESTROYED', 'ERROR'
                            )),
    ram_disk_loaded_packs   JSONB NOT NULL DEFAULT '[]',
    idle_timeout_min        INT NOT NULL DEFAULT 15,
    daily_budget_cap_usd    NUMERIC(8,2) NOT NULL DEFAULT 20.00,
    accumulated_cost_usd    NUMERIC(10,4) NOT NULL DEFAULT 0,
    last_active_at          TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE lora_training_jobs (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_pack_version_id  UUID NOT NULL REFERENCES style_pack_versions(id) ON DELETE RESTRICT,
    target_pack_version_id  UUID REFERENCES style_pack_versions(id) ON DELETE SET NULL,
    target_type             VARCHAR(20) NOT NULL CHECK (target_type IN ('IMAGE_LORA', 'VIDEO_LORA')),
    trainer_engine          VARCHAR(30) NOT NULL DEFAULT 'ai-toolkit',
    dataset_manifest_json   JSONB NOT NULL,
    hyperparams_json        JSONB NOT NULL,
    gpu_instance_id         UUID REFERENCES gpu_instances(id) ON DELETE SET NULL,
    status                  VARCHAR(20) NOT NULL DEFAULT 'QUEUED',
    progress_pct            INT NOT NULL DEFAULT 0,
    loss_history_json       JSONB NOT NULL DEFAULT '[]',
    output_asset_id         UUID REFERENCES style_pack_assets(id) ON DELETE SET NULL,
    cost_usd                NUMERIC(8,4) DEFAULT 0,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at             TIMESTAMPTZ
);

CREATE TABLE render_jobs (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    job_type                VARCHAR(30) NOT NULL,
    episode_id              UUID REFERENCES episodes(id) ON DELETE CASCADE,
    node_id                 VARCHAR(64),
    shot_render_id          UUID REFERENCES shot_renders(id) ON DELETE CASCADE,
    gpu_instance_id         UUID REFERENCES gpu_instances(id) ON DELETE SET NULL,
    phase_group             VARCHAR(20) NOT NULL DEFAULT 'P1_IMAGE',
    comfy_prompt_id         VARCHAR(100),
    idempotency_key         VARCHAR(128),
    worker_id               VARCHAR(80),
    lease_expires_at        TIMESTAMPTZ,
    heartbeat_at            TIMESTAMPTZ,
    progress_pct            INT NOT NULL DEFAULT 0,
    status                  VARCHAR(20) NOT NULL DEFAULT 'QUEUED',
    retry_count             INT NOT NULL DEFAULT 0,
    max_retries             INT NOT NULL DEFAULT 3,
    error_category          VARCHAR(30),
    dead_letter_reason      TEXT,
    error_log               TEXT,
    started_at              TIMESTAMPTZ,
    finished_at             TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 9. EDIT PROJECTS (Kiểu LosslessCut: Segments + Streams + Keyframe Metadata) & EXPORTS
CREATE TABLE edit_projects (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    episode_id              UUID UNIQUE NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
    segments_json           JSONB NOT NULL DEFAULT '[]',   -- [{id, label, source_r2_key, start, end, keep, order, subtitle}]
    streams_json            JSONB NOT NULL DEFAULT '[]',   -- [{id, type, codec, r2_key, enabled, gain_db, ducking}]
    keyframes_index_json    JSONB NOT NULL DEFAULT '[]',   -- Mốc I-frames từ ffprobe để snap cắt Lossless
    waveform_peaks_json     JSONB NOT NULL DEFAULT '[]',   -- Mảng biên độ sóng âm để vẽ timeline
    visual_filters_json     JSONB NOT NULL DEFAULT '{}',   -- LUT ID, grain %, blur background 9:16 <-> 16:9, title card
    subtitle_style_json     JSONB NOT NULL DEFAULT '{}',   -- Font VN, màu, vị trí Safe Zone TikTok
    cut_mode                VARCHAR(20) NOT NULL DEFAULT 'SMART_CUT' CHECK (cut_mode IN ('LOSSLESS_KEYFRAME', 'SMART_CUT', 'MASTER_FILTER')),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE exports (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    episode_id              UUID NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
    export_mode             VARCHAR(20) NOT NULL CHECK (export_mode IN ('LOSSLESS', 'SMART_CUT', 'MASTER_RENDER')),
    aspect_ratio            VARCHAR(10) NOT NULL,
    resolution              VARCHAR(15) NOT NULL DEFAULT '1080p',
    ffmpeg_command_used     TEXT NOT NULL,
    output_video_r2_key     TEXT NOT NULL,
    subtitle_srt_r2_key     TEXT,
    measured_lufs           NUMERIC(5,2),
    duration_sec            NUMERIC(6,2),
    render_time_ms          INT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 10. COST LEDGER (Migration 0002 — Sổ chi phí thực: marginal vs overhead vs provider-billed)
CREATE TABLE cost_ledger (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    episode_id      UUID REFERENCES episodes(id) ON DELETE SET NULL,
    shot_id         UUID REFERENCES shots(id) ON DELETE SET NULL,
    render_job_id   UUID REFERENCES render_jobs(id) ON DELETE SET NULL,
    gpu_instance_id UUID REFERENCES gpu_instances(id) ON DELETE SET NULL,
    node_id         VARCHAR(64),
    cost_category   VARCHAR(30) NOT NULL CHECK (cost_category IN (
                        'GPU_ACTIVE', 'GPU_IDLE', 'GPU_STARTUP',
                        'GPU_RETRY', 'LLM_API', 'STORAGE_R2', 'POST_CPU'
                    )),
    provider        VARCHAR(40) NOT NULL DEFAULT 'VAST_AI',
    duration_sec    NUMERIC(10,2) NOT NULL DEFAULT 0.00,
    amount_usd      NUMERIC(10,5) NOT NULL DEFAULT 0.00000,
    is_retry        BOOLEAN NOT NULL DEFAULT FALSE,
    metadata_json   JSONB NOT NULL DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_cost_ledger_episode_cat ON cost_ledger(episode_id, cost_category);
CREATE INDEX idx_cost_ledger_created ON cost_ledger(created_at);
```

---

## 3. REST API & WebSocket Contracts (`/api/v1`)

### 3.1. Themes, Style Packs & Tuning Lab
- `GET/POST /themes` — Quản lý Chủ đề & `brief_schema_json`.
- `GET/POST /style-packs` · `POST /style-packs/{id}/versions` — Quản lý Gói Phong Cách & phiên bản.
- `POST /style-packs/{id}/versions/{ver_id}/assets` — Upload LoRA (tự mã hóa AES-256 nếu `is_secret_ip=true`), Ảnh Ref, LUT, Voice, BGM lên Cloudflare R2.
- `GET/POST/PATCH /versions/{ver_id}/ontologies` — Quản lý Từ điển Văn hóa VN → EN + luật cấm.
- `POST /tuning/evaluations` — Chấm điểm ảnh/video & chọn đưa vào Dataset LoRA.
- `POST /tuning/lora-jobs` — Gọi Gemini Auto-Caption → đẩy job train `ai-toolkit` / `musubi-tuner` lên Vast.ai A100.
- `POST /style-packs/{id}/versions/{ver_id}/promote` — Chốt **Golden Pack**.
- `PATCH /style-packs/{id}/versions/{ver_id}/assets/{asset_id}/lifecycle` — Cập nhật vòng đời LoRA (`planned` / `training` / `trained` / `validated`), chặn đánh dấu `validated` cho checkpoint mô phỏng.
- `GET /costs/summary` · `POST /costs/entries` — Báo cáo và ghi nhận **Sổ chi phí thực (`cost_ledger`)** tách rõ `marginal_cost_usd`, `overhead_cost_usd` (`GPU_IDLE`/`GPU_STARTUP`/`GPU_RETRY`/`STORAGE_R2`), `provider_billed_total_usd` và `cost_per_successful_episode_usd`.

### 3.2. DAG Node Graph & Studio Execution
- `PUT /episodes/{id}/graph` — Lưu toàn bộ `dag_graph_json` (tọa độ node, cấu hình node, dây nối) & tự động đánh dấu `STALE` cho nhánh con bị ảnh hưởng.
- `POST /episodes/{id}/graph/nodes/{node_id}/run` — **Chạy riêng 1 Node** (tự động kiểm tra cổng bắt buộc, chạy đệ quy các node cha chưa có output/stale, lưu Output vào R2 + cache `input_hash`).
- `POST /episodes/{id}/graph/run-all` — Chạy toàn bộ đồ thị theo thứ tự tô-pô có gom pha GPU & bỏ qua các node trùng cache.
- `POST /episodes/{id}/director/chat` — Chat với Trợ lý Đạo diễn AI (Gemini) để tự chỉnh cấu hình hoặc gắn thêm node/dây vào đồ thị.
- `PATCH /shots/{shot_id}/approve-keyframe` · `PATCH /shots/{shot_id}/approve-video` — Cổng Duyệt 1 & 2.
- `POST /episodes/{id}/qa/run` — Chạy **Structured AI QA 6 trục** (`VISUAL`, `CULTURAL`, `TEMPORAL`, `MOTION`, `AUDIO`, `TECHNICAL`), trả `overall_score`, `pass_recommended`, `issues[]` kèm `severity`, `confidence`, `suggested_action` và lưu vào `ShotRender.ai_vision_qa_json`.

### 3.3. Vast.ai A100 SSH Orchestrator
- `GET /gpu/vast/offers` — Tìm danh sách máy A100 80GB lọc theo reliability ≥ 97%, băng thông rẻ, NVMe ≥ 250GB.
- `POST /gpu/instances/provision` — Khởi tạo máy từ Docker Template + chạy `bootstrap.sh` kéo Base Model từ R2.
- `POST /gpu/instances/{id}/start` · `/stop` · `/destroy` — Bật / Tạm dừng (xóa RAM-disk LoRA, `$0` GPU) / Hủy máy.
- `WS /ws/episodes/{episode_id}?last_seq=<n>` — Stream thời gian thực kèm số thứ tự `seq` tăng dần và **replay các sự kiện bị lỡ** khi reconnect (`replayed: true`).
- `GET /jobs` · `POST /jobs/recover` · `POST /jobs/{id}/requeue` — Theo dõi hàng đợi bền bỉ (`QUEUED` / `RUNNING` / `SUCCEEDED` / `FAILED` / `DEAD_LETTER`), khôi phục job treo sau crash (quá hạn lease), và đưa lại hàng đợi thủ công.
- `GET /gpu/vram` · `POST /gpu/vram/free` — Telemetry VRAM trực tiếp từ ComfyUI `/system_stats` và giải phóng model/cache chủ động qua `GPUMemoryManager`.

### 3.4. Phòng Cắt Dựng Kiểu LosslessCut & Xuất Bản
- `POST /episodes/{id}/editor/init` — Khởi tạo `edit_projects` từ Output Video/Audio mới nhất của Node Graph (chạy `ffprobe` lấy chỉ mục I-frames + trích xuất Waveform + tự cắt dự phòng 0.3s đuôi AI).
- `PUT /episodes/{id}/editor` — Lưu danh sách `segments_json`, `streams_json`, `visual_filters_json`, `subtitle_style_json`.
- `POST /episodes/{id}/editor/snapshot` — **Chụp chính xác 1 Frame PNG độ phân giải gốc** tại mốc `timestamp_sec` → tùy chọn lưu thẳng thành `REF_SCENE` vào **Style Pack** hoặc Dataset LoRA!
- `POST /episodes/{id}/editor/preview-command` — Trả về chính xác câu lệnh `ffmpeg` sẽ chạy (cho người dùng xem minh bạch như LosslessCut).
- `POST /episodes/{id}/editor/export` — Thực thi FFmpeg theo chế độ `LOSSLESS` (`-c copy`, ~1s), `SMART_CUT`, hoặc `MASTER_RENDER` (LUT + Hạt phim + Burn-in Phụ đề VN + `-14 LUFS`), đẩy MP4 + `.srt` lên Cloudflare R2.
