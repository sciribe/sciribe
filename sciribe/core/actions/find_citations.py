"""Find citations (PLAN.md §12 step 8a): papers for the claims in the selection, as one
AI comment per paragraph with Insert / Dismiss; the text stays as it is. Its steps are
core/citations/citing.py; its prompts defaults/prompts/find_claims.yaml and
judge_papers.yaml."""

from __future__ import annotations

from .base import PromptAction


def clean_result(text: str, original: str) -> str:
    return text.strip()


ACTION = PromptAction(
    "find_citations", "Find citations", clean_result, result="margin-comment", needs_sources=True
)
