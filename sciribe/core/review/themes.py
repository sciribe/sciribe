"""Literature review's search themes (PLAN.md §12 step 9a-3): what the model is told to
propose them from, and its answer read into a list the author edits."""

from __future__ import annotations

import re

from sciribe.core.citations.citing import Unusable, _json
from sciribe.core.review.write import GAP_WORDS

MIN_THEMES = 1
MAX_THEMES = 8
FEWEST_PROPOSED = 3
THEME_WORDS = 100  # about this many words per theme paragraph, at least


def max_themes(words: int) -> int:
    """How many themes the section's word budget (the template's) has room for, at
    about THEME_WORDS each: 5 for 600 words, 8 (the most) for 1,200."""
    return max(FEWEST_PROPOSED, min(MAX_THEMES, (words - GAP_WORDS) // THEME_WORDS))


INTRO_CHARS = 6000  # enough of the introduction for its lines of work
SECTION_CHARS = 3000  # enough of the section's text to see what it covers


def themes_request(
    *,
    intro: str,
    keywords: list[str],
    focus: str,
    heading: str,
    section: str,
    mode: str,
    most: int = MAX_THEMES,
) -> str:
    """The user message: the paper as far as the themes need it, and how many themes."""
    parts = [
        f"The paper's introduction:\n<<<\n{intro.strip()[:INTRO_CHARS]}\n>>>",
        "Its keywords: " + ", ".join(keywords) if keywords else "",
        f"The literature review section is called “{heading.strip()}”." if heading.strip() else "",
    ]
    if mode != "write" and section.strip():
        parts.append(f"The section's text so far:\n<<<\n{section.strip()[:SECTION_CHARS]}\n>>>")
    if focus.strip():
        parts.append(f"The author's focus for this review: {focus.strip()}")
    fewest = min(FEWEST_PROPOSED, most)
    parts.append(f"Propose between {fewest} and {most} themes.")
    return "\n\n".join(p for p in parts if p)


def _clean(theme: str) -> str:
    theme = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", str(theme))
    return re.sub(r"\s+", " ", theme).strip().strip("\"'“”").rstrip(".").strip()


def parse_themes(answer: str, most: int = MAX_THEMES) -> list[str]:
    """The themes in the model's answer (JSON, or failing that one per line), each
    cleaned, without repeats, at most `most`. Unusable when there are none."""
    try:
        items = _json(answer, "themes").get("themes")
    except Unusable:
        items = None
    if not isinstance(items, list):
        items = answer.splitlines()
    out: list[str] = []
    for item in items:
        theme = _clean(item if isinstance(item, str) else (item or {}).get("theme", ""))
        if theme and len(theme) <= 120 and theme.lower() not in {t.lower() for t in out}:
            out.append(theme)
    if not out:
        raise Unusable("no themes")
    return out[:most]
