"""The AI reads a template (step 7i): the rules its text states (the page limit, the
abstract's words, the keywords, the authors, colour), the venue, the closest built-in
and the citation style asked for. Each answer the file didn't give exactly is filled
in and marked ✦ for the user to confirm."""

from __future__ import annotations

import json
import re
from typing import Any

from sciribe.core.latex.templates import TEMPLATES

from .extracted import Extracted

# The values the answer can fill in, and where they go.
LIMITS = ("abstract_words", "max_keywords")


def read_request(found: Extracted, styles: dict[str, str]) -> str:
    """The user message: the templates and styles to choose from, what was read, the text."""
    templates = "\n".join(f"- {k}: {t.choice_name}" for k, t in TEMPLATES.items())
    known = ", ".join(f"{k}={v!r}" for k, v in sorted(found.values.items())) or "nothing"
    style_list = "\n".join(f"- {k}: {name}" for k, name in styles.items())
    return (
        f"Sciribe's templates:\n{templates}\n\nCitation styles:\n{style_list}\n\n"
        f"Read from the file without AI ({found.kind}, {found.source}): {known}.\n"
        + (f"Class: {found.latex['class']}.\n" if found.latex else "")
        + f"\nThe file's text:\n<<<\n{found.text}\n>>>"
    )


def parse_answer(text: str) -> dict[str, Any]:
    """The JSON object in the model's answer ({} when there is none), its values checked."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group())
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[str, Any] = {}

    def whole(key: str, low: int, high: int) -> None:
        value = data.get(key)
        if isinstance(value, str) and value.strip().isdigit():
            value = int(value)
        if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high:
            out[key] = value

    whole("page_limit", 1, 200)
    whole("abstract_words", 20, 2000)
    whole("max_keywords", 1, 30)
    whole("max_authors", 1, 500)
    for key in ("venue", "closest", "citation_style"):
        value = data.get(key)
        if isinstance(value, str) and value.strip() and value.strip().lower() != "null":
            out[key] = " ".join(value.split())[:200]
    if data.get("colour") in ("allows", "forbids"):
        out["colour"] = data["colour"]
    return out


def apply_answer(found: Extracted, answer: dict[str, Any], styles: dict[str, str]) -> list[str]:
    """The answer filled into what the file gave (never over a value read exactly),
    each marked guessed; what was filled in, for the review."""
    filled: list[str] = []
    values = found.values

    def guess(key: str, value: Any, label: str) -> None:
        if key in values and key not in found.guessed:
            return  # read exactly from the file
        values[key] = value
        found.guessed.add(key)
        filled.append(label)

    if "page_limit" in answer:
        guess("page_limit", answer["page_limit"], f"page limit {answer['page_limit']}")
    if "max_authors" in answer:
        guess("max_authors", answer["max_authors"], f"at most {answer['max_authors']} authors")
    if "colour" in answer:
        guess(
            "colour_rule",
            answer["colour"],
            "colour " + ("allowed" if answer["colour"] == "allows" else "not allowed"),
        )
    for key in LIMITS:
        if key in answer:
            guess(key, answer[key], f"{key.replace('_', ' ')} {answer[key]}")
    if answer.get("venue") and not found.venue:
        found.venue = answer["venue"]
        filled.append(f"the venue {answer['venue']}")
    closest = answer.get("closest")
    if closest in TEMPLATES and not (
        found.latex and found.base and TEMPLATES[found.base].category != "General"
    ):
        if closest != found.base:
            found.base = closest
            filled.append(f"closest to {TEMPLATES[closest].choice_name}")
    style = answer.get("citation_style")
    if style in styles and not (found.latex and found.latex.get("bst")):
        found.csl_style = style
        filled.append(f"citation style {styles[style]}")
    return filled
