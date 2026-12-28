"""Pipeline chuẩn bị Dataset LoRA, Auto-Caption qua Gemini và đóng gói cấu hình ai-toolkit."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from apps.api.modules.llm_director.adapter import LLMProviderAdapter
from apps.api.modules.themes_packs.schemas import StylePackVersionConfig

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


class DatasetAuditReport(BaseModel):
    images_dir: str
    total_images: int
    recommended_min: int = 50
    recommended_max: int = 60
    ready_for_training: bool
    image_files: list[str] = Field(default_factory=list)
    warnings_vi: list[str] = Field(default_factory=list)


def audit_dataset_dir(
    images_dir: Path, *, recommended_min: int = 50, recommended_max: int = 60
) -> DatasetAuditReport:
    """Kiểm tra thư mục ảnh tư liệu huấn luyện LoRA (đủ số lượng & định dạng chuẩn)."""
    if not images_dir.is_dir():
        return DatasetAuditReport(
            images_dir=str(images_dir),
            total_images=0,
            recommended_min=recommended_min,
            recommended_max=recommended_max,
            ready_for_training=False,
            warnings_vi=[f"Chưa tồn tại thư mục ảnh: {images_dir}"],
        )
    files = sorted(
        p for p in images_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )
    warnings: list[str] = []
    if len(files) < recommended_min:
        warnings.append(
            f"Số lượng ảnh hiện có ({len(files)}) ít hơn mức khuyến nghị ({recommended_min}–{recommended_max})."
        )
    elif len(files) > recommended_max * 2:
        warnings.append(
            f"Số lượng ảnh ({len(files)}) khá lớn; nên lọc lại {recommended_min}–{recommended_max} ảnh nét nhất."
        )
    return DatasetAuditReport(
        images_dir=str(images_dir),
        total_images=len(files),
        recommended_min=recommended_min,
        recommended_max=recommended_max,
        ready_for_training=len(files) >= recommended_min,
        image_files=[str(p) for p in files],
        warnings_vi=warnings,
    )


def auto_caption_dataset(
    images_dir: Path,
    style_pack: StylePackVersionConfig,
    llm_adapter: LLMProviderAdapter,
) -> dict[str, Any]:
    """Dùng Gemini sinh caption mô tả bố cục/ánh sáng/góc máy kèm trigger_token cho từng ảnh."""
    audit = audit_dataset_dir(images_dir)
    total_cost = 0.0
    captioned: list[str] = []

    for img_str in audit.image_files:
        img_path = Path(img_str)
        mime = "image/png" if img_path.suffix.lower() == ".png" else "image/jpeg"
        prompt = (
            f"Describe this training photo for a style LoRA triggered by '{style_pack.trigger_token}'. "
            "Write ONE concise English sentence focusing on framing, lighting, camera angle, and subject placement. "
            "Do NOT describe global color palette or film grain that the LoRA should absorb as its style."
        )
        res = llm_adapter.analyze_media(
            img_path,
            mime,
            prompt,
            system_prompt=style_pack.director_system_prompt,
            json_mode=False,
        )
        caption = res.text.strip().replace("\n", " ")
        if not caption.startswith(style_pack.trigger_token):
            caption = f"{style_pack.trigger_token}, {caption}"
        img_path.with_suffix(".txt").write_text(caption + "\n", encoding="utf-8")
        captioned.append(str(img_path.with_suffix(".txt")))
        total_cost += res.estimated_cost_usd

    return {
        "captioned_count": len(captioned),
        "caption_files": captioned,
        "estimated_llm_cost_usd": round(total_cost, 6),
    }


def build_aitoolkit_config(
    style_pack: StylePackVersionConfig,
    *,
    dataset_path_remote: str = "/data/datasets/current_pack",
    output_folder_remote: str = "/dev/shm/vault_loras",
    rank: int | None = None,
    alpha: int | None = None,
    learning_rate: float | None = None,
    steps: int | None = None,
) -> dict[str, Any]:
    """Sinh cấu hình YAML chuẩn cho ai-toolkit trên Vast.ai A100 80GB."""
    base_model = str(style_pack.visual_config_json.get("base_image_model", "qwen_image_v1"))
    is_qwen_image = "qwen" in base_model.lower()
    is_flux = "flux" in base_model.lower()
    job_name = f"{style_pack.slug}_{style_pack.version_tag}".replace("-", "_")

    if is_qwen_image:
        eff_rank = rank if rank is not None else 16
        eff_alpha = alpha if alpha is not None else 16
        eff_lr = learning_rate if learning_rate is not None else 1e-4
        eff_steps = steps if steps is not None else 600
        save_every = 300
        resolutions = [768]
        model_cfg: dict[str, Any] = {
            "name_or_path": "Qwen/Qwen-Image",
            "arch": "qwen_image",
            "quantize": True,
            "qtype": "qfloat8",
            "quantize_te": True,
            "qtype_te": "qfloat8",
            "low_vram": False,
        }
    else:
        eff_rank = rank if rank is not None else 32
        eff_alpha = alpha if alpha is not None else 16
        eff_lr = learning_rate if learning_rate is not None else 2e-4
        eff_steps = steps if steps is not None else 1500
        save_every = 500
        resolutions = [512, 768, 1024]
        model_cfg = {"name_or_path": base_model, "is_flux": is_flux}

    return {
        "job": "extension",
        "config": {
            "name": job_name,
            "process": [
                {
                    "type": "sd_trainer",
                    "training_folder": output_folder_remote,
                    "device": "cuda:0",
                    "trigger_word": style_pack.trigger_token,
                    "network": {"type": "lora", "linear": eff_rank, "linear_alpha": eff_alpha},
                    "save": {"dtype": "bf16", "save_every": save_every, "max_step_saves_to_keep": 2},
                    "datasets": [
                        {
                            "folder_path": dataset_path_remote,
                            "caption_ext": "txt",
                            "cache_latents_to_disk": True,
                            "resolution": resolutions,
                        }
                    ],
                    "train": {
                        "batch_size": 1,
                        "steps": eff_steps,
                        "gradient_accumulation_steps": 1,
                        "train_unet": True,
                        "train_text_encoder": False,
                        "gradient_checkpointing": True,
                        "cache_text_embeddings": is_qwen_image,
                        "noise_scheduler": "flowmatch",
                        "optimizer": "adamw8bit",
                        "lr": eff_lr,
                        "dtype": "bf16",
                    },
                    "model": model_cfg,
                }
            ],
        },
    }


def write_aitoolkit_yaml(config: dict[str, Any], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(yaml.safe_dump(config, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return output_path
