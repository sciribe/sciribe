"""Literature review kept with the paper (step 9e-1): saved and read back, dropped after
six months, the ticks read from the section's text, and the section's word budget."""

import asyncio
import json
import zipfile
from datetime import date, timedelta

from sciribe.core.document.model import Block, Document, Span
from sciribe.core.fileformat.sciribe_file import REVIEW, read, write
from sciribe.core.review.cache import UNNAMED, cache_json, fresh, from_cache, sync_ticks
from sciribe.core.review.search import Card, Review
from sciribe.core.review.write import GAP_WORDS, Note, paragraph_words, write_text


def paper(title, key="", doi=""):
    item = {"title": title, "author": [{"family": title.split()[0]}]}
    item["issued"] = {"date-parts": [[2022]]}
    if key:
        item["id"] = key
    if doi:
        item["DOI"] = doi
    return item


def review_of(*cards):
    themes = sorted({c.theme for c in cards})
    return Review(themes=themes, by_theme={t: [c for c in cards if c.theme == t] for t in themes})


def test_saved_and_read_back_without_full_texts():
    a = Card(item=paper("Alpha study", doi="10.1/a"), theme="t", ticked=True, relevance=3)
    a.note = Note(question="Q", findings="F", source="full text")
    a.full = "the full text, not kept"
    a.signals = ["Recent"]
    review = review_of(a, Card(item=paper("Beta work"), theme="t"))
    review.judged, review.target, review.shares = True, 1, {"t": 1}
    choices = {"mode": "write", "focus": "f", "years": "10", "papers": 20}
    data = json.loads(json.dumps(cache_json(review, choices, "Related Work", "2026-12-20")))
    assert "the full text" not in json.dumps(data)
    back, got, section, searched = from_cache(data)
    assert (got, section, searched) == (choices, "Related Work", "2026-12-20")
    card = back.by_theme["t"][0]
    assert card.ticked and card.relevance == 3 and card.signals == ["Recent"]
    assert card.note == Note(question="Q", findings="F", source="full text")
    assert back.judged and back.target == 1 and back.shares == {"t": 1}
    assert from_cache({"themes": 1}) is None


def test_the_written_state_is_kept():
    """Written (2026-12-27): read-only cards while the text waits or once accepted."""
    review = review_of(Card(item=paper("Alpha study"), theme="t", ticked=True))
    review.written, review.written_change = "pending", "c123"
    back = from_cache(json.loads(json.dumps(cache_json(review, {}, "Related Work", "2026-12-27"))))
    assert back is not None
    assert (back[0].written, back[0].written_change) == ("pending", "c123")
    review.written, review.written_change = "", ""
    assert from_cache(cache_json(review, {}, "R", "2026-12-27"))[0].written == ""


def test_a_dismissed_tab_is_kept():
    """The Lit review tab closed with ✕ (2026-12-28) stays closed when the paper opens."""
    review = review_of(Card(item=paper("Alpha study"), theme="t"))
    assert from_cache(cache_json(review, {}, "R", "2026-12-28"))[0].dismissed is False
    review.dismissed = True
    back = from_cache(json.loads(json.dumps(cache_json(review, {}, "R", "2026-12-28"))))
    assert back is not None and back[0].dismissed is True


def test_how_much_of_the_written_text_is_kept():
    """Decided 2026-12-28: under half of the written text left, and Write is back."""
    review = review_of(Card(item=paper("Alpha study"), theme="t"))
    assert review.written_kept("anything") == 1.0  # nothing written: nothing to miss
    review.written_text = "Peer networks share costs. Federation spreads moderation work."
    assert review.written_kept(review.written_text) == 1.0
    reworded = "Moderation work spreads through federation. Peer networks share their costs."
    assert review.written_kept(reworded) == 1.0  # the same words in another order
    assert review.written_kept("Peer networks share costs.") == 0.5
    assert review.written_kept("Something else entirely.") == 0.0
    back = from_cache(json.loads(json.dumps(cache_json(review, {}, "R", "2026-12-28"))))
    assert back is not None and back[0].written_text == review.written_text


def test_dropped_after_six_months():
    today = date(2026, 12, 20)
    kept = {"version": 1, "searched": (today - timedelta(days=150)).isoformat()}
    assert fresh(kept, today)
    assert not fresh({**kept, "searched": (today - timedelta(days=200)).isoformat()}, today)
    assert not fresh({**kept, "version": 9}, today) and not fresh(None, today)


