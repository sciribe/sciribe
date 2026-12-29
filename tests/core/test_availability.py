"""What can run without the internet (PLAN.md §2.8)."""

from sciribe.core.ai.availability import needs_internet, offline_reason


def test_by_model_and_action():
    assert needs_internet(local=False, needs_sources=False)
    assert needs_internet(local=True, needs_sources=True)
    assert not needs_internet(local=True, needs_sources=False)


def test_reasons():
    assert offline_reason(local=True, needs_sources=False, provider="Ollama") == ""
    assert offline_reason(local=False, needs_sources=False, provider="Anthropic") == (
        "Needs the internet to reach Anthropic. You are offline."
    )
    assert "search for sources" in offline_reason(local=True, needs_sources=True, provider="x")
