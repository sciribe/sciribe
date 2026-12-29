"""Verification (PLAN.md §3, step 7b): a reference is verified when its DOI, arXiv ID
or PubMed ID resolves at the official source and the title and first author match.
What a source said is kept on this computer for a week (`Verified`), not in the paper;
whether it matches is worked out from the reference as it is now, so an edit shows at
once without asking again.

Only the ID is sent, with Sciribe's own User-Agent (never the user's details)."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import quote
from xml.etree import ElementTree

import httpx

from sciribe.core.citations.books import crossref_book, isbn13, open_library_book
from sciribe.core.citations.lookup import USER_AGENT, to_csl
from sciribe.core.text import tx

TIMEOUT = 10.0
BOOKS = ("book", "chapter")  # a reference verified by its ISBN when it has no DOI
KEEP = timedelta(days=7)  # how long a source's answer is kept before asking again

_ATOM = "{http://www.w3.org/2005/Atom}"
_ARXIV_NS = "{http://arxiv.org/schemas/atom}"
_ARXIV = re.compile(
    r"(?:arxiv[:\s./]*|arxiv\.org/(?:abs|pdf)/)"
    r"(\d{4}\.\d{4,5}|[a-z][a-z.-]*/\d{7})(?:v\d+)?",
    re.IGNORECASE,
)
_EPRINT = re.compile(r"eprint\s*=\s*[{\"]\s*([^}\"\s]+)", re.IGNORECASE)
_MARKED = re.compile(r"^\s*(retracted|withdrawn|retraction)\s*(article)?\s*[:.-]\s*", re.I)
_WITHDRAWN = re.compile(
    r"^\s*(this\s+(paper|article|manuscript|submission)\s+(has\s+been|is|was)\s+)?withdrawn",
    re.IGNORECASE,
)


# The reference's ID -----------------------------------------------------------------


def ident(item: dict) -> str:
    """The ID a reference is verified by: doi:…, arxiv:… or pmid:… / pmc:… ("" none).
    An arXiv DOI (10.48550/arXiv.…) is asked of arXiv, which knows withdrawals."""
    doi = str(item.get("DOI") or "").strip().lower()
    doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", doi)
    if doi.startswith("10.48550/arxiv."):
        return "arxiv:" + doi.removeprefix("10.48550/arxiv.")
    if doi.startswith("10."):
        return "doi:" + doi
    bibtex = str((item.get("custom") or {}).get("bibtex") or "")
    text = " ".join(str(item.get(k) or "") for k in ("number", "URL", "container-title", "note"))
    found = _ARXIV.search(text)
    if not found and "arxiv" in bibtex.lower():
        found = _EPRINT.search(bibtex)
    if found:
        return "arxiv:" + found.group(1).lower()
    pmid = str(item.get("PMID") or "").strip()
    if pmid.isdigit():
        return "pmid:" + pmid
    pmcid = str(item.get("PMCID") or "").strip().upper().removeprefix("PMC")
    if pmcid.isdigit():
        return "pmc:" + pmcid
    isbn = isbn13(str(item.get("ISBN") or "").split(",")[0])
    if isbn and item.get("type") in BOOKS:
        return "isbn:" + isbn  # a book without a DOI (step 7c)
    return ""


def id_name(key: str) -> str:
    """The kind of ID, as the user knows it."""
    return {
        "doi": "DOI",
        "arxiv": "arXiv ID",
        "pmid": "PubMed ID",
        "pmc": "PubMed ID",
        "isbn": "ISBN",
    }.get(key.split(":", 1)[0], "ID")


# What the source says ---------------------------------------------------------------


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class Record:
    """What the official source says about an ID."""

    id: str
    source: str  # Crossref, doi.org, arXiv, PubMed
    found: bool
    checked: str = field(default_factory=_now)
    title: str = ""
    author: list[dict] = field(default_factory=list)  # CSL names
    retracted: int = 0  # the year it was retracted (Crossref, Retraction Watch); 0 not
    withdrawn: str = ""  # arXiv's notice when the paper was withdrawn
    published: str = ""  # a preprint's published version (its DOI), as arXiv notes it
    last_found: str = ""  # when the ID last resolved (for *No longer found*)


def _client(transport: httpx.AsyncBaseTransport | None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT,
        follow_redirects=True,
        transport=transport,
    )


def _retracted(work: dict) -> int:
    """The year a Crossref work was retracted or withdrawn by its publisher (0: not)."""
    for update in work.get("updated-by") or []:
        if isinstance(update, dict) and str(update.get("type", "")).lower() in (
            "retraction",
            "withdrawal",
        ):
            parts = (update.get("updated") or {}).get("date-parts") or [[0]]
            return int(parts[0][0] or 1) if parts and parts[0] else 1
    return 0


def _published(work: dict) -> str:
    """A preprint's published version, as Crossref links it (bioRxiv, SSRN…)."""
    for link in (work.get("relation") or {}).get("is-preprint-of") or []:
        if isinstance(link, dict) and link.get("id-type") == "doi" and link.get("id"):
            return str(link["id"]).lower()
    return ""


