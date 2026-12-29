"""Books by ISBN (PLAN.md §3, step 7c): Crossref first, which holds many academic
books whole, with a DOI and their editors (Springer, Cambridge…); then Open Library
(when switched on), which holds most others. Only the ISBN is sent, with Sciribe's own
User-Agent."""

from __future__ import annotations

import re

import httpx

from sciribe.core.citations.lookup import OFFLINE, USER_AGENT, Found, to_csl
from sciribe.core.text import tx

TIMEOUT = 10.0
_BOOKS = "type:book,type:edited-book,type:monograph,type:reference-book"
_CANDIDATE = re.compile(r"(?<![\w/.-])(?:97[89][\s-]?)?(?:\d[\s-]?){9}[\dXx](?![\w/-])")


def isbn13(text: str) -> str:
    """The ISBN-13 of an ISBN-10 or -13 written any way ("" when it isn't one: the
    check digit must agree)."""
    digits = re.sub(r"[\s-]", "", text).upper()
    if re.fullmatch(r"\d{9}[\dX]", digits):
        total = sum((10 - i) * (10 if c == "X" else int(c)) for i, c in enumerate(digits))
        if total % 11:
            return ""
        digits = "978" + digits[:9]
        check = (10 - sum((3 if i % 2 else 1) * int(c) for i, c in enumerate(digits)) % 10) % 10
        return digits + str(check)
    if re.fullmatch(r"97[89]\d{10}", digits):
        total = sum((3 if i % 2 else 1) * int(c) for i, c in enumerate(digits))
        return digits if total % 10 == 0 else ""
    return ""


def find_isbns(text: str) -> list[str]:
    """The ISBNs in the text (as ISBN-13, each once): with or without *ISBN*, hyphens
    or spaces; a number is one only when its check digit agrees."""
    found: list[str] = []
    for match in _CANDIDATE.finditer(text):
        number = isbn13(match.group())
        if number and number not in found:
            found.append(number)
    return found


def looks_like_isbn(text: str) -> bool:
    """Meant as an ISBN (*ISBN* written, or only a 10- or 13-digit number), whether or
    not its check digit agrees."""
    if re.search(r"\bisbn\b", text, re.IGNORECASE):
        return True
    return bool(re.fullmatch(r"\s*(97[89][\s-]?)?(\d[\s-]?){9}[\dXx]\s*", text))


def _client(transport: httpx.AsyncBaseTransport | None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT,
        follow_redirects=True,
        transport=transport,
    )


def _person(name: str) -> dict:
    parts = name.split()
    if len(parts) < 2:
        return {"literal": name} if name else {}
    return {"family": parts[-1], "given": " ".join(parts[:-1])}


def from_open_library(isbn: str, book: dict) -> dict:
    """An Open Library book as the paper keeps a reference."""
    title = str(book.get("title") or "").strip()
    subtitle = str(book.get("subtitle") or "").strip()
    if subtitle and subtitle.lower() not in title.lower():
        title = f"{title}: {subtitle}"
    item: dict = {"id": "", "type": "book", "title": title}
    people = [_person(str(a.get("name") or "").strip()) for a in book.get("authors") or []]
    if people := [p for p in people if p]:
        item["author"] = people
    publishers = [str(p.get("name") or "") for p in book.get("publishers") or []]
    if publishers and publishers[0]:
        item["publisher"] = publishers[0]
    places = [str(p.get("name") or "") for p in book.get("publish_places") or []]
    if places and places[0]:
        item["publisher-place"] = places[0]
    year = re.search(r"\b(1[5-9]|20)\d\d\b", str(book.get("publish_date") or ""))
    if year:
        item["issued"] = {"date-parts": [[int(year.group())]]}
    if book.get("number_of_pages"):
        item["number-of-pages"] = str(book["number_of_pages"])
    item["ISBN"] = isbn
    return item


async def crossref_book(client: httpx.AsyncClient, isbn: str) -> dict | None:
    """The whole book in Crossref (not its chapters), when it is there; None when not."""
    response = await client.get(
        "https://api.crossref.org/works",
        params={"filter": f"isbn:{isbn},{_BOOKS}", "rows": 1},
    )
    if response.status_code != 200:
        return None
    works = (response.json().get("message") or {}).get("items") or []
    if not works:
        return None
    item = to_csl(works[0])
    item["ISBN"] = isbn
    return item


async def open_library_book(client: httpx.AsyncClient, isbn: str) -> dict | None:
    response = await client.get(
        "https://openlibrary.org/api/books",
        params={"bibkeys": f"ISBN:{isbn}", "format": "json", "jscmd": "data"},
    )
    if response.status_code != 200:
        return None
    book = response.json().get(f"ISBN:{isbn}")
    return from_open_library(isbn, book) if isinstance(book, dict) and book.get("title") else None


async def by_isbn(
    isbns: list[str],
    open_library: bool = True,
    transport: httpx.AsyncBaseTransport | None = None,
) -> Found:
    """Each ISBN's book: Crossref's, else Open Library's (when switched on)."""
    found = Found()
    missing: list[str] = []
    async with _client(transport) as client:
        for isbn in isbns:
            try:
                item = await crossref_book(client, isbn)
                if item is None and open_library:
                    item = await open_library_book(client, isbn)
            except httpx.HTTPError:
                return Found(found.items, OFFLINE)
            except ValueError:
                item = None
            if item is None:
                missing.append(isbn)
            else:
                found.items.append(item)
    if missing:
        isbns = ", ".join(missing)
        if open_library:
            found.problem = tx("sources.not_found_in_crossref_or", isbns=isbns)
        else:
            found.problem = tx("sources.not_found_in_crossref_for", isbns=isbns)
    return found
