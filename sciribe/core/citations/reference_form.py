"""Editing a reference (PLAN.md §3, step 3b): a form only, no BibTeX text box. The form's
values are plain strings; what the form doesn't show (editors, publisher, abstract…)
is kept. Once edited, the entry's BibTeX is written from the reference again, so the
text kept as pasted (`custom.bibtex`) goes.
"""

from __future__ import annotations

import re

from sciribe.core.text import tx

# The types offered, as CSL names them; a reference of another type keeps it, shown
# by its CSL name.
TYPES = {
    "article-journal": tx("sources.journal_article"),
    "paper-conference": tx("sources.conference_paper"),
    "book": tx("sources.book"),
    "chapter": tx("sources.book_chapter"),
    "thesis": tx("sources.thesis"),
    "report": tx("sources.report"),
    "webpage": tx("sources.web_page"),
    "document": tx("sources.other"),
}

# What the container is called for each type.
CONTAINER = {
    "article-journal": tx("sources.journal"),
    "paper-conference": tx("sources.proceedings"),
    "chapter": tx("sources.book"),
}

KEY = re.compile(r"^[A-Za-z0-9_:.\-+/]+$")

FIELDS = (
    "type",
    "authors",
    "title",
    "container",
    "year",
    "volume",
    "issue",
    "pages",
    "doi",
    "url",
    "key",
)
_TEXT = {"title": "title", "container": "container-title", "volume": "volume", "issue": "issue",
         "pages": "page", "doi": "DOI", "url": "URL"}  # fmt: skip


def container_label(kind: str) -> str:
    return CONTAINER.get(kind, "Published in")


def type_options(kind: str) -> dict[str, str]:
    """The types to choose from: the offered ones, and the reference's own if not."""
    options = dict(TYPES)
    if kind and kind not in options:
        options[kind] = kind.replace("-", " ").capitalize()
    return options


def _person_line(person: dict) -> str:
    if "literal" in person:
        return person["literal"]
    family = " ".join(p for p in (person.get("non-dropping-particle"), person.get("family")) if p)
    given = " ".join(p for p in (person.get("given"), person.get("dropping-particle")) if p)
    line = f"{family}, {given}" if given else family
    return f"{line}, {person['suffix']}" if person.get("suffix") else line


def form_values(item: dict) -> dict[str, str]:
    """The form's values for a reference."""
    parts = (item.get("issued") or {}).get("date-parts") or [[]]
    values = {name: str(item.get(variable) or "") for name, variable in _TEXT.items()}
    values.update(
        type=item.get("type") or "document",
        authors="\n".join(_person_line(p) for p in item.get("author") or []),
        year=str(parts[0][0]) if parts and parts[0] else "",
        key=item.get("id", ""),
    )
    return values


def _person(line: str, before: dict[str, dict]) -> dict:
    """One author line: "Family, Given" (or "Family, Given, Jr."); a line without a
    comma is a name as written ("World Health Organization") when it was one,
    otherwise "Given Family"."""
    line = re.sub(r"\s+", " ", line).strip()
    if line in before:
        return before[line]  # unchanged: as it was, particles and all
    if "," in line:
        family, given, *rest = [p.strip() for p in line.split(",")]
        person = {"family": family}
        if given:
            person["given"] = given
        if rest and rest[0]:
            person["suffix"] = rest[0]
        return person
    words = line.split(" ")
    if len(words) == 1:
        return {"family": line}
    return {"family": words[-1], "given": " ".join(words[:-1])}


def problems(values: dict[str, str], key_taken: bool) -> dict[str, str]:
    """What must be fixed before saving, by field, worded for the user."""
    out: dict[str, str] = {}
    key = values.get("key", "").strip()
    if not key:
        out["key"] = tx("sources.a_key_is_needed")
    elif not KEY.match(key):
        out["key"] = tx("sources.letters_digits_and_only")
    elif key_taken:
        out["key"] = tx("sources.another_reference_has_this_key")
    year = values.get("year", "").strip()
    if year and not re.fullmatch(r"\d{4}", year):
        out["year"] = tx("sources.a_year_like_2021")
    return out


def edited(item: dict, values: dict[str, str]) -> dict:
    """The reference with the form's values; empty ones removed."""
    out = {k: v for k, v in item.items() if k != "custom"}
    custom = {k: v for k, v in (item.get("custom") or {}).items() if k != "bibtex"}
    if custom:
        out["custom"] = custom
    out["id"] = values["key"].strip()
    out["type"] = values.get("type") or item.get("type") or "document"
    for name, variable in _TEXT.items():
        value = re.sub(r"\s+", " ", values.get(name, "")).strip()
        if name == "pages":
            value = value.replace("–", "-").replace("--", "-")
        if name == "doi":
            value = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", value, flags=re.I)
        if value:
            out[variable] = value
        else:
            out.pop(variable, None)
    before = {_person_line(p): p for p in item.get("author") or []}
    people = [
        _person(line, before) for line in values.get("authors", "").splitlines() if line.strip()
    ]
    if people:
        out["author"] = people
    else:
        out.pop("author", None)
    year = values.get("year", "").strip()
    parts = (item.get("issued") or {}).get("date-parts") or [[]]
    if year:
        old = parts[0] if parts and parts[0] else []
        kept = old[1:] if old and str(old[0]) == year else []  # the month, if the year stays
        out["issued"] = {"date-parts": [[int(year), *kept]]}
    else:
        out.pop("issued", None)
    return out
