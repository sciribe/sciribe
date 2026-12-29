"""One search over the literature (PLAN.md §3, step 7a), with a fake network: the
sources asked together, one paper from several, OpenAlex's details by DOI, its daily
limit, a slow or busy source gone on without, and the retry without a name."""

import asyncio
import json

import httpx
import pytest

from sciribe.core.citations import literature as lit


@pytest.fixture(autouse=True)
def openalex_key():
    """OpenAlex is asked only with the user's key (step 8c-2c): these tests have one."""
    lit.set_openalex_key("test-key")
    yield
    lit.set_openalex_key("")


WEAK_TIES = {
    "DOI": "10.1086/225469",
    "type": "journal-article",
    "title": ["The Strength of Weak Ties"],
    "author": [{"family": "Granovetter", "given": "Mark S."}],
    "container-title": ["American Journal of Sociology"],
    "issued": {"date-parts": [[1973, 5]]},
    "is-referenced-by-count": 50000,
}
OA_WEAK_TIES = {
    "id": "https://openalex.org/W1",
    "doi": "https://doi.org/10.1086/225469",
    "title": "The Strength of Weak Ties",
    "type": "article",
    "publication_date": "1973-05-01",
    "authorships": [{"author": {"display_name": "Mark Granovetter"}}],
    "primary_location": {"source": {"display_name": "American Journal of Sociology"}},
    "biblio": {"volume": "78", "issue": "6", "first_page": "1360", "last_page": "1380"},
    "cited_by_count": 55877,
    "is_retracted": False,
    "open_access": {"is_oa": True, "oa_url": "https://example.org/free.pdf"},
    "abstract_inverted_index": {"Analysis": [0], "of": [1], "ties": [2]},
    "ids": {"pmid": "https://pubmed.ncbi.nlm.nih.gov/123"},
}
ATTENTION = {
    "id": "https://openalex.org/W2",
    "doi": "https://doi.org/10.48550/arxiv.1706.03762",
    "title": "Attention Is All You Need",
    "type": "conference-paper",
    "publication_date": "2017-06-12",
    "authorships": [{"author": {"display_name": "Ashish Vaswani"}}],
    "cited_by_count": 132594,
    "is_retracted": False,
    "open_access": {"is_oa": True, "oa_url": "https://arxiv.org/pdf/1706.03762"},
}
REPRINT = {
    "DOI": "10.1201/reprint",
    "type": "book-chapter",
    "title": ["Attention Is All You Need"],
    "author": [{"family": "Bishop", "given": "A."}],
    "issued": {"date-parts": [[2025]]},
}
ARXIV_FEED = """<?xml version='1.0' encoding='UTF-8'?>
<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
  <entry>
    <id>http://arxiv.org/abs/2101.00001v2</id>
    <title>The Strength of
      Weak Ties</title>
    <summary>A preprint of it.</summary>
    <published>1973-01-01T00:00:00Z</published>
    <author><name>Mark Granovetter</name></author>
  </entry>
</feed>"""


def network(asked: list[str], *, openalex=200, arxiv=200, s2=429, crossref=(WEAK_TIES,)):
    def answer(request: httpx.Request) -> httpx.Response:
        url = request.url
        asked.append(f"{url.host}{url.path}?{url.query.decode()}")
        assert request.headers["User-Agent"].startswith("Sciribe/")
        if url.host == "api.crossref.org":
            return httpx.Response(200, json={"message": {"items": list(crossref)}})
        if url.host == "api.openalex.org":
            if openalex != 200:
                return httpx.Response(openalex)
            params = dict(url.params)
            if "filter" in params:
                works = [OA_WEAK_TIES] if "225469" in params["filter"] else []
            elif "vaswani" in params.get("search", "").lower():
                works = []  # a name hides the paper from OpenAlex's search
            elif "attention" in params.get("search", "").lower():
                works = [ATTENTION]
            else:
                works = []
            return httpx.Response(200, json={"results": works})
        if url.host == "export.arxiv.org":
            return httpx.Response(arxiv, text=ARXIV_FEED if arxiv == 200 else "Rate exceeded.")
        if url.host == "eutils.ncbi.nlm.nih.gov":
            return httpx.Response(200, json={"esearchresult": {"idlist": []}})
        if url.host == "api.semanticscholar.org":
            return httpx.Response(s2, json={"message": "Too Many Requests"})
        if url.host == "doi.org":
            return httpx.Response(200, json=WEAK_TIES)
        return httpx.Response(404)

    return httpx.MockTransport(answer)


