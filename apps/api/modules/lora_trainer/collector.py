"""Bộ thu thập ảnh tư liệu từ nguồn cấu hình, lọc OpenAI Vision & Auto-Caption (0% hardcode)."""

from __future__ import annotations

import hashlib
import json
import tarfile
import tempfile
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, Field

from apps.api.modules.llm_director.adapter import LLMProviderAdapter
from apps.api.modules.themes_packs.r2_storage import R2StorageClient
from apps.api.modules.themes_packs.schemas import StylePackVersionConfig

DEFAULT_USER_AGENT = "VNFilmStudioCurator/0.2 (https://github.com/vnfilm-studio; research@vnfilm.local)"
COMMONS_API_URL = "https://commons.wikimedia.org/w/api.php"
VALID_PILLARS = ("LANDSCAPE", "ARCHITECTURE", "PROP", "DISTANT_FIGURE")


def _get_with_backoff(
    client: httpx.Client,
    url: str,
    *,
    params: dict[str, Any] | None = None,
    max_retries: int = 4,
) -> httpx.Response | None:
    for attempt in range(max_retries):
        try:
            resp = client.get(url, params=params)
        except Exception:  # noqa: BLE001
            if attempt < max_retries - 1:
                time.sleep(1.5 * (attempt + 1))
                continue
            return None
        if resp.status_code == 429:
            retry_after_raw = resp.headers.get("Retry-After") or ""
            try:
                wait_sec = min(15.0, max(2.0, float(retry_after_raw)))
            except ValueError:
                wait_sec = 2.5 * (attempt + 1)
            time.sleep(wait_sec)
            continue
        if resp.status_code in (500, 502, 503, 504) and attempt < max_retries - 1:
            time.sleep(1.5 * (attempt + 1))
            continue
        return resp
    return None


class DatasetSourceConfig(BaseModel):
    target_min_images: int = Field(default=50, ge=1)
    target_max_images: int = Field(default=60, ge=1)
    max_candidates_to_scan: int = Field(default=130, ge=1)
    wikimedia_categories: list[str] = Field(default_factory=list)
    wikimedia_queries: list[str] = Field(default_factory=list)
    exclude_title_keywords: list[str] = Field(default_factory=list)
    curation_rules_en: str = ""


class CuratedImageRecord(BaseModel):
    filename: str
    caption_file: str
    pillar: str
    score: int
    reason_vi: str
    caption_en: str
    source_title: str
    source_url: str
    license: str
    width: int
    height: int
    sha256: str


class DatasetCollectionResult(BaseModel):
    seed_dir: str
    output_dir: str
    archive_path: str
    r2_key: str | None = None
    candidates_found: int
    candidates_scanned: int
    kept_count: int
    pillar_counts: dict[str, int]
    estimated_llm_cost_usd: float
    ready_for_training: bool


def load_dataset_source_config(seed_dir: Path) -> DatasetSourceConfig:
    path = seed_dir / "dataset_sources.json"
    if not path.is_file():
        raise FileNotFoundError(f"Không tìm thấy tệp cấu hình nguồn dataset: {path}")
    return DatasetSourceConfig.model_validate(json.loads(path.read_text(encoding="utf-8")))


def _title_is_excluded(title: str, excluded_keywords: list[str]) -> bool:
    low = title.lower()
    if not low.endswith((".jpg", ".jpeg", ".png")):
        return True
    return any(kw.lower() in low for kw in excluded_keywords)


