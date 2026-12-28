"""Kiểm định đồ thị DAG, băm input_hash SHA-256, sắp xếp tô-pô gom pha GPU & lan truyền STALE."""

from __future__ import annotations

import copy
import hashlib
import json
from collections import deque
from typing import Any

from pydantic import BaseModel, Field

from apps.api.modules.dag_engine.catalog import (
    NODE_CATALOG,
    PHASE_ORDER,
    NodeType,
    PortSpec,
    PortType,
)


class DAGValidationError(ValueError):
    """Lỗi cấu trúc đồ thị DAG (sai kiểu màu cổng, nối vòng tròn cycle, trùng dây...)."""


class MissingRequiredPortError(ValueError):
    """Lỗi thiếu dây nối vào cổng bắt buộc khi bấm chạy khối."""

    def __init__(self, node_id: str, handle: str, message_vi: str) -> None:
        super().__init__(message_vi)
        self.node_id = node_id
        self.handle = handle
        self.message_vi = message_vi


class DAGPosition(BaseModel):
    x: float = 0.0
    y: float = 0.0


class DAGNode(BaseModel):
    id: str
    type: NodeType
    label_vi: str = ""
    position: DAGPosition = Field(default_factory=DAGPosition)
    config: dict[str, Any] = Field(default_factory=dict)


class DAGEdge(BaseModel):
    id: str
    source: str
    sourceHandle: str
    target: str
    targetHandle: str
    portType: PortType


class DAGGraph(BaseModel):
    nodes: list[DAGNode] = Field(default_factory=list)
    edges: list[DAGEdge] = Field(default_factory=list)


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _get_output_port(node_type: NodeType, handle: str) -> PortSpec:
    spec = NODE_CATALOG[node_type]
    for p in spec.outputs:
        if p.handle == handle:
            return p
    raise DAGValidationError(
        f"Khối '{spec.label_vi}' ({node_type}) không có cổng đầu ra '{handle}'."
    )


def _get_input_port(node_type: NodeType, handle: str) -> PortSpec:
    spec = NODE_CATALOG[node_type]
    for p in spec.inputs:
        if p.handle == handle:
            return p
    raise DAGValidationError(
        f"Khối '{spec.label_vi}' ({node_type}) không có cổng đầu vào '{handle}'."
    )


def parse_and_validate_graph(raw_graph: dict[str, Any]) -> DAGGraph:
    """Kiểm định toàn vẹn đồ thị: trùng ID, khớp kiểu màu cổng, Fan-In và chống vòng lặp cycle."""
    try:
        graph = DAGGraph.model_validate(raw_graph)
    except Exception as exc:
        raise DAGValidationError(f"Cấu trúc đồ thị DAG không hợp lệ: {exc}") from exc

    node_map: dict[str, DAGNode] = {}
    for node in graph.nodes:
        if node.id in node_map:
            raise DAGValidationError(f"Trùng mã khối (node.id): '{node.id}'.")
        node_map[node.id] = node

    incoming_counts: dict[tuple[str, str], int] = {}
    adj: dict[str, list[str]] = {n.id: [] for n in graph.nodes}
    indegree: dict[str, int] = {n.id: 0 for n in graph.nodes}
    seen_edge_ids: set[str] = set()

    for edge in graph.edges:
        if edge.id in seen_edge_ids:
            raise DAGValidationError(f"Trùng mã dây nối (edge.id): '{edge.id}'.")
        seen_edge_ids.add(edge.id)

        if edge.source == edge.target:
            raise DAGValidationError(
                f"Không được nối dây từ khối '{edge.source}' quay lại chính nó."
            )
        if edge.source not in node_map:
            raise DAGValidationError(f"Dây '{edge.id}' trỏ từ khối không tồn tại '{edge.source}'.")
        if edge.target not in node_map:
            raise DAGValidationError(f"Dây '{edge.id}' trỏ tới khối không tồn tại '{edge.target}'.")

        src_node = node_map[edge.source]
        dst_node = node_map[edge.target]
        out_port = _get_output_port(src_node.type, edge.sourceHandle)
        in_port = _get_input_port(dst_node.type, edge.targetHandle)

        if out_port.port_type != in_port.port_type or edge.portType != out_port.port_type:
            raise DAGValidationError(
                f"Sai kiểu cổng màu trên dây '{edge.id}': không thể nối '{out_port.port_type}' "
                f"({edge.source}.{edge.sourceHandle}) vào '{in_port.port_type}' "
                f"({edge.target}.{edge.targetHandle}) với nhãn '{edge.portType}'."
            )

        if in_port.accepted_data_kinds and out_port.data_kind not in in_port.accepted_data_kinds:
            accepted_str = ", ".join(in_port.accepted_data_kinds)
            raise DAGValidationError(
                f"Dữ liệu không tương thích trên dây '{edge.id}': cổng '{out_port.label_vi}' "
                f"({edge.source}.{edge.sourceHandle}, kiểu '{out_port.data_kind}') không thể nối trực tiếp "
                f"vào '{in_port.label_vi}' ({edge.target}.{edge.targetHandle}, chỉ nhận: {accepted_str}). "
                "Vui lòng đi qua khối 'AI Phân Cảnh' hoặc 'Thẻ Prompt / Góc Máy'."
            )

        slot = (edge.target, edge.targetHandle)
        incoming_counts[slot] = incoming_counts.get(slot, 0) + 1
        if incoming_counts[slot] > 1 and not in_port.allow_multiple:
            raise DAGValidationError(
                f"Cổng '{in_port.label_vi}' ({edge.target}.{edge.targetHandle}) chỉ nhận tối đa 1 dây nối."
            )

        adj[edge.source].append(edge.target)
        indegree[edge.target] += 1

    # Kiểm tra chu trình (cycle) bằng thuật toán Kahn
    q = deque([nid for nid, deg in indegree.items() if deg == 0])
    visited = 0
    while q:
        curr = q.popleft()
        visited += 1
        for nxt in adj[curr]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                q.append(nxt)

    if visited != len(graph.nodes):
        raise DAGValidationError(
            "Phát hiện vòng lặp khép kín (cycle) trong Bảng Luồng Node! Đồ thị bắt buộc là DAG một chiều."
        )

    return graph