def test_one_paper_from_several_sources_with_openalex_details():
    asked: list[str] = []
    found = asyncio.run(lit.search("Granovetter weak ties", transport=network(asked)))
    hosts = {a.split("/")[0] for a in asked}
    assert {"api.crossref.org", "api.openalex.org", "export.arxiv.org"} <= hosts
    assert len(found.items) == 1  # Crossref's, OpenAlex's and arXiv's preprint: one paper
    paper = found.items[0]
    about = paper[lit.FOUND]
    assert paper["DOI"] == "10.1086/225469"  # the published version's, not the preprint's
    assert paper["container-title"] == "American Journal of Sociology"
    assert set(about["sources"]) == {"Crossref", "OpenAlex", "arXiv"}
    assert about["cited"] == 55877
    assert about["abstract"] == "Analysis of ties"
    assert about["open"] == "https://example.org/free.pdf"
    assert not about["preprint"] and not about["retracted"]
    assert lit.FOUND not in lit.plain(paper)
    assert found.problem == ""  # Semantic Scholar busy: quietly none


def test_details_by_doi_in_one_cheap_request():
    asked: list[str] = []
    asyncio.run(lit.search("weak ties", {"openalex"}, transport=network(asked)))
    filters = [a for a in asked if "filter=doi" in a]
    assert len(filters) <= 1


def test_the_daily_limit_is_said_and_the_others_go_on():
    found = asyncio.run(lit.search("weak ties", transport=network([], openalex=429)))
    assert found.items and found.items[0]["DOI"] == "10.1086/225469"
    assert "You used all of today's OpenAlex searches. They come back at" in found.problem
    assert found.used_up  # the citing actions and Add reference decide what to do with it


def test_switched_off_sources_are_not_asked():
    asked: list[str] = []
    asyncio.run(lit.search("weak ties", frozenset(), transport=network(asked)))
    assert {a.split("/")[0] for a in asked} == {"api.crossref.org"}


def test_a_name_hiding_the_paper_is_searched_again_without_it():
    asked: list[str] = []
    found = asyncio.run(
        lit.search(
            "Attention is all you need Vaswani",
            transport=network(asked, crossref=(REPRINT,), arxiv=429),
        )
    )
    searches = [a for a in asked if "api.openalex.org" in a and "search=" in a]
    assert len(searches) == 2 and "vaswani" not in searches[1].lower()
    first = found.items[0]
    assert lit._year(first) == 2017 and first[lit.FOUND]["cited"] == 132594


def test_nothing_found_and_offline():
    found = asyncio.run(lit.search("zzz qqq", transport=network([], crossref=(), arxiv=429)))
    assert not found.items and found.problem

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no network")

    found = asyncio.run(lit.search("weak ties", transport=httpx.MockTransport(down)))
    assert found.problem == lit.OFFLINE


def test_a_doi_is_exact_with_openalex_details():
    asked: list[str] = []
    found = asyncio.run(lit.find("doi:10.1086/225469", transport=network(asked)))
    assert [i["DOI"] for i in found.items] == ["10.1086/225469"]
    assert found.items[0][lit.FOUND]["cited"] == 55877
    assert not any("crossref" in a for a in asked)  # no search, the DOI looked up


def test_ranking_and_same_paper():
    weak = {"title": "The Strength of Weak Ties", "author": [{"family": "Granovetter"}]}
    other = {"title": "Ties that bind in networks"}
    ranked = lit.rank([other, weak], "Granovetter weak ties")
    assert ranked[0] is weak
    preprint = dict(weak, DOI="10.48550/arXiv.1", issued={"date-parts": [[1972]]})
    published = dict(weak, DOI="10.1086/225469", issued={"date-parts": [[1973]]})
    assert lit.same_paper(preprint, published)
    assert not lit.same_paper(dict(preprint, issued={"date-parts": [[1990]]}), published)
    assert not lit.same_paper({"title": "Short"}, {"title": "Short"})  # too short to tell


