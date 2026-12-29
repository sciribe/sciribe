import asyncio
from datetime import date

from sciribe.core.citations.citing import Venue
from sciribe.core.citations.literature import FOUND
from sciribe.core.review.search import (
    Card,
    balanced,
    data_score,
    in_years,
    run_search,
    signals,
    venue_fits,
)

TODAY = date(2026, 12, 19)


def paper(title, year, doi, **found):
    return {
        "title": title,
        "DOI": doi,
        "author": [{"family": "Smith"}],
        "issued": {"date-parts": [[year]]},
        FOUND: found,
    }


def test_years_and_venues():
    old, new = paper("Old", 2010, "10.1/o"), paper("New", 2022, "10.1/n")
    assert not in_years(old, "10", TODAY) and in_years(new, "10", TODAY)
    assert in_years(old, "any", TODAY)
    pre = paper("Pre", 2024, "10.1/p", preprint=True)
    assert venue_fits(pre, "any") and not venue_fits(pre, "peer_reviewed")
    top = paper("Top", 2024, "10.1/t", percentile=0.95)
    assert venue_fits(top, "high_impact")
    assert not venue_fits(new, "high_impact", Venue("Small", h_index=10))
    assert venue_fits(new, "high_impact", Venue("Big", h_index=120))


def test_the_data_score_prefers_impact_and_freshness():
    weak = paper("Weak", 2008, "10.1/w", preprint=True)
    strong = paper("Strong", 2024, "10.1/s", percentile=0.97)
    assert data_score(strong, Venue("V", 80), TODAY) > data_score(weak, None, TODAY)
    assert 0 <= data_score(weak, None, TODAY) <= 1


def test_each_theme_gets_its_share():
    from sciribe.core.review.search import Card

    ranked = [Card(item={}, theme="a", score=0.9 - i / 100) for i in range(6)]
    ranked += [Card(item={}, theme="b", score=0.2)]
    out = balanced(ranked, ["a", "b"], 4)
    assert len(out["a"]) == 3 and len(out["b"]) == 1


def test_a_search_with_cited_papers_first_and_each_paper_once():
    found = {
        "t1": [paper("Shared", 2023, "10.1/x"), paper("Only one", 2021, "10.1/y")],
        "t2": [
            paper("Shared", 2023, "10.1/x"),
            paper("Cited one", 2020, "10.1/c"),
            paper("Too old", 2001, "10.1/z"),
        ],
    }

    async def search(theme):
        return found[theme]

    seen = []
    review = asyncio.run(
        run_search(
            ["t1", "t2"],
            search,
            years="10",
            papers=10,
            venues="any",
            cited=[paper("Cited one", 2020, "10.1/c")],
            progress=lambda done, total, theme: seen.append((done, total, theme)),
            today=TODAY,
        )
    )
    assert seen == [(0, 2, "t1"), (1, 2, "t2")]
    assert [c.title for c in review.cited] == ["Cited one"] and review.cited[0].ticked
    titles = [c.title for c in review.cards()]
    assert titles.count("Shared") == 1 and "Too old" not in titles
    assert titles.count("Cited one") == 1


def test_the_reasons_in_words_and_the_dots():
    strong = paper("S", 2025, "10.1/s", percentile=0.995, where="library", library="Zotero")
    assert signals(strong, Venue("Big", h_index=120), TODAY) == [
        "Top 1% cited",
        "Strong venue",
        "Recent",
        "In your Zotero",
    ]
    pre = paper("P", 2015, "10.1/p", preprint=True, where="own")
    assert signals(pre, None, TODAY) == ["Preprint", "In your references"]
    dots = [Card(item={}, theme="t", score=s).dots for s in (0.0, 0.19, 0.2, 0.59, 0.6, 0.8, 1.0)]
    assert dots == [1, 1, 2, 3, 4, 5, 5]
