#!/usr/bin/env python3
"""Khởi tạo trọn gói workspace 'Thi Tú Tài — Khoa Cử Đại Việt (9:16)' trên PostgreSQL local.

Chạy idempotent:
    PYTHONPATH=. python3 scripts/prepare_thi_tu_tai_workspace.py
"""

from __future__ import annotations

import asyncio
import copy
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import select

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.api.config import load_settings
from apps.api.db.models import (
    EditProject,
    Episode,
    Series,
    Shot,
    StylePackAsset,
)
from apps.api.db.seed import seed_bundle_into_db
from apps.api.db.session import create_db_engine, create_session_factory
from apps.api.modules.dag_engine.executor import DAGDataflowExecutor
from apps.api.modules.dag_engine.runners import DAGNodeRunners, LocalArtifactGPUBackend
from apps.api.modules.llm_director.structured_qa import evaluate_episode_structured_qa

SEED_DIR = REPO_ROOT / "seeds" / "demo_other_themes" / "khoa_cu_dai_viet"
READY_OUT = SEED_DIR / "thi_tu_tai_ready.json"

REF_SELECTION = [
    ("09_choi_canh_luong_ngoi_thi_1897_9x16.jpg", "ref_s1_choi_canh_luong_thi.jpg", "REF_SCENE", "Tư liệu chòi canh và luống ngồi thi 1897 (9:16)"),
    ("04_truong_thi_nam_dinh_1897_choi_canh.jpg", "ref_s2_truong_thi_nam_dinh.jpg", "REF_SCENE", "Tư liệu quy mô trường thi Nam Định 1897"),
    ("10_bien_nguoi_nghe_xuong_danh_1897.jpg", "ref_s3_bien_nguoi_xuong_danh.jpg", "REF_SCENE", "Tư liệu biển người nghe xướng danh 1897"),
    ("13_nhom_nho_nguoi_do_sau_xuong_danh_1897.jpg", "ref_s4_nhom_nho_do_dat.jpg", "REF_SCENE", "Tư liệu nhóm nhỏ đỗ đạt sau xướng danh 1897"),
]


