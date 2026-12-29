"""Elaborate: expand the selected text (PLAN.md §2.4). The result becomes a tracked change;
the prompt is defaults/prompts/elaborate.yaml."""

from __future__ import annotations

import re

from .base import PromptAction

_PREAMBLE = re.compile(
    r"^(here(?:'s| is)[^\n:]*:|sure[^\n:]*:"
    r"|(?:expanded|refined|revised|improved) (?:passage|text|version):)\s*",
    re.IGNORECASE,
)


def clean_result(text: str, original: str) -> str:
    """Remove chatter some models add, and keep the original's outer whitespace."""
    text = text.strip()
    text = _PREAMBLE.sub("", text).strip()
    text = text.removeprefix("<<<").removesuffix(">>>").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'“”":
        text = text[1:-1].strip()
    lead = original[: len(original) - len(original.lstrip())]
    trail = original[len(original.rstrip()) :]
    return lead + text + trail


ACTION = PromptAction("elaborate", "Elaborate", clean_result)
