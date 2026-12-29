"""Rating models and choosing the best few to offer (PLAN.md §8.4)."""

import pytest

from sciribe.core.ai.model_ranking import (
    TIERS,
    ModelInfo,
    assess,
    catalog,
    params_from_text,
    rank,
    recommended_model,
    with_downloads,
)
from sciribe.core.ai.providers.catalog import CATALOG

GB = 1024**3


@pytest.mark.parametrize(
    ("text", "billions"),
    [("7.6B", 7.6), ("494.03M", 0.49403), ("qwen3:8b", 8.0), ("gemma4:e4b", 4.0), ("llama3", None)],
)
def test_sizes(text, billions) -> None:
    assert params_from_text(text) == (pytest.approx(billions) if billions else None)


def test_size_decides_within_a_family() -> None:
    assert assess("ollama", ModelInfo("qwen3:14b", 14.8)).tier == "good"
    assert assess("ollama", ModelInfo("qwen3:4b", 4.0)).tier == "fair"
    weak = assess("ollama", ModelInfo("qwen3:1.7b", 1.7))
    assert weak.tier == "weak" and weak.summary.endswith(
        "Weak: fine for Explain, poor for citations"
    )
    # A renamed copy is still recognised; the size comes from the details.
    assert assess("ollama", ModelInfo("ims-qwen2.5-7b-q4:latest", 7.6)).tier == "fair"


def test_code_models_are_weak_and_embeddings_hidden() -> None:
    assert assess("ollama", ModelInfo("qwen2.5-coder:7b", 7.6)).tier == "weak"
    assert assess("ollama", ModelInfo("nomic-embed-text:latest")).hidden
    assert assess("ollama", ModelInfo("anything", writes_text=False)).hidden
    assert assess("gemini", ModelInfo("text-embedding-004")).hidden
    assert assess("gemini", ModelInfo("imagen-4.0-generate")).hidden


def test_unknown_models_are_not_rated_but_warned() -> None:
    a = assess("ollama", ModelInfo("tinything:1b", 1.1, context=4096))
    assert a.tier is None
    assert a.summary == (
        "Sciribe didn't verify this. Results can be poorer. Not rated: test it; "
        "A small model: expect weak citations; Reads only 4,096 tokens at once"
    )


def test_too_large_for_memory() -> None:
    a = assess("ollama", ModelInfo("qwen3:32b", 32, size_bytes=20 * GB), memory_bytes=16 * GB)
    assert a.too_large and "Too large" in a.summary
    assert not assess("ollama", ModelInfo("qwen3:32b", 32, 20 * GB), 64 * GB).too_large


def test_rank_puts_the_best_first_and_keeps_five() -> None:
    infos = [
        ModelInfo("qwen2.5:0.5b", 0.5),
        ModelInfo("qwen2.5-coder:7b", 7.6),
        ModelInfo("mystery:7b", 7.0),
        ModelInfo("qwen3:8b", 8.2),
        ModelInfo("gemma3:12b", 12.2),
        ModelInfo("qwen2.5:7b", 7.6),
        ModelInfo("qwen3:32b", 32.8, size_bytes=20 * GB),
        ModelInfo("nomic-embed-text"),
    ]
    r = rank("ollama", infos, memory_bytes=16 * GB)
    assert [a.name for a in r.top] == [
        "qwen3:8b",
        "gemma3:12b",
        "qwen2.5:7b",
        "qwen2.5:0.5b",
        "qwen2.5-coder:7b",
    ]
    assert [a.name for a in r.rest] == ["mystery:7b", "qwen3:32b"]  # too large: last
    assert [a.name for a in r.hidden] == ["nomic-embed-text"]
    assert r.rated


def test_cloud_newest_first_latest_alias_first_snapshots_later() -> None:
    names = [
        "gemini-2.5-flash",
        "gemini-3.6-flash",
        "gemini-flash-latest",
        "gemini-3.6-flash-preview-09-2026",
        "gemini-3.5-flash-lite",
        "gemma-3-27b-it",
        "gemini-embedding-001",
        "gemini-4-carbon-pro",
    ]
    r = rank("gemini", [ModelInfo(n) for n in names])
    assert [a.name for a in r.top] == [
        "gemini-flash-latest",
        "gemini-4-carbon-pro",
        "gemini-3.6-flash",
        "gemini-2.5-flash",
        "gemini-3.6-flash-preview-09-2026",
    ]
    assert [a.name for a in r.rest] == ["gemini-3.5-flash-lite", "gemma-3-27b-it"]


def test_anthropic_tiers() -> None:
    names = ["claude-haiku-5-5", "claude-opus-5-5", "claude-sonnet-5-5", "claude-3-haiku-20240307"]
    r = rank("anthropic", [ModelInfo(n) for n in names])
    # The tested models first, the recommended one at the top (Phase 6 step 6e-2).
    assert [(a.name, a.tier) for a in r.top] == [
        ("claude-haiku-5-5", "fair"),
        ("claude-sonnet-5-5", "good"),
        ("claude-opus-5-5", "good"),
    ]
    # Untested: under Advanced (step 6e-3).
    assert [(a.name, a.label) for a in r.rest] == [
        ("claude-3-haiku-20240307", "Not verified · Weak")
    ]