def check_required_inputs_for_node(graph: DAGGraph, node_id: str) -> None:
    """Đảm bảo khối node_id đã được nối đủ toàn bộ các cổng bắt buộc (required=True)."""
    node_map = {n.id: n for n in graph.nodes}
    if node_id not in node_map:
        raise DAGValidationError(f"Không tìm thấy khối '{node_id}' trên đồ thị.")
    node = node_map[node_id]
    catalog_item = NODE_CATALOG[node.type]
    connected_handles = {e.targetHandle for e in graph.edges if e.target == node_id}
    for port in catalog_item.inputs:
        if port.required and port.handle not in connected_handles:
            label = node.label_vi or catalog_item.label_vi
            raise MissingRequiredPortError(
                node_id=node_id,
                handle=port.handle,
                message_vi=(
                    f"Khối '{label}' ({node_id}) thiếu dây nối bắt buộc vào cổng "
                    f"'{port.label_vi}' ({port.handle})."
                ),
            )


def get_ancestor_closure_topological(graph: DAGGraph, target_node_id: str) -> list[str]:
    """Lấy danh sách tô-pô gồm mọi khối cha cần thiết dẫn tới target_node_id (kể cả target_node_id)."""
    node_map = {n.id: n for n in graph.nodes}
    if target_node_id not in node_map:
        raise DAGValidationError(f"Không tìm thấy khối '{target_node_id}' trên đồ thị.")

    parents_of: dict[str, list[str]] = {n.id: [] for n in graph.nodes}
    for e in graph.edges:
        parents_of[e.target].append(e.source)

    needed: set[str] = set()
    stack = [target_node_id]
    while stack:
        nid = stack.pop()
        if nid in needed:
            continue
        needed.add(nid)
        for p in parents_of[nid]:
            if p not in needed:
                stack.append(p)

    # Topological sort trong tập con needed (ưu tiên gom theo pha GPU khi cùng bậc tô-pô)
    indegree: dict[str, int] = {nid: 0 for nid in needed}
    children_of: dict[str, list[str]] = {nid: [] for nid in needed}
    for e in graph.edges:
        if e.source in needed and e.target in needed:
            children_of[e.source].append(e.target)
            indegree[e.target] += 1

    ready = sorted(
        [nid for nid, deg in indegree.items() if deg == 0],
        key=lambda nid: (PHASE_ORDER[NODE_CATALOG[node_map[nid].type].phase_group], nid),
    )
    order: list[str] = []
    while ready:
        curr = ready.pop(0)
        order.append(curr)
        for nxt in children_of[curr]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
                ready.sort(
                    key=lambda nid: (
                        PHASE_ORDER[NODE_CATALOG[node_map[nid].type].phase_group],
                        nid,
                    )
                )
    return order