def test_records_with_gaps_come_later():
    bare = {"title": "The Strength of Weak Ties"}
    full = {
        "title": "The Strength of Weak Ties",
        "author": [{"family": "Granovetter"}],
        "issued": {"date-parts": [[1973]]},
        "container-title": "American Journal of Sociology",
        lit.FOUND: {"abstract": "Analysis of social networks…"},
    }
    assert lit.gaps(full) == 0 and lit.gaps(bare) == pytest.approx(0.13)
    assert lit.rank([bare, full], "strength of weak ties")[0] is full
    # A gap never outweighs a word typed: the better match stays first.
    other = dict(full, title="Weak ties at work")
    assert lit.rank([other, bare], "strength of weak ties")[0] is bare


def test_reset_time():
    assert len(lit.limit_reset_text()) == 5


def test_fill_in_only_what_is_missing():
    have = {"id": "gran73", "title": "The Strength of Weak Ties", "volume": "78"}
    found = {"id": "x", "title": "Other", "volume": "99", "page": "1360–1380", "DOI": "10.1086/1"}
    assert lit.fill_in(have, found) == {"id": "gran73", "page": "1360–1380", "DOI": "10.1086/1"}
    assert lit.fill_in(dict(have, page="1", DOI="d"), found) == {}


def test_openalex_abstract_and_names():
    hit = lit.from_openalex(json.loads(json.dumps(OA_WEAK_TIES)))
    assert hit.item["author"] == [{"family": "Granovetter", "given": "Mark"}]
    assert hit.item["page"] == "1360–1380" and hit.item["PMID"] == "123"


def test_a_topic_search_asks_for_more_and_not_for_a_reference():
    # Step 8c-2b: papers on a claim's topic, more asked of each source; Crossref not
    # asked for a topic (increment 2: no abstracts, and nothing OpenAlex didn't find);
    # the Add box's search as before.
    asked: list[str] = []
    found = asyncio.run(lit.find_on_topic("Attention Vaswani", transport=network(asked, s2=200)))
    assert not any(a.startswith("api.crossref.org") for a in asked)
    assert any("per_page=25" in a for a in asked if a.startswith("api.openalex.org/works?search"))
    assert any("limit=10" in a for a in asked if a.startswith("api.semanticscholar.org"))
    searches = [a for a in asked if a.startswith("api.openalex.org/works?search")]
    assert len(searches) == 1  # no second try without the name: a topic, not a title
    assert found.items
    asked.clear()
    asyncio.run(lit.search("weak ties", transport=network(asked)))
    assert any("query.bibliographic" in a for a in asked)
    assert any("per_page=10" in a for a in asked if a.startswith("api.openalex.org/works?search"))


def test_a_topic_search_reads_pubmeds_abstracts_in_one_request():
    asked: list[str] = []
    xml = (
        "<PubmedArticleSet><PubmedArticle><MedlineCitation><PMID>111</PMID><Article>"
        "<Abstract><AbstractText Label='AIM'>Ties <i>matter</i>.</AbstractText>"
        "<AbstractText>They bridge.</AbstractText></Abstract></Article></MedlineCitation>"
        "</PubmedArticle></PubmedArticleSet>"
    )

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(request.url.path)
        if request.url.path.endswith("esearch.fcgi"):
            return httpx.Response(200, json={"esearchresult": {"idlist": ["111"]}})
        if request.url.path.endswith("efetch.fcgi"):
            return httpx.Response(200, text=xml)
        if "ctxp" in request.url.path:
            return httpx.Response(
                200, json=[{"id": "pmid:111", "title": "Weak ties", "PMID": "111"}]
            )
        return httpx.Response(200, json={"message": {"items": []}})

    found = asyncio.run(lit.find_on_topic("weak ties", {"pubmed"}, httpx.MockTransport(answer)))
    assert found.items[0][lit.FOUND]["abstract"] == "Ties matter. They bridge."
    assert sum(p.endswith("efetch.fcgi") for p in asked) == 1


def test_without_a_key_openalex_is_not_asked_and_with_one_the_key_is_sent():
    # Step 8c-2c: no keyless use (it is metered per network address, shared).
    asked: list[str] = []
    lit.set_openalex_key("")
    found = asyncio.run(lit.search("weak ties", transport=network(asked)))
    assert not any(a.startswith("api.openalex.org") for a in asked)
    assert found.items  # Crossref and the others go on
    asked.clear()
    lit.set_openalex_key("my-key")
    asyncio.run(lit.search("weak ties", transport=network(asked)))
    openalex = [a for a in asked if a.startswith("api.openalex.org")]
    assert openalex and all("api_key=my-key" in a for a in openalex)
    assert not any("api_key" in a for a in asked if not a.startswith("api.openalex.org"))


