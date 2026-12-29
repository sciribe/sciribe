"""Literature review's search and cards (PLAN.md §12 step 9b): each theme searched, the
filters applied, the papers ranked by data alone (the model's judging comes in 9c), one
card per paper under the theme that found it best; the papers the section already cites
first, ticked (the text is the review's memory)."""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date

from sciribe.core.citations.citing import Venue, _venue, _year, one_per_paper, who
from sciribe.core.citations.literature import FOUND, plain, same_paper
from sciribe.core.text import tx

SHOWN_PER_ASKED = 3  # about 3× the papers asked for, to pick from (step 9 design)
HIGH_IMPACT_H = 50  # a venue's h-index from which it counts as high-impact
HIGH_IMPACT_PERCENTILE = 0.9  # or the paper is in the top 10% cited of its field and year


def in_years(item: dict, years: str, today: date | None = None) -> bool:
    """Published within the last `years` years ("any": all); a paper without a year is
    kept (the filter can't tell)."""
    if years == "any":
        return True
    year = _year(item)
    return not year or year >= (today or date.today()).year - int(years)


def venue_fits(item: dict, venues: str, venue: Venue | None = None) -> bool:
    """*Peer-reviewed only*: not a preprint. *High-impact only*: not a preprint, and its
    venue's h-index at least HIGH_IMPACT_H or the paper among the top 10% cited."""
    about = item.get(FOUND) or {}
    if venues == "any":
        return True
    if about.get("preprint"):
        return False
    if venues == "peer_reviewed":
        return True
    percentile = about.get("percentile")
    top = isinstance(percentile, int | float) and percentile >= HIGH_IMPACT_PERCENTILE
    return top or bool(venue and venue.h_index >= HIGH_IMPACT_H)


def data_score(item: dict, venue: Venue | None = None, today: date | None = None) -> float:
    """0–1 from the data alone: in the author's library (their references or Zotero),
    impact (citation percentile in its field and year), the venue's standing, a
    published version over a preprint, freshness."""
    about = item.get(FOUND) or {}
    total = 0.0
    if about.get("where") in ("own", "library"):
        total += 0.2
    percentile = about.get("percentile")
    if isinstance(percentile, int | float):
        total += 0.35 * float(percentile)
    if venue and venue.h_index:
        total += 0.2 * min(1.0, math.log10(1 + venue.h_index) / 3.3)
    if not about.get("preprint"):
        total += 0.1
    year = _year(item)
    if year:
        total += 0.15 * max(0.0, 1 - ((today or date.today()).year - year) / 20)
    return round(min(1.0, total), 2)


RECENT_YEARS = 3  # published within this many years: "Recent"


def signals(item: dict, venue: Venue | None = None, today: date | None = None) -> list[str]:
    """Why it ranks where it does, in words on the card (no hovering needed)."""
    about = item.get(FOUND) or {}
    out = []
    percentile = about.get("percentile")
    if isinstance(percentile, int | float) and percentile >= HIGH_IMPACT_PERCENTILE:
        out.append("Top 1% cited" if percentile >= 0.99 else "Top 10% cited")
    if venue and venue.h_index >= HIGH_IMPACT_H:
        out.append("Strong venue")
    year = _year(item)
    if year and year >= (today or date.today()).year - RECENT_YEARS:
        out.append("Recent")
    if about.get("preprint"):
        out.append("Preprint")
    if about.get("where") == "own":
        out.append(tx("review.in_your_references"))
    elif about.get("where") == "library":
        out.append(f"In your {about.get('library') or 'library'}")
    return out


