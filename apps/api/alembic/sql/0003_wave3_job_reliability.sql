-- 0003_wave3_job_reliability.sql
-- Bổ sung idempotency key, lease/heartbeat, max_retries, error_category và dead_letter_reason cho render_jobs.

ALTER TABLE render_jobs
    ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(128),
    ADD COLUMN IF NOT EXISTS worker_id VARCHAR(80),
    ADD COLUMN IF NOT EXISTS lease_expires_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS heartbeat_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS max_retries INT NOT NULL DEFAULT 3,
    ADD COLUMN IF NOT EXISTS error_category VARCHAR(30),
    ADD COLUMN IF NOT EXISTS dead_letter_reason TEXT;

CREATE INDEX IF NOT EXISTS idx_render_jobs_idempotency
    ON render_jobs(idempotency_key);
