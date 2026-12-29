import asyncio
import json
import re

import pytest

from sciribe.core.citations.citing import Unusable
from sciribe.core.review.search import Card, Review
from sciribe.core.review.write import (
    GAP,
    Note,
    paragraphs_of,
    parse_notes,
    plan,
    take_notes,
    write_text,
)


def card(theme, title, ticked=True, cited_here=False, key=""):
    item = {
        "title": title,
        "author": [{"family": title.split()[0]}],
        "issued": {"date-parts": [[2022]]},
    }
    if key:
        item["id"] = key
    return Card(item=item, theme=theme, ticked=ticked, cited_here=cited_here)


def test_notes_read():
    answer = '{"papers": [{"paper": 1, "question": "Q?", "method": "Survey.", "findings": "F.",'
    answer += ' "limits": ""}, {"paper": 7, "question": "x"}, {"paper": 2}]}'
    notes = parse_notes(answer, 2)
    assert list(notes) == [1] and notes[1].lines() == [
        ("Question", "Q?"),
        ("Method", "Survey."),
        ("Findings", "F."),
    ]
    with pytest.raises(Unusable):
        parse_notes('{"papers": []}', 2)


def test_notes_taken_in_batches():
    cards = [card("x", f"Paper {i}") for i in range(7)]
    asked = []

    async def ask(prompt, user):
        asked.append(prompt)
        count = len(re.findall(r"^\[\d+\]", user, re.M))
        papers = [{"paper": n, "findings": f"f{n}"} for n in range(1, count + 1) if n != 2]
        return json.dumps({"papers": papers})

    missing = asyncio.run(take_notes(cards, "About P2P.", "English (US)", ask))
    assert asked == ["review_notes", "review_notes"]  # 5 + 2
    assert missing == 2 and cards[1].note is None and cards[0].note.findings == "f1"


def test_the_plan_a_paragraph_per_theme_then_the_gap():
    a, b, c = card("x", "A one"), card("y", "B two", ticked=False), card("z", "C three")
    cited = card("", "D four", cited_here=True, key="d4")
    review = Review(themes=["x", "y", "z"], cited=[cited], by_theme={"x": [a], "y": [b], "z": [c]})
    steps = plan(review)
    assert [t for t, _ in steps] == ["x", "z", GAP]
    assert steps[0][1] == [cited, a] and steps[-1][1] == [cited, a, c]


def test_paragraphs_cleaned():
    assert paragraphs_of("```\n## Heading\n\nFirst line\nsame para.\n\n- Second.\n```") == [
        "Heading",
        "First line same para.",
        "Second.",
    ]


def test_the_text_cites_only_its_papers_and_says_the_unused():
    a, b, c = card("x", "A one"), card("x", "B two"), card("y", "C three")
    review = Review(themes=["x", "y"], by_theme={"x": [a, b], "y": [c]})
    answers = iter(
        [
            "Work on x began early [S1]. Others disagree [S1, S9].",
            "Y matters [S1].",
            "This paper fills the gap.",
        ]
    )

    async def ask(prompt, user):
        assert prompt == "review_write"
        return next(answers)

    keys = {id(a): "a1", id(c): "c3"}
    seen = []
    written = asyncio.run(
        write_text(
            review,
            context="About P2P.",
            language="English (US)",
            heading="Related Work",
            mode="write",
            section="",
            selection="",
            ask=ask,
            key_of=lambda card: keys.get(id(card), ""),
            progress=lambda d, t, theme: seen.append(theme),
        )
    )
    assert seen == ["x", "y", GAP]
    assert written.paragraphs == [
        "Work on x began early \\cite{a1}. Others disagree \\cite{a1}.",
        "Y matters \\cite{c3}.",
        "This paper fills the gap.",
    ]
    assert written.cited == [a, c] and written.unused == [b]


def test_note_source_shown():
    assert Note(findings="F.").text() == "Findings: F." and Note().source == "abstract"


def test_citations_checked_against_the_notes():
    from sciribe.core.review.write import check_citations, check_comment, parse_checks

    a, b = card("x", "Alpha one"), card("x", "Beta two")
    a.note, b.note = Note(findings="Moderation is costly."), Note(findings="Users trust peers.")
    paragraphs = [
        "Moderation costs a lot \\cite{a1}. Peers are trusted \\cite{b2,zz}.",
        "No citation here.",
        "Costs fall with federation \\cite{a1}.",
    ]
    asked = []

    async def ask(prompt, user):
        asked.append(user)
        if len(asked) == 1:
            ok = [{"citation": 1, "verdict": "supports"}, {"citation": 2, "verdict": "Supports."}]
            return json.dumps({"checks": ok})
        return (
            '{"checks": [{"citation": 1, "verdict": "does not support", "reason": "Says costly."}]}'
        )

    passed = []
    lines, unchecked = asyncio.run(
        check_citations(paragraphs, {"a1": a, "b2": b}, "P2P.", ask, passed=passed)
    )
    from sciribe.core.citations.citing import check_mark

    # Those that passed are remembered (decided 2026-12-28).
    assert passed == [
        check_mark("Moderation costs a lot.", "a1"),
        check_mark("Peers are trusted.", "b2"),
    ]
    assert len(asked) == 2 and unchecked == 0  # the paragraph without citations skipped
    assert "Costs fall with federation." in asked[1] and "Moderation is costly." in asked[1]
    assert lines == [
        {
            "kind": "cited",
            "verdict": "doesnt",
            "claim": "Costs fall with federation.",
            "sentence": "Costs fall with federation \\cite{a1}.",
            "key": "a1",
            "who": "Alpha 2022",
            "title": "Alpha one",
            "reason": "Says costly.",
        }
    ]
    assert check_comment(lines).startswith("Literature review: 1 citation possibly doesn't support")
    assert parse_checks('[{"citation": 1, "verdict": "contradicts"}]', 1) == {
        1: ("contradicts", "")
    }


