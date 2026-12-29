"""One search over the literature (PLAN.md §3 *Literature sources*, step 7a).

The online sources are asked at once: Crossref (always: Add reference depends on it),
and the extras the user keeps on: OpenAlex (keyless, within its free daily allowance),
arXiv, PubMed and Semantic Scholar (a backup, skipped quietly while its shared pool is
busy). The same paper found by several is one match, keeping the best details of each
and naming its sources; OpenAlex's details (abstract, citations, open access,
retraction) are added for the others' papers in one cheap request by DOI. Only words
are sent, with Sciribe's own User-Agent; never the user or the paper.

A match is a reference (CSL-JSON) carrying what was found about it under FOUND, which
`plain()` takes away before it is added to a paper.
"""

from __future__ import annotations

import asyncio
import math
import re
import unicodedata
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from xml.etree import ElementTree

import httpx

from sciribe.core.text import tx

from .books import by_isbn, find_isbns, looks_like_isbn
from .lookup import (
    OFFLINE,
    SEARCH_ROWS,
    USER_AGENT,
    Found,
    _clean,
    _first,
    _ranked,
    _words,
    by_doi,
    by_pubmed,
    find_dois,
    find_pubmed_ids,
    to_csl,
)

FOUND = "_found"  # what a search found about a match (sources, abstract, citations…)
SHOWN = 8  # matches offered to choose from
TIMEOUT = 5.0  # a source slower than this is gone on without
ARXIV_WAIT = 3.5  # arXiv asks for pauses between requests and is often slow: not waited for
# A search for papers on a topic (the citing actions, step 8c-2b) asks each source for
# more, as the best for a claim are picked from them by `cite_rank`, not the top few.
_TOPIC: ContextVar[bool] = ContextVar("topic", default=False)
TOPIC_SHOWN = 15  # papers on a topic returned, best first
SEARCHED = ("openalex", "arxiv", "pubmed", "semantic_scholar")  # asked by the search
EXTRAS = (*SEARCHED, "openlibrary")  # the sources that can be switched off (Settings)
NAMES = {
    "crossref": "Crossref",
    "openalex": "OpenAlex",
    "arxiv": "arXiv",
    "pubmed": "PubMed",
    "semantic_scholar": "Semantic Scholar",
    "openlibrary": "Open Library",
}
# The sources' details preferred in this order when they disagree (the publisher's
# record first).
PREFERRED = ("crossref", "pubmed", "openalex", "semantic_scholar", "arxiv")
ARXIV_PREFIX = "10.48550/arxiv."


def plain(item: dict) -> dict:
    """The reference without what the search found about it."""
    return {k: v for k, v in item.items() if k != FOUND}


@dataclass
class Hit:
    """A paper as one source found it."""

    source: str
    item: dict  # CSL-JSON
    abstract: str = ""
    cited: int | None = None
    open_url: str = ""
    retracted: bool = False
    preprint: bool = False
    # OpenAlex's impact signals (step 8): its citation percentile within its field and
    # year (0–1), the venue's OpenAlex ID, and the paper's keywords.
    percentile: float | None = None
    venue_id: str = ""
    keywords: list[str] = field(default_factory=list)


@dataclass
class Asked:
    """What one source answered: its hits, or why none."""

    hits: list[Hit] = field(default_factory=list)
    problem: str = ""  # said to the user ("" when quiet)
    offline: bool = False
    used_up: bool = False  # OpenAlex's searches for the day are used up


def _client(transport: httpx.AsyncBaseTransport | None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT,
        follow_redirects=True,
        transport=transport,
    )


# OpenAlex ------------------------------------------------------------------------

OPENALEX = "https://api.openalex.org/works"
_OA_FIELDS = (
    "id,doi,title,type,publication_date,authorships,biblio,primary_location,"
    "cited_by_count,is_retracted,open_access,abstract_inverted_index,ids,"
    "citation_normalized_percentile,keywords"
)
_OA_TYPES = {
    "article": "article-journal",
    "book-chapter": "chapter",
    "book": "book",
    "dissertation": "thesis",
    "preprint": "article",
    "report": "report",
    "dataset": "dataset",
    "review": "article-journal",
    "editorial": "article-journal",
    "letter": "article-journal",
}


def limit_reset_text(now: datetime | None = None) -> str:
    """When OpenAlex's daily allowance comes back: midnight UTC, in local time."""
    now = now or datetime.now(UTC)
    midnight = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.astimezone().strftime("%H:%M")


def openalex_limit_text() -> str:
    return tx("sources.openalex_s_searches_for_today", limit_reset_text=limit_reset_text())


def used_up_text() -> str:
    """Said when work that needs OpenAlex is refused (decided 2026-12-19)."""
    return tx(
        "sources.wait_until_then_or_add",
        openalex_limit_text=openalex_limit_text(),
        stop_setting=STOP_SETTING,
    )


# The user's free OpenAlex key (step 8c-2c, decided 2026-12-18): without it OpenAlex is
# not asked at all (keyless use is metered per network address, shared with everyone
# behind it). Set by the app from the keychain; sent only to OpenAlex.
_openalex = {"key": ""}
SEARCH_COST = 0.001  # dollars a word search costs (measured 2026-12-16)
OPENALEX_KEY_PAGE = "https://openalex.org/settings/api-key"
# The setting that refuses work needing OpenAlex once the day's searches are used up
# (decided 2026-12-19; on by default, turned on again when searches are back).
STOP_SETTING = tx("sources.stop_when_today_s_searches")


