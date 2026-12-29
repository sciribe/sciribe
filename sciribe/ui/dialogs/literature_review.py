"""Literature review's dialog (PLAN.md §2.4, §12 step 9a-1): the section it is for,
the introduction it works from, the paper's keywords, what to do (write the section,
extend it, build on the selected text), the Focus (optional; it steers the search themes,
step 9a-3) and the search's filters, fields with defaults (step 9a-2). Continue goes to the
second step, the search themes, proposed by the model and edited by the author (9a-3);
Search goes on with them. Without a Related work
section (none holds the Literature review role and none is a candidate) it offers to add
one after the introduction. Search, at the end, gives the section the role (§12 step 9).

The checks are the dialog's; the search and the writing come with the next steps."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

from nicegui import ui

from sciribe.core.review.themes import MAX_THEMES
from sciribe.core.text import tx
from sciribe.ui.safe import q
from sciribe.ui.theme import HtmlButton, Text, app_icon

INTRO_MIN_WORDS = 100  # "the introduction is written", as for Suggest title (§2.4)
KEYWORDS_NEEDED = 5  # or the paper's limit, when that is lower (step 9)

MODES = {
    "write": tx("literature_review.write_the_section"),
    "extend": tx("literature_review.extend_what_s_there"),
    "build": tx("literature_review.build_on_the_selected_text"),
}


# The search's filters (step 9a-2): applied to the search, not to the themes.
YEARS = {
    "5": tx("literature_review.last_5_years"),
    "10": tx("literature_review.last_10_years"),
    "20": tx("literature_review.last_20_years"),
    "any": tx("literature_review.any_year"),
}
PAPERS = {
    10: tx("literature_review.about_10"),
    20: tx("literature_review.about_20"),
    30: tx("literature_review.about_30"),
    50: tx("literature_review.about_50"),
}
VENUES = {
    "any": tx("literature_review.any"),
    "peer_reviewed": tx("literature_review.peer_reviewed_only"),
    "high_impact": tx("literature_review.high_impact_only"),
}
SOURCES = {
    "openalex": tx("literature_review.openalex"),
    "arxiv": "arXiv",
    "pubmed": tx("literature_review.pubmed"),
    "zotero": tx("literature_review.zotero"),
}


def default_search() -> dict:
    """The filters before the user changes them: the last 10 years, about 20 papers,
    any venue, every source."""
    return {"years": "10", "papers": 20, "venues": "any", "sources": list(SOURCES)}


def keywords_needed(limit: int) -> int:
    """How many keywords Literature review needs: 5, or the paper's limit if lower."""
    return min(KEYWORDS_NEEDED, limit) if limit else KEYWORDS_NEEDED


def modes_for(data: dict) -> list[str]:
    """What the dialog offers: writing an empty section; extending one with text;
    building on text selected in it."""
    target = data.get("target") or {}
    out = ["extend"] if target.get("words") else ["write"]
    if data.get("selection"):
        out.append("build")
    return out


def not_ready(data: dict, limit: int) -> str:
    """Why it can't go on yet, or "" when it can."""
    intro = data.get("intro") or {}
    if (intro.get("words") or 0) < INTRO_MIN_WORDS:
        return tx("literature_review.write_the_introduction_first")
    keywords = data.get("keywords")
    if keywords is None:
        return tx("literature_review.add_the_keywords_field_first")
    need = keywords_needed(limit)
    if len(keywords) < need:
        return tx("literature_review.add_at_least_keywords_first", need=need)
    return ""


def search_summary(search: dict) -> str:
    """The filters in one line, under the themes."""
    parts = [
        YEARS.get(search.get("years"), ""),
        tx("literature_review.about_papers", papers=search.get("papers")),
    ]
    if search.get("venues") != "any":
        parts.append(VENUES.get(search.get("venues"), "").lower())
    parts.append(", ".join(SOURCES[k] for k in search.get("sources", []) if k in SOURCES))
    return " · ".join(p for p in parts if p)


def search_not_ready(search: dict) -> str:
    """Why the filters can't be used, or "" when they can."""
    return "" if search.get("sources") else tx("literature_review.tick_at_least_one_source")


