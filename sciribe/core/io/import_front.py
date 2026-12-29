"""The opening part of an imported paper read by the AI (PLAN.md §7, Phase 11 step
11e), when the reader wasn't sure of it: the title, the authors with their
affiliations and emails, the abstract and the keywords.

The reader puts its own best reading in the paper and keeps the opening part's lines;
the AI's answer replaces that reading only where each value is in those lines (an
author's name, an email, the abstract's words), so it can't invent anything. A line it
didn't place stays in the paper, with a check."""

from __future__ import annotations

import re
import unicodedata

from sciribe.core.document.model import Affiliation, Author, Block, Span
from sciribe.core.latex.templates import built_fields, template_for
from sciribe.core.text import tx

from .import_base import Check, Imported

MOST_FRONT = 6000
_ORGANISATION = re.compile(
    r"univ|institut|college|lab|school|centre|center|company|inc\b|ltd|gmbh|corporation|research",
    re.I,
)  # characters of the opening part sent


def _norm(text: str) -> str:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9@.]+", folded))


def front_request(imported: Imported) -> str:
    lines = imported.front_lines
    if not lines:
        return ""
    text = "\n".join(lines)[:MOST_FRONT]
    what = (
        "These are the author lines of a paper's LaTeX source."
        if imported.kind == "latex"
        else "These are the first lines of a paper, before its main text, one per line."
    )
    return f"{what}\n<<<\n{text}\n>>>"


def _in(value: str, source: str) -> bool:
    value = _norm(value)
    return bool(value) and value in source


def apply_front(imported: Imported, answer: dict) -> None:
    """The AI's reading put in the paper where the lines bear it out."""
    doc = imported.document
    source = _norm(" ".join(imported.front_lines))
    template = template_for(doc)
    fields = {f.key: f for f in built_fields(template)}
    made: dict[str, Block] = {}
    used: list[str] = []

    title = answer.get("title")
    if isinstance(title, str) and _in(title, source) and imported.kind != "latex":
        made["title"] = Block("title", [Span(" ".join(title.split()))])
        used.append(title)

    places: list[Affiliation] = []
    for place in answer.get("affiliations") or []:
        if not isinstance(place, str) or not _in(place, source):
            places.append(Affiliation())  # kept so the numbers stay right; dropped later
            continue
        parts = [p.strip() for p in place.split(",") if p.strip()]
        organisation = next(
            (p for p in parts if _ORGANISATION.search(p)), parts[0] if parts else ""
        )
        rest = [p for p in parts if p != organisation]
        department = rest[0] if rest and parts.index(rest[0]) < parts.index(organisation) else ""
        after = [p for p in rest if p != department]
        places.append(
            Affiliation(
                department=department,
                organisation=organisation,
                city=after[0] if len(after) > 1 else "",
                country=after[-1] if after else "",
            )
        )
        used.append(place)
    authors: list[Author] = []
    for person in answer.get("authors") or []:
        if not isinstance(person, dict):
            continue
        name = str(person.get("name") or "").strip()
        if not name or not _in(name, source):
            continue
        author = Author(name=" ".join(name.split()))
        email = str(person.get("email") or "").strip()
        if email and _in(email, source):
            author.email = email
            used.append(email)
        numbers = [n for n in person.get("affiliations") or [] if isinstance(n, int)]
        ids = [places[n - 1].id for n in numbers if 0 < n <= len(places) and places[n - 1].lines()]
        if ids:
            author.affiliations = ids
        authors.append(author)
        used.append(name)
    if authors:
        block = Block("authors", authors=authors)
        block.affiliations = [p for p in places if p.lines()]
        made["authors"] = block

    if imported.kind != "latex":
        abstract = answer.get("abstract")
        if isinstance(abstract, str) and len(abstract) > 40 and _in(abstract[:200], source):
            label = fields["abstract"].label_text if "abstract" in fields else ""
            spans = ([Span(label, label=True)] if label else []) + [Span(abstract.strip())]
            made["abstract"] = Block("abstract", paragraphs=[spans])
            used.append(abstract)
        keywords = [
            k.strip() for k in answer.get("keywords") or [] if isinstance(k, str) and _in(k, source)
        ]
        if keywords:
            label = fields["keywords"].label_text if "keywords" in fields else ""
            block = Block("keywords", [Span(label, label=True)] if label else [])
            block.keywords = keywords
            made["keywords"] = block
            used += keywords

    if not made:
        return
    if "authors" in made:
        imported.checks = [c for c in imported.checks if not c.text.startswith("The authors are")]
    _place(imported, made, used)


def _place(imported: Imported, made: dict[str, Block], used: list[str]) -> None:
    """The AI's fields in place of the reader's: the reader's front blocks of the same
    kinds removed, the lines no field took kept as paragraphs with a check."""
    doc = imported.document
    front = set(imported.front_ids)
    kinds = set(made)
    kept_front = [b for b in doc.blocks if b.id in front and b.type not in kinds]
    others = [b for b in doc.blocks if b.id not in front]
    taken = " ".join(_norm(u) for u in used)
    leftovers: list[Block] = []
    if imported.kind != "latex":
        for block in kept_front:
            text = " ".join("".join(s.text for s in spans) for spans in block.span_lists())
            if block.type == "paragraph" and _norm(text) and _norm(text) in taken:
                continue  # the AI placed it
            leftovers.append(block)
    else:
        leftovers = kept_front
    order = ["title", "authors", "abstract", "keywords"]
    fields = [made[k] for k in order if k in made]
    existing = {b.type for b in leftovers}
    fields += [b for b in leftovers if b.type in order and b.type not in made]
    fields.sort(key=lambda b: order.index(b.type))
    rest = [b for b in leftovers if b.type not in order]
    doc.blocks = fields + rest + others
    for block in rest:
        if block.type == "paragraph":
            imported.checks.append(Check(block.id, tx("import.part_of_the_paper_s")))
    anchor = made.get("title") or next((b for b in doc.blocks if b.type == "title"), None)
    if anchor is not None and "authors" in made:
        imported.checks.append(Check(anchor.id, tx("import.the_authors_were_read_by")))
    imported.found["read by the AI"] += len(made)
    del existing
