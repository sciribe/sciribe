"""Suggest title: one title for the paper, written from its text (PLAN.md §2.4, the
opening fields' actions). It replaces the title as a tracked change; ↻ in the field's
tag asks for another. The prompt is defaults/prompts/suggest_title.yaml."""

from __future__ import annotations

import re

from sciribe.core.ai.plain import paragraphs

from .base import PromptAction
from .elaborate import clean_result as strip_chatter

_LABEL = re.compile(r"^(?:(?:suggested|new|proposed|paper)\s+)?title\s*[:—–-]\s*", re.IGNORECASE)
_QUOTES = "\"'“”„«»「」『』"


def clean_result(text: str, _current: str = "") -> str:
    """The title alone: its first line, without chatter, quotes, Markdown or a final
    full stop."""
    lines = [line for line in paragraphs(strip_chatter(text, "")) if line.strip()]
    title = lines[0].strip() if lines else ""
    title = _LABEL.sub("", title).strip()
    while len(title) >= 2 and title[0] in _QUOTES and title[-1] in _QUOTES:
        title = title[1:-1].strip()
    if title.endswith(".") and not title.endswith(".."):
        title = title[:-1].rstrip()
    return title


def again(previous: list[str]) -> str:
    """The titles suggested before, which the author did not take."""
    if not previous:
        return ""
    listed = "\n".join(f"- {t}" for t in previous[-5:])
    return f"The author did not take these titles; suggest a different one:\n{listed}"


ACTION = PromptAction("suggest_title", "Suggest title", clean_result, result="field", again=again)
