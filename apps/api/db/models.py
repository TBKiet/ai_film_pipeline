"""SQLAlchemy 2.0 ORM Models khớp 100% với docs/04-database-and-api-spec.md."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

JSONType = JSON().with_variant(JSONB(), "postgresql")


def new_uuid_str() -> str:
    return str(uuid.uuid4())


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """Base class cho toàn bộ bảng cơ sở dữ liệu V1."""


# 1. THEMES
class Theme(Base):
    __tablename__ = "themes"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    name_vi: Mapped[str] = mapped_column(String(200), nullable=False)
    description_vi: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_r2_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    brief_schema_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=lambda: {"fields": []}
    )
    default_guardrails_json: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


# 2. STYLE PACKS & VERSIONS
class StylePack(Base):
    __tablename__ = "style_packs"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    theme_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("themes.id", ondelete="RESTRICT"), nullable=False
    )
    slug: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    name_vi: Mapped[str] = mapped_column(String(200), nullable=False)
    description_vi: Mapped[str | None] = mapped_column(Text, nullable=True)
    cover_r2_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    active_golden_version_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey(
            "style_pack_versions.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_style_packs_golden",
        ),
        nullable=True,
    )
    is_locked_ip: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class StylePackVersion(Base):
    __tablename__ = "style_pack_versions"
    __table_args__ = (
        UniqueConstraint("style_pack_id", "version_tag", name="uq_style_pack_version_tag"),
        CheckConstraint(
            "status IN ('TUNING', 'GOLDEN', 'ARCHIVED')",
            name="ck_style_pack_versions_status",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    style_pack_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("style_packs.id", ondelete="CASCADE"), nullable=False
    )
    version_tag: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="TUNING")
    visual_config_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    post_preset_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    director_system_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    avg_quality_score: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    changelog_vi: Mapped[str | None] = mapped_column(Text, nullable=True)
    promoted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


# 3. STYLE PACK ASSETS
class StylePackAsset(Base):
    __tablename__ = "style_pack_assets"
    __table_args__ = (
        Index("idx_pack_assets_ver_type", "style_pack_version_id", "asset_type"),
        CheckConstraint(
            "asset_type IN ('IMAGE_LORA', 'VIDEO_LORA', 'REF_SCENE', 'REF_PROP', "
            "'REF_COSTUME', 'REF_LIGHTING', 'WORKFLOW_IMAGE_JSON', 'WORKFLOW_VIDEO_JSON', "
            "'COLOR_LUT', 'VOICE_SAMPLE', 'BGM_TRACK', 'SFX_AMBIENCE', 'OVERLAY_ASSET')",
            name="ck_style_pack_assets_type",
        ),
        CheckConstraint(
            "lifecycle_status IN ('planned', 'training', 'trained', 'validated')",
            name="ck_style_pack_assets_lifecycle_status",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    style_pack_version_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("style_pack_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    asset_type: Mapped[str] = mapped_column(String(40), nullable=False)
    name_vi: Mapped[str] = mapped_column(String(200), nullable=False)
    tags_json: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    r2_bucket: Mapped[str] = mapped_column(
        String(80), nullable=False, default="vnfilm-studio-vault"
    )
    r2_key: Mapped[str] = mapped_column(Text, nullable=False)
    sha256_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    is_secret_ip: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    lifecycle_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="planned"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


# 4. PROMPT ONTOLOGIES
class PromptOntology(Base):
    __tablename__ = "prompt_ontologies"
    __table_args__ = (
        CheckConstraint(
            "category IN ('LANDSCAPE', 'ARCHITECTURE', 'PROP', 'COSTUME', "
            "'WEATHER', 'CAMERA', 'LIGHTING', 'NEGATIVE_GUARDRAIL')",
            name="ck_prompt_ontologies_category",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    style_pack_version_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("style_pack_versions.id", ondelete="CASCADE"),
        nullable=False,
    )
    category: Mapped[str] = mapped_column(String(40), nullable=False)
    vi_keyword: Mapped[str] = mapped_column(String(200), nullable=False)
    en_visual_expansion: Mapped[str] = mapped_column(Text, nullable=False)
    negative_terms: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


# 5. SERIES & EPISODES
class Series(Base):
    __tablename__ = "series"
    __table_args__ = (
        CheckConstraint("aspect_ratio IN ('9:16', '16:9', '1:1')", name="ck_series_aspect_ratio"),
        CheckConstraint(
            "target_duration_sec BETWEEN 10 AND 60", name="ck_series_target_duration"
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    theme_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("themes.id", ondelete="RESTRICT"), nullable=False
    )
    default_pack_version_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("style_pack_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    title_vi: Mapped[str] = mapped_column(String(250), nullable=False)
    synopsis_vi: Mapped[str | None] = mapped_column(Text, nullable=True)
    aspect_ratio: Mapped[str] = mapped_column(String(10), nullable=False, default="9:16")
    target_duration_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    continuity_config_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class Episode(Base):
    __tablename__ = "episodes"
    __table_args__ = (
        UniqueConstraint("series_id", "episode_number", name="uq_episode_series_number"),
        CheckConstraint(
            "status IN ('DRAFT', 'STORYBOARDING', 'GATE1_KEYFRAME', "
            "'VIDEO_GEN', 'GATE2_VIDEO', 'EDITING', 'EXPORTED')",
            name="ck_episodes_status",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    series_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("series.id", ondelete="CASCADE"), nullable=False
    )
    episode_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title_vi: Mapped[str] = mapped_column(String(250), nullable=False)
    style_pack_version_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("style_pack_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    raw_script_vi: Mapped[str] = mapped_column(Text, nullable=False, default="")
    narration_script_vi: Mapped[str] = mapped_column(Text, nullable=False, default="")
    dynamic_brief_values: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    dag_graph_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=lambda: {"nodes": [], "edges": []}
    )
    dag_node_outputs_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="DRAFT")
    total_gpu_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("0.0000")
    )
    total_llm_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("0.0000")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


# 6. SHOTS & SHOT RENDERS
class Shot(Base):
    __tablename__ = "shots"

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    episode_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("episodes.id", ondelete="CASCADE"), nullable=False
    )
    source_node_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    shot_index: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_sec: Mapped[Decimal] = mapped_column(
        Numeric(4, 1), nullable=False, default=Decimal("5.0")
    )
    shot_type: Mapped[str] = mapped_column(String(40), nullable=False, default="WIDE")
    camera_motion: Mapped[str] = mapped_column(String(80), nullable=False, default="SLOW_PAN")
    scene_desc_vi: Mapped[str] = mapped_column(Text, nullable=False, default="")
    narration_line_vi: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sfx_cue_vi: Mapped[str] = mapped_column(Text, nullable=False, default="")
    compiled_image_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    compiled_video_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    compiled_negative_prompt: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_keyframe_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_video_approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    selected_keyframe_render_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey(
            "shot_renders.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_shots_kf",
        ),
        nullable=True,
    )
    selected_video_render_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey(
            "shot_renders.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_shots_vid",
        ),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class ShotRender(Base):
    __tablename__ = "shot_renders"
    __table_args__ = (
        CheckConstraint(
            "render_stage IN ('KEYFRAME', 'VIDEO_DRAFT', 'VIDEO_FINAL', "
            "'AUDIO_SFX', 'AUDIO_VO', 'SNAPSHOT_REF')",
            name="ck_shot_renders_stage",
        ),
        CheckConstraint(
            "status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED')",
            name="ck_shot_renders_status",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    shot_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("shots.id", ondelete="CASCADE"), nullable=False
    )
    render_stage: Mapped[str] = mapped_column(String(20), nullable=False)
    version_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    r2_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    seed: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    params_snapshot_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    ai_vision_qa_json: Mapped[dict[str, Any] | None] = mapped_column(JSONType, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="QUEUED")
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    gpu_cost_usd: Mapped[Decimal | None] = mapped_column(
        Numeric(10, 5), nullable=True, default=Decimal("0.00000")
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


# 7. TUNING EVALUATIONS
class TuningEvaluation(Base):
    __tablename__ = "tuning_evaluations"
    __table_args__ = (
        CheckConstraint("rating_score BETWEEN 1 AND 5", name="ck_tuning_evaluations_score"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    shot_render_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("shot_renders.id", ondelete="CASCADE"), nullable=False
    )
    rating_score: Mapped[int] = mapped_column(Integer, nullable=False)
    is_dataset_candidate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    failure_tags_json: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    notes_vi: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


# 8. GPU INSTANCES, LORA TRAINING JOBS & RENDER JOBS
class GPUInstance(Base):
    __tablename__ = "gpu_instances"
    __table_args__ = (
        CheckConstraint(
            "provider IN ('VAST_AI', 'MANUAL_SSH')", name="ck_gpu_instances_provider"
        ),
        CheckConstraint(
            "status IN ('PROVISIONING', 'BOOTSTRAPPING', 'READY', 'BUSY', "
            "'STOPPING', 'STOPPED', 'DESTROYED', 'ERROR')",
            name="ck_gpu_instances_status",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    provider: Mapped[str] = mapped_column(String(20), nullable=False, default="VAST_AI")
    external_instance_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    gpu_model: Mapped[str] = mapped_column(
        String(80), nullable=False, default="A100_SXM4_80GB"
    )
    vram_gb: Mapped[int] = mapped_column(Integer, nullable=False, default=80)
    disk_gb: Mapped[int] = mapped_column(Integer, nullable=False, default=250)
    ssh_host: Mapped[str | None] = mapped_column(String(120), nullable=True)
    ssh_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ssh_user: Mapped[str] = mapped_column(String(50), nullable=False, default="root")
    local_tunnel_port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    hourly_price_usd: Mapped[Decimal] = mapped_column(
        Numeric(8, 4), nullable=False, default=Decimal("0.7600")
    )
    status: Mapped[str] = mapped_column(String(25), nullable=False, default="STOPPED")
    ram_disk_loaded_packs: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    idle_timeout_min: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    daily_budget_cap_usd: Mapped[Decimal] = mapped_column(
        Numeric(8, 2), nullable=False, default=Decimal("20.00")
    )
    accumulated_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 4), nullable=False, default=Decimal("0.0000")
    )
    last_active_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


class LoraTrainingJob(Base):
    __tablename__ = "lora_training_jobs"
    __table_args__ = (
        CheckConstraint(
            "target_type IN ('IMAGE_LORA', 'VIDEO_LORA')", name="ck_lora_jobs_target_type"
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    source_pack_version_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("style_pack_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    target_pack_version_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("style_pack_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_type: Mapped[str] = mapped_column(String(20), nullable=False)
    trainer_engine: Mapped[str] = mapped_column(
        String(30), nullable=False, default="ai-toolkit"
    )
    dataset_manifest_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    hyperparams_json: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False)
    gpu_instance_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("gpu_instances.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="QUEUED")
    progress_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    loss_history_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    output_asset_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("style_pack_assets.id", ondelete="SET NULL"),
        nullable=True,
    )
    cost_usd: Mapped[Decimal | None] = mapped_column(
        Numeric(8, 4), nullable=True, default=Decimal("0.0000")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class RenderJob(Base):
    __tablename__ = "render_jobs"
    __table_args__ = (
        Index("idx_render_jobs_idempotency", "idempotency_key"),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    job_type: Mapped[str] = mapped_column(String(30), nullable=False)
    episode_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("episodes.id", ondelete="CASCADE"), nullable=True
    )
    node_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    shot_render_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("shot_renders.id", ondelete="CASCADE"), nullable=True
    )
    gpu_instance_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("gpu_instances.id", ondelete="SET NULL"), nullable=True
    )
    phase_group: Mapped[str] = mapped_column(String(20), nullable=False, default="P1_IMAGE")
    comfy_prompt_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    heartbeat_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    progress_pct: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="QUEUED")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_retries: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    error_category: Mapped[str | None] = mapped_column(String(30), nullable=True)
    dead_letter_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_log: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


# 9. EDIT PROJECTS & EXPORTS
class EditProject(Base):
    __tablename__ = "edit_projects"
    __table_args__ = (
        CheckConstraint(
            "cut_mode IN ('LOSSLESS_KEYFRAME', 'SMART_CUT', 'MASTER_FILTER')",
            name="ck_edit_projects_cut_mode",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    episode_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False),
        ForeignKey("episodes.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    segments_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    streams_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    keyframes_index_json: Mapped[list[float]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    waveform_peaks_json: Mapped[list[float]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    visual_filters_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    subtitle_style_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    cut_mode: Mapped[str] = mapped_column(String(20), nullable=False, default="SMART_CUT")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class ExportRecord(Base):
    __tablename__ = "exports"
    __table_args__ = (
        CheckConstraint(
            "export_mode IN ('LOSSLESS', 'SMART_CUT', 'MASTER_RENDER')",
            name="ck_exports_export_mode",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    episode_id: Mapped[str] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("episodes.id", ondelete="CASCADE"), nullable=False
    )
    export_mode: Mapped[str] = mapped_column(String(20), nullable=False)
    aspect_ratio: Mapped[str] = mapped_column(String(10), nullable=False)
    resolution: Mapped[str] = mapped_column(String(15), nullable=False, default="1080p")
    ffmpeg_command_used: Mapped[str] = mapped_column(Text, nullable=False)
    output_video_r2_key: Mapped[str] = mapped_column(Text, nullable=False)
    subtitle_srt_r2_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    measured_lufs: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    duration_sec: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    render_time_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )


# 10. COST LEDGER (Sổ chi phí thực: marginal / idle / startup / retry / storage)
class CostLedgerEntry(Base):
    __tablename__ = "cost_ledger"
    __table_args__ = (
        Index("idx_cost_ledger_episode_cat", "episode_id", "cost_category"),
        Index("idx_cost_ledger_created", "created_at"),
        CheckConstraint(
            "cost_category IN ('GPU_ACTIVE', 'GPU_IDLE', 'GPU_STARTUP', "
            "'GPU_RETRY', 'LLM_API', 'STORAGE_R2', 'POST_CPU')",
            name="ck_cost_ledger_category",
        ),
    )

    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_uuid_str)
    episode_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("episodes.id", ondelete="SET NULL"), nullable=True
    )
    shot_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("shots.id", ondelete="SET NULL"), nullable=True
    )
    render_job_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("render_jobs.id", ondelete="SET NULL"), nullable=True
    )
    gpu_instance_id: Mapped[str | None] = mapped_column(
        Uuid(as_uuid=False), ForeignKey("gpu_instances.id", ondelete="SET NULL"), nullable=True
    )
    node_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    cost_category: Mapped[str] = mapped_column(String(30), nullable=False)
    provider: Mapped[str] = mapped_column(String(40), nullable=False, default="VAST_AI")
    duration_sec: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("0.00")
    )
    amount_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 5), nullable=False, default=Decimal("0.00000")
    )
    is_retry: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
