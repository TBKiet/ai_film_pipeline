"""Structured AI QA 6 trục (Visual / Cultural / Temporal / Motion / Audio / Technical)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from apps.api.modules.dag_engine.audio_timing import compute_audio_first_shot_timings

QACategory = Literal["VISUAL", "CULTURAL", "TEMPORAL", "MOTION", "AUDIO", "TECHNICAL"]
QASeverity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]
QASuggestedAction = Literal[
    "KEEP",
    "REGENERATE_KEYFRAME",
    "REGENERATE_VIDEO",
    "ADJUST_AUDIO_TIMING",
    "FIX_SUBTITLE",
    "UPDATE_ONTOLOGY",
    "ENABLE_UPSCALE_INTERPOLATION",
    "ADJUST_WAN_CFG",
]


class QAIssue(BaseModel):
    category: QACategory
    severity: QASeverity
    confidence: float = Field(ge=0.0, le=1.0)
    shot_index: int | None = None
    code: str
    description_vi: str
    suggested_action: QASuggestedAction


class EpisodeQAReport(BaseModel):
    episode_id: str
    overall_score: float = Field(ge=1.0, le=5.0)
    pass_recommended: bool
    blocking_issues: list[str] = Field(default_factory=list)
    issues: list[QAIssue] = Field(default_factory=list)
    by_category_counts: dict[str, int] = Field(default_factory=dict)
    summary_vi: str


_SEVERITY_PENALTY: dict[str, float] = {
    "CRITICAL": 1.4,
    "HIGH": 0.75,
    "MEDIUM": 0.35,
    "LOW": 0.12,
}


def evaluate_episode_structured_qa(
    *,
    episode_id: str,
    shots: list[dict[str, Any]],
    dag_graph: dict[str, Any] | None,
    dag_node_outputs: dict[str, Any] | None,
    style_guardrails: list[str] | None = None,
    fps: int = 16,
    tail_trim_sec: float = 0.3,
) -> EpisodeQAReport:
    """Chạy kiểm định có cấu trúc 6 trục trên toàn tập phim (0% hardcode chủ đề)."""
    issues: list[QAIssue] = []
    nodes = list((dag_graph or {}).get("nodes") or [])
    outputs = dict(dag_node_outputs or {})

    # 1. AUDIO — kiểm tra tràn thời lượng lời dẫn so với clip khả dụng
    if shots:
        timing = compute_audio_first_shot_timings(shots, fps=fps, tail_trim_sec=tail_trim_sec)
        for item in timing["per_shot"]:
            if item["is_overflow"] and item["overflow_warning_vi"]:
                issues.append(
                    QAIssue(
                        category="AUDIO",
                        severity="HIGH",
                        confidence=0.95,
                        shot_index=int(item["shot_index"]),
                        code="NARRATION_OVERFLOW",
                        description_vi=str(item["overflow_warning_vi"]),
                        suggested_action="ADJUST_AUDIO_TIMING",
                    )
                )

    # 2. CULTURAL — kiểm tra negative prompt & rò rỉ từ khóa cấm vào positive prompt
    guardrail_terms = [str(g).strip().lower() for g in (style_guardrails or []) if str(g).strip()]
    for shot in shots:
        s_idx = int(shot.get("shot_index", 1))
        neg_p = str(shot.get("compiled_negative_prompt") or "").strip()
        pos_img = str(shot.get("compiled_image_prompt") or "").lower()
        pos_vid = str(shot.get("compiled_video_prompt") or "").lower()
        if not neg_p:
            issues.append(
                QAIssue(
                    category="CULTURAL",
                    severity="HIGH",
                    confidence=0.96,
                    shot_index=s_idx,
                    code="MISSING_NEGATIVE_GUARDRAIL",
                    description_vi=f"Cảnh {s_idx}: chưa có Negative Prompt phòng ngừa sai lệch văn hóa/bối cảnh.",
                    suggested_action="UPDATE_ONTOLOGY",
                )
            )
        for g_term in guardrail_terms:
            if len(g_term) >= 3 and (g_term in pos_img or g_term in pos_vid):
                issues.append(
                    QAIssue(
                        category="CULTURAL",
                        severity="CRITICAL",
                        confidence=0.9,
                        shot_index=s_idx,
                        code="GUARDRAIL_TERM_IN_POSITIVE",
                        description_vi=(
                            f"Cảnh {s_idx}: từ khóa cấm '{g_term}' xuất hiện trong Prompt chính."
                        ),
                        suggested_action="REGENERATE_KEYFRAME",
                    )
                )
                break

    # 3. TEMPORAL — Continuity Bible & Hook 3 giây đầu
    director_out = next(
        (v for v in outputs.values() if isinstance(v, dict) and v.get("node_type") == "ai_director"),
        None,
    )
    continuity = ((director_out or {}).get("outputs") or {}).get("out_shots", {}).get("continuityBible")
    if not continuity:
        issues.append(
            QAIssue(
                category="TEMPORAL",
                severity="MEDIUM",
                confidence=0.9,
                shot_index=None,
                code="MISSING_CONTINUITY_BIBLE",
                description_vi="Chưa có Continuity Bible cho tập phim. Hãy chạy lại khối AI Phân Cảnh để đồng bộ ánh sáng, đạo cụ và mô-típ.",
                suggested_action="UPDATE_ONTOLOGY",
            )
        )
    else:
        hook_warn = str(continuity.get("opening_hook_warning_vi") or "").strip()
        if hook_warn:
            issues.append(
                QAIssue(
                    category="TEMPORAL",
                    severity="MEDIUM",
                    confidence=0.82,
                    shot_index=1,
                    code="WEAK_OPENING_HOOK",
                    description_vi=hook_warn,
                    suggested_action="REGENERATE_KEYFRAME",
                )
            )

    # 4. MOTION & 5. TECHNICAL — cấu hình node gen_video / gen_audio
    vid_nodes = [n for n in nodes if isinstance(n, dict) and n.get("type") == "gen_video"]
    for vn in vid_nodes:
        vcfg = vn.get("config") or {}
        preset = str(vcfg.get("sampler_preset") or "FAST_4STEP").upper()
        high_cfg = float(vcfg.get("high_noise_cfg", 3.5 if preset in ("QUALITY_NEGATIVE_GUARD", "QUALITY_25STEP") else 1.0))
        lightx2v_default = 0.0 if preset in ("QUALITY_NEGATIVE_GUARD", "QUALITY_25STEP") else 1.0
        lightx2v_strength = float(vcfg.get("lightx2v_strength", lightx2v_default))
        steps_default = 25 if preset == "QUALITY_25STEP" else (8 if preset == "QUALITY_NEGATIVE_GUARD" else (6 if preset == "LIGHTX2V_6STEP" else 4))
        node_steps = int(vcfg.get("steps", steps_default))
        if lightx2v_strength <= 0.0 and node_steps < 12:
            issues.append(
                QAIssue(
                    category="TECHNICAL",
                    severity="HIGH",
                    confidence=0.95,
                    shot_index=None,
                    code="UNDERCONVERGED_VIDEO_STEPS",
                    description_vi=(
                        f"Khối '{vn.get('label_vi') or vn.get('id')}' đã tắt LightX2V nhưng chỉ chạy {node_steps} bước "
                        "(dưới 12 bước gây mềm/nhòe hậu cảnh). Khuyến nghị dùng QUALITY_25STEP (25 bước) hoặc LIGHTX2V_6STEP (4–6 bước)."
                    ),
                    suggested_action="ADJUST_WAN_CFG",
                )
            )
        if high_cfg <= 1.0:
            issues.append(
                QAIssue(
                    category="MOTION",
                    severity="MEDIUM",
                    confidence=0.92,
                    shot_index=None,
                    code="VIDEO_NEGATIVE_PROMPT_INACTIVE_CFG1",
                    description_vi=(
                        f"Khối '{vn.get('label_vi') or vn.get('id')}' đang dùng cfg={high_cfg:.1f}; "
                        "nhánh Negative Prompt có thể bị vô hiệu ở bước tạo video. Cân nhắc preset QUALITY_NEGATIVE_GUARD (cfg>1)."
                    ),
                    suggested_action="ADJUST_WAN_CFG",
                )
            )
        width = int(vcfg.get("width", 480))
        node_fps = int(vcfg.get("fps", fps))
        if width <= 540 or node_fps <= 16:
            issues.append(
                QAIssue(
                    category="TECHNICAL",
                    severity="LOW",
                    confidence=0.9,
                    shot_index=None,
                    code="LOW_RES_OR_LOW_FPS_OUTPUT",
                    description_vi=(
                        f"Đầu ra video đang ở mức {width}px / {node_fps}fps. "
                        "Nên bật Upscale Full HD 1080p và nội suy 32fps ở Phòng Cắt Dựng."
                    ),
                    suggested_action="ENABLE_UPSCALE_INTERPOLATION",
                )
            )

    aud_nodes = [n for n in nodes if isinstance(n, dict) and n.get("type") == "gen_audio"]
    for an in aud_nodes:
        acfg = an.get("config") or {}
        sfx_mode = str(acfg.get("sfx_mode") or "COMMERCIAL_SAFE").upper()
        if sfx_mode == "MMAUDIO_NONCOMMERCIAL":
            issues.append(
                QAIssue(
                    category="TECHNICAL",
                    severity="HIGH",
                    confidence=1.0,
                    shot_index=None,
                    code="NONCOMMERCIAL_SFX_WEIGHTS",
                    description_vi=(
                        "Đang bật MMAUDIO_NONCOMMERCIAL (weights CC-BY-NC-4.0). "
                        "Không dùng bản xuất này cho mục đích thương mại."
                    ),
                    suggested_action="ADJUST_AUDIO_TIMING",
                )
            )

    # 6. VISUAL — ảnh keyframe thiếu (chặn tuyệt đối) hoặc ref_mode img2img với denoise quá cao
    if not shots:
        issues.append(
            QAIssue(
                category="VISUAL",
                severity="CRITICAL",
                confidence=1.0,
                shot_index=None,
                code="MISSING_KEYFRAME_RENDER",
                description_vi="Tập phim chưa có phân cảnh hoặc ảnh khung hình đầu (Keyframe) nào — bị chặn qua Cổng 1.",
                suggested_action="REGENERATE_KEYFRAME",
            )
        )
    for shot in shots:
        s_idx = int(shot.get("shot_index", 1))
        if not shot.get("selected_keyframe_render_id"):
            issues.append(
                QAIssue(
                    category="VISUAL",
                    severity="CRITICAL",
                    confidence=1.0,
                    shot_index=s_idx,
                    code="MISSING_KEYFRAME_RENDER",
                    description_vi=f"Cảnh {s_idx}: chưa có ảnh khung hình đầu (Keyframe) — bị chặn duyệt qua Cổng 1.",
                    suggested_action="REGENERATE_KEYFRAME",
                )
            )

    kf_nodes = [n for n in nodes if isinstance(n, dict) and n.get("type") == "gen_keyframe"]
    for kn in kf_nodes:
        kcfg = kn.get("config") or {}
        ref_mode = str(kcfg.get("ref_mode") or "AUTO").upper()
        ref_denoise = float(kcfg.get("ref_denoise", 0.75))
        if ref_mode == "IMG2IMG_LAYOUT" and ref_denoise >= 0.95:
            issues.append(
                QAIssue(
                    category="VISUAL",
                    severity="HIGH",
                    confidence=0.94,
                    shot_index=None,
                    code="REF_IMAGE_DENOISE_TOO_HIGH",
                    description_vi=(
                        f"Khối '{kn.get('label_vi') or kn.get('id')}' dùng IMG2IMG_LAYOUT với denoise={ref_denoise:.2f}; "
                        "ảnh Ref gần như mất tác dụng. Nên hạ denoise <= 0.80 hoặc chuyển sang STYLE_COLOR_ANCHOR."
                    ),
                    suggested_action="REGENERATE_KEYFRAME",
                )
            )

    counts: dict[str, int] = {
        "VISUAL": 0,
        "CULTURAL": 0,
        "TEMPORAL": 0,
        "MOTION": 0,
        "AUDIO": 0,
        "TECHNICAL": 0,
    }
    penalty = 0.0
    for iss in issues:
        counts[iss.category] = counts.get(iss.category, 0) + 1
        penalty += _SEVERITY_PENALTY.get(iss.severity, 0.2)

    score = round(max(1.0, min(5.0, 5.0 - penalty)), 2)
    blocking = [i.code for i in issues if i.severity in ("CRITICAL", "HIGH")]
    pass_rec = len(blocking) == 0
    if not issues:
        summary_vi = "Tất cả 6 trục kiểm định đều đạt chuẩn — sẵn sàng duyệt và xuất bản."
    else:
        high_cnt = len(blocking)
        summary_vi = (
            f"Phát hiện {len(issues)} lưu ý ({high_cnt} mức Cao/Nghiêm trọng). "
            + ("Khuyến nghị xử lý trước khi xuất bản." if high_cnt > 0 else "Có thể tiếp tục duyệt hoặc tinh chỉnh thêm.")
        )

    return EpisodeQAReport(
        episode_id=episode_id,
        overall_score=score,
        pass_recommended=pass_rec,
        blocking_issues=blocking,
        issues=issues,
        by_category_counts=counts,
        summary_vi=summary_vi,
    )
