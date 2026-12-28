"""0002_wave1_cost_ledger_and_lora_status — Thêm lifecycle_status cho style_pack_assets và bảng cost_ledger.

Revision ID: 0002_wave1_cost_ledger_and_lora_status
Revises: 0001_initial_schema
Create Date: 2026-12-28
"""

from __future__ import annotations

from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy import text

from apps.api.db.models import CostLedgerEntry

revision = "0002_wave1_cost_lora"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None

SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "0002_wave1_cost_ledger_and_lora_status.sql"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        statements = [
            "ALTER TABLE style_pack_assets "
            "ADD COLUMN IF NOT EXISTS lifecycle_status VARCHAR(20) NOT NULL DEFAULT 'planned'",
            """DO $$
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
$$""",
            """CREATE TABLE IF NOT EXISTS cost_ledger (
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
)""",
            "CREATE INDEX IF NOT EXISTS idx_cost_ledger_episode_cat ON cost_ledger(episode_id, cost_category)",
            "CREATE INDEX IF NOT EXISTS idx_cost_ledger_created ON cost_ledger(created_at)",
        ]
        for stmt in statements:
            bind.execute(text(stmt))
    else:
        inspector = sa.inspect(bind)
        asset_cols = {c["name"] for c in inspector.get_columns("style_pack_assets")}
        if "lifecycle_status" not in asset_cols:
            op.add_column(
                "style_pack_assets",
                sa.Column(
                    "lifecycle_status",
                    sa.String(length=20),
                    nullable=False,
                    server_default="planned",
                ),
            )
        if not inspector.has_table("cost_ledger"):
            CostLedgerEntry.__table__.create(bind=bind, checkfirst=True)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(text("DROP TABLE IF EXISTS cost_ledger CASCADE"))
        bind.execute(
            text(
                "ALTER TABLE IF EXISTS style_pack_assets "
                "DROP CONSTRAINT IF EXISTS ck_style_pack_assets_lifecycle_status"
            )
        )
        bind.execute(
            text(
                "ALTER TABLE IF EXISTS style_pack_assets "
                "DROP COLUMN IF EXISTS lifecycle_status"
            )
        )
    else:
        inspector = sa.inspect(bind)
        if inspector.has_table("cost_ledger"):
            CostLedgerEntry.__table__.drop(bind=bind, checkfirst=True)
        asset_cols = {c["name"] for c in inspector.get_columns("style_pack_assets")}
        if "lifecycle_status" in asset_cols:
            with op.batch_alter_table("style_pack_assets") as batch_op:
                batch_op.drop_column("lifecycle_status")