def fetch_wikimedia_candidates(
    source_cfg: DatasetSourceConfig,
    *,
    http_client: httpx.Client | None = None,
    sleep_sec: float = 0.8,
) -> list[dict[str, Any]]:
    """Thu thập metadata ứng viên ảnh JPEG/PNG bằng single-request generator (chống HTTP 429)."""
    client = http_client or httpx.Client(
        timeout=25.0,
        follow_redirects=True,
        headers={"User-Agent": DEFAULT_USER_AGENT},
    )
    candidates: list[dict[str, Any]] = []
    seen_titles: set[str] = set()

    def _consume_pages(pages: dict[str, Any]) -> None:
        for page in pages.values():
            title = str(page.get("title") or "")
            if not title or title in seen_titles:
                continue
            if _title_is_excluded(title, source_cfg.exclude_title_keywords):
                continue
            infos = page.get("imageinfo") or []
            if not infos:
                continue
            ii = infos[0]
            mime = str(ii.get("mime") or "")
            if mime not in ("image/jpeg", "image/png"):
                continue
            width = int(ii.get("width") or 0)
            height = int(ii.get("height") or 0)
            if width < 480 or height < 360:
                continue
            ratio = width / float(height)
            if ratio < 0.35 or ratio > 2.8:
                continue
            url = str(ii.get("thumburl") or ii.get("url") or "")
            if not url:
                continue
            ext = ii.get("extmetadata") or {}
            license_name = str((ext.get("LicenseShortName") or {}).get("value") or "Unknown")
            seen_titles.add(title)
            candidates.append(
                {
                    "title": title,
                    "url": url,
                    "orig_url": str(ii.get("descriptionurl") or url),
                    "mime": mime,
                    "width": int(ii.get("thumbwidth") or width),
                    "height": int(ii.get("thumbheight") or height),
                    "license": license_name,
                }
            )

    for cat in source_cfg.wikimedia_categories:
        resp = _get_with_backoff(
            client,
            COMMONS_API_URL,
            params={
                "action": "query",
                "generator": "categorymembers",
                "gcmtitle": cat,
                "gcmtype": "file",
                "gcmlimit": 50,
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": 800,
                "format": "json",
            },
        )
        if resp is not None and resp.status_code == 200 and resp.text.strip():
            _consume_pages((resp.json().get("query") or {}).get("pages") or {})
        if sleep_sec > 0:
            time.sleep(sleep_sec)

    for query in source_cfg.wikimedia_queries:
        resp = _get_with_backoff(
            client,
            COMMONS_API_URL,
            params={
                "action": "query",
                "generator": "search",
                "gsrsearch": query,
                "gsrnamespace": 6,
                "gsrlimit": 25,
                "prop": "imageinfo",
                "iiprop": "url|size|mime|extmetadata",
                "iiurlwidth": 800,
                "format": "json",
            },
        )
        if resp is not None and resp.status_code == 200 and resp.text.strip():
            _consume_pages((resp.json().get("query") or {}).get("pages") or {})
        if sleep_sec > 0:
            time.sleep(sleep_sec)

    return candidates


def _evaluate_candidate_with_llm(
    image_path: Path,
    mime: str,
    candidate: dict[str, Any],
    style_pack: StylePackVersionConfig,
    curation_rules_en: str,
    llm_adapter: LLMProviderAdapter,
) -> tuple[dict[str, Any] | None, float]:
    prompt = json.dumps(
        {
            "task": (
                f"Evaluate this candidate photo for training a style LoRA for '{style_pack.name_vi}' "
                f"(trigger token: '{style_pack.trigger_token}')."
            ),
            "source_title": candidate.get("title", ""),
            "curation_rules": curation_rules_en,
            "caption_rules": (
                "If keep=true, write ONE concise English sentence describing ONLY framing, camera angle, "
                "subject placement, and lighting/atmosphere. Do NOT include trigger token or global film grain."
            ),
            "output_json_schema": {
                "keep": "boolean",
                "pillar": "one of: LANDSCAPE, ARCHITECTURE, PROP, DISTANT_FIGURE",
                "score": "integer 1..5",
                "reason_vi": "short Vietnamese reason",
                "caption_en": "concise English caption if keep=true else empty string",
            },
        },
        ensure_ascii=False,
    )
    res = llm_adapter.analyze_media(
        image_path,
        mime,
        prompt,
        system_prompt=style_pack.director_system_prompt,
        json_mode=True,
    )
    try:
        parsed = json.loads(res.text)
    except Exception:  # noqa: BLE001
        return None, res.estimated_cost_usd
    return parsed, res.estimated_cost_usd