def test_the_days_searches_left_come_from_openalexs_answers():
    def answer(request: httpx.Request) -> httpx.Response:
        headers = {"x-ratelimit-limit-usd": "1", "x-ratelimit-remaining-usd": "0.998"}
        if request.url.host == "api.openalex.org":
            return httpx.Response(200, json={"results": []}, headers=headers)
        return httpx.Response(200, json={"message": {"items": []}})

    assert lit.ALLOWANCE.searches() is None  # nothing said yet for this key
    asyncio.run(lit.search("weak ties", {"openalex"}, httpx.MockTransport(answer)))
    assert lit.ALLOWANCE.searches() == (998, 1000)
    lit.set_openalex_key("another-key")  # another key: its allowance not known yet
    assert lit.ALLOWANCE.searches() is None


def test_a_key_is_checked_with_one_free_request():
    asked: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        asked.append(str(request.url))
        if request.url.params.get("api_key") == "invalid-test-key":
            return httpx.Response(401, json={"error": "Invalid or missing API key"})
        return httpx.Response(
            200,
            json={"id": "W2741809807"},
            headers={"x-ratelimit-limit-usd": "1", "x-ratelimit-remaining-usd": "1"},
        )

    assert (
        asyncio.run(lit.check_openalex_key("invalid-test-key", httpx.MockTransport(answer)))
        == "refused"
    )
    assert asyncio.run(lit.check_openalex_key(" good-key ", httpx.MockTransport(answer))) == "ok"
    assert "/works/W2741809807" in asked[-1] and "api_key=good-key" in asked[-1]
    assert lit.openalex_key() == "good-key" and lit.ALLOWANCE.searches() == (1000, 1000)

    def down(request):
        raise httpx.ConnectError("no network")

    assert asyncio.run(lit.check_openalex_key("good-key", httpx.MockTransport(down))) == "offline"


def test_used_up_is_counted_and_searches_back_are_told():
    """Decided 2026-12-19: a 429 counts as used up (a run that sees one is discarded);
    the first answer with searches left tells the app (its setting goes back on)."""
    back: list[int] = []
    lit._searches_back.append(lambda: back.append(1))
    try:
        before = lit.ALLOWANCE.refused
        asyncio.run(lit.search("weak ties", transport=network([], openalex=429)))
        assert lit.ALLOWANCE.refused > before and lit.ALLOWANCE.used_up()
        assert not back

        def answer(request: httpx.Request) -> httpx.Response:
            headers = {"x-ratelimit-limit-usd": "1", "x-ratelimit-remaining-usd": "1"}
            return httpx.Response(200, json={"id": "W2741809807"}, headers=headers)

        state = asyncio.run(lit.check_openalex_key("test-key", httpx.MockTransport(answer)))
        assert state == "ok" and back == [1] and not lit.ALLOWANCE.used_up()
    finally:
        lit._searches_back.clear()


def test_a_used_up_key_is_still_a_good_key():
    def answer(request: httpx.Request) -> httpx.Response:
        headers = {"x-ratelimit-limit-usd": "1", "x-ratelimit-remaining-usd": "0"}
        return httpx.Response(429, json={"error": "limit"}, headers=headers)

    state = asyncio.run(lit.check_openalex_key("test-key", httpx.MockTransport(answer)))
    assert state == "used up" and lit.ALLOWANCE.used_up()


def test_a_paper_is_found_reliably_when_its_title_is_what_was_typed():
    weak = {"title": "The Strength of Weak Ties"}
    assert lit.found_reliably([weak], "The strength of weak ties Granovetter 1973")
    assert not lit.found_reliably([weak], "weak ties")  # a topic, not the paper
    assert not lit.found_reliably([{"title": "Ties"}], "ties")  # too short to tell
    assert "turn off \u201cStop when today's searches are all used\u201d" in lit.used_up_text()


