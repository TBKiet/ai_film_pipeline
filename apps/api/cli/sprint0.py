"""CLI điều phối Sprint 0: smoke-check, check-models, compile-prompts, assemble-demo, prepare-dataset, run-pilot."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from apps.api.config import REPO_ROOT, load_settings
from apps.api.modules.editor_ffmpeg.assembler import (
    build_trimmed_segments,
    capture_snapshot_png,
    export_lossless,
    export_master,
    generate_forced_aligned_srt,
)
from apps.api.modules.llm_director.adapter import create_llm_adapter
from apps.api.modules.llm_director.prompt_compiler import DataDrivenPromptCompiler
from apps.api.modules.llm_director.vision_video_qa import CulturalVisionVideoQA
from apps.api.modules.lora_trainer.collector import collect_curated_dataset
from apps.api.modules.lora_trainer.pipeline import (
    audit_dataset_dir,
    auto_caption_dataset,
    build_aitoolkit_config,
    write_aitoolkit_yaml,
)
from apps.api.modules.themes_packs.loader import load_seed_bundle
from apps.api.modules.themes_packs.r2_storage import R2StorageClient, load_models_manifest
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto
from apps.api.modules.vast_ssh.vast_client import VastAPIClient

MANIFEST_PATH = REPO_ROOT / "workers" / "vast-a100-comfy" / "models_manifest.json"


def _cmd_smoke_check(_: argparse.Namespace) -> int:
    settings = load_settings()
    report: dict[str, Any] = {
        "local_ssh_key": {},
        "vault_aes256_key": {},
        "llm_api": {},
        "cloudflare_r2": {},
        "vast_ai": {},
    }

    # 1. SSH key cục bộ
    priv = settings.expanded_ssh_private_key_path
    pub = settings.expanded_ssh_public_key_path
    report["local_ssh_key"] = {
        "ok": priv.exists() and pub.exists(),
        "path": str(settings.vast_ssh_private_key_path),
        "private_exists": priv.exists(),
        "public_exists": pub.exists(),
    }

    # 2. Khóa AES-256 IP Vault (chỉ kiểm tra round-trip, 0% in khóa)
    if settings.has_vault_key:
        try:
            crypto = VaultCrypto(settings.vault_aes256_master_key.get_secret_value())
            sample = b"vnfilm-vault-roundtrip-check"
            ok = crypto.decrypt_bytes(crypto.encrypt_bytes(sample)) == sample
            report["vault_aes256_key"] = {"ok": ok, "status": "READY"}
        except Exception as exc:  # noqa: BLE001
            report["vault_aes256_key"] = {
                "ok": False,
                "status": "INVALID",
                "error": settings.redact_secrets(str(exc)),
            }
    else:
        report["vault_aes256_key"] = {"ok": False, "status": "MISSING"}

    # 3. Active LLM API (OpenAI hoặc Gemini qua LLMProviderAdapter)
    if settings.has_active_llm:
        try:
            adapter = create_llm_adapter(settings, role="fast")
            report["llm_api"] = {
                "provider": settings.llm_provider,
                "status": "CONNECTED",
                **adapter.smoke_check(),
            }
        except Exception as exc:  # noqa: BLE001
            report["llm_api"] = {
                "provider": settings.llm_provider,
                "ok": False,
                "status": "ERROR",
                "error": settings.redact_secrets(str(exc)),
            }
    else:
        report["llm_api"] = {
            "provider": settings.llm_provider,
            "ok": False,
            "status": "WAITING_FOR_KEY",
        }

    # 4. Cloudflare R2 (2 buckets)
    if settings.has_r2:
        try:
            r2 = R2StorageClient(settings)
            m_res = r2.smoke_test_bucket(settings.r2_bucket_models)
            v_res = r2.smoke_test_bucket(settings.r2_bucket_vault)
            report["cloudflare_r2"] = {
                "ok": bool(m_res["ok"] and v_res["ok"]),
                "status": "CONNECTED",
                "buckets": [m_res, v_res],
            }
        except Exception as exc:  # noqa: BLE001
            report["cloudflare_r2"] = {
                "ok": False,
                "status": "ERROR",
                "error": settings.redact_secrets(str(exc)),
            }
    else:
        report["cloudflare_r2"] = {"ok": False, "status": "WAITING_FOR_KEY"}

    # 5. Vast.ai API (tự động gắn SSH key + lấy số dư + lọc máy A100 80GB an toàn)
    if settings.has_vast:
        try:
            vast = VastAPIClient(
                settings.vast_api_key.get_secret_value(),
                daily_budget_cap_usd=settings.vast_daily_budget_cap_usd,
            )
            account_balance: dict[str, Any] | None = None
            try:
                account_balance = vast.get_account_balance()
            except Exception:  # noqa: BLE001
                account_balance = None
            ssh_sync: dict[str, Any] = {"ok": False, "action": "missing_local_pub_key"}
            if pub.exists():
                ssh_sync = vast.ensure_ssh_key_registered(pub.read_text(encoding="utf-8"))
            offers = vast.search_a100_offers(min_disk_gb=settings.vast_default_disk_gb, limit=10)
            report["vast_ai"] = {
                "ok": True,
                "status": "CONNECTED",
                "account_balance": account_balance,
                "ssh_key_sync": ssh_sync,
                "safe_a100_offers_count": len(offers),
                "cheapest_offer": offers[0].model_dump() if offers else None,
            }
        except Exception as exc:  # noqa: BLE001
            report["vast_ai"] = {
                "ok": False,
                "status": "ERROR",
                "error": settings.redact_secrets(str(exc)),
            }
    else:
        report["vast_ai"] = {"ok": False, "status": "WAITING_FOR_KEY"}

    output = settings.redact_secrets(json.dumps(report, ensure_ascii=False, indent=2))
    print(output)
    return 0


def _cmd_check_models(args: argparse.Namespace) -> int:
    manifest = load_models_manifest(MANIFEST_PATH)
    models = manifest.get("models", [])
    prod_models = [m for m in models if not m.get("optional_benchmark_only")]
    bench_models = [m for m in models if m.get("optional_benchmark_only")]
    summary: dict[str, Any] = {
        "bucket": manifest.get("bucket_name"),
        "commercial_default_count": len(prod_models),
        "optional_noncommercial_count": len(bench_models),
        "total_commercial_gb": round(sum(float(m.get("approx_size_gb", 0)) for m in prod_models), 1),
    }
    settings = load_settings()
    if settings.has_r2:
        r2 = R2StorageClient(settings)
        summary["r2_sync_status"] = r2.verify_models_mirror(
            MANIFEST_PATH, include_noncommercial=bool(args.include_noncommercial)
        )
    else:
        summary["r2_sync_status"] = "WAITING_FOR_R2_KEYS"
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def _cmd_compile_prompts(args: argparse.Namespace) -> int:
    bundle = load_seed_bundle(Path(args.seed))
    settings = load_settings()
    use_llm = (not args.offline) and settings.has_active_llm
    adapter = create_llm_adapter(settings, role="fast") if use_llm else None
    compiler = DataDrivenPromptCompiler(llm_adapter=adapter)
    result = compiler.compile_episode(bundle, use_llm=use_llm)
    text = result.model_dump_json(indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


def _cmd_assemble_demo(args: argparse.Namespace) -> int:
    """Chạy thử cục bộ pipeline hậu kỳ FFmpeg Lossless + Master (-14 LUFS) + Snapshot PNG + optional QA."""
    bundle = load_seed_bundle(Path(args.seed))
    out_dir = Path(args.out)
    clips_dir = out_dir / "synthetic_clips"
    clips_dir.mkdir(parents=True, exist_ok=True)

    colors = ["0x5c3a28", "0x3c4734", "0x6a4b32", "0x2e353d"]
    clip_paths: list[Path] = []
    for idx, shot in enumerate(bundle.episode.shots, start=1):
        clip = clips_dir / f"shot_{idx:02d}.mp4"
        color = colors[(idx - 1) % len(colors)]
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", f"color=c={color}:s=540x960:r=24:d={shot.duration_sec}",
                "-f", "lavfi", "-i", f"sine=frequency={220 + idx * 45}:duration={shot.duration_sec}",
                "-c:v", "libx264", "-g", "12", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                str(clip),
            ],
            check=True,
        )
        clip_paths.append(clip)

    total_est = sum(s.duration_sec for s in bundle.episode.shots)
    vo_wav = clips_dir / "vo.wav"
    sfx_wav = clips_dir / "sfx.wav"
    bgm_wav = clips_dir / "bgm.wav"
    for target, freq, vol in ((vo_wav, 320, 0.25), (sfx_wav, 140, 0.08), (bgm_wav, 196, 0.12)):
        subprocess.run(
            [
                "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={total_est}",
                "-af", f"volume={vol}", "-ar", "48000", str(target),
            ],
            check=True,
        )

    preset = bundle.style_pack.post_preset_json
    segments = build_trimmed_segments(
        clip_paths,
        [s.narration_line_vi for s in bundle.episode.shots],
        tail_trim_sec=float(preset.get("tail_trim_sec", 0.3)),
    )
    srt_path = generate_forced_aligned_srt(segments, out_dir / "subtitle_vn.srt")
    lossless_res = export_lossless(segments, out_dir / "output_lossless.mp4", subtitle_srt_path=srt_path)

    lut_rel = str(preset.get("lut_file") or "")
    lut_path = (Path(bundle.seed_dir) / lut_rel) if lut_rel else None
    master_res = export_master(
        segments,
        out_dir / "output_master_9x16.mp4",
        vo_audio_path=vo_wav,
        sfx_audio_path=sfx_wav,
        bgm_audio_path=bgm_wav,
        lut_cube_path=lut_path,
        subtitle_srt_path=srt_path,
        grain_strength=int(preset.get("grain_strength", 8)),
        subtitle_font=str(preset.get("subtitle_font", "Arial Unicode MS")),
        subtitle_font_size=int(preset.get("subtitle_font_size", 20)),
        safe_zone_margin_v=int(preset.get("safe_zone_margin_v", 75)),
        safe_zone_margin_r=int(preset.get("safe_zone_margin_r", 90)),
        target_lufs=float(preset.get("target_lufs", -14.0)),
    )
    snap_path = capture_snapshot_png(
        Path(master_res.output_video_path), 2.0, out_dir / "snapshot_ref.png"
    )
    payload: dict[str, Any] = {
        "lossless": lossless_res.model_dump(),
        "master": master_res.model_dump(),
        "snapshot_png": str(snap_path),
    }

    if args.run_qa:
        settings = load_settings()
        if not settings.has_active_llm:
            payload["qa"] = {"status": "WAITING_FOR_LLM_KEY"}
        else:
            adapter = create_llm_adapter(settings, role="fast")
            qa = CulturalVisionVideoQA(adapter)
            kf_qa = qa.evaluate_keyframe(
                snap_path, bundle.style_pack, bundle.episode.shots[0].scene_desc_vi
            )
            vid_qa = qa.evaluate_video(
                Path(master_res.output_video_path),
                bundle.style_pack,
                bundle.episode.raw_script_vi,
            )
            payload["qa"] = {
                "provider": settings.llm_provider,
                "keyframe_qa": kf_qa.model_dump(),
                "video_qa": vid_qa.model_dump(),
            }

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def _cmd_prepare_dataset(args: argparse.Namespace) -> int:
    bundle = load_seed_bundle(Path(args.seed))
    images_dir = Path(args.images_dir)
    report = audit_dataset_dir(images_dir)
    cfg = build_aitoolkit_config(bundle.style_pack)
    yaml_path = write_aitoolkit_yaml(cfg, Path(args.out_yaml))
    result: dict[str, Any] = {
        "audit": report.model_dump(),
        "aitoolkit_yaml": str(yaml_path),
    }
    if args.auto_caption:
        settings = load_settings()
        if not settings.has_active_llm:
            print(
                f"Thiếu API key cho LLM_PROVIDER='{settings.llm_provider}' để chạy --auto-caption.",
                file=sys.stderr,
            )
            return 2
        adapter = create_llm_adapter(settings, role="fast")
        result["auto_caption"] = auto_caption_dataset(images_dir, bundle.style_pack, adapter)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def _cmd_collect_dataset(args: argparse.Namespace) -> int:
    bundle = load_seed_bundle(Path(args.seed))
    settings = load_settings()
    if not settings.has_active_llm:
        print(
            f"Thiếu API key cho LLM_PROVIDER='{settings.llm_provider}' để lọc & auto-caption dataset.",
            file=sys.stderr,
        )
        return 2
    adapter = create_llm_adapter(settings, role="fast")
    r2_client = R2StorageClient(settings) if (args.upload_r2 and settings.has_r2) else None
    result = collect_curated_dataset(
        Path(args.seed),
        bundle.style_pack,
        Path(args.out),
        adapter,
        r2_client=r2_client,
    )
    print(result.model_dump_json(indent=2))
    return 0


def _cmd_run_pilot(args: argparse.Namespace) -> int:
    settings = load_settings()
    missing: list[str] = []
    if not settings.has_active_llm:
        missing.append(f"{settings.llm_provider.upper()}_API_KEY")
    if not settings.has_r2:
        missing.append("R2_ACCOUNT_ID / R2_ACCESS_KEY_ID / R2_SECRET_ACCESS_KEY")
    if not settings.has_vast:
        missing.append("VAST_API_KEY")
    if missing:
        print(
            json.dumps(
                {
                    "status": "WAITING_FOR_CLOUD_CREDENTIALS",
                    "missing": missing,
                    "seed": args.seed,
                    "message_vi": "Cần cấp đủ khóa đám mây ở trên trước khi thuê GPU Vast.ai A100 và chạy Pilot đầu-cuối.",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    print(
        json.dumps(
            {
                "status": "READY_TO_PROVISION",
                "seed": args.seed,
                "message_vi": "Đủ thông tin kết nối. Bước tiếp theo: chạy smoke-check và xác nhận khởi tạo máy Vast.ai A100 80GB.",
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="vnfilm-sprint0",
        description="CLI điều phối Sprint 0 — Phim Trường AI Việt",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_smoke = sub.add_parser("smoke-check", help="Kiểm tra khóa cục bộ & kết nối 3 dịch vụ lõi")
    p_smoke.set_defaults(func=_cmd_smoke_check)

    p_models = sub.add_parser("check-models", help="Kiểm tra manifest Base Models & R2 Models Mirror")
    p_models.add_argument("--include-noncommercial", action="store_true")
    p_models.set_defaults(func=_cmd_check_models)

    p_compile = sub.add_parser("compile-prompts", help="Biên dịch kịch bản 20s bằng Prompt Ontology")
    p_compile.add_argument("--seed", required=True)
    p_compile.add_argument("--offline", action="store_true")
    p_compile.add_argument("--out", default="")
    p_compile.set_defaults(func=_cmd_compile_prompts)

    p_demo = sub.add_parser("assemble-demo", help="Chạy thử FFmpeg Lossless + Master (-14 LUFS) cục bộ")
    p_demo.add_argument("--seed", required=True)
    p_demo.add_argument("--out", required=True)
    p_demo.add_argument("--run-qa", action="store_true")
    p_demo.set_defaults(func=_cmd_assemble_demo)

    p_ds = sub.add_parser("prepare-dataset", help="Kiểm tra dataset LoRA & sinh YAML cho ai-toolkit")
    p_ds.add_argument("--seed", required=True)
    p_ds.add_argument("--images-dir", required=True)
    p_ds.add_argument("--out-yaml", default=".scratch/sprint-0/aitoolkit_config.yaml")
    p_ds.add_argument("--auto-caption", action="store_true")
    p_ds.set_defaults(func=_cmd_prepare_dataset)

    p_collect = sub.add_parser("collect-dataset", help="Tự động gom, lọc Vision & Auto-Caption ảnh tư liệu")
    p_collect.add_argument("--seed", required=True)
    p_collect.add_argument("--out", required=True)
    p_collect.add_argument("--upload-r2", action="store_true")
    p_collect.set_defaults(func=_cmd_collect_dataset)

    p_pilot = sub.add_parser("run-pilot", help="Kiểm tra điều kiện & chạy Pilot trên Vast.ai A100 80GB")
    p_pilot.add_argument("--seed", required=True)
    p_pilot.set_defaults(func=_cmd_run_pilot)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
