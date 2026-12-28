"""Continuity Bible tự động cho toàn tập phim — 100% Data-Driven (0% hardcode chủ đề)."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any, Literal

from pydantic import BaseModel, Field

from apps.api.modules.llm_director.adapter import LLMProviderAdapter
from apps.api.modules.themes_packs.schemas import LoadedStylePackBundle, PromptOntologyEntry

_SLOW_OPENING_MOTIONS = {
    "SLOW_AERIAL_DRIFT",
    "SLOW_PAN",
    "STATIC_BREATH",
    "SLOW_ZOOM_OUT",
}


class ShotTransitionPlan(BaseModel):
    from_shot_index: int
    to_shot_index: int
    relationship: Literal["SAME_SPACE", "NEW_SPACE"]
    transition_type: Literal["CONTINUOUS", "MATCH_CUT", "DIP_TO_BLACK"]
    j_cut_sec: float = 0.35
    motif_bridge_vi: str = ""


class ContinuityBible(BaseModel):
    setting_and_time_vi: str = ""
    lighting_and_palette_en: str = ""
    recurring_characters: list[str] = Field(default_factory=list)
    recurring_props: list[str] = Field(default_factory=list)
    central_motif_vi: str = ""
    central_motif_en: str = ""
    opening_hook_strategy_vi: str = ""
    opening_hook_warning_vi: str | None = None
    shot_transitions: list[ShotTransitionPlan] = Field(default_factory=list)
    world_state_progression: list[dict[str, Any]] = Field(default_factory=list)


def _match_entries_for_text(
    text_vi: str, ontologies: list[PromptOntologyEntry], categories: set[str] | None = None
) -> list[PromptOntologyEntry]:
    haystack = (text_vi or "").lower()
    matched: list[PromptOntologyEntry] = []
    for entry in ontologies:
        if not entry.is_active:
            continue
        if categories and entry.category not in categories:
            continue
        if entry.vi_keyword.lower() in haystack:
            matched.append(entry)
    return matched


def build_continuity_bible(
    bundle: LoadedStylePackBundle,
    *,
    series_continuity_config: dict[str, Any] | None = None,
    llm_adapter: LLMProviderAdapter | None = None,
    use_llm: bool = False,
) -> tuple[ContinuityBible, float]:
    """Xây Continuity Bible cho toàn tập từ Brief, Style Pack, PromptOntology và cấu hình Series."""
    cfg = series_continuity_config or {}
    shots = list(bundle.episode.shots or [])
    ontologies = list(bundle.ontologies or [])
    visual = bundle.style_pack.visual_config_json or {}

    brief_parts = [f"{k}: {v}" for k, v in (bundle.episode.dynamic_brief_values or {}).items() if v]
    setting_and_time_vi = str(cfg.get("setting_and_time_vi") or " · ".join(brief_parts)).strip()

    base_palette = str(cfg.get("lighting_and_palette_en") or visual.get("camera_style_en") or "").strip()

    prop_counter: Counter[str] = Counter()
    lighting_counter: Counter[str] = Counter()
    char_counter: Counter[str] = Counter()
    entry_by_kw: dict[str, PromptOntologyEntry] = {}
    shot_locations: list[set[str]] = []

    for shot in shots:
        desc = shot.scene_desc_vi or ""
        matched_props = _match_entries_for_text(desc, ontologies, {"PROP"})
        matched_lights = _match_entries_for_text(desc, ontologies, {"LIGHTING", "WEATHER"})
        matched_chars = _match_entries_for_text(desc, ontologies, {"COSTUME"})
        matched_locs = _match_entries_for_text(desc, ontologies, {"LANDSCAPE", "ARCHITECTURE"})

        for e in matched_props:
            prop_counter[e.vi_keyword] += 1
            entry_by_kw[e.vi_keyword] = e
        for e in matched_lights:
            lighting_counter[e.vi_keyword] += 1
            entry_by_kw[e.vi_keyword] = e
        for e in matched_chars:
            char_counter[e.vi_keyword] += 1
            entry_by_kw[e.vi_keyword] = e
        shot_locations.append({e.vi_keyword.lower() for e in matched_locs})

    recurring_props = list(cfg.get("recurring_props") or [kw for kw, _ in prop_counter.most_common(4)])
    recurring_characters = list(cfg.get("recurring_characters") or [kw for kw, _ in char_counter.most_common(3)])

    # Chọn mô-típ trung tâm xuyên suốt từ PROP / LIGHTING xuất hiện nhiều nhất
    central_motif_vi = str(cfg.get("central_motif_vi") or "").strip()
    central_motif_en = str(cfg.get("central_motif_en") or "").strip()
    if not central_motif_vi:
        if prop_counter:
            top_kw = prop_counter.most_common(1)[0][0]
            central_motif_vi = top_kw
            central_motif_en = entry_by_kw[top_kw].en_visual_expansion
        elif lighting_counter:
            top_kw = lighting_counter.most_common(1)[0][0]
            central_motif_vi = top_kw
            central_motif_en = entry_by_kw[top_kw].en_visual_expansion

    # Làm giàu mô tả ánh sáng & bảng màu chung
    palette_parts = [p for p in [base_palette] if p]
    if lighting_counter and not cfg.get("lighting_and_palette_en"):
        top_light_kw = lighting_counter.most_common(1)[0][0]
        top_light_en = entry_by_kw[top_light_kw].en_visual_expansion
        if top_light_en and top_light_en.lower() not in base_palette.lower():
            palette_parts.append(top_light_en)
    lighting_and_palette_en = ", ".join(palette_parts)

    # Phân tích Hook 3 giây đầu
    opening_hook_warning_vi: str | None = None
    opening_hook_strategy_vi = (
        "Móc câu (cận cảnh hành động/ánh sáng/đạo cụ trong 3s đầu) → Căng thẳng → Chi tiết con người → Cao trào."
    )
    if shots:
        first_shot = shots[0]
        first_type = str(first_shot.shot_type or "").upper()
        first_motion = str(first_shot.camera_motion or "").upper()
        if first_type in {"EXTREME_WIDE", "WIDE"} and first_motion in _SLOW_OPENING_MOTIONS:
            opening_hook_warning_vi = (
                "Cảnh 1 mở đầu bằng góc toàn cảnh trôi chậm dễ mất giữ chân người xem ở 3 giây đầu. "
                "Nên mở bằng cận cảnh ánh sáng/đạo cụ có chuyển động rõ (Hook → Tension → Human detail → Climax)."
            )

    # Kế hoạch chuyển cảnh giữa các cặp cảnh (i, i+1)
    shot_transitions: list[ShotTransitionPlan] = []
    for i in range(len(shots) - 1):
        s_from = shots[i]
        s_to = shots[i + 1]
        shared_space = bool(shot_locations[i] & shot_locations[i + 1])
        if shared_space:
            rel: Literal["SAME_SPACE", "NEW_SPACE"] = "SAME_SPACE"
            trans: Literal["CONTINUOUS", "MATCH_CUT", "DIP_TO_BLACK"] = "CONTINUOUS"
        else:
            rel = "NEW_SPACE"
            trans = "MATCH_CUT" if central_motif_vi else "DIP_TO_BLACK"
        shot_transitions.append(
            ShotTransitionPlan(
                from_shot_index=s_from.shot_index,
                to_shot_index=s_to.shot_index,
                relationship=rel,
                transition_type=trans,
                j_cut_sec=0.35,
                motif_bridge_vi=central_motif_vi,
            )
        )

    # Trạng thái câu chuyện đầu/cuối từng cảnh
    world_state_progression: list[dict[str, Any]] = []
    total_shots = len(shots)
    for idx, s in enumerate(shots):
        if idx == 0:
            beat = "HOOK"
        elif idx == total_shots - 1:
            beat = "CLIMAX"
        elif idx == 1:
            beat = "TENSION"
        else:
            beat = "HUMAN_DETAIL"
        world_state_progression.append(
            {
                "shot_index": s.shot_index,
                "narrative_beat": beat,
                "opening_state_vi": f"Tiếp nối mạch từ Cảnh {shots[idx - 1].shot_index}" if idx > 0 else "Mở màn thu hút 3 giây đầu",
                "closing_state_vi": f"Bàn giao nhịp sang Cảnh {shots[idx + 1].shot_index}" if idx < total_shots - 1 else "Khép lại bằng dư âm cao trào",
                "motif_present": bool(central_motif_vi and central_motif_vi.lower() in (s.scene_desc_vi or "").lower()),
            }
        )

    bible = ContinuityBible(
        setting_and_time_vi=setting_and_time_vi,
        lighting_and_palette_en=lighting_and_palette_en,
        recurring_characters=recurring_characters,
        recurring_props=recurring_props,
        central_motif_vi=central_motif_vi,
        central_motif_en=central_motif_en,
        opening_hook_strategy_vi=opening_hook_strategy_vi,
        opening_hook_warning_vi=opening_hook_warning_vi,
        shot_transitions=shot_transitions,
        world_state_progression=world_state_progression,
    )

    llm_cost = 0.0
    if use_llm and llm_adapter is not None:
        prompt = json.dumps(
            {
                "episode_title_vi": bundle.episode.title_vi,
                "draft_bible": bible.model_dump(),
                "shots": [
                    {
                        "shot_index": s.shot_index,
                        "shot_type": s.shot_type,
                        "camera_motion": s.camera_motion,
                        "scene_desc_vi": s.scene_desc_vi,
                    }
                    for s in shots
                ],
                "instruction": (
                    "Refine this ContinuityBible in JSON to unify lighting, palette, central motif, and opening hook strategy. "
                    "Keep keys identical to draft_bible."
                ),
            },
            ensure_ascii=False,
            indent=2,
        )
        try:
            res = llm_adapter.generate_text(
                prompt,
                system_prompt=bundle.style_pack.director_system_prompt or "You are a film continuity supervisor.",
                json_mode=True,
            )
            llm_cost = float(res.estimated_cost_usd or 0.0)
            parsed = json.loads(res.text)
            if isinstance(parsed, dict):
                bible = ContinuityBible.model_validate({**bible.model_dump(), **parsed})
        except Exception:
            pass

    return bible, llm_cost
