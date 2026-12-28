"""Tests kiểm định lõi DAG Dataflow: 5 màu cổng, chống cycle, Fan-In, input_hash & STALE BFS."""

from __future__ import annotations

import copy

import pytest

from apps.api.modules.dag_engine.catalog import build_default_episode_graph
from apps.api.modules.dag_engine.validator import (
    DAGValidationError,
    MissingRequiredPortError,
    check_required_inputs_for_node,
    compute_node_input_hash,
    get_phase_grouped_topological_order,
    parse_and_validate_graph,
    propagate_stale_bfs,
)


def _sample_graph() -> dict:
    return build_default_episode_graph(
        episode_title_vi="Tập kiểm thử 20s",
        raw_script_vi="Cảnh toàn sương sớm, đạo cụ cổ điển.",
        style_pack_version_id="ver-001",
    )


def test_default_graph_validates_and_groups_by_gpu_phase() -> None:
    graph = parse_and_validate_graph(_sample_graph())
    order = get_phase_grouped_topological_order(graph)
    assert len(order) == 8
    # P0_LLM (script, stylepack, ref_image, ai_director) phải chạy trước P1_IMAGE (gen_keyframe)
    assert order.index("node_ai_director") < order.index("node_gen_kf")
    assert order.index("node_gen_kf") < order.index("node_gen_vid")
    assert order.index("node_gen_vid") < order.index("node_post_export")
    assert order.index("node_gen_aud") < order.index("node_post_export")


def test_rejects_mismatched_port_color_self_loop_and_cycle() -> None:
    # 1. Sai kiểu cổng màu (style -> text)
    bad_color = _sample_graph()
    bad_color["edges"][0]["source"] = "node_style"
    bad_color["edges"][0]["sourceHandle"] = "out_style"
    with pytest.raises(DAGValidationError, match="Sai kiểu cổng màu"):
        parse_and_validate_graph(bad_color)

    # 2. Tự nối vào chính mình
    self_loop = {
        "nodes": [{"id": "n1", "type": "ai_director", "position": {"x": 0, "y": 0}}],
        "edges": [
            {
                "id": "e_self",
                "source": "n1",
                "sourceHandle": "out_shots",
                "target": "n1",
                "targetHandle": "in_script",
                "portType": "text",
            }
        ],
    }
    with pytest.raises(DAGValidationError, match="quay lại chính nó"):
        parse_and_validate_graph(self_loop)

    # 3. Chu trình vòng tròn (n1 -> n2 -> n1)
    cyclic = {
        "nodes": [
            {"id": "n1", "type": "ai_director", "position": {"x": 0, "y": 0}},
            {"id": "n2", "type": "ai_director", "position": {"x": 200, "y": 0}},
        ],
        "edges": [
            {
                "id": "e1",
                "source": "n1",
                "sourceHandle": "out_shots",
                "target": "n2",
                "targetHandle": "in_script",
                "portType": "text",
            },
            {
                "id": "e2",
                "source": "n2",
                "sourceHandle": "out_shots",
                "target": "n1",
                "targetHandle": "in_script",
                "portType": "text",
            },
        ],
    }
    with pytest.raises(DAGValidationError, match="cycle"):
        parse_and_validate_graph(cyclic)


def test_supports_parallel_fan_in_on_post_export_video_port() -> None:
    fan_in_graph = {
        "nodes": [
            {"id": "p1", "type": "prompt_card", "position": {"x": 0, "y": 0}},
            {"id": "p2", "type": "prompt_card", "position": {"x": 0, "y": 200}},
            {"id": "kf1", "type": "gen_keyframe", "position": {"x": 200, "y": 0}},
            {"id": "kf2", "type": "gen_keyframe", "position": {"x": 200, "y": 200}},
            {"id": "v1", "type": "gen_video", "position": {"x": 400, "y": 0}},
            {"id": "v2", "type": "gen_video", "position": {"x": 400, "y": 200}},
            {"id": "exp", "type": "post_export", "position": {"x": 650, "y": 100}},
        ],
        "edges": [
            {"id": "e1", "source": "p1", "sourceHandle": "out_prompt", "target": "kf1", "targetHandle": "in_prompt", "portType": "text"},
            {"id": "e2", "source": "p2", "sourceHandle": "out_prompt", "target": "kf2", "targetHandle": "in_prompt", "portType": "text"},
            {"id": "e3", "source": "kf1", "sourceHandle": "out_kf", "target": "v1", "targetHandle": "in_kf", "portType": "image"},
            {"id": "e4", "source": "kf2", "sourceHandle": "out_kf", "target": "v2", "targetHandle": "in_kf", "portType": "image"},
            {"id": "e5", "source": "v1", "sourceHandle": "out_vid", "target": "exp", "targetHandle": "in_vid", "portType": "video"},
            {"id": "e6", "source": "v2", "sourceHandle": "out_vid", "target": "exp", "targetHandle": "in_vid", "portType": "video"},
        ],
    }
    graph = parse_and_validate_graph(fan_in_graph)
    order = get_phase_grouped_topological_order(graph)
    # Gom pha GPU: cả kf1 & kf2 (P1_IMAGE) chạy trước v1 & v2 (P2_VIDEO), và exp (P4_FFMPEG) chạy cuối
    assert max(order.index("kf1"), order.index("kf2")) < min(order.index("v1"), order.index("v2"))
    assert order[-1] == "exp"


def test_missing_required_port_raises_vietnamese_error() -> None:
    raw = _sample_graph()
    raw["edges"] = [e for e in raw["edges"] if not (e["target"] == "node_ai_director" and e["targetHandle"] == "in_script")]
    graph = parse_and_validate_graph(raw)
    with pytest.raises(MissingRequiredPortError) as exc_info:
        check_required_inputs_for_node(graph, "node_ai_director")
    assert exc_info.value.node_id == "node_ai_director"
    assert exc_info.value.handle == "in_script"
    assert "thiếu dây nối bắt buộc" in exc_info.value.message_vi.lower()


def test_stale_bfs_propagates_downstream_and_preserves_unaffected_nodes() -> None:
    old_raw = _sample_graph()
    new_raw = copy.deepcopy(old_raw)
    # Đổi config của node_gen_kf -> node_gen_kf, node_gen_vid, node_gen_aud, node_post_export phải STALE
    # còn node_script, node_style, node_ref, node_ai_director giữ nguyên DONE
    for n in new_raw["nodes"]:
        if n["id"] == "node_gen_kf":
            n["config"]["base_seed"] = 99999999

    current_outputs = {
        n["id"]: {"status": "DONE", "input_hash": f"hash_{n['id']}", "outputs": {}}
        for n in old_raw["nodes"]
    }
    new_graph = parse_and_validate_graph(new_raw)
    updated, stale_ids = propagate_stale_bfs(old_raw, new_graph, current_outputs)

    assert set(stale_ids) == {"node_gen_kf", "node_gen_vid", "node_gen_aud", "node_post_export"}
    for unaffected in ("node_script", "node_style", "node_ref", "node_ai_director"):
        assert updated[unaffected]["status"] == "DONE"
    for affected in stale_ids:
        assert updated[affected]["status"] == "STALE"

    # Kiểm tra input_hash thay đổi khi đổi config
    kf_old = next(n for n in parse_and_validate_graph(old_raw).nodes if n.id == "node_gen_kf")
    kf_new = next(n for n in new_graph.nodes if n.id == "node_gen_kf")
    h1 = compute_node_input_hash(kf_old, [], current_outputs)
    h2 = compute_node_input_hash(kf_new, [], current_outputs)
    assert h1 != h2