def _from_csl(key: str, source: str, work: dict, retracted: int = 0) -> Record:
    item = to_csl(work)
    return Record(
        key,
        source,
        True,
        title=str(item.get("title") or ""),
        author=list(item.get("author") or []),
        retracted=retracted,
    )


async def _doi(client: httpx.AsyncClient, key: str, doi: str) -> Record | None:
    """Crossref first (it knows retractions); a DOI it doesn't hold (DataCite's, say)
    from doi.org."""
    response = await client.get(f"https://api.crossref.org/works/{quote(doi, safe='/()')}")
    if response.status_code == 200:
        work = response.json().get("message") or {}
        record = _from_csl(key, "Crossref", work, _retracted(work))
        record.published = _published(work)
        return record
    if response.status_code != 404:
        return None  # busy: asked again later
    response = await client.get(
        f"https://doi.org/{doi}", headers={"Accept": "application/vnd.citationstyles.csl+json"}
    )
    if response.status_code == 200:
        try:
            return _from_csl(key, "doi.org", response.json())
        except ValueError:
            return Record(key, "doi.org", False)
    if response.status_code == 404:
        return Record(key, "doi.org", False)
    return None


def _person(name: str) -> dict:
    parts = name.split()
    if not parts:
        return {}
    return (
        {"family": parts[-1], "given": " ".join(parts[:-1])}
        if len(parts) > 1
        else {"literal": name}
    )


async def _arxiv(client: httpx.AsyncClient, key: str, number: str) -> Record | None:
    """arXiv's own record: the newest version, so a withdrawal shows."""
    response = await client.get(
        "https://export.arxiv.org/api/query", params={"id_list": number, "max_results": 1}
    )
    if response.status_code != 200:
        return None
    try:
        root = ElementTree.fromstring(response.content)
    except ElementTree.ParseError:
        return None
    entry = root.find(f"{_ATOM}entry")
    link = (entry.findtext(f"{_ATOM}id") if entry is not None else "") or ""
    if entry is None or "/abs/" not in link:
        return Record(key, "arXiv", False)  # arXiv answers an unknown ID with an "Error" entry
    title = re.sub(r"\s+", " ", entry.findtext(f"{_ATOM}title") or "").strip()
    people = [
        _person((a.findtext(f"{_ATOM}name") or "").strip()) for a in entry.findall(f"{_ATOM}author")
    ]
    comment = re.sub(r"\s+", " ", entry.findtext(f"{_ARXIV_NS}comment") or "").strip()
    summary = re.sub(r"\s+", " ", entry.findtext(f"{_ATOM}summary") or "").strip()
    withdrawn = ""
    if _WITHDRAWN.match(summary):
        withdrawn = summary[:300]
    elif _WITHDRAWN.match(comment):
        withdrawn = comment[:300]
    return Record(
        key,
        "arXiv",
        True,
        title=title,
        author=[p for p in people if p],
        withdrawn=withdrawn,
        published=(entry.findtext(f"{_ARXIV_NS}doi") or "").strip(),
    )


