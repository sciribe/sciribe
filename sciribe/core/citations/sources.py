"""Reference source plugins (PLAN.md §3, Phase 4 step 5c): libraries the Add reference
box searches before the online services, each turned on in Settings → Plugins. Zotero
is the first; another is one more entry in SOURCES."""

from __future__ import annotations

import re

from sciribe.core.text import tx

from .lookup import Found
from .source_types import ReferenceSource, SourceState
from .zotero import Zotero

__all__ = ["SOURCES", "ReferenceSource", "SourceState", "combined"]


SOURCES: dict[str, ReferenceSource] = {s.key: s for s in (Zotero(),)}


def _same(a: dict, b: dict) -> bool:
    doi = str(a.get("DOI", "")).lower()
    if doi and doi == str(b.get("DOI", "")).lower():
        return True

    def title(item: dict) -> str:
        return re.sub(r"\W+", " ", str(item.get("title", "")).lower()).strip()

    return bool(title(a)) and title(a) == title(b)


def combined(mine: Found, online: Found, library: str = "") -> Found:
    """A library's matches first (marked as from `library`), then the others not
    already among them."""
    if not mine.items:
        return online
    rest = [i for i in online.items if not any(_same(i, m) for m in mine.items)]
    problem = (
        "" if online.problem in ("", tx("sources.nothing_was_found_for_it")) else online.problem
    )
    return Found(
        mine.items + rest,
        problem,
        searched=mine.searched or online.searched,
        library=library,
        in_library=len(mine.items),
    )
