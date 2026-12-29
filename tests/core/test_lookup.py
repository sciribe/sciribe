import asyncio
import json
from pathlib import Path

import httpx

from sciribe.core.citations.lookup import (
    OFFLINE,
    USER_AGENT,
    _ranked,
    find_dois,
    find_pubmed_ids,
    look_up,
    to_csl,
)
from sciribe.core.citations.pdf_reference import pdf_query
from sciribe.core.citations.references import is_entries, merge

DATA = Path(__file__).parent / "data"
DOI_JSON = json.loads((DATA / "doi_granovetter.json").read_text("utf-8"))
SEARCH_JSON = json.loads((DATA / "crossref_search.json").read_text("utf-8"))


def run(text: str, handler) -> object:
    return asyncio.run(look_up(text, httpx.MockTransport(handler)))


def test_dois_are_found_wherever_they_are_written() -> None:
    assert find_dois("10.1086/225469") == ["10.1086/225469"]
    assert find_dois("https://doi.org/10.1086/225469.") == ["10.1086/225469"]
    assert find_dois("doi:10.48550/arXiv.1706.03762 and 10.1086/225469, 10.1086/225469") == [
        "10.48550/arXiv.1706.03762",
        "10.1086/225469",
    ]
    assert find_dois("Smith (2021). Deep roots. Plant Science, 12, 1-10.") == []
    assert find_dois("arXiv:1706.03762v5, https://arxiv.org/abs/2301.00001") == [
        "10.48550/arXiv.1706.03762",
        "10.48550/arXiv.2301.00001",
    ]


def test_entries_are_told_from_what_is_looked_up() -> None:
    assert is_entries("@article{a, title={A}}")
    assert is_entries("TY  - JOUR\nTI  - A\nER  - ")
    assert is_entries("%0 Journal Article\n%T A")
    assert is_entries('[{"id": "a"}]')
    assert not is_entries("10.1086/225469")
    assert not is_entries("Granovetter, M. (1973). The strength of weak ties. AJS, 78, 1360.")
    assert not is_entries("Write to me@example.org about it")


def test_a_crossref_work_becomes_a_reference() -> None:
    item = to_csl(DOI_JSON)
    assert item["type"] == "article-journal"
    assert item["title"] == "The Strength of Weak Ties"
    assert item["author"] == [{"family": "Granovetter", "given": "Mark S."}]
    assert item["container-title"] == "American Journal of Sociology"
    assert item["issued"] == {"date-parts": [[1973, 5]]}
    assert (item["volume"], item["issue"], item["page"]) == ("78", "6", "1360-1380")
    assert item["DOI"] == "10.1086/225469"
    marked = to_csl({"type": "book-chapter", "title": ["On <i>E. coli</i>  growth"]})
    assert (marked["type"], marked["title"]) == ("chapter", "On E. coli growth")
    assert to_csl({"title": "A", "subtitle": ["B"]})["title"] == "A: B"


def test_a_doi_is_looked_up_at_doi_org_as_csl_json() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=DOI_JSON)

    found = run("see https://doi.org/10.1086/225469", handler)
    assert [i["title"] for i in found.items] == ["The Strength of Weak Ties"]
    assert not found.searched and not found.problem
    assert str(seen[0].url) == "https://doi.org/10.1086/225469"
    assert seen[0].headers["accept"] == "application/vnd.citationstyles.csl+json"
    assert seen[0].headers["user-agent"] == USER_AGENT  # names Sciribe only
    refs, added, _ = merge([], found.items)
    assert (added, refs[0]["id"]) == (1, "granovetter1973strength")


def test_an_unknown_doi_says_so() -> None:
    found = run("10.9999/nothing", lambda r: httpx.Response(404))
    assert (
        found.items == [] and found.problem == "Sciribe found no paper for the DOI 10.9999/nothing."
    )


def test_a_written_reference_is_searched_in_crossref() -> None:
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json=SEARCH_JSON)

    found = run("Granovetter, M. (1973). The strength of weak ties.\nAJS, 78(6)", handler)
    assert found.searched and len(found.items) == 2  # the 2003 reprint is the same work
    assert found.items[0]["DOI"] == "10.1086/225469"
    assert seen[0].url.host == "api.crossref.org"
    assert seen[0].url.params["query.bibliographic"].startswith("Granovetter, M. (1973). The")


def test_without_the_internet_it_says_so() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no network", request=request)

    assert run("10.1086/225469", handler).problem == OFFLINE
    assert run("The strength of weak ties", handler).problem == OFFLINE


