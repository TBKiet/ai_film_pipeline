"""Nạp và điền tham số động cho ComfyUI API Workflow JSON."""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from apps.api.config import REPO_ROOT

DEFAULT_WORKFLOWS_DIR = REPO_ROOT / "workers" / "vast-a100-comfy" / "workflows"


def _substitute(obj: Any, replacements: dict[str, Any]) -> Any:
    if isinstance(obj, dict):
        return {k: _substitute(v, replacements) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_substitute(item, replacements) for item in obj]
    if isinstance(obj, str) and obj in replacements:
        return replacements[obj]
    if isinstance(obj, str):
        out = obj
        for token, val in replacements.items():
            if token in out:
                out = out.replace(token, str(val))
        return out
    return obj


def _should_bypass_lora(node: dict[str, Any]) -> bool:
    if node.get("class_type") != "LoraLoaderModelOnly":
        return False
    inputs = node.get("inputs", {})
    lora_name = str(inputs.get("lora_name", "")).strip()
    if not lora_name:
        return True
    strength_raw = inputs.get("strength_model", 0)
    if isinstance(strength_raw, str) and strength_raw.startswith("__"):
        return False
    try:
        return float(strength_raw or 0) == 0.0
    except (TypeError, ValueError):
        return False


def _bypass_optional_lora_nodes(workflow: dict[str, Any]) -> None:
    """Khi chạy Baseline không nạp LoRA, tự nối thẳng UNET -> node kế tiếp và xóa node LoraLoader."""
    lora_nodes = [
        node_id
        for node_id, node in workflow.items()
        if isinstance(node, dict) and _should_bypass_lora(node)
    ]
    for lora_id in lora_nodes:
        upstream_model = workflow[lora_id]["inputs"].get("model")
        if upstream_model is None:
            continue
        for other in workflow.values():
            if not isinstance(other, dict):
                continue
            inputs = other.get("inputs", {})
            for key, val in list(inputs.items()):
                if isinstance(val, list) and len(val) == 2 and str(val[0]) == str(lora_id):
                    inputs[key] = upstream_model
        workflow.pop(lora_id, None)


def _wire_or_bypass_optional_ref_image(workflow: dict[str, Any]) -> None:
    """Nối ảnh mẫu (LoadImage -> VAEEncode -> KSampler.latent_image) nếu có, hoặc bỏ qua sạch nếu rỗng."""
    ref_loader = workflow.get("12")
    ref_encoder = workflow.get("13")
    sampler = workflow.get("9")
    if (
        not isinstance(ref_loader, dict)
        or ref_loader.get("class_type") != "LoadImage"
        or not isinstance(ref_encoder, dict)
        or ref_encoder.get("class_type") != "VAEEncode"
        or not isinstance(sampler, dict)
        or sampler.get("class_type") != "KSampler"
    ):
        return

    ref_name = str(ref_loader.get("inputs", {}).get("image", "")).strip()
    if not ref_name or ref_name.startswith("__"):
        workflow.pop("12", None)
        workflow.pop("13", None)
        if "8" in workflow:
            sampler["inputs"]["latent_image"] = ["8", 0]
        sampler["inputs"]["denoise"] = 1.0
    else:
        sampler["inputs"]["latent_image"] = ["13", 0]
        denoise_val = sampler["inputs"].get("denoise", 1.0)
        if isinstance(denoise_val, (int, float)) and float(denoise_val) >= 1.0:
            sampler["inputs"]["denoise"] = 0.75


def load_workflow_meta(workflow_name: str, workflows_dir: Path = DEFAULT_WORKFLOWS_DIR) -> dict[str, Any]:
    path = workflows_dir / workflow_name
    raw = json.loads(path.read_text(encoding="utf-8"))
    return dict(raw.get("_meta", {}))


def build_workflow_payload(
    workflow_name: str,
    replacements: dict[str, Any],
    *,
    workflows_dir: Path = DEFAULT_WORKFLOWS_DIR,
    allow_noncommercial: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Tạo JSON gửi thẳng tới ComfyUI `/prompt`, kiểm tra cờ bản quyền thương mại."""
    path = workflows_dir / workflow_name
    raw = json.loads(path.read_text(encoding="utf-8"))
    meta = dict(raw.pop("_meta", {}))
    if not meta.get("commercial_allowed", True) and not allow_noncommercial:
        raise PermissionError(
            f"Workflow '{workflow_name}' có giấy phép '{meta.get('license')}' (Non-Commercial). "
            "Cần bật allow_noncommercial=True chỉ cho mục đích đối chứng Sprint 0."
        )
    merged_replacements: dict[str, Any] = dict(meta.get("defaults") or {})
    merged_replacements.update(replacements)
    filled = _substitute(copy.deepcopy(raw), merged_replacements)
    _bypass_optional_lora_nodes(filled)
    _wire_or_bypass_optional_ref_image(filled)
    return filled, meta
