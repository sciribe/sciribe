"""Literature review's full texts (PLAN.md §12 step 9d-2): for each ticked paper, the parts
a researcher reads for a review (introduction, discussion, conclusion, limitations),
where the text is free to read: the author's own copy in Zotero (its indexed text),
Europe PMC's open-access XML (biomedicine, already in sections), or the open PDF (arXiv,
the OpenAlex open-access link, or the PDF its landing page names). Downloaded straight
from this computer with Sciribe's own identity; nothing about the author is sent. When
none can be read, the note is written from the abstract."""

from __future__ import annotations

import asyncio
import io
import logging
import re
from collections.abc import Callable
from xml.etree import ElementTree

import httpx

from sciribe.core.citations import zotero
from sciribe.core.citations.literature import FOUND, _ncbi_turn
from sciribe.core.citations.lookup import USER_AGENT

WANTED = ("introduction", "discussion", "conclusion", "limitations")
SECTION_WORDS = 1500  # each part read, at most
MIN_WORDS = 300  # less than this read: not worth more than the abstract
MAX_BYTES = 25_000_000  # a PDF larger than this isn't read
TIMEOUT = 20.0
AT_ONCE = 4  # downloads at the same time
EUROPE_PMC = "https://www.ebi.ac.uk/europepmc/webservices/rest"
NCBI_EFETCH = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
NCBI_IDCONV = "https://www.ncbi.nlm.nih.gov/pmc/utils/idconv/v1.0/"

logging.getLogger("pypdf").setLevel(logging.ERROR)

# A heading for each wanted part, as papers write them: "1 Introduction", "I.
# INTRODUCTION", "5. Discussion and conclusions", "Limitations of the study".
_KIND = {
    "introduction": r"introduction|background and motivation",
    "discussion": r"discussion",
    "conclusion": r"conclusions?|concluding remarks|summary and conclusions?",
    "limitations": r"limitations?(?: of (?:the|this) (?:study|work))?|threats to validity",
}
_NUMBER = r"(?:(?:\d{1,2}|[IVX]{1,5})(?:\.\d{1,2})*\.?\s+)?"
_HEADING = re.compile(
    r"^\s*" + _NUMBER + r"(?P<name>[A-Za-z][A-Za-z ,&:\-]{2,60}?)\s*\.?\s*$", re.MULTILINE
)
_STOP = re.compile(
    r"^(references|bibliography|acknowledg(e)?ments?|appendix|funding|"
    r"author contributions?|conflicts? of interest|data availability|supplementary)",
    re.I,
)


def _kind(name: str) -> str:
    """Which wanted part a heading starts ("" for another one)."""
    name = re.sub(r"\s+", " ", name).strip().lower()
    for kind, pattern in _KIND.items():
        if re.fullmatch(rf"(?:{pattern})(?: and (?:{'|'.join(_KIND.values())}))?", name):
            return kind
    return ""


def _words(text: str, limit: int = SECTION_WORDS) -> str:
    words = re.sub(r"\s+", " ", text).strip().split(" ")
    return " ".join(words[:limit]) + (" …" if len(words) > limit else "")


def sections_from_text(text: str) -> dict[str, str]:
    """The wanted parts of a paper's plain text (from a PDF or Zotero's index), found
    by their headings: each runs to the next heading-like line that is numbered or
    one of the paper's usual ones, or to the references."""
    heads = []
    for match in _HEADING.finditer(text):
        name = match.group("name").strip()
        line = match.group(0).strip()
        numbered = bool(re.match(r"(?:\d{1,2}|[IVX]{1,5})(?:\.\d{1,2})*\.?\s+[A-Z]", line))
        kind = _kind(name)
        upper = name.isupper() and len(name) > 3
        if kind or _STOP.match(name) or numbered or upper:
            heads.append((match.start(), match.end(), kind, bool(_STOP.match(name))))
    out: dict[str, str] = {}
    for i, (_, end, kind, _stop) in enumerate(heads):
        if not kind or kind in out:
            continue
        stop = heads[i + 1][0] if i + 1 < len(heads) else len(text)
        body = text[end:stop].strip()
        if len(body.split()) >= 40:
            out[kind] = body
    return out


_SEC_TYPE = {
    "intro": "introduction",
    "introduction": "introduction",
    "discussion": "discussion",
    "conclusions": "conclusion",
    "conclusion": "conclusion",
    "limitations": "limitations",
}