def test_reprints_give_way_to_the_original_and_a_named_author_counts() -> None:
    def work(title, family, year, score, cites, doi):
        return {
            "title": [title],
            "author": [{"family": family}],
            "issued": {"date-parts": [[year]]},
            "score": score,
            "is-referenced-by-count": cites,
            "DOI": doi,
        }

    works = [
        work("The Strength of Weak Ties", "Granovetter", 2003, 47.3, 16, "reader"),
        work("Strength of weak ties", "Someone", 2011, 46.0, 0, "encyclopedia"),
        work("33. The Strength of Weak Ties", "Granovetter", 2009, 42.0, 1, "chapter"),
        work("“The Strength of Weak Ties”", "Granovetter", 1973, 38.8, 28114, "original"),
    ]
    ranked = _ranked(works, "Granovetter The strength of weak ties")
    # the same title is one work, shown as its original, ahead of a better-scored other
    assert [w["DOI"] for w in ranked] == ["original", "encyclopedia"]


def test_a_broken_reply_from_crossref_is_not_called_offline() -> None:
    found = run("The strength of weak ties", lambda r: httpx.Response(200, text=""))
    assert found.problem == "Crossref can't search now. Try again in a moment."


def test_pubmed_ids_are_found_and_a_number_alone_is_one() -> None:
    assert find_pubmed_ids("31452104") == [("pubmed", "31452104")]
    assert find_pubmed_ids("PMID: 31452104 and PMC6716245") == [
        ("pubmed", "31452104"),
        ("pmc", "6716245"),
    ]
    assert find_pubmed_ids("https://pubmed.ncbi.nlm.nih.gov/31452104/") == [("pubmed", "31452104")]
    assert find_pubmed_ids("Deep roots in 2021") == []


def test_a_pubmed_id_is_looked_up_at_ncbi_sending_only_the_id() -> None:
    asked = []

    def handler(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if request.url.params["id"] == "1":
            return httpx.Response(200, json=[])
        work = {"id": "pmid:31452104", "title": "Molegro <i>Virtual</i> Docker", "PMID": "31452104",
                "author": [{"family": "de Azevedo", "given": "Walter", "suffix": "Jr"}],
                "type": "article-journal", "issued": {"date-parts": [[2019]]}}  # fmt: skip
        return httpx.Response(200, json=work)

    found = run("PMID 31452104", handler)
    assert asked == ["https://api.ncbi.nlm.nih.gov/lit/ctxp/v1/pubmed/?format=csl&id=31452104"]
    item = found.items[0]
    assert (item["title"], item["PMID"], item["author"][0]["suffix"]) == (
        "Molegro Virtual Docker",
        "31452104",
        "Jr",
    )
    assert run("1", handler).problem == "PubMed has no paper for 1."


def test_titles_lose_markup_but_not_a_less_than_sign() -> None:
    work = {"title": ["Higgs with m<sub>H</sub> < 130 GeV in H --&amp;gt; WW"]}
    assert to_csl(work)["title"] == "Higgs with mH < 130 GeV in H --> WW"


def _pdf(lines: list[tuple[int, str]], title: str = "") -> bytes:
    """A one-page PDF with lines of text at font sizes, and a title in its details."""
    stream = "BT " + " ".join(
        f"/F1 {size} Tf 50 {700 - 40 * i} Td ({text}) Tj" for i, (size, text) in enumerate(lines)
    ) + " ET"  # fmt: skip
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        " /Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Title ({title}) >>",
    ]
    out = "%PDF-1.4\n"
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{body}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R /Info 6 0 R >>\n"
    out += f"startxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")


def test_a_pdf_gives_its_doi_else_its_title(tmp_path) -> None:
    doi = tmp_path / "doi.pdf"
    doi.write_bytes(_pdf([(20, "Deep Roots in Dry Soil"), (9, "doi: 10.1000/xyz.12.")]))
    assert pdf_query(doi) == "10.1000/xyz.12"
    big = tmp_path / "title.pdf"
    big.write_bytes(
        _pdf([(9, "Plant Science 12"), (20, "Deep Roots in Dry Soil"), (9, "Abstract")])
    )
    assert pdf_query(big) == "Deep Roots in Dry Soil Abstract"  # with the line after it
    named = tmp_path / "named.pdf"
    named.write_bytes(_pdf([(20, "Big Words"), (9, "Ann Lee")], title="Deep Roots in Dry Soil"))
    assert pdf_query(named) == "Deep Roots in Dry Soil"  # the title in its details
    tool = tmp_path / "tool.pdf"
    tool.write_bytes(
        _pdf([(20, "Deep Roots in Dry Soil"), (9, "Ann Lee")], title="Microsoft Word - draft.docx")
    )
    assert pdf_query(tool) == "Deep Roots in Dry Soil Ann Lee"
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a pdf")
    assert pdf_query(broken) is None
