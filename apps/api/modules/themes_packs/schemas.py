"""Pydantic v2 Schemas 100% Data-Driven cho Theme, Style Pack, Ontology và Tập phim."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class BriefFieldSchema(BaseModel):
    key: str
    label_vi: str
    type: Literal["select", "text", "textarea", "number", "boolean"] = "select"
    required: bool = True
    options: list[str] = Field(default_factory=list)


class BriefSchema(BaseModel):
    fields: list[BriefFieldSchema] = Field(default_factory=list)


class ThemeConfig(BaseModel):
    slug: str
    name_vi: str
    description_vi: str = ""
    brief_schema_json: BriefSchema
    default_guardrails_json: list[str] = Field(default_factory=list)

    def validate_brief_values(self, values: dict[str, Any]) -> None:
        """Kiểm định giá trị form động theo brief_schema_json (0% hardcode trường)."""
        for field in self.brief_schema_json.fields:
            if field.required and field.key not in values:
                raise ValueError(
                    f"Thiếu trường bắt buộc '{field.key}' ({field.label_vi}) cho chủ đề '{self.slug}'."
                )
            if field.key in values and field.type == "select" and field.options:
                if values[field.key] not in field.options:
                    raise ValueError(
                        f"Giá trị '{values[field.key]}' của '{field.key}' không nằm trong danh sách hợp lệ: {field.options}"
                    )


class StylePackVersionConfig(BaseModel):
    theme_slug: str
    slug: str
    name_vi: str
    version_tag: str
    status: Literal["TUNING", "GOLDEN", "ARCHIVED"] = "TUNING"
    description_vi: str = ""
    trigger_token: str
    max_character_focus_pct: int = Field(default=20, ge=0, le=100)
    visual_config_json: dict[str, Any] = Field(default_factory=dict)
    post_preset_json: dict[str, Any] = Field(default_factory=dict)
    director_system_prompt: str = ""


OntologyCategory = Literal[
    "LANDSCAPE",
    "ARCHITECTURE",
    "PROP",
    "COSTUME",
    "WEATHER",
    "CAMERA",
    "LIGHTING",
    "NEGATIVE_GUARDRAIL",
]


class PromptOntologyEntry(BaseModel):
    category: OntologyCategory
    vi_keyword: str
    en_visual_expansion: str = ""
    negative_terms: str = ""
    priority: int = 10
    is_active: bool = True


class ShotSeed(BaseModel):
    shot_index: int = Field(ge=1)
    time_window: str
    duration_sec: float = Field(default=5.0, gt=0)
    shot_type: str = "WIDE"
    camera_motion: str = "SLOW_PAN"
    scene_desc_vi: str
    narration_line_vi: str = ""
    sfx_cue_vi: str = ""
    sfx_cue_en: str = ""


class EpisodeSeed(BaseModel):
    episode_number: int = Field(default=1, ge=1)
    title_vi: str
    aspect_ratio: Literal["9:16", "16:9", "1:1"] = "9:16"
    target_duration_sec: int = Field(default=20, ge=10, le=60)
    dynamic_brief_values: dict[str, Any] = Field(default_factory=dict)
    raw_script_vi: str = ""
    shots: list[ShotSeed]

    @field_validator("shots")
    @classmethod
    def require_at_least_one_shot(cls, v: list[ShotSeed]) -> list[ShotSeed]:
        if not v:
            raise ValueError("Tập phim mẫu phải có ít nhất 1 phân cảnh (Shot).")
        return v


class LoadedStylePackBundle(BaseModel):
    """Trọn gói dữ liệu cấu hình của một chủ đề + gói phong cách + từ điển + tập mẫu."""

    seed_dir: str
    theme: ThemeConfig
    style_pack: StylePackVersionConfig
    ontologies: list[PromptOntologyEntry]
    episode: EpisodeSeed
