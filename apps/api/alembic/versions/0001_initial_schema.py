"""0001_initial_schema — PostgreSQL V1 Schema (10 nhóm bảng lõi).

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-27
"""

from __future__ import annotations

from pathlib import Path

from alembic import op
from sqlalchemy import text

from apps.api.db.models import Base

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None

SQL_FILE = Path(__file__).resolve().parents[1] / "sql" / "0001_initial_schema.sql"


def _split_sql_statements(raw_sql: str) -> list[str]:
    cleaned_lines: list[str] = []
    for line in raw_sql.splitlines():
        stripped = line.strip()
        if stripped.startswith("--"):
            continue
        cleaned_lines.append(line)
    joined = "\n".join(cleaned_lines)
    return [stmt.strip() for stmt in joined.split(";") if stmt.strip()]


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        raw_sql = SQL_FILE.read_text(encoding="utf-8")
        for stmt in _split_sql_statements(raw_sql):
            bind.execute(text(stmt))
    else:
        Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        drop_order = [
            "ALTER TABLE IF EXISTS shots DROP CONSTRAINT IF EXISTS fk_shots_kf",
            "ALTER TABLE IF EXISTS shots DROP CONSTRAINT IF EXISTS fk_shots_vid",
            "ALTER TABLE IF EXISTS style_packs DROP CONSTRAINT IF EXISTS fk_style_packs_golden",
            "DROP TABLE IF EXISTS exports CASCADE",
            "DROP TABLE IF EXISTS edit_projects CASCADE",
            "DROP TABLE IF EXISTS render_jobs CASCADE",
            "DROP TABLE IF EXISTS lora_training_jobs CASCADE",
            "DROP TABLE IF EXISTS gpu_instances CASCADE",
            "DROP TABLE IF EXISTS tuning_evaluations CASCADE",
            "DROP TABLE IF EXISTS shot_renders CASCADE",
            "DROP TABLE IF EXISTS shots CASCADE",
            "DROP TABLE IF EXISTS episodes CASCADE",
            "DROP TABLE IF EXISTS series CASCADE",
            "DROP TABLE IF EXISTS prompt_ontologies CASCADE",
            "DROP TABLE IF EXISTS style_pack_assets CASCADE",
            "DROP TABLE IF EXISTS style_pack_versions CASCADE",
            "DROP TABLE IF EXISTS style_packs CASCADE",
            "DROP TABLE IF EXISTS themes CASCADE",
        ]
        for stmt in drop_order:
            bind.execute(text(stmt))
    else:
        Base.metadata.drop_all(bind=bind)
