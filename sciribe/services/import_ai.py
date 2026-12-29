"""The AI's part of an import (PLAN.md §7, Phase 11): only what the readers couldn't
decide. Each answer is checked against the file's own words; what the AI changed in
the text is a tracked change by *AI*, what it isn't sure of a comment by *Import*."""

from __future__ import annotations

import json
import re
from typing import TYPE_CHECKING

from sciribe.core.io.import_base import Imported, PlainReference

if TYPE_CHECKING:
    from sciribe.services.importer import ImportOptions

from .import_refs import AI_BATCH, parse_items


async def _ask(options: ImportOptions, key: str, user: str) -> str:
    assert options.ai is not None
    if options.ai_error or options.skip_ai():
        return ""
    try:
        return await options.ai(key, user)
    except Exception as exc:  # noqa: BLE001 - the import goes on without it, said in the report
        options.ai_error = str(exc).strip() or type(exc).__name__
        return ""


async def ai_references(entries: list[PlainReference], options: ImportOptions) -> list[dict | None]:
    """Each entry read into a reference's fields by the AI (None where it couldn't)."""
    out: list[dict | None] = []
    for start in range(0, len(entries), AI_BATCH):
        if options.skip_ai():
            out += [None] * (len(entries) - len(out))
            break
        part = entries[start : start + AI_BATCH]
        user = "\n".join(f"{n + 1}. {e.text}" for n, e in enumerate(part))
        answer = await _ask(options, "import_references", user)
        out += parse_items(answer, len(part))
    return out


async def ai_citations(imported: Imported, unmatched: list, options: ImportOptions) -> None:
    from sciribe.core.io.import_cites import apply_ai_citations, citation_request

    request = citation_request(imported, unmatched)
    if not request:
        return
    answer = await _ask(options, "import_citations", request)
    apply_ai_citations(imported, unmatched, _json(answer, list) or [])


async def ai_front(imported: Imported, options: ImportOptions) -> None:
    from sciribe.core.io.import_front import apply_front, front_request

    request = front_request(imported)
    if not request:
        return
    answer = await _ask(options, "import_front", request)
    apply_front(imported, _json(answer, dict) or {})


def _json(answer: str, kind: type):
    pattern = r"\{.*\}" if kind is dict else r"\[.*\]"
    m = re.search(pattern, answer or "", re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group())
    except ValueError:
        return None
    return data if isinstance(data, kind) else None
