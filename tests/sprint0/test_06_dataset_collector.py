"""Tests unit cho bộ gom, lọc Vision & Auto-Caption dataset (0% hardcode chủ đề)."""

from __future__ import annotations

import json
import tarfile
from pathlib import Path

import httpx

from apps.api.config import REPO_ROOT
from apps.api.modules.llm_director.adapter import LLMProviderAdapter, LLMResponse
from apps.api.modules.lora_trainer.collector import collect_curated_dataset
from apps.api.modules.themes_packs.loader import load_seed_bundle


class _FakeVisionCuratorLLM(LLMProviderAdapter):
    def generate_text(
        self, prompt: str, *, system_prompt: str = "", model: str | None = None, json_mode: bool = False
    ) -> LLMResponse:
        raise NotImplementedError

    def analyze_media(
        self,
        media_path: Path,
        mime_type: str,
        prompt: str,
        *,
        system_prompt: str = "",
        model: str | None = None,
        json_mode: bool = True,
    ) -> LLMResponse:
        data = json.loads(prompt)
        keep = "bad_map" not in data["source_title"].lower()
        return LLMResponse(
            text=json.dumps(
                {
                    "keep": keep,
                    "pillar": "LANDSCAPE",
                    "score": 4 if keep else 1,
                    "reason_vi": "Đạt" if keep else "Loại bản đồ",
                    "caption_en": "Wide misty mountain ridge in soft morning light." if keep else "",
                }
            ),
            model="gpt-4.1-mini",
            input_tokens=300,
            output_tokens=40,
            estimated_cost_usd=0.0002,
        )


def test_collect_curated_dataset_filters_dedupes_and_archives(tmp_path: Path) -> None:
    seed_dir = tmp_path / "seed"
    seed_dir.mkdir()
    (seed_dir / "dataset_sources.json").write_text(
        json.dumps(
            {
                "target_min_images": 1,
                "target_max_images": 5,
                "max_candidates_to_scan": 10,
                "wikimedia_categories": ["Category:Demo"],
                "wikimedia_queries": [],
                "exclude_title_keywords": ["map"],
                "curation_rules_en": "Keep authentic photos.",
            }
        ),
        encoding="utf-8",
    )

    fake_img_1 = b"\xff\xd8\xff\xe0" + b"A" * 10000
    fake_img_2 = b"\xff\xd8\xff\xe0" + b"B" * 10000

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if "generator=categorymembers" in url:
            return httpx.Response(
                200,
                json={
                    "query": {
                        "pages": {
                            "1": {
                                "title": "File:Good_Hill_1.jpg",
                                "imageinfo": [
                                    {
                                        "url": "https://upload.example/h1.jpg",
                                        "mime": "image/jpeg",
                                        "width": 1024,
                                        "height": 768,
                                    }
                                ],
                            },
                            "2": {
                                "title": "File:Good_Hill_2.jpg",
                                "imageinfo": [
                                    {
                                        "url": "https://upload.example/h2.jpg",
                                        "mime": "image/jpeg",
                                        "width": 1024,
                                        "height": 768,
                                    }
                                ],
                            },
                            "3": {
                                "title": "File:Excluded_Map.jpg",
                                "imageinfo": [
                                    {
                                        "url": "https://upload.example/m.jpg",
                                        "mime": "image/jpeg",
                                        "width": 1024,
                                        "height": 768,
                                    }
                                ],
                            },
                        }
                    }
                },
            )
        if "h1.jpg" in url:
            return httpx.Response(200, content=fake_img_1)
        if "h2.jpg" in url:
            return httpx.Response(200, content=fake_img_2)
        return httpx.Response(404)

    bundle = load_seed_bundle(REPO_ROOT / "seeds" / "pilot_dien_bien_phu_1954")
    out_dir = tmp_path / "out"
    res = collect_curated_dataset(
        seed_dir,
        bundle.style_pack,
        out_dir,
        _FakeVisionCuratorLLM(),
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
        sleep_sec=0.0,
    )
    assert res.kept_count == 2
    assert res.ready_for_training is True
    assert (out_dir / "train" / "img_001.jpg").exists()
    txt = (out_dir / "train" / "img_001.txt").read_text(encoding="utf-8")
    assert txt.startswith("vn_dbp1954_style, ")
    assert Path(res.archive_path).exists()
    with tarfile.open(res.archive_path, "r:gz") as tf:
        names = tf.getnames()
        assert "dataset_manifest.json" in names
        assert any(n.endswith("img_001.jpg") for n in names)
