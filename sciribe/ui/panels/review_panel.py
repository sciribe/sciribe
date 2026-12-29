"""The side panel's Literature review tab (PLAN.md §12 steps 9b and 9c): the search's
and the judging's progress with Cancel; then the papers the section cites (ticked) and
those found, by theme (first: each theme's share of the target) or by rank, each with
dots, the reasons in words and the AI's one line; about the asked number pre-ticked, the
counts amber below 80% of the target and blue from it; *Write from N selected* (9d),
then each ticked card's folded *✦ Review note*, *Selected only*, and Write greyed while
the review's text waits."""

from __future__ import annotations

from collections.abc import Callable

from nicegui import ui

from sciribe.core.citations.literature import FOUND
from sciribe.core.review.cache import UNNAMED
from sciribe.core.review.judge import OVER, cited_by_theme, colour
from sciribe.core.review.search import Card, Review
from sciribe.core.text import tx
from sciribe.services.system import open_link
from sciribe.ui.panels.references_panel import link_of
from sciribe.ui.safe import q
from sciribe.ui.theme import HtmlButton, Text

NO_TICK = "(e) => { e.preventDefault(); e.stopPropagation(); emit(); }"  # inside the label
VENUE_CHARS = 70  # a longer venue name is cut, the whole on hover

RANKED_NOTE = tx("review_panel.dots_rank_papers_by_citations")
JUDGED_NOTE = tx("review_panel.the_ai_rated_each_paper")
VIEWS = (("theme", tx("review_panel.by_theme")), ("rank", tx("review_panel.by_rank")))
EMPTY = tx("review_panel.find_papers_for_your_paper")


