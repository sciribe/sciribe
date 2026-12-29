"""Literature review kept with the paper (PLAN.md §12 step 9e-1): the last search's cards
(with the AI's ratings and notes), its themes and choices, saved in the .sciribe file
as an optimisation only (never exported, removed after six months); full texts are not
kept, only the notes made from them. On reopening, the section's citations decide the
ticks: the text is the review's memory."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from sciribe.core.citations.citing import _venue
from sciribe.core.citations.literature import plain, same_paper
from sciribe.core.review.search import Card, Review
from sciribe.core.review.write import NOTE_FIELDS, Note

VERSION = 1
KEEP_DAYS = 183  # about six months from the last search
UNNAMED = "another section"  # cited before the first heading
CARD_FIELDS = ("theme", "score", "ticked", "cited_here", "venue", "relevance", "reason")


def _card_json(card: Card) -> dict[str, Any]:
    out: dict[str, Any] = {"item": card.item, "signals": list(card.signals)}
    out.update({f: getattr(card, f) for f in CARD_FIELDS})
    if card.in_text:
        out["in_text"] = True
    note = card.note
    if isinstance(note, Note):
        out["note"] = {f: getattr(note, f) for f in (*NOTE_FIELDS, "source")}
    return out


def _card(data: dict) -> Card:
    note = data.get("note")
    relevance = data.get("relevance")
    return Card(
        item=dict(data["item"]),
        theme=str(data.get("theme") or ""),
        score=float(data.get("score") or 0),
        ticked=bool(data.get("ticked")),
        cited_here=bool(data.get("cited_here")),
        venue=str(data.get("venue") or ""),
        signals=[str(s) for s in data.get("signals") or []],
        relevance=relevance if isinstance(relevance, int) else None,
        reason=str(data.get("reason") or ""),
        note=Note(**{f: str(note.get(f) or "") for f in (*NOTE_FIELDS, "source")})
        if isinstance(note, dict)
        else None,
        in_text=bool(data.get("in_text")),
    )


def cache_json(review: Review, choices: dict, section: str, searched: str) -> dict[str, Any]:
    """What is saved: the cards, the themes, the dialog's choices, the section's heading
    and the day of the search (ISO)."""
    return {
        "version": VERSION,
        "searched": searched,
        "section": section,
        "choices": choices,
        "themes": list(review.themes),
        "cited": [_card_json(c) for c in review.cited],
        "by_theme": {t: [_card_json(c) for c in cs] for t, cs in review.by_theme.items()},
        "problems": list(review.problems),
        "stopped": review.stopped,
        "judged": review.judged,
        "target": review.target,
        "shares": dict(review.shares),
        "left_out": review.left_out,
        "written": review.written,
        "written_change": review.written_change,
        "dismissed": review.dismissed,
        "written_text": review.written_text,
    }


def fresh(data: Any, today: date | None = None) -> bool:
    """A saved review still to keep: readable and searched less than six months ago."""
    if not isinstance(data, dict) or data.get("version") != VERSION:
        return False
    try:
        searched = date.fromisoformat(str(data.get("searched"))[:10])
    except ValueError:
        return False
    return (today or date.today()) - searched <= timedelta(days=KEEP_DAYS)


def from_cache(data: dict) -> tuple[Review, dict, str, str] | None:
    """The saved review, its choices, its section's heading and its search day; None
    when it can't be read."""
    try:
        themes = [str(t) for t in data["themes"]]
        review = Review(
            themes=themes,
            cited=[_card(c) for c in data.get("cited") or []],
            by_theme={str(t): [_card(c) for c in cs] for t, cs in data["by_theme"].items()},
            problems=[str(p) for p in data.get("problems") or []],
            stopped=str(data.get("stopped") or ""),
            judged=bool(data.get("judged")),
            target=int(data.get("target") or 0),
            shares={str(k): int(v) for k, v in (data.get("shares") or {}).items()},
            left_out=int(data.get("left_out") or 0),
            written=str(data.get("written") or ""),
            written_change=str(data.get("written_change") or ""),
            dismissed=bool(data.get("dismissed")),
            written_text=str(data.get("written_text") or ""),
        )
        choices = dict(data.get("choices") or {})
        return review, choices, str(data.get("section") or ""), str(data["searched"])
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _same(item: dict, other: dict) -> bool:
    return same_paper(plain(item), plain(other))


def sync_ticks(
    review: Review, cited: list[dict], elsewhere: dict[str, str], references: list[dict]
) -> None:
    """The ticks from the section's text: a paper cited there is ticked; one the text
    cited when last looked but no longer does is unticked (removed by hand); the rest
    keep their ticks (picked, not yet written). Papers cited there that the search
    didn't find get cards of their own; a paper cited only in another section says
    where (`elsewhere`: reference key → that section's heading)."""
    found = [c for t in review.themes for c in review.by_theme.get(t, [])]
    for card in found:
        here = any(_same(card.item, ref) for ref in cited)
        if here:
            card.ticked = True
        elif card.in_text:
            card.ticked = False
        card.in_text = here
        card.elsewhere = ""
        if not here:
            for ref in references:
                key = str(ref.get("id") or "")
                if key in elsewhere and _same(card.item, ref):
                    card.elsewhere = elsewhere[key] or UNNAMED
                    break
    old = review.cited
    review.cited = []
    for ref in cited:
        if any(_same(c.item, ref) for c in found):
            continue
        card = next((c for c in old if _same(c.item, ref)), None)
        if card is None:
            card = Card(item=ref, theme="", cited_here=True, venue=_venue(ref))
        card.item, card.ticked, card.in_text = ref, True, True
        review.cited.append(card)