@dataclass
class Allowance:
    """The day's allowance as OpenAlex's last answer said it (its rate-limit headers)."""

    limit_usd: float | None = None
    remaining_usd: float | None = None
    refused: int = 0  # answers "used up" (429) so far: a run that saw one more is discarded

    def used_up(self) -> bool:
        """The last answer said no search is left (or refused one)."""
        return self.remaining_usd is not None and self.remaining_usd < SEARCH_COST

    def searches(self) -> tuple[int, int] | None:
        """(left today, a day) in word searches, once an answer has said."""
        if self.limit_usd is None or self.remaining_usd is None:
            return None
        return int(self.remaining_usd / SEARCH_COST + 1e-6), round(self.limit_usd / SEARCH_COST)


ALLOWANCE = Allowance()
# Told when OpenAlex answers with searches available (the setting goes back on).
_searches_back: list[Callable[[], None]] = []


def on_searches_back(listener: Callable[[], None]) -> None:
    _searches_back.append(listener)


def _note_used_up() -> None:
    ALLOWANCE.refused += 1
    ALLOWANCE.remaining_usd = 0.0


def set_openalex_key(key: str) -> None:
    """The key the app keeps in the keychain ("" without one); the allowance seen is
    forgotten, as it belonged to the key before."""
    key = (key or "").strip()
    if key != _openalex["key"]:
        ALLOWANCE.limit_usd = ALLOWANCE.remaining_usd = None
    _openalex["key"] = key


def openalex_key() -> str:
    return _openalex["key"]


def openalex_params(params: dict, key: str | None = None) -> dict:
    """A request's parameters with the key (when there is one)."""
    key = openalex_key() if key is None else key
    return dict(params, api_key=key) if key else params


def note_allowance(response: httpx.Response) -> None:
    """Remember what OpenAlex says is left of the day's allowance."""
    try:
        limit = response.headers.get("x-ratelimit-limit-usd")
        left = response.headers.get("x-ratelimit-remaining-usd")
        if limit is not None and left is not None:
            ALLOWANCE.limit_usd, ALLOWANCE.remaining_usd = float(limit), float(left)
    except ValueError:
        return
    if response.status_code == 429:
        _note_used_up()
    elif response.status_code == 200 and not ALLOWANCE.used_up():
        for listener in list(_searches_back):
            listener()


