"""The AI action interface (PLAN.md §2.4, §11.2): how the answer is cleaned, where the
result goes and what the action needs. Its prompt is a file (core/ai/prompts.py) and the
context sent is the same for every action (core/ai/context.py)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

# "ask": the model says which it is, an answer (side panel) or an edit (tracked change).
# "field": an opening field's suggestion, a tracked change in that field.
# "cited-change": a tracked change citing papers found for it (Refine & cite).
Destination = Literal[
    "tracked-change", "side-panel", "margin-comment", "ask", "field", "cited-change"
]


@dataclass(frozen=True)
class PromptAction:
    key: str  # also its prompt file's name: defaults/prompts/<key>.yaml
    name: str
    clean_result: Callable[[str, str], str]  # (answer, selection) -> the result
    result: Destination = "tracked-change"
    # Searches the citation sources (OpenAlex, Crossref…), so it needs the internet
    # even with a model on this computer (PLAN.md §2.8).
    needs_sources: bool = False
    # An opening field's action asked again (↻): the request telling the model the
    # suggestions the author did not take, so the next one differs.
    again: Callable[[list[str]], str] | None = None