class ReviewDialog:
    """`load()` the paper's data again (after a change); `add_section()` adds the
    literature review section; `set_section(id)` gives that heading the role (on
    Search, the review started); `suggest_keywords()` runs Suggest keywords; `limit` the most
    keywords the paper allows; `section_name` the template's name for the section;
    `propose_themes(choices)` asks the model for the themes (None: it failed, said
    already); `on_search(choices, themes)` goes on with the mode, the Focus, the filters
    and the themes."""

    def __init__(
        self,
        data: dict,
        *,
        limit: int,
        section_name: str,
        load: Callable[[], Awaitable[dict | None]],
        add_section: Callable[[], Awaitable[dict | None]],
        set_section: Callable[[str], Awaitable[bool]],
        suggest_keywords: Callable[[], Awaitable[None]],
        propose_themes: Callable[[dict], Awaitable[list[str] | None]],
        on_search: Callable[[dict, list[str]], Any],
        previous: dict | None = None,
        also: bool = False,
        most_themes: int = MAX_THEMES,
        budget: int = 0,
    ) -> None:
        self.budget = budget  # the template's words for the section (9e-1)
        self.most_themes = most_themes  # the template's length has room for these
        self.data = data
        self.limit = limit
        self.section_name = section_name
        self.load = load
        self.add_section = add_section
        self.set_section = set_section
        self.suggest_keywords = suggest_keywords
        self.propose_themes = propose_themes
        self.on_search = on_search
        self.step = "form"  # or "themes"
        self.themes: list[str] = []
        self.proposed: list[str] = []
        self.proposed_for: dict = {}
        self.task: asyncio.Task | None = None
        self.mode = ""
        self.focus = ""
        self.search = default_search()
        if previous:  # Search again (9e-1): the last search's choices and themes
            self._prefill(previous)
        self.also = also  # Also search (9e-2): straight to the themes, adding papers
        if also and self.themes:
            self.step = "themes"
        with ui.dialog() as self.dialog, ui.card().classes("sc-guide sc-review"):
            with ui.element("div").classes("sc-guide-head"):
                Text("h3", tx("literature_review.literature_review"))
                with HtmlButton("", self.dialog.close, classes="tb icon").props(
                    f'aria-label="{q(tx("common.close"))}" '
                    f'title="{q(tx("literature_review.close_esc"))}"'
                ):
                    ui.html(app_icon("dismiss", 18), sanitize=False).style("display:flex")
            self.body = ui.element("div").classes("sc-guide-body")
        self.dialog.on("hide", self._closed)
        self._show()
        self.dialog.open()

    def _prefill(self, previous: dict) -> None:
        choices = previous.get("choices") or {}
        modes = modes_for(self.data)
        self.mode = choices.get("mode") if choices.get("mode") in modes else modes[0]
        self.focus = str(choices.get("focus") or "")
        for key in self.search:
            if key in choices:
                self.search[key] = choices[key]
        self.themes = [str(t) for t in previous.get("themes") or []]
        self.proposed = list(self.themes)
        # Continue with the same choices shows these themes again, not new ones.
        self.proposed_for = self._choices() if self.themes else {}

    def _closed(self) -> None:
        if self.task and not self.task.done():
            self.task.cancel()  # closed while the themes were being proposed
        self.dialog.delete()

    def _show(self) -> None:
        self.body.clear()
        with self.body:
            if self.step == "themes":
                self._themes()
            elif not self.data.get("target"):
                self._no_section()
            else:
                self._form()

    # ------------------------------------------------------------------ no section
    def _no_section(self) -> None:
        """No section holds the role and none is a candidate: add one after the
        introduction."""
        intro = self.data.get("intro")
        Text("p", tx("literature_review.this_paper_has_no_section")).classes("sc-guide-text")
        with ui.element("div").classes("sc-review-foot"):
            if intro:
                where = (
                    tx("literature_review.after", heading=intro["heading"])
                    if intro.get("heading")
                    else tx("literature_review.after_the_introduction")
                )
                add = HtmlButton(
                    tx("literature_review.add", section_name=self.section_name, where=where),
                    None,
                    classes="pri",
                )
                add.on("click", lambda: self._add(add))
            else:
                Text("span", tx("literature_review.write_the_introduction_first")).classes(
                    "sc-review-why"
                )

    async def _add(self, button: HtmlButton) -> None:
        button.props(add="disabled")
        button.text = tx("literature_review.adding")
        data = await self.add_section()
        if data:
            self.data = data
        self._show()

    # ------------------------------------------------------------------ the form
    def _form(self) -> None:
        data = self.data
        target = data["target"]
        intro = data.get("intro") or {}
        keywords = data.get("keywords")
        need = keywords_needed(self.limit)
        modes = modes_for(data)
        if self.mode not in modes:
            self.mode = modes[0]
        with ui.element("div").classes("sc-review-rows"):
            Text("span", tx("literature_review.section")).classes("sc-review-label")
            Text("span", target["heading"] or self.section_name).classes("sc-review-value")

            Text("span", tx("literature_review.works_from")).classes("sc-review-label")
            words = intro.get("words") or 0
            with ui.element("div").classes("sc-review-value"):
                name = intro.get("heading") or tx("literature_review.the_introduction")
                if words >= INTRO_MIN_WORDS:
                    Text("span", tx("literature_review.words", name=name, words=words))
                else:
                    Text("span", tx("literature_review.write_the_introduction_first_2")).classes(
                        "sc-review-off"
                    )
                    Text(
                        "span",
                        tx(
                            "literature_review.at_least_words_it_has",
                            intro_min_words=INTRO_MIN_WORDS,
                            words=words,
                        ),
                    )

            Text("span", tx("literature_review.keywords")).classes("sc-review-label")
            with ui.element("div").classes("sc-review-value"):
                if keywords is None:
                    Text("span", tx("literature_review.this_paper_has_no_keywords")).classes(
                        "sc-review-off"
                    )
                else:
                    if keywords:
                        Text("span", " · ".join(keywords))
                    if len(keywords) < need:
                        with ui.element("div").classes("sc-review-need"):
                            Text(
                                "span",
                                tx(
                                    "literature_review.of_the_needed",
                                    keywords=len(keywords),
                                    need=need,
                                ),
                            ).classes("sc-review-off")
                            if words >= INTRO_MIN_WORDS:
                                suggest = HtmlButton(
                                    tx("literature_review.suggest_keywords"),
                                    None,
                                    classes="btn sc-review-suggest",
                                )
                                suggest.on("click", lambda: self._suggest(suggest))

            Text("span", tx("literature_review.what_to_do")).classes("sc-review-label")
            with ui.element("div").classes("sc-review-value sc-review-modes"):
                for mode in modes:
                    with ui.element("label").classes("sc-review-mode"):
                        box = ui.element("input").props(
                            f'type="radio" name="sc-review-mode" value="{q(mode)}"'
                            + (" checked" if mode == self.mode else "")
                        )
                        box.on("change", lambda m=mode: setattr(self, "mode", m))
                        Text("span", MODES[mode])
                if "extend" in modes:
                    has, budget = target.get("words") or 0, self.budget
                    left = budget - has
                    Text(
                        "span",
                        tx("literature_review.the_section_has_about_words", has=has, budget=budget)
                        if budget and left < 100
                        else tx("literature_review.extend_adds_about_words_from", left=left)
                        if budget
                        else tx("literature_review.extend_adds_paragraphs_from_papers"),
                    ).classes("sc-review-hint")

            Text("span", tx("literature_review.focus")).classes("sc-review-label")
            with ui.element("div").classes("sc-review-value"):
                focus = (
                    ui.input(placeholder=tx("literature_review.for_example_how_platforms_handle"))
                    .props("outlined dense")
                    .classes("sc-review-focus")
                )
                focus.value = self.focus
                focus.on_value_change(lambda e: setattr(self, "focus", e.value or ""))
                Text(
                    "span",
                    tx("literature_review.optional_what_this_review_should"),
                ).classes("sc-review-hint")

            Text("span", tx("literature_review.search")).classes("sc-review-label")
            with ui.element("div").classes("sc-review-value sc-review-search"):
                with ui.element("div").classes("sc-review-filters"):
                    for key, options, label in (
                        ("years", YEARS, tx("literature_review.years")),
                        ("papers", PAPERS, tx("literature_review.papers")),
                        ("venues", VENUES, tx("literature_review.venues")),
                    ):
                        ui.select(
                            options,
                            value=self.search[key],
                            label=label,
                            on_change=lambda e, k=key: self._set(k, e.value),
                        ).props("dense outlined options-dense").classes("sc-review-select")
                with ui.element("div").classes("sc-review-sources"):
                    Text("span", tx("literature_review.sources")).classes("sc-review-hint")
                    for key, label in SOURCES.items():
                        ui.checkbox(
                            label,
                            value=key in self.search["sources"],
                            on_change=lambda e, k=key: self._source(k, e.value),
                        ).props("dense")

        if not target.get("set"):
            Text(
                "p",
                tx("literature_review.starting_the_review_makes_your", heading=target["heading"]),
            ).classes("sc-review-note")
        why = not_ready(data, self.limit) or search_not_ready(self.search)
        with ui.element("div").classes("sc-review-foot"):
            if why:
                Text("span", why).classes("sc-review-why")
            go = HtmlButton(tx("literature_review.continue"), self._continue, classes="pri")
            if why:
                go._props["disabled"] = True
                go._props["title"] = why

    async def _suggest(self, button: HtmlButton) -> None:
        button.props(add="disabled")
        button.text = tx("literature_review.suggesting")
        await self.suggest_keywords()
        data = await self.load()
        if data:
            self.data = data
        self._show()

    def _set(self, key: str, value: Any) -> None:
        self.search[key] = value

    def _source(self, key: str, on: bool) -> None:
        sources = [
            k for k in SOURCES if (k == key and on) or (k != key and k in self.search["sources"])
        ]
        was_ready = not search_not_ready(self.search)
        self.search["sources"] = sources
        if was_ready != (not search_not_ready(self.search)):
            self._show()  # Continue greyed or back, with the reason

    def _choices(self) -> dict:
        return {"mode": self.mode, "focus": self.focus.strip(), **self.search}

    async def _continue(self) -> None:
        if not_ready(self.data, self.limit) or search_not_ready(self.search):
            return
        self.step = "themes"
        if self.themes and self._choices() == self.proposed_for:
            self._show()  # back and on again, nothing changed: the themes as they were
            return
        await self._propose()

    # ------------------------------------------------------------------ the themes
    async def _propose(self) -> None:
        self.proposed_for = self._choices()
        self.task = asyncio.ensure_future(self.propose_themes(self.proposed_for))
        self._show()  # "Proposing themes…"
        try:
            themes = await self.task
        except asyncio.CancelledError:
            return
        finally:
            self.task = None
        self.proposed = list(themes or [])
        self.themes = list(self.proposed)
        self._show()

    def _themes(self) -> None:
        busy = self.task is not None
        Text("p", tx("literature_review.search_themes")).classes("sc-review-step")
        with ui.element("div").classes("sc-review-themes"):
            if busy:
                Text("span", tx("literature_review.proposing_themes")).classes("sc-review-hint")
            elif not self.themes:
                Text("span", tx("literature_review.no_themes_were_proposed_add")).classes(
                    "sc-review-hint"
                )
            for index, theme in enumerate(self.themes):
                with ui.element("div").classes("sc-review-theme"):
                    box = ui.input(value=theme).props("dense borderless").classes("grow")
                    box.on_value_change(lambda e, i=index: self._edit(i, e.value or ""))
                    with HtmlButton("", lambda i=index: self._drop(i), classes="tb icon").props(
                        f'aria-label="{q(tx("literature_review.remove_this_theme"))}" '
                        f'title="{q(tx("literature_review.remove_this_theme"))}"'
                    ):
                        ui.html(app_icon("dismiss", 16), sanitize=False).style("display:flex")
            if not busy and len(self.themes) < self.most_themes:
                HtmlButton(
                    tx("literature_review.add_a_theme"),
                    self._add_theme,
                    classes="tb link sc-review-add",
                )
            elif not busy:
                Text(
                    "span",
                    tx("literature_review.at_most_themes_for_this", most_themes=self.most_themes),
                ).classes("sc-review-hint")
        said = (
            tx("literature_review.new_or_changed_themes_are")
            if self.also
            else tx("literature_review.each_theme_is_searched_separately")
        )
        Text("span", f"{said} {search_summary(self.search)}").classes("sc-review-hint")
        with ui.element("div").classes("sc-review-foot"):
            self.why = Text("span", "").classes("sc-review-why")
            back = HtmlButton(tx("literature_review.back"), self._back, classes="btn")
            again = HtmlButton(tx("literature_review.suggest_again"), self._again, classes="btn")
            self.go = HtmlButton(tx("literature_review.search"), self._search, classes="pri")
            if busy:
                for button in (back, again, self.go):
                    button._props["disabled"] = True
        if not busy:
            self._ready()

    def _ready(self) -> None:
        why = (
            ""
            if any(t.strip() for t in self.themes)
            else tx("literature_review.add_at_least_one_theme")
        )
        self.why.text = why
        if why:
            self.go.props(f'disabled title="{q(why)}"')
        else:
            self.go.props(remove="disabled title")

    def _edit(self, index: int, text: str) -> None:
        if index < len(self.themes):
            self.themes[index] = text
            self._ready()

    def _drop(self, index: int) -> None:
        del self.themes[index]
        self._show()

    def _add_theme(self) -> None:
        self.themes.append("")
        self._show()

    def _back(self) -> None:
        self.step = "form"
        self._show()

    async def _again(self) -> None:
        if [t.strip() for t in self.themes if t.strip()] != self.proposed and self.themes:
            with ui.dialog() as ask, ui.card().classes("sc-guide"):
                Text("p", tx("literature_review.replace_your_themes_with_new")).classes(
                    "sc-guide-text"
                )
                with ui.element("div").classes("sc-review-foot"):
                    HtmlButton(tx("common.cancel"), lambda: ask.submit(False), classes="btn")
                    HtmlButton(tx("common.replace"), lambda: ask.submit(True), classes="pri")
            replace = await ask
            ask.delete()
            if not replace:
                return
        await self._propose()

    async def _search(self) -> None:
        themes = [t.strip() for t in self.themes if t.strip()]
        if not themes:
            return
        # Starting the review, at the end of the dialog, makes the section the paper's
        # literature review (its role); Cancel or closing before leaves it as it was.
        target = self.data.get("target") or {}
        if not target.get("set") and not await self.set_section(target.get("id") or ""):
            return
        self.dialog.close()
        self.on_search(self._choices(), themes)
