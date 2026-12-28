"""Bộ nạp dữ liệu mẫu (DB Seeder) 100% Data-Driven (0% hardcode tên chủ đề)."""

from __future__ import annotations

import hashlib
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.api.config import REPO_ROOT
from apps.api.db.models import (
    Episode,
    PromptOntology,
    Series,
    Shot,
    StylePack,
    StylePackAsset,
    StylePackVersion,
    Theme,
)
from apps.api.modules.dag_engine.catalog import build_default_episode_graph
from apps.api.modules.themes_packs.loader import load_seed_bundle


def discover_seed_dirs(seeds_root: Path | None = None) -> list[Path]:
    """Tự động quét mọi thư mục con hợp lệ trong seeds/ mà không hardcode tên chủ đề."""
    root = (seeds_root or (REPO_ROOT / "seeds")).resolve()
    if not root.is_dir():
        return []
    found: list[Path] = []
    for theme_json in sorted(root.rglob("theme.json")):
        candidate = theme_json.parent
        if (
            (candidate / "style_pack.json").is_file()
            and (candidate / "ontologies.json").is_file()
            and list(candidate.glob("episode_*.json"))
        ):
            found.append(candidate)
    return found


async def seed_bundle_into_db(session: AsyncSession, seed_dir: Path) -> dict[str, Any]:
    """Nạp idempotent một gói dữ liệu mẫu (Theme + StylePack + Ontology + Series + Episode + Shots)."""
    bundle = load_seed_bundle(seed_dir)

    # 1. Theme
    theme_row = (
        await session.execute(select(Theme).where(Theme.slug == bundle.theme.slug))
    ).scalar_one_or_none()
    if theme_row is None:
        theme_row = Theme(
            slug=bundle.theme.slug,
            name_vi=bundle.theme.name_vi,
            description_vi=bundle.theme.description_vi,
            brief_schema_json=bundle.theme.brief_schema_json.model_dump(),
            default_guardrails_json=bundle.theme.default_guardrails_json,
        )
        session.add(theme_row)
        await session.flush()
    else:
        theme_row.name_vi = bundle.theme.name_vi
        theme_row.description_vi = bundle.theme.description_vi
        theme_row.brief_schema_json = bundle.theme.brief_schema_json.model_dump()
        theme_row.default_guardrails_json = bundle.theme.default_guardrails_json

    # 2. StylePack & StylePackVersion
    pack_row = (
        await session.execute(select(StylePack).where(StylePack.slug == bundle.style_pack.slug))
    ).scalar_one_or_none()
    if pack_row is None:
        pack_row = StylePack(
            theme_id=theme_row.id,
            slug=bundle.style_pack.slug,
            name_vi=bundle.style_pack.name_vi,
            description_vi=bundle.style_pack.description_vi,
            is_locked_ip=True,
        )
        session.add(pack_row)
        await session.flush()

    visual_cfg = dict(bundle.style_pack.visual_config_json)
    visual_cfg["trigger_token"] = bundle.style_pack.trigger_token
    visual_cfg["max_character_focus_pct"] = bundle.style_pack.max_character_focus_pct

    ver_row = (
        await session.execute(
            select(StylePackVersion).where(
                StylePackVersion.style_pack_id == pack_row.id,
                StylePackVersion.version_tag == bundle.style_pack.version_tag,
            )
        )
    ).scalar_one_or_none()
    if ver_row is None:
        ver_row = StylePackVersion(
            style_pack_id=pack_row.id,
            version_tag=bundle.style_pack.version_tag,
            status=bundle.style_pack.status,
            visual_config_json=visual_cfg,
            post_preset_json=bundle.style_pack.post_preset_json,
            director_system_prompt=bundle.style_pack.director_system_prompt,
        )
        session.add(ver_row)
        await session.flush()
    else:
        ver_row.visual_config_json = visual_cfg
        ver_row.post_preset_json = bundle.style_pack.post_preset_json
        ver_row.director_system_prompt = bundle.style_pack.director_system_prompt

    if ver_row.status == "GOLDEN":
        pack_row.active_golden_version_id = ver_row.id

    # 3. StylePackAssets (tự phát hiện file .cube trong thư mục assets/ nếu có)
    assets_dir = Path(bundle.seed_dir) / "assets"
    if assets_dir.is_dir():
        for cube_file in sorted(assets_dir.glob("*.cube")):
            r2_key = f"style_packs/{pack_row.slug}/{ver_row.version_tag}/luts/{cube_file.name}"
            existing_asset = (
                await session.execute(
                    select(StylePackAsset).where(
                        StylePackAsset.style_pack_version_id == ver_row.id,
                        StylePackAsset.r2_key == r2_key,
                    )
                )
            ).scalar_one_or_none()
            if existing_asset is None:
                raw_bytes = cube_file.read_bytes()
                session.add(
                    StylePackAsset(
                        style_pack_version_id=ver_row.id,
                        asset_type="COLOR_LUT",
                        name_vi=f"LUT màu 35mm ({cube_file.stem})",
                        r2_key=r2_key,
                        sha256_hash=hashlib.sha256(raw_bytes).hexdigest(),
                        file_size_bytes=len(raw_bytes),
                        metadata_json={"local_seed_path": str(cube_file)},
                        is_secret_ip=False,
                    )
                )

    # 4. PromptOntologies (idempotent theo vi_keyword + category)
    existing_onts = {
        (o.category, o.vi_keyword): o
        for o in (
            await session.execute(
                select(PromptOntology).where(
                    PromptOntology.style_pack_version_id == ver_row.id
                )
            )
        ).scalars()
    }
    for entry in bundle.ontologies:
        key = (entry.category, entry.vi_keyword)
        if key not in existing_onts:
            session.add(
                PromptOntology(
                    style_pack_version_id=ver_row.id,
                    category=entry.category,
                    vi_keyword=entry.vi_keyword,
                    en_visual_expansion=entry.en_visual_expansion,
                    negative_terms=entry.negative_terms,
                    priority=entry.priority,
                    is_active=entry.is_active,
                )
            )

    # 5. Series & Episode (kèm đồ thị DAG 8 khối mặc định)
    series_title = f"Tuyển tập: {pack_row.name_vi}"
    series_row = (
        await session.execute(
            select(Series).where(
                Series.theme_id == theme_row.id,
                Series.title_vi == series_title,
            )
        )
    ).scalar_one_or_none()
    if series_row is None:
        series_row = Series(
            theme_id=theme_row.id,
            default_pack_version_id=ver_row.id,
            title_vi=series_title,
            synopsis_vi=pack_row.description_vi,
            aspect_ratio=bundle.episode.aspect_ratio,
            target_duration_sec=bundle.episode.target_duration_sec,
        )
        session.add(series_row)
        await session.flush()

    ep_row = (
        await session.execute(
            select(Episode).where(
                Episode.series_id == series_row.id,
                Episode.episode_number == bundle.episode.episode_number,
            )
        )
    ).scalar_one_or_none()
    narration_joined = " ".join(
        s.narration_line_vi.strip() for s in bundle.episode.shots if s.narration_line_vi.strip()
    )
    if ep_row is None:
        default_graph = build_default_episode_graph(
            episode_title_vi=bundle.episode.title_vi,
            raw_script_vi=bundle.episode.raw_script_vi,
            style_pack_version_id=ver_row.id,
        )
        ep_row = Episode(
            series_id=series_row.id,
            episode_number=bundle.episode.episode_number,
            title_vi=bundle.episode.title_vi,
            style_pack_version_id=ver_row.id,
            raw_script_vi=bundle.episode.raw_script_vi,
            narration_script_vi=narration_joined,
            dynamic_brief_values=bundle.episode.dynamic_brief_values,
            dag_graph_json=default_graph,
            dag_node_outputs_json={},
            status="DRAFT",
        )
        session.add(ep_row)
        await session.flush()

    # 6. Shots
    existing_shots = {
        sh.shot_index: sh
        for sh in (
            await session.execute(select(Shot).where(Shot.episode_id == ep_row.id))
        ).scalars()
    }
    for s_seed in bundle.episode.shots:
        if s_seed.shot_index not in existing_shots:
            session.add(
                Shot(
                    episode_id=ep_row.id,
                    source_node_id="node_ai_director",
                    shot_index=s_seed.shot_index,
                    duration_sec=Decimal(str(s_seed.duration_sec)),
                    shot_type=s_seed.shot_type,
                    camera_motion=s_seed.camera_motion,
                    scene_desc_vi=s_seed.scene_desc_vi,
                    narration_line_vi=s_seed.narration_line_vi,
                    sfx_cue_vi=s_seed.sfx_cue_vi,
                )
            )

    await session.commit()
    return {
        "theme_id": theme_row.id,
        "theme_slug": theme_row.slug,
        "style_pack_id": pack_row.id,
        "style_pack_slug": pack_row.slug,
        "style_pack_version_id": ver_row.id,
        "series_id": series_row.id,
        "episode_id": ep_row.id,
    }


async def seed_all_discovered_bundles(
    session: AsyncSession, seeds_root: Path | None = None
) -> list[dict[str, Any]]:
    """Quét và nạp toàn bộ thư mục seed hợp lệ trong seeds/."""
    results: list[dict[str, Any]] = []
    for seed_dir in discover_seed_dirs(seeds_root):
        results.append(await seed_bundle_into_db(session, seed_dir))
    return results
