"""After the reader (PLAN.md §7, Phase 11 steps 11c, 11e): the reference list's
entries read as text made references, the citations in the text linked to them, and,
with a model, the opening part read when the reader wasn't sure.

An entry is looked up first, without AI: its DOI at doi.org, else the entry as written
in Crossref, kept only when the match's title and year are in the entry. What isn't
found is read by the AI (each field from the entry's words); what is left is kept as
the entry's text, with a check."""

from __future__ import annotations

import asyncio
import json
import re
import unicodedata
from typing import TYPE_CHECKING

from sciribe.core.citations.lookup import by_doi, by_search, find_dois
from sciribe.core.citations.references import make_key
from sciribe.core.io.import_base import Check, Imported, PlainReference
from sciribe.core.text import tx

if TYPE_CHECKING:
    from sciribe.services.importer import ImportOptions, Say

LOOKUPS_AT_ONCE = 2  # Crossref allows 3 at once (its polite pool)
AI_BATCH = 15  # entries the AI reads in one request


async def finish(imported: Imported, options: ImportOptions, say: Say) -> None:
    if imported.plain_references:
        await resolve_references(imported, options, say)
    if imported.kind in ("word", "pdf"):
        from sciribe.core.io.import_cites import link_citations

        unmatched = link_citations(imported)
        if unmatched and options.ai and not options.skip_ai() and not options.ai_error:
            from sciribe.services.import_ai import ai_citations

            say(tx("import.the_ai_is_reading_the"))
            await ai_citations(imported, unmatched, options)
        elif unmatched:
            from sciribe.core.io.import_cites import unmatched_checks

            unmatched_checks(imported, unmatched)
    read = False
    if not imported.front_sure and options.ai and not options.skip_ai() and not options.ai_error:
        from sciribe.services.import_ai import ai_front

        say(tx("import.the_ai_is_reading_the_2"))
        await ai_front(imported, options)
        read = not options.ai_error
    if not read and not imported.front_sure and imported.kind != "latex" and imported.front_ids:
        imported.checks.append(
            Check(
                imported.front_ids[0],
                tx("import.the_title_the_authors_and"),
            )
        )
    if options.ai_error:
        imported.notes.append(
            tx("import.the_ai_stopped_what_it", rstrip=options.ai_error.rstrip("."))
        )


