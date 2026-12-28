"""Vision & Video QA dùng Gemini đọc trực tiếp ảnh Keyframe PNG hoặc video MP4."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from apps.api.modules.llm_director.adapter import LLMProviderAdapter
from apps.api.modules.themes_packs.schemas import StylePackVersionConfig


class MediaQAResult(BaseModel):
    media_path: str
    media_kind: str
    rating_score: int = Field(ge=1, le=5)
    passed: bool
    failure_tags: list[str] = Field(default_factory=list)
    summary_vi: str
    prompt_fix_suggestion_en: str = ""
    estimated_llm_cost_usd: float = 0.0


class CulturalVisionVideoQA:
    """Đánh giá tự động lỗi sai văn hóa, sai thời kỳ, lệch màu, phụ đề và chuyển động."""

    def __init__(self, llm_adapter: LLMProviderAdapter) -> None:
        self._llm = llm_adapter

    def _build_qa_prompt(
        self,
        style_pack: StylePackVersionConfig,
        expected_desc_vi: str,
        media_kind: str,
    ) -> str:
        watch_tags = style_pack.visual_config_json.get(
            "failure_tags_watch",
            ["mau_khong_dong_nhat", "phu_de_sai_dau_vn", "chu_bi_tiktok_che"],
        )
        neg_rules = style_pack.visual_config_json.get("negative_base_en", "")
        payload: dict[str, Any] = {
            "task": f"Inspect this {media_kind} for style pack '{style_pack.name_vi}' ({style_pack.slug}).",
            "expected_scene_vi": expected_desc_vi,
            "forbidden_elements_en": neg_rules,
            "watch_failure_tags": watch_tags,
            "output_json_schema": {
                "rating_score": "integer 1..5",
                "passed": "boolean (true if rating_score >= 4 and no critical failure tag)",
                "failure_tags": "list of matched tags from watch_failure_tags or empty list",
                "summary_vi": "short Vietnamese review",
                "prompt_fix_suggestion_en": "concise English prompt adjustment if not perfect",
            },
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def evaluate_keyframe(
        self,
        image_path: Path,
        style_pack: StylePackVersionConfig,
        expected_desc_vi: str,
    ) -> MediaQAResult:
        mime = "image/png" if image_path.suffix.lower() == ".png" else "image/jpeg"
        res = self._llm.analyze_media(
            image_path,
            mime,
            self._build_qa_prompt(style_pack, expected_desc_vi, "keyframe image"),
            system_prompt=style_pack.director_system_prompt,
            json_mode=True,
        )
        data = json.loads(res.text)
        return MediaQAResult(
            media_path=str(image_path),
            media_kind="KEYFRAME",
            rating_score=int(data.get("rating_score", 3)),
            passed=bool(data.get("passed", False)),
            failure_tags=list(data.get("failure_tags", [])),
            summary_vi=str(data.get("summary_vi", "")),
            prompt_fix_suggestion_en=str(data.get("prompt_fix_suggestion_en", "")),
            estimated_llm_cost_usd=res.estimated_cost_usd,
        )

    def evaluate_video(
        self,
        video_path: Path,
        style_pack: StylePackVersionConfig,
        expected_desc_vi: str,
    ) -> MediaQAResult:
        res = self._llm.analyze_media(
            video_path,
            "video/mp4",
            self._build_qa_prompt(style_pack, expected_desc_vi, "short video MP4"),
            system_prompt=style_pack.director_system_prompt,
            json_mode=True,
        )
        data = json.loads(res.text)
        return MediaQAResult(
            media_path=str(video_path),
            media_kind="VIDEO_MP4",
            rating_score=int(data.get("rating_score", 3)),
            passed=bool(data.get("passed", False)),
            failure_tags=list(data.get("failure_tags", [])),
            summary_vi=str(data.get("summary_vi", "")),
            prompt_fix_suggestion_en=str(data.get("prompt_fix_suggestion_en", "")),
            estimated_llm_cost_usd=res.estimated_cost_usd,
        )
