"""Tests chứng minh 0% hardcode chủ đề & Prompt Compiler VN→EN qua 2 chủ đề khác nhau."""

from __future__ import annotations

from pathlib import Path

from apps.api.config import REPO_ROOT
from apps.api.modules.llm_director.adapter import LLMProviderAdapter, LLMResponse, estimate_cost_usd
from apps.api.modules.llm_director.prompt_compiler import DataDrivenPromptCompiler
from apps.api.modules.themes_packs.loader import load_seed_bundle

FORBIDDEN_HARDCODED_TOPIC_TERMS = [
    "Điện Biên Phủ",
    "Đồi A1",
    "Mường Thanh",
    "mũ nan",
    "xe đạp thồ",
    "áo trấn thủ",
    "Hoàng Cầm",
    "vn_dbp1954_style",
    "phượng vĩ",
    "áo dài trắng",
    "vn_school90s_style",
    "19540313",
]


def test_api_source_has_zero_hardcoded_theme_keywords() -> None:
    api_dir = REPO_ROOT / "apps" / "api"
    py_files = sorted(api_dir.rglob("*.py"))
    assert py_files
    for py_file in py_files:
        text = py_file.read_text(encoding="utf-8")
        for term in FORBIDDEN_HARDCODED_TOPIC_TERMS:
            assert term.lower() not in text.lower(), (
                f"Vi phạm Rule 01 (hardcode chủ đề): tìm thấy '{term}' trong {py_file}"
            )


def test_compile_prompts_works_on_two_unrelated_themes() -> None:
    compiler = DataDrivenPromptCompiler()

    dbp_bundle = load_seed_bundle(REPO_ROOT / "seeds" / "pilot_dien_bien_phu_1954")
    dbp_res = compiler.compile_episode(dbp_bundle, use_llm=False)
    assert len(dbp_res.shots) == 4
    assert [s.time_window for s in dbp_res.shots] == ["00-05s", "05-10s", "10-15s", "15-20s"]
    assert dbp_res.shots[0].compiled_image_prompt.startswith("vn_dbp1954_style")
    assert "Muong Thanh valley basin" in dbp_res.shots[0].compiled_image_prompt
    assert "Chinese curved pagoda roof" in dbp_res.shots[0].compiled_negative_prompt
    assert "US Huey helicopter" in dbp_res.shots[0].compiled_negative_prompt
    assert "hand-woven Vietnamese bamboo helmet" in dbp_res.shots[1].compiled_image_prompt
    assert 38 <= dbp_res.total_narration_words <= 60

    school_bundle = load_seed_bundle(
        REPO_ROOT / "seeds" / "demo_other_themes" / "hoc_duong_90s"
    )
    school_res = compiler.compile_episode(school_bundle, use_llm=False)
    assert len(school_res.shots) == 4
    assert school_res.shots[0].compiled_image_prompt.startswith("vn_school90s_style")
    assert "royal poinciana" in school_res.shots[0].compiled_image_prompt
    assert "Japanese sailor school uniform" in school_res.shots[0].compiled_negative_prompt
    assert "vn_dbp1954_style" not in school_res.shots[0].compiled_image_prompt


class _FakeLLMAdapter(LLMProviderAdapter):
    def generate_text(
        self, prompt: str, *, system_prompt: str = "", model: str | None = None, json_mode: bool = False
    ) -> LLMResponse:
        return LLMResponse(
            text=(
                '{"shots":[{"shot_index":1,'
                '"compiled_image_prompt":"misty highland basin at dawn, cinematic 35mm",'
                '"compiled_video_prompt":"[00-05s] slow aerial drift over misty basin",'
                '"compiled_negative_prompt":"watermark, blurry"}]}'
            ),
            model="gemini-3.8-flash",
            input_tokens=1200,
            output_tokens=400,
            estimated_cost_usd=estimate_cost_usd("gemini-3.8-flash", 1200, 400),
        )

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
        raise NotImplementedError


def test_compile_prompts_with_llm_preserves_trigger_and_negative_guardrails() -> None:
    bundle = load_seed_bundle(REPO_ROOT / "seeds" / "pilot_dien_bien_phu_1954")
    compiler = DataDrivenPromptCompiler(llm_adapter=_FakeLLMAdapter())
    res = compiler.compile_episode(bundle, use_llm=True)
    assert res.mode == "GEMINI_ONTOLOGY"
    assert res.shots[0].compiled_image_prompt.startswith("vn_dbp1954_style")
    assert "Chinese curved pagoda roof" in res.shots[0].compiled_negative_prompt
    assert 0.0 < res.estimated_llm_cost_usd < 0.01
