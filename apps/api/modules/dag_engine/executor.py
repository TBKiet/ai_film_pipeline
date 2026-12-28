"""DAG Dataflow Execution Engine: Lazy Upstream, input_hash Cache, Gom Pha GPU, Khóa Tập & Đồng bộ DB."""

from __future__ import annotations

import asyncio
import copy
import os
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.db.models import (
    CostLedgerEntry,
    EditProject,
    Episode,
    ExportRecord,
    PromptOntology,
    RenderJob,
    Shot,
    ShotRender,
    StylePack,
    StylePackAsset,
    StylePackVersion,
    Theme,
)
from apps.api.modules.dag_engine.catalog import NODE_CATALOG, PHASE_ORDER, PhaseGroup
from apps.api.modules.dag_engine.job_queue import classify_error
from apps.api.modules.dag_engine.runners import (
    DAGNodeRunners,
    NodeExecutionOutput,
    PartialNodeExecutionError,
)
from apps.api.modules.dag_engine.validator import (
    DAGEdge,
    DAGGraph,
    DAGNode,
    MissingRequiredPortError,
    check_required_inputs_for_node,
    compute_node_input_hash,
    get_ancestor_closure_topological,
    get_phase_grouped_topological_order,
    parse_and_validate_graph,
    propagate_stale_bfs,
)

EventCallback = Callable[[str, dict[str, Any]], Awaitable[None]]

_EPISODE_STATUS_RANK: dict[str, int] = {
    "DRAFT": 0,
    "STORYBOARDING": 1,
    "GATE1_KEYFRAME": 2,
    "GATE2_VIDEO": 3,
    "EXPORTED": 4,
}


def _node_connects_to_export(graph: DAGGraph | None, node_id: str) -> bool:
    """Kiểm tra khối node_id có nằm trên nhánh nối tới post_export hay không (nhánh thử nghiệm Lab không đổi status tập)."""
    if graph is None:
        return True
    export_ids = {n.id for n in graph.nodes if n.type == "post_export"}
    if not export_ids:
        return True
    if node_id in export_ids:
        return True
    children_of: dict[str, list[str]] = {n.id: [] for n in graph.nodes}
    for e in graph.edges:
        children_of[e.source].append(e.target)
    visited: set[str] = set()
    q = deque([node_id])
    while q:
        curr = q.popleft()
        if curr in export_ids:
            return True
        if curr in visited:
            continue
        visited.add(curr)
        for nxt in children_of.get(curr, []):
            if nxt not in visited:
                q.append(nxt)
    return False


def _advance_episode_status(
    episode: Episode,
    target_status: str,
    graph: DAGGraph | None,
    node_id: str,
) -> None:
    if not _node_connects_to_export(graph, node_id):
        return
    curr_rank = _EPISODE_STATUS_RANK.get(str(episode.status or "DRAFT"), 0)
    new_rank = _EPISODE_STATUS_RANK.get(target_status, 0)
    if new_rank > curr_rank:
        episode.status = target_status


