"""Refine (PLAN.md §2.4): clarity, flow and grammar, as a tracked change."""

from sciribe.core.actions import ACTIONS
from sciribe.core.ai import prompts


def test_refine_is_registered_as_a_tracked_change():
    action = ACTIONS.get("refine")
    assert action.name == "Refine" and action.result == "tracked-change"
    assert not action.needs_sources  # works offline with a local model


def test_refine_prompt_keeps_meaning_and_markers():
    prompt = prompts.load("refine")
    assert "clarity" not in prompt.user and "{selection}" in prompt.user
    for rule in ("grammar", "meaning", "citation markers", "same length", "leave it"):
        assert rule in prompt.system


def test_refine_cleans_model_chatter():
    clean = ACTIONS.get("refine").clean_result
    assert clean("Here is the refined passage: Better text.", "Old text. ") == "Better text. "
    assert clean("Improved text: Better.", "x") == "Better."
