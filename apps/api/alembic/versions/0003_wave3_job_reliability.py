"""0003_wave3_job_reliability — Bổ sung lease, heartbeat, idempotency & dead-letter cho render_jobs.

Revision ID: 0003_wave3_job_reliability
Revises: 0002_wave1_cost_ledger_and_lora_status
Create Date: 2026-12-28
"""

from __future__ import annotations

from pathlib import Path

import sqlalchemy as sa
from alembic import op
from sqlalchemy import text

revision = "0003_wave3_job_reliability"
down_revision = "0002_wave1_cost_lora"
branch_labels = None
depends_on = None

SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "0003_wave3_job_reliability.sql"


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        statements = [
            "ALTER TABLE render_jobs "
            "ADD COLUMN IF NOT EXISTS idempotency_key VARCHAR(128), "
            "ADD COLUMN IF NOT EXISTS worker_id VARCHAR(80), "
            "ADD COLUMN IF NOT EXISTS lease_expires_at TIMESTAMPTZ, "
            "ADD COLUMN IF NOT EXISTS heartbeat_at TIMESTAMPTZ, "
            "ADD COLUMN IF NOT EXISTS max_retries INT NOT NULL DEFAULT 3, "
            "ADD COLUMN IF NOT EXISTS error_category VARCHAR(30), "
            "ADD COLUMN IF NOT EXISTS dead_letter_reason TEXT",
            "CREATE INDEX IF NOT EXISTS idx_render_jobs_idempotency ON render_jobs(idempotency_key)",
        ]
        for stmt in statements:
            bind.execute(text(stmt))
    else:
        inspector = sa.inspect(bind)
        cols = {c["name"] for c in inspector.get_columns("render_jobs")}
        additions: list[sa.Column[object]] = [
            sa.Column("idempotency_key", sa.String(length=128), nullable=True),
            sa.Column("worker_id", sa.String(length=80), nullable=True),
            sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("heartbeat_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("max_retries", sa.Integer(), nullable=False, server_default="3"),
            sa.Column("error_category", sa.String(length=30), nullable=True),
            sa.Column("dead_letter_reason", sa.Text(), nullable=True),
        ]
        for col in additions:
            if col.name not in cols:
                op.add_column("render_jobs", col)
        existing_idx = {i["name"] for i in inspector.get_indexes("render_jobs")}
        if "idx_render_jobs_idempotency" not in existing_idx:
            op.create_index("idx_render_jobs_idempotency", "render_jobs", ["idempotency_key"])


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        bind.execute(text("DROP INDEX IF EXISTS idx_render_jobs_idempotency"))
        bind.execute(
            text(
                "ALTER TABLE IF EXISTS render_jobs "
                "DROP COLUMN IF EXISTS idempotency_key, "
                "DROP COLUMN IF EXISTS worker_id, "
                "DROP COLUMN IF EXISTS lease_expires_at, "
                "DROP COLUMN IF EXISTS heartbeat_at, "
                "DROP COLUMN IF EXISTS max_retries, "
                "DROP COLUMN IF EXISTS error_category, "
                "DROP COLUMN IF EXISTS dead_letter_reason"
            )
        )
    else:
        inspector = sa.inspect(bind)
        cols = {c["name"] for c in inspector.get_columns("render_jobs")}
        drop_cols = [
            "idempotency_key",
            "worker_id",
            "lease_expires_at",
            "heartbeat_at",
            "max_retries",
            "error_category",
            "dead_letter_reason",
        ]
        with op.batch_alter_table("render_jobs") as batch_op:
            for name in drop_cols:
                if name in cols:
                    batch_op.drop_column(name)
