"""Nạp động các gói dữ liệu cấu hình từ thư mục seeds/ (0% hardcode chủ đề)."""

from __future__ import annotations

import json
from pathlib import Path

from apps.api.modules.themes_packs.schemas import (
    EpisodeSeed,
    LoadedStylePackBundle,
    PromptOntologyEntry,
    StylePackVersionConfig,
    ThemeConfig,
)


def load_seed_bundle(seed_dir: Path) -> LoadedStylePackBundle:
    """Đọc theme.json, style_pack.json, ontologies.json và episode_*.json từ một thư mục seed."""
    seed_dir = seed_dir.resolve()
    if not seed_dir.is_dir():
        raise FileNotFoundError(f"Không tìm thấy thư mục seed: {seed_dir}")

    theme = ThemeConfig.model_validate(
        json.loads((seed_dir / "theme.json").read_text(encoding="utf-8"))
    )
    style_pack = StylePackVersionConfig.model_validate(
        json.loads((seed_dir / "style_pack.json").read_text(encoding="utf-8"))
    )
    if style_pack.theme_slug != theme.slug:
        raise ValueError(
            f"style_pack.theme_slug ('{style_pack.theme_slug}') không khớp theme.slug ('{theme.slug}')."
        )

    raw_ontologies = json.loads((seed_dir / "ontologies.json").read_text(encoding="utf-8"))
    ontologies = [PromptOntologyEntry.model_validate(item) for item in raw_ontologies]

    episode_files = sorted(seed_dir.glob("episode_*.json"))
    if not episode_files:
        raise FileNotFoundError(f"Không tìm thấy tệp episode_*.json trong {seed_dir}")
    episode = EpisodeSeed.model_validate(
        json.loads(episode_files[0].read_text(encoding="utf-8"))
    )

    # Kiểm định động dynamic_brief_values theo brief_schema_json
    theme.validate_brief_values(episode.dynamic_brief_values)

    return LoadedStylePackBundle(
        seed_dir=str(seed_dir),
        theme=theme,
        style_pack=style_pack,
        ontologies=ontologies,
        episode=episode,
    )
