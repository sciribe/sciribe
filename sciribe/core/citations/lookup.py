"""Adding a reference by DOI, title or a formatted reference (PLAN.md §3, step 1c).

A DOI is looked up at doi.org, which answers with CSL-JSON for Crossref and DataCite
DOIs alike (journals, books, arXiv, datasets). A title or a reference as written in
another paper's list (*Smith, J. (2021). Deep roots… Plant Science, 12, 1–10.*) is
searched in Crossref's bibliographic search. Either way the user confirms the match
before it is added. Requests name only Sciribe, never the user or the paper.
"""

from __future__ import annotations

import html
import math
import re
from dataclasses import dataclass, field

import httpx

from sciribe import __version__
from sciribe.core.text import tx

USER_AGENT = f"Sciribe/{__version__} (https://sciribe.org; mailto:hello@sciribe.org)"
TIMEOUT = 15.0
SEARCH_ROWS = 20  # asked for, re-ranked (_ranked)
SHOWN = 5  # offered to choose from

# 10.1086/225469, also inside https://doi.org/…, doi:…, or at the end of a reference
_DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"'<>]+)", re.IGNORECASE)

# Crossref's types (also in doi.org's CSL-JSON) as CSL types
_TYPES = {
    "journal-article": "article-journal",
    "proceedings-article": "paper-conference",
    "book-chapter": "chapter",
    "book-section": "chapter",
    "book-part": "chapter",
    "reference-entry": "entry",
    "edited-book": "book",
    "monograph": "book",
    "reference-book": "book",
    "book-series": "book",
    "book-set": "book",
    "dissertation": "thesis",
    "report-component": "report",
    "posted-content": "article",
    "peer-review": "review",
    "proceedings": "book",
    "journal-issue": "periodical",
    "component": "document",
    "other": "document",
}
_TEXT = (
    "volume",
    "issue",
    "page",
    "publisher",
    "publisher-place",
    "edition",
    "URL",
    "abstract",
    "number",
    "genre",
    "event-title",
    "collection-title",
)


# arXiv:1706.03762, arxiv.org/abs/1706.03762v5: its DOI is 10.48550/arXiv.1706.03762
_ARXIV = re.compile(r"\barxiv(?:\.org/(?:abs|pdf)/|:\s*)(\d{4}\.\d{4,5})(?:v\d+)?", re.IGNORECASE)


# PMID: 31452104, pubmed.ncbi.nlm.nih.gov/31452104, PMC6716245, or the number alone.
_PMID = re.compile(r"(?:\bpmid:?\s*|pubmed\.ncbi\.nlm\.nih\.gov/)(\d{1,8})\b", re.IGNORECASE)
_PMC = re.compile(r"\bPMC(\d{1,9})\b", re.IGNORECASE)


def find_pubmed_ids(text: str) -> list[tuple[str, str]]:
    """The PubMed and PubMed Central IDs in the text: [("pubmed", "31452104"),
    ("pmc", "6716245")]; a number alone is a PubMed ID."""
    if re.fullmatch(r"\s*\d{1,8}\s*", text):
        return [("pubmed", text.strip())]
    found = [("pubmed", m.group(1)) for m in _PMID.finditer(text)]
    found += [("pmc", m.group(1)) for m in _PMC.finditer(text)]
    return list(dict.fromkeys(found))


def find_dois(text: str) -> list[str]:
    """The DOIs in the text, each once, without the punctuation that ends a sentence;
    an arXiv ID as its DOI."""
    found: list[str] = []
    for doi in [m.group(1).rstrip(".,;:)]}") for m in _DOI.finditer(text)] + [
        f"10.48550/arXiv.{m.group(1)}" for m in _ARXIV.finditer(text)
    ]:
        if doi.lower() not in (d.lower() for d in found):
            found.append(doi)
    return found


def _words(text: str) -> list[str]:
    return re.findall(r"[^\W_]+", text.lower())


def _title_key(work: dict) -> str:
    """A title as compared: no numbering ("33. "), quotes, case or punctuation."""
    title = _clean(_first(work.get("title")))
    return " ".join(_words(re.sub(r"^\s*\d+\.\s+", "", title)))


