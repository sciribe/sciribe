"""Tidy up (PLAN.md §3, step 5b): what could be better in the paper's references.
Duplicates, incomplete references and names in capitals are found here; the fixes
are made by the References tab, each one step in the editor's Undo.
"""

from __future__ import annotations

import difflib
import re

from sciribe.core.citations.references import _ascii, _filled, _same_paper, _year

# Types whose references normally have a journal or proceedings, and a DOI.
_IN_CONTAINER = {"article-journal", "paper-conference", "chapter"}


def _first_family(item: dict) -> str:
    people = item.get("author") or item.get("editor") or []
    return _ascii(people[0].get("family") or people[0].get("literal", "")) if people else ""


def _near(a: dict, b: dict) -> bool:
    """A near-identical title (a typo, a subtitle cut) with the same year and first
    author."""
    ta, tb = _ascii(a.get("title", "")), _ascii(b.get("title", ""))
    if not ta or not tb or _year(a) != _year(b) or _first_family(a) != _first_family(b):
        return False
    return difflib.SequenceMatcher(None, ta, tb).ratio() >= 0.9


def duplicates(refs: list[dict]) -> list[tuple[str, str]]:
    """Pairs of keys that look like the same paper: the same DOI, the same title and
    year, or a near-identical title with the same year and first author."""
    out = []
    for i, a in enumerate(refs):
        for b in refs[i + 1 :]:
            if _same_paper(a, b) or _near(a, b):
                out.append((a["id"], b["id"]))
    return out


def merged(keep: dict, other: dict) -> dict:
    """`keep` with the fields only `other` has (its key stays)."""
    return _filled(keep, {k: v for k, v in other.items() if k != "id"})


def missing(item: dict) -> list[str]:
    """What an incomplete reference lacks, worded for the user."""
    out = []
    if not (item.get("author") or item.get("editor")):
        out.append("authors")
    if not item.get("title"):
        out.append("title")
    if not _year(item):
        out.append("year")
    if item.get("type") in _IN_CONTAINER:
        if not item.get("container-title"):
            out.append("journal" if item.get("type") == "article-journal" else "published in")
        if not item.get("DOI"):
            out.append("DOI")
    return out


def _written(text: str, given: bool) -> str:
    """A name part with words in capitals written normally: MÜLLER → Müller,
    O'BRIEN → O'Brien, SMITH-JONES → Smith-Jones. Initials stay: J. R., and in a given
    name also JR (two letters)."""
    short = 2 if given else 1

    def word(m: re.Match) -> str:
        w = m.group()
        return w.capitalize() if len(w) > short and w.isupper() else w

    return re.sub(r"[^\W\d_]+", word, text)


def _people(item: dict) -> dict:
    """Its authors and editors with names in capitals written normally."""
    return {
        role: [
            {
                k: _written(v, k == "given")
                if k in ("family", "given") and isinstance(v, str)
                else v
                for k, v in p.items()
            }
            for p in item[role]
        ]
        for role in ("author", "editor")
        if item.get(role)
    }


def in_capitals(item: dict) -> bool:
    """Whether a name is written in capitals (SMITH, JOHN): only when there is
    something to fix, so Fix it always changes it."""
    return any(item[role] != people for role, people in _people(item).items())


def names_fixed(item: dict) -> dict:
    """The reference with names in capitals written normally. Its BibTeX is written
    from it again."""
    out = {k: v for k, v in item.items() if k != "custom"}
    custom = {k: v for k, v in (item.get("custom") or {}).items() if k != "bibtex"}
    if custom:
        out["custom"] = custom
    out.update(_people(item))
    return out