def test_kept_in_the_paper_file(tmp_path):
    doc = Document(blocks=[Block(type="paragraph", spans=[Span("Text.")])])
    review = review_of(Card(item=paper("Alpha study"), theme="t", ticked=True))
    doc.review = cache_json(review, {}, "Related Work", date.today().isoformat())
    path = tmp_path / "p.sciribe"
    write(doc, path)
    assert read(path).document.review == doc.review
    doc.review = {**doc.review, "searched": "2020-01-01"}  # too old: gone on opening
    write(doc, path)
    assert REVIEW in zipfile.ZipFile(path).namelist()
    assert read(path).document.review is None
    doc.review = None
    write(doc, path)
    assert REVIEW not in zipfile.ZipFile(path).namelist()


def test_ticks_follow_the_section_text():
    written = Card(item=paper("Alpha study", doi="10.1/a"), theme="t", ticked=True)
    removed = Card(item=paper("Beta work", doi="10.1/b"), theme="t", ticked=True, in_text=True)
    picked = Card(item=paper("Gamma result", doi="10.1/c"), theme="t", ticked=True)
    other = Card(item=paper("Delta method", doi="10.1/d"), theme="t")
    review = review_of(written, removed, picked, other)
    refs = [
        paper("Alpha study", "alpha22", "10.1/a"),
        paper("Beta work", "beta22", "10.1/b"),
        paper("Delta method", "delta22", "10.1/d"),
        paper("Hand added", "hand22"),
    ]
    sync_ticks(review, [refs[0], refs[3]], {"delta22": "Introduction"}, refs)
    assert written.ticked and written.in_text  # cited in the section
    assert not removed.ticked  # the text cited it, no longer does
    assert picked.ticked and not picked.in_text  # picked, not yet written: kept
    assert not other.ticked and other.elsewhere == "Introduction"
    assert [c.title for c in review.cited] == ["Hand added"]
    assert review.cited[0].ticked and review.cited[0].cited_here
    sync_ticks(review, [refs[0]], {"delta22": ""}, refs)
    assert review.cited == [] and other.elsewhere == UNNAMED


def test_the_section_word_budget():
    assert paragraph_words(600, 5) == 110
    assert paragraph_words(600, 12) == 60  # never below the floor
    cards = [Card(item=paper(f"P{n} study"), theme=t, ticked=True) for n, t in enumerate("xy")]
    asked = []

    async def ask(prompt, user):
        asked.append(user)
        return "Text [S1]."

    asyncio.run(
        write_text(
            review_of(*cards),
            context="",
            language="English",
            heading="Related Work",
            mode="write",
            section="",
            selection="",
            ask=ask,
            key_of=lambda c: "k",
            words=600,
        )
    )
    assert "at most 260 words" in asked[0] and "at most 260 words" in asked[1]
    assert f"in at most {GAP_WORDS} words" in asked[2]


def test_extending_adds_only_new_papers_within_what_is_left():
    from sciribe.core.review.write import extend_room, plan

    old = Card(item=paper("Old cited paper"), theme="", ticked=True, cited_here=True)
    written = Card(item=paper("Written before"), theme="x", ticked=True, in_text=True)
    new_x = Card(item=paper("New in x study"), theme="x", ticked=True)
    new_y = Card(item=paper("New in y study"), theme="y", ticked=True)
    review = review_of(written, new_x, new_y)
    review.cited = [old]
    assert extend_room(600, 450) == 150 and extend_room(600, 1450) == 100
    steps = plan(review, "extend", 300)  # room for a paragraph per theme, no closing one
    assert [(t, [c.title for c in cs]) for t, cs in steps] == [
        ("x", ["New in x study"]),
        ("y", ["New in y study"]),
    ]
    assert [t for t, _ in plan(review, "extend", 100)] == [""]  # one short paragraph
    new_x.ticked = new_y.ticked = False
    assert plan(review, "extend", 300) == []
    asked = []

    async def ask(prompt, user):
        asked.append(user)
        return "More [S1]."

    new_x.ticked = new_y.ticked = True
    out = asyncio.run(
        write_text(
            review,
            context="",
            language="English",
            heading="Related Work",
            mode="extend",
            section="Existing text.",
            selection="",
            ask=ask,
            key_of=lambda c: "k",
            words=600,
            existing=1450,
        )
    )
    assert len(asked) == 1 and "at most 100 words" in asked[0]
    assert "Old cited paper" not in asked[0] and "Written before" not in asked[0]
    assert [c.title for c in out.unused] == ["New in y study"]
