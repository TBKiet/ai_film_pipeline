"""Điều phối chạy thật Sprint 0 trên 1x Vast.ai A100 80GB (bảo hiểm try..finally DESTROY)."""

from __future__ import annotations

import argparse
import io
import json
import shlex
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from typing import Any

import httpx

from apps.api.config import REPO_ROOT, Settings, load_settings
from apps.api.modules.comfy_client.client import ComfyHeadlessClient
from apps.api.modules.comfy_client.workflow_loader import build_workflow_payload
from apps.api.modules.llm_director.adapter import create_llm_adapter
from apps.api.modules.llm_director.prompt_compiler import CompiledEpisodeResult
from apps.api.modules.llm_director.vision_video_qa import CulturalVisionVideoQA
from apps.api.modules.lora_trainer.collector import CuratedImageRecord
from apps.api.modules.lora_trainer.pipeline import build_aitoolkit_config
from apps.api.modules.themes_packs.loader import load_seed_bundle
from apps.api.modules.themes_packs.r2_storage import R2StorageClient
from apps.api.modules.themes_packs.vault_crypto import VaultCrypto
from apps.api.modules.vast_ssh.vast_client import VastAPIClient, VastOfferSummary

MANIFEST_PATH = REPO_ROOT / "workers" / "vast-a100-comfy" / "models_manifest.json"
DEFAULT_LOCAL_TUNNEL_PORT = 18188
DEFAULT_SEEDS = [202601, 202602, 202603, 202604]


def _log(msg: str) -> None:
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def _pick_best_offer(offers: list[VastOfferSummary]) -> list[VastOfferSummary]:
    """Ưu tiên offer mạng nhanh (>=2000 Mbps) nếu chênh lệch est_1hr <= $0.35."""
    if not offers:
        return []
    cheapest = offers[0]
    fast_close = [
        o
        for o in offers
        if o.inet_down_mbps >= 2000.0 and (o.estimated_1hr_total_usd - cheapest.estimated_1hr_total_usd) <= 0.35
    ]
    ordered = sorted(fast_close, key=lambda o: (o.estimated_1hr_total_usd, -o.inet_down_mbps))
    for o in offers:
        if o.offer_id not in {x.offer_id for x in ordered}:
            ordered.append(o)
    return ordered


def _ssh_base(ssh_host: str, ssh_port: int, ssh_user: str, key_path: Path) -> list[str]:
    return [
        "ssh",
        "-i",
        str(key_path),
        "-p",
        str(ssh_port),
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        "UserKnownHostsFile=/dev/null",
        "-o",
        "ServerAliveInterval=30",
        "-o",
        "ServerAliveCountMax=4",
        "-o",
        "ConnectTimeout=15",
        f"{ssh_user}@{ssh_host}",
    ]


def _ssh_run(
    ssh_host: str,
    ssh_port: int,
    ssh_user: str,
    key_path: Path,
    remote_cmd: str,
    *,
    timeout_sec: int = 1800,
    check: bool = True,
    input_bytes: bytes | None = None,
) -> subprocess.CompletedProcess[bytes]:
    cmd = _ssh_base(ssh_host, ssh_port, ssh_user, key_path) + [remote_cmd]
    return subprocess.run(
        cmd,
        input=input_bytes,
        capture_output=True,
        timeout=timeout_sec,
        check=check,
    )