def test_a_named_paper_is_confirmed_by_title_first_author_and_year():
    named = lit.NamedPaper("The Strength of Weak Ties", "Granovetter", 1973)
    record = {"title": "The strength of weak ties", "author": [{"family": "Granovetter"}],
              "issued": {"date-parts": [[1973]]}}  # fmt: skip
    assert lit.named_match(named, record)
    assert not lit.named_match(lit.NamedPaper("The Strength of Weak Ties", "Smith", 1973), record)
    given = dict(record, author=[{"family": "Granovetter", "given": "Mark S."}])
    assert lit.named_match(lit.NamedPaper("The Strength of Weak Ties", "Mark", 1973), given)
    assert not lit.named_match(lit.NamedPaper("The Strength of Weak", "Mark", 1973), given)
    assert not lit.named_match(
        lit.NamedPaper("The Strength of Weak Ties", "Granovetter", 1980), record
    )
    reply = dict(record, title="The strength of weak ties: a reply")
    assert not lit.named_match(named, reply)
    # Up to the subtitle; a group as author only for an exact title, or by the DOI.
    long = lit.NamedPaper(
        "Efficacy and safety of more intensive lowering of LDL cholesterol: a meta-analysis",
        "Baigent", 2010,
    )  # fmt: skip
    group = {
        "title": "Efficacy and safety of more intensive lowering of LDL cholesterol: a "
        "meta-analysis of data from 170 000 participants",
        "issued": {"date-parts": [[2010]]},
        "author": [{"literal": "Cholesterol Treatment Trialists' (CTT) Collaboration"}],
    }
    assert not lit.named_match(long, group)
    assert lit.named_match(long, group, by_doi=True)
    # A nameless record (a review of the book) isn't a person's paper; a named group is.
    review = {"title": "Bowling alone", "issued": {"date-parts": [[2000]]}}
    assert not lit.named_match(lit.NamedPaper("Bowling Alone", "Putnam", 2000), review)
    ukpds = lit.NamedPaper("Bowling Alone", "UK Prospective Diabetes Study (UKPDS) Group", 2000)
    assert lit.named_match(ukpds, review)
    # A name written whole (OpenAlex): its last word as the family name.
    assert lit.first_family({"author": [{"literal": "Krizhevsky"}]}) == "Krizhevsky"
    assert lit.first_family({"author": [{"literal": "CTT Collaboration"}]}) == ""


def test_named_papers_are_confirmed_by_doi_then_crossref_and_marked():
    asked: list[str] = []
    weak = {"id": "https://openalex.org/W1", "doi": "https://doi.org/10.1086/225469",
            "title": "The Strength of Weak Ties", "publication_date": "1973-05-01",
            "authorships": [{"author": {"display_name": "Mark Granovetter"}}],
            "abstract_inverted_index": {"Ties": [0]}, "type": "article"}  # fmt: skip
    bowling = {"DOI": "10.1353/jod.1995.0002", "type": "journal-article",
               "title": ["Bowling Alone: America's Declining Social Capital"],
               "author": [{"family": "Putnam", "given": "Robert D."}],
               "issued": {"date-parts": [[1995]]}}  # fmt: skip

    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        asked.append(url)
        if request.url.host == "api.openalex.org":
            if "doi%3A10.1086" in url or "doi:10.1086" in url:
                return httpx.Response(200, json={"results": [weak]})
            return httpx.Response(200, json={"results": []})
        if request.url.host == "api.crossref.org":
            items = [bowling] if "Bowling" in url else []
            return httpx.Response(200, json={"message": {"items": items}})
        return httpx.Response(404)

    papers = [
        lit.NamedPaper("The Strength of Weak Ties", "Granovetter", 1973, "10.1086/225469"),
        lit.NamedPaper("Bowling Alone: America's Declining Social Capital", "Putnam", 1995),
        lit.NamedPaper("A paper that does not exist", "Nobody", 2001),
    ]
    found = asyncio.run(lit.confirm_named(papers, httpx.MockTransport(answer)))
    assert found[0]["DOI"] == "10.1086/225469" and found[0][lit.FOUND]["named"]
    assert found[0][lit.FOUND]["abstract"] == "Ties"
    assert found[1]["DOI"] == "10.1353/jod.1995.0002" and found[1][lit.FOUND]["named"]
    assert found[2] is None
    assert not any("api.crossref.org" in a and "Strength" in a for a in asked)  # by its DOI
