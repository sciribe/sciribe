"""Literature review's judging (PLAN.md §12 step 9c): the model rates each paper found for
the review (0 off-topic … 3 central) with a one-line reason, a few papers at a time; then
about the asked number is pre-ticked, spread across the themes by their relevant finds. The
papers the section already cites are rated too, each matched to a theme (they count
towards its share); their ticks never change. The author agrees or overrides."""

from __future__ import annotations

import math
import re
from collections.abc import Awaitable, Callable

from sciribe.core.citations.citing import ABSTRACT, Unusable, _json, _venue, _year
from sciribe.core.citations.literature import FOUND, plain, same_paper
from sciribe.core.review.search import Card, Review
from sciribe.core.text import tx

BATCH = 10  # papers per request: small enough for local models
INTRO_CHARS = 3000  # enough of the introduction to judge relevance by
RELEVANT = 2  # from this relevance a paper may be pre-ticked
OVER = 1.5  # ticked above this share of the target: the review may run long

Ask = Callable[[str], Awaitable[str]]


def context_text(*, intro: str, keywords: list[str], focus: str, heading: str) -> str:
    """What the paper is about, the same for every batch."""
    parts = [
        f"The paper's introduction:\n<<<\n{intro.strip()[:INTRO_CHARS]}\n>>>",
        "Its keywords: " + ", ".join(keywords) if keywords else "",
        f"The literature review section is called “{heading.strip()}”." if heading.strip() else "",
        f"The author's focus for the review: {focus.strip()}" if focus.strip() else "",
    ]
    return "\n\n".join(p for p in parts if p)


def judge_request(
    context: str, theme: str, cards: list[Card], themes: list[str] | None = None
) -> str:
    """The paper, the theme searched, and the papers numbered with what to judge by.
    With `themes`: papers the section already cites, the review's themes numbered, each
    paper's theme asked for."""
    if themes:
        listed = "\n".join(f"{n}. {name}" for n, name in enumerate(themes, 1))
        head = [
            "The review's themes:",
            listed,
            "",
            "These papers are already cited in the literature review section. Rate them "
            'the same way, and give each the number of the theme it fits best as "theme" '
            "(0 if none).",
        ]
    else:
        head = [f"Search theme: {theme}"]
    lines = [context, "", *head, "", "Papers:"]
    for n, card in enumerate(cards, 1):
        item = card.item
        about = item.get(FOUND) or {}
        year = _year(item)
        head = f"[{n}] {item.get('title', '')}"
        head += f" ({year})" if year else ""
        head += f", {_venue(item)}" if _venue(item) else ""
        lines.append(head)
        if about.get("keywords"):
            lines.append("Keywords: " + ", ".join(about["keywords"][:8]))
        abstract = str(about.get("abstract") or item.get("abstract") or "")
        lines.append("Abstract: " + (abstract[:ABSTRACT] or "(none)"))
        lines.append("")
    return "\n".join(lines).strip()


def parse_judged(answer: str, count: int) -> dict[int, tuple[int, str]]:
    """Paper number (1-based) → (relevance 0–3, reason); numbers that aren't one of the
    papers are discarded. Unusable when nothing can be read."""
    data = _json(answer, "papers")
    raw = data.get("papers")
    if not isinstance(raw, list):
        raise Unusable("no papers list")
    out: dict[int, tuple[int, str]] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            n = int(re.sub(r"\D", "", str(entry.get("paper"))) or "x")
        except ValueError:
            continue
        digit = re.search(r"[0-3]", str(entry.get("relevance", "")))
        if not 1 <= n <= count or not digit or n in out:
            continue
        reason = re.sub(r"\s+", " ", str(entry.get("reason") or "")).strip()
        out[n] = (int(digit.group()), reason[:300])
    if not out:
        raise Unusable("no paper judged")
    return out


