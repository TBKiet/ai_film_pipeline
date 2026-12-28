-- 0002_wave1_cost_ledger_and_lora_status.sql
-- Bổ sung trạng thái vòng đời LoRA trên style_pack_assets và sổ chi phí thực cost_ledger.

ALTER TABLE style_pack_assets
    ADD COLUMN IF NOT EXISTS lifecycle_status VARCHAR(20) NOT NULL DEFAULT 'planned';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1
        FROM pg_constraint
        WHERE conname = 'ck_style_pack_assets_lifecycle_status'
    ) THEN
        ALTER TABLE style_pack_assets
            ADD CONSTRAINT ck_style_pack_assets_lifecycle_status
            CHECK (lifecycle_status IN ('planned', 'training', 'trained', 'validated'));
    END IF;
END
$$;

CREATE TABLE IF NOT EXISTS cost_ledger (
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

CREATE INDEX IF NOT EXISTS idx_cost_ledger_episode_cat
    ON cost_ledger(episode_id, cost_category);

CREATE INDEX IF NOT EXISTS idx_cost_ledger_created
    ON cost_ledger(created_at);