async def check_openalex_key(key: str, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """Whether OpenAlex accepts a key, with one free request (one paper by its ID):
    "ok" (it is then the key in use, with the allowance its answer gave), "refused",
    "offline" or "error"."""
    try:
        async with _client(transport) as client:
            response = await client.get(
                f"{OPENALEX}/W2741809807", params=openalex_params({"select": "id"}, key.strip())
            )
    except httpx.HTTPError as exc:
        return "offline" if _unreachable(exc) else "error"
    if response.status_code in (401, 403):
        return "refused"
    if response.status_code not in (200, 429):
        return "error"
    set_openalex_key(key)
    note_allowance(response)
    return "used up" if response.status_code == 429 else "ok"


def _abstract(index: dict | None) -> str:
    """OpenAlex keeps an abstract as each word's positions."""
    if not isinstance(index, dict):
        return ""
    at: dict[int, str] = {}
    for word, places in index.items():
        for place in places or []:
            if isinstance(place, int):
                at[place] = word
    return " ".join(at[i] for i in sorted(at))


def _person(name: str) -> dict:
    """A display name ("Caroline E. Farrior") as family and given names."""
    parts = name.split()
    if len(parts) < 2:
        return {"literal": name} if name else {}
    return {"family": parts[-1], "given": " ".join(parts[:-1])}


def _doi(value: str | None) -> str:
    value = str(value or "")
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", value, flags=re.IGNORECASE)


def from_openalex(work: dict) -> Hit:
    item: dict = {"id": "", "type": _OA_TYPES.get(str(work.get("type") or ""), "article-journal")}
    title = _clean(str(work.get("title") or ""))
    if title:
        item["title"] = title
    people = [
        _person(str((a.get("author") or {}).get("display_name") or ""))
        for a in work.get("authorships") or []
    ]
    people = [p for p in people if p]
    if people:
        item["author"] = people
    location = work.get("primary_location") or {}
    venue = _clean(str((location.get("source") or {}).get("display_name") or ""))
    if venue:
        item["container-title"] = venue
    date = str(work.get("publication_date") or "")
    numbers = [int(p) for p in date.split("-")[:2] if p.isdigit()]
    if numbers:
        item["issued"] = {"date-parts": [numbers]}
    biblio = work.get("biblio") or {}
    for name, key in (("volume", "volume"), ("issue", "issue")):
        if biblio.get(key):
            item[name] = str(biblio[key])
    first, last = biblio.get("first_page"), biblio.get("last_page")
    if first:
        item["page"] = f"{first}–{last}" if last and last != first else str(first)
    doi = _doi(work.get("doi"))
    if doi:
        item["DOI"] = doi
    pmid = str((work.get("ids") or {}).get("pmid") or "").rstrip("/").rsplit("/", 1)[-1]
    if pmid.isdigit():
        item["PMID"] = pmid
    access = work.get("open_access") or {}
    preprint = work.get("type") == "preprint"  # OpenAlex knows a published one by its venue
    percentile = (work.get("citation_normalized_percentile") or {}).get("value")
    venue_id = str((location.get("source") or {}).get("id") or "").rsplit("/", 1)[-1]
    keywords = [
        str(k.get("display_name") or "") for k in work.get("keywords") or [] if isinstance(k, dict)
    ]
    return Hit(
        "openalex",
        item,
        abstract=_abstract(work.get("abstract_inverted_index")),
        cited=work.get("cited_by_count") if isinstance(work.get("cited_by_count"), int) else None,
        open_url=str(access.get("oa_url") or "") if access.get("is_oa") else "",
        retracted=bool(work.get("is_retracted")),
        preprint=preprint,
        percentile=float(percentile) if isinstance(percentile, int | float) else None,
        venue_id=venue_id,
        keywords=[k for k in keywords if k],
    )


def _unreachable(exc: httpx.HTTPError) -> bool:
    """No connection at all (offline), not a source that was slow to answer."""
    return not isinstance(exc, httpx.TimeoutException)


async def _openalex_get(client: httpx.AsyncClient, params: dict) -> Asked:
    if not openalex_key():
        return Asked()  # not asked without the user's key
    try:
        response = await client.get(OPENALEX, params=openalex_params(params))
    except httpx.HTTPError as exc:
        return Asked(offline=_unreachable(exc))
    note_allowance(response)
    if response.status_code == 429:
        return Asked(problem=openalex_limit_text(), used_up=True)
    try:
        response.raise_for_status()
        works = response.json()["results"]
    except (httpx.HTTPStatusError, ValueError, KeyError):
        return Asked()
    return Asked([from_openalex(w) for w in works if isinstance(w, dict) and w.get("title")])


async def openalex_search(query: str, client: httpx.AsyncClient) -> Asked:
    return await _openalex_get(
        client, {"search": query, "per_page": 25 if _TOPIC.get() else 10, "select": _OA_FIELDS}
    )


async def openalex_by_dois(dois: list[str], client: httpx.AsyncClient) -> Asked:
    """Up to 50 papers' details in one request (a tenth of a search's cost)."""
    dois = [d for d in dois if d][:50]
    if not dois:
        return Asked()
    return await _openalex_get(
        client, {"filter": "doi:" + "|".join(dois), "per_page": 50, "select": _OA_FIELDS}
    )


# Crossref ------------------------------------------------------------------------


async def crossref_search(query: str, client: httpx.AsyncClient) -> Asked:
    try:
        response = await client.get(
            "https://api.crossref.org/works",
            params={
                "query.bibliographic": query,
                "rows": SEARCH_ROWS,
            },
        )
        response.raise_for_status()
        works = response.json()["message"]["items"]
    except (httpx.HTTPStatusError, ValueError, KeyError):
        return Asked(problem=tx("sources.crossref_could_not_search_just_2"))
    except httpx.HTTPError as exc:
        return Asked(offline=_unreachable(exc))
    works = _ranked([w for w in works if _first(w.get("title"))], query)[:10]
    hits = []
    for work in works:
        item = to_csl(work)
        hits.append(
            Hit(
                "crossref",
                item,
                abstract=_clean(_first(work.get("abstract"))),
                cited=work.get("is-referenced-by-count"),
                retracted=any(
                    str(u.get("type", "")).lower() == "retraction"
                    for u in work.get("updated-by") or []
                    if isinstance(u, dict)
                ),
                preprint=work.get("type") == "posted-content",
            )
        )
    return Asked(hits)


# arXiv ---------------------------------------------------------------------------

_ATOM = "{http://www.w3.org/2005/Atom}"
_ARXIV_NS = "{http://arxiv.org/schemas/atom}"


def from_arxiv(entry: ElementTree.Element) -> Hit | None:
    link = (entry.findtext(f"{_ATOM}id") or "").strip()
    number = re.sub(r"v\d+$", "", link.rsplit("/abs/", 1)[-1])
    title = re.sub(r"\s+", " ", entry.findtext(f"{_ATOM}title") or "").strip()
    if not number or not title:
        return None
    item: dict = {"id": "", "type": "article", "title": title, "container-title": "arXiv"}
    people = [
        _person((a.findtext(f"{_ATOM}name") or "").strip()) for a in entry.findall(f"{_ATOM}author")
    ]
    if people := [p for p in people if p]:
        item["author"] = people
    date = (entry.findtext(f"{_ATOM}published") or "")[:7].split("-")
    if all(p.isdigit() for p in date) and date[0]:
        item["issued"] = {"date-parts": [[int(p) for p in date]]}
    item["number"] = f"arXiv:{number}"
    item["URL"] = f"https://arxiv.org/abs/{number}"
    published = (entry.findtext(f"{_ARXIV_NS}doi") or "").strip()
    item["DOI"] = published or f"10.48550/arXiv.{number}"
    abstract = re.sub(r"\s+", " ", entry.findtext(f"{_ATOM}summary") or "").strip()
    return Hit(
        "arxiv",
        item,
        abstract=abstract,
        open_url=f"https://arxiv.org/pdf/{number}",
        preprint=not published,
    )


async def arxiv_search(query: str, client: httpx.AsyncClient) -> Asked:
    words = [w for w in _words(query) if len(w) > 2][:8]
    if not words:
        return Asked()
    try:
        response = await client.get(
            "https://export.arxiv.org/api/query",
            params={"search_query": " AND ".join(f"all:{w}" for w in words), "max_results": 5},
        )
        if response.status_code != 200:
            return Asked()  # busy (it asks for a pause between requests): quietly none
        root = ElementTree.fromstring(response.content)
    except httpx.HTTPError as exc:
        return Asked(offline=_unreachable(exc))
    except ElementTree.ParseError:
        return Asked()
    hits = [from_arxiv(e) for e in root.findall(f"{_ATOM}entry")]
    return Asked([h for h in hits if h])


# PubMed --------------------------------------------------------------------------


# NCBI asks for at most 3 requests a second without a key: the citing actions search
# several claims at once (step 8c-2b), so its requests are spaced.
_NCBI_GAP = 0.35
_ncbi: dict = {"loop": None, "lock": None, "last": 0.0}


async def _ncbi_turn() -> None:
    loop = asyncio.get_running_loop()
    if _ncbi["loop"] is not loop:  # a lock belongs to one event loop
        _ncbi.update(loop=loop, lock=asyncio.Lock(), last=0.0)
    async with _ncbi["lock"]:
        wait = _ncbi["last"] + _NCBI_GAP - loop.time()
        if wait > 0:
            await asyncio.sleep(wait)
        _ncbi["last"] = loop.time()


async def pubmed_abstracts(ids: list[str], client: httpx.AsyncClient) -> dict[str, str]:
    """The abstracts of PubMed papers by their IDs, in one request (its CSL records
    have none; a topic search needs them: the model judges a paper by its abstract)."""
    try:
        await _ncbi_turn()
        response = await client.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi",
            params={"db": "pubmed", "id": ",".join(ids), "retmode": "xml"},
        )
        response.raise_for_status()
        root = ElementTree.fromstring(response.content)
    except (httpx.HTTPError, ElementTree.ParseError):
        return {}
    out = {}
    for article in root.iter("PubmedArticle"):
        pmid = (article.findtext("MedlineCitation/PMID") or "").strip()
        parts = [
            "".join(t.itertext()).strip()
            for t in article.iterfind("MedlineCitation/Article/Abstract/AbstractText")
        ]
        if pmid and any(parts):
            out[pmid] = _clean(" ".join(p for p in parts if p))
    return out