async def judge_review(
    review: Review,
    context: str,
    ask: Ask,
    *,
    progress: Callable[[int, int], None] | None = None,
) -> int:
    """Each theme's papers judged, BATCH at a time (`progress(done, total)` in papers);
    asked again once when an answer can't be read. Returns how many papers stayed
    unjudged (a batch the model failed on)."""
    batches = [
        (theme, cards[i : i + BATCH])
        for theme in review.themes
        if (cards := review.by_theme.get(theme, []))
        for i in range(0, len(cards), BATCH)
    ]
    total = sum(len(b) for _, b in batches)
    done = unjudged = 0
    for theme, batch in batches:
        if progress:
            progress(done, total)
        asked = judge_request(context, theme, batch)
        judged = None
        for attempt in range(2):
            answer = await ask(asked if not attempt else asked + "\n\nAnswer only with the JSON.")
            try:
                judged = parse_judged(answer, len(batch))
                break
            except Unusable:
                continue
        for n, card in enumerate(batch, 1):
            if judged and n in judged:
                card.relevance, card.reason = judged[n]
            else:
                unjudged += 1
        done += len(batch)
    review.judged = total > unjudged
    return unjudged


def parse_theme_numbers(answer: str, count: int, themes: list[str]) -> dict[int, str]:
    """Paper number → the theme it fits best (from "theme": <number>); none for 0 or a
    number that isn't a theme."""
    try:
        raw = _json(answer, "papers").get("papers")
    except Unusable:
        return {}
    out: dict[int, str] = {}
    for entry in raw if isinstance(raw, list) else []:
        if not isinstance(entry, dict):
            continue
        n = re.sub(r"\D", "", str(entry.get("paper")))
        k = re.sub(r"\D", "", str(entry.get("theme")))
        if n and k and 1 <= int(n) <= count and 1 <= int(k) <= len(themes):
            out[int(n)] = themes[int(k) - 1]
    return out


async def judge_cited(
    cards: list[Card],
    themes: list[str],
    context: str,
    ask: Ask,
    *,
    progress: Callable[[int], None] | None = None,
) -> int:
    """The papers the section already cites rated like the found ones, each with the
    theme it fits (for the themes' targets); their ticks never change. Returns how many
    stayed unrated."""
    unjudged = 0
    for start in range(0, len(cards), BATCH):
        batch = cards[start : start + BATCH]
        if progress:
            progress(start)
        asked = judge_request(context, "", batch, themes)
        judged, fits = None, {}
        for attempt in range(2):
            answer = await ask(asked if not attempt else asked + "\n\nAnswer only with the JSON.")
            try:
                judged = parse_judged(answer, len(batch))
                fits = parse_theme_numbers(answer, len(batch), themes)
                break
            except Unusable:
                continue
        for n, card in enumerate(batch, 1):
            if judged and n in judged:
                card.relevance, card.reason = judged[n]
                card.theme = fits.get(n, "")
            else:
                unjudged += 1
    return unjudged


def cited_by_theme(review: Review) -> tuple[dict[str, int], int]:
    """How many cited papers fit each theme, and how many fit none (or weren't rated)."""
    by = {t: 0 for t in review.themes}
    for card in review.cited:
        if card.theme in by:
            by[card.theme] += 1
    return by, len(review.cited) - sum(by.values())


def theme_shares(review: Review, relevant: dict[str, int]) -> dict[str, int]:
    """Each theme's part of the target, its cited papers included: the cited papers
    that fit no theme taken off the whole first."""
    by, loose = cited_by_theme(review)
    counts = {t: relevant.get(t, 0) + by[t] for t in review.themes}
    out = shares(counts, review.target - loose)
    return {t: max(out[t], by[t]) for t in review.themes}


def shares(counts: dict[str, int], need: int) -> dict[str, int]:
    """`need` shared between the themes in proportion to their counts (largest
    remainder), none given more than it has."""
    total = sum(counts.values())
    if not total or need <= 0:
        return {t: 0 for t in counts}
    need = min(need, total)
    exact = {t: need * c / total for t, c in counts.items()}
    out = {t: min(counts[t], math.floor(v)) for t, v in exact.items()}
    left = need - sum(out.values())
    for t in sorted(counts, key=lambda t: exact[t] - math.floor(exact[t]), reverse=True):
        if left <= 0:
            break
        if out[t] < counts[t]:
            out[t] += 1
            left -= 1
    while left > 0:  # remainders capped: give to any theme with papers left
        t = next(t for t in counts if out[t] < counts[t])
        out[t] += 1
        left -= 1
    return out


