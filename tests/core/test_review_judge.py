import asyncio
import json
import re

import pytest

from sciribe.core.citations.citing import Unusable
from sciribe.core.review.judge import (
    colour,
    judge_cited,
    judge_review,
    parse_judged,
    preselect,
    shares,
)
from sciribe.core.review.search import Card, Review


def card(theme, title, score=0.5, relevance=None):
    return Card(item={"title": title}, theme=theme, score=score, relevance=relevance)


def test_the_answer_read():
    answer = '```json\n{"papers": [{"paper": 1, "relevance": 3, "reason": "Core."},'
    answer += ' {"paper": "2", "relevance": "0 (off-topic)", "reason": "Crops."},'
    answer += ' {"paper": 9, "relevance": 2}, {"paper": 1, "relevance": 1}]}\n```'
    assert parse_judged(answer, 2) == {1: (3, "Core."), 2: (0, "Crops.")}
    assert parse_judged('[{"paper": 1, "relevance": 2, "reason": "x"}]', 1) == {1: (2, "x")}
    with pytest.raises(Unusable):
        parse_judged('{"papers": []}', 3)


def test_shares_in_proportion_and_capped():
    assert shares({"a": 10, "b": 5, "c": 5}, 10) == {"a": 5, "b": 3, "c": 2}
    assert sum(shares({"a": 7, "b": 6, "c": 1}, 12).values()) == 12
    assert shares({"a": 2, "b": 1}, 10) == {"a": 2, "b": 1}
    assert shares({"a": 0, "b": 0}, 5) == {"a": 0, "b": 0}


def test_judged_in_batches_then_about_the_target_ticked():
    themes = ["x", "y"]
    review = Review(
        themes=themes,
        by_theme={
            "x": [card("x", f"x{i}", score=0.9 - i / 100) for i in range(12)],
            "y": [card("y", f"y{i}") for i in range(4)],
        },
    )
    asked = []

    async def ask(user):
        asked.append(user)
        count = len(re.findall(r"^\[\d+\]", user, re.M))
        # Every third paper off-topic, the rest relevant; the first of each batch central.
        papers = [
            {"paper": n, "relevance": 3 if n == 1 else 0 if n % 3 == 0 else 2, "reason": f"r{n}"}
            for n in range(1, count + 1)
        ]
        return json.dumps({"papers": papers})

    seen = []
    unjudged = asyncio.run(
        judge_review(review, "About P2P.", ask, progress=lambda d, t: seen.append((d, t)))
    )
    assert unjudged == 0 and review.judged
    assert len(asked) == 3  # x: 10 + 2, y: 4
    assert seen == [(0, 16), (10, 16), (12, 16)]
    preselect(review, 6)
    assert review.left_out == 4  # x: papers 3, 6, 9 of the first batch; y: paper 3
    assert review.by_theme["x"][0].relevance == 3  # central first
    assert sum(review.shares.values()) == 6 and len(review.ticked()) == 6
    assert review.target == 6 and not review.problems


def test_too_few_relevant_shrinks_the_target():
    review = Review(
        themes=["x"],
        cited=[Card(item={"title": "c"}, theme="", ticked=True, cited_here=True)],
        by_theme={"x": [card("x", "a", relevance=3), card("x", "b", relevance=1)]},
        judged=True,
    )
    preselect(review, 20)
    assert review.target == 2 and [c.title for c in review.ticked()] == ["c", "a"]
    assert review.problems == ["Only 1 relevant paper found. Try more themes or wider filters."]


def test_unjudged_nothing_ticked_with_a_note():
    review = Review(themes=["x"], by_theme={"x": [card("x", "a")]})

    async def ask(user):
        return "no idea"

    assert asyncio.run(judge_review(review, "", ask)) == 1
    preselect(review, 20, 1)
    assert not review.ticked() and review.target == 20
    assert "couldn't judge these papers" in review.problems[0]


