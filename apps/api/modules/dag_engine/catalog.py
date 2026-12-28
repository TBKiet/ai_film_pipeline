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
    "gen_audio",
    "post_export",
]
NodeStatus = Literal["IDLE", "RUNNING", "DONE", "STALE", "ERROR"]
PhaseGroup = Literal["P0_LLM", "P1_IMAGE", "P2_VIDEO", "P3_AUDIO", "P4_FFMPEG"]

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
        outputs=[],
    ),
}


def build_default_episode_graph(
    *,
    episode_title_vi: str,
    raw_script_vi: str,
    style_pack_version_id: str,
) -> dict[str, Any]:
    """Sinh đồ thị 8 khối chuẩn (Mẫu 1 — Phim 20s 1 mạch gom 4 cảnh) cho tập phim mới."""
    return {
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
