"""Suggest abstract: the abstract, written from the paper's text, into an empty abstract
field as a tracked insertion (PLAN.md §2.4, the opening fields' actions). The prompt is
defaults/prompts/suggest_abstract.yaml."""

from __future__ import annotations

import re

from sciribe.core.ai.plain import paragraphs
from sciribe.core.text import tx

from .base import PromptAction
from .elaborate import clean_result as strip_chatter

_LABEL = re.compile(r"^(?:abstract|summary)\s*[:—–-]\s*", re.IGNORECASE)
_HEADING = re.compile(r"^(?:abstract|summary)\s*[:.]?$", re.IGNORECASE)


def clean_result(text: str, _current: str = "") -> str:
    """One paragraph of plain text: no chatter, heading or "Abstract:" label."""
    parts = [p.strip() for p in paragraphs(strip_chatter(text, "")) if p.strip()]
    if parts and (_HEADING.match(parts[0]) or not _LABEL.sub("", parts[0]).strip()):
        parts = parts[1:]  # a heading line, "Abstract"
    joined = " ".join(parts)
    return _LABEL.sub("", joined).strip()


DEFAULT_WORDS = 250  # the most words when neither the template nor the paper says


def length_text(most: int | None) -> str:
    """The template's abstract length, as the template dialog shows it."""
    return (
        tx("actions.up_to_words", most=most)
        if most
        else tx("actions.none_stated_up_to_words", default_words=DEFAULT_WORDS)
    )


def length_request(most: int) -> str:
    """How long the abstract may be, for the model."""
    return f"Length: at most {most} words."


def again(previous: list[str]) -> str:
    """The last abstract suggested, which the author did not take."""
    if not previous:
        return ""
    return (
        "The author did not take this abstract; write a different one, with other wording "
        f"and emphasis:\n<<<\n{previous[-1]}\n>>>"
    )


ACTION = PromptAction(
    "suggest_abstract", "Suggest abstract", clean_result, result="field", again=again
)
