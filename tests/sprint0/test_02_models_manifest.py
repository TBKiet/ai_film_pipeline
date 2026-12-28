"""Tests kiểm tra bản quyền sạch cho models_manifest.json (Comfy-Org exact paths)."""

from __future__ import annotations

from apps.api.config import REPO_ROOT
from apps.api.modules.themes_packs.r2_storage import load_models_manifest


def test_models_manifest_enforces_clean_commercial_defaults() -> None:
    manifest_path = REPO_ROOT / "workers" / "vast-a100-comfy" / "models_manifest.json"
    manifest = load_models_manifest(manifest_path)
    assert manifest["bucket_name"] == "vnfilm-models-mirror"

    models = manifest["models"]
    default_models = [m for m in models if not m.get("optional_benchmark_only")]
    assert default_models, "Danh sách model mặc định không được rỗng."

    for model in default_models:
        assert model["commercial_allowed"] is True, (
            f"Model mặc định '{model['id']}' không đạt bản quyền thương mại!"
        )
        lic = str(model.get("license", ""))
        assert "Research" not in lic
        assert "CC-BY-NC" not in lic
        assert "Non-Commercial" not in lic
        assert model.get("hf_filename")

    default_ids = {m["id"] for m in default_models}
    for required in (
        "qwen_image_v1",
        "qwen_2.5_vl_7b_te",
        "qwen_image_vae",
        "wan2.2_i2v_high_noise_14b",
        "wan2.2_i2v_low_noise_14b",
        "wan2.2_i2v_lightx2v_high",
        "wan2.2_i2v_lightx2v_low",
        "umt5_xxl_fp8",
        "wan2.1_vae",
        "vieneu_tts_v3",
    ):
        assert required in default_ids

    assert "mmaudio_large_44k_v2" not in default_ids
    mmaudio = next(m for m in models if m["id"] == "mmaudio_large_44k_v2")
    assert mmaudio["commercial_allowed"] is False
    assert mmaudio["optional_benchmark_only"] is True
    assert mmaudio["code_license"] == "MIT"
    assert mmaudio["weights_license"] == "CC-BY-NC-4.0"

    flux = next(m for m in models if m["id"] == "flux1_dev_benchmark")
    assert flux["commercial_allowed"] is False
    assert flux["optional_benchmark_only"] is True
