"""Bộ biên dịch Prompt Ontology VN→EN hoàn toàn Data-Driven (0% hardcode chủ đề)."""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel, Field

from apps.api.modules.llm_director.adapter import LLMProviderAdapter
from apps.api.modules.llm_director.continuity import ContinuityBible, build_continuity_bible
from apps.api.modules.themes_packs.schemas import LoadedStylePackBundle, PromptOntologyEntry


class CompiledShotPrompt(BaseModel):
    shot_index: int
    time_window: str
    duration_sec: float
    shot_type: str
    camera_motion: str
    scene_desc_vi: str = ""
    matched_keywords: list[str] = Field(default_factory=list)
    compiled_image_prompt: str
    compiled_video_prompt: str
    compiled_negative_prompt: str
    narration_line_vi: str
    sfx_cue_vi: str


class CompiledEpisodeResult(BaseModel):
    theme_slug: str
    style_pack_slug: str
    style_pack_version: str
    trigger_token: str
    episode_title_vi: str
    aspect_ratio: str
    mode: str
    total_narration_words: int
    estimated_llm_cost_usd: float = 0.0
    continuity_bible: ContinuityBible | None = None
    shots: list[CompiledShotPrompt]


def _dedupe_terms(items: list[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        clean = item.strip()
        if not clean:
            continue
        key = clean.lower()
        if key not in seen:
            seen.add(key)
            result.append(clean)
    return result


def match_ontology_entries(
    text_vi: str, ontologies: list[PromptOntologyEntry]
) -> tuple[list[PromptOntologyEntry], list[PromptOntologyEntry]]:
    """Khớp các mục từ điển văn hóa VN→EN xuất hiện trong văn bản theo độ ưu tiên."""
    haystack = text_vi.lower()
    active = sorted(
        (e for e in ontologies if e.is_active),
        key=lambda x: (-x.priority, -len(x.vi_keyword)),
    )
    matched: list[PromptOntologyEntry] = []
    guardrails: list[PromptOntologyEntry] = []
    for entry in active:
        if entry.category == "NEGATIVE_GUARDRAIL":
            guardrails.append(entry)
        elif entry.vi_keyword.lower() in haystack:
            matched.append(entry)
    return matched, guardrails


class DataDrivenPromptCompiler:
    """Biên dịch kịch bản tiếng Việt sang bộ prompt EN có kiểm soát cho mọi Theme/Style Pack."""

    def __init__(self, llm_adapter: LLMProviderAdapter | None = None) -> None:
        self._llm = llm_adapter

    def _compile_deterministic(
        self, bundle: LoadedStylePackBundle
    ) -> list[CompiledShotPrompt]:
        theme = bundle.theme
        pack = bundle.style_pack
        visual = pack.visual_config_json
        camera_style = str(visual.get("camera_style_en", "")).strip()
        negative_base = str(visual.get("negative_base_en", "")).strip()
        brief_summary = ", ".join(
            f"{k}: {v}" for k, v in bundle.episode.dynamic_brief_values.items()
        )

        compiled_shots: list[CompiledShotPrompt] = []
        for shot in bundle.episode.shots:
            matched, guardrails = match_ontology_entries(shot.scene_desc_vi, bundle.ontologies)

            pos_parts: list[str] = [pack.trigger_token]
            pos_parts.append(f"{shot.shot_type.replace('_', ' ').lower()} shot")
            for entry in matched:
                if entry.en_visual_expansion:
                    pos_parts.append(entry.en_visual_expansion)
            if not matched:
                pos_parts.append(shot.scene_desc_vi)
            if camera_style:
                pos_parts.append(camera_style)
            if brief_summary:
                pos_parts.append(f"setting context ({brief_summary})")
            pos_parts.append(
                f"environment-first framing, human presence at most {pack.max_character_focus_pct} percent"
            )

            neg_parts: list[str] = []
            neg_parts.extend(theme.default_guardrails_json)
            if negative_base:
                neg_parts.extend(p.strip() for p in negative_base.split(","))
            for entry in guardrails + matched:
                if entry.negative_terms:
                    neg_parts.extend(p.strip() for p in entry.negative_terms.split(","))
            neg_parts.extend(["close-up talking face", "lip-sync distortion", "watermarks"])

            img_prompt = ", ".join(_dedupe_terms(pos_parts))
            vid_prompt = (
                f"[{shot.time_window}] {shot.camera_motion.replace('_', ' ').lower()}, "
                f"{img_prompt}, subtle natural atmospheric motion, steady cinematic pacing"
            )
            neg_prompt = ", ".join(_dedupe_terms(neg_parts))

            compiled_shots.append(
                CompiledShotPrompt(
                    shot_index=shot.shot_index,
                    time_window=shot.time_window,
                    duration_sec=shot.duration_sec,
                    shot_type=shot.shot_type,
                    camera_motion=shot.camera_motion,
                    scene_desc_vi=shot.scene_desc_vi,
                    matched_keywords=[e.vi_keyword for e in matched],
                    compiled_image_prompt=img_prompt,
                    compiled_video_prompt=vid_prompt,
                    compiled_negative_prompt=neg_prompt,
                    narration_line_vi=shot.narration_line_vi,
                    sfx_cue_vi=shot.sfx_cue_vi,
                )
            )
        return compiled_shots

    def compile_episode(
        self,
        bundle: LoadedStylePackBundle,
        *,
        use_llm: bool = True,
        series_continuity_config: dict[str, Any] | None = None,
    ) -> CompiledEpisodeResult:
        """Biên dịch trọn tập phim 15–20s kèm Continuity Bible nhất quán xuyên tập."""
        continuity_bible, continuity_cost = build_continuity_bible(
            bundle,
            series_continuity_config=series_continuity_config,
            llm_adapter=self._llm if use_llm else None,
            use_llm=use_llm,
        )
        base_shots = self._compile_deterministic(bundle)
        trans_by_from = {t.from_shot_index: t for t in continuity_bible.shot_transitions}
        for shot in base_shots:
            continuity_bits: list[str] = []
            if (
                continuity_bible.lighting_and_palette_en
                and continuity_bible.lighting_and_palette_en.lower()
                not in shot.compiled_image_prompt.lower()
            ):
                continuity_bits.append(continuity_bible.lighting_and_palette_en)
            if (
                continuity_bible.central_motif_en
                and continuity_bible.central_motif_en.lower()
                not in shot.compiled_image_prompt.lower()
                and any(
                    w.get("shot_index") == shot.shot_index and w.get("motif_present")
                    for w in continuity_bible.world_state_progression
                )
            ):
                continuity_bits.append(f"recurring motif: {continuity_bible.central_motif_en}")
            if continuity_bits:
                shot.compiled_image_prompt = ", ".join(
                    _dedupe_terms(shot.compiled_image_prompt.split(",") + continuity_bits)
                )
            tr = trans_by_from.get(shot.shot_index)
            if tr is not None:
                shot.compiled_video_prompt = (
                    f"{shot.compiled_video_prompt}, transition hint: {tr.transition_type.lower().replace('_', ' ')}"
                )

        total_words = sum(
            len(s.narration_line_vi.split()) for s in bundle.episode.shots
        )
        llm_cost = continuity_cost
        mode = "ONTOLOGY_OFFLINE"

        if use_llm:
            if self._llm is None:
                raise ValueError("Chế độ use_llm=True yêu cầu truyền LLMProviderAdapter.")
            mode = "GEMINI_ONTOLOGY"
            system_prompt = bundle.style_pack.director_system_prompt or (
                "You are a cinematic visual prompt compiler. Preserve exact cultural terms and negative guardrails."
            )
            payload: dict[str, Any] = {
                "theme": bundle.theme.name_vi,
                "style_pack": bundle.style_pack.name_vi,
                "trigger_token": bundle.style_pack.trigger_token,
                "max_character_focus_pct": bundle.style_pack.max_character_focus_pct,
                "dynamic_brief_values": bundle.episode.dynamic_brief_values,
                "continuity_bible": continuity_bible.model_dump(),
                "shots_draft": [s.model_dump() for s in base_shots],
                "instruction": (
                    "Refine compiled_image_prompt and compiled_video_prompt in vivid cinematic English. "
                    "MUST keep trigger_token at start of image prompt, keep continuity lighting/motif, "
                    "keep all negative terms, and keep time_window tags. "
                    'Return JSON: {"shots": [{"shot_index": 1, "compiled_image_prompt": "...", "compiled_video_prompt": "...", "compiled_negative_prompt": "..."}]}'
                ),
            }
            llm_res = self._llm.generate_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                system_prompt=system_prompt,
                json_mode=True,
            )
            llm_cost += llm_res.estimated_cost_usd
            refined = json.loads(llm_res.text).get("shots", [])
            refined_map = {int(item["shot_index"]): item for item in refined if "shot_index" in item}
            for shot in base_shots:
                patch = refined_map.get(shot.shot_index)
                if not patch:
                    continue
                img_p = str(patch.get("compiled_image_prompt") or shot.compiled_image_prompt)
                if bundle.style_pack.trigger_token not in img_p:
                    img_p = f"{bundle.style_pack.trigger_token}, {img_p}"
                shot.compiled_image_prompt = img_p
                shot.compiled_video_prompt = str(
                    patch.get("compiled_video_prompt") or shot.compiled_video_prompt
                )
                merged_neg = _dedupe_terms(
                    shot.compiled_negative_prompt.split(",")
                    + str(patch.get("compiled_negative_prompt", "")).split(",")
                )
                shot.compiled_negative_prompt = ", ".join(merged_neg)

        return CompiledEpisodeResult(
            theme_slug=bundle.theme.slug,
            style_pack_slug=bundle.style_pack.slug,
            style_pack_version=bundle.style_pack.version_tag,
            trigger_token=bundle.style_pack.trigger_token,
            episode_title_vi=bundle.episode.title_vi,
            aspect_ratio=bundle.episode.aspect_ratio,
            mode=mode,
            total_narration_words=total_words,
            estimated_llm_cost_usd=round(llm_cost, 6),
            continuity_bible=continuity_bible,
            shots=base_shots,
        )