class ReviewPanel:
    def __init__(
        self,
        container: ui.element,
        *,
        on_cancel: Callable[[], object],
        on_write: Callable[[list[Card]], object],
        on_again: Callable[[], object] = lambda: None,
        on_also: Callable[[], object] = lambda: None,
        on_change: Callable[[], object] = lambda: None,
        on_search: Callable[[], object] = lambda: None,
        on_step: Callable[[str], object] = lambda step: None,
    ) -> None:
        self.on_cancel = on_cancel
        self.on_step = on_step  # each step also in the status bar, with its Cancel
        self.on_write = on_write
        self.on_again = on_again  # Search again… (9e-1)
        self.on_also = on_also  # Also search… (9e-2)
        self.on_change = on_change  # a tick changed: kept with the paper (9e-1)
        self.on_search = on_search  # Search… before any search: the dialog
        self.review: Review | None = None
        self.section = ""
        self.closed: set[str] = set()  # the groups folded closed
        self.view = "theme"  # By theme first: the themes' shares and balance (9c)
        self.only = False  # Selected only (9d)
        self.notes_open: set[int] = set()  # the cards whose review note is unfolded
        with container:
            self.body = ui.element("div").classes("sc-review-panel")
        self.show_empty()

    def show_empty(self) -> None:
        self.review = None
        self.body.clear()
        with self.body:
            Text("div", EMPTY).classes("sc-ai-empty")

    def show_cited(self, section: str, cards: list[Card]) -> None:
        """Before any search: the papers the section already cites (an imported or
        hand-written section), from the paper's own references, not judged, no ticks;
        Search… opens the dialog."""
        self.review = None
        self.section = section
        self.body.clear()
        with self.body:
            with ui.element("div").classes("sc-lr-head"):
                Text("span", section).classes("sc-lr-section")
                count = len(cards)
                Text(
                    "span",
                    tx(
                        "review_panel.paper_cited",
                        count=count,
                        n=count,
                    ),
                ).classes("sc-lr-meta")
            with ui.element("div").classes("sc-lr-bar-row"):
                Text("span", tx("review_panel.search_to_find_more_papers")).classes("sc-lr-meta")
                ui.element("span").classes("grow")
                HtmlButton(tx("review_panel.search"), self.on_search, classes="pri")
            with ui.element("div").classes("sc-lr-group"):
                with ui.element("div").classes("sc-lr-group-head"):
                    Text("span", tx("review_panel.cited_in_this_section", count=count)).classes(
                        "sc-lr-group-name"
                    )
                for card in cards:
                    self._card(card, box=False)

    def searching(self, section: str, done: int, total: int, theme: str) -> None:
        """The search's progress: *Searching 2 of 4 themes: “…”*."""
        self._progress(
            section,
            tx("review_panel.searching_of_themes", done=done + 1, total=total),
            done,
            total,
            f"“{theme}”",
        )

    def judging(self, section: str, done: int, total: int) -> None:
        """The judging's progress (9c): *Judging 10 of 45 papers*."""
        self._progress(
            section,
            tx("review_panel.judging_of_papers", done=min(total, done + 1), total=total),
            done,
            total,
            tx("review_panel.the_ai_is_rating_how"),
        )

    def _progress(self, section: str, meta: str, done: int, total: int, line: str) -> None:
        self.section = section
        self.body.clear()
        with self.body:
            with ui.element("div").classes("sc-lr-head"):
                Text("span", section).classes("sc-lr-section")
                Text("span", meta).classes("sc-lr-meta")
            with ui.element("div").classes("sc-lr-progress"):
                ui.element("div").classes("sc-lr-bar").style(
                    f"width:{round(100 * done / max(1, total))}%"
                )
            Text("div", line).classes("sc-lr-theme-now")
        # Cancel only in the status bar (decided 2026-12-29: one control per feature).
        self.on_step(meta)

    def _cancel_button(self) -> None:
        """Cancel (decided 2026-12-28): stops what is running and closes the tab; the
        last search stays with the paper for AI → Literature review."""
        HtmlButton(tx("common.cancel"), self.on_cancel, classes="tb link").props(
            f'title="{q(tx("review_panel.stop_and_close_ai_literature"))}"'
        )

    def show(self, section: str, review: Review) -> None:
        self.section = section
        self.review = review
        self.closed = set()  # all open at first (decided 2026-12-20)
        self.only = False
        self.notes_open = set()
        self.render()

    def working(self, meta: str, done: int, total: int, line: str) -> None:
        """The writing's progress (9d): *Noting 6 of 18 papers*, then *Writing 2 of 5
        paragraphs*."""
        self._progress(self.section, meta, done, total, line)

    def render(self) -> None:
        review = self.review
        if review is None:
            self.show_empty()
            return
        self.body.clear()
        found = sum(len(v) for v in review.by_theme.values())
        with self.body:
            with ui.element("div").classes("sc-lr-head"):
                Text("span", self.section).classes("sc-lr-section")
                Text(
                    "span", tx("review_panel.themes_papers", themes=len(review.themes), found=found)
                ).classes("sc-lr-meta")
                ui.element("span").classes("grow")
                if not review.written:  # written: only a new search (2026-12-27)
                    HtmlButton(
                        tx("review_panel.also_search"), self.on_also, classes="tb link"
                    ).props(f'title="{q(tx("review_panel.more_themes_or_other_filters"))}"')
                HtmlButton(tx("review_panel.search_again"), self.on_again, classes="tb link").props(
                    f'title="{q(tx("review_panel.the_dialog_with_this_search"))}"'
                )
                self._cancel_button()
            if review.stopped:
                Text("div", review.stopped).classes("sc-lr-note")
            for problem in review.problems:
                Text("div", problem).classes("sc-lr-note")
            with ui.element("div").classes("sc-lr-bar-row"):
                with ui.element("div").classes("sc-lr-views"):
                    for key, label in VIEWS:
                        HtmlButton(
                            label, lambda k=key: self._switch(k), classes="sc-lr-view"
                        ).classes("on" if self.view == key else "")
                with ui.element("label").classes("sc-lr-only"):
                    only = ui.element("input").props(
                        'type="checkbox"' + (" checked" if self.only else "")
                    )
                    only.on(
                        "change",
                        lambda e: self._only(bool(e.args)),
                        js_handler="(e) => emit(e.target.checked)",
                    )
                    Text("span", tx("review_panel.selected_only"))
            note = JUDGED_NOTE if review.judged else RANKED_NOTE
            if review.left_out:
                note += tx(
                    "review_panel.off_topic_paper_left_out",
                    left_out=review.left_out,
                    n=review.left_out,
                )
            Text("div", note).classes("sc-lr-meta")
            if review.cited:
                self._group(tx("review_panel.cited_in_this_section_2"), review.cited)
            if self.view == "rank":
                with ui.element("div").classes("sc-lr-group"):
                    for card in review.ranked():
                        if card.ticked or not self.only:
                            self._card(card, theme=True)
            else:
                by, _ = cited_by_theme(review)
                for theme in review.themes:
                    self._group(
                        theme,
                        review.by_theme.get(theme, []),
                        review.shares.get(theme, 0),
                        cited=by.get(theme, 0),
                    )
            self._foot(review)

    def _foot(self, review: Review) -> None:
        count = len(review.ticked())
        with ui.element("div").classes("sc-lr-foot"):
            if review.written == "pending":  # said, not only on hover (9e-1)
                Text(
                    "div",
                    tx("review_panel.the_review_is_in_the"),
                ).classes("sc-lr-over")
                return
            if review.written == "done":
                Text(
                    "div",
                    tx("review_panel.written_into_the_section_search"),
                ).classes("sc-lr-over")
                return
            if review.target and count > OVER * review.target:
                Text("div", tx("review_panel.more_than_you_asked_for")).classes("sc-lr-over")
            with ui.element("div").classes("sc-lr-foot-row"):
                text = (
                    tx("review_panel.of_about_selected", count=count, target=review.target)
                    if review.target
                    else tx("review_panel.selected", count=count)
                )
                Text("span", text).classes(f"sc-lr-count {colour(count, review.target)}")
                ui.element("span").classes("grow")
                write = HtmlButton(
                    tx("review_panel.write_from_selected", count=count),
                    lambda: self.on_write(review.ticked()),
                    classes="pri",
                )
                if not count:
                    write._props["disabled"] = True
                    write._props["title"] = tx("review_panel.tick_the_papers_to_write")

    def _only(self, on: bool) -> None:
        self.only = on
        self.render()

    def _note(self, card: Card) -> None:
        self.notes_open ^= {id(card)}
        self.render()

    def _switch(self, view: str) -> None:
        self.view = view
        self.render()

    def _group(self, name: str, cards: list[Card], share: int = 0, cited: int = 0) -> None:
        closed = name in self.closed
        with ui.element("div").classes("sc-lr-group" + (" closed" if closed else "")):
            head = (
                ui.element("div")
                .classes("sc-lr-group-head")
                .props(f'role="button" aria-expanded="{q(str(not closed).lower())}"')
            )
            head.on("click", lambda n=name: self._fold(n))
            with head:
                ui.icon("chevron_right" if closed else "expand_more").classes("sc-lr-fold")
                Text("span", f"{name} ({len(cards)})").classes("sc-lr-group-name")
                picked = sum(1 for c in cards if c.ticked) + cited  # its cited papers count
                if share:
                    Text("span", tx("review_panel.of_about", picked=picked, share=share)).classes(
                        f"sc-lr-picked {colour(picked, share)}"
                    )
                else:
                    Text("span", tx("review_panel.selected_2", picked=picked)).classes(
                        "sc-lr-picked"
                    )
            if closed:
                return
            if not cards:
                Text("div", tx("review_panel.nothing_found_for_this_theme")).classes("sc-lr-meta")
            for card in cards:
                if card.ticked or not self.only:
                    self._card(card)

    def _fold(self, name: str) -> None:
        self.closed ^= {name}
        self.render()

    def _card(self, card: Card, *, theme: bool = False, box: bool = True) -> None:
        tag = "label" if box else "div"  # no tick before a search: nothing to write yet
        with ui.element(tag).classes("sc-lr-card" + (" on" if card.ticked and box else "")):
            if box:
                locked = self.review is not None and bool(self.review.written)
                tick = ui.element("input").props(
                    'type="checkbox"'
                    + (" checked" if card.ticked else "")
                    + (
                        f' disabled title="{q(tx("literature_review.written_search_again"))}"'
                        if locked
                        else ""
                    )
                )
                tick.on(
                    "change",
                    lambda e, c=card: self._tick(c, bool(e.args)),
                    js_handler="(e) => emit(e.target.checked)",
                )
            with ui.element("div").classes("sc-lr-card-body"):
                Text("span", card.title).classes("sc-lr-title")
                venue = card.venue
                if len(venue) > VENUE_CHARS:
                    venue = venue[: VENUE_CHARS - 1].rstrip() + "…"
                meta = [card.byline, venue]
                if card.item.get("note") == "imported as written":
                    meta.append(tx("review_panel.kept_as_written_by_the"))
                if card.cited is not None:
                    meta.append(tx("review_panel.cited", cited=card.cited))
                link = link_of(card.item)
                with ui.element("div").classes("sc-lr-meta sc-ref-meta") as line:
                    Text("span", " · ".join(m for m in meta if m))
                    if link:
                        label, url = link
                        Text("span", " · ")
                        # A click opens the browser and doesn't tick the card.
                        HtmlButton(label, classes="sc-ref-link").props(
                            f'title="{q(tx("review_panel.open_in_your_web_browser"))}"'
                        ).on(
                            "click",
                            lambda u=url: open_link(u),
                            js_handler=NO_TICK,
                        )
                if venue != card.venue:
                    line._props["title"] = card.venue
                abstract = str(
                    (card.item.get(FOUND) or {}).get("abstract") or card.item.get("abstract") or ""
                )
                if abstract:
                    snippet = Text("div", abstract).classes("sc-ref-abstract")
                    snippet._props["title"] = abstract[:1500]
                if not card.cited_here or card.relevance is not None:
                    with ui.element("div").classes("sc-lr-why"):
                        Text("span", "●" * card.dots + "○" * (5 - card.dots)).classes("sc-lr-dots")
                        tags = ([tx("review_panel.new")] if card.fresh else []) + list(card.signals)
                        if card.cited_here:
                            # Rated like the found papers; its tick stays as the text has it.
                            if card.theme:
                                tags.append(tx("review_panel.fits", theme=card.theme))
                            if not abstract:
                                tags.append(tx("review_panel.rated_from_the_title_only"))
                        if card.elsewhere:
                            tags.append(
                                tx("review_panel.cited_in_another_section")
                                if card.elsewhere == UNNAMED
                                else tx("review_panel.cited_in", elsewhere=card.elsewhere)
                            )
                        if tags:
                            Text("span", " · ".join(tags)).classes("sc-lr-tags")
                    if card.reason:
                        Text("div", f"✦ {card.reason}").classes(
                            "sc-lr-reason" + (" weak" if (card.relevance or 0) < 2 else "")
                        )
                    if theme and not card.cited_here:
                        Text("span", card.theme).classes("sc-lr-theme")
                note = card.note
                if note is not None and card.ticked:
                    shown = id(card) in self.notes_open
                    head = ui.element("div").classes("sc-lr-note-head")
                    head.on("click", lambda c=card: self._note(c), js_handler=NO_TICK)
                    with head:
                        ui.icon("expand_more" if shown else "chevron_right").classes("sc-lr-fold")
                        Text("span", tx("review_panel.review_note_from_the", source=note.source))
                    if shown:
                        body = ui.element("div").classes("sc-lr-note-body")
                        # Reading or selecting the note doesn't tick the card.
                        body.on(
                            "click",
                            lambda: None,
                            js_handler="(e) => { e.preventDefault(); e.stopPropagation(); }",
                        )
                        with body:
                            for label, text in note.lines():
                                with ui.element("div"):
                                    Text("b", f"{label}: ")
                                    Text("span", text)

    def _tick(self, card: Card, on: bool) -> None:
        card.ticked = on
        self.render()
        self.on_change()