async def _pubmed(client: httpx.AsyncClient, key: str, kind: str, number: str) -> Record | None:
    response = await client.get(
        f"https://api.ncbi.nlm.nih.gov/lit/ctxp/v1/{kind}/",
        params={"format": "csl", "id": number},
    )
    if response.status_code >= 500 or response.status_code == 429:
        return None
    try:
        work = response.json() if response.status_code == 200 else None
    except ValueError:
        work = None
    if isinstance(work, list):
        work = work[0] if work else None
    if not isinstance(work, dict) or not work.get("title"):
        return Record(key, "PubMed", False)
    return _from_csl(key, "PubMed", work)


async def _isbn(client: httpx.AsyncClient, key: str, isbn: str, open_library: bool) -> Record:
    """A book at Crossref, else Open Library. Neither holds every book, so one found in
    neither is unknown (no mark), not a made-up ISBN."""
    item = await crossref_book(client, isbn)
    source = "Crossref"
    if item is None and open_library:
        item = await open_library_book(client, isbn)
        source = "Open Library"
    if item is None:
        return Record(key, "Open Library" if open_library else "Crossref", False)
    return Record(key, source, True, title=item.get("title", ""), author=item.get("author") or [])


async def fetch(
    key: str, transport: httpx.AsyncBaseTransport | None = None, *, open_library: bool = True
) -> Record | None:
    """What the source says about an ID; None when it couldn't be asked (offline, busy):
    nothing is marked then."""
    kind, _, value = key.partition(":")
    try:
        async with _client(transport) as client:
            if kind == "isbn":
                return await _isbn(client, key, value, open_library)
            if kind == "doi":
                return await _doi(client, key, value)
            if kind == "arxiv":
                return await _arxiv(client, key, value)
            if kind in ("pmid", "pmc"):
                return await _pubmed(client, key, "pubmed" if kind == "pmid" else "pmc", value)
    except (httpx.HTTPError, ValueError):
        return None
    return None


# Does it match? ---------------------------------------------------------------------


def _fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


def _title_words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", _fold(_MARKED.sub("", re.sub(r"<[^>]+>", "", text))))


def same_title(mine: str, theirs: str) -> bool:
    """The same title, give or take case, accents, punctuation, a *RETRACTED:* mark and
    a subtitle left out."""
    a, b = _title_words(mine), _title_words(theirs)
    if not a or not b:
        return True  # nothing to compare: no mismatch
    if a == b:
        return True
    short, long = sorted((a, b), key=len)
    if len(short) >= 4 and long[: len(short)] == short:
        return True  # one has a subtitle the other leaves out
    mains = [_title_words(t.split(":", 1)[0]) for t in (mine, theirs) if ":" in t]
    if any(m in (a, b) for m in mains):
        return True  # a short title, and the other has it with its subtitle
    return len(set(a) & set(b)) / max(len(set(a)), len(set(b))) >= 0.85


def _surname(person: dict) -> str:
    name = person.get("family") or person.get("literal") or ""
    return " ".join(re.findall(r"[a-z]+", _fold(str(name))))


def same_author(mine: list[dict], theirs: list[dict]) -> bool:
    """The same first author's surname (*van Dijk* and *Dijk* agree)."""
    if not mine or not theirs:
        return True  # nothing to compare: Add reference can fill it in
    a, b = _surname(mine[0]), _surname(theirs[0])
    if not a or not b:
        return True
    return a == b or a.endswith(" " + b) or b.endswith(" " + a)


def _name(person: dict) -> str:
    return str(
        person.get("literal")
        or " ".join(str(p) for p in (person.get("given"), person.get("family")) if p)
    )


