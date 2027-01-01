"""Danh mục 5 Cổng Định Kiểu Màu (Typed Ports) & 9 Khối Sáng Tạo Chuẩn (Rule 02 & docs/03)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

PortType = Literal["text", "style", "image", "video", "audio"]
NodeType = Literal[
    "script",
    "stylepack",
    "ref_image",
    "prompt_card",
    "ai_director",
    "gen_keyframe",
    "gen_video",
    "lip_sync",
    "shot_qa",
    "cinematic_edit",
    "gen_audio",
    "post_export",
    "episode_qa",
]
NodeStatus = Literal["IDLE", "RUNNING", "DONE", "STALE", "ERROR"]
PhaseGroup = Literal["P0_LLM", "P1_IMAGE", "P2_VIDEO", "P3_AUDIO", "P4_FFMPEG"]
GraphTemplateId = Literal["fast_8", "cinematic_11", "lipsync_12"]

GRAPH_TEMPLATES: dict[GraphTemplateId, dict[str, Any]] = {
    "fast_8": {
        "id": "fast_8",
        "label_vi": "Nhanh (8 khối cơ bản)",
        "description_vi": "Luồng gọn 8 khối cho bản nháp nhanh, không QA tự động & không Lip-Sync.",
        "node_count": 8,
    },
    "cinematic_11": {
        "id": "cinematic_11",
        "label_vi": "Điện ảnh V7 + Audio-First + QA (11 khối)",
        "description_vi": "Chuẩn V7: Giọng đọc trước để khớp frame, ảnh 928×1664, video 720p 6-step, QA từng cảnh & toàn tập.",
        "node_count": 11,
    },
    "lipsync_12": {
        "id": "lipsync_12",
        "label_vi": "Thoại & Lip-Sync InfiniteTalk V7 (12 khối)",
        "description_vi": "Đầy đủ Điện ảnh V7 + khối Khớp Khẩu Hình InfiniteTalk cho tập có nhân vật thoại trên hình.",
        "node_count": 12,
    },
}

PORT_TYPE_COLORS: dict[PortType, dict[str, str]] = {
    "text": {"hex": "#a855f7", "label_vi": "Kịch bản / Prompt / Lời dẫn"},
    "style": {"hex": "#10b981", "label_vi": "Gói Phong Cách (Style Pack)"},
    "image": {"hex": "#3b82f6", "label_vi": "Ảnh Mẫu / Ảnh Khung Hình"},
    "video": {"hex": "#f97316", "label_vi": "Video Clip (MP4)"},
    "audio": {"hex": "#eab308", "label_vi": "Giọng đọc & Âm thanh 3 Lớp"},
}

PHASE_ORDER: dict[PhaseGroup, int] = {
    "P0_LLM": 0,
    "P1_IMAGE": 1,
    "P2_VIDEO": 2,
    "P3_AUDIO": 3,
    "P4_FFMPEG": 4,
}


class PortSpec(BaseModel):
    handle: str
    port_type: PortType
    label_vi: str
    required: bool = False
    allow_multiple: bool = False
    data_kind: str = "any"
    accepted_data_kinds: list[str] = Field(default_factory=list)


class NodeCatalogItem(BaseModel):
    node_type: NodeType
    category_vi: str
    label_vi: str
    phase_group: PhaseGroup
    inputs: list[PortSpec] = Field(default_factory=list)
    outputs: list[PortSpec] = Field(default_factory=list)


NODE_CATALOG: dict[NodeType, NodeCatalogItem] = {
    "script": NodeCatalogItem(
        node_type="script",
        category_vi="Đầu vào",
        label_vi="Kịch Bản Tập",
        phase_group="P0_LLM",
        inputs=[],
        outputs=[
            PortSpec(
                handle="out_script",
                port_type="text",
                label_vi="Kịch bản đầu ra",
                data_kind="script",
            ),
        ],
    ),
    "stylepack": NodeCatalogItem(
        node_type="stylepack",
        category_vi="Đầu vào",
        label_vi="Gói Phong Cách VN",
        phase_group="P0_LLM",
        inputs=[],
        outputs=[
            PortSpec(handle="out_style", port_type="style", label_vi="Gói Phong Cách"),
        ],
    ),
    "ref_image": NodeCatalogItem(
        node_type="ref_image",
        category_vi="Đầu vào",
        label_vi="Ảnh Mẫu (Ref)",
        phase_group="P0_LLM",
        inputs=[],
        outputs=[
            PortSpec(handle="out_img", port_type="image", label_vi="Ảnh Mẫu"),
        ],
    ),
    "prompt_card": NodeCatalogItem(
        node_type="prompt_card",
        category_vi="Đầu vào",
        label_vi="Thẻ Prompt / Góc Máy",
        phase_group="P0_LLM",
        inputs=[],
        outputs=[
            PortSpec(
                handle="out_prompt",
                port_type="text",
                label_vi="Ghi chú đạo diễn",
                data_kind="prompt",
            ),
        ],
    ),
    "ai_director": NodeCatalogItem(
        node_type="ai_director",
        category_vi="Xử lý AI",
        label_vi="AI Phân Cảnh",
        phase_group="P0_LLM",
        inputs=[
            PortSpec(
                handle="in_script",
                port_type="text",
                label_vi="Kịch bản tập",
                required=True,
            ),
            PortSpec(
                handle="in_style",
                port_type="style",
                label_vi="Gói Phong Cách",
                required=True,
            ),
            PortSpec(
                handle="in_extra",
                port_type="text",
                label_vi="Ghi chú góc máy bổ sung",
                required=False,
            ),
        ],
        outputs=[
            PortSpec(
                handle="out_shots",
                port_type="text",
                label_vi="Phân cảnh & Prompt",
                data_kind="shots",
            ),
            PortSpec(
                handle="out_narration",
                port_type="text",
                label_vi="Lời dẫn tiếng Việt",
                data_kind="narration",
            ),
        ],
    ),
    "gen_keyframe": NodeCatalogItem(
        node_type="gen_keyframe",
        category_vi="Xử lý AI",
        label_vi="Tạo Ảnh Khung Hình",
        phase_group="P1_IMAGE",
        inputs=[
            PortSpec(
                handle="in_prompt",
                port_type="text",
                label_vi="Prompt phân cảnh",
                required=True,
                data_kind="shots",
                accepted_data_kinds=["shots", "prompt"],
            ),
            PortSpec(
                handle="in_style",
                port_type="style",
                label_vi="Gói Phong Cách",
                required=False,
            ),
            PortSpec(
                handle="in_ref",
                port_type="image",
                label_vi="Ảnh Mẫu tham chiếu",
                required=False,
            ),
        ],
        outputs=[
            PortSpec(handle="out_kf", port_type="image", label_vi="Ảnh Khung Hình Đầu"),
        ],
    ),
    "gen_video": NodeCatalogItem(
        node_type="gen_video",
        category_vi="Xử lý AI",
        label_vi="Quay Video AI",
        phase_group="P2_VIDEO",
        inputs=[
            PortSpec(
                handle="in_kf",
                port_type="image",
                label_vi="Ảnh Khung Hình Đầu",
                required=True,
            ),
            PortSpec(
                handle="in_prompt",
                port_type="text",
                label_vi="Prompt chuyển động",
                required=False,
                data_kind="shots",
                accepted_data_kinds=["shots", "prompt"],
            ),
            PortSpec(
                handle="in_style",
                port_type="style",
                label_vi="Gói Phong Cách",
                required=False,
            ),
            PortSpec(
                handle="in_aud",
                port_type="audio",
                label_vi="Giọng đọc (Audio-First)",
                required=False,
            ),
        ],
        outputs=[
            PortSpec(handle="out_vid", port_type="video", label_vi="Video Clip AI"),
        ],
    ),
    "gen_audio": NodeCatalogItem(
        node_type="gen_audio",
        category_vi="Xử lý AI",
        label_vi="Giọng Đọc & Âm Thanh",
        phase_group="P3_AUDIO",
        inputs=[
            PortSpec(
                handle="in_text",
                port_type="text",
                label_vi="Lời dẫn & Gợi ý tiếng động",
                required=True,
                data_kind="narration",
                accepted_data_kinds=["narration", "shots", "prompt", "script"],
            ),
            PortSpec(
                handle="in_vid",
                port_type="video",
                label_vi="Video để khớp tiếng động",
                required=False,
                allow_multiple=True,
            ),
            PortSpec(
                handle="in_style",
                port_type="style",
                label_vi="Gói Phong Cách (Giọng đọc)",
                required=False,
            ),
        ],
        outputs=[
            PortSpec(handle="out_aud", port_type="audio", label_vi="Âm thanh 3 lớp & Phụ đề"),
        ],
    ),
    "lip_sync": NodeCatalogItem(
        node_type="lip_sync",
        category_vi="Xử lý AI",
        label_vi="Khớp Khẩu Hình (Lip-Sync)",
        phase_group="P3_AUDIO",
        inputs=[
            PortSpec(
                handle="in_vid",
                port_type="video",
                label_vi="Video Clip AI gốc",
                required=True,
                allow_multiple=True,
            ),
            PortSpec(
                handle="in_aud",
                port_type="audio",
                label_vi="Audio thoại đã chốt giọng",
                required=True,
            ),
            PortSpec(
                handle="in_prompt",
                port_type="text",
                label_vi="Phân cảnh & cờ lip_sync_required",
                required=False,
                data_kind="shots",
                accepted_data_kinds=["shots", "prompt"],
            ),
            PortSpec(
                handle="in_ref",
                port_type="image",
                label_vi="Ảnh tham chiếu khuôn mặt",
                required=False,
            ),
        ],
        outputs=[
            PortSpec(handle="out_vid", port_type="video", label_vi="Video đã khớp khẩu hình"),
        ],
    ),
    "shot_qa": NodeCatalogItem(
        node_type="shot_qa",
        category_vi="Kiểm định QA",
        label_vi="Kiểm Định Từng Cảnh (QA)",
        phase_group="P2_VIDEO",
        inputs=[
            PortSpec(
                handle="in_vid",
                port_type="video",
                label_vi="Video Clip AI cần kiểm định",
                required=True,
                allow_multiple=True,
            ),
            PortSpec(
                handle="in_prompt",
                port_type="text",
                label_vi="Thông tin phân cảnh & Continuity",
                required=False,
                data_kind="shots",
                accepted_data_kinds=["shots", "prompt"],
            ),
        ],
        outputs=[
            PortSpec(handle="out_vid", port_type="video", label_vi="Clip đã qua QA"),
            PortSpec(
                handle="out_qa",
                port_type="text",
                label_vi="Báo cáo QA từng cảnh",
                data_kind="qa_report",
            ),
        ],
    ),
    "cinematic_edit": NodeCatalogItem(
        node_type="cinematic_edit",
        category_vi="Dựng phim",
        label_vi="Dựng Điện Ảnh",
        phase_group="P4_FFMPEG",
        inputs=[
            PortSpec(
                handle="in_vid",
                port_type="video",
                label_vi="Video Clip AI",
                required=True,
                allow_multiple=True,
            ),
            PortSpec(
                handle="in_prompt",
                port_type="text",
                label_vi="Siêu dữ liệu phân cảnh",
                required=False,
                data_kind="shots",
                accepted_data_kinds=["shots", "prompt"],
            ),
            PortSpec(
                handle="in_aud",
                port_type="audio",
                label_vi="Âm thanh & thời lượng thoại",
                required=False,
                allow_multiple=True,
            ),
        ],
        outputs=[
            PortSpec(handle="out_vid", port_type="video", label_vi="Kế hoạch cắt dựng & Clips"),
            PortSpec(
                handle="out_edit_plan",
                port_type="text",
                label_vi="Cinematic Edit Plan",
                data_kind="edit_plan",
            ),
        ],
    ),
    "post_export": NodeCatalogItem(
        node_type="post_export",
        category_vi="Xuất phim",
        label_vi="Ghép Phim & Xuất MP4",
        phase_group="P4_FFMPEG",
        inputs=[
            PortSpec(
                handle="in_vid",
                port_type="video",
                label_vi="Luồng Video (hỗ trợ gộp nhiều nhánh)",
                required=True,
                allow_multiple=True,
            ),
            PortSpec(
                handle="in_aud",
                port_type="audio",
                label_vi="Âm thanh & Phụ đề",
                required=False,
                allow_multiple=True,
            ),
            PortSpec(
                handle="in_style",
                port_type="style",
                label_vi="LUT màu & Hạt phim",
                required=False,
            ),
        ],
        outputs=[
            PortSpec(handle="out_vid", port_type="video", label_vi="Video MP4 đã xuất"),
        ],
    ),
    "episode_qa": NodeCatalogItem(
        node_type="episode_qa",
        category_vi="Kiểm định QA",
        label_vi="Kiểm Định Toàn Tập (QA)",
        phase_group="P4_FFMPEG",
        inputs=[
            PortSpec(
                handle="in_vid",
                port_type="video",
                label_vi="Video thành phẩm hoặc Clips",
                required=True,
                allow_multiple=True,
            ),
            PortSpec(
                handle="in_prompt",
                port_type="text",
                label_vi="Thông tin phân cảnh",
                required=False,
                data_kind="shots",
                accepted_data_kinds=["shots", "prompt"],
            ),
            PortSpec(
                handle="in_aud",
                port_type="audio",
                label_vi="Âm thanh & Phụ đề",
                required=False,
                allow_multiple=True,
            ),
            PortSpec(
                handle="in_edit_plan",
                port_type="text",
                label_vi="Kế hoạch dựng / Báo cáo QA cảnh",
                required=False,
                data_kind="edit_plan",
                accepted_data_kinds=["edit_plan", "qa_report", "shots"],
            ),
        ],
        outputs=[
            PortSpec(
                handle="out_qa",
                port_type="text",
                label_vi="Báo cáo QA toàn tập",
                data_kind="qa_report",
            ),
        ],
    ),
}


def build_default_episode_graph(
    *,
    episode_title_vi: str,
    raw_script_vi: str,
    style_pack_version_id: str,
    include_cinematic_qa: bool = False,
    include_lip_sync: bool = False,
) -> dict[str, Any]:
    """Sinh đồ thị 8 khối chuẩn (hoặc 11 khối khi include_cinematic_qa=True) cho tập phim mới."""
    graph: dict[str, Any] = {
        "nodes": [
            {
                "id": "node_script",
                "type": "script",
                "label_vi": "Kịch Bản Tập",
                "position": {"x": 60, "y": 80},
                "config": {
                    "title_vi": episode_title_vi,
                    "raw_script_vi": raw_script_vi,
                },
            },
            {
                "id": "node_style",
                "type": "stylepack",
                "label_vi": "Gói Phong Cách VN",
                "position": {"x": 60, "y": 260},
                "config": {
                    "style_pack_version_id": style_pack_version_id,
                    "lora_strength": 0.85,
                },
            },
            {
                "id": "node_ref",
                "type": "ref_image",
                "label_vi": "Ảnh Mẫu (Ref)",
                "position": {"x": 60, "y": 440},
                "config": {"ref_r2_keys": []},
            },
            {
                "id": "node_ai_director",
                "type": "ai_director",
                "label_vi": "AI Phân Cảnh",
                "position": {"x": 380, "y": 160},
                "config": {"use_llm": False, "shot_count": 4},
            },
            {
                "id": "node_gen_kf",
                "type": "gen_keyframe",
                "label_vi": "Tạo Ảnh Khung Hình",
                "position": {"x": 700, "y": 160},
                "config": {"steps": 20, "width": 720, "height": 1280, "base_seed": 420000},
            },
            {
                "id": "node_gen_vid",
                "type": "gen_video",
                "label_vi": "Quay Video AI",
                "position": {"x": 1020, "y": 120},
                "config": {"fps": 16, "frames": 81, "width": 480, "height": 832},
            },
            {
                "id": "node_gen_aud",
                "type": "gen_audio",
                "label_vi": "Giọng Đọc & Âm Thanh",
                "position": {"x": 1020, "y": 360},
                "config": {"voice_id": "", "target_lufs": -14.0},
            },
            {
                "id": "node_post_export",
                "type": "post_export",
                "label_vi": "Ghép Phim & Xuất MP4",
                "position": {"x": 1360, "y": 220},
                "config": {"export_mode": "MASTER_RENDER", "tail_trim_sec": 0.3},
            },
        ],
        "edges": [
            {
                "id": "e_script_dir",
                "source": "node_script",
                "sourceHandle": "out_script",
                "target": "node_ai_director",
                "targetHandle": "in_script",
                "portType": "text",
            },
            {
                "id": "e_style_dir",
                "source": "node_style",
                "sourceHandle": "out_style",
                "target": "node_ai_director",
                "targetHandle": "in_style",
                "portType": "style",
            },
            {
                "id": "e_dir_kf",
                "source": "node_ai_director",
                "sourceHandle": "out_shots",
                "target": "node_gen_kf",
                "targetHandle": "in_prompt",
                "portType": "text",
            },
            {
                "id": "e_style_kf",
                "source": "node_style",
                "sourceHandle": "out_style",
                "target": "node_gen_kf",
                "targetHandle": "in_style",
                "portType": "style",
            },
            {
                "id": "e_ref_kf",
                "source": "node_ref",
                "sourceHandle": "out_img",
                "target": "node_gen_kf",
                "targetHandle": "in_ref",
                "portType": "image",
            },
            {
                "id": "e_kf_vid",
                "source": "node_gen_kf",
                "sourceHandle": "out_kf",
                "target": "node_gen_vid",
                "targetHandle": "in_kf",
                "portType": "image",
            },
            {
                "id": "e_dir_vid",
                "source": "node_ai_director",
                "sourceHandle": "out_shots",
                "target": "node_gen_vid",
                "targetHandle": "in_prompt",
                "portType": "text",
            },
            {
                "id": "e_style_vid",
                "source": "node_style",
                "sourceHandle": "out_style",
                "target": "node_gen_vid",
                "targetHandle": "in_style",
                "portType": "style",
            },
            {
                "id": "e_dir_aud",
                "source": "node_ai_director",
                "sourceHandle": "out_narration",
                "target": "node_gen_aud",
                "targetHandle": "in_text",
                "portType": "text",
            },
            {
                "id": "e_vid_aud",
                "source": "node_gen_vid",
                "sourceHandle": "out_vid",
                "target": "node_gen_aud",
                "targetHandle": "in_vid",
                "portType": "video",
            },
            {
                "id": "e_vid_exp",
                "source": "node_gen_vid",
                "sourceHandle": "out_vid",
                "target": "node_post_export",
                "targetHandle": "in_vid",
                "portType": "video",
            },
            {
                "id": "e_aud_exp",
                "source": "node_gen_aud",
                "sourceHandle": "out_aud",
                "target": "node_post_export",
                "targetHandle": "in_aud",
                "portType": "audio",
            },
            {
                "id": "e_style_aud",
                "source": "node_style",
                "sourceHandle": "out_style",
                "target": "node_gen_aud",
                "targetHandle": "in_style",
                "portType": "style",
            },
            {
                "id": "e_style_exp",
                "source": "node_style",
                "sourceHandle": "out_style",
                "target": "node_post_export",
                "targetHandle": "in_style",
                "portType": "style",
            },
        ],
    }
    if not include_cinematic_qa and not include_lip_sync:
        return graph

    if include_lip_sync:
        graph["nodes"].append(
            {
                "id": "node_lip_sync",
                "type": "lip_sync",
                "label_vi": "Khớp Khẩu Hình (Lip-Sync)",
                "position": {"x": 1180, "y": 120},
                "config": {
                    "model_name": "infinitetalk_480p_lightx2v",
                    "audio_scale": 0.88,
                    "audio_lead_delay_sec": 0.25,
                },
            }
        )
        graph["edges"].extend(
            [
                {
                    "id": "e_vid_lipsync",
                    "source": "node_gen_vid",
                    "sourceHandle": "out_vid",
                    "target": "node_lip_sync",
                    "targetHandle": "in_vid",
                    "portType": "video",
                },
                {
                    "id": "e_aud_lipsync",
                    "source": "node_gen_aud",
                    "sourceHandle": "out_aud",
                    "target": "node_lip_sync",
                    "targetHandle": "in_aud",
                    "portType": "audio",
                },
                {
                    "id": "e_dir_lipsync",
                    "source": "node_ai_director",
                    "sourceHandle": "out_shots",
                    "target": "node_lip_sync",
                    "targetHandle": "in_prompt",
                    "portType": "text",
                },
                {
                    "id": "e_ref_lipsync",
                    "source": "node_ref",
                    "sourceHandle": "out_img",
                    "target": "node_lip_sync",
                    "targetHandle": "in_ref",
                    "portType": "image",
                },
            ]
        )

    if not include_cinematic_qa:
        graph["edges"] = [e for e in graph["edges"] if e["id"] != "e_vid_exp"]
        graph["edges"].append(
            {
                "id": "e_lipsync_exp",
                "source": "node_lip_sync",
                "sourceHandle": "out_vid",
                "target": "node_post_export",
                "targetHandle": "in_vid",
                "portType": "video",
            }
        )
        return graph

    # Mở rộng thành pipeline 11/12 khối: gen_video -> [lip_sync ->] shot_qa -> cinematic_edit -> post_export -> episode_qa
    vid_upstream_id = "node_lip_sync" if include_lip_sync else "node_gen_vid"
    graph["nodes"].extend(
        [
            {
                "id": "node_shot_qa",
                "type": "shot_qa",
                "label_vi": "Kiểm Định Từng Cảnh (QA)",
                "position": {"x": 1440 if include_lip_sync else 1240, "y": 120},
                "config": {"fail_on_shot_error": True},
            },
            {
                "id": "node_cinematic_edit",
                "type": "cinematic_edit",
                "label_vi": "Dựng Điện Ảnh",
                "position": {"x": 1720 if include_lip_sync else 1520, "y": 120},
                "config": {"ending_breath_sec": 0.9, "ending_fade_out_sec": 0.35},
            },
            {
                "id": "node_episode_qa",
                "type": "episode_qa",
                "label_vi": "Kiểm Định Toàn Tập (QA)",
                "position": {"x": 2280 if include_lip_sync else 2080, "y": 220},
                "config": {},
            },
        ]
    )
    for n in graph["nodes"]:
        if n["id"] == "node_post_export":
            n["position"] = {"x": 2000 if include_lip_sync else 1800, "y": 220}

    graph["edges"] = [e for e in graph["edges"] if e["id"] != "e_vid_exp"]
    graph["edges"].extend(
        [
            {
                "id": "e_vid_shotqa",
                "source": vid_upstream_id,
                "sourceHandle": "out_vid",
                "target": "node_shot_qa",
                "targetHandle": "in_vid",
                "portType": "video",
            },
            {
                "id": "e_dir_shotqa",
                "source": "node_ai_director",
                "sourceHandle": "out_shots",
                "target": "node_shot_qa",
                "targetHandle": "in_prompt",
                "portType": "text",
            },
            {
                "id": "e_shotqa_edit",
                "source": "node_shot_qa",
                "sourceHandle": "out_vid",
                "target": "node_cinematic_edit",
                "targetHandle": "in_vid",
                "portType": "video",
            },
            {
                "id": "e_dir_edit",
                "source": "node_ai_director",
                "sourceHandle": "out_shots",
                "target": "node_cinematic_edit",
                "targetHandle": "in_prompt",
                "portType": "text",
            },
            {
                "id": "e_aud_edit",
                "source": "node_gen_aud",
                "sourceHandle": "out_aud",
                "target": "node_cinematic_edit",
                "targetHandle": "in_aud",
                "portType": "audio",
            },
            {
                "id": "e_edit_exp",
                "source": "node_cinematic_edit",
                "sourceHandle": "out_vid",
                "target": "node_post_export",
                "targetHandle": "in_vid",
                "portType": "video",
            },
            {
                "id": "e_exp_epqa",
                "source": "node_post_export",
                "sourceHandle": "out_vid",
                "target": "node_episode_qa",
                "targetHandle": "in_vid",
                "portType": "video",
            },
            {
                "id": "e_dir_epqa",
                "source": "node_ai_director",
                "sourceHandle": "out_shots",
                "target": "node_episode_qa",
                "targetHandle": "in_prompt",
                "portType": "text",
            },
            {
                "id": "e_aud_epqa",
                "source": "node_gen_aud",
                "sourceHandle": "out_aud",
                "target": "node_episode_qa",
                "targetHandle": "in_aud",
                "portType": "audio",
            },
            {
                "id": "e_edit_epqa",
                "source": "node_cinematic_edit",
                "sourceHandle": "out_edit_plan",
                "target": "node_episode_qa",
                "targetHandle": "in_edit_plan",
                "portType": "text",
            },
        ]
    )
    return graph


def build_cinematic_qa_episode_graph(
    *,
    episode_title_vi: str,
    raw_script_vi: str,
    style_pack_version_id: str,
    include_lip_sync: bool = False,
) -> dict[str, Any]:
    """Sinh đồ thị 11/12 khối tích hợp đầy đủ Lip-Sync (tùy chọn), Shot QA, Dựng Điện Ảnh & Episode QA."""
    return build_default_episode_graph(
        episode_title_vi=episode_title_vi,
        raw_script_vi=raw_script_vi,
        style_pack_version_id=style_pack_version_id,
        include_cinematic_qa=True,
        include_lip_sync=include_lip_sync,
    )


def build_episode_graph_from_template(
    template_id: GraphTemplateId,
    *,
    episode_title_vi: str,
    raw_script_vi: str,
    style_pack_version_id: str,
    ref_r2_keys: list[str] | None = None,
    voice_id: str = "",
) -> dict[str, Any]:
    """Sinh đồ thị theo 1 trong 3 mẫu chuẩn (fast_8, cinematic_11, lipsync_12) với tọa độ không chồng thẻ."""
    clean_refs = [str(k).strip() for k in (ref_r2_keys or []) if str(k).strip()]
    if template_id == "fast_8":
        graph = build_default_episode_graph(
            episode_title_vi=episode_title_vi,
            raw_script_vi=raw_script_vi,
            style_pack_version_id=style_pack_version_id,
        )
        for n in graph["nodes"]:
            if n["id"] == "node_ref" and clean_refs:
                n["config"]["ref_r2_keys"] = clean_refs
            elif n["id"] == "node_gen_aud" and voice_id:
                n["config"]["voice_id"] = voice_id
        return graph

    include_lip_sync = template_id == "lipsync_12"
    graph = build_default_episode_graph(
        episode_title_vi=episode_title_vi,
        raw_script_vi=raw_script_vi,
        style_pack_version_id=style_pack_version_id,
        include_cinematic_qa=True,
        include_lip_sync=include_lip_sync,
    )

    # Chuyển sang dây Audio-First: cắt dây ngược gen_video -> gen_audio, nối gen_audio -> gen_video.in_aud
    graph["edges"] = [e for e in graph["edges"] if e["id"] != "e_vid_aud"]
    graph["edges"].append(
        {
            "id": "e_aud_vid_first",
            "source": "node_gen_aud",
            "sourceHandle": "out_aud",
            "target": "node_gen_vid",
            "targetHandle": "in_aud",
            "portType": "audio",
        }
    )

    # Nâng cấp cấu hình mặc định chuẩn sản xuất V7 & tọa độ thoáng (thẻ rộng ~360px)
    layout_map: dict[str, dict[str, int]] = {
        "node_script": {"x": 40, "y": 40},
        "node_style": {"x": 40, "y": 360},
        "node_ref": {"x": 40, "y": 680},
        "node_ai_director": {"x": 480, "y": 220},
        "node_gen_aud": {"x": 920, "y": 540},
        "node_gen_kf": {"x": 920, "y": 100},
        "node_gen_vid": {"x": 1360, "y": 180},
        "node_lip_sync": {"x": 1800, "y": 180},
        "node_shot_qa": {"x": 2240 if include_lip_sync else 1800, "y": 180},
        "node_cinematic_edit": {"x": 2680 if include_lip_sync else 2240, "y": 180},
        "node_post_export": {"x": 3120 if include_lip_sync else 2680, "y": 300},
        "node_episode_qa": {"x": 3560 if include_lip_sync else 3120, "y": 300},
    }

    for n in graph["nodes"]:
        nid = n["id"]
        if nid in layout_map:
            n["position"] = layout_map[nid]
        cfg = n.setdefault("config", {})
        if nid == "node_ref" and clean_refs:
            cfg["ref_r2_keys"] = clean_refs
        elif nid == "node_gen_kf":
            cfg.update(
                {
                    "width": 928,
                    "height": 1664,
                    "steps": 20,
                    "ref_mode": "STYLE_COLOR_ANCHOR",
                }
            )
        elif nid == "node_gen_vid":
            cfg.update(
                {
                    "width": 720,
                    "height": 1280,
                    "fps": 16,
                    "frames": 73,
                    "video_preset": "LIGHTX2V_6STEP",
                    "audio_first_auto_fit": True,
                }
            )
        elif nid == "node_gen_aud":
            cfg.update(
                {
                    "voice_id": voice_id,
                    "sfx_mode": "COMMERCIAL_SAFE",
                    "target_lufs": -14.0,
                }
            )
        elif nid == "node_cinematic_edit":
            cfg.update(
                {
                    "ending_breath_sec": 1.6,
                    "ending_fade_out_sec": 0.6,
                }
            )
        elif nid == "node_post_export":
            cfg.update(
                {
                    "export_mode": "MASTER_RENDER",
                    "tail_trim_sec": 0.0,
                }
            )

    return graph