@dataclass
class Card:
    """A paper as the tab shows it."""

    item: dict  # CSL-JSON with what the search found (FOUND)
    theme: str  # "" for the papers the section already cites
    score: float = 0.0
    ticked: bool = False
    cited_here: bool = False
    venue: str = ""
    signals: list[str] = field(default_factory=list)
    relevance: int | None = None  # the model's 0 off-topic … 3 central (9c); None unjudged
    reason: str = ""  # the model's one line on why
    note: object = None  # the model's review note (write.Note, 9d), once written
    full: str = ""  # its full text's parts to read (9d-2), "" when only the abstract
    in_text: bool = False  # cited in the section when last looked (9e-1)
    elsewhere: str = ""  # the heading of another section citing it, if any (9e-1)
    fresh: bool = False  # added by the last Also search (9e-2); not kept with the paper

    @property
    def overall(self) -> float:
        """0–1: the model's relevance first, the data after; the data alone unjudged."""
        if self.relevance is None:
            return self.score
        if self.cited_here:
            return round(self.relevance / 3, 3)  # no search data: the rating alone
        return round(0.65 * self.relevance / 3 + 0.35 * self.score, 3)

    @property
    def owned(self) -> bool:
        """Already in the author's references or library (Zotero)."""
        return (self.item.get(FOUND) or {}).get("where") in ("own", "library")

    @property
    def title(self) -> str:
        return str(self.item.get("title") or "Untitled")

    @property
    def dots(self) -> int:
        """The overall score as 1–5 dots: 80+ five, 60–79 four, 40–59 three, 20–39 two."""
        return max(1, min(5, int(self.overall * 100) // 20 + 1))

    @property
    def byline(self) -> str:
        return who(self.item)

    @property
    def cited(self) -> int | None:
        value = (self.item.get(FOUND) or {}).get("cited")
        return value if isinstance(value, int) else None


@dataclass
class Review:
    """What a search found: the cards by theme, in the themes' order."""

    themes: list[str]
    cited: list[Card] = field(default_factory=list)  # already in the section
    by_theme: dict[str, list[Card]] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)  # said under the cards
    stopped: str = ""  # why it stopped early, if it did
    judged: bool = False  # the model rated the papers (9c)
    target: int = 0  # about how many to tick overall (the dialog's Papers, maybe shrunk)
    shares: dict[str, int] = field(default_factory=dict)  # each theme's part of it
    left_out: int = 0  # papers the model found off-topic, not shown
    # Written into the section (decided 2026-12-27): "" not yet (or rejected: write
    # again), "pending" the text waits as a tracked change (`written_change`), "done"
    # accepted. While written, the cards are read-only and Write is away.
    written: str = ""
    written_change: str = ""
    dismissed: bool = False  # the Lit review tab closed with ✕ (decided 2026-12-28)
    # The text written (its citations out), to see how much of it the section still has:
    # under half, and Write is back (decided 2026-12-28).
    written_text: str = ""

    def written_kept(self, section: str) -> float:
        """0–1: how much of the written text the section still has, word for word in
        any order (rewording keeps most); 1 when nothing was written or it isn't known."""
        wrote = Counter(re.findall(r"\w+", self.written_text.lower()))
        total = sum(wrote.values())
        if not total:
            return 1.0
        have = Counter(re.findall(r"\w+", section.lower()))
        return sum(min(n, have[w]) for w, n in wrote.items()) / total

    def ranked(self) -> list[Card]:
        """The papers found as one list, best first (the By rank view)."""
        found = [c for t in self.themes for c in self.by_theme.get(t, [])]
        return sorted(found, key=lambda c: c.overall, reverse=True)

    def cards(self) -> list[Card]:
        return [*self.cited, *(c for t in self.themes for c in self.by_theme.get(t, []))]

    def ticked(self) -> list[Card]:
        return [c for c in self.cards() if c.ticked]


def cited_cards(cited: list[dict]) -> list[Card]:
    """The papers the section already cites, as ticked cards."""
    return [Card(item=c, theme="", ticked=True, cited_here=True, venue=_venue(c)) for c in cited]


Search = Callable[[str], Awaitable[list[dict]]]
VenueStats = Callable[[list[str]], Awaitable[dict]]


async def run_search(
    themes: list[str],
    search: Search,
    *,
    years: str,
    papers: int,
    venues: str,
    cited: list[dict],
    venue_stats: VenueStats | None = None,
    progress: Callable[[int, int, str], None] | None = None,
    today: date | None = None,
) -> Review:
    """Each theme searched in turn (`progress(done, total, theme)`), the filters applied,
    reprints as one, each paper once (under the theme where it ranks best), about
    `papers` × SHOWN_PER_ASKED kept, taken from the themes in turn; the papers the section
    cites first, ticked."""
    review = Review(themes=list(themes))
    review.cited = cited_cards(cited)
    found: list[tuple[str, dict]] = []
    for done, theme in enumerate(themes):
        if progress:
            progress(done, len(themes), theme)
        for item in one_per_paper(await search(theme)):
            if in_years(item, years, today):
                found.append((theme, item))
    stats: dict = {}
    if venue_stats:
        ids = [str((i.get(FOUND) or {}).get("venue_id") or "") for _, i in found]
        stats = await venue_stats([i for i in ids if i]) or {}
    ranked: list[Card] = []
    for theme, item in found:
        venue = stats.get(str((item.get(FOUND) or {}).get("venue_id") or ""))
        if not venue_fits(item, venues, venue):
            continue
        if any(same_paper(plain(item), plain(c.item)) for c in review.cited):
            continue  # already cited here: its card is above
        card = Card(
            item=item,
            theme=theme,
            score=data_score(item, venue, today),
            venue=(venue.name if venue else "") or _venue(item),
            signals=signals(item, venue, today),
        )
        earlier = next((c for c in ranked if same_paper(plain(c.item), plain(item))), None)
        if earlier is None:
            ranked.append(card)
        elif card.score > earlier.score:
            ranked[ranked.index(earlier)] = card
    ranked.sort(key=lambda c: c.score, reverse=True)
    for theme in themes:
        review.by_theme[theme] = balanced(ranked, themes, max(1, papers) * SHOWN_PER_ASKED)[theme]
    return review


def balanced(ranked: list[Card], themes: list[str], total: int) -> dict[str, list[Card]]:
    """The best `total` cards, taken from the themes in turn (each theme's best first),
    so that one theme with many strong papers doesn't leave the others empty."""
    queues = {t: [c for c in ranked if c.theme == t] for t in themes}
    out: dict[str, list[Card]] = {t: [] for t in themes}
    taken = 0
    while taken < total and any(queues.values()):
        for theme in themes:
            if queues[theme] and taken < total:
                out[theme].append(queues[theme].pop(0))
                taken += 1
    return out