def sections_from_jats(xml: str) -> dict[str, str]:
    """The wanted parts of Europe PMC's full-text XML (JATS): each top-level section by
    its title (its sec-type when it has one)."""
    try:
        root = ElementTree.fromstring(xml)
    except ElementTree.ParseError:
        return {}
    body = root.find(".//body")
    if body is None:
        return {}
    out: dict[str, str] = {}
    for sec in body.findall("sec"):
        title = "".join(sec.findtext("title") or "")
        name = re.sub(r"^\s*" + _NUMBER, "", title).strip()
        # Biomedical papers open with "Background"; sec-type names the part too.
        kind = (
            _kind(name)
            or ("introduction" if name.lower() == "background" else "")
            or _SEC_TYPE.get((sec.get("sec-type") or "").lower(), "")
        )
        if not kind or kind in out:
            continue
        paras = [" ".join(p.itertext()) for p in sec.iter("p")]
        text = re.sub(r"\s+", " ", " ".join(paras)).strip()
        if len(text.split()) >= 40:
            out[kind] = text
    return out


_BACK = re.compile(r"^\s*(references|bibliography|notes|works cited)\s*$", re.I | re.M)


def ends_of(text: str) -> dict[str, str]:
    """A paper without the usual headings (older papers, essays): its opening and its
    closing before the references, where the problem and the conclusions usually are;
    nothing when it is too short to have both."""
    back = list(_BACK.finditer(text))
    body = text[: back[-1].start()] if back else text
    words = re.sub(r"\s+", " ", body).strip().split(" ")
    if len(words) < 3 * SECTION_WORDS:
        return {}
    return {
        "beginning": " ".join(words[:SECTION_WORDS]),
        "end": " ".join(words[-SECTION_WORDS:]),
    }


def read_parts(sections: dict[str, str]) -> str:
    """What the model reads: the wanted parts in a paper's order, each cut to
    SECTION_WORDS; "" when too little was found to be worth it."""
    parts = [(k, _words(sections[k])) for k in (*WANTED, "beginning", "end") if sections.get(k)]
    if sum(len(t.split()) for _, t in parts) < MIN_WORDS:
        return ""
    return "\n\n".join(f"{k.capitalize()}: {t}" for k, t in parts)