async def pubmed_search(query: str, client: httpx.AsyncClient) -> Asked:
    try:
        await _ncbi_turn()
        response = await client.get(
            "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi",
            params={
                "db": "pubmed",
                "term": query,
                "retmax": 10 if _TOPIC.get() else 5,
                "retmode": "json",
                "sort": "relevance",
            },
        )
        response.raise_for_status()
        ids = [i for i in response.json()["esearchresult"]["idlist"] if str(i).isdigit()]
        if not ids:
            return Asked()
        response = await client.get(
            "https://api.ncbi.nlm.nih.gov/lit/ctxp/v1/pubmed/",
            params=[("format", "csl")] + [("id", i) for i in ids],
        )
        response.raise_for_status()
        works = response.json()
    except (httpx.HTTPStatusError, ValueError, KeyError, TypeError):
        return Asked()
    except httpx.HTTPError as exc:
        return Asked(offline=_unreachable(exc))
    works = works if isinstance(works, list) else [works]
    hits = []
    for work in works:
        if isinstance(work, dict) and work.get("title"):
            item = to_csl(work)
            pmid = str(work.get("PMID") or str(work.get("id", "")).replace("pmid:", ""))
            if pmid.isdigit():
                item["PMID"] = pmid
            hits.append(Hit("pubmed", item, abstract=_clean(str(work.get("abstract") or ""))))
    if _TOPIC.get() and any(not h.abstract for h in hits):
        abstracts = await pubmed_abstracts(
            [h.item["PMID"] for h in hits if h.item.get("PMID")], client
        )
        for hit in hits:
            hit.abstract = hit.abstract or abstracts.get(hit.item.get("PMID", ""), "")
    return Asked(hits)


# Semantic Scholar ----------------------------------------------------------------


def from_semantic_scholar(paper: dict) -> Hit | None:
    title = _clean(str(paper.get("title") or ""))
    if not title:
        return None
    item: dict = {"id": "", "type": "article-journal", "title": title}
    people = [_person(str(a.get("name") or "")) for a in paper.get("authors") or []]
    if people := [p for p in people if p]:
        item["author"] = people
    if isinstance(paper.get("year"), int):
        item["issued"] = {"date-parts": [[paper["year"]]]}
    venue = _clean(str(paper.get("venue") or ""))
    if venue:
        item["container-title"] = venue
    ids = paper.get("externalIds") or {}
    if ids.get("DOI"):
        item["DOI"] = str(ids["DOI"])
    elif ids.get("ArXiv"):
        item["DOI"] = f"10.48550/arXiv.{ids['ArXiv']}"
    if str(ids.get("PubMed") or "").isdigit():
        item["PMID"] = str(ids["PubMed"])
    pdf = paper.get("openAccessPdf") or {}
    return Hit(
        "semantic_scholar",
        item,
        abstract=_clean(str(paper.get("abstract") or "")),
        cited=paper.get("citationCount") if isinstance(paper.get("citationCount"), int) else None,
        open_url=str(pdf.get("url") or ""),
        preprint=not ids.get("DOI") and bool(ids.get("ArXiv")),
    )


_S2_FIELDS = "title,authors,year,venue,externalIds,citationCount,abstract,openAccessPdf"


async def semantic_scholar_search(query: str, client: httpx.AsyncClient) -> Asked:
    try:
        response = await client.get(
            "https://api.semanticscholar.org/graph/v1/paper/search",
            params={
                "query": query[:300],
                "limit": 10 if _TOPIC.get() else 5,
                "fields": _S2_FIELDS,
            },
        )
        if response.status_code != 200:
            return Asked()  # its shared pool is busy: quietly none (a backup)
        papers = response.json().get("data") or []
    except httpx.HTTPError as exc:
        return Asked(offline=_unreachable(exc))
    except ValueError:
        return Asked()
    hits = [from_semantic_scholar(p) for p in papers if isinstance(p, dict)]
    return Asked([h for h in hits if h])


SEARCHES = {
    "crossref": crossref_search,
    "openalex": openalex_search,
    "arxiv": arxiv_search,
    "pubmed": pubmed_search,
    "semantic_scholar": semantic_scholar_search,
}