def test_the_colours():
    assert colour(15, 20) == "low" and colour(16, 20) == "on" and colour(40, 20) == "on"
    assert colour(3, 0) == ""


def test_zotero_preferred_at_the_same_rating():
    from sciribe.core.citations.literature import FOUND
    from sciribe.core.review.judge import picks

    plain_card = Card(item={"title": "A"}, theme="t", score=0.9, relevance=3)
    mine = Card(item={"title": "B", FOUND: {"where": "library"}}, theme="t", score=0.3)
    mine.relevance = 3
    lower = Card(item={"title": "C", FOUND: {"where": "own"}}, theme="t", score=0.9)
    lower.relevance = 2
    assert [c.title for c in picks([plain_card, mine, lower])] == ["B", "A", "C"]


def test_also_search_adds_papers_and_keeps_ticks():
    from sciribe.core.review.judge import merge_found

    def c(title, relevance, ticked=False, theme="x"):
        item = {"title": title, "author": [{"family": "Lee"}], "issued": {"date-parts": [[2022]]}}
        return Card(item=item, theme=theme, ticked=ticked, relevance=relevance)

    kept = c("Kept paper on privacy", 3, ticked=True)
    unticked = c("Left alone", 3)
    review = Review(themes=["x"], by_theme={"x": [kept, unticked]}, judged=True)
    extra = Review(
        themes=["x", "y"],
        by_theme={
            "x": [c("Kept paper on privacy", 3), c("New in x", 3)],
            "y": [
                c("New in y", 3, theme="y"),
                c("Second in y", 2, theme="y"),
                c("Off topic", 0, theme="y"),
            ],
        },
        judged=True,
    )
    added = merge_found(review, extra, papers=4)
    assert added == 3 and review.themes == ["x", "y"] and review.left_out == 1
    titles = {card.title: card for card in review.cards()}
    assert titles["Kept paper on privacy"].ticked and not titles["Kept paper on privacy"].fresh
    assert not titles["Left alone"].ticked  # the author's choice, kept
    assert titles["New in y"].fresh and titles["New in y"].ticked
    assert sum(card.ticked for card in review.cards()) <= 4
    assert "Off topic" not in titles


def test_cited_papers_rated_with_their_themes_and_counted():
    themes = ["graphs", "attention"]
    cited = [
        Card(item={"title": "GCN"}, theme="", ticked=True, cited_here=True),
        Card(item={"title": "Transformer"}, theme="", ticked=True, cited_here=True),
        Card(item={"title": "Notes"}, theme="", ticked=True, cited_here=True),
    ]
    asked = []

    async def ask(user):
        asked.append(user)
        return json.dumps({"papers": [
            {"paper": 1, "relevance": 3, "reason": "The base.", "theme": 1},
            {"paper": 2, "relevance": 2, "reason": "Attention.", "theme": "2"},
            {"paper": 3, "relevance": 0, "reason": "Off.", "theme": 0},
        ]})  # fmt: skip

    assert asyncio.run(judge_cited(cited, themes, "ctx", ask)) == 0
    assert "1. graphs" in asked[0] and "already cited" in asked[0]
    assert [(c.relevance, c.theme) for c in cited] == [(3, "graphs"), (2, "attention"), (0, "")]
    assert all(c.ticked for c in cited)  # their ticks never change
    assert cited[0].dots == 5 and cited[2].dots == 1  # the rating alone
    # The targets: about 4 overall; "graphs" has 1 cited, "attention" 1, one fits none.
    review = Review(themes=themes, cited=cited, judged=True)
    review.by_theme = {
        "graphs": [card("graphs", f"g{i}", relevance=3) for i in range(4)],
        "attention": [card("attention", f"a{i}", relevance=3) for i in range(4)],
    }
    preselect(review, 4)
    ticked = {t: sum(1 for c in review.by_theme[t] if c.ticked) for t in themes}
    assert sum(ticked.values()) + len(cited) == 4  # the cited papers count
    assert review.shares["graphs"] >= 1 and review.shares["attention"] >= 1