def preselect(review: Review, papers: int, unjudged: int = 0) -> None:
    """After judging: off-topic papers left out (counted), each theme best first, about
    `papers` ticked overall (the section's citations count) spread across the themes by
    their relevant finds; the target shrinks when fewer are relevant, said in a note.
    Unjudged: ranked by data, nothing pre-ticked, said in a note."""
    review.target = max(1, papers)
    if not any(review.by_theme.values()):
        return  # nothing found: each theme says so
    if not review.judged:
        review.problems.append(tx("review.the_ai_couldn_t_judge"))
        return
    for theme in review.themes:
        cards = review.by_theme.get(theme, [])
        kept = [c for c in cards if c.relevance != 0]
        review.left_out += len(cards) - len(kept)
        review.by_theme[theme] = sorted(kept, key=lambda c: c.overall, reverse=True)
    relevant = {
        t: sum(1 for c in review.by_theme[t] if (c.relevance or 0) >= RELEVANT)
        for t in review.themes
    }
    found = sum(relevant.values())
    if len(review.cited) + found < review.target:
        review.target = len(review.cited) + found
        if found:
            review.problems.append(
                tx(
                    "review.only_relevant_paper_found_try",
                    found=found,
                    n=found,
                )
            )
        else:
            review.problems.append(tx("review.no_relevant_papers_found_try"))
    review.shares = theme_shares(review, relevant)
    by, _ = cited_by_theme(review)
    for theme in review.themes:
        for card in picks(review.by_theme[theme])[: review.shares[theme] - by[theme]]:
            card.ticked = True
    if unjudged:
        review.problems.append(
            tx(
                "review.the_ai_couldn_t_judge_2",
                unjudged=unjudged,
                n=unjudged,
            )
        )


def picks(cards: list[Card]) -> list[Card]:
    """The relevant papers in the order they are pre-ticked: the AI's rating first; at
    the same rating, papers already in the author's references or Zotero (9e-2); then
    the overall score."""
    best = [c for c in cards if (c.relevance or 0) >= RELEVANT]
    return sorted(best, key=lambda c: (c.relevance or 0, c.owned, c.overall), reverse=True)


def merge_found(review: Review, extra: Review, papers: int, unjudged: int = 0) -> int:
    """Also search (9e-2): the papers `extra` found that `review` hasn't got added under
    their themes (new themes after the others), marked new; off-topic ones left out;
    nothing unticked; each theme topped up to its share of about `papers` with new
    relevant papers (none when the model couldn't judge them). Returns how many papers
    were added."""
    have = review.cards()
    added = 0
    review.target = max(1, papers)
    for theme in extra.themes:
        if theme not in review.themes:
            review.themes.append(theme)
        mine = review.by_theme.setdefault(theme, [])
        for card in extra.by_theme.get(theme, []):
            if any(same_paper(plain(card.item), plain(c.item)) for c in have):
                continue
            if card.relevance == 0:
                review.left_out += 1
                continue
            card.fresh, card.ticked = True, False
            mine.append(card)
            have.append(card)
            added += 1
        review.by_theme[theme] = sorted(mine, key=lambda c: c.overall, reverse=True)
    review.judged = review.judged or extra.judged
    relevant = {
        t: sum(1 for c in review.by_theme.get(t, []) if (c.relevance or 0) >= RELEVANT)
        for t in review.themes
    }
    review.target = min(review.target, len(review.cited) + sum(relevant.values())) or 1
    review.shares = theme_shares(review, relevant)
    by, _ = cited_by_theme(review)
    if extra.judged:
        for theme in review.themes:
            cards = review.by_theme.get(theme, [])
            need = review.shares.get(theme, 0) - by[theme] - sum(1 for c in cards if c.ticked)
            for card in [c for c in picks(cards) if c.fresh][: max(0, need)]:
                card.ticked = True
    if unjudged:
        review.problems.append(
            tx(
                "review.the_ai_couldn_t_judge_3",
                unjudged=unjudged,
                n=unjudged,
            )
        )
    return added


def colour(count: int, target: int) -> str:
    """Amber below 80% of the target, blue from 80% (no target: neither)."""
    if target <= 0:
        return ""
    return "on" if count >= math.ceil(0.8 * target) else "low"