def pdf_text(data: bytes) -> str:
    """A PDF's text, page after page ("" when it has none: a scan, or not a PDF)."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages[:60])
    except Exception:  # odd PDFs fail in many ways; the abstract is used instead
        return ""


_PDF_META = re.compile(
    r"""<meta[^>]+name=["']citation_pdf_url["'][^>]+content=["']([^"']+)["']""", re.I
)


async def _pdf_at(url: str, client: httpx.AsyncClient) -> str:
    """The text of the PDF at `url`, or of the PDF its landing page names
    (citation_pdf_url, as publishers' pages do); "" when none can be read."""
    for _ in range(2):
        try:
            response = await client.get(url)
        except httpx.HTTPError:
            return ""
        if response.status_code != 200 or len(response.content) > MAX_BYTES:
            return ""
        kind = response.headers.get("content-type", "")
        if "pdf" in kind or response.content[:5] == b"%PDF-":
            return await asyncio.to_thread(pdf_text, response.content)
        found = _PDF_META.search(response.text[:200_000]) if "html" in kind else None
        if not found:
            return ""
        url = str(httpx.URL(str(response.url)).join(found.group(1)))
    return ""


async def _pmcid(item: dict, client: httpx.AsyncClient) -> str:
    """The paper's PubMed Central ID: in its open link, else from Europe PMC by its DOI
    or PubMed ID (a full text it hosts: open access or an author manuscript), else from
    NCBI's ID converter when Europe PMC can't be reached."""
    found_id = re.search(r"\bPMC\d+\b", str((item.get(FOUND) or {}).get("open") or ""))
    if found_id:
        return found_id.group(0)
    doi = str(item.get("DOI") or "").strip()
    pmid = str(item.get("PMID") or "").strip()
    if doi:
        query = f'DOI:"{doi}"'
    elif pmid.isdigit():
        query = f"EXT_ID:{pmid} AND SRC:MED"
    else:
        return ""
    try:
        found = await client.get(
            f"{EUROPE_PMC}/search",
            params={"query": query, "resultType": "lite", "format": "json", "pageSize": 1},
        )
        if found.status_code == 200:
            result = (found.json().get("resultList") or {}).get("result") or []
            first = result[0] if result else {}
            hosted = first.get("isOpenAccess") == "Y" or first.get("inEPMC") == "Y"
            return str(first.get("pmcid") or "") if hosted else ""
    except (httpx.HTTPError, ValueError):
        pass
    try:  # Europe PMC down: NCBI knows the IDs too
        await _ncbi_turn()
        found = await client.get(
            NCBI_IDCONV, params={"ids": doi or pmid, "format": "json", "tool": "sciribe"}
        )
        records = found.json().get("records") or [] if found.status_code == 200 else []
    except (httpx.HTTPError, ValueError):
        return ""
    return str((records[0] if records else {}).get("pmcid") or "")


async def _europe_pmc(item: dict, client: httpx.AsyncClient) -> str:
    """The paper's full text from PubMed Central, as sectioned XML: Europe PMC's, else
    NCBI's (the same article set)."""
    pmcid = await _pmcid(item, client)
    if not pmcid:
        return ""
    for url, params in (
        (f"{EUROPE_PMC}/{pmcid}/fullTextXML", None),
        (NCBI_EFETCH, {"db": "pmc", "id": pmcid.removeprefix("PMC")}),
    ):
        try:
            if params:
                await _ncbi_turn()  # NCBI's few requests a second, shared with PubMed's
            xml = await client.get(url, params=params)
        except httpx.HTTPError:
            continue
        if xml.status_code == 200:
            text = read_parts(sections_from_jats(xml.text))
            if text:
                return text
    return ""


async def _zotero(item: dict, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """The text Zotero indexed from the author's own PDF of the paper, found by its DOI
    or its title; only read, on this computer."""
    base = zotero._url() + "/api/users/0"
    doi = str(item.get("DOI") or "").strip()
    title = str(item.get("title") or "").strip()
    query = doi or title
    if len(query) < 3:
        return ""
    async with httpx.AsyncClient(timeout=zotero.TIMEOUT * 3, transport=transport) as client:
        try:
            found = await client.get(
                f"{base}/items/top",
                params={
                    "q": query,
                    "qmode": "everything" if doi else "titleCreatorYear",
                    "format": "json",
                    "itemType": "-attachment",
                    "limit": 3,
                },
            )
            works = found.json() if found.status_code == 200 else []
            for work in works if isinstance(works, list) else []:
                data = work.get("data") or {}
                same = (doi and str(data.get("DOI") or "").lower() == doi.lower()) or _same_title(
                    str(data.get("title") or ""), title
                )
                if not same or not work.get("key"):
                    continue
                children = await client.get(
                    f"{base}/items/{work['key']}/children", params={"format": "json"}
                )
                kids = children.json() if children.status_code == 200 else []
                for kid in kids if isinstance(kids, list) else []:
                    kdata = kid.get("data") or {}
                    if kdata.get("contentType") != "application/pdf" or not kid.get("key"):
                        continue
                    text = await client.get(f"{base}/items/{kid['key']}/fulltext")
                    if text.status_code != 200:
                        continue
                    content = str((text.json() or {}).get("content") or "")
                    got = read_parts(sections_from_text(content) or ends_of(content))
                    if got:
                        return got
        except (httpx.HTTPError, ValueError):
            return ""
    return ""


def _same_title(a: str, b: str) -> bool:
    norm = lambda t: re.sub(r"[^a-z0-9]+", " ", t.lower()).strip()  # noqa: E731
    return bool(a) and norm(a) == norm(b)


def _client(transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=TIMEOUT,
        follow_redirects=True,
        transport=transport,
    )


def key_of(item: dict) -> str:
    """The paper's key in the session's store of texts read: its DOI, else its title."""
    doi = str(item.get("DOI") or "").strip().lower()
    return doi or re.sub(r"\s+", " ", str(item.get("title") or "")).strip().lower()


async def full_text(
    item: dict,
    *,
    use_zotero: bool,
    client: httpx.AsyncClient,
    zotero_transport: httpx.AsyncBaseTransport | None = None,
) -> tuple[str, str]:
    """The parts to read and where they came from ("zotero", "europepmc", "pdf"), or
    ("", "") when only the abstract can be used. The author's own copy first, then the
    sectioned XML, then the open PDF."""
    if use_zotero:
        text = await _zotero(item, zotero_transport)
        if text:
            return text, "zotero"
    text = await _europe_pmc(item, client)
    if text:
        return text, "europepmc"
    url = str((item.get(FOUND) or {}).get("open") or "")
    if url.startswith(("https://", "http://")):
        raw = await _pdf_at(url, client)
        text = read_parts(sections_from_text(raw) or ends_of(raw))
        if text:
            return text, "pdf"
    return "", ""


async def read_full_texts(
    items: list[dict],
    store: dict[str, tuple[str, str]],
    *,
    use_zotero: bool,
    progress: Callable[[int, int], None] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    zotero_transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    """Each paper's full text read (AT_ONCE at a time) into `store` (key_of → (text,
    source)); papers already there (this session) aren't read again."""
    todo = list({key_of(i): i for i in items if key_of(i) and key_of(i) not in store}.values())
    done = 0
    gate = asyncio.Semaphore(AT_ONCE)
    if progress:
        progress(0, len(todo))
    async with _client(transport) as client:

        async def one(item: dict) -> None:
            nonlocal done
            async with gate:
                try:
                    store[key_of(item)] = await full_text(
                        item,
                        use_zotero=use_zotero,
                        client=client,
                        zotero_transport=zotero_transport,
                    )
                except Exception:  # a site's odd answer: the abstract is used
                    logging.getLogger(__name__).exception("Full text not read")
                    store[key_of(item)] = ("", "")
            done += 1
            if progress:
                progress(done, len(todo))

        await asyncio.gather(*(one(i) for i in todo))
