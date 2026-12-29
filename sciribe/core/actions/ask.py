"""Ask: a free-text request about the selection, or at the cursor without one (PLAN.md
§2.4). The model starts its reply with ANSWER or EDIT: an answer goes to the side panel,
an edit becomes a tracked change (at the cursor: inserted text). A request for papers is
FIND, one to rewrite with citations CITE: Sciribe hands them to Find citations and
Refine & cite (step 8c-2c increment 5), never papers from the model's memory. The prompt
is defaults/prompts/ask.yaml."""

from __future__ import annotations

import re
from typing import Literal

from .base import PromptAction
from .elaborate import clean_result as clean_edit

Kind = Literal["answer", "edit", "find", "cite"]
MARKERS = ("ANSWER", "EDIT", "FIND", "CITE")
_MARKER = re.compile(
    r"^\s*[\[*#]*\s*(ANSWER|EDIT|FIND|CITE)\b\s*[\]*]*\s*:?[ \t]*\n?", re.IGNORECASE
)


def parse_reply(text: str, *, final: bool = False) -> tuple[Kind | None, str]:
    """The kind of a reply and its text without the marker. While the reply is still
    arriving, (None, "") until the marker can be told; a reply without a marker is an
    answer, the safe choice: it doesn't touch the text."""
    match = _MARKER.match(text)
    if match:
        return match.group(1).lower(), text[match.end() :]  # type: ignore[return-value]
    head = text.lstrip(" \t\n[*#").upper()
    if not final and any(m.startswith(head) for m in MARKERS) and len(head) < 7:
        return None, ""
    return "answer", text


def clean_result(text: str, original: str) -> str:
    return text.strip()


ACTION = PromptAction("ask", "Ask", clean_result, result="ask")

__all__ = ["ACTION", "clean_edit", "parse_reply"]
