#!/usr/bin/env python3
"""Script A/B Test thực nghiệm cho (A) cơ chế ảnh Ref & (B) cấu hình Wan 2.2 cfg > 1.0.

Chạy kiểm định payload JSON không tốn GPU:
    python scripts/ab_test_ref_and_wan_cfg.py --dry-run

Chạy trực tiếp qua SSH Tunnel ComfyUI A100:
    python scripts/ab_test_ref_and_wan_cfg.py --comfy-url http://127.0.0.1:18188 --mode all
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from apps.api.modules.comfy_client.client import ComfyHeadlessClient
from apps.api.modules.comfy_client.workflow_loader import build_workflow_payload

WORKFLOWS_DIR = REPO_ROOT / "workers" / "vast-a100-comfy" / "workflows"


def build_ref_ab_variants(
    *,
    prompt: str,
    negative_prompt: str,
    ref_image_a: str,
    ref_image_b: str,
    seed: int = 420001,
    width: int = 720,
    height: int = 1280,
) -> list[dict[str, Any]]:
    variants: list[dict[str, Any]] = []
    for label, ref_img in (("ref_a", ref_image_a), ("ref_b", ref_image_b)):
        # IMG2IMG denoise=1.0 vs denoise=0.75
        for den in (1.0, 0.75):
            payload, meta = build_workflow_payload(
                "qwen_image_keyframe_api.json",
                {
                    "__POSITIVE_PROMPT__": prompt,
                    "__NEGATIVE_PROMPT__": negative_prompt,
                    "__WIDTH__": width,
                    "__HEIGHT__": height,
                    "__STEPS__": 20,
                    "__DENOISE__": den,
                    "__SEED__": seed,
                    "__REF_IMAGE__": ref_img,
                },
                workflows_dir=WORKFLOWS_DIR,
            )
            variants.append(
                {
                    "experiment": "ref",
                    "variant": f"img2img_denoise_{den:.2f}_{label}",
                    "workflow_id": meta["workflow_id"],
                    "payload": payload,
                }
            )

        # Qwen-Image-Edit ReferenceLatent (denoise=1.0)
        edit_payload, edit_meta = build_workflow_payload(
            "qwen_image_edit_ref_api.json",
            {
                "__POSITIVE_PROMPT__": prompt,
                "__NEGATIVE_PROMPT__": negative_prompt,
                "__WIDTH__": width,
                "__HEIGHT__": height,
                "__STEPS__": 20,
                "__SEED__": seed,
                "__REF_IMAGE__": ref_img,
            },
            workflows_dir=WORKFLOWS_DIR,
        )
        variants.append(
            {
                "experiment": "ref",
                "variant": f"qwen_edit_ref_latent_{label}",
                "workflow_id": edit_meta["workflow_id"],
                "payload": edit_payload,
            }
        )

    # STYLE_COLOR_ANCHOR baseline (no VAEEncode)
    anchor_payload, anchor_meta = build_workflow_payload(
        "qwen_image_keyframe_api.json",
        {
            "__POSITIVE_PROMPT__": f"{prompt}, color and lighting anchor: muted warm low-key",
            "__NEGATIVE_PROMPT__": negative_prompt,
            "__WIDTH__": width,
            "__HEIGHT__": height,
            "__STEPS__": 20,
            "__SEED__": seed,
            "__REF_IMAGE__": "",
        },
        workflows_dir=WORKFLOWS_DIR,
    )
    variants.append(
        {
            "experiment": "ref",
            "variant": "style_color_anchor_text",
            "workflow_id": anchor_meta["workflow_id"],
            "payload": anchor_payload,
        }
    )
    return variants


def build_wan_cfg_ab_variants(
    *,
    prompt: str,
    negative_prompt: str,
    input_image: str,
    seed: int = 420001,
    width: int = 480,
    height: int = 832,
    frames: int = 49,
    fps: int = 16,
) -> list[dict[str, Any]]:
    fast_payload, meta = build_workflow_payload(
        "wan22_a14b_i2v_api.json",
        {
            "__POSITIVE_PROMPT__": prompt,
            "__NEGATIVE_PROMPT__": negative_prompt,
            "__INPUT_IMAGE__": input_image,
            "__WIDTH__": width,
            "__HEIGHT__": height,
            "__FRAMES__": frames,
            "__FPS__": fps,
            "__SEED__": seed,
            "__STEPS__": 4,
            "__HIGH_END_STEP__": 2,
            "__HIGH_NOISE_CFG__": 1.0,
            "__LOW_NOISE_CFG__": 1.0,
            "__LIGHTX2V_STRENGTH__": 1.0,
        },
        workflows_dir=WORKFLOWS_DIR,
    )
    guard_payload, _ = build_workflow_payload(
        "wan22_a14b_i2v_api.json",
        {
            "__POSITIVE_PROMPT__": prompt,
            "__NEGATIVE_PROMPT__": negative_prompt,
            "__INPUT_IMAGE__": input_image,
            "__WIDTH__": width,
            "__HEIGHT__": height,
            "__FRAMES__": frames,
            "__FPS__": fps,
            "__SEED__": seed,
            "__STEPS__": 8,
            "__HIGH_END_STEP__": 4,
            "__HIGH_NOISE_CFG__": 3.5,
            "__LOW_NOISE_CFG__": 1.0,
            "__LIGHTX2V_STRENGTH__": 0.0,
        },
        workflows_dir=WORKFLOWS_DIR,
    )
    return [
        {
            "experiment": "wan_cfg",
            "variant": "FAST_4STEP_cfg1",
            "workflow_id": meta["workflow_id"],
            "high_noise_cfg": 1.0,
            "negative_prompt_active": False,
            "payload": fast_payload,
        },
        {
            "experiment": "wan_cfg",
            "variant": "QUALITY_NEGATIVE_GUARD_steps8_cfg3.5",
            "workflow_id": meta["workflow_id"],
            "high_noise_cfg": 3.5,
            "negative_prompt_active": True,
            "payload": guard_payload,
        },
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="A/B Test Ref Mechanism & Wan 2.2 CFG")
    parser.add_argument("--mode", choices=("all", "ref", "wan-cfg"), default="all")
    parser.add_argument("--dry-run", action="store_true", help="Chỉ sinh & kiểm định JSON, không gọi ComfyUI")
    parser.add_argument("--comfy-url", default="http://127.0.0.1:18188")
    parser.add_argument("--prompt", default="cinematic wide exterior at dawn mist, natural lighting")
    parser.add_argument("--negative", default="neon lights, glossy cgi, watermark")
    parser.add_argument("--ref-a", default="ref_a.png")
    parser.add_argument("--ref-b", default="ref_b.png")
    parser.add_argument("--input-image", default="keyframe_01.png")
    parser.add_argument("--seed", type=int, default=420001)
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    variants: list[dict[str, Any]] = []
    if args.mode in ("all", "ref"):
        variants.extend(
            build_ref_ab_variants(
                prompt=args.prompt,
                negative_prompt=args.negative,
                ref_image_a=args.ref_a,
                ref_image_b=args.ref_b,
                seed=args.seed,
            )
        )
    if args.mode in ("all", "wan-cfg"):
        variants.extend(
            build_wan_cfg_ab_variants(
                prompt=args.prompt,
                negative_prompt=args.negative,
                input_image=args.input_image,
                seed=args.seed,
            )
        )

    report: dict[str, Any] = {
        "dry_run": bool(args.dry_run),
        "mode": args.mode,
        "variant_count": len(variants),
        "variants": [
            {k: v for k, v in item.items() if k != "payload"}
            | {
                "node_count": len(item["payload"]),
                "has_reference_latent": any(
                    n.get("class_type") in ("ReferenceLatent", "TextEncodeQwenImageEditPlus")
                    for n in item["payload"].values()
                    if isinstance(n, dict)
                ),
                "has_lightx2v": any(
                    "lightx2v" in str((n.get("inputs") or {}).get("lora_name", "")).lower()
                    for n in item["payload"].values()
                    if isinstance(n, dict)
                ),
            }
            for item in variants
        ],
    }

    if not args.dry_run:
        comfy = ComfyHeadlessClient(base_url=args.comfy_url)
        live_results: list[dict[str, Any]] = []
        for item in variants:
            pid = comfy.queue_prompt(item["payload"])
            waited = comfy.wait_for_outputs(pid)
            live_results.append(
                {
                    "variant": item["variant"],
                    "prompt_id": pid,
                    "gpu_cost_usd": float(waited.get("gpu_cost_usd", 0.0)),
                }
            )
        report["live_results"] = live_results

    output_json = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output_json, encoding="utf-8")
    else:
        print(output_json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