def _upload_dir_as_tar(
    ssh_host: str, ssh_port: int, ssh_user: str, key_path: Path, local_dir: Path, remote_dir: str
) -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for path in sorted(local_dir.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts:
                tf.add(path, arcname=str(path.relative_to(local_dir)))
    _ssh_run(
        ssh_host,
        ssh_port,
        ssh_user,
        key_path,
        f"mkdir -p {shlex.quote(remote_dir)} && tar -xzf - -C {shlex.quote(remote_dir)}",
        input_bytes=buf.getvalue(),
        timeout_sec=180,
    )


def _wait_for_instance_ssh(
    vast: VastAPIClient,
    instance_id: int,
    key_path: Path,
    *,
    timeout_sec: int = 360,
) -> tuple[str, int, str]:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        info = vast.get_instance(instance_id)
        status = str(info.get("actual_status") or "")
        ssh_host = str(info.get("ssh_host") or "")
        ssh_port = int(info.get("ssh_port") or 0)
        ssh_user = "root"
        if status in ("exited", "offline", "error", "destroyed"):
            raise RuntimeError(f"Instance {instance_id} rơi vào trạng thái lỗi: {status}")
        if status == "running" and ssh_host and ssh_port:
            probe = _ssh_run(
                ssh_host,
                ssh_port,
                ssh_user,
                key_path,
                "echo SSH_OK && nvidia-smi --query-gpu=name,memory.total --format=csv,noheader",
                timeout_sec=30,
                check=False,
            )
            if probe.returncode == 0 and b"SSH_OK" in probe.stdout:
                gpu_info = probe.stdout.decode("utf-8", errors="ignore").strip().replace("\n", " | ")
                _log(f"SSH sẵn sàng ({ssh_user}@{ssh_host}:{ssh_port}) -> {gpu_info}")
                return ssh_host, ssh_port, ssh_user
        _log(f"Đang chờ instance {instance_id} (status={status or 'pending'})...")
        time.sleep(10)
    raise TimeoutError(f"Quá {timeout_sec}s không kết nối được SSH vào instance {instance_id}.")


def _open_ssh_tunnel(
    ssh_host: str, ssh_port: int, ssh_user: str, key_path: Path, local_port: int
) -> subprocess.Popen[bytes]:
    cmd = [
        "ssh",
        "-N",
        "-i",
        str(key_path),
        "-p",
        str(ssh_port),
        "-o",
        "StrictHostKeyChecking=no",
        "-o",
        "UserKnownHostsFile=/dev/null",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=30",
        "-o",
        "ServerAliveCountMax=3",
        "-L",
        f"127.0.0.1:{local_port}:127.0.0.1:8188",
        f"{ssh_user}@{ssh_host}",
    ]
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


MAX_SESSION_SEC = 40 * 60


def _enforce_session_budget(t_session: float, phase: str) -> None:
    elapsed = time.monotonic() - t_session
    if elapsed > MAX_SESSION_SEC:
        raise RuntimeError(
            f"Vượt ngân sách thời gian phiên thuê ({elapsed / 60:.1f} phút > {MAX_SESSION_SEC // 60}) tại pha '{phase}'."
        )


def _wait_comfy_ready_silent(
    comfy: ComfyHeadlessClient,
    timeout_sec: int = 180,
    *,
    alive_check: Any | None = None,
) -> bool:
    deadline = time.monotonic() + timeout_sec
    last_alive_check = 0.0
    while time.monotonic() < deadline:
        try:
            comfy.health_check()
            return True
        except Exception:  # noqa: BLE001
            pass
        if alive_check is not None and time.monotonic() - last_alive_check >= 10.0:
            last_alive_check = time.monotonic()
            if not alive_check():
                return False
        time.sleep(3)
    return False


def _wait_comfy_ready(comfy: ComfyHeadlessClient, timeout_sec: int = 180) -> dict[str, Any]:
    deadline = time.monotonic() + timeout_sec
    last_err: Exception | None = None
    while time.monotonic() < deadline:
        try:
            return comfy.health_check()
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(3)
    raise TimeoutError(f"ComfyUI chưa sẵn sàng sau {timeout_sec}s ({type(last_err).__name__}).")


def _extract_first_output_asset(outputs: dict[str, Any], preferred_keys: tuple[str, ...]) -> dict[str, Any] | None:
    for node_out in outputs.values():
        if not isinstance(node_out, dict):
            continue
        for key in preferred_keys:
            items = node_out.get(key)
            if isinstance(items, list) and items:
                first = items[0]
                if isinstance(first, dict) and first.get("filename"):
                    return first
    return None


def _upload_image_to_comfy(local_port: int, img_path: Path) -> str:
    with img_path.open("rb") as fh:
        resp = httpx.post(
            f"http://127.0.0.1:{local_port}/upload/image",
            files={"image": (img_path.name, fh, "image/png")},
            data={"overwrite": "true"},
            timeout=60.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return str(data.get("name") or img_path.name)


def _generate_keyframes(
    comfy: ComfyHeadlessClient,
    compiled: CompiledEpisodeResult,
    out_dir: Path,
    *,
    width: int = 720,
    height: int = 1280,
    lora_name: str = "",
    lora_strength: float = 0.0,
    seeds: list[int] | None = None,
) -> list[dict[str, Any]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    use_seeds = seeds or DEFAULT_SEEDS
    results: list[dict[str, Any]] = []
    for idx, shot in enumerate(compiled.shots):
        seed = use_seeds[idx % len(use_seeds)]
        payload, _ = build_workflow_payload(
            "qwen_image_keyframe_api.json",
            {
                "__POSITIVE_PROMPT__": shot.compiled_image_prompt,
                "__NEGATIVE_PROMPT__": shot.compiled_negative_prompt,
                "__SEED__": seed,
                "__WIDTH__": width,
                "__HEIGHT__": height,
                "__LORA_NAME__": lora_name,
                "__LORA_STRENGTH__": lora_strength,
            },
        )
        prompt_id = comfy.queue_prompt(payload)
        done = comfy.wait_for_outputs(prompt_id, timeout_sec=300.0, poll_interval_sec=2.0)
        asset = _extract_first_output_asset(done["outputs"], ("images",))
        if not asset:
            raise RuntimeError(f"ComfyUI không trả ảnh cho shot {shot.shot_index} (prompt_id={prompt_id}).")
        img_bytes = comfy.download_output_file(
            asset["filename"],
            subfolder=str(asset.get("subfolder") or ""),
            file_type=str(asset.get("type") or "output"),
        )
        local_png = out_dir / f"shot_{shot.shot_index:02d}.png"
        local_png.write_bytes(img_bytes)
        _log(
            f"  [Keyframe] Shot {shot.shot_index}: {local_png.name} "
            f"({done['elapsed_sec']}s, ${done['gpu_cost_usd']:.5f})"
        )
        results.append(
            {
                "shot_index": shot.shot_index,
                "seed": seed,
                "path": str(local_png),
                "elapsed_sec": done["elapsed_sec"],
                "gpu_cost_usd": done["gpu_cost_usd"],
            }
        )
    return results


def _safe_wipe_and_destroy(
    vast: VastAPIClient,
    instance_id: int | None,
    ssh_coords: tuple[str, int, str] | None,
    key_path: Path,
) -> dict[str, Any]:
    wipe_status = "skipped_no_ssh"
    if ssh_coords is not None:
        host, port, user = ssh_coords
        try:
            res = _ssh_run(
                host,
                port,
                user,
                key_path,
                "/opt/vnfilm/scripts/wipe_ramdisk.sh || rm -rf /dev/shm/vault_loras/*",
                timeout_sec=30,
                check=False,
            )
            wipe_status = "ok" if res.returncode == 0 else f"rc={res.returncode}"
        except Exception as exc:  # noqa: BLE001
            wipe_status = f"err={type(exc).__name__}"

    destroy_status = "no_instance"
    if instance_id is not None:
        try:
            vast.destroy_instance(instance_id)
            destroy_status = "destroyed"
        except Exception as exc:  # noqa: BLE001
            destroy_status = f"err={type(exc).__name__}"
        _log(f"[BẢO HIỂM] Wipe RAM-Disk={wipe_status} | Destroy instance {instance_id}={destroy_status}")

    remaining: list[int] = []
    try:
        remaining = [
            int(i.get("id", 0))
            for i in vast.list_instances()
            if str(i.get("actual_status") or "").lower() != "destroyed"
        ]
    except Exception:  # noqa: BLE001
        pass
    return {"wipe": wipe_status, "destroy": destroy_status, "remaining_instance_ids": remaining}


def _bootstrap_remote_worker(
    settings: Settings,
    ssh_host: str,
    ssh_port: int,
    ssh_user: str,
    key_path: Path,
    *,
    skip_r2_seed: bool = False,
    wan_audio_only: bool = False,
) -> dict[str, float]:
    timings: dict[str, float] = {}
    t0 = time.monotonic()
    _log("[3A] Đẩy workers/vast-a100-comfy -> /opt/vnfilm/ ...")
    _upload_dir_as_tar(
        ssh_host, ssh_port, ssh_user, key_path, REPO_ROOT / "workers" / "vast-a100-comfy", "/opt/vnfilm"
    )
    _ssh_run(ssh_host, ssh_port, ssh_user, key_path, "chmod +x /opt/vnfilm/scripts/*.sh", timeout_sec=60)

    _log("[3A] Cài đặt ffmpeg, rclone, ComfyUI, huggingface_hub[hf_transfer], boto3, vieneu ...")
    install_cmd = (
        "set -euo pipefail; "
        "export DEBIAN_FRONTEND=noninteractive; "
        "apt-get update -qq && apt-get install -y -qq ffmpeg rclone git curl espeak-ng >/dev/null; "
        "if [ ! -d /opt/ComfyUI ]; then git clone --depth 1 https://github.com/comfyanonymous/ComfyUI.git /opt/ComfyUI; fi; "
        "pip freeze | grep -iE '^(torch|torchvision|torchaudio)==' > /tmp/torch_constraints.txt || true; "
        "pip install -q --no-cache-dir -c /tmp/torch_constraints.txt -r /opt/ComfyUI/requirements.txt "
        "huggingface_hub hf_transfer boto3 pyyaml cryptography; "
        "pip install -q --no-cache-dir -c /tmp/torch_constraints.txt vieneu || echo '[WARN] vieneu install skipped'; "
        "python3 -c \"import torch; print('TORCH', torch.__version__, torch.cuda.is_available())\"; "
        "python3 -c \"import comfy_kitchen; print('COMFY_KITCHEN_OK')\"; "
        "/opt/vnfilm/scripts/setup_ramdisk.sh"
    )
    res = _ssh_run(ssh_host, ssh_port, ssh_user, key_path, install_cmd, timeout_sec=900, check=False)
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", errors="ignore")[-1500:]
        raise RuntimeError(f"Cài đặt bootstrap thất bại: {err}")
    install_out = res.stdout.decode("utf-8", errors="ignore")
    for marker in ("TORCH ", "COMFY_KITCHEN_OK"):
        for line in install_out.splitlines():
            if line.startswith(marker):
                _log(f"[3A] {line}")
    timings["bootstrap_install_sec"] = round(time.monotonic() - t0, 1)

    if not skip_r2_seed:
        _log("[3A] Đồng bộ 11 Base Models sạch (70.43 GB) HuggingFace -> /data/models -> R2 vnfilm-models-mirror ...")
        t1 = time.monotonic()
        env_inline = " ".join(
            [
                f"R2_ENDPOINT_URL={shlex.quote(settings.resolved_r2_endpoint)}",
                f"R2_ACCESS_KEY_ID={shlex.quote(settings.r2_access_key_id)}",
                f"R2_SECRET_ACCESS_KEY={shlex.quote(settings.r2_secret_access_key.get_secret_value())}",
                f"R2_BUCKET_MODELS={shlex.quote(settings.r2_bucket_models)}",
                "DATA_MODELS_DIR=/data/models",
                "MANIFEST_PATH=/opt/vnfilm/models_manifest.json",
            ]
        )
        seed_res = _ssh_run(
            ssh_host,
            ssh_port,
            ssh_user,
            key_path,
            f"{env_inline} /opt/vnfilm/scripts/seed_r2_from_hf.sh",
            timeout_sec=1800,
            check=False,
        )
        if seed_res.returncode != 0:
            err = settings.redact_secrets(
                (seed_res.stdout + b"\n" + seed_res.stderr).decode("utf-8", errors="ignore")[-1800:]
            )
            raise RuntimeError(f"seed_r2_from_hf.sh thất bại: {err}")
        timings["seed_r2_sec"] = round(time.monotonic() - t1, 1)
        _log(f"[3A] Hoàn tất đồng bộ R2 trong {timings['seed_r2_sec']}s.")
    else:
        extra_excludes = ""
        label_gb = "70.43 GB"
        if wan_audio_only:
            extra_excludes = (
                "--exclude 'diffusion_models/qwen_image_*' "
                "--exclude 'text_encoders/qwen_2.5_vl_*' "
                "--exclude 'vae/qwen_image_*' "
            )
            label_gb = "40.37 GB (Wan 2.2 + Audio)"
        _log(f"[3A] R2 Models Mirror đã đủ 11/11 — kéo trực tiếp {label_gb} từ Cloudflare R2 (Egress $0) về /data/models ...")
        t1 = time.monotonic()
        pull_cmd = " ".join(
            [
                "RCLONE_CONFIG_R2_TYPE=s3",
                "RCLONE_CONFIG_R2_PROVIDER=Cloudflare",
                f"RCLONE_CONFIG_R2_ACCESS_KEY_ID={shlex.quote(settings.r2_access_key_id)}",
                f"RCLONE_CONFIG_R2_SECRET_ACCESS_KEY={shlex.quote(settings.r2_secret_access_key.get_secret_value())}",
                f"RCLONE_CONFIG_R2_ENDPOINT={shlex.quote(settings.resolved_r2_endpoint)}",
                "RCLONE_CONFIG_R2_ACL=private",
                f"rclone copy r2:{shlex.quote(settings.r2_bucket_models)} /data/models "
                f"--transfers 16 --checkers 16 --fast-list --multi-thread-streams 8 {extra_excludes}"
                "--stats 15s --stats-one-line",
            ]
        )
        pull_res = _ssh_run(ssh_host, ssh_port, ssh_user, key_path, pull_cmd, timeout_sec=900, check=False)
        if pull_res.returncode != 0:
            err = settings.redact_secrets(
                (pull_res.stdout + b"\n" + pull_res.stderr).decode("utf-8", errors="ignore")[-1500:]
            )
            raise RuntimeError(f"Kéo Base Models từ R2 thất bại: {err}")
        timings["r2_cold_start_pull_sec"] = round(time.monotonic() - t1, 1)
        _log(f"[3A] Kéo 70.43 GB từ Cloudflare R2 xong trong {timings['r2_cold_start_pull_sec']}s!")
    return timings


def _start_remote_comfyui(ssh_host: str, ssh_port: int, ssh_user: str, key_path: Path) -> None:
    start_script = (
        "#!/usr/bin/env bash\n"
        "set -euo pipefail\n"
        "if [ -f /tmp/comfyui.pid ]; then kill \"$(cat /tmp/comfyui.pid)\" 2>/dev/null || true; rm -f /tmp/comfyui.pid; fi\n"
        "setsid python3 /opt/ComfyUI/main.py "
        "--listen 127.0.0.1 --port 8188 --highvram --disable-auto-launch "
        "--extra-model-paths-config /opt/ComfyUI/extra_model_paths.yaml "
        "> /tmp/comfyui.log 2>&1 < /dev/null &\n"
        "echo $! > /tmp/comfyui.pid\n"
        "sleep 2\n"
        "echo COMFY_LAUNCHED_PID=$(cat /tmp/comfyui.pid)\n"
    )
    _ssh_run(
        ssh_host,
        ssh_port,
        ssh_user,
        key_path,
        "cat > /tmp/start_comfy.sh && chmod +x /tmp/start_comfy.sh",
        input_bytes=start_script.encode("utf-8"),
        timeout_sec=30,
    )
    res = _ssh_run(ssh_host, ssh_port, ssh_user, key_path, "bash /tmp/start_comfy.sh", timeout_sec=60, check=False)
    out = (res.stdout + b"\n" + res.stderr).decode("utf-8", errors="ignore").strip()
    if res.returncode != 0 or "COMFY_LAUNCHED_PID=" not in out:
        raise RuntimeError(f"Khởi chạy ComfyUI thất bại (rc={res.returncode}): {out[-500:]}")
    _log(f"[3B] {out.splitlines()[-1]}")


def _synthesize_vieneu_vo(
    ssh_host: str,
    ssh_port: int,
    ssh_user: str,
    key_path: Path,
    narration_lines: list[str],
    out_dir: Path,
) -> list[str]:
    """Chạy VieNeu-TTS v3 Turbo tổng hợp giọng đọc tiếng Việt 48kHz cho từng câu."""
    out_dir.mkdir(parents=True, exist_ok=True)
    remote_script = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "from vieneu import Vieneu\n"
        "lines = json.loads(Path('/tmp/vo_lines.json').read_text(encoding='utf-8'))\n"
        "out = Path('/tmp/vo_out'); out.mkdir(parents=True, exist_ok=True)\n"
        "tts = Vieneu()\n"
        "for i, text in enumerate(lines, start=1):\n"
        "    audio = tts.infer(text)\n"
        "    tts.save(audio, str(out / f'vo_{i:02d}.wav'))\n"
        "print('VIENEU_OK')\n"
    )
    _ssh_run(
        ssh_host,
        ssh_port,
        ssh_user,
        key_path,
        "cat > /tmp/vo_lines.json",
        input_bytes=json.dumps(narration_lines, ensure_ascii=False).encode("utf-8"),
        timeout_sec=30,
    )
    _ssh_run(
        ssh_host,
        ssh_port,
        ssh_user,
        key_path,
        "cat > /tmp/run_vieneu.py",
        input_bytes=remote_script.encode("utf-8"),
        timeout_sec=30,
    )
    res = _ssh_run(ssh_host, ssh_port, ssh_user, key_path, "python3 /tmp/run_vieneu.py", timeout_sec=300, check=False)
    if res.returncode != 0 or b"VIENEU_OK" not in res.stdout:
        _log(f"[WARN] VieNeu-TTS lỗi: {res.stderr.decode('utf-8', errors='ignore')[-500:]}")
        return []
    tar_res = _ssh_run(ssh_host, ssh_port, ssh_user, key_path, "tar -czf - -C /tmp/vo_out .", timeout_sec=120)
    saved: list[str] = []
    with tarfile.open(fileobj=io.BytesIO(tar_res.stdout), mode="r:gz") as tf:
        tf.extractall(path=out_dir)
    for p in sorted(out_dir.glob("vo_*.wav")):
        saved.append(str(p))
    return saved


def _top_up_dataset_if_needed(
    comfy: ComfyHeadlessClient,
    qa: CulturalVisionVideoQA,
    bundle: Any,
    dataset_dir: Path,
    r2: R2StorageClient,
    target_count: int = 50,
) -> dict[str, Any]:
    """Sinh bù ảnh bằng Qwen-Image nếu bộ ảnh thực tế từ Commons chưa đạt mốc 50 ảnh."""
    train_dir = dataset_dir / "train"
    manifest_path = dataset_dir / "dataset_manifest.json"
    train_dir.mkdir(parents=True, exist_ok=True)
    manifest_data = (
        json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest_path.is_file()
        else {
            "style_pack_slug": bundle.style_pack.slug,
            "style_pack_version": bundle.style_pack.version_tag,
            "trigger_token": bundle.style_pack.trigger_token,
            "kept_count": 0,
            "pillar_counts": {},
            "estimated_llm_cost_usd": 0.0,
            "images": [],
        }
    )
    current_images: list[dict[str, Any]] = list(manifest_data.get("images") or [])
    if len(current_images) >= target_count:
        return {"added": 0, "total": len(current_images)}

    needed = target_count - len(current_images)
    _log(f"[3B] Bộ dataset hiện có {len(current_images)}/{target_count} ảnh — sinh bù tối đa {needed} ảnh bằng Qwen-Image ...")
    active_entries = [e for e in bundle.ontologies if e.is_active and e.category != "NEGATIVE_GUARDRAIL" and e.en_visual_expansion]
    neg_terms = ", ".join(
        [str(bundle.style_pack.visual_config_json.get("negative_base_en", ""))]
        + [e.negative_terms for e in bundle.ontologies if e.is_active and e.negative_terms]
    )
    camera_style = str(bundle.style_pack.visual_config_json.get("camera_style_en", ""))
    added = 0
    next_idx = len(current_images) + 1
    for i in range(needed):
        entry = active_entries[i % len(active_entries)]
        prompt = f"{entry.en_visual_expansion}, {camera_style}, natural atmospheric framing, no text"
        seed = 900100 + i * 17
        payload, _ = build_workflow_payload(
            "qwen_image_keyframe_api.json",
            {
                "__POSITIVE_PROMPT__": prompt,
                "__NEGATIVE_PROMPT__": neg_terms,
                "__SEED__": seed,
                "__WIDTH__": 768,
                "__HEIGHT__": 768,
                "__LORA_NAME__": "",
                "__LORA_STRENGTH__": 0.0,
            },
        )
        pid = comfy.queue_prompt(payload)
        done = comfy.wait_for_outputs(pid, timeout_sec=180.0, poll_interval_sec=2.0)
        asset = _extract_first_output_asset(done["outputs"], ("images",))
        if not asset:
            continue
        raw = comfy.download_output_file(asset["filename"], str(asset.get("subfolder") or ""), str(asset.get("type") or "output"))
        img_name = f"img_{next_idx:03d}.png"
        txt_name = f"img_{next_idx:03d}.txt"
        img_path = train_dir / img_name
        img_path.write_bytes(raw)
        verdict = qa.evaluate_keyframe(img_path, bundle.style_pack, entry.vi_keyword)
        if verdict.rating_score >= 3:
            cap = f"{bundle.style_pack.trigger_token}, {entry.en_visual_expansion}."
            (train_dir / txt_name).write_text(cap + "\n", encoding="utf-8")
            rec = CuratedImageRecord(
                filename=img_name,
                caption_file=txt_name,
                pillar=entry.category if entry.category in ("LANDSCAPE", "ARCHITECTURE", "PROP") else "LANDSCAPE",
                score=verdict.rating_score,
                reason_vi=verdict.summary_vi,
                caption_en=cap,
                source_title=f"synthetic_qwen_image_seed_{seed}",
                source_url="internal://qwen_image_v1",
                license="Apache-2.0 (generated)",
                width=768,
                height=768,
                sha256="generated",
            )
            current_images.append(rec.model_dump())
            next_idx += 1
            added += 1
        else:
            img_path.unlink(missing_ok=True)

    manifest_data["images"] = current_images
    manifest_data["kept_count"] = len(current_images)
    manifest_path.write_text(json.dumps(manifest_data, ensure_ascii=False, indent=2), encoding="utf-8")
    archive_path = dataset_dir / "dataset_v01.tar.gz"
    with tarfile.open(archive_path, "w:gz") as tf:
        tf.add(train_dir, arcname="train")
        tf.add(manifest_path, arcname="dataset_manifest.json")
    r2_key = f"datasets/{bundle.style_pack.slug}/{bundle.style_pack.version_tag}/dataset_v01.tar.gz"
    r2.upload_file(r2.vault_bucket, r2_key, archive_path)
    return {"added": added, "total": len(current_images), "r2_key": r2_key}


def _train_lora_on_worker(
    settings: Settings,
    ssh_host: str,
    ssh_port: int,
    ssh_user: str,
    key_path: Path,
    bundle: Any,
    dataset_archive: Path,
    r2: R2StorageClient,
    local_out_dir: Path,
    *,
    local_tunnel_port: int = DEFAULT_LOCAL_TUNNEL_PORT,
    steps: int = 500,
) -> dict[str, Any]:
    """Giải phóng VRAM ComfyUI, train LoRA bằng ai-toolkit, mã hóa AES-256 đẩy lên R2."""
    _log("[3D] Giải phóng VRAM ComfyUI trước khi huấn luyện LoRA ...")
    try:
        httpx.post(
            f"http://127.0.0.1:{local_tunnel_port}/free",
            json={"unload_models": True, "free_memory": True},
            timeout=30.0,
        )
    except Exception:  # noqa: BLE001
        pass

    _log("[3D] Đẩy dataset archive lên /data/datasets/current_pack ...")
    _ssh_run(
        ssh_host,
        ssh_port,
        ssh_user,
        key_path,
        "rm -rf /data/datasets/current_pack && mkdir -p /data/datasets/current_pack && tar -xzf - -C /data/datasets/current_pack",
        input_bytes=dataset_archive.read_bytes(),
        timeout_sec=180,
    )

    cfg = build_aitoolkit_config(
        bundle.style_pack,
        dataset_path_remote="/data/datasets/current_pack/train",
        output_folder_remote="/dev/shm/vault_loras",
        steps=steps,
    )
    import yaml

    yaml_text = yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False)
    _ssh_run(
        ssh_host,
        ssh_port,
        ssh_user,
        key_path,
        "cat > /tmp/train_lora.yaml",
        input_bytes=yaml_text.encode("utf-8"),
        timeout_sec=30,
    )

    t0 = time.monotonic()
    _log(f"[3D] Cài ai-toolkit & chạy train LoRA ({steps} steps, output -> /dev/shm/vault_loras) ...")
    train_cmd = (
        "set -euo pipefail; "
        "if [ ! -d /opt/ai-toolkit ]; then git clone --depth 1 https://github.com/ostris/ai-toolkit.git /opt/ai-toolkit; fi; "
        "pip install -q --no-cache-dir -r /opt/ai-toolkit/requirements.txt; "
        "python3 /opt/ai-toolkit/run.py /tmp/train_lora.yaml"
    )
    res = _ssh_run(ssh_host, ssh_port, ssh_user, key_path, train_cmd, timeout_sec=1500, check=False)
    elapsed = round(time.monotonic() - t0, 1)
    if res.returncode != 0:
        err = (res.stdout + b"\n" + res.stderr).decode("utf-8", errors="ignore")[-1500:]
        _log(f"[WARN] Huấn luyện LoRA không hoàn tất ({elapsed}s): {err}")
        return {"ok": False, "elapsed_sec": elapsed, "error": err}

    find_res = _ssh_run(
        ssh_host,
        ssh_port,
        ssh_user,
        key_path,
        "find /dev/shm/vault_loras -name '*.safetensors' -type f | sort | tail -n 1",
        timeout_sec=30,
    )
    remote_lora = find_res.stdout.decode("utf-8").strip()
    if not remote_lora:
        return {"ok": False, "elapsed_sec": elapsed, "error": "Không tìm thấy tệp .safetensors trong /dev/shm/vault_loras"}

    raw_res = _ssh_run(ssh_host, ssh_port, ssh_user, key_path, f"cat {shlex.quote(remote_lora)}", timeout_sec=300)
    lora_bytes = raw_res.stdout
    local_out_dir.mkdir(parents=True, exist_ok=True)
    crypto = VaultCrypto(settings.vault_aes256_master_key.get_secret_value())
    r2_key = f"style-packs/{bundle.style_pack.slug}/{bundle.style_pack.version_tag}/loras/{bundle.style_pack.trigger_token}_v01.safetensors.enc"
    enc_meta = r2.upload_encrypted_lora(r2_key, lora_bytes, crypto)

    # Kiểm chứng round-trip: tải từ R2, giải mã trong RAM, stream thẳng vào /dev/shm/vault_loras/
    decrypted = r2.download_decrypted_lora(r2_key, crypto)
    lora_name = f"{bundle.style_pack.trigger_token}_v01.safetensors"
    _ssh_run(
        ssh_host,
        ssh_port,
        ssh_user,
        key_path,
        f"rm -rf /dev/shm/vault_loras/* && cat > /dev/shm/vault_loras/{shlex.quote(lora_name)}",
        input_bytes=decrypted,
        timeout_sec=180,
    )
    return {
        "ok": True,
        "elapsed_sec": elapsed,
        "lora_filename": lora_name,
        "r2_encrypted_key": r2_key,
        "size_bytes": len(lora_bytes),
        "encrypted_meta": enc_meta,
    }


def _generate_wan22_videos_and_mmaudio(
    comfy: ComfyHeadlessClient,
    local_tunnel_port: int,
    ssh_host: str,
    ssh_port: int,
    ssh_user: str,
    key_path: Path,
    compiled: CompiledEpisodeResult,
    best_keyframes: list[Path],
    videos_out_dir: Path,
    sfx_out_dir: Path,
    *,
    r2: R2StorageClient | None = None,
    r2_episode_prefix: str = "",
    sfx_prompts_en: list[str] | None = None,
    width: int = 480,
    height: int = 832,
    frames: int = 81,
    skip_mmaudio: bool = False,
) -> tuple[list[dict[str, Any]], list[str]]:
    videos_out_dir.mkdir(parents=True, exist_ok=True)
    sfx_out_dir.mkdir(parents=True, exist_ok=True)
    video_results: list[dict[str, Any]] = []

    for idx, shot in enumerate(compiled.shots):
        local_mp4 = videos_out_dir / f"shot_{shot.shot_index:02d}.mp4"
        if local_mp4.is_file() and local_mp4.stat().st_size > 10_000:
            _log(f"  [Wan 2.2 I2V] Reuse existing {local_mp4.name}")
            rec: dict[str, Any] = {
                "shot_index": shot.shot_index,
                "path": str(local_mp4),
                "elapsed_sec": 0.0,
                "gpu_cost_usd": 0.0,
                "reused": True,
            }
            if r2 is not None and r2_episode_prefix:
                r2_key = f"{r2_episode_prefix}/videos_raw/{local_mp4.name}"
                r2.upload_file(r2.vault_bucket, r2_key, local_mp4)
                rec["r2_key"] = r2_key
            video_results.append(rec)
            continue

        kf_path = best_keyframes[idx]
        remote_img_name = _upload_image_to_comfy(local_tunnel_port, kf_path)
        seed = DEFAULT_SEEDS[idx % len(DEFAULT_SEEDS)] + 100
        payload, _ = build_workflow_payload(
            "wan22_a14b_i2v_api.json",
            {
                "__POSITIVE_PROMPT__": shot.compiled_video_prompt,
                "__NEGATIVE_PROMPT__": shot.compiled_negative_prompt,
                "__SEED__": seed,
                "__WIDTH__": width,
                "__HEIGHT__": height,
                "__INPUT_IMAGE__": remote_img_name,
                "__FRAMES__": frames,
            },
        )
        pid = comfy.queue_prompt(payload)
        done = comfy.wait_for_outputs(pid, timeout_sec=600.0, poll_interval_sec=4.0)
        asset = _extract_first_output_asset(done["outputs"], ("videos", "gifs", "images"))
        if not asset:
            raise RuntimeError(f"Wan 2.2 không trả video cho shot {shot.shot_index} (prompt_id={pid}).")
        raw_vid = comfy.download_output_file(
            asset["filename"],
            subfolder=str(asset.get("subfolder") or ""),
            file_type=str(asset.get("type") or "output"),
        )
        local_mp4.write_bytes(raw_vid)
        _log(
            f"  [Wan 2.2 I2V] Shot {shot.shot_index}: {local_mp4.name} "
            f"({done['elapsed_sec']}s, ${done['gpu_cost_usd']:.5f})"
        )
        rec = {
            "shot_index": shot.shot_index,
            "path": str(local_mp4),
            "elapsed_sec": done["elapsed_sec"],
            "gpu_cost_usd": done["gpu_cost_usd"],
        }
        if r2 is not None and r2_episode_prefix:
            r2_key = f"{r2_episode_prefix}/videos_raw/{local_mp4.name}"
            r2.upload_file(r2.vault_bucket, r2_key, local_mp4)
            rec["r2_key"] = r2_key
        video_results.append(rec)

    sfx_files: list[str] = []
    if not skip_mmaudio:
        _log("[3E] Chạy MMAudio sinh tiếng động hiện trường khớp từng clip ...")
        setup_mm = (
            "set -euo pipefail; "
            "if [ ! -d /opt/MMAudio ]; then git clone --depth 1 https://github.com/hkchengrex/MMAudio.git /opt/MMAudio; fi; "
            "pip install -q --no-cache-dir -c /tmp/torch_constraints.txt -e /opt/MMAudio || pip install -q --no-cache-dir -e /opt/MMAudio || true; "
            "mkdir -p /opt/MMAudio/weights /tmp/mm_in /tmp/mm_out"
        )
        _ssh_run(ssh_host, ssh_port, ssh_user, key_path, setup_mm, timeout_sec=300, check=False)
        for idx, (item, shot) in enumerate(zip(video_results, compiled.shots)):
            mp4 = Path(item["path"])
            remote_mp4 = f"/tmp/mm_in/{mp4.name}"
            _ssh_run(
                ssh_host,
                ssh_port,
                ssh_user,
                key_path,
                f"rm -f /tmp/mm_out/* && cat > {shlex.quote(remote_mp4)}",
                input_bytes=mp4.read_bytes(),
                timeout_sec=120,
                check=False,
            )
            sfx_prompt = (
                sfx_prompts_en[idx]
                if sfx_prompts_en and idx < len(sfx_prompts_en)
                else (shot.sfx_cue_vi or "natural ambient wind and distant environment")
            )
            mm_cmd = (
                f"cd /opt/MMAudio && python3 demo.py --variant large_44k_v2 "
                f"--video {shlex.quote(remote_mp4)} --prompt {shlex.quote(sfx_prompt)} "
                f"--duration 5.0 --skip_video_composite --output /tmp/mm_out"
            )
            mm_res = _ssh_run(ssh_host, ssh_port, ssh_user, key_path, mm_cmd, timeout_sec=240, check=False)
            if mm_res.returncode == 0:
                find_f = _ssh_run(
                    ssh_host, ssh_port, ssh_user, key_path, "ls -t /tmp/mm_out/*.flac 2>/dev/null | head -n 1", timeout_sec=20, check=False
                )
                rfile = find_f.stdout.decode("utf-8").strip()
                if rfile:
                    data = _ssh_run(ssh_host, ssh_port, ssh_user, key_path, f"cat {shlex.quote(rfile)}", timeout_sec=60).stdout
                    out_flac = sfx_out_dir / f"sfx_{shot.shot_index:02d}.flac"
                    out_flac.write_bytes(data)
                    sfx_files.append(str(out_flac))
                    _log(f"  [MMAudio] Shot {shot.shot_index}: {out_flac.name}")
            else:
                _log(f"  [WARN] MMAudio shot {shot.shot_index} skipped (rc={mm_res.returncode})")
    return video_results, sfx_files


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Chạy trọn luồng Sprint 0 trên Vast.ai A100 80GB")
    parser.add_argument("--seed", required=True)
    parser.add_argument("--compiled-prompts", required=True)
    parser.add_argument("--dataset-dir", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--skip-lora", action="store_true")
    parser.add_argument("--skip-mmaudio", action="store_true")
    parser.add_argument("--skip-llm-qa", action="store_true")
    parser.add_argument("--reuse-keyframes", action="store_true")
    parser.add_argument("--lora-steps", type=int, default=500)
    args = parser.parse_args(argv)

    settings = load_settings()
    bundle = load_seed_bundle(Path(args.seed))
    compiled = CompiledEpisodeResult.model_validate(
        json.loads(Path(args.compiled_prompts).read_text(encoding="utf-8"))
    )
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    dataset_dir = Path(args.dataset_dir)

    r2 = R2StorageClient(settings)
    llm = create_llm_adapter(settings, role="fast")
    qa = CulturalVisionVideoQA(llm)
    vast = VastAPIClient(settings.vast_api_key.get_secret_value(), daily_budget_cap_usd=settings.vast_daily_budget_cap_usd)
    key_path = settings.expanded_ssh_private_key_path

    # Kiểm tra xem đã có sẵn đủ 4 Keyframes thật cục bộ chưa
    kf_base_dir = out_dir / "keyframes_baseline"
    existing_kfs = [kf_base_dir / f"shot_{s.shot_index:02d}.png" for s in compiled.shots]
    can_reuse_kfs = bool(args.reuse_keyframes) and all(p.is_file() and p.stat().st_size > 10_000 for p in existing_kfs)

    # Lấy sfx_cue_en trực tiếp từ seed (hoặc dịch qua LLM nếu chưa có và không tắt LLM QA)
    seed_sfx_en = [s.sfx_cue_en.strip() for s in bundle.episode.shots]
    if all(seed_sfx_en):
        sfx_prompts_en = seed_sfx_en
    elif not args.skip_llm_qa:
        try:
            cues_vi = [s.sfx_cue_vi for s in compiled.shots]
            sfx_res = llm.generate_text(
                json.dumps(
                    {
                        "cues_vi": cues_vi,
                        "instruction": "Translate each Vietnamese sound-effect cue into a concise English foley/ambient audio prompt (no speech, no music). Return JSON: {\"cues_en\": [\"...\"]}",
                    },
                    ensure_ascii=False,
                ),
                json_mode=True,
            )
            sfx_prompts_en = [str(x) for x in (json.loads(sfx_res.text).get("cues_en") or [])]
        except Exception:  # noqa: BLE001
            sfx_prompts_en = []
    else:
        sfx_prompts_en = []

    bal_before = vast.get_account_balance()
    _log(f"Số dư Vast.ai ban đầu: ${bal_before['credit_usd']:.2f}")
    if bal_before["credit_usd"] < 0.35:
        raise RuntimeError(f"Số dư Vast.ai quá thấp (${bal_before['credit_usd']:.2f}) để thuê A100 80GB.")

    offers = _pick_best_offer(vast.search_a100_offers(min_disk_gb=250, limit=100))
    if not offers:
        raise RuntimeError("Không tìm thấy offer 1x A100 80GB nào đạt chuẩn Rule 03.")

    report: dict[str, Any] = {
        "balance_before_usd": bal_before["credit_usd"],
        "selected_offer": None,
        "instance_id": None,
        "timings": {},
        "keyframes_baseline": [],
        "keyframes_lora": [],
        "lora_train": None,
        "videos": [],
        "vo_files": [],
        "sfx_files": [],
        "cleanup": None,
        "balance_after_usd": None,
    }

    instance_id: int | None = None
    ssh_coords: tuple[str, int, str] | None = None
    tunnel_proc: subprocess.Popen[bytes] | None = None
    t_session = time.monotonic()

    try:
        chosen: VastOfferSummary | None = None
        for attempt_idx, offer in enumerate(offers[:2], start=1):
            _log(
                f"Thử thuê offer #{attempt_idx}: id={offer.offer_id} {offer.gpu_name} "
                f"${offer.dph_total_usd}/hr {offer.inet_down_mbps}Mbps {offer.geolocation}"
            )
            created = vast.create_instance(offer.offer_id, disk_gb=180 if (can_reuse_kfs and args.skip_lora) else 250)
            instance_id = int(created.get("new_contract") or created.get("instance_id") or 0)
            if not instance_id:
                raise RuntimeError(f"Vast.ai không trả new_contract: {created}")
            try:
                ssh_coords = _wait_for_instance_ssh(vast, instance_id, key_path, timeout_sec=360)
                chosen = offer
                break
            except Exception as exc:  # noqa: BLE001
                _log(f"[WARN] Offer {offer.offer_id} lỗi ({exc}) — hủy ngay!")
                _safe_wipe_and_destroy(vast, instance_id, None, key_path)
                instance_id = None
                ssh_coords = None

        if chosen is None or instance_id is None or ssh_coords is None:
            raise RuntimeError("Không boot được SSH trên 2 offer A100 80GB liên tiếp.")

        report["selected_offer"] = chosen.model_dump()
        report["instance_id"] = instance_id
        ssh_host, ssh_port, ssh_user = ssh_coords

        # 3A: Bootstrap + Seed R2 Models Mirror (bỏ qua nếu đã ready: True)
        mirror_check = r2.verify_models_mirror(MANIFEST_PATH)
        boot_timings = _bootstrap_remote_worker(
            settings,
            ssh_host,
            ssh_port,
            ssh_user,
            key_path,
            skip_r2_seed=bool(mirror_check.get("ready")),
            wan_audio_only=bool(can_reuse_kfs and args.skip_lora),
        )
        report["timings"].update(boot_timings)
        report["r2_mirror_status"] = r2.verify_models_mirror(MANIFEST_PATH)

        # 3B: Khởi chạy ComfyUI & mở SSH Tunnel
        _start_remote_comfyui(ssh_host, ssh_port, ssh_user, key_path)
        tunnel_proc = _open_ssh_tunnel(ssh_host, ssh_port, ssh_user, key_path, DEFAULT_LOCAL_TUNNEL_PORT)
        comfy = ComfyHeadlessClient(local_port=DEFAULT_LOCAL_TUNNEL_PORT, hourly_gpu_price_usd=chosen.dph_total_usd)
        def _comfy_proc_alive() -> bool:
            probe = _ssh_run(
                ssh_host, ssh_port, ssh_user, key_path,
                "kill -0 $(cat /tmp/comfyui.pid) 2>/dev/null && echo ALIVE || echo DEAD",
                timeout_sec=20, check=False,
            )
            return b"ALIVE" in probe.stdout

        if not _wait_comfy_ready_silent(comfy, timeout_sec=240, alive_check=_comfy_proc_alive):
            log_res = _ssh_run(ssh_host, ssh_port, ssh_user, key_path, "tail -n 60 /tmp/comfyui.log || true", timeout_sec=30, check=False)
            raise RuntimeError(f"ComfyUI không lên sau 240s:\n{log_res.stdout.decode('utf-8', errors='ignore')}")
        _log("[3B] ComfyUI Headless đã sẵn sàng qua SSH Tunnel 127.0.0.1:18188!")
        _enforce_session_budget(t_session, "keyframes")

        r2_ep_prefix = f"episodes/ep01_{bundle.style_pack.slug}"
        if can_reuse_kfs:
            _log("[3B] Tái sử dụng 4 Keyframes thật đã sinh sẵn cục bộ (tiết kiệm thời gian & GPU)!")
            kf_base = [
                {
                    "shot_index": s.shot_index,
                    "seed": DEFAULT_SEEDS[idx % len(DEFAULT_SEEDS)],
                    "path": str(p),
                    "elapsed_sec": 0.0,
                    "gpu_cost_usd": 0.0,
                    "reused": True,
                }
                for idx, (s, p) in enumerate(zip(compiled.shots, existing_kfs))
            ]
        else:
            kf_base = _generate_keyframes(
                comfy, compiled, kf_base_dir, width=720, height=1280
            )
        kf_qa_cache = out_dir / "keyframes_qa.json"
        cached_qa_map: dict[int, dict[str, Any]] = {}
        if kf_qa_cache.is_file():
            try:
                cached_qa_map = {int(x["shot_index"]): x for x in json.loads(kf_qa_cache.read_text(encoding="utf-8"))}
            except Exception:  # noqa: BLE001
                cached_qa_map = {}

        for item, ep_shot in zip(kf_base, bundle.episode.shots):
            p = Path(item["path"])
            cached = cached_qa_map.get(int(item["shot_index"]))
            if can_reuse_kfs and cached and cached.get("r2_key") and cached.get("vision_qa"):
                item["r2_key"] = cached["r2_key"]
                item["vision_qa"] = cached["vision_qa"]
            else:
                r2_key = f"{r2_ep_prefix}/keyframes_baseline/{p.name}"
                r2.upload_file(r2.vault_bucket, r2_key, p)
                item["r2_key"] = r2_key
                if args.skip_llm_qa:
                    item["vision_qa"] = {"status": "skipped_llm_quota"}
                else:
                    try:
                        item["vision_qa"] = qa.evaluate_keyframe(p, bundle.style_pack, ep_shot.scene_desc_vi).model_dump()
                    except Exception as exc:  # noqa: BLE001
                        item["vision_qa"] = {"status": "skipped_error", "error": settings.redact_secrets(str(exc))}
        report["keyframes_baseline"] = kf_base

        if not can_reuse_kfs:
            topup = _top_up_dataset_if_needed(comfy, qa, bundle, dataset_dir, r2, target_count=50)
            report["dataset_topup"] = topup

        # 3C: Sinh 4 clip Wan 2.2 14B MoE I2V + MMAudio TRƯỚC để chắc chắn có video thật
        best_kf_paths = [Path(item["path"]) for item in kf_base]
        _enforce_session_budget(t_session, "wan22")
        videos, sfx_files = _generate_wan22_videos_and_mmaudio(
            comfy,
            DEFAULT_LOCAL_TUNNEL_PORT,
            ssh_host,
            ssh_port,
            ssh_user,
            key_path,
            compiled,
            best_kf_paths,
            out_dir / "videos_raw",
            out_dir / "audio",
            r2=r2,
            r2_episode_prefix=r2_ep_prefix,
            sfx_prompts_en=sfx_prompts_en,
            skip_mmaudio=bool(args.skip_mmaudio),
        )
        for sf in sfx_files:
            r2.upload_file(r2.vault_bucket, f"{r2_ep_prefix}/audio/{Path(sf).name}", Path(sf))
        report["videos"] = videos
        report["sfx_files"] = sfx_files

        # 3D: VieNeu-TTS v3 Turbo
        _log("[3D] Tổng hợp lời dẫn tiếng Việt 48kHz bằng VieNeu-TTS v3 Turbo ...")
        vo_files = _synthesize_vieneu_vo(
            ssh_host,
            ssh_port,
            ssh_user,
            key_path,
            [s.narration_line_vi for s in compiled.shots],
            out_dir / "audio",
        )
        for vf in vo_files:
            r2.upload_file(r2.vault_bucket, f"{r2_ep_prefix}/audio/{Path(vf).name}", Path(vf))
        report["vo_files"] = vo_files

        # 3E: Sau khi đã chắc chắn có video thật + VO + SFX, train Image LoRA v0.1 nếu credit còn đủ
        archive_path = dataset_dir / "dataset_v01.tar.gz"
        if not args.skip_lora and archive_path.is_file():
            cur_bal = vast.get_account_balance()["credit_usd"]
            if cur_bal >= 1.4:
                lora_res = _train_lora_on_worker(
                    settings,
                    ssh_host,
                    ssh_port,
                    ssh_user,
                    key_path,
                    bundle,
                    archive_path,
                    r2,
                    out_dir / "lora",
                    local_tunnel_port=DEFAULT_LOCAL_TUNNEL_PORT,
                    steps=args.lora_steps,
                )
                report["lora_train"] = lora_res
                if lora_res.get("ok"):
                    kf_lora = _generate_keyframes(
                        comfy,
                        compiled,
                        out_dir / "keyframes_lora",
                        width=720,
                        height=1280,
                        lora_name=str(lora_res["lora_filename"]),
                        lora_strength=0.85,
                    )
                    for item, ep_shot in zip(kf_lora, bundle.episode.shots):
                        p = Path(item["path"])
                        r2_key = f"{r2_ep_prefix}/keyframes_lora/{p.name}"
                        r2.upload_file(r2.vault_bucket, r2_key, p)
                        item["r2_key"] = r2_key
                        item["vision_qa"] = qa.evaluate_keyframe(p, bundle.style_pack, ep_shot.scene_desc_vi).model_dump()
                    report["keyframes_lora"] = kf_lora
            else:
                _log(f"[SKIP LoRA] Số dư còn ${cur_bal:.2f} < $1.40.")
    finally:
        if tunnel_proc is not None:
            tunnel_proc.terminate()
            try:
                tunnel_proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                tunnel_proc.kill()
        report["cleanup"] = _safe_wipe_and_destroy(vast, instance_id, ssh_coords, key_path)
        report["timings"]["total_session_sec"] = round(time.monotonic() - t_session, 1)
        try:
            report["balance_after_usd"] = vast.get_account_balance()["credit_usd"]
        except Exception:  # noqa: BLE001
            report["balance_after_usd"] = None
        report_path = out_dir / "cloud_run_report.json"
        report_path.write_text(
            settings.redact_secrets(json.dumps(report, ensure_ascii=False, indent=2)),
            encoding="utf-8",
        )
        _log(f"Đã lưu báo cáo tại {report_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