def mark_downstream_stale_from_nodes(
    raw_graph: dict[str, Any] | None,
    current_outputs: dict[str, dict[str, Any]],
    seed_node_types: set[str],
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Đánh dấu STALE (BFS) từ các khối thuộc seed_node_types khi Cổng Duyệt chọn render khác."""
    updated = copy.deepcopy(current_outputs or {})
    if not raw_graph:
        return updated, []
    nodes = raw_graph.get("nodes") or []
    edges = raw_graph.get("edges") or []
    children_of: dict[str, list[str]] = {}
    seeds: list[str] = []
    for n in nodes:
        if not isinstance(n, dict):
            continue
        nid = str(n.get("id"))
        children_of.setdefault(nid, [])
        if str(n.get("type")) in seed_node_types:
            seeds.append(nid)
    for e in edges:
        if isinstance(e, dict):
            children_of.setdefault(str(e.get("source")), []).append(str(e.get("target")))

    stale_ids: list[str] = []
    visited: set[str] = set()
    q = deque(seeds)
    while q:
        nid = q.popleft()
        if nid in visited:
            continue
        visited.add(nid)
        entry = updated.get(nid)
        if entry and entry.get("status") in ("DONE", "STALE"):
            entry["status"] = "STALE"
            stale_ids.append(nid)
        for ch in children_of.get(nid, []):
            if ch not in visited:
                q.append(ch)
    return updated, stale_ids


class DAGDataflowExecutor:
    """Thực thi từng khối, gom pha hoặc toàn bộ Bảng Luồng Node của một Episode (có khóa theo tập)."""

    def __init__(
        self,
        runners: DAGNodeRunners,
        *,
        event_callback: EventCallback | None = None,
    ) -> None:
        self.runners = runners
        self.event_callback = event_callback
        self._episode_locks: dict[str, asyncio.Lock] = {}

    def _get_episode_lock(self, episode_id: str) -> asyncio.Lock:
        lock = self._episode_locks.get(episode_id)
        if lock is None:
            lock = asyncio.Lock()
            self._episode_locks[episode_id] = lock
        return lock

    async def _emit(self, episode_id: str, payload: dict[str, Any]) -> None:
        if self.event_callback is not None:
            await self.event_callback(episode_id, payload)

    async def save_graph_with_stale_propagation(
        self,
        session: AsyncSession,
        episode: Episode,
        new_raw_graph: dict[str, Any],
    ) -> dict[str, Any]:
        """Kiểm định đồ thị mới, lưu dag_graph_json và lan truyền STALE (BFS) xuống nhánh con."""
        async with self._get_episode_lock(episode.id):
            validated = parse_and_validate_graph(new_raw_graph)
            normalized_graph = validated.model_dump()
            updated_outputs, stale_nodes = propagate_stale_bfs(
                episode.dag_graph_json,
                validated,
                episode.dag_node_outputs_json or {},
            )
            episode.dag_graph_json = normalized_graph
            episode.dag_node_outputs_json = updated_outputs
            await session.commit()

        if stale_nodes:
            await self._emit(
                episode.id,
                {"event": "nodes_marked_stale", "node_ids": stale_nodes},
            )
        return {
            "episode_id": episode.id,
            "graph": normalized_graph,
            "node_outputs": updated_outputs,
            "stale_node_ids": stale_nodes,
        }

    def _resolve_node_inputs(
        self,
        node: DAGNode,
        incoming_edges: list[DAGEdge],
        node_outputs: dict[str, dict[str, Any]],
    ) -> dict[str, Any]:
        spec = NODE_CATALOG[node.type]
        port_map = {p.handle: p for p in spec.inputs}
        resolved: dict[str, Any] = {}
        sorted_edges = sorted(incoming_edges, key=lambda e: (e.targetHandle, e.id))
        for edge in sorted_edges:
            src_payload = (node_outputs.get(edge.source) or {}).get("outputs", {}).get(
                edge.sourceHandle
            )
            p_spec = port_map[edge.targetHandle]
            if p_spec.allow_multiple:
                resolved.setdefault(edge.targetHandle, []).append(src_payload)
            else:
                resolved[edge.targetHandle] = src_payload
        return resolved

    async def _compute_external_context(
        self,
        session: AsyncSession,
        episode: Episode,
        node: DAGNode,
        resolved_inputs: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Đưa mọi dữ liệu đọc từ DB (brief, seeded shots, Ontology, Cổng Duyệt) vào input_hash."""
        if node.type == "script":
            seeded_shots = list(
                (
                    await session.execute(
                        select(Shot)
                        .where(Shot.episode_id == episode.id, Shot.source_node_id.is_(None))
                        .order_by(Shot.shot_index.asc())
                    )
                ).scalars()
            )
            return {
                "title_vi": episode.title_vi,
                "raw_script_vi": episode.raw_script_vi,
                "dynamic_brief_values": episode.dynamic_brief_values or {},
                "seeded_shots": [
                    {
                        "shot_index": sh.shot_index,
                        "duration_sec": float(sh.duration_sec),
                        "shot_type": sh.shot_type,
                        "camera_motion": sh.camera_motion,
                        "scene_desc_vi": sh.scene_desc_vi,
                        "narration_line_vi": sh.narration_line_vi,
                        "sfx_cue_vi": sh.sfx_cue_vi,
                    }
                    for sh in seeded_shots
                ],
            }

        if node.type == "stylepack":
            ver_id = str(node.config.get("style_pack_version_id") or episode.style_pack_version_id)
            ver = (
                await session.execute(
                    select(StylePackVersion).where(StylePackVersion.id == ver_id)
                )
            ).scalar_one_or_none()
            if ver is None:
                return {"pack_version_id": ver_id, "missing": True}
            pack = (
                await session.execute(select(StylePack).where(StylePack.id == ver.style_pack_id))
            ).scalar_one()
            theme = (
                await session.execute(select(Theme).where(Theme.id == pack.theme_id))
            ).scalar_one()
            ont_rows = list(
                (
                    await session.execute(
                        select(PromptOntology)
                        .where(
                            PromptOntology.style_pack_version_id == ver.id,
                            PromptOntology.is_active.is_(True),
                        )
                        .order_by(PromptOntology.id.asc())
                    )
                ).scalars()
            )
            assets = list(
                (
                    await session.execute(
                        select(StylePackAsset)
                        .where(StylePackAsset.style_pack_version_id == ver.id)
                        .order_by(StylePackAsset.id.asc())
                    )
                ).scalars()
            )
            return {
                "pack_version_id": ver.id,
                "visual_config_json": ver.visual_config_json or {},
                "post_preset_json": ver.post_preset_json or {},
                "director_system_prompt": ver.director_system_prompt or "",
                "theme_guardrails": list(theme.default_guardrails_json or []),
                "active_ontologies": [
                    {
                        "id": o.id,
                        "category": o.category,
                        "vi_keyword": o.vi_keyword,
                        "en_visual_expansion": o.en_visual_expansion,
                        "negative_terms": o.negative_terms,
                        "priority": o.priority,
                    }
                    for o in ont_rows
                ],
                "assets_signature": [
                    {"id": a.id, "type": a.asset_type, "is_secret": a.is_secret_ip}
                    for a in assets
                ],
            }

        if node.type == "ai_director":
            style_in = resolved_inputs.get("in_style") or {}
            ver_id = str(style_in.get("packVersionId") or episode.style_pack_version_id)
            ont_rows = list(
                (
                    await session.execute(
                        select(PromptOntology)
                        .where(
                            PromptOntology.style_pack_version_id == ver_id,
                            PromptOntology.is_active.is_(True),
                        )
                        .order_by(PromptOntology.id.asc())
                    )
                ).scalars()
            )
            return {
                "dynamic_brief_values": episode.dynamic_brief_values or {},
                "active_ontologies": [
                    {
                        "id": o.id,
                        "category": o.category,
                        "vi_keyword": o.vi_keyword,
                        "en_visual_expansion": o.en_visual_expansion,
                        "negative_terms": o.negative_terms,
                        "priority": o.priority,
                    }
                    for o in ont_rows
                ],
            }

        if node.type == "gen_video":
            kf_in = resolved_inputs.get("in_kf") or {}
            frames = list(kf_in.get("frames") or [])
            if not frames:
                return None
            shots = list(
                (await session.execute(select(Shot).where(Shot.episode_id == episode.id))).scalars()
            )
            selected_ids = [sh.selected_keyframe_render_id for sh in shots if sh.selected_keyframe_render_id]
            renders_by_id: dict[str, ShotRender] = {}
            if selected_ids:
                render_rows = (
                    await session.execute(
                        select(ShotRender).where(ShotRender.id.in_(selected_ids))
                    )
                ).scalars()
                renders_by_id = {r.id: r for r in render_rows}
            approved_kfs: dict[str, dict[str, Any]] = {}
            for sh in shots:
                if sh.selected_keyframe_render_id:
                    sr = renders_by_id.get(sh.selected_keyframe_render_id)
                    branch_key = f"{sh.source_node_id or 'default'}:{sh.shot_index}"
                    approved_kfs[branch_key] = {
                        "render_id": sh.selected_keyframe_render_id,
                        "r2_key": sr.r2_key if sr else None,
                    }
            return {"approved_keyframes": approved_kfs}

        return None

    async def _next_render_version_no(
        self, session: AsyncSession, shot_id: str, render_stage: str
    ) -> int:
        max_ver = (
            await session.execute(
                select(func.max(ShotRender.version_no)).where(
                    ShotRender.shot_id == shot_id,
                    ShotRender.render_stage == render_stage,
                )
            )
        ).scalar_one_or_none()
        return int(max_ver or 0) + 1

    async def _find_shot_for_node(
        self,
        shots: list[Shot],
        node_id: str,
        shot_index: int,
        *,
        prompt_source_node_id: str | None = None,
        allow_fallback_other_branch: bool = True,
    ) -> Shot | None:
        exact = next(
            (sh for sh in shots if sh.source_node_id == node_id and sh.shot_index == shot_index),
            None,
        )
        if exact is not None:
            return exact
        if prompt_source_node_id:
            by_prompt = next(
                (
                    sh
                    for sh in shots
                    if sh.source_node_id == prompt_source_node_id and sh.shot_index == shot_index
                ),
                None,
            )
            if by_prompt is not None:
                return by_prompt
        seeded = next(
            (sh for sh in shots if sh.source_node_id is None and sh.shot_index == shot_index),
            None,
        )
        if seeded is not None:
            return seeded
        if allow_fallback_other_branch:
            candidates = [sh for sh in shots if sh.shot_index == shot_index]
            if len(candidates) == 1:
                return candidates[0]
        return None

    async def _sync_domain_records(
        self,
        session: AsyncSession,
        episode: Episode,
        node: DAGNode,
        result: NodeExecutionOutput,
        graph: DAGGraph | None = None,
    ) -> None:
        """Đồng bộ kết quả từ Node sang các bảng nghiệp vụ Shots / ShotRenders / EditProjects."""
        if node.type == "ai_director":
            shots_data = (result.outputs.get("out_shots") or {}).get("shots") or []
            existing_shots = list(
                (
                    await session.execute(select(Shot).where(Shot.episode_id == episode.id))
                ).scalars()
            )
            for s in shots_data:
                s_idx = int(s["shot_index"])
                sh = await self._find_shot_for_node(existing_shots, node.id, s_idx)
                if sh is None:
                    sh = Shot(
                        episode_id=episode.id,
                        source_node_id=node.id,
                        shot_index=s_idx,
                        duration_sec=Decimal(str(s.get("duration_sec", 5.0))),
                        shot_type=str(s.get("shot_type", "WIDE")),
                        camera_motion=str(s.get("camera_motion", "SLOW_PAN")),
                        scene_desc_vi=str(s.get("scene_desc_vi", "")),
                        narration_line_vi=str(s.get("narration_line_vi", "")),
                        sfx_cue_vi=str(s.get("sfx_cue_vi", "")),
                    )
                    session.add(sh)
                    existing_shots.append(sh)
                else:
                    sh.source_node_id = node.id
                    sh.duration_sec = Decimal(str(s.get("duration_sec", sh.duration_sec)))
                    sh.shot_type = str(s.get("shot_type", sh.shot_type))
                    sh.camera_motion = str(s.get("camera_motion", sh.camera_motion))
                    if s.get("scene_desc_vi"):
                        sh.scene_desc_vi = str(s["scene_desc_vi"])
                    if s.get("narration_line_vi"):
                        sh.narration_line_vi = str(s["narration_line_vi"])
                    if s.get("sfx_cue_vi") is not None:
                        sh.sfx_cue_vi = str(s.get("sfx_cue_vi", ""))
                sh.compiled_image_prompt = s.get("compiled_image_prompt")
                sh.compiled_video_prompt = s.get("compiled_video_prompt")
                sh.compiled_negative_prompt = s.get("compiled_negative_prompt")
            _advance_episode_status(episode, "STORYBOARDING", graph, node.id)

        elif node.type == "gen_keyframe":
            frames = (result.outputs.get("out_kf") or {}).get("frames") or []
            shots_all = list(
                (
                    await session.execute(select(Shot).where(Shot.episode_id == episode.id))
                ).scalars()
            )
            for f in frames:
                if f.get("cached"):
                    continue
                s_idx = int(f.get("shotIndex", 1))
                prompt_src = f.get("promptSourceNodeId")
                sh = await self._find_shot_for_node(
                    shots_all,
                    node.id,
                    s_idx,
                    prompt_source_node_id=str(prompt_src) if prompt_src else None,
                    allow_fallback_other_branch=False,
                )
                if sh is None:
                    sh = Shot(
                        episode_id=episode.id,
                        source_node_id=node.id,
                        shot_index=s_idx,
                        duration_sec=Decimal("5.0"),
                        shot_type="WIDE",
                        camera_motion="SLOW_PAN",
                        scene_desc_vi="",
                        narration_line_vi="",
                        sfx_cue_vi="",
                    )
                    session.add(sh)
                    await session.flush()
                    shots_all.append(sh)
                ver_no = await self._next_render_version_no(session, sh.id, "KEYFRAME")
                snap = dict(node.config or {})
                if f.get("localPath"):
                    snap["local_path"] = str(f["localPath"])
                sr = ShotRender(
                    shot_id=sh.id,
                    render_stage="KEYFRAME",
                    version_no=ver_no,
                    r2_key=f.get("r2Key"),
                    seed=f.get("seed"),
                    params_snapshot_json=snap,
                    status="SUCCEEDED",
                    duration_ms=result.duration_ms,
                )
                session.add(sr)
                await session.flush()
                sh.selected_keyframe_render_id = sr.id
            _advance_episode_status(episode, "GATE1_KEYFRAME", graph, node.id)

        elif node.type == "gen_video":
            clips = (result.outputs.get("out_vid") or {}).get("clips") or []
            shots_all = list(
                (
                    await session.execute(select(Shot).where(Shot.episode_id == episode.id))
                ).scalars()
            )
            for c in clips:
                if c.get("cached"):
                    continue
                s_idx = int(c.get("shotIndex", 1))
                sh = await self._find_shot_for_node(shots_all, node.id, s_idx)
                if sh is None:
                    continue
                ver_no = await self._next_render_version_no(session, sh.id, "VIDEO_FINAL")
                snap = dict(node.config or {})
                if c.get("localPath"):
                    snap["local_path"] = str(c["localPath"])
                sr = ShotRender(
                    shot_id=sh.id,
                    render_stage="VIDEO_FINAL",
                    version_no=ver_no,
                    r2_key=c.get("r2Key"),
                    params_snapshot_json=snap,
                    status="SUCCEEDED",
                    duration_ms=result.duration_ms,
                )
                session.add(sr)
                await session.flush()
                sh.selected_video_render_id = sr.id
            _advance_episode_status(episode, "GATE2_VIDEO", graph, node.id)

        elif node.type == "post_export":
            prev = result.preview
            edit_proj = (
                await session.execute(
                    select(EditProject).where(EditProject.episode_id == episode.id)
                )
            ).scalar_one_or_none()
            if edit_proj is None:
                edit_proj = EditProject(
                    episode_id=episode.id,
                    segments_json=prev.get("segments", []),
                    keyframes_index_json=prev.get("keyframes_index", []),
                    cut_mode="SMART_CUT",
                )
                session.add(edit_proj)
            else:
                edit_proj.segments_json = prev.get("segments", [])
                edit_proj.keyframes_index_json = prev.get("keyframes_index", [])

            if prev.get("ffmpeg_command_used"):
                session.add(
                    ExportRecord(
                        episode_id=episode.id,
                        export_mode=str(prev.get("export_mode", "LOSSLESS")),
                        aspect_ratio="9:16",
                        resolution="1080p",
                        ffmpeg_command_used=str(prev["ffmpeg_command_used"]),
                        output_video_r2_key=str(prev.get("output_video_r2_key", "")),
                        measured_lufs=(
                            Decimal(str(prev["measured_lufs"]))
                            if prev.get("measured_lufs") is not None
                            else None
                        ),
                        duration_sec=(
                            Decimal(str(round(float(prev["duration_sec"]), 2)))
                            if prev.get("duration_sec") is not None
                            else None
                        ),
                        render_time_ms=prev.get("render_time_ms"),
                    )
                )
                _advance_episode_status(episode, "EXPORTED", graph, node.id)

    async def _execute_plan(
        self,
        session: AsyncSession,
        episode: Episode,
        graph: DAGGraph,
        ordered_node_ids: list[str],
        *,
        force_node_ids: set[str],
        continue_on_error: bool = False,
    ) -> dict[str, Any]:
        node_map = {n.id: n for n in graph.nodes}
        incoming_by_target: dict[str, list[DAGEdge]] = {n.id: [] for n in graph.nodes}
        for e in graph.edges:
            incoming_by_target[e.target].append(e)

        node_outputs: dict[str, dict[str, Any]] = copy.deepcopy(
            episode.dag_node_outputs_json or {}
        )

        executed_nodes: list[str] = []
        cached_nodes: list[str] = []
        failed_nodes: list[str] = []
        skipped_nodes: list[str] = []
        blocked_ids: set[str] = set()

        for nid in ordered_node_ids:
            node = node_map[nid]
            in_edges = incoming_by_target[nid]

            # Nếu nhánh cha đã lỗi ở chế độ continue_on_error -> bỏ qua nhánh con này
            if continue_on_error and any(e.source in blocked_ids for e in in_edges):
                blocked_ids.add(nid)
                skipped_nodes.append(nid)
                continue

            # Kiểm tra đủ cổng bắt buộc ngay trước khi chạy từng khối
            try:
                check_required_inputs_for_node(graph, nid)
            except MissingRequiredPortError as err:
                node_outputs[nid] = {
                    "status": "ERROR",
                    "error_vi": err.message_vi,
                    "missing_handle": err.handle,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
                episode.dag_node_outputs_json = copy.deepcopy(node_outputs)
                await session.commit()
                await self._emit(
                    episode.id,
                    {"event": "node_status", "node_id": nid, "status": "ERROR", "error_vi": err.message_vi},
                )
                if continue_on_error:
                    failed_nodes.append(nid)
                    blocked_ids.add(nid)
                    continue
                raise

            resolved_inputs = self._resolve_node_inputs(node, in_edges, node_outputs)
            ext_ctx = await self._compute_external_context(session, episode, node, resolved_inputs)
            current_hash = compute_node_input_hash(
                node, in_edges, node_outputs, external_context=ext_ctx
            )
            existing = node_outputs.get(nid)

            if (
                nid not in force_node_ids
                and existing is not None
                and existing.get("status") == "DONE"
                and existing.get("input_hash") == current_hash
            ):
                cached_nodes.append(nid)
                await self._emit(
                    episode.id,
                    {"event": "node_cache_hit", "node_id": nid, "input_hash": current_hash},
                )
                continue

            phase = NODE_CATALOG[node.type].phase_group
            now_utc = datetime.now(timezone.utc)
            idem_key = f"{episode.id}:{nid}:{current_hash[:24]}"
            job = RenderJob(
                job_type=f"DAG_{node.type.upper()}",
                episode_id=episode.id,
                node_id=nid,
                phase_group=phase,
                idempotency_key=idem_key,
                worker_id=f"api-worker-{os.getpid()}",
                heartbeat_at=now_utc,
                lease_expires_at=now_utc + timedelta(seconds=120),
                progress_pct=10,
                status="RUNNING",
                started_at=now_utc,
            )
            session.add(job)
            await session.flush()

            await self._emit(
                episode.id,
                {
                    "event": "node_status",
                    "node_id": nid,
                    "status": "RUNNING",
                    "phase_group": phase,
                    "active_edge_ids": [e.id for e in in_edges],
                },
            )

            prev_outputs_for_cache: dict[str, Any] | None = None
            if existing is not None:
                prev_outputs_for_cache = existing.get("partial_outputs") or existing.get("outputs")

            try:
                exec_out = await self.runners.run_node(
                    session,
                    episode,
                    node,
                    resolved_inputs,
                    previous_output=prev_outputs_for_cache,
                )
            except Exception as exc:
                err_msg = f"Lỗi khi chạy khối '{node.label_vi or node.id}': {exc}"
                err_cat, _retryable = classify_error(exc)
                job.retry_count = int(job.retry_count or 0) + 1
                job.error_category = err_cat
                job.error_log = err_msg
                job.lease_expires_at = None
                if job.retry_count >= int(job.max_retries or 3):
                    job.status = "DEAD_LETTER"
                    job.dead_letter_reason = err_msg
                else:
                    job.status = "FAILED"
                job.finished_at = datetime.now(timezone.utc)
                err_entry: dict[str, Any] = {
                    "status": "ERROR",
                    "error_vi": err_msg,
                    "error_category": err_cat,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                }
                if isinstance(exc, PartialNodeExecutionError) and exc.partial_outputs:
                    err_entry["partial_outputs"] = exc.partial_outputs
                elif prev_outputs_for_cache:
                    err_entry["partial_outputs"] = prev_outputs_for_cache
                node_outputs[nid] = err_entry
                episode.dag_node_outputs_json = copy.deepcopy(node_outputs)
                await session.commit()
                await self._emit(
                    episode.id,
                    {"event": "node_status", "node_id": nid, "status": "ERROR", "error_vi": err_msg},
                )
                if continue_on_error:
                    failed_nodes.append(nid)
                    blocked_ids.add(nid)
                    continue
                raise

            is_retry_run = (nid in force_node_ids) or (
                existing is not None and existing.get("status") in ("ERROR", "STALE", "DONE")
            )

            job.status = "SUCCEEDED"
            job.progress_pct = 100
            job.lease_expires_at = None
            job.heartbeat_at = datetime.now(timezone.utc)
            job.finished_at = datetime.now(timezone.utc)

            if exec_out.gpu_cost_usd > 0:
                episode.total_gpu_cost_usd = Decimal(str(episode.total_gpu_cost_usd or 0)) + Decimal(
                    f"{exec_out.gpu_cost_usd:.4f}"
                )
                session.add(
                    CostLedgerEntry(
                        episode_id=episode.id,
                        render_job_id=job.id,
                        node_id=nid,
                        cost_category="GPU_RETRY" if is_retry_run else "GPU_ACTIVE",
                        provider="VAST_AI",
                        duration_sec=Decimal(f"{max(0.0, exec_out.duration_ms / 1000.0):.2f}"),
                        amount_usd=Decimal(f"{exec_out.gpu_cost_usd:.5f}"),
                        is_retry=is_retry_run,
                        metadata_json={"node_type": node.type, "phase_group": phase},
                    )
                )
            if exec_out.llm_cost_usd > 0:
                episode.total_llm_cost_usd = Decimal(str(episode.total_llm_cost_usd or 0)) + Decimal(
                    f"{exec_out.llm_cost_usd:.4f}"
                )
                session.add(
                    CostLedgerEntry(
                        episode_id=episode.id,
                        render_job_id=job.id,
                        node_id=nid,
                        cost_category="LLM_API",
                        provider="LLM_API",
                        duration_sec=Decimal(f"{max(0.0, exec_out.duration_ms / 1000.0):.2f}"),
                        amount_usd=Decimal(f"{exec_out.llm_cost_usd:.5f}"),
                        is_retry=is_retry_run,
                        metadata_json={"node_type": node.type, "phase_group": phase},
                    )
                )

            node_outputs[nid] = {
                "status": "DONE",
                "node_type": node.type,
                "phase_group": phase,
                "input_hash": current_hash,
                "outputs": exec_out.outputs,
                "preview": exec_out.preview,
                "gpu_cost_usd": exec_out.gpu_cost_usd,
                "llm_cost_usd": exec_out.llm_cost_usd,
                "duration_ms": exec_out.duration_ms,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            }
            episode.dag_node_outputs_json = copy.deepcopy(node_outputs)
            await self._sync_domain_records(session, episode, node, exec_out, graph=graph)
            await session.commit()

            executed_nodes.append(nid)
            await self._emit(
                episode.id,
                {
                    "event": "node_status",
                    "node_id": nid,
                    "status": "DONE",
                    "input_hash": current_hash,
                    "preview": exec_out.preview,
                    "total_gpu_cost_usd": float(episode.total_gpu_cost_usd),
                    "total_llm_cost_usd": float(episode.total_llm_cost_usd),
                },
            )

        return {
            "episode_id": episode.id,
            "executed_node_ids": executed_nodes,
            "cached_node_ids": cached_nodes,
            "failed_node_ids": failed_nodes,
            "skipped_node_ids": skipped_nodes,
            "execution_order": ordered_node_ids,
            "node_outputs": node_outputs,
            "total_gpu_cost_usd": float(episode.total_gpu_cost_usd),
            "total_llm_cost_usd": float(episode.total_llm_cost_usd),
        }

    async def execute_node(
        self,
        session: AsyncSession,
        episode: Episode,
        target_node_id: str,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        """Chạy riêng 1 khối kèm Lazy Upstream đệ quy các khối cha chưa có output hoặc đang STALE."""
        async with self._get_episode_lock(episode.id):
            graph = parse_and_validate_graph(episode.dag_graph_json)
            plan = get_ancestor_closure_topological(graph, target_node_id)
            return await self._execute_plan(
                session,
                episode,
                graph,
                plan,
                force_node_ids={target_node_id} if force else set(),
                continue_on_error=False,
            )

    async def execute_all(
        self,
        session: AsyncSession,
        episode: Episode,
        *,
        force: bool = False,
        continue_on_error: bool = True,
        stop_after_phase: PhaseGroup | None = None,
    ) -> dict[str, Any]:
        """Chạy đồ thị theo thứ tự tô-pô gom pha GPU (có thể dừng sau 1 pha để chờ Cổng Duyệt)."""
        async with self._get_episode_lock(episode.id):
            graph = parse_and_validate_graph(episode.dag_graph_json)
            full_plan = get_phase_grouped_topological_order(graph)
            if stop_after_phase is not None:
                node_map = {n.id: n for n in graph.nodes}
                max_rank = PHASE_ORDER[stop_after_phase]
                plan = [
                    nid
                    for nid in full_plan
                    if PHASE_ORDER[NODE_CATALOG[node_map[nid].type].phase_group] <= max_rank
                ]
            else:
                plan = full_plan
            result = await self._execute_plan(
                session,
                episode,
                graph,
                plan,
                force_node_ids=set(plan) if force else set(),
                continue_on_error=continue_on_error,
            )
            result["paused_after_phase"] = stop_after_phase
            return result

    async def execute_phase_nodes(
        self,
        session: AsyncSession,
        episode: Episode,
        phase_group: PhaseGroup,
        *,
        target_node_ids: set[str] | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        """Chạy các khối thuộc đúng 1 pha GPU (dùng để gom pha thực sự ở cấp lô nhiều tập)."""
        async with self._get_episode_lock(episode.id):
            graph = parse_and_validate_graph(episode.dag_graph_json)
            full_order = get_phase_grouped_topological_order(graph)
            node_map = {n.id: n for n in graph.nodes}
            phase_plan = [
                nid
                for nid in full_order
                if NODE_CATALOG[node_map[nid].type].phase_group == phase_group
                and (target_node_ids is None or nid in target_node_ids)
            ]
            if not phase_plan:
                return {
                    "episode_id": episode.id,
                    "executed_node_ids": [],
                    "cached_node_ids": [],
                    "failed_node_ids": [],
                    "skipped_node_ids": [],
                    "execution_order": [],
                    "node_outputs": episode.dag_node_outputs_json or {},
                    "total_gpu_cost_usd": float(episode.total_gpu_cost_usd),
                    "total_llm_cost_usd": float(episode.total_llm_cost_usd),
                }
            return await self._execute_plan(
                session,
                episode,
                graph,
                phase_plan,
                force_node_ids=set(phase_plan) if force else set(),
                continue_on_error=True,
            )
