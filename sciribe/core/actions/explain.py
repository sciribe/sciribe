"""Explain: explains the selected concepts, maths or jargon (PLAN.md §2.4). The answer
appears in the side panel; the text is unchanged. The prompt is
defaults/prompts/explain.yaml."""

from __future__ import annotations

from .base import PromptAction


def clean_result(text: str, original: str) -> str:
    return text.strip()


ACTION = PromptAction("explain", "Explain", clean_result, result="side-panel")