async def _ask(name: str, query: str, client: httpx.AsyncClient) -> Asked:
    """One source's answer, or none when it takes too long."""
    try:
        wait = ARXIV_WAIT if name == "arxiv" else TIMEOUT + 1
        return await asyncio.wait_for(SEARCHES[name](query, client), wait)
    except TimeoutError:
        return Asked()


# One paper from several sources ---------------------------------------------------


def title_key(item: dict) -> str:
    title = re.sub(r"^\s*\d+\.\s+", "", str(item.get("title") or ""))
    return " ".join(_words(title))


def _year(item: dict) -> int | None:
    parts = (item.get("issued") or {}).get("date-parts") or [[]]
    return parts[0][0] if parts and parts[0] and isinstance(parts[0][0], int) else None


def same_paper(a: dict, b: dict) -> bool:
    """The same DOI; or the same title with years at most a year apart (a preprint and
    its published version), or either without a year."""
    doi_a, doi_b = str(a.get("DOI", "")).lower(), str(b.get("DOI", "")).lower()
    if doi_a and doi_a == doi_b:
        return True
    title = title_key(a)
    if len(title) < 12 or title != title_key(b):
        return False
    ya, yb = _year(a), _year(b)
    return ya is None or yb is None or abs(ya - yb) <= 1


class Paper:
    """One paper as all its sources found it."""

    def __init__(self, hit: Hit) -> None:
        self.hits = [hit]

    def add(self, hit: Hit) -> None:
        self.hits.append(hit)

    @property
    def sources(self) -> list[str]:
        return list(dict.fromkeys(h.source for h in self.hits))

    def merged(self) -> dict:
        """The reference from the preferred source, filled in from the others; a
        published version's details before its preprint's."""
        order = sorted(
            self.hits,
            key=lambda h: (h.preprint, PREFERRED.index(h.source) if h.source in PREFERRED else 9),
        )
        item = dict(order[0].item)
        for hit in order[1:]:
            for name, value in hit.item.items():
                if value and not item.get(name):
                    item[name] = value
        cited = [h.cited for h in self.hits if h.cited is not None]
        item[FOUND] = {
            "sources": [NAMES.get(s, s) for s in self.sources],
            "abstract": next((h.abstract for h in order if h.abstract), ""),
            "cited": max(cited) if cited else None,
            "open": next((h.open_url for h in order if h.open_url), ""),
            "retracted": any(h.retracted for h in self.hits),
            "preprint": all(h.preprint for h in self.hits),
            "percentile": next((h.percentile for h in order if h.percentile is not None), None),
            "venue_id": next((h.venue_id for h in order if h.venue_id), ""),
            "keywords": next((h.keywords for h in order if h.keywords), []),
        }
        return item


def merge(hits: list[Hit]) -> list[Paper]:
    papers: list[Paper] = []
    for hit in hits:
        for paper in papers:
            if any(same_paper(hit.item, h.item) for h in paper.hits):
                paper.add(hit)
                break
        else:
            papers.append(Paper(hit))
    return papers


# Ranking ---------------------------------------------------------------------------


def _described(item: dict) -> set[str]:
    """The words of a paper's title, authors' names and year."""
    names = {
        w
        for p in item.get("author") or []
        for w in _words(str(p.get("family") or p.get("literal") or ""))
    }
    year = {str(_year(item))} if _year(item) else set()
    return set(_words(str(item.get("title") or ""))) | names | year


def _title_share(item: dict, words: list[str]) -> float:
    """How much of a paper's title is made of the words typed."""
    title = set(_words(str(item.get("title") or "")))
    return len(title & set(words)) / len(title) if title else 0.0


def found_reliably(items: list[dict], query: str) -> bool:
    """Whether a search found the paper the user means without OpenAlex (decided
    2026-12-19): one of the matches has a title made of the words typed."""
    words = _words(query)
    return any(
        len(_words(str(item.get("title") or ""))) >= 2 and _title_share(item, words) >= 0.9
        for item in items
    )


def relevance(item: dict, query: str) -> float:
    """How well a paper answers the words searched: the share of the words found in
    its title, authors and year, or (for a reference written out, with more words
    than its title) the share of its title's words in them; an author named counts."""
    asked = set(_words(query))
    if not asked:
        return 0.0
    title = set(_words(str(item.get("title") or "")))
    names = {
        w
        for p in item.get("author") or []
        for w in _words(str(p.get("family") or p.get("literal") or ""))
    }
    year = {str(_year(item))} if _year(item) else set()
    found = len(asked & (title | names | year)) / len(asked)
    covered = len(title & asked) / len(title) if title else 0.0
    named = 0.15 if asked & {n for n in names if len(n) > 2} else 0.0
    return max(found, covered * 0.95) + named


# A record with gaps is one we are less sure of, so it comes a little later: never
# by more than one word typed is worth. Light for the abstract, which many good
# papers lack (publishers that don't share it, books, older papers).
GAPS = (("author", 0.05), ("issued", 0.03), ("abstract", 0.03), ("venue", 0.02))


def gaps(item: dict) -> float:
    """What a record's missing details take off its rank."""
    has = {
        "author": bool(item.get("author")),
        "issued": bool(_year(item)),
        "abstract": bool((item.get(FOUND) or {}).get("abstract") or item.get("abstract")),
        "venue": bool(item.get("container-title") or item.get("publisher")),
    }
    return sum(cost for name, cost in GAPS if not has[name])


def rank(papers: list[dict], query: str) -> list[dict]:
    def score(item: dict) -> float:
        cited = (item.get(FOUND) or {}).get("cited") or 0
        return relevance(item, query) + 0.04 * math.log10(1 + cited) - gaps(item)

    return sorted(papers, key=score, reverse=True)