def _select_balanced_top(
    accepted: list[dict[str, Any]], max_images: int
) -> list[dict[str, Any]]:
    """Ưu tiên cân bằng các nhóm pillar rồi chọn các ảnh điểm cao nhất."""
    buckets: dict[str, list[dict[str, Any]]] = {p: [] for p in VALID_PILLARS}
    for item in accepted:
        pillar = item["pillar"] if item["pillar"] in buckets else "LANDSCAPE"
        buckets[pillar].append(item)
    for bucket in buckets.values():
        bucket.sort(key=lambda x: (-int(x["score"]), x["candidate"]["title"]))

    selected: list[dict[str, Any]] = []
    idx = 0
    while len(selected) < max_images:
        added_any = False
        for pillar in VALID_PILLARS:
            bucket = buckets[pillar]
            if idx < len(bucket) and len(selected) < max_images:
                selected.append(bucket[idx])
                added_any = True
        if not added_any:
            break
        idx += 1
    return selected


def collect_curated_dataset(
    seed_dir: Path,
    style_pack: StylePackVersionConfig,
    output_dir: Path,
    llm_adapter: LLMProviderAdapter,
    *,
    r2_client: R2StorageClient | None = None,
    http_client: httpx.Client | None = None,
    max_workers: int = 5,
    sleep_sec: float = 0.8,
) -> DatasetCollectionResult:
    """Quy trình đầu-cuối: tải ứng viên -> khử trùng SHA-256 -> lọc & caption Vision -> đóng gói R2."""
    source_cfg = load_dataset_source_config(seed_dir)
    client = http_client or httpx.Client(
        timeout=25.0,
        follow_redirects=True,
        headers={"User-Agent": DEFAULT_USER_AGENT},
    )

    candidates = fetch_wikimedia_candidates(source_cfg, http_client=client, sleep_sec=sleep_sec)
    train_dir = output_dir / "train"
    manifest_path = output_dir / "dataset_manifest.json"
    existing_records: list[CuratedImageRecord] = []
    seen_hashes: set[str] = set()
    seen_titles: set[str] = set()
    prior_cost = 0.0
    if manifest_path.is_file() and train_dir.is_dir():
        try:
            old_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            prior_cost = float(old_manifest.get("estimated_llm_cost_usd") or 0.0)
            for raw_rec in old_manifest.get("images") or []:
                rec = CuratedImageRecord.model_validate(raw_rec)
                if (train_dir / rec.filename).is_file():
                    existing_records.append(rec)
                    seen_hashes.add(rec.sha256)
                    seen_titles.add(rec.source_title)
        except Exception:  # noqa: BLE001
            existing_records = []
            seen_hashes = set()
            seen_titles = set()

    fresh_candidates = [c for c in candidates if c["title"] not in seen_titles]
    to_scan = fresh_candidates[: source_cfg.max_candidates_to_scan]
    needed = max(0, source_cfg.target_max_images - len(existing_records))
    total_cost = prior_cost
    downloaded: list[tuple[dict[str, Any], Path, str]] = []
    accepted: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory() as tmp_raw:
        tmp_dir = Path(tmp_raw)
        if needed > 0:
            for idx, cand in enumerate(to_scan, start=1):
                resp = _get_with_backoff(client, cand["url"])
                if resp is None or resp.status_code != 200 or len(resp.content) < 8192:
                    continue
                digest = hashlib.sha256(resp.content).hexdigest()
                if digest in seen_hashes:
                    continue
                seen_hashes.add(digest)
                ext = ".png" if cand["mime"] == "image/png" else ".jpg"
                dest = tmp_dir / f"cand_{idx:03d}{ext}"
                dest.write_bytes(resp.content)
                downloaded.append((cand, dest, digest))
                if sleep_sec > 0:
                    time.sleep(min(0.20, sleep_sec))

        if needed > 0 and downloaded:
            with ThreadPoolExecutor(max_workers=max_workers) as pool:
                futs = {
                    pool.submit(
                        _evaluate_candidate_with_llm,
                        img_path,
                        cand["mime"],
                        cand,
                        style_pack,
                        source_cfg.curation_rules_en,
                        llm_adapter,
                    ): (cand, img_path, digest)
                    for cand, img_path, digest in downloaded
                }
                for fut in as_completed(futs):
                    cand, img_path, digest = futs[fut]
                    try:
                        verdict, cost = fut.result()
                    except Exception:  # noqa: BLE001
                        continue
                    total_cost += cost
                    if not verdict:
                        continue
                    score = int(verdict.get("score") or 0)
                    keep = bool(verdict.get("keep")) and score >= 3
                    caption = str(verdict.get("caption_en") or "").strip().replace("\n", " ")
                    if keep and caption:
                        pillar = str(verdict.get("pillar") or "LANDSCAPE").upper()
                        if pillar not in VALID_PILLARS:
                            pillar = "LANDSCAPE"
                        accepted.append(
                            {
                                "candidate": cand,
                                "path": img_path,
                                "sha256": digest,
                                "pillar": pillar,
                                "score": score,
                                "reason_vi": str(verdict.get("reason_vi") or ""),
                                "caption_en": caption,
                            }
                        )

        selected_new = _select_balanced_top(accepted, needed)

        train_dir.mkdir(parents=True, exist_ok=True)
        preserved_bytes: list[tuple[CuratedImageRecord, bytes]] = []
        for rec in existing_records:
            preserved_bytes.append((rec, (train_dir / rec.filename).read_bytes()))
        for old in train_dir.iterdir():
            if old.is_file():
                old.unlink()

        records: list[CuratedImageRecord] = []
        next_idx = 1
        for rec, raw_img in preserved_bytes:
            ext = Path(rec.filename).suffix.lower() or ".jpg"
            img_name = f"img_{next_idx:03d}{ext}"
            txt_name = f"img_{next_idx:03d}.txt"
            (train_dir / img_name).write_bytes(raw_img)
            (train_dir / txt_name).write_text(rec.caption_en + "\n", encoding="utf-8")
            records.append(rec.model_copy(update={"filename": img_name, "caption_file": txt_name}))
            next_idx += 1

        for item in selected_new:
            src_path: Path = item["path"]
            ext = src_path.suffix.lower() or ".jpg"
            img_name = f"img_{next_idx:03d}{ext}"
            txt_name = f"img_{next_idx:03d}.txt"
            (train_dir / img_name).write_bytes(src_path.read_bytes())
            caption_en = item["caption_en"]
            if not caption_en.startswith(style_pack.trigger_token):
                caption_text = f"{style_pack.trigger_token}, {caption_en}"
            else:
                caption_text = caption_en
            (train_dir / txt_name).write_text(caption_text + "\n", encoding="utf-8")
            cand = item["candidate"]
            records.append(
                CuratedImageRecord(
                    filename=img_name,
                    caption_file=txt_name,
                    pillar=item["pillar"],
                    score=item["score"],
                    reason_vi=item["reason_vi"],
                    caption_en=caption_text,
                    source_title=cand["title"],
                    source_url=cand["orig_url"],
                    license=cand["license"],
                    width=cand["width"],
                    height=cand["height"],
                    sha256=item["sha256"],
                )
            )
            next_idx += 1

    pillar_counts = dict(Counter(r.pillar for r in records))
    manifest_data = {
        "style_pack_slug": style_pack.slug,
        "style_pack_version": style_pack.version_tag,
        "trigger_token": style_pack.trigger_token,
        "kept_count": len(records),
        "pillar_counts": pillar_counts,
        "estimated_llm_cost_usd": round(total_cost, 6),
        "images": [r.model_dump() for r in records],
    }
    manifest_path.write_text(json.dumps(manifest_data, ensure_ascii=False, indent=2), encoding="utf-8")

    archive_path = output_dir / "dataset_v01.tar.gz"
    with tarfile.open(archive_path, "w:gz") as tf:
        tf.add(train_dir, arcname="train")
        tf.add(manifest_path, arcname="dataset_manifest.json")

    r2_key: str | None = None
    if r2_client is not None:
        r2_key = f"datasets/{style_pack.slug}/{style_pack.version_tag}/dataset_v01.tar.gz"
        r2_client.upload_file(r2_client.vault_bucket, r2_key, archive_path)

    return DatasetCollectionResult(
        seed_dir=str(seed_dir),
        output_dir=str(output_dir),
        archive_path=str(archive_path),
        r2_key=r2_key,
        candidates_found=len(candidates),
        candidates_scanned=len(downloaded),
        kept_count=len(records),
        pillar_counts=pillar_counts,
        estimated_llm_cost_usd=round(total_cost, 6),
        ready_for_training=len(records) >= source_cfg.target_min_images,
    )
