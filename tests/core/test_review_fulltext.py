import asyncio
import json

import httpx

from sciribe.core.citations.literature import FOUND
from sciribe.core.review import fulltext as ft

WORDS = " ".join(["word"] * 200)

PAPER = f"""A Study of Things
Jane Smith
Abstract
We study things.
1 Introduction
Things matter because {WORDS}.
2 Related Work
Others did {WORDS}.
3 Methods
We did it this way.
5. Discussion and Conclusions
The results show {WORDS}.
Limitations of the study
Only one site was used {WORDS}.
References
[1] A. Author. Something. 2020.
"""


def test_sections_found_by_their_headings():
    parts = ft.sections_from_text(PAPER)
    assert set(parts) == {"introduction", "discussion", "limitations"}
    assert (
        parts["introduction"].startswith("Things matter")
        and "Others did" not in parts["introduction"]
    )
    assert "[1] A. Author" not in parts["limitations"]
    text = ft.read_parts(parts)
    assert text.startswith("Introduction: Things matter") and "Limitations: Only one site" in text
    assert ft.read_parts({"introduction": "Too short."}) == ""


def test_upper_case_headings():
    parts = ft.sections_from_text(
        f"I. INTRODUCTION\nWe begin {WORDS}.\nII. SYSTEM MODEL\nThe model.\n"
        f"VI. CONCLUSION\nWe end {WORDS}.\n"
    )
    assert set(parts) == {"introduction", "conclusion"} and "The model" not in parts["introduction"]


def test_jats_sections():
    xml = f"""<article><body>
      <sec sec-type="intro"><title>Background</title><p>Why {WORDS}</p></sec>
      <sec><title>2. Methods</title><p>How.</p></sec>
      <sec><title>Discussion</title><p>So {WORDS}</p>
        <sec><title>Limits</title><p>But.</p></sec></sec>
    </body></article>"""
    parts = ft.sections_from_jats(xml)
    assert set(parts) == {"introduction", "discussion"} and parts["discussion"].endswith("But.")


def item(**kw):
    return {"title": "A Study of Things", "DOI": "10.1/abc", FOUND: {}, **kw}


def test_europe_pmc_then_the_open_pdf(monkeypatch):
    xml = (
        f"<article><body><sec><title>Introduction</title><p>{WORDS}</p></sec>"
        f"<sec><title>Conclusion</title><p>{WORDS}</p></sec></body></article>"
    )
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if "europepmc" in request.url.path and request.url.path.endswith("/search"):
            ok = "10.1/abc" in request.url.params["query"]
            result = [{"pmcid": "PMC1", "isOpenAccess": "Y"}] if ok else []
            return httpx.Response(200, json={"resultList": {"result": result}})
        if request.url.path.endswith("/PMC1/fullTextXML"):
            return httpx.Response(200, text=xml)
        if request.url.host == "publisher.example" and request.url.path == "/landing":
            html = '<html><meta name="citation_pdf_url" content="/paper.pdf"></html>'
            return httpx.Response(200, text=html, headers={"content-type": "text/html"})
        if request.url.path == "/paper.pdf":
            return httpx.Response(
                200, content=b"%PDF-1.4 fake", headers={"content-type": "application/pdf"}
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    store: dict = {}
    other = item(DOI="10.1/xyz", title="Another One")
    other[FOUND] = {"open": "https://publisher.example/landing"}
    monkeypatch.setattr(ft, "pdf_text", lambda data: PAPER)  # as pypdf would give it
    asyncio.run(
        ft.read_full_texts([item(), other, item()], store, use_zotero=False, transport=transport)
    )
    assert store["10.1/abc"][1] == "europepmc" and store["10.1/abc"][0].startswith("Introduction:")
    assert store["10.1/xyz"][1] == "pdf" and "Discussion:" in store["10.1/xyz"][0]
    assert sum("fullTextXML" in u for u in seen) == 1  # the same paper read once


def test_zotero_copy_first():
    content = PAPER

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/items/top"):
            return httpx.Response(
                200, json=[{"key": "P1", "data": {"title": "A Study of Things", "DOI": "10.1/ABC"}}]
            )
        if path.endswith("/items/P1/children"):
            return httpx.Response(
                200,
                json=[
                    {"key": "N1", "data": {"contentType": "text/html"}},
                    {"key": "A1", "data": {"contentType": "application/pdf"}},
                ],
            )
        if path.endswith("/items/A1/fulltext"):
            return httpx.Response(200, text=json.dumps({"content": content}))
        return httpx.Response(404)

    async def run():
        async with ft._client(httpx.MockTransport(lambda r: httpx.Response(404))) as client:
            return await ft.full_text(
                item(),
                use_zotero=True,
                client=client,
                zotero_transport=httpx.MockTransport(handler),
            )

    text, source = asyncio.run(run())
    assert source == "zotero" and text.startswith("Introduction: Things matter")