# For citing (step 8c-2b): a paper on the claim's topic, its words in its title or
# abstract (the title counting more), established (cited) and published, before a
# report, a dataset or a preprint. Without an abstract the model can't judge it.
_COMMON = {
    "the",
    "and",
    "for",
    "with",
    "from",
    "into",
    "that",
    "this",
    "are",
    "was",
    "its",
    "their",
    "how",
    "what",
    "which",
    "between",
    "across",
    "about",
    "over",
    "under",
}
OTHER_KINDS = {"report", "dataset", "posted-content", "webpage", "post", "software", "other"}


def has_abstract(item: dict) -> bool:
    return bool((item.get(FOUND) or {}).get("abstract") or item.get("abstract"))


def topic_relevance(item: dict, query: str) -> float:
    """The share of the words searched in a paper's title, abstract or keywords, and in
    its title alone (counting less)."""
    asked = {w for w in _words(query) if len(w) > 2 and w not in _COMMON}
    if not asked:
        return 0.0
    about = item.get(FOUND) or {}
    title = set(_words(str(item.get("title") or "")))
    text = " ".join(
        [str(about.get("abstract") or item.get("abstract") or ""), *(about.get("keywords") or [])]
    )
    found = title | set(_words(text))
    return 0.7 * len(asked & found) / len(asked) + 0.3 * len(asked & title) / len(asked)


def cite_rank(papers: list[dict], query: str) -> list[dict]:
    def score(item: dict) -> float:
        about = item.get(FOUND) or {}
        cited = about.get("cited") or 0
        kind = -0.25 if item.get("type") in OTHER_KINDS else -0.1 if about.get("preprint") else 0
        missing = 0 if has_abstract(item) else -1.0
        return topic_relevance(item, query) + 0.1 * math.log10(1 + cited) + kind + missing

    return sorted(papers, key=score, reverse=True)


# The search -------------------------------------------------------------------------


async def search(
    query: str,
    extras: set[str] | frozenset[str] = frozenset(EXTRAS),
    transport: httpx.AsyncBaseTransport | None = None,
    *,
    topic: bool = False,
) -> Found:
    """The best matches in Crossref and the extras switched on, one per paper, best
    first; OpenAlex's details added by DOI to the papers it did not find itself.
    `topic`: papers on a topic, not one paper looked for (`find_on_topic`)."""
    query = re.sub(r"\s+", " ", query).strip()[:500]
    token = _TOPIC.set(topic)
    try:
        return await _search(query, extras, transport, topic)
    finally:
        _TOPIC.reset(token)


async def find_on_topic(
    words: str,
    extras: set[str] | frozenset[str] = frozenset(EXTRAS),
    transport: httpx.AsyncBaseTransport | None = None,
) -> Found:
    """Papers for a claim (Find citations, Refine & cite: step 8c-2b): more asked of
    each source, ranked by `cite_rank`."""
    return await search(words, extras, transport, topic=True)


async def _search(
    query: str,
    extras: set[str] | frozenset[str],
    transport: httpx.AsyncBaseTransport | None,
    topic: bool,
) -> Found:
    # Not Crossref for a topic (step 8c-2c increment 2): it has no abstracts, and every
    # paper it found on a topic OpenAlex found too, with its abstract (tested 2026-12-19).
    asked = [*([] if topic else ["crossref"]), *[e for e in SEARCHED if e in extras]]
    async with _client(transport) as client:
        answers = list(await asyncio.gather(*(_ask(name, query, client) for name in asked)))
        hits = [h for a in answers for h in a.hits]
        problems = [a.problem for a in answers if a.problem]
        if not topic and "openalex" in extras and openalex_limit_text() not in problems:
            # OpenAlex's search wants every word in a title or abstract, so a name
            # ("Attention is all you need Vaswani") can hide the paper (or leave only a
            # reprint): unless OpenAlex found one whose title is made of the words typed
            # and has all of them (in its title, authors or year), searched again with
            # only that title's words.
            words = _words(query)
            close = [h for h in hits if _title_share(h.item, words) >= 0.9]
            whole = any(set(words) <= _described(h.item) for h in close if h.source == "openalex")
            titled = set(_words(str(close[0].item.get("title") or ""))) if close else set()
            fewer = [w for w in words if w in titled]
            if not whole and 2 <= len(fewer) < len(words) and len(fewer) >= len(words) / 2:
                again = await _ask("openalex", " ".join(fewer), client)
                answers.append(again)
                hits += again.hits
                problems += [again.problem] if again.problem else []
        papers = merge(hits)
        details_used_up = False
        if "openalex" in extras and openalex_limit_text() not in problems:
            dois = [
                next((str(h.item["DOI"]) for h in p.hits if h.item.get("DOI")), "")
                for p in papers
                if "openalex" not in p.sources
            ]
            if any(dois):
                details = await openalex_by_dois(dois, client)
                for extra in details.hits:
                    for paper in papers:
                        if any(same_paper(extra.item, h.item) for h in paper.hits):
                            paper.add(extra)
                            break
                if details.problem:
                    problems.append(details.problem)
                details_used_up = details.used_up
    if not hits:
        if all(a.offline for a in answers):
            return Found(problem=OFFLINE, searched=True)
        problem = " ".join(problems) or tx("sources.nothing_was_found_for_it_2")
        return Found(problem=problem, searched=True, used_up=any(a.used_up for a in answers))
    merged = [p.merged() for p in papers]
    items = cite_rank(merged, query)[:TOPIC_SHOWN] if topic else rank(merged, query)[:SHOWN]
    used_up = any(a.used_up for a in answers) or bool(details_used_up)
    return Found(items, " ".join(dict.fromkeys(problems)), searched=True, used_up=used_up)


