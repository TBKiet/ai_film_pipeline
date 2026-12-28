#!/usr/bin/env python3
"""Benchmark kiểm chứng production 20 tập (0đ GPU): không mất job, partial reuse, OOM/crash recovery & STALE."""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.api.config import Settings
from apps.api.db.models import RenderJob
from apps.api.db.seed import seed_all_discovered_bundles
from apps.api.main import create_app
from apps.api.modules.dag_engine.job_queue import PersistentJobQueue
from apps.api.modules.dag_engine.live_gpu_backend import LiveStudioGPUBackend
from apps.api.modules.dag_engine.runners import LocalArtifactGPUBackend
from apps.api.modules.dag_engine.validator import DAGNode
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(math.ceil((pct / 100.0) * len(ordered))) - 1))
    return round(ordered[idx], 2)


def run_benchmark(num_episodes: int = 20) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as td:
        tmp_path = Path(td)
        settings = Settings(
            database_url=f"sqlite+aiosqlite:///{tmp_path / 'bench.db'}",
            vault_aes256_master_key=VaultCrypto.generate_master_key(),
        )
        app = create_app(
            settings=settings,
            auto_create_schema=True,
            gpu_backend=LocalArtifactGPUBackend(tmp_path / "rt"),
            work_dir=tmp_path / "rt",
        )
        with TestClient(app) as client:
            async def _seed():
                async with app.state.session_factory() as s:
                    return await seed_all_discovered_bundles(s)

            seeded = asyncio.run(_seed())[0]
            series_id = seeded["series_id"]
            ver_id = seeded["style_pack_version_id"]
            theme_id = seeded["theme_id"]

            theme = next(t for t in client.get("/api/v1/themes").json() if t["id"] == theme_id)
            brief_defaults: dict[str, Any] = {}
            for field in (theme.get("brief_schema_json") or {}).get("fields") or []:
                if field.get("type") == "select" and field.get("options"):
                    brief_defaults[field["key"]] = field["options"][0]
                else:
                    brief_defaults[field["key"]] = "mẫu"

            # 1. Tạo & chạy lô num_episodes tập (chế độ KEYFRAME_ONLY gom pha nhanh)
            create_resp = client.post(
                f"/api/v1/series/{series_id}/episodes/batch-create",
                json={
                    "style_pack_version_id": ver_id,
                    "require_golden": False,
                    "episodes": [
                        {
                            "episode_number": 100 + i,
                            "title_vi": f"Benchmark Tập #{i + 1}",
                            "raw_script_vi": f"Cảnh mở đầu {i + 1}. Cảnh trung cảnh. Cảnh cận đạo cụ. Cảnh kết.",
                            "dynamic_brief_values": brief_defaults,
                        }
                        for i in range(num_episodes)
                    ],
                },
            )
            assert create_resp.status_code == 201
            ep_ids = [e["id"] for e in create_resp.json()["created_episodes"]]

            latencies_ms: list[float] = []
            succeeded = 0
            for ep_id in ep_ids:
                t0 = time.monotonic()
                run_r = client.post(
                    f"/api/v1/episodes/{ep_id}/graph/run-all",
                    json={"force": False, "stop_after_phase": "P1_IMAGE"},
                )
                latencies_ms.append((time.monotonic() - t0) * 1000.0)
                if run_r.status_code == 200 and not run_r.json().get("failed_node_ids"):
                    succeeded += 1

            # 2. Kiểm chứng sửa prompt chỉ đánh dấu STALE đúng nhánh phụ thuộc
            sample_ep_id = ep_ids[0]
            ep_det = client.get(f"/api/v1/episodes/{sample_ep_id}").json()
            graph = ep_det["dag_graph_json"]
            for n in graph["nodes"]:
                if n["id"] == "node_script":
                    n["config"]["raw_script_vi"] = "Nội dung cập nhật mới cho kiểm chứng STALE."
            stale_save = client.put(f"/api/v1/episodes/{sample_ep_id}/graph", json=graph).json()
            stale_ids = set(stale_save.get("stale_node_ids") or [])
            stale_isolation_ok = (
                "node_ai_director" in stale_ids
                and "node_gen_kf" in stale_ids
                and "node_style" not in stale_ids
                and "node_ref" not in stale_ids
            )

            # 3. Kiểm chứng partial shot reuse (chạy lại gen_keyframe khi không đổi -> 0 shot render lại)
            rerun_same = client.post(
                f"/api/v1/episodes/{ep_ids[1]}/graph/nodes/node_gen_kf/run",
                json={"force": False},
            ).json()
            partial_shot_reuse_ok = "node_gen_kf" in (rerun_same.get("cached_node_ids") or [])

            # 4. Kiểm chứng Crash Recovery cho job RUNNING quá hạn lease
            async def _crash_test() -> bool:
                async with app.state.session_factory() as s:
                    stuck = RenderJob(
                        job_type="DAG_GEN_KEYFRAME",
                        episode_id=ep_ids[0],
                        node_id="node_gen_kf",
                        status="RUNNING",
                        worker_id="dead-worker-1",
                        lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=5),
                        max_retries=3,
                    )
                    s.add(stuck)
                    await s.commit()
                    await s.refresh(stuck)
                    rec = await PersistentJobQueue().recover_stale_jobs(s)
                    return stuck.id in rec["requeued_ids"]

            crash_recovery_ok = asyncio.run(_crash_test())

            # 5. Kiểm chứng OOM Recovery tự free_memory và retry thành công
            png = tmp_path / "ok.png"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=#223344:s=128x128:d=0.1",
                    "-frames:v", "1", str(png),
                ],
                check=True,
            )
            fake_comfy = MagicMock()
            fake_comfy.queue_prompt.side_effect = ["p1", "p2"]
            fake_comfy.wait_for_outputs.side_effect = [
                RuntimeError("CUDA out of memory while allocating tensor"),
                {
                    "outputs": {"11": {"images": [{"filename": "ok.png", "subfolder": "", "type": "output"}]}},
                    "gpu_cost_usd": 0.001,
                },
            ]
            fake_comfy.download_output_file.return_value = png.read_bytes()
            fake_comfy.get_vram_stats.return_value = {
                "device_name": "Mock A100",
                "vram_total_gb": 80.0,
                "vram_free_gb": 60.0,
                "vram_used_gb": 20.0,
                "utilization_pct": 25.0,
            }
            live = LiveStudioGPUBackend(
                Settings(), work_dir=tmp_path / "oom", real_media_dir=tmp_path / "none", upload_to_r2=False
            )
            live._try_live_comfy_client = lambda: fake_comfy  # type: ignore[method-assign]
            oom_out = asyncio.run(
                live.generate_keyframes(
                    episode_id="ep_oom",
                    node=DAGNode(id="kf_oom", type="gen_keyframe"),
                    shots_payload=[{"shot_index": 1, "compiled_image_prompt": "dawn"}],
                    style_payload=None,
                    ref_payload=None,
                )
            )
            oom_recovery_ok = (
                oom_out.preview["backend_mode"] == "LIVE_VAST_A100"
                and fake_comfy.free_memory.call_count == 1
            )

            cost_summary = client.get("/api/v1/costs/summary").json()
            return {
                "episodes_requested": num_episodes,
                "succeeded_count": succeeded,
                "lost_jobs": num_episodes - succeeded,
                "success_rate": round(succeeded / max(1, num_episodes), 4),
                "p50_ms": _percentile(latencies_ms, 50),
                "p95_ms": _percentile(latencies_ms, 95),
                "stale_isolation_ok": stale_isolation_ok,
                "partial_shot_reuse_ok": partial_shot_reuse_ok,
                "crash_recovery_ok": crash_recovery_ok,
                "oom_recovery_ok": oom_recovery_ok,
                "cost_per_successful_episode_usd": cost_summary["cost_per_successful_episode_usd"],
            }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--episodes", type=int, default=20)
    args = parser.parse_args()
    report = run_benchmark(num_episodes=args.episodes)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    ok = (
        report["succeeded_count"] == args.episodes
        and report["lost_jobs"] == 0
        and report["stale_isolation_ok"]
        and report["partial_shot_reuse_ok"]
        and report["crash_recovery_ok"]
        and report["oom_recovery_ok"]
    )
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