def test_the_closing_paragraph_cites_nothing():
    """2026-12-28: no sources offered to the closing paragraph, any marker in it goes."""
    a = card("x", "A one")
    review = Review(themes=["x"], by_theme={"x": [a]})
    asked = []
    answers = iter(["X began early [S1].", "This paper fills the gap [S1]."])

    async def ask(prompt, user):
        asked.append(user)
        return next(answers)

    written = asyncio.run(
        write_text(
            review,
            context="About P2P.",
            language="English (US)",
            heading="Related Work",
            mode="write",
            section="",
            selection="",
            ask=ask,
            key_of=lambda card: "a1",
        )
    )
    assert "Sources:" in asked[0] and "Sources:" not in asked[1]
    assert "Cite no sources" in asked[1]
    assert written.paragraphs == ["X began early \\cite{a1}.", "This paper fills the gap."]


def test_flagged_citations_repaired_then_checked_again():
    """2026-12-28: reworded or the citation taken out, then checked again; only what is
    still doubtful stays for the comment."""
    from sciribe.core.review.write import repair_citations

    a, b = card("x", "Alpha one"), card("x", "Beta two")
    a.note, b.note = Note(findings="Moderation is costly."), Note(findings="Users trust peers.")
    paragraphs = [
        "Moderation is free \\cite{a1}. Peers and costs matter \\cite{a1,b2}.",
        "Untouched \\cite{b2}.",
    ]
    flagged = [
        {"sentence": "Moderation is free \\cite{a1}.", "key": "a1", "reason": "Says costly."},
        {"sentence": "Peers and costs matter \\cite{a1,b2}.", "key": "a1", "reason": "No."},
        {"sentence": "Untouched \\cite{b2}.", "key": "b2", "reason": "Kept as is."},
    ]
    asked = []

    async def ask(prompt, user):
        asked.append((prompt, user))
        if prompt == "review_repair":
            assert "[C1]" in user and "Says costly." in user and "Moderation is costly." in user
            return json.dumps(
                {
                    "repairs": [
                        {"sentence": 1, "text": "Moderation is costly [C1]."},
                        {"sentence": 2, "text": "Peers matter [C2]."},
                    ]
                }
            )
        return json.dumps({"checks": [{"citation": 1, "verdict": "supports"}]})

    out, kept, repaired, unchecked = asyncio.run(
        repair_citations(paragraphs, flagged[:2], {"a1": a, "b2": b}, "P2P.", ask)
    )
    assert [p for p, _ in asked] == ["review_repair", "review_check"]
    assert out == [
        "Moderation is costly \\cite{a1}. Peers matter \\cite{b2}.",
        "Untouched \\cite{b2}.",
    ]
    assert repaired == 2 and kept == [] and unchecked == 1  # the check answered 1 of 2

    # A label the model wasn't given: the sentence stays, and so does its flag.
    async def bad(prompt, user):
        if prompt == "review_repair":
            return json.dumps({"repairs": [{"sentence": 1, "text": "Other [C9]."}]})
        doubt = [{"citation": 1, "verdict": "doesnt", "reason": "Still no."}]
        return json.dumps({"checks": doubt})

    out, kept, repaired, _ = asyncio.run(
        repair_citations(paragraphs, flagged[:1], {"a1": a, "b2": b}, "P2P.", bad)
    )
    assert out == paragraphs and repaired == 0
    assert [x["sentence"] for x in kept] == ["Moderation is free \\cite{a1}."]
    # Lines of paragraphs without a repair are kept as they were.
    _, kept, _, _ = asyncio.run(
        repair_citations(paragraphs, flagged[2:], {"a1": a, "b2": b}, "P2P.", bad)
    )
    assert [x["reason"] for x in kept] == ["Still no."]


def test_extending_drops_the_sections_own_sentences():
    """2026-12-28: a model extending may start by copying the section's text."""
    from sciribe.core.review.write import without_repeats

    section = "Earlier work studied decentralised networks. Others (Ng et al., 2024) agree."
    para = "Earlier work studied decentralised networks [S1]. P2P systems cut costs [S2]."
    assert without_repeats(para, section) == "P2P systems cut costs [S2]."
    assert without_repeats("Others (Ng et al., 2024) agree.", section) == ""
    a = card("x", "A one")
    review = Review(themes=["x"], by_theme={"x": [a]})

    async def ask(prompt, user):
        assert "don't repeat any of it" in user
        return "Earlier work studied decentralised networks. New work cuts costs [S1]."

    written = asyncio.run(
        write_text(
            review,
            context="About P2P.",
            language="English (US)",
            heading="Related Work",
            mode="extend",
            section=section,
            selection="",
            ask=ask,
            key_of=lambda card: "a1",
            words=1200,
            existing=10,
        )
    )
    assert written.paragraphs == ["New work cuts costs \\cite{a1}."]