async def details_for(
    items: list[dict],
    extras: set[str] | frozenset[str],
    transport: httpx.AsyncBaseTransport | None = None,
) -> list[dict]:
    """References found by DOI or PubMed ID (exact), with OpenAlex's details added
    when it is on (one request for them all)."""
    if "openalex" not in extras:
        return items
    dois = [str(i.get("DOI")) for i in items if i.get("DOI")]
    if not dois:
        return items
    async with _client(transport) as client:
        details = await openalex_by_dois(dois, client)
    out = []
    for item in items:
        paper = Paper(Hit("crossref", item))
        for extra in details.hits:
            if same_paper(extra.item, item):
                paper.add(extra)
        out.append(paper.merged())
    return out


async def find(
    text: str,
    extras: set[str] | frozenset[str] = frozenset(EXTRAS),
    transport: httpx.AsyncBaseTransport | None = None,
) -> Found:
    """What Add reference and Tidy up's Look up find: a DOI (or arXiv ID) at doi.org, an
    ISBN at Crossref or Open Library (step 7c) and a PubMed ID at NCBI, exactly, with
    OpenAlex's details; anything else searched in Crossref and the extras switched on."""
    dois = find_dois(text)
    isbns = [] if dois else find_isbns(text)
    pubmed = [] if dois or isbns else find_pubmed_ids(text)
    if dois or isbns or pubmed:
        if dois:
            found = await by_doi(dois, transport)
        elif isbns:
            found = await by_isbn(isbns, "openlibrary" in extras, transport)
        else:
            found = await by_pubmed(pubmed, transport)
        if found.items:
            found.items = await details_for(found.items, extras, transport)
        return found
    if len(text.strip()) < 3:
        return Found(problem=tx("sources.write_a_doi_a_title"))
    if looks_like_isbn(text) and len(text) < 40:
        return Found(problem=tx("sources.that_isbn_isn_t_valid"))
    return await search(text, extras, transport)


# What a found copy can fill in of a reference already in the paper (step 7a; only
# its empty fields, as importing again: decided 2026-12-15), with the names shown.
FILLABLE = {
    "author": "authors",
    "issued": "year",
    "container-title": "journal",
    "volume": "volume",
    "issue": "issue",
    "page": "pages",
    "publisher": "publisher",
    "DOI": tx("sources.doi"),
    "PMID": tx("sources.pubmed_id"),
    "URL": "link",
}


def fill_in(have: dict, found: dict) -> dict:
    """The fields of `found` that `have` lacks (none: {}), under `have`'s key, so
    adding it fills them in and nothing else."""
    empty = (None, "", [], {})
    out = {
        name: found[name]
        for name in FILLABLE
        if have.get(name) in empty and found.get(name) not in empty
    }
    return dict(out, id=have["id"]) if out else {}


# The papers the model names (step 8c-2c increment 3, tested 2026-12-19) -------------
# Each one is looked up and kept only when a record confirms it: its title, first author
# and year. First by the DOI the model gave (one cheap OpenAlex request for all), then by
# its title at OpenAlex, then at Crossref (slow: about 3 s a title, 3 at a time).


@dataclass
class NamedPaper:
    """A paper as the model named it."""

    title: str
    first_author: str = ""
    year: int | None = None
    doi: str = ""


# A record that is about the paper, not the paper itself.
_NOT_PAPER = re.compile(
    r"\b(reply|correction|erratum|corrigendum|comment on|response to|retraction)\b", re.I
)
_CROSSREF_AT_ONCE = 3  # Crossref's limit for one client (its x-concurrency-limit)


def _folded(text: object) -> str:
    """A name compared: no accents, case, spaces or punctuation."""
    plain_text = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z]", "", plain_text.lower())


def _main_title(title: str) -> str:
    """A title up to its subtitle."""
    return title_key({"title": re.split(r"[:.?] ", title, maxsplit=1)[0]})


_GROUP = re.compile(
    r"\b(group|collaboration|consortium|committee|trialists|investigators|ipcc|panel|"
    r"organi[sz]ation|association|society|council|institute|network|study)\b",
    re.I,
)


def first_family(item: dict) -> str:
    """The first author's family name: the family field, or the last word of a name
    written whole (OpenAlex's *Krizhevsky*); "" for a group or none."""
    people = item.get("author") or []
    if not people:
        return ""
    family = str(people[0].get("family") or "").strip()
    if family:
        return family
    literal = str(people[0].get("literal") or "").strip()
    if literal and len(literal.split()) <= 3 and not _GROUP.search(literal):
        return literal.split()[-1]
    return ""


def _is_group(name: str) -> bool:
    return bool(_GROUP.search(name or "")) or len((name or "").split()) >= 4


def _group_author(item: dict) -> bool:
    people = item.get("author") or []
    return bool(people) and _is_group(str(people[0].get("literal") or ""))