def differences(item: dict, record: Record) -> list[tuple[str, str, str]]:
    """Where the reference and the source disagree: (what, the reference's, the source's)."""
    out = []
    if not same_title(str(item.get("title") or ""), record.title):
        out.append(
            (tx("sources.title"), str(item.get("title") or ""), _MARKED.sub("", record.title))
        )
    mine = list(item.get("author") or [])
    if not same_author(mine, record.author):
        out.append((tx("sources.first_author"), _name(mine[0]), _name(record.author[0])))
    return out


def fingerprint(item: dict) -> str:
    """What *Keep mine* is about: the reference's title and first author as they are."""
    first = (item.get("author") or [{}])[0]
    return json.dumps([str(item.get("title") or ""), _surname(first)], ensure_ascii=False)


@dataclass
class Mark:
    """What the References tab shows for a reference (step 7b-1)."""

    state: str  # verified, differs, kept, not-found, gone
    record: Record
    differs: list[tuple[str, str, str]] = field(default_factory=list)


def mark(item: dict, record: Record, kept: str = "") -> Mark | None:
    if not record.found and record.id.startswith("isbn:"):
        return None  # not every book is held anywhere: unknown, no mark
    if not record.found:
        return Mark("gone" if record.last_found else "not-found", record)
    differs = differences(item, record)
    if differs:
        return Mark("kept" if kept == fingerprint(item) else "differs", record, differs)
    return Mark("verified", record)


def turned_bad(before: Record | None, after: Record) -> str:
    """What a later check found wrong that the one before didn't ("" nothing new), for
    the notice (step 7b-2): retracted, withdrawn or gone."""
    if before is None or not before.found or after.id.startswith("isbn:"):
        return ""  # a book is never retracted; one dropped from a catalogue isn't news
    if not after.found:
        return "gone"
    if after.retracted and not before.retracted:
        return "retracted"
    if after.withdrawn and not before.withdrawn:
        return "withdrawn"
    return ""


def published_doi(item: dict, record: Record | None) -> str:
    """The DOI of a preprint's published version, when the source knows one and the
    reference isn't it already ("" none)."""
    if record is None or not record.found or not record.published:
        return ""
    doi = record.published.lower()
    return "" if ident(item) == "doi:" + doi else doi


def using_source(item: dict, record: Record) -> dict:
    """The reference with the source's title and authors (*Use Crossref's*); its BibTeX
    written from it again, as after an edit."""
    out = dict(item)
    if record.title:
        out["title"] = _MARKED.sub("", record.title)
    if record.author:
        out["author"] = [dict(p) for p in record.author]
    custom = {k: v for k, v in (item.get("custom") or {}).items() if k != "bibtex"}
    out.pop("custom", None)
    if custom:
        out["custom"] = custom
    return out


# Kept on this computer --------------------------------------------------------------


class Verified:
    """The sources' answers, by ID, in a file on this computer (a week each), and the
    references kept as they are despite a difference (*Keep mine*)."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.records: dict[str, Record] = {}
        self.kept: dict[str, str] = {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            for key, raw in (data.get("records") or {}).items():
                self.records[key] = Record(**raw)
            self.kept = {str(k): str(v) for k, v in (data.get("kept") or {}).items()}
        except (OSError, ValueError, TypeError):
            pass

    def get(self, key: str) -> Record | None:
        return self.records.get(key)

    def fresh(self, key: str, now: datetime | None = None) -> bool:
        record = self.records.get(key)
        if record is None:
            return False
        try:
            checked = datetime.fromisoformat(record.checked)
        except ValueError:
            return False
        return (now or datetime.now(UTC)) - checked < KEEP

    def put(self, record: Record) -> None:
        before = self.records.get(record.id)
        if record.found:
            record.last_found = record.checked
        elif before is not None:
            record.last_found = before.last_found
        self.records[record.id] = record
        self._save()

    def keep(self, key: str, item: dict) -> None:
        self.kept[key] = fingerprint(item)
        self._save()

    def _save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            data = {"records": {k: asdict(r) for k, r in self.records.items()}, "kept": self.kept}
            self.path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
