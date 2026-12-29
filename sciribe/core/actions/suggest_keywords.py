"""Suggest keywords: keywords for the paper, written from its text (PLAN.md §2.4, the
opening fields' actions). Each becomes a keyword chip marked as a tracked insertion,
accepted or rejected on its own; ↻ in the field's tag replaces the undecided ones. The
prompt is defaults/prompts/suggest_keywords.yaml."""

from __future__ import annotations

import re

from sciribe.core.text import tx

from .base import PromptAction
from .elaborate import clean_result as strip_chatter

_ITEM = re.compile(r"^\s*(?:[-*+•]|\d+[.)])\s*")
_LABEL = re.compile(r"^(?:keywords|index terms|key words)\s*[:—–-]\s*", re.IGNORECASE)
_QUOTES = "\"'“”„«»「」『』`*_"
FEWEST, MOST = 4, 6  # how many to ask for, when the template's limit leaves room
DEFAULT_LIMIT = 7  # the most keywords when neither the template nor the paper says


def limit_text(most: int | None) -> str:
    """The template's keyword limit, as the template dialog shows it."""
    return (
        tx("actions.up_to", most=most)
        if most
        else tx("actions.none_stated_up_to_used", default_limit=DEFAULT_LIMIT)
    )


def terms(text: str) -> list[str]:
    """The keywords in a reply: one per line or separated by commas or semicolons,
    without bullets, numbers, quotes, labels or a final full stop; each once."""
    found: list[str] = []
    seen: set[str] = set()
    for line in strip_chatter(text, "").splitlines():
        line = _LABEL.sub("", _ITEM.sub("", line)).strip()
        if not line or line.endswith(":"):
            continue  # an empty line, or one introducing the list
        for part in re.split(r"[,;，；、]", line):
            term = part.strip().strip(_QUOTES).strip().rstrip(".").strip()
            if term and len(term) <= 60 and term.lower() not in seen:
                seen.add(term.lower())
                found.append(term)
    return found


def clean_result(text: str, _current: str = "") -> str:
    """The keywords, one per line."""
    return "\n".join(terms(text))


def count_request(room: int | None) -> str:
    """How many keywords to suggest: 4 to 6, fewer when the template's limit leaves
    less room (`room`: None for no limit)."""
    if room is not None and room < MOST:
        return f"Suggest at most {room} keyword{'s' if room != 1 else ''}."
    return f"Suggest {FEWEST} to {MOST} keywords."


def again(previous: list[str]) -> str:
    """The keywords suggested before, which the author did not keep."""
    if not previous:
        return ""
    listed = ", ".join(previous[-20:])
    return f"Do not suggest these again, which were suggested before: {listed}"


ACTION = PromptAction(
    "suggest_keywords", "Suggest keywords", clean_result, result="field", again=again
)
