"""Verification (step 7b-1), against a fake network."""

import asyncio
from datetime import UTC, datetime, timedelta

import httpx

from sciribe.core.citations import verify as v

WEAK = {
    "title": "The Strength of Weak Ties",
    "author": [{"family": "Granovetter", "given": "Mark S."}],
    "issued": {"date-parts": [[1973]]},
}
ARXIV_WITHDRAWN = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
<entry><id>http://arxiv.org/abs/0910.4008v2</id>
<title>Characterising weakly almost periodic functionals</title>
<summary>This paper has been withdrawn, as it should not have been a new submission.</summary>
<author><name>Matthew Daws</name></author><arxiv:comment>Withdrawn</arxiv:comment>
</entry></feed>"""
ARXIV_UNKNOWN = """<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/api/errors#x</id>
<title>Error</title></entry></feed>"""


def run(key, handler):
    return asyncio.run(v.fetch(key, httpx.MockTransport(handler)))


def test_ids():
    assert v.ident({"DOI": "https://doi.org/10.1086/225469"}) == "doi:10.1086/225469"
    assert v.ident({"DOI": "10.48550/arXiv.1706.03762"}) == "arxiv:1706.03762"
    assert v.ident({"number": "arXiv:1706.03762v5"}) == "arxiv:1706.03762"
    assert v.ident({"URL": "https://arxiv.org/abs/hep-th/9901001"}) == "arxiv:hep-th/9901001"
    bib = "@misc{x, eprint = {2101.00001}, archivePrefix = {arXiv}}"
    assert v.ident({"custom": {"bibtex": bib}}) == "arxiv:2101.00001"
    assert v.ident({"PMID": "33301246"}) == "pmid:33301246"
    assert v.ident({"title": "A book"}) == ""
    assert v.id_name("arxiv:1") == "arXiv ID"


def test_crossref_record_with_retraction():
    work = dict(
        title=["RETRACTED: Ileal-lymphoid-nodular hyperplasia"],
        author=[{"family": "Wakefield", "given": "AJ"}],
        **{"updated-by": [{"type": "retraction", "updated": {"date-parts": [[2010, 2, 6]]}}]},
    )

    def handler(request):
        assert request.url.host == "api.crossref.org"
        assert "mailto:hello@sciribe.org" in request.headers["user-agent"]
        return httpx.Response(200, json={"message": work})

    record = run("doi:10.1016/s0140-6736(97)11096-0", handler)
    assert record.found and record.source == "Crossref" and record.retracted == 2010
    item = {"title": "Ileal-lymphoid-nodular hyperplasia", "author": [{"family": "Wakefield"}]}
    assert v.mark(item, record).state == "verified"  # the RETRACTED: mark is no difference


def test_unknown_doi_asks_doi_org_then_not_found():
    asked = []

    def handler(request):
        asked.append(request.url.host)
        return httpx.Response(404)

    record = run("doi:10.1086/not-real", handler)
    assert asked == ["api.crossref.org", "doi.org"]
    assert not record.found and v.mark({}, record).state == "not-found"


def test_busy_or_offline_marks_nothing():
    assert run("doi:10.1/x", lambda r: httpx.Response(503)) is None

    def offline(request):
        raise httpx.ConnectError("no network")

    assert run("arxiv:1706.03762", offline) is None


def test_arxiv_withdrawn_and_unknown():
    record = run("arxiv:0910.4008", lambda r: httpx.Response(200, text=ARXIV_WITHDRAWN))
    assert record.found and record.withdrawn.startswith("This paper has been withdrawn")
    assert record.author == [{"family": "Daws", "given": "Matthew"}]
    unknown = run("arxiv:9999.99999", lambda r: httpx.Response(200, text=ARXIV_UNKNOWN))
    assert not unknown.found


def test_differences_and_keep_mine():
    record = v.Record(
        "doi:10.1086/225469", "Crossref", True, title=WEAK["title"], author=WEAK["author"]
    )
    assert v.mark(dict(WEAK, title="the strength of weak ties."), record).state == "verified"
    assert (
        v.mark(dict(WEAK, title="The Strength of Weak Ties: A Network Theory"), record).state
        == "verified"
    )
    assert v.mark(dict(WEAK, author=[]), record).state == "verified"  # missing: no mismatch
    wrong = dict(WEAK, title="Weak links in networks", author=[{"family": "Smith"}])
    found = v.mark(wrong, record)
    assert found.state == "differs" and [d[0] for d in found.differs] == ["Title", "First author"]
    assert v.mark(wrong, record, kept=v.fingerprint(wrong)).state == "kept"
    assert (
        v.mark(dict(wrong, title="Changed again"), record, kept=v.fingerprint(wrong)).state
        == "differs"
    )
    used = v.using_source(dict(wrong, custom={"bibtex": "@article{x}"}), record)
    assert (
        used["title"] == WEAK["title"] and used["author"] == WEAK["author"] and "custom" not in used
    )


def test_kept_for_a_week_and_no_longer_found(tmp_path):
    path = tmp_path / "verified.json"
    cache = v.Verified(path)
    cache.put(v.Record("doi:10.1/x", "Crossref", True, title="T"))
    assert v.Verified(path).fresh("doi:10.1/x")
    later = datetime.now(UTC) + timedelta(days=8)
    assert not v.Verified(path).fresh("doi:10.1/x", now=later)
    first = cache.get("doi:10.1/x").last_found
    cache.put(v.Record("doi:10.1/x", "Crossref", False))
    again = v.Verified(path).get("doi:10.1/x")
    assert again.last_found == first and v.mark({}, again).state == "gone"
    cache.keep("doi:10.1/x", WEAK)
    assert v.Verified(path).kept["doi:10.1/x"] == v.fingerprint(WEAK)


def test_turned_bad_for_the_notice():
    good = v.Record("doi:10.1/x", "Crossref", True)
    assert v.turned_bad(None, v.Record("doi:10.1/x", "Crossref", True, retracted=2020)) == ""
    assert (
        v.turned_bad(good, v.Record("doi:10.1/x", "Crossref", True, retracted=2020)) == "retracted"
    )
    assert (
        v.turned_bad(good, v.Record("arxiv:1", "arXiv", True, withdrawn="Withdrawn")) == "withdrawn"
    )
    assert v.turned_bad(good, v.Record("doi:10.1/x", "doi.org", False)) == "gone"
    retracted = v.Record("doi:10.1/x", "Crossref", True, retracted=2020)
    assert v.turned_bad(retracted, retracted) == ""  # said once


def test_published_version_from_crossref():
    work = {
        "title": ["A preprint"],
        "relation": {"is-preprint-of": [{"id-type": "doi", "id": "10.1038/S41586-1"}]},
    }
    record = run("doi:10.1101/2020.1", lambda r: httpx.Response(200, json={"message": work}))
    assert record.published == "10.1038/s41586-1"
    assert v.published_doi({"DOI": "10.1101/2020.1"}, record) == "10.1038/s41586-1"
    assert v.published_doi({"DOI": "10.1038/s41586-1"}, record) == ""  # it is already


def test_short_title_with_a_subtitle():
    assert v.same_title("Bowling Alone", "Bowling alone: the collapse and revival")
    assert not v.same_title("Bowling Alone", "Bowling together: a study")