# ------------------------------------------------------------------ references
def _ascii_words(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.findall(r"[a-z0-9]+", folded)


def _year(item: dict) -> str:
    parts = (item.get("issued") or {}).get("date-parts") or [[]]
    return str(parts[0][0]) if parts and parts[0] else ""


def _guessed(text: str) -> dict:
    """An entry kept as written: its first author's family name and its year guessed
    from the text, for its key only (smith2020)."""
    text = re.sub(r"^\s*(\[[^\]]*\]|\(?\d+[.)])\s*", "", text)
    family = next(
        (w.rstrip(".") for w in re.findall(r"[A-Za-zÀ-ÿ'’\-]+\.?", text[:80])
         if len(w.rstrip(".")) > 2 and w[0].isupper()),
        "",
    )  # fmt: skip
    years = re.findall(r"\b(1[89]\d\d|20\d\d)[a-z]?\b", text)
    item: dict = {"author": [{"family": family}] if family else []}
    if years:
        item["issued"] = {"date-parts": [[int(years[0])]]}
    return item


_TITLE_START = re.compile(r"[“\"]|``|\(?\b(?:1[89]\d\d|20\d\d)[a-z]?\b\)?")


def as_written(text: str) -> dict:
    """An entry no lookup or AI could read, kept as written: its authors (the text
    before the quoted title or the year) and its year read off it, so citations print
    as "(T. N. Kipf and M. Welling, 2017)", not the whole entry; its title the rest."""
    text = re.sub(r"^\s*(\[[^\]]*\]|\(?\d+[.)])\s*", "", text).strip()
    item: dict = {"type": "document", "title": text, "note": tx("import.imported_as_written")}
    years = re.findall(r"\b(1[89]\d\d|20\d\d)[a-z]?\b", text)
    if years:
        item["issued"] = {"date-parts": [[int(years[0])]]}
    m = _TITLE_START.search(text)
    if m:
        authors = text[: m.start()].strip(" ,;:(")
        rest = text[m.start() :].strip()
        if 3 <= len(authors) <= 120 and re.search(r"[A-Za-zÀ-ÿ]{2}", authors) and rest:
            item["author"] = [{"literal": authors}]
            # The title: the quoted part when there is one, else what follows the year.
            quoted = re.match(r"(?:[“\"]|``)(.+?)(?:[”\"]|'')", rest)
            if quoted:
                item["title"] = quoted.group(1).strip(" ,.")
                venue = re.sub(_TITLE_START, "", rest[quoted.end() :]).strip(" ,.")
                venue = re.sub(r"^in\s+", "", venue, flags=re.I).strip(" ,.")
                if venue:
                    item["container-title"] = venue
            else:
                item["title"] = re.sub(_TITLE_START, "", rest, count=1).strip(" ,.") or text
    return item


def matches(item: dict, text: str) -> bool:
    """Whether a reference found for an entry is that entry: most of its title's words
    and its year are in the entry's text."""
    words = [w for w in _ascii_words(item.get("title") or "") if len(w) > 2]
    if len(words) < 2:
        return False
    have = set(_ascii_words(text))
    share = sum(1 for w in words if w in have) / len(words)
    year = _year(item)
    return share >= 0.8 and (not year or year in text)


async def _look_up(entry: PlainReference) -> dict | None:
    dois = find_dois(entry.text)
    try:
        if dois:
            found = await by_doi(dois[:1])
            if found.items:
                return found.items[0]
        found = await by_search(entry.text)
        for pause in (1.5, 4.0):  # Crossref busy (429): asked again, twice
            if not (found.problem or "").startswith("Crossref could not search"):
                break
            await asyncio.sleep(pause)
            found = await by_search(entry.text)
    except Exception:  # noqa: BLE001 - offline or refused: the AI or the text then
        return None
    return next((i for i in found.items[:3] if matches(i, entry.text)), None)


async def resolve_references(imported: Imported, options: ImportOptions, say: Say) -> None:
    entries = imported.plain_references
    found: list[dict | None] = [None] * len(entries)
    done = 0
    gate = asyncio.Semaphore(LOOKUPS_AT_ONCE)

    async def one(n: int) -> None:
        nonlocal done
        async with gate:
            found[n] = await _look_up(entries[n])
        done += 1
        say(tx("import.looking_up_the_references_of", done=done, entries=len(entries)))

    await asyncio.gather(*(one(n) for n in range(len(entries))))
    left = [n for n, item in enumerate(found) if item is None]
    if left and options.ai and not options.skip_ai():
        from sciribe.services.import_ai import ai_references

        say(
            tx(
                "import.the_ai_is_reading_reference",
                left=len(left),
                n=len(left),
            )
        )
        read = await ai_references([entries[n] for n in left], options)
        for n, item in zip(left, read, strict=True):
            if item is not None:
                found[n] = item
                imported.found["references read by the AI"] += 1
    taken = {str(r.get("id")) for r in imported.document.references}
    unread = 0
    for entry, item in zip(entries, found, strict=True):
        if item is None:
            item = as_written(entry.text)
            unread += 1
        else:
            item = dict(item)
            imported.found["references looked up"] += 0 if "ai" in item else 1
            item.pop("ai", None)
        if entry.key and entry.key not in taken:
            key = entry.key
        elif item.get("note") == "imported as written":
            key = make_key(_guessed(entry.text), taken)
        else:
            key = make_key(item, taken)
        item["id"] = key
        taken.add(key)
        entry.key = key
        imported.document.references.append(item)
    if unread:
        imported.found["references kept as written"] = unread
        imported.notes.append(
            tx(
                "import.reference_couldn_t_be_looked",
                unread=unread,
                n=unread,
            )
        )


def parse_items(answer: str, count: int) -> list[dict | None]:
    """The AI's JSON list of references (CSL-JSON), one per entry, checked."""
    m = re.search(r"\[.*\]", answer, re.S)
    if not m:
        return [None] * count
    try:
        data = json.loads(m.group())
    except ValueError:
        return [None] * count
    out: list[dict | None] = []
    for n in range(count):
        item = data[n] if n < len(data) and isinstance(data[n], dict) else None
        if item is None or not str(item.get("title") or "").strip():
            out.append(None)
            continue
        clean: dict = {"type": str(item.get("type") or "article-journal"), "ai": True}
        for key in ("title", "container-title", "volume", "issue", "page", "publisher", "DOI",
                    "URL", "publisher-place", "edition", "collection-title"):  # fmt: skip
            value = item.get(key)
            if isinstance(value, (str, int)) and str(value).strip():
                clean[key] = str(value).strip()
        people = []
        for person in item.get("author") or []:
            if isinstance(person, dict) and (person.get("family") or person.get("literal")):
                people.append(
                    {k: str(v) for k, v in person.items() if k in ("family", "given", "literal")}
                )
        if people:
            clean["author"] = people
        year = item.get("year") or (item.get("issued") or {}).get("date-parts", [[None]])[0][0]
        if isinstance(year, (int, str)) and str(year).isdigit():
            clean["issued"] = {"date-parts": [[int(year)]]}
        out.append(clean)
    return out