def named_match(named: NamedPaper, item: dict, *, by_doi: bool = False) -> bool:
    """Whether a record is the paper named: its title (exactly, or up to the subtitle),
    its first author (or a group, such as a trialists' collaboration, when the title is
    exact or the DOI was given) and its year (within one); never a reply or correction
    to it. `by_doi`: the record has the DOI the model gave."""
    title = str(item.get("title") or "")
    if _NOT_PAPER.search(title) and not _NOT_PAPER.search(named.title):
        return False
    asked, found = title_key({"title": named.title}), title_key(item)
    exact = bool(asked) and asked == found
    main = _main_title(named.title)
    if not exact and not (
        len(main.split()) >= 4
        and main in (_main_title(title), found)
        or (len(_main_title(title).split()) >= 4 and _main_title(title) == asked)
    ):
        return False
    people = item.get("author") or []
    family = _folded(first_family(item))
    given = _folded((people[0].get("given") or "") if people else "")
    wanted = _folded(named.first_author)
    if family:
        same = bool(wanted) and (
            family == wanted or family.endswith(wanted) or wanted.endswith(family)
        )
        # The given name instead ("Mark" for Granovetter): only for an exact title.
        same = same or (exact and bool(wanted) and given.startswith(wanted))
        if not same:
            return False
    elif not by_doi and not (exact and (_is_group(named.first_author) or _group_author(item))):
        # No person as author: a group (a trialists' collaboration, UKPDS) for a sure
        # title; never a nameless record for a person's paper (a review of a book).
        return False
    year = _year(item)
    if named.year is None or year is None:
        return by_doi and year is not None
    return abs(int(named.year) - year) <= 1


async def cited_details(
    items: list[dict], transport: httpx.AsyncBaseTransport | None = None
) -> list[dict]:
    """The papers a passage already cites (step 8c-3), each the paper's own reference
    with what the sources know about it (marked own): OpenAlex's details by DOI, one
    request for them all (whether it was retracted, its abstract), and PubMed's
    abstract when there is none. The reference's own abstract comes first."""
    async with _client(transport) as client:
        dois = list(dict.fromkeys(str(i["DOI"]).lower() for i in items if i.get("DOI")))
        details = await openalex_by_dois(dois, client) if dois else Asked()
        out = []
        for item in items:
            own = str(item.get("abstract") or "")
            paper = Paper(Hit("own", item, abstract=own))
            doi = str(item.get("DOI") or "").lower()
            for hit in details.hits:
                if (doi and str(hit.item.get("DOI", "")).lower() == doi) or (
                    not doi and same_paper(hit.item, item)
                ):
                    paper.add(hit)
            about = paper.merged()[FOUND]
            about["where"] = "own"
            if _MARKED_RETRACTED.match(str(item.get("title") or "")):
                about["retracted"] = True
            if not item.get("PMID"):
                pmid = next((h.item.get("PMID") for h in paper.hits if h.item.get("PMID")), "")
                if pmid:
                    about["pmid"] = str(pmid)
            out.append(dict(item, **{FOUND: about}))
        missing = [
            i for i in out if not has_abstract(i) and (i.get("PMID") or i[FOUND].get("pmid"))
        ]
        if missing:
            ids = [str(i.get("PMID") or i[FOUND]["pmid"]) for i in missing]
            abstracts = await pubmed_abstracts(ids, client)
            for item, pmid in zip(missing, ids, strict=True):
                if abstracts.get(pmid):
                    item[FOUND]["abstract"] = abstracts[pmid]
    return out


_MARKED_RETRACTED = re.compile(r"^\s*(retracted|withdrawn)\b", re.I)


async def confirm_named(
    papers: list[NamedPaper], transport: httpx.AsyncBaseTransport | None = None
) -> list[dict | None]:
    """Each paper named, as a reference with what the sources know about it (marked
    named), or None when no record confirms it. Without the OpenAlex key only Crossref
    is asked."""
    hits: list[Hit | None] = [None] * len(papers)
    async with _client(transport) as client:
        dois = list(dict.fromkeys(p.doi.lower() for p in papers if p.doi))
        if dois:
            by_doi = await openalex_by_dois(dois, client)
            for i, paper in enumerate(papers):
                hits[i] = next(
                    (
                        h
                        for h in by_doi.hits
                        if str(h.item.get("DOI", "")).lower() == paper.doi.lower()
                        and named_match(paper, h.item, by_doi=True)
                    ),
                    None,
                )

        async def look(i: int, source: str, gate: asyncio.Semaphore | None = None) -> None:
            paper = papers[i]
            query = paper.title if source == "openalex" else f"{paper.title} {paper.first_author}"
            if gate:
                async with gate:
                    asked = await _ask(source, query, client)
            else:
                asked = await _ask(source, query, client)
            hits[i] = next((h for h in asked.hits if named_match(paper, h.item)), None)

        if openalex_key():
            await asyncio.gather(*(look(i, "openalex") for i, h in enumerate(hits) if not h))
        gate = asyncio.Semaphore(_CROSSREF_AT_ONCE)
        await asyncio.gather(*(look(i, "crossref", gate) for i, h in enumerate(hits) if not h))
        # OpenAlex's details (abstract, citations…) for those Crossref confirmed.
        need = [
            str(h.item["DOI"]) for h in hits if h and h.source != "openalex" and h.item.get("DOI")
        ]
        details = await openalex_by_dois(need, client) if need else Asked()
        out: list[dict | None] = []
        for hit in hits:
            if hit is None:
                out.append(None)
                continue
            extra = [d for d in details.hits if same_paper(d.item, hit.item)]
            item = merge([hit, *extra])[0].merged()
            item[FOUND] = dict(item.get(FOUND) or {}, named=True)
            out.append(item)
        # The abstracts OpenAlex can't give (Nature's, the Lancet's), from PubMed.
        missing = [i for i in out if i and not has_abstract(i) and i.get("PMID")]
        if missing:
            abstracts = await pubmed_abstracts([str(i["PMID"]) for i in missing], client)
            for item in missing:
                if abstracts.get(str(item["PMID"])):
                    item[FOUND]["abstract"] = abstracts[str(item["PMID"])]
    return out