def _ranked(works: list[dict], query: str) -> list[dict]:
    """Crossref's matches made better for a title or a written reference: the same
    title (reprints, a reader's chapter, an encyclopedia's copy) is one work, shown as
    its most-cited version, usually the original; an author named in the query and a
    much-cited work count for it."""
    asked = set(_words(query))

    def named(work: dict) -> bool:
        return any(
            w in asked
            for person in work.get("author") or []
            for w in _words(person.get("family", ""))
            if len(w) > 2
        )

    def cited(work: dict) -> int:
        return int(work.get("is-referenced-by-count") or 0)

    groups: dict[str, list[dict]] = {}
    for work in works:
        groups.setdefault(_title_key(work), []).append(work)
    chosen = []
    for members in groups.values():
        best = max(members, key=lambda w: (named(w), cited(w)))
        score = max(float(w.get("score") or 0) for w in members)
        score += (5 if named(best) else 0) + 2 * math.log10(1 + cited(best))
        chosen.append((score, best))
    chosen.sort(key=lambda pair: -pair[0])
    return [work for _, work in chosen]


def _first(value) -> str:
    if isinstance(value, list):
        return str(value[0]).strip() if value else ""
    return str(value or "").strip()


# A markup tag (JATS, MathML, HTML: <i>, </sub>, <mml:mi>), not a "<" in the text
# ("m < 130 GeV"), which used to cut a title short.
_TAG = re.compile(r"</?[A-Za-z][\w.:-]*(?:\s[^<>]*)?/?>")


def _clean(text: str) -> str:
    """Titles may carry markup (<i>, <sub>), entities (&amp;gt; written twice over) and
    runs of spaces."""
    text = _TAG.sub("", text)
    for _ in range(3):  # &amp;gt; → &gt; → >
        decoded = html.unescape(text)
        if decoded == text:
            break
        text = decoded
    return re.sub(r"\s+", " ", text).strip()


def _people(people) -> list[dict]:
    out = []
    for person in people or []:
        if person.get("family"):
            name = {"family": _clean(person["family"])}
            if person.get("given"):
                name["given"] = _clean(person["given"])
            for part in ("non-dropping-particle", "dropping-particle", "suffix"):
                if person.get(part):
                    name[part] = person[part]
            out.append(name)
        elif person.get("name") or person.get("literal"):
            out.append({"literal": _clean(person.get("name") or person.get("literal"))})
    return out


def _date(work: dict) -> dict | None:
    for name in ("issued", "published-print", "published-online", "published", "created"):
        parts = (work.get(name) or {}).get("date-parts") or [[]]
        numbers = [int(p) for p in parts[0][:3] if str(p).isdigit()] if parts and parts[0] else []
        if numbers:
            return {"date-parts": [numbers[:2]]}  # year and month, as references give
    return None


def to_csl(work: dict) -> dict:
    """A Crossref work (from doi.org or Crossref's search) as the paper keeps a
    reference: CSL-JSON with only what a citation or a reference list uses."""
    kind = str(work.get("type") or "")
    item: dict = {"id": "", "type": _TYPES.get(kind, kind or "document")}
    title = _clean(_first(work.get("title")))
    subtitle = _clean(_first(work.get("subtitle")))
    if subtitle and subtitle.lower() not in title.lower():
        title = f"{title}: {subtitle}" if title else subtitle
    if title:
        item["title"] = title
    for role in ("author", "editor"):
        people = _people(work.get(role))
        if people:
            item[role] = people
    container = _clean(_first(work.get("container-title")))
    if container:
        item["container-title"] = container
    issued = _date(work)
    if issued:
        item["issued"] = issued
    for name in _TEXT:
        value = _clean(_first(work.get(name)))
        if value and name != "abstract":
            item[name] = value
    if work.get("DOI"):
        item["DOI"] = str(work["DOI"])
    if work.get("PMID"):
        item["PMID"] = str(work["PMID"])
    for name in ("ISSN", "ISBN"):
        value = _first(work.get(name))
        if value:
            item[name] = value
    return item


