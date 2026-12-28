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
    dag_graph_json          JSONB NOT NULL DEFAULT '{"nodes":[],"edges":[]}',
    dag_node_outputs_json   JSONB NOT NULL DEFAULT '{}',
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
    source_node_id              VARCHAR(64),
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
    progress_pct            INT NOT NULL DEFAULT 0,
    status                  VARCHAR(20) NOT NULL DEFAULT 'QUEUED',
    retry_count             INT NOT NULL DEFAULT 0,
    error_log               TEXT,
    started_at              TIMESTAMPTZ,
    finished_at             TIMESTAMPTZ,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 9. EDIT PROJECTS (Kiểu LosslessCut: Segments + Streams + Keyframe Metadata) & EXPORTS
CREATE TABLE edit_projects (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    episode_id              UUID UNIQUE NOT NULL REFERENCES episodes(id) ON DELETE CASCADE,
    segments_json           JSONB NOT NULL DEFAULT '[]',
    streams_json            JSONB NOT NULL DEFAULT '[]',
    keyframes_index_json    JSONB NOT NULL DEFAULT '[]',
    waveform_peaks_json     JSONB NOT NULL DEFAULT '[]',
    visual_filters_json     JSONB NOT NULL DEFAULT '{}',
    subtitle_style_json     JSONB NOT NULL DEFAULT '{}',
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