def get_phase_grouped_topological_order(graph: DAGGraph) -> list[str]:
    """Sắp xếp toàn bộ đồ thị theo thứ tự tô-pô ưu tiên gom pha tài nguyên P0_LLM -> P4_FFMPEG."""
    node_map = {n.id: n for n in graph.nodes}
    indegree: dict[str, int] = {n.id: 0 for n in graph.nodes}
    children_of: dict[str, list[str]] = {n.id: [] for n in graph.nodes}
    for e in graph.edges:
        children_of[e.source].append(e.target)
        indegree[e.target] += 1

    ready = sorted(
        [nid for nid, deg in indegree.items() if deg == 0],
        key=lambda nid: (PHASE_ORDER[NODE_CATALOG[node_map[nid].type].phase_group], nid),
    )
    order: list[str] = []
    while ready:
        curr = ready.pop(0)
        order.append(curr)
        for nxt in children_of[curr]:
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                ready.append(nxt)
                ready.sort(
                    key=lambda nid: (
                        PHASE_ORDER[NODE_CATALOG[node_map[nid].type].phase_group],
                        nid,
                    )
                )
    return order


def compute_node_input_hash(
    node: DAGNode,
    incoming_edges: list[DAGEdge],
    node_outputs: dict[str, dict[str, Any]],
    *,
    external_context: dict[str, Any] | None = None,
) -> str:
    """Tính SHA-256 input_hash từ config khối + input_hash & payload của toàn bộ dây nối đi vào + ngữ cảnh DB."""
    sorted_edges = sorted(
        incoming_edges,
        key=lambda e: (e.targetHandle, e.source, e.sourceHandle, e.id),
    )
    upstream_descriptors: list[dict[str, Any]] = []
    for edge in sorted_edges:
        src_entry = node_outputs.get(edge.source, {})
        src_ports = src_entry.get("outputs", {})
        upstream_descriptors.append(
            {
                "target_handle": edge.targetHandle,
                "source_node": edge.source,
                "source_handle": edge.sourceHandle,
                "source_input_hash": src_entry.get("input_hash", ""),
                "port_payload": src_ports.get(edge.sourceHandle),
            }
        )

    envelope: dict[str, Any] = {
        "node_type": node.type,
        "config": node.config,
        "upstream": upstream_descriptors,
    }
    if external_context:
        envelope["external_context"] = external_context
    return hashlib.sha256(_canonical_json(envelope).encode("utf-8")).hexdigest()


def propagate_stale_bfs(
    old_raw_graph: dict[str, Any] | None,
    new_graph: DAGGraph,
    current_outputs: dict[str, dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Phát hiện các khối bị sửa config hoặc đổi dây nối rồi lan truyền STALE (BFS) xuống nhánh con."""
    updated_outputs = copy.deepcopy(current_outputs)
    new_ids = {n.id for n in new_graph.nodes}

    # Dọn output của những khối đã bị xóa khỏi canvas
    for existing_id in list(updated_outputs.keys()):
        if existing_id not in new_ids:
            del updated_outputs[existing_id]

    if not old_raw_graph:
        return updated_outputs, []

    old_nodes = {str(n.get("id")): n for n in old_raw_graph.get("nodes", []) if isinstance(n, dict)}
    old_incoming: dict[str, set[tuple[str, str, str]]] = {nid: set() for nid in old_nodes}
    for e in old_raw_graph.get("edges", []):
        if isinstance(e, dict) and str(e.get("target")) in old_incoming:
            old_incoming[str(e["target"])].add(
                (str(e.get("source")), str(e.get("sourceHandle")), str(e.get("targetHandle")))
            )

    new_incoming: dict[str, set[tuple[str, str, str]]] = {n.id: set() for n in new_graph.nodes}
    children_of: dict[str, list[str]] = {n.id: [] for n in new_graph.nodes}
    for edge in new_graph.edges:
        new_incoming[edge.target].add((edge.source, edge.sourceHandle, edge.targetHandle))
        children_of[edge.source].append(edge.target)

    seeds: list[str] = []
    for node in new_graph.nodes:
        old_n = old_nodes.get(node.id)
        if old_n is None:
            continue
        old_cfg = old_n.get("config") or {}
        config_changed = _canonical_json(old_cfg) != _canonical_json(node.config)
        wiring_changed = old_incoming.get(node.id, set()) != new_incoming.get(node.id, set())
        if config_changed or wiring_changed:
            seeds.append(node.id)

    # BFS lan truyền STALE xuống toàn bộ nhánh con phía sau
    stale_marked: list[str] = []
    visited: set[str] = set()
    q = deque(seeds)
    while q:
        nid = q.popleft()
        if nid in visited:
            continue
        visited.add(nid)
        entry = updated_outputs.get(nid)
        if entry and entry.get("status") in ("DONE", "STALE"):
            entry["status"] = "STALE"
            stale_marked.append(nid)
        for child_id in children_of.get(nid, []):
            if child_id not in visited:
                q.append(child_id)

    return updated_outputs, stale_marked