@dataclass
class Found:
    """What a lookup found: the references to confirm (best first), or why none."""

    items: list[dict] = field(default_factory=list)
    problem: str = ""
    searched: bool = False  # a search (the first is only the best guess), not DOIs
    library: str = ""  # the user's library the first came from (a plugin, step 5c)
    in_library: int = 0  # how many of them
    used_up: bool = False  # OpenAlex's searches for the day ran out during it


OFFLINE = tx("sources.looking_it_up_needs_the")


def _client(transport: httpx.AsyncBaseTransport | None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT,
        follow_redirects=True,
        transport=transport,
    )


async def by_doi(dois: list[str], transport: httpx.AsyncBaseTransport | None = None) -> Found:
    """Each DOI's reference from doi.org."""
    found = Found()
    missing: list[str] = []
    async with _client(transport) as client:
        for doi in dois:
            try:
                response = await client.get(
                    f"https://doi.org/{doi}",
                    headers={"Accept": "application/vnd.citationstyles.csl+json"},
                )
            except httpx.HTTPError:
                return Found(found.items, OFFLINE)
            if response.status_code != 200:
                missing.append(doi)
                continue
            try:
                found.items.append(to_csl(response.json()))
            except ValueError:
                missing.append(doi)
    if missing:
        which = ", ".join(missing)
        found.problem = tx("sources.no_paper_for_dois", which=which, n=len(missing))
    return found


async def by_search(text: str, transport: httpx.AsyncBaseTransport | None = None) -> Found:
    """The best matches in Crossref for a title (with authors, if given) or a reference
    as written in another paper."""
    query = re.sub(r"\s+", " ", text).strip()[:500]
    async with _client(transport) as client:
        try:
            response = await client.get(
                "https://api.crossref.org/works",
                params={"query.bibliographic": query, "rows": SEARCH_ROWS},
            )
            response.raise_for_status()
            works = response.json()["message"]["items"]
        except (httpx.HTTPStatusError, ValueError, KeyError):
            return Found(problem=tx("sources.crossref_could_not_search_just"))
        except httpx.HTTPError:
            return Found(problem=OFFLINE)
    works = _ranked([w for w in works if _first(w.get("title"))], query)
    items = [to_csl(w) for w in works[:SHOWN]]
    if not items:
        return Found(problem=tx("sources.nothing_was_found_for_it"), searched=True)
    return Found(items, searched=True)


async def by_pubmed(
    ids: list[tuple[str, str]], transport: httpx.AsyncBaseTransport | None = None
) -> Found:
    """Each PubMed (or PubMed Central) ID's reference from NCBI's citation service
    (step 3c); only the ID is sent."""
    found = Found()
    missing: list[str] = []
    async with _client(transport) as client:
        for source, number in ids:
            try:
                response = await client.get(
                    f"https://api.ncbi.nlm.nih.gov/lit/ctxp/v1/{source}/",
                    params={"format": "csl", "id": number},
                )
            except httpx.HTTPError:
                return Found(found.items, OFFLINE)
            try:
                work = response.json() if response.status_code == 200 else None
            except ValueError:
                work = None
            if isinstance(work, list):
                work = work[0] if work else None
            if not isinstance(work, dict) or not work.get("title"):
                missing.append(f"PMC{number}" if source == "pmc" else number)
                continue
            found.items.append(to_csl(work))
    if missing:
        which = ", ".join(missing)
        found.problem = tx("sources.no_paper_was_found_in", which=which)
    return found


async def look_up(text: str, transport: httpx.AsyncBaseTransport | None = None) -> Found:
    """A DOI anywhere in the text is looked up as such (exact), then PubMed IDs;
    otherwise the text is searched for."""
    dois = find_dois(text)
    if dois:
        return await by_doi(dois, transport)
    pubmed = find_pubmed_ids(text)
    if pubmed:
        return await by_pubmed(pubmed, transport)
    if len(text.strip()) < 3:
        return Found(problem=tx("sources.write_a_doi_a_title"))
    return await by_search(text, transport)