def test_the_catalog_file_is_well_formed() -> None:
    data = catalog()
    assert str(data["rated"])
    for provider in (p.key for p in CATALOG):
        assert data[provider], f"no ratings for {provider}"
        for rule in data[provider]:
            assert set(rule) <= {"match", "tier", "note", "hide", "min_b", "max_b"}, rule
            assert rule.get("hide") or rule["tier"] in TIERS, rule


# ---------------------------------------------------------------- tested models (6e-2)
def test_tested_models_get_stars_and_cost_and_one_is_recommended() -> None:
    names = ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-3-haiku"]
    r = rank("anthropic", [ModelInfo(n) for n in names])
    labels = {a.name: a.label for a in r.shown}
    assert labels["claude-haiku-5-5"] == "Recommended · ●●● · $"
    assert labels["claude-sonnet-5-5"] == "●●● · $$"
    assert labels["claude-opus-5-5"] == "●●● · $$$"
    assert labels["claude-3-haiku"] == "Not verified · Weak"  # the name-based guess
    assert [a.tier_class for a in r.shown] == ["verified"] * 3 + ["none"]
    assert "Tested by Sciribe: score 0.94" in r.shown[0].summary
    assert "USD per 1,000 tasks" in r.shown[0].summary
    assert r.note(local=False).startswith("● quality, $ cost per task")


def test_local_tested_models_get_a_speed_and_the_recommended_one_fits_the_memory() -> None:
    names = ["qwen3.5:4b", "gemma4:12b", "ministral-3:14b", "llama3.2:3b"]
    infos = [ModelInfo(n) for n in names]
    big = rank("ollama", infos, 32 * GB)
    assert big.shown[0].name == "gemma4:12b" and big.shown[0].label == "Recommended · ●○○ · Fast"
    assert {a.name: a.label for a in big.shown}["ministral-3:14b"] == "●○○ · Slow"
    assert recommended_model("ollama", 8 * GB) == "qwen3.5:4b"
    assert recommended_model("ollama", 32 * GB) == "gemma4:12b"
    assert recommended_model("ollama") == "qwen3.5:4b"  # memory unknown: the smaller
    small = rank("ollama", infos, 8 * GB)
    assert [a.name for a in small.shown if a.recommended] == ["qwen3.5:4b"]
    assert recommended_model("gemini") == "gemini-3.8-flash"
    assert recommended_model("mistral") is None


def test_every_recommended_model_is_a_tested_one() -> None:
    tested = catalog()["verified"]
    for provider, pick in catalog()["recommended_model"].items():
        names = [e["name"] for e in pick] if isinstance(pick, list) else [pick]
        assert all(n in tested[provider] for n in names), provider
    for entry in catalog()["recommended"]:
        assert entry["name"] in tested["ollama"]


def test_untested_cloud_models_say_not_verified_and_their_price() -> None:
    names = ["claude-opus-4-8", "claude-sonnet-4-6", "claude-haiku-5-5"]
    r = rank("anthropic", [ModelInfo(n) for n in names])
    assert [a.name for a in r.top] == ["claude-haiku-5-5"]
    labels = {a.name: a.label for a in r.rest}
    assert labels == {
        "claude-opus-4-8": "Not verified · Good · Can be expensive",
        "claude-sonnet-4-6": "Not verified · Good",
    }
    sonnet = next(a for a in r.rest if a.name == "claude-sonnet-4-6")
    assert "Price unknown: see the provider's pricing" in sonnet.summary


def test_no_tested_model_installed_keeps_the_best_guesses_in_the_main_list() -> None:
    r = rank("ollama", [ModelInfo("qwen3:8b", 8.2), ModelInfo("qwen2.5:0.5b", 0.5)], 16 * GB)
    assert [a.name for a in r.top] == ["qwen3:8b", "qwen2.5:0.5b"]
    assert all(a.label.startswith("Not verified") for a in r.top)


def test_tested_local_models_not_installed_are_offered_to_download() -> None:
    installed = [ModelInfo("qwen3.5:9b", 9.0), ModelInfo("qwen2.5:7b", 7.6)]
    big = rank("ollama", with_downloads(installed, 32 * GB), 32 * GB)
    top = {a.name: a.label for a in big.top}
    assert big.top[0].name == "gemma4:12b"
    assert top["gemma4:12b"] == "Recommended · ●○○ · Fast · download 7.7 GB"
    assert top["qwen3.5:9b"] == "●○○ · Fast"  # installed
    assert "qwen2.5:7b" in [a.name for a in big.rest]  # untested: Advanced
    small = with_downloads([], 8 * GB)  # only what fits 8 GB
    assert sorted(i.name for i in small) == ["ministral-3:3b", "qwen3.5:4b"]
    assert rank("ollama", small, 8 * GB).top[0].label.startswith("Recommended · ●○○")