async def prepare() -> dict[str, Any]:
    cfg = load_settings()
    runtime_dir = (REPO_ROOT / ".scratch" / "dag_runtime").resolve()
    engine = create_db_engine(cfg.database_url)
    session_factory = create_session_factory(engine)

    try:
        async with session_factory() as session:
            # 1. Seed Theme + StylePack v2.0 + 14 Ontologies + LUT .cube + Series + Episode 9:16
            seeded = await seed_bundle_into_db(session, SEED_DIR)
            ep_id = seeded["episode_id"]
            ver_id = seeded["style_pack_version_id"]
            series_id = seeded["series_id"]

            # 2. Cấu hình Continuity Bible cấp Series (mô-típ lều chõng tre xuyên suốt)
            series = (await session.execute(select(Series).where(Series.id == series_id))).scalar_one()
            series.aspect_ratio = "9:16"
            series.target_duration_sec = 20
            series.continuity_config_json = {
                "setting_and_time_vi": "Nguyễn sơ (Thế kỷ 19) · Trường thi Nam Định · Đêm mưa lều chõng → Sớm sương → Chiều xướng danh",
                "central_motif_vi": "lều chõng tre",
                "central_motif_en": "weathered woven bamboo examination tent (leu chong) and traditional bamboo calligraphy brush on do paper",
                "recurring_props": ["lều chõng tre", "bút lông giấy dó", "đèn dầu đêm trường thi"],
            }

            # 3. Đồng bộ lại 4 cảnh từ seed JSON và đặt source_node_id = None để node_script truyền thẳng đủ 4 cảnh chi tiết
            ep = (await session.execute(select(Episode).where(Episode.id == ep_id))).scalar_one()
            ep_seed = json.loads((SEED_DIR / "episode_01_thi_tu_tai_9x16_20s.json").read_text(encoding="utf-8"))
            seed_shots_by_idx = {int(item["shot_index"]): item for item in ep_seed.get("shots", [])}
            ep.raw_script_vi = ep_seed.get("raw_script_vi", ep.raw_script_vi)
            ep.narration_script_vi = " ".join(
                s["narration_line_vi"].strip() for s in ep_seed.get("shots", []) if s.get("narration_line_vi", "").strip()
            )
            shots = list(
                (await session.execute(select(Shot).where(Shot.episode_id == ep_id).order_by(Shot.shot_index.asc()))).scalars()
            )
            for sh in shots:
                sh.source_node_id = None
                s_data = seed_shots_by_idx.get(sh.shot_index)
                if s_data:
                    sh.duration_sec = float(s_data["duration_sec"])
                    sh.shot_type = s_data["shot_type"]
                    sh.camera_motion = s_data["camera_motion"]
                    sh.scene_desc_vi = s_data["scene_desc_vi"]
                    sh.narration_line_vi = s_data["narration_line_vi"]
                    sh.sfx_cue_vi = s_data.get("sfx_cue_vi", sh.sfx_cue_vi)

            # 4. Copy 4 ảnh tư liệu thật vào uploads/ref/ của tập & đăng ký StylePackAsset
            ref_upload_dir = runtime_dir / ep_id / "uploads" / "ref"
            ref_upload_dir.mkdir(parents=True, exist_ok=True)
            ref_r2_keys: list[str] = []
            for src_name, dst_name, asset_type, label_vi in REF_SELECTION:
                src_path = SEED_DIR / "refs" / src_name
                if not src_path.is_file():
                    continue
                dst_path = ref_upload_dir / dst_name
                shutil.copy2(src_path, dst_path)
                r2_key = f"episodes/{ep_id}/uploads/ref/{dst_name}"
                ref_r2_keys.append(str(dst_path))
                existing_asset = (
                    await session.execute(
                        select(StylePackAsset).where(
                            StylePackAsset.style_pack_version_id == ver_id,
                            StylePackAsset.r2_key == r2_key,
                        )
                    )
                ).scalar_one_or_none()
                if existing_asset is None:
                    session.add(
                        StylePackAsset(
                            style_pack_version_id=ver_id,
                            asset_type=asset_type,
                            name_vi=label_vi,
                            r2_key=r2_key,
                            file_size_bytes=dst_path.stat().st_size,
                            metadata_json={"local_path": str(dst_path), "source": "wikimedia_commons"},
                            is_secret_ip=False,
                            lifecycle_status="validated",
                        )
                    )

            # Đăng ký 1 placeholder IMAGE_LORA trạng thái 'planned' (trung thực chưa train)
            planned_lora_key = "loras/secret_vault/dai-viet-thi-huong-tu-tai/vn_khoacu_tutai_style_v01.safetensors.enc"
            existing_lora = (
                await session.execute(
                    select(StylePackAsset).where(
                        StylePackAsset.style_pack_version_id == ver_id,
                        StylePackAsset.r2_key == planned_lora_key,
                    )
                )
            ).scalar_one_or_none()
            if existing_lora is None:
                session.add(
                    StylePackAsset(
                        style_pack_version_id=ver_id,
                        asset_type="IMAGE_LORA",
                        name_vi="LoRA Thi Hương — Tú Tài Đại Việt (chờ thu thập 40–50 ảnh train)",
                        r2_key=planned_lora_key,
                        is_secret_ip=True,
                        lifecycle_status="planned",
                        metadata_json={"trigger_token": "vn_khoacu_tutai_style"},
                    )
                )

            # 5. Cập nhật DAG Graph sang cấu hình V2 tối ưu sẵn
            graph = copy.deepcopy(ep.dag_graph_json or {"nodes": [], "edges": []})
            # Đổi sang luồng Audio-First: ngắt e_vid_aud, thêm e_aud_vid
            edges = [e for e in graph.get("edges", []) if e.get("id") not in ("e_vid_aud", "e_aud_vid")]
            edges.append(
                {
                    "id": "e_aud_vid",
                    "source": "node_gen_aud",
                    "sourceHandle": "out_aud",
                    "target": "node_gen_vid",
                    "targetHandle": "in_aud",
                    "portType": "audio",
                }
            )
            graph["edges"] = edges

            for n in graph.get("nodes", []):
                ntype = n.get("type")
                ncfg = n.setdefault("config", {})
                if ntype == "ref_image":
                    ncfg["ref_r2_keys"] = ref_r2_keys
                elif ntype == "ai_director":
                    ncfg.update({"use_llm": False, "shot_count": 4, "audio_first_auto_fit": True})
                elif ntype == "gen_keyframe":
                    ncfg.update(
                        {
                            "width": 928,
                            "height": 1664,
                            "steps": 24,
                            "base_seed": 420000,
                            "ref_mode": "CHARACTER_LOCK",
                        }
                    )
                elif ntype == "gen_audio":
                    ncfg.update({"voice_id": "", "target_lufs": -14.0, "sfx_mode": "COMMERCIAL_SAFE"})
                elif ntype == "gen_video":
                    ncfg.update(
                        {
                            "width": 480,
                            "height": 832,
                            "fps": 16,
                            "frames": 81,
                            "sampler_preset": "QUALITY_NEGATIVE_GUARD",
                            "steps": 8,
                            "high_end_step": 4,
                            "high_noise_cfg": 3.5,
                            "low_noise_cfg": 1.0,
                            "lightx2v_strength": 0.0,
                        }
                    )
                elif ntype == "post_export":
                    ncfg.update({"export_mode": "MASTER_RENDER", "tail_trim_sec": 0.3})

            ep.dag_graph_json = graph

            # 6. Khởi tạo EditProject cấu hình hậu kỳ điện ảnh V2
            edit_proj = (
                await session.execute(select(EditProject).where(EditProject.episode_id == ep_id))
            ).scalar_one_or_none()
            post_filters = {
                "apply_lut": True,
                "grain_strength": 6,
                "j_cut_sec": 0.35,
                "enable_ambient_bed": True,
                "upscale_mode": "LANCZOS_1080P",
                "target_fps": 16,
                "interpolation_mode": "NONE",
            }
            sub_style = {"safe_zone_margin_v": 110, "safe_zone_margin_r": 36, "font_size": 26}
            if edit_proj is None:
                session.add(
                    EditProject(
                        episode_id=ep_id,
                        visual_filters_json=post_filters,
                        subtitle_style_json=sub_style,
                        cut_mode="MASTER_FILTER",
                    )
                )
            else:
                edit_proj.visual_filters_json = post_filters
                edit_proj.subtitle_style_json = sub_style
                edit_proj.cut_mode = "MASTER_FILTER"

            await session.commit()

            # 7. Chạy thử thực tế P0_LLM (script + stylepack + ref + ai_director) & Structured AI QA 6 trục
            runners = DAGNodeRunners(
                cfg, gpu_backend=LocalArtifactGPUBackend(runtime_dir), work_dir=runtime_dir
            )
            executor = DAGDataflowExecutor(runners)
            p0_res = await executor.execute_all(
                session, ep, force=True, stop_after_phase="P0_LLM"
            )
            await session.refresh(ep)
            shots_after = list(
                (await session.execute(select(Shot).where(Shot.episode_id == ep_id).order_by(Shot.shot_index.asc()))).scalars()
            )
            qa_report = evaluate_episode_structured_qa(
                episode_id=ep_id,
                shots=[
                    {
                        "shot_index": sh.shot_index,
                        "duration_sec": float(sh.duration_sec),
                        "shot_type": sh.shot_type,
                        "camera_motion": sh.camera_motion,
                        "scene_desc_vi": sh.scene_desc_vi,
                        "narration_line_vi": sh.narration_line_vi,
                        "compiled_image_prompt": sh.compiled_image_prompt,
                        "compiled_video_prompt": sh.compiled_video_prompt,
                        "compiled_negative_prompt": sh.compiled_negative_prompt,
                        "selected_keyframe_render_id": sh.selected_keyframe_render_id,
                    }
                    for sh in shots_after
                ],
                dag_graph=ep.dag_graph_json,
                dag_node_outputs=ep.dag_node_outputs_json,
            )

            director_preview = (
                (p0_res["node_outputs"].get("node_ai_director") or {}).get("preview") or {}
            )
            summary = {
                **seeded,
                "title_vi": ep.title_vi,
                "aspect_ratio": "9:16",
                "refs_attached_count": len(ref_r2_keys),
                "total_narration_words": director_preview.get("total_narration_words"),
                "has_narration_overflow": director_preview.get("has_narration_overflow"),
                "opening_hook_warning_vi": director_preview.get("opening_hook_warning_vi"),
                "central_motif_vi": (director_preview.get("continuity_bible") or {}).get("central_motif_vi"),
                "qa_overall_score": qa_report.overall_score,
                "qa_pass_recommended": qa_report.pass_recommended,
                "qa_issue_codes": [i.code for i in qa_report.issues],
            }
            READY_OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(json.dumps(summary, ensure_ascii=False, indent=2))
            return summary
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(prepare())
