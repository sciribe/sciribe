"""The side panel's References tab (PLAN.md §3): the paper's references. **Add
reference** (step 1c) takes a DOI, a title or a reference as written in a paper, looked
up and confirmed, or pasted BibTeX, RIS, EndNote or CSL-JSON (step 1a-2), added at once;
**Open file…** adds a library's export. A plain list for now; step 3 makes it Manage
references (each reference's citations, editing…)."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path

from nicegui import run, ui

from sciribe.core.citations import reference_form, tidy
from sciribe.core.citations.literature import (
    FILLABLE,
    FOUND,
    fill_in,
    find_dois,
    found_reliably,
    plain,
    relevance,
    same_paper,
    used_up_text,
)
from sciribe.core.citations.lookup import OFFLINE, Found
from sciribe.core.citations.pdf_reference import pdf_query
from sciribe.core.citations.references import Merged
from sciribe.core.citations.sources import SOURCES, ReferenceSource, SourceState
from sciribe.core.citations.verify import (
    Mark,
    Record,
    Verified,
    fetch,
    id_name,
    ident,
    mark,
    published_doi,
    turned_bad,
    using_source,
)
from sciribe.core.text import tx
from sciribe.services.system import open_link
from sciribe.ui.safe import q
from sciribe.ui.theme import HtmlButton, Text

REFERENCE_TYPES = (tx("references.references_or_a_paper_bib"),)


# How the fields Tidy up fills in are named to the user.
_FIELD_NAMES = {"DOI": "DOI", "container-title": "journal", "issued": "year", "page": "pages",
                "author": "authors", "URL": "web page", "ISSN": "ISSN", "ISBN": "ISBN"}  # fmt: skip


def reference_form_filled(item: dict, match: dict) -> dict:
    """`item` with the empty fields `match` has (its key stays)."""
    return tidy.merged(item, plain(match))


def added_text(added: int, filled: int) -> str:
    """The notice: Added 2 references. · Added 1 reference; filled in 2. · Filled in 1
    reference."""
    if not added:
        return tx("references.filled_in_reference", filled=filled, n=filled)
    text = tx("references.added_reference", added=added, n=added)
    return tx("references.filled_in", text=text, filled=filled) if filled else f"{text}."


def link_of(item: dict) -> tuple[str, str] | None:
    """The card's link (step 4): the DOI, else the PubMed page, else the web page."""
    doi = str(item.get("DOI") or "").strip()
    if doi:
        return doi, f"https://doi.org/{doi}"
    pmid = str(item.get("PMID") or "").strip()
    if pmid.isdigit():
        return tx("references.pubmed", pmid=pmid), f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
    url = str(item.get("URL") or "").strip()
    if url.startswith("https://"):
        return url.removeprefix("https://").split("/")[0], url
    return None


def authors_text(item: dict) -> str:
    """Smith; Smith & Müller; Smith et al. (CSL names: family, or literal)."""
    people = item.get("author") or item.get("editor") or []
    names = [
        " ".join(p for p in (n.get("non-dropping-particle"), n.get("family")) if p)
        or n.get("literal", "")
        for n in people
    ]
    names = [n for n in names if n]
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} & {names[1]}"
    return tx("references.et_al", names=names[0])


def times(count: int) -> str:
    return tx("references.cited_once") if count == 1 else tx("references.cited_times", count=count)


def cited_text(use: dict) -> str:
    """Cited 3 times · Introduction, Methods (at most three sections named)."""
    sections = list(use.get("sections") or [])
    named = ", ".join(sections[:3]) + (f" +{len(sections) - 3}" if len(sections) > 3 else "")
    return times(use["count"]) + (f" · {named}" if named else "")


def year_text(item: dict) -> str:
    parts = (item.get("issued") or {}).get("date-parts") or [[]]
    return str(parts[0][0]) if parts and parts[0] else ""


def reference_summaries(items: list[dict]) -> list[dict]:
    """What the editor shows when completing \\cite keys: key, authors, year, title."""
    return [
        {
            "id": i["id"],
            "authors": authors_text(i),
            "year": year_text(i),
            "title": i.get("title", ""),
        }
        for i in sorted(items, key=sort_key)
    ]


def sort_key(item: dict) -> tuple:
    return (authors_text(item).lower(), year_text(item), item.get("title", "").lower())


class ReferencesPanel:
    def __init__(
        self,
        container: ui.element,
        *,
        references: Callable[[], list[dict]],
        add: Callable[[str], tuple[Merged, list[str], list[dict]]],
        add_items: Callable[[list[dict]], tuple[Merged, list[dict]]],
        is_entries: Callable[[str], bool],
        look_up: Callable[[str], Awaitable[Found]],
        offline: Callable[[], bool],
        remove: Callable[[str], tuple[dict, int] | None],
        remove_citations: Callable[[str, dict, int], Awaitable[object]],
        go_to: Callable[[str], None],
        on_removed: Callable[[int], object],
        edit: Callable[[str, dict[str, str]], tuple[dict, dict, int] | dict],
        apply_edit: Callable[[dict, dict, int], Awaitable[object]],
        swap: Callable[[dict | None, dict | None, int], bool],
        change_references: Callable[[list[dict], dict[str, str]], Awaitable[object]],
        log_added: Callable[[list[dict], str], object],
        pick_file: Callable[[], Awaitable[Path | None]],
        on_changed: Callable[[], object],
        plugin_on: Callable[[str], bool] = lambda key: False,
        open_plugins: Callable[..., object] = lambda key="": None,
        shown: Callable[[], bool] = lambda: True,
        literature: Callable[[], object] = lambda: None,
        open_sources: Callable[..., object] = lambda key="": None,
        verified: Verified | None = None,
        fetch_record: Callable[[str], Awaitable[Record | None]] = fetch,
        notify_bad: Callable[[str, list[str]], object] = lambda text, keys: None,
        by_doi: Callable[[list[str]], Awaitable[Found]] | None = None,
        look_topic: Callable[..., Awaitable[Found]] | None = None,
        openalex_ready: Callable[[], bool] = lambda: True,
        stop_used_up: Callable[[], bool] = lambda: False,
    ) -> None:
        self.references = references
        self.add = add
        self.add_items = add_items
        self.is_entries = is_entries
        self.look_up = look_up
        self.look_topic = look_topic or look_up  # papers on a claim's topic (step 8c-2b)
        self.openalex_ready = openalex_ready  # the user's free key saved (step 8c-2c)
        # Refuse a search OpenAlex couldn't help with once its day's searches are used up
        # (the setting, decided 2026-12-19).
        self.stop_used_up = stop_used_up
        self.offline = offline
        self.remove = remove
        self.remove_citations = remove_citations
        self.go_to = go_to
        self.on_removed = on_removed
        self.edit = edit
        self.apply_edit = apply_edit
        self.swap = swap
        self.change_references = change_references
        self.log_added = log_added
        self.uses: dict[str, dict] = {}  # key -> {count, sections}, from the editor
        self.pick_file = pick_file
        self.on_changed = on_changed
        self.container = container  # dialogs go here, not in a row (rows are redrawn)
        self._tidy_draw: Callable[[], None] | None = None
        # Reference source plugins (step 5c): each one on is checked while the tab is
        # shown; its line says it is connected or what to do.
        self.plugin_on = plugin_on
        self.open_plugins = open_plugins
        self.shown = shown
        # The literature sources switched on (Settings → References, step 7a).
        self.literature = literature
        self.open_sources = open_sources
        self.states: dict[str, SourceState] = {}  # the last known, of those on
        self._checked = 0.0
        self._was_shown = False
        self._checking: set[str] = set()
        # Verification (step 7b-1): the sources' answers, kept on this computer.
        self.verified = verified
        self.fetch_record = fetch_record
        self._verifying = False
        self._unasked: set[str] = set()  # couldn't be asked this time: again at the next chance
        self.notify_bad = notify_bad  # a reference newly retracted… (step 7b-2)
        self.by_doi = by_doi  # a preprint's published version, for Tidy up
        with container:
            with ui.element("div").classes("sc-refs-bar"):
                HtmlButton(tx("references.add_reference"), self.add_dialog, classes="btn")._props[
                    "title"
                ] = tx("references.by_doi_isbn_title_or")
                HtmlButton(tx("references.open_file"), self.open_file, classes="btn").props(
                    f'title="{q(tx("references.references_in_a_bib_ris"))}"'
                )
                HtmlButton(tx("references.tidy_up"), self.tidy, classes="btn")._props["title"] = tx(
                    "references.retracted_or_not_found_published"
                )
            self.empty = Text("div", tx("references.no_references_yet")).classes(
                "sc-ai-empty w-full"
            )
            self.list = ui.element("div").classes("sc-history-list")
            self.plugin_lines = ui.element("div").classes("sc-plugin-lines")
            ui.timer(1.0, self._plugins_tick)
        self._shown: tuple | None = None
        self._draw_plugins()

    # Reference source plugins (step 5c) ----------------------------------------

    def _on(self) -> list[ReferenceSource]:
        return [s for s in SOURCES.values() if self.plugin_on(s.key)]

    async def _plugins_tick(self) -> None:
        """Every second: while the tab is shown, the plugins' states at once when it
        comes into view, then every few seconds."""
        if not self.shown():
            self._was_shown = False
            return
        if self._was_shown and time.monotonic() - self._checked < 4:
            return
        self._was_shown = True
        self._checked = time.monotonic()
        for source in self._on():
            await self.check(source)

    async def check(self, source: ReferenceSource) -> SourceState | None:
        """A plugin's state now (its line redrawn if it changed); None while off."""
        if not self.plugin_on(source.key):
            return None
        if source.key in self._checking:
            return self.states.get(source.key)
        self._checking.add(source.key)
        try:
            state = await source.state()
        finally:
            self._checking.discard(source.key)
        if state != self.states.get(source.key):
            self.states[source.key] = state
            self._draw_plugins()
        return state

    def plugins_changed(self) -> None:
        """A plugin turned on or off (Settings → Plugins): its line follows."""
        self.states = {k: v for k, v in self.states.items() if self.plugin_on(k)}
        self._was_shown = False  # checked again at the next tick
        self._draw_plugins()

    def _draw_plugins(self) -> None:
        """One line (revised 2026-12-16): the plugins on, each with a dot (green,
        orange, red) and its state in a word; else those there are. A click on one opens
        Plugins, where everything is done. To rethink when there are more plugins."""
        on = self._on()
        self.plugin_lines.clear()
        with self.plugin_lines, ui.element("div").classes("sc-plugin-line"):
            with ui.element("span").classes("sc-plugin-text"):
                Text(
                    "span", tx("references.plugins") if on else tx("references.additional_plugins")
                )
                for n, source in enumerate(on or list(SOURCES.values())):
                    state = self.states.get(source.key) if on else None
                    full = (
                        (state.full if state else tx("common.checking"))
                        if on
                        else source.description
                    )
                    # The plugin's status opens Plugins with it marked.
                    link = ui.element("button").classes("sc-plugin-status")
                    link.props(
                        f'type="button" title="{q(full)}" aria-label="{q(source.name)}: {q(full)}"'
                    )
                    link.on("click", lambda k=source.key: self.open_plugins(k))
                    with link:
                        Text("span", ("· " if n else "") + source.name).classes("sc-plugin-name")
                        if on:
                            ui.element("span").classes(
                                f"sc-dot {state.colour if state else 'grey'}"
                            ).props('aria-hidden="true"')
                            if state:
                                Text("span", state.short)
        self._draw_sources_off()

    def _draw_sources_off(self) -> None:
        """The literature sources switched off, named on a line of their own (none
        while all are on); a click opens them in Settings (step 7a)."""
        settings = self.literature()
        if settings is None:
            return
        from sciribe.ui.dialogs.settings import LITERATURE

        off = [(key, name) for key, name, _ in LITERATURE if not getattr(settings, key, True)]
        if getattr(settings, "openalex", True) and not self.openalex_ready():
            # On, but without the user's free key it isn't asked (step 8c-2c).
            with self.plugin_lines, ui.element("div").classes("sc-plugin-line"):
                with ui.element("span").classes("sc-plugin-text"):
                    link = ui.element("button").classes("sc-plugin-status")
                    tip = tx("references.find_citations_and_refine_cite")
                    link.props(f'type="button" title="{q(tip)}"')
                    link.on("click", lambda: self.open_sources("openalex"))
                    with link:
                        Text("span", tx("references.openalex_free_key_needed")).classes(
                            "sc-plugin-name"
                        )
        if not off:
            return
        names = ", ".join(name for _, name in off)
        with self.plugin_lines, ui.element("div").classes("sc-plugin-line"):
            with ui.element("span").classes("sc-plugin-text"):
                Text("span", tx("references.sources_off"))
                link = ui.element("button").classes("sc-plugin-status")
                tip = tx("references.not_searched_change_in_settings", names=names)
                link.props(f'type="button" title="{q(tip)}"')
                link.on("click", lambda k=off[0][0]: self.open_sources(k))
                with link:
                    Text("span", names).classes("sc-plugin-name")

    def sources_changed(self) -> None:
        """A literature source switched on or off: the bottom line follows."""
        self._draw_plugins()

    def _own(self, text: str) -> list[dict]:
        """The paper's references that answer the words (or have the DOI) typed."""
        dois = {d.lower() for d in find_dois(text)}
        scored = []
        for item in self.references():
            doi = str(item.get("DOI") or "").lower()
            score = 2.0 if doi and doi in dois else 0.0 if dois else relevance(item, text)
            if score >= 0.6:
                scored.append((score, item))
        scored.sort(key=lambda pair: -pair[0])
        return [dict(item, **{FOUND: {"where": "own"}}) for _, item in scored[:3]]

    async def _find(
        self,
        text: str,
        *,
        own: bool = True,
        topic: bool = False,
        extras: set[str] | None = None,
        library: bool = True,
    ) -> Found:
        """What the Add box and Tidy up find (PLAN.md §3, step 7a): the paper's own
        references first (not for Tidy up, which looks one of them up), then Zotero's
        (when it is connected), then the online sources' (when there is internet); a
        paper only once, as the first of them found it. `extras`, `library`: the online
        sources and whether the library (Zotero) is asked, when the caller chooses them
        (Literature review, step 9b)."""
        first = self._own(text) if own else []
        for source in self._on() if library else []:
            state = await self.check(source)
            if state and state.ready:
                found = await source.search(text)
                if found.items:
                    where = {"where": "library", "library": source.name}
                    for item in found.items:
                        item = dict(item, **{FOUND: where})
                        if not any(same_paper(item, f) for f in first):
                            first.append(item)
                    break
        if self.offline():
            if first:
                return Found(first, searched=True)
            return Found(problem=OFFLINE)
        if topic and extras is not None:
            online = await self.look_topic(text, extras)
        else:
            online = await (self.look_topic if topic else self.look_up)(text)
        items = list(first)
        mine = {str(r.get("DOI") or "").lower(): r for r in self.references() if r.get("DOI")}
        for item in online.items:
            earlier = next((f for f in items if same_paper(item, f)), None)
            if earlier is None and own and str(item.get("DOI") or "").lower() in mine:
                # One of the paper's references, found online: shown as it is in the paper.
                ref = mine[str(item["DOI"]).lower()]
                earlier = dict(ref, **{FOUND: {"where": "own"}})
                items.append(earlier)
            if earlier is not None:
                # Its details (citations, abstract…) go with the earlier one; for one of
                # the paper's references, also what it can fill in (decided 2026-12-16).
                found = dict(item.get(FOUND) or {}, **(earlier.get(FOUND) or {}))
                if found.get("where") == "own" and "fill" not in found:
                    found["fill"] = fill_in(plain(earlier), plain(item))
                earlier[FOUND] = found
                continue
            items.append(item)
        if online.used_up and not topic and self.stop_used_up() and not found_reliably(items, text):
            # The paper isn't found reliably without OpenAlex: refused, not guessed.
            return Found(problem=used_up_text(), searched=True, used_up=True)
        # Found here but not online: no "nothing was found"; a daily limit is still said.
        problem = online.problem if online.items or not items else ""
        searched = online.searched or bool(first)
        return Found(items, problem, searched=searched, used_up=online.used_up)

    async def _can_look_up(self) -> bool:
        """Online, or Zotero connected (it needs no internet)."""
        if not self.offline():
            return True
        for source in self._on():
            state = await self.check(source)
            if state and state.ready:
                return True
        return False

    def set_uses(self, uses: dict[str, dict]) -> None:
        """Where the paper cites each reference (step 3a), as the editor counts them."""
        self.uses = uses if isinstance(uses, dict) else {}
        self.render()
        if self._tidy_draw:  # Tidy up open: its lists follow the citations
            self._tidy_draw()

    def render(self) -> None:
        items = sorted(self.references(), key=sort_key)
        marks = {i["id"]: self._mark(i) for i in items}
        shown = ([dict(i) for i in items], self.uses, marks)
        if shown != self._shown:
            self._shown = shown
            self.empty.visible = not items
            self.list.clear()
            with self.list:
                for item in items:
                    self._row(item, marks[item["id"]])
        self.verify_soon()

    # Verification (step 7b-1) ---------------------------------------------------

    def citable(self, items: list[dict]) -> list[dict]:
        """Candidates a citation action may cite (step 8): none retracted or withdrawn;
        an outside paper only with an ID that resolves (DOI, arXiv, PubMed, ISBN); one
        of the paper's references not marked retracted, withdrawn or not found."""
        out = []
        for item in items:
            about = item.get(FOUND) or {}
            if about.get("retracted"):
                continue
            if about.get("where") == "own":
                found = self._mark(plain(item))
                if found and (
                    found.state in ("not-found", "gone")
                    or found.record.retracted
                    or found.record.withdrawn
                ):
                    continue
            elif not ident(plain(item)):
                continue
            out.append(item)
        return out

    def _troubled(self) -> list[tuple[str, str]]:
        """References retracted, withdrawn or whose ID isn't found: (key, why)."""
        out = []
        for item in sorted(self.references(), key=sort_key):
            found = self._mark(item)
            if found is None:
                continue
            record = found.record
            if found.state == "not-found":
                out.append((item["id"], tx("references.not_found", id=id_name(record.id))))
            elif found.state == "gone":
                out.append((item["id"], tx("references.no_longer_found")))
            elif record.retracted:
                out.append((item["id"], tx("references.retracted_in", retracted=record.retracted)))
            elif record.withdrawn:
                out.append((item["id"], tx("references.withdrawn_on_arxiv")))
        return out

    def _mark(self, item: dict) -> Mark | None:
        """What the References tab shows about a reference's source (None: nothing yet)."""
        key = ident(item) if self.verified is not None else ""
        record = self.verified.get(key) if key else None
        return mark(item, record, self.verified.kept.get(key, "")) if record else None

    def _to_ask(self) -> list[str]:
        """The IDs not asked about this week."""
        if self.verified is None:
            return []
        keys: list[str] = []
        for item in self.references():
            key = ident(item)
            if key and key not in keys and key not in self._unasked:
                if not self.verified.fresh(key):
                    keys.append(key)
        return keys

    def verify_soon(self, *, again: bool = False) -> None:
        """Ask the sources about the references not checked this week (just added, or the
        paper opened, or the internet back: `again` asks those that couldn't be asked),
        in the background, one at a time. Nothing while offline."""
        if again:
            self._unasked.clear()
        if self._verifying or self.offline() or not self._to_ask():
            return
        self._verifying = True
        with self.container:
            ui.timer(0.1, self._verify, once=True)

    async def _verify(self) -> None:
        arxiv = 0.0
        bad: list[tuple[str, str]] = []  # (ID, what) turned bad since the last check
        try:
            while (keys := self._to_ask()) and not self.offline():
                key = keys[0]
                if key.startswith("arxiv:"):  # arXiv asks for 3 s between requests
                    await asyncio.sleep(max(0.0, 3.0 - (time.monotonic() - arxiv)))
                    arxiv = time.monotonic()
                record = await self.fetch_record(key)
                if record is None:  # offline or busy: asked again later
                    self._unasked.add(key)
                    continue
                what = turned_bad(self.verified.get(key), record)
                if what:
                    bad.append((key, what))
                self.verified.put(record)
                self.render()
                if self._tidy_draw:
                    self._tidy_draw()
        finally:
            self._verifying = False
            if bad:
                self._say_bad(bad)

    def _say_bad(self, bad: list[tuple[str, str]]) -> None:
        """Once, when a check finds a reference newly retracted, withdrawn or no longer
        found (step 7b-2): with Show."""
        refs = {ident(r): r for r in self.references()}
        found = [(refs[k], what) for k, what in bad if k in refs]
        if not found:
            return
        keys = [r["id"] for r, _ in found]
        if len(found) == 1:
            item, what = found[0]
            who = " ".join(p for p in (authors_text(item), year_text(item)) if p) or item["id"]
            text = {
                "retracted": tx("references.was_retracted_since_it_was", who=who),
                "withdrawn": tx("references.was_withdrawn_on_arxiv_since", who=who),
                "gone": tx("references.is_no_longer_found_at", who=who),
            }[what]
        else:
            text = tx("references.references_were_retracted_withdrawn_or", found=len(found))
        self.notify_bad(text, keys)

    @staticmethod
    def _date(stamp: str) -> str:
        try:
            when = datetime.fromisoformat(stamp).astimezone()
        except ValueError:
            return ""
        return f"{when.day} {when:%b %Y}"

    def _marks(self, item: dict, found: Mark | None) -> None:
        """The flags under a reference, in words (step 7b-1)."""
        if found is None:
            return
        record = found.record
        tags: list[tuple[str, str]] = []  # (text, hover)
        if found.state == "not-found":
            name = id_name(record.id)
            tags.append(
                (
                    tx("references.not_found_2", name=name),
                    tx("references.doesn_t_know_this_check", source=record.source, name=name),
                )
            )
        elif found.state == "gone":
            when = self._date(record.last_found)
            tags.append(
                (
                    tx("references.no_longer_found_2"),
                    tx("references.no_longer_has_it_last", source=record.source, when=when),
                )
            )
        if record.found and record.retracted:
            tags.append(
                (
                    tx("references.retracted"),
                    tx(
                        "references.retracted_in_retraction_watch_through",
                        retracted=record.retracted,
                    ),
                )
            )
        if record.found and record.withdrawn:
            tags.append(
                (
                    tx("references.withdrawn"),
                    tx("references.withdrawn_on_arxiv_2", withdrawn=record.withdrawn),
                )
            )
        if not tags and found.state != "differs":
            return
        with ui.element("div").classes("sc-ref-tags"):
            if found.state == "differs":
                HtmlButton(
                    tx("references.details_differ"),
                    lambda k=item["id"]: self._differs(k),
                    classes="sc-ref-tag warn",
                )._props["title"] = tx("references.the_title_or_first_author", source=record.source)
            for text, tip in tags:
                tag = Text("span", text).classes("sc-ref-tag bad")
                tag._props["title"] = tip

    def _differs(self, key: str) -> None:
        """*Details differ*: the reference beside the source, to use the source's or keep
        the reference as it is (it then isn't asked about until it changes)."""
        refs = self.references()
        index = next((i for i, r in enumerate(refs) if r["id"] == key), None)
        if index is None:
            return
        item = refs[index]
        found = self._mark(item)
        if found is None or not found.differs:
            return
        source = found.record.source
        with (
            self.container,
            ui.dialog() as dialog,
            ui.card().classes("p-6 gap-3").style("width:600px"),
        ):
            Text("h2", tx("references.details_differ")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            with ui.element("div").classes("sc-differs"):
                for what, mine, theirs in found.differs:
                    Text("div", what).classes("sc-differs-what")
                    Text("div", tx("references.yours")).classes("sc-differs-who")
                    Text("div", mine or "—")
                    Text("div", source).classes("sc-differs-who")
                    Text("div", theirs or "—")

            def keep() -> None:
                self.verified.keep(found.record.id, item)
                dialog.close()
                self.render()

            async def use() -> None:
                dialog.close()
                await self._apply(
                    [{"before": item, "after": using_source(item, found.record), "index": index}]
                )

            with ui.row().classes("w-full items-center gap-2"):
                ui.element("div").classes("grow")
                HtmlButton(tx("references.keep_mine"), keep, classes="btn").props(
                    f'title="{q(tx("references.keep_your_details_not_asked"))}"'
                )
                HtmlButton(tx("references.use_s", source=source), use, classes="pri")
        dialog.on("hide", dialog.delete)
        dialog.open()

    def highlight(self, keys: list[str]) -> None:
        """References shown and marked for a moment (a click on a citation, or on an
        entry in the References section): the first scrolled to, all marked."""
        ui.run_javascript(
            "setTimeout(() => { const keys = " + json.dumps(keys) + ";"
            " const rows = [...document.querySelectorAll('.sc-ref-row')]"
            ".filter(r => keys.includes(r.dataset.key)); if (!rows.length) return;"
            " rows[0].scrollIntoView({block: 'nearest', behavior: 'smooth'});"
            " rows.forEach(r => r.classList.add('sc-ref-flash'));"
            " setTimeout(() => rows.forEach(r => r.classList.remove('sc-ref-flash')), 1600);"
            " }, 60)"
        )

    def _row(self, item: dict, found: Mark | None = None) -> None:
        with (
            ui.element("div")
            .classes("sc-history-row sc-ref-row")
            .props(f'data-key="{q(item["id"])}"')
        ):
            with ui.element("div").classes("sc-history-head"):
                who = " · ".join(p for p in (authors_text(item), year_text(item)) if p)
                Text("span", who or tx("references.no_author")).classes("sc-history-name")
                ui.element("span").classes("grow")
                key = Text("span", item["id"]).classes("sc-ref-key")
                key._props["title"] = tx(
                    "references.its_key_for_cite"
                )  # .props() reads \ as an escape
                flagged = found is not None and (found.record.retracted or found.record.withdrawn)
                if found is not None and found.state == "verified" and not flagged:
                    ok = Text("span", "✓").classes("sc-ref-ok")
                    when = self._date(found.record.checked)
                    ok._props["title"] = tx(
                        "references.verified_at_title_and_first",
                        source=found.record.source,
                        when=when,
                    )
            if item.get("title"):
                title = Text("div", item["title"]).classes("sc-ref-title")
                title._props["title"] = item["title"]  # one line; the whole title on hover
            where = (
                item.get("container-title") or item.get("publisher") or ""
            )  # a book: its publisher
            link = link_of(item)
            if where or link:
                with ui.element("div").classes("sc-history-meta sc-ref-meta"):
                    if where:
                        Text("span", where)
                    if link:
                        label, url = link
                        if where:
                            Text("span", " · ")
                        HtmlButton(label, lambda u=url: open_link(u), classes="sc-ref-link").props(
                            f'title="{q(tx("references.open_in_your_web_browser"))}"'
                        )
            self._marks(item, found)
            with ui.element("div").classes("sc-history-foot"):
                use = self.uses.get(item["id"]) or {}
                if use.get("count"):
                    go = HtmlButton(cited_text(use), lambda k=item["id"]: self.go_to(k))
                    go.classes("tb link sc-ref-cited").props(
                        f'title="{q(tx("references.go_to_the_next_citation"))}"'
                    )
                else:
                    Text("span", tx("references.not_cited")).classes("sc-history-meta")
                ui.element("span").classes("grow")
                HtmlButton(
                    tx("references.edit"), lambda k=item["id"]: self._edit(k), classes="tb link"
                ).props(f'title="{q(tx("references.edit_its_details"))}"')
                HtmlButton(
                    tx("common.remove"), lambda k=item["id"]: self._remove(k), classes="tb link"
                ).props(f'title="{q(tx("references.remove_it_from_the_paper"))}"')

    async def _remove(self, key: str) -> None:
        """Remove; a cited reference only with its citations (decided 2026-12-15), so
        none is left as [?]."""
        use = self.uses.get(key) or {}
        count = use.get("count", 0)
        if count and not await self._confirm_remove(use):
            return
        found = next(((i, r) for i, r in enumerate(self.references()) if r["id"] == key), None)
        if not found:
            return
        index, item = found
        # The citations first, in the editor's Undo with the reference (ref_log.js).
        await self.remove_citations(key, item, index)
        if self.remove(key):
            self._changed()
            self.on_removed(count)

    def _edit(self, key: str) -> None:
        """The form (step 3b, decided 2026-12-15: a form only); a changed key is renamed
        in every citation, in the editor's Undo with the change (ref_log.js)."""
        item = next((r for r in self.references() if r["id"] == key), None)
        if not item:
            return
        values = reference_form.form_values(item)
        inputs: dict[str, ui.element] = {}
        with (
            self.container,
            ui.dialog() as dialog,
            ui.card().classes("p-6 gap-3").style("width:640px"),
        ):
            Text("h2", tx("references.edit_reference")).style(
                "margin:0;font-size:18px;font-weight:600"
            )

            def field(name: str, label: str) -> ui.input:
                box = ui.input(label, value=values[name]).props("outlined dense").classes("grow")
                inputs[name] = box
                return box

            with ui.row().classes("w-full gap-3 no-wrap"):
                kind = (
                    ui.select(
                        reference_form.type_options(values["type"]),
                        value=values["type"],
                        label=tx("references.type"),
                    )
                    .props("outlined dense")
                    .classes("grow")
                )
                inputs["type"] = kind
                field("key", tx("references.key")).style("max-width:220px")
            inputs["authors"] = (
                ui.textarea(tx("references.authors"), value=values["authors"])
                .props(f'outlined dense rows=3 hint="{q(tx("references.authors_hint"))}"')
                .classes("w-full")
            )
            field("title", tx("references.title")).classes("w-full")
            container = field("container", reference_form.container_label(values["type"]))
            container.classes("w-full")
            kind.on_value_change(
                lambda e: container.props(f'label="{q(reference_form.container_label(e.value))}"')
            )
            with ui.row().classes("w-full gap-3 no-wrap"):
                for name, label in (
                    ("year", tx("references.year")),
                    ("volume", tx("references.volume")),
                    ("issue", tx("references.issue")),
                ):
                    field(name, label).style("width:0")
                field("pages", tx("references.pages")).style("width:0")
            with ui.row().classes("w-full gap-3 no-wrap"):
                field("doi", tx("references.doi")).style("width:0")
                field("url", tx("references.url")).style("width:0")
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), dialog.close, classes="btn")
                HtmlButton(tx("common.save"), lambda: save(), classes="pri")

            async def save() -> None:
                typed = {name: str(box.value or "") for name, box in inputs.items()}
                result = self.edit(key, typed)
                for box in inputs.values():
                    box.props(remove=tx("references.error_error_message"))
                if isinstance(result, dict):
                    for name, text in result.items():
                        box = inputs.get(name)
                        if box:
                            box._props["error"] = True
                            box._props["error-message"] = text
                            box.update()
                    return
                before, after, index = result
                if before != after:
                    # The citations first, in the editor's Undo with the change.
                    await self.apply_edit(before, after, index)
                    if self.swap(before, after, index):
                        self._changed()
                        if after["id"] != before["id"]:
                            self.highlight([after["id"]])
                dialog.close()

        dialog.on("hide", dialog.delete)
        dialog.open()

    # Tidy up (step 5b) ----------------------------------------------------------

    async def _apply(self, ops: list[dict], renames: dict[str, str] | None = None) -> None:
        """Changes to the references: in the editor's Undo first (with their citations
        renamed), then in the paper."""
        if not ops:
            return
        await self.change_references(ops, renames or {})
        for op in ops:
            self.swap(op["before"], op["after"], op["index"])
        self._changed()

    def tidy(self) -> None:
        """What could be better, each fixed with one click, each fix one step in the
        editor's Undo (decided 2026-12-16)."""
        with (
            self.container,
            ui.dialog() as dialog,
            ui.card().classes("p-6 gap-2").style("width:680px;max-width:90vw"),
        ):
            Text("h2", tx("references.tidy_up")).style("margin:0;font-size:18px;font-weight:600")
            body = ui.element("div").classes("sc-tidy w-full")
            with ui.row().classes("w-full justify-end"):
                HtmlButton(tx("common.close"), dialog.close, classes="pri")

        def refs() -> dict[str, tuple[int, dict]]:
            return {r["id"]: (i, r) for i, r in enumerate(self.references())}

        def head(text: str) -> None:
            Text("div", text).classes("sc-tidy-head")

        def row(text: str, tip: str = "") -> ui.element:
            line = ui.element("div").classes("sc-tidy-row")
            with line:
                label = Text("span", text).classes("sc-tidy-text")
                if tip:
                    label._props["title"] = tip
            return line

        def draw() -> None:
            body.clear()
            have = refs()
            uses = self.uses
            found = False
            with body:
                troubled = self._troubled()
                if troubled:
                    found = True
                    head(tx("references.retracted_withdrawn_or_not_found"))
                    for key, why in troubled:
                        n = (uses.get(key) or {}).get("count", 0)
                        cited = times(n).lower() if n else tx("references.not_cited_2")
                        text = f"{key} · {why} · {cited}"
                        with row(text, (have[key][1].get("title") or "") if key in have else ""):
                            if n:
                                HtmlButton(
                                    tx("references.go_to"), lambda k=key: go(k), classes="tb link"
                                ).props(f'title="{q(tx("references.closes_tidy_up_and_selects"))}"')
                            HtmlButton(
                                tx("common.remove"), lambda k=key: remove_one(k), classes="tb link"
                            ).props(f'title="{q(tx("references.remove_it_and_its_citations"))}"')
                newer = [
                    (k, doi)
                    for k, (_, r) in have.items()
                    if (
                        doi := published_doi(
                            r, self.verified.get(ident(r)) if self.verified else None
                        )
                    )
                ]
                if newer:
                    found = True
                    head(tx("references.published_version_available"))
                    for key, doi in newer:
                        with row(
                            tx("references.published_as", key=key, doi=doi),
                            have[key][1].get("title") or "",
                        ):
                            switch = HtmlButton(tx("references.use_it"), classes="tb link")
                            switch._props["title"] = tx(
                                "references.its_published_version_s_details"
                            )
                            switch.on(
                                "click", lambda k=key, d=doi, b=switch: use_published(k, d, b)
                            )
                pairs = tidy.duplicates([r for _, r in have.values()])
                if pairs:
                    found = True
                    head(tx("references.possibly_the_same_paper_twice"))
                    for a, b in pairs:
                        # The key kept: the one cited more, else the first.
                        count = lambda k: (uses.get(k) or {}).get("count", 0)  # noqa: E731
                        keep, other = (b, a) if count(b) > count(a) else (a, b)
                        title = have[keep][1].get("title", "")
                        with row(tx("references.and", other=other, keep=keep, title=title), title):
                            HtmlButton(
                                tx("references.merge_into", keep=keep),
                                lambda k=keep, o=other: merge(k, o),
                                classes="tb link",
                            ).props(f'title="{q(other)} is removed, its citations cite {q(keep)}"')
                lacking = [(k, tidy.missing(r)) for k, (_, r) in have.items()]
                lacking = [(k, m) for k, m in lacking if m]
                if lacking:
                    found = True
                    head(tx("references.missing_details"))
                    for key, what in lacking:
                        with row(tx("references.no", key=key, what=", ".join(what))):
                            find = HtmlButton(tx("references.look_up"), classes="tb link")
                            find.on("click", lambda k=key, b=find: look_up(k, b))
                uncited = [k for k in have if not (uses.get(k) or {}).get("count")]
                if uncited:
                    found = True
                    head(tx("references.not_cited"))
                    shown = ", ".join(uncited[:12]) + (
                        tx("references.and_more", uncited=len(uncited) - 12)
                        if len(uncited) > 12
                        else ""
                    )
                    with row(shown, ", ".join(uncited)):
                        HtmlButton(
                            tx(
                                "references.remove",
                                uncited="it"
                                if len(uncited) == 1
                                else tx("references.all", uncited=len(uncited)),
                            ),
                            lambda u=list(uncited): remove(u),
                            classes="tb link",
                        )
                unknown = [(k, u.get("count", 0)) for k, u in uses.items() if k not in have]
                if unknown:
                    found = True
                    head(tx("references.cited_not_in_the_references"))
                    for key, n in unknown:
                        with row(f"{key} · {times(n).lower()}"):
                            HtmlButton(
                                tx("references.go_to"), lambda k=key: go(k), classes="tb link"
                            ).props(f'title="{q(tx("references.closes_tidy_up_and_selects"))}"')
                shouting = [k for k, (_, r) in have.items() if tidy.in_capitals(r)]
                if shouting:
                    found = True
                    head(tx("references.names_in_capitals"))
                    with row(", ".join(shouting)):
                        HtmlButton(
                            tx(
                                "references.fix",
                                shouting="it"
                                if len(shouting) == 1
                                else tx("references.all_2", shouting=len(shouting)),
                            ),
                            lambda s=list(shouting): fix_names(s),
                            classes="tb link",
                        )
                if not found:
                    Text("div", tx("references.nothing_to_tidy_up")).classes("sc-tidy-none")

        def go(key: str) -> None:
            """The citation is behind the dialog: it closes first, and the editor takes
            the focus once the dialog has handed it back to the Tidy up button."""
            dialog.close()
            with self.container:  # not in the dialog, which goes when it closes
                ui.timer(0.35, lambda: self.go_to(key), once=True)

        async def merge(keep: str, other: str) -> None:
            have = refs()
            (ik, kept), (io, gone) = have[keep], have[other]
            ops = [
                {"before": kept, "after": tidy.merged(kept, gone), "index": ik},
                {"before": gone, "after": None, "index": io},
            ]
            await self._apply(ops, {other: keep})
            draw()

        async def remove(keys: list[str]) -> None:
            have = refs()
            ops = [{"before": have[k][1], "after": None, "index": have[k][0]} for k in keys]
            ops.sort(key=lambda op: -op["index"])  # Undo puts them back lowest first
            await self._apply(ops)
            draw()

        async def remove_one(key: str) -> None:
            await self._remove(key)  # asks first when it is cited
            draw()

        async def use_published(key: str, doi: str, button: HtmlButton) -> None:
            """The preprint replaced by its published version, the key kept so the
            citations stay right; one step in Undo."""
            if self.by_doi is None or not await self._can_look_up():
                ui.notify(OFFLINE, type="warning")
                return
            button.set_text(tx("references.looking_up"))
            button.props("disabled")
            try:
                found = await self.by_doi([doi])
            finally:
                if not button.is_deleted:
                    button.set_text(tx("references.use_it"))
                    button.props(remove="disabled")
            if not found.items:
                ui.notify(
                    found.problem or tx("references.the_published_version_could_not"),
                    type="warning",
                )
                return
            index, item = refs()[key]
            after = dict(plain(found.items[0]), id=key)
            await self._apply([{"before": item, "after": after, "index": index}])
            draw()

        async def fix_names(keys: list[str]) -> None:
            have = refs()
            ops = [
                {"before": have[k][1], "after": tidy.names_fixed(have[k][1]), "index": have[k][0]}
                for k in keys
            ]
            await self._apply(ops)
            draw()

        async def look_up(key: str, button: HtmlButton) -> None:
            """Its details from doi.org (with a DOI) or Crossref, shown to confirm;
            only its empty fields are filled in."""
            index, item = refs()[key]
            if not await self._can_look_up():
                ui.notify(OFFLINE, type="warning")
                return
            people = item.get("author") or item.get("editor") or [{}]
            name = people[0].get("family") or people[0].get("literal") or ""
            query = item.get("DOI") or f"{item.get('title', '')} {name}".strip()
            if not query:
                ui.notify(tx("references.it_has_no_doi_or"), type="warning")
                return
            button.set_text(tx("references.looking_up"))  # greyed out until the answer comes
            button.props("disabled")
            try:
                found = await self._find(query, own=False)
            finally:
                if not button.is_deleted:
                    button.set_text(tx("references.look_up"))
                    button.props(remove="disabled")
            if not found.items:
                ui.notify(found.problem or tx("references.nothing_was_found"), type="warning")
                return
            with (
                self.container,
                ui.dialog() as pick,
                ui.card().classes("p-6 gap-3").style("width:600px"),
            ):
                Text("h2", tx("references.fill_in", key=key)).style(
                    "margin:0;font-size:18px;font-weight:600"
                )
                choices = []
                for match in found.items[:3]:
                    filled = reference_form_filled(item, match)
                    if filled != item:
                        choices.append((match, filled))
                if not choices:
                    ui.label(tx("references.nothing_to_add_the_match"))
                for match, filled in choices:
                    added = [f for f in filled if f not in item or not item.get(f)]
                    with ui.element("div").classes("sc-tidy-match"):
                        who = " · ".join(p for p in (authors_text(match), year_text(match)) if p)
                        Text("div", who).classes("sc-history-name")
                        Text("div", match.get("title", "")).classes("sc-ref-title")
                        Text(
                            "div",
                            tx("references.adds")
                            + ", ".join(_FIELD_NAMES.get(f, f) for f in added),
                        ).classes("sc-history-meta")
                        HtmlButton(
                            tx("references.fill_in_2"), lambda f=filled: use(f), classes="tb link"
                        )

                async def use(filled: dict) -> None:
                    pick.close()
                    await self._apply([{"before": item, "after": filled, "index": index}])
                    draw()

                with ui.row().classes("w-full justify-end"):
                    HtmlButton(tx("common.cancel"), pick.close, classes="btn")
            pick.on("hide", pick.delete)
            pick.open()

        def closed() -> None:
            self._tidy_draw = None
            dialog.delete()

        draw()
        self._tidy_draw = draw
        dialog.on("hide", closed)
        dialog.open()

    async def _confirm_remove(self, use: dict) -> bool:
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:480px"):
            Text("h2", tx("references.remove_this_reference")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            where = ", ".join(use.get("sections") or [])
            ui.label(f"{times(use['count'])}{': ' + where if where else ''}.")
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: dialog.submit(False), classes="btn")
                HtmlButton(
                    tx("references.remove_reference_and_its_citations"),
                    lambda: dialog.submit(True),
                    classes="pri",
                )
        dialog.on("hide", dialog.delete)
        return bool(await dialog)

    def _added(self, text: str) -> None:
        merged, problems, changes = self.add(text)
        self._report(merged, changes, problems)

    def _report(self, merged: Merged, changes: list[dict], problems: list[str] = ()) -> None:
        """What was added: one step in the editor's Undo (step 3b-2), and a notice
        with Undo, as for a removal; a summary too when something needs a look (step
        5a)."""
        if changes:
            self._changed()
            self.log_added(changes, added_text(merged.added, merged.filled))
        elif not problems:
            ui.notify(tx("references.already_in_the_references_unchanged"))
        if problems or merged.renamed or merged.duplicates:
            self._summary(problems, merged)

    def _summary(self, problems: list[str], merged: Merged) -> None:
        with (
            self.container,
            ui.dialog() as dialog,
            ui.card().classes("p-6 gap-3").style("width:520px"),
        ):
            Text("h2", tx("references.imported_with_notes")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            ui.label(
                added_text(merged.added, merged.filled)
                if merged.added + merged.filled
                else tx("references.nothing_was_added")
            )
            sections = [
                (tx("references.could_not_be_read"), list(problems)),
                (tx("references.key_used_by_another_paper"),
                 [f"{old} → {new}" for old, new in merged.renamed]),
                (tx("references.possibly_the_same_paper_twice"),
                 [tx("references.and_2", new=new, old=old) for new, old in merged.duplicates]),
            ]  # fmt: skip
            with ui.element("div").classes("sc-import-notes"):
                for title, lines in sections:
                    if not lines:
                        continue
                    Text("div", title).classes("sc-import-head")
                    for line in lines[:20]:
                        Text("div", line).classes("sc-import-line")
                    if len(lines) > 20:
                        Text("div", tx("references.and_more_2", lines=len(lines) - 20)).classes(
                            "sc-import-line"
                        )
            with ui.row().classes("w-full justify-end"):
                HtmlButton(tx("common.ok"), dialog.close, classes="pri")
        dialog.on("hide", dialog.delete)
        dialog.open()

    def _changed(self) -> None:
        self.render()
        self.on_changed()

    def add_dialog(self, text: str = "") -> None:
        """One box for any way of adding (decided 2026-12-15): pasted entries are added
        at once; a DOI, PubMed ID, title or written reference is looked up and shown to
        confirm. With `text` (read from a PDF), it is looked up at once."""
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("width:640px"):
            Text("h2", tx("references.add_reference")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            entry = ui.element("div").classes("w-full flex flex-col gap-3")
            pick = ui.element("div").classes("w-full flex flex-col gap-2")
            pick.visible = False
            with entry:
                box = (
                    ui.textarea(
                        value=text,
                        placeholder=tx("references.a_doi_an_isbn_a"),
                    )
                    .props("outlined autofocus rows=7")
                    .classes("w-full")
                )
                note = Text("div", "").classes("sc-ref-note")
                note.visible = False
                # Refused while OpenAlex is used up: its setting, one click away.
                used_up = ui.element("button").classes("sc-ref-note sc-link-note")
                used_up.props('type="button"')
                used_up.on("click", lambda: self.open_sources("openalex"))
                with used_up:
                    Text("span", tx("references.open_the_openalex_setting"))
                used_up.visible = False
                with ui.row().classes("w-full items-center gap-2"):
                    ui.element("div").classes("grow")
                    HtmlButton(tx("common.cancel"), dialog.close, classes="btn")
                    find = HtmlButton(tx("common.add"), lambda: run(), classes="pri")

            def say(text: str) -> None:
                note.set_text(text)
                note.visible = bool(text)

            async def run() -> None:
                text = (box.value or "").strip()
                if not text:
                    return
                if self.is_entries(text):
                    dialog.close()
                    self._added(text)
                    return
                if not await self._can_look_up():
                    say(OFFLINE)
                    return
                say("")
                used_up.visible = False
                find.set_text(tx("references.looking_up"))
                find.props("disabled")
                try:
                    found = await self._find(text)
                finally:
                    find.set_text(tx("common.add"))
                    find.props(remove="disabled")
                if not found.items:
                    say(found.problem)
                    used_up.visible = found.used_up
                    return
                self._choices(pick, found, dialog, back=lambda: show(choosing=False))
                show(choosing=True)

            def show(*, choosing: bool) -> None:
                entry.visible = not choosing
                pick.visible = choosing

        dialog.open()
        if text:
            ui.timer(0.1, run, once=True)

    def _choices(self, pick: ui.element, found: Found, dialog: ui.dialog, back) -> None:
        """The references found, to tick and add (step 7a): the paper's own first, with
        Show instead of a tick, and a tick (off) to fill in what it lacks when the copy
        found has it; each with what the search found about it. Every DOI's ticked; of a
        search's matches only the best. Add is greyed while nothing is ticked."""
        ticks: list[tuple[ui.checkbox, dict]] = []
        adding: list[HtmlButton] = []

        def ticked() -> None:
            if not adding:
                return
            if any(tick.value for tick, _ in ticks):
                adding[0].props(remove="disabled")
            else:
                adding[0].props("disabled")

        pick.clear()
        with pick:
            Text(
                "div", tx("references.best_matches") if found.searched else tx("references.found")
            ).classes("sc-ref-note")
            if found.problem:
                Text("div", found.problem).classes("sc-ref-note")
            if found.searched and not self.openalex_ready():
                # Works without OpenAlex, with fewer abstracts and citation counts (8c-2c).
                note = ui.element("button").classes("sc-ref-note sc-link-note")
                note.props('type="button"')
                note.on("click", lambda: self.open_sources("openalex"))
                with note:
                    Text("span", tx("references.add_a_free_openalex_key"))
            # The best match ticked, unless it is already in the paper: then none.
            first = bool(found.items) and (found.items[0].get(FOUND) or {}).get("where") != "own"
            with ui.element("div").classes("sc-ref-choices"):
                for item in found.items:
                    about = item.get(FOUND) or {}
                    own = about.get("where") == "own"
                    fill = about.get("fill") or {}
                    with ui.element("label").classes("sc-ref-choice"):
                        if own and not fill:
                            ui.element("span").classes("sc-ref-tick-space")
                        else:
                            ticks.append(
                                (
                                    ui.checkbox(
                                        value=not own and (not found.searched or first),
                                        on_change=ticked,
                                    ).props("dense"),
                                    fill or item,
                                )
                            )
                            first = False
                        with ui.element("div").classes("grow").style("min-width: 0"):
                            self._match_text(item, about)
                            if fill:
                                names = ", ".join(FILLABLE[k] for k in FILLABLE if k in fill)
                                Text("div", tx("references.can_fill_in", names=names)).classes(
                                    "sc-ref-fill"
                                )
                        if own:
                            with ui.element("div").classes("sc-ref-own"):
                                Text("span", tx("references.already_in_your_references")).classes(
                                    "sc-ref-have"
                                )
                                HtmlButton(
                                    tx("references.show"),
                                    lambda i=item: self._show_own(i, dialog),
                                    classes="tb link",
                                ).props(f'title="{q(tx("references.show_it_in_the_references"))}"')
                        elif about.get("where") == "library":
                            Text(
                                "span", tx("references.in", library=about.get("library", ""))
                            ).classes("sc-ref-have")

            def add() -> None:
                chosen = [plain(item) for tick, item in ticks if tick.value]
                if not chosen:
                    return
                dialog.close()
                self._report(*self.add_items(chosen))  # (merged, changes)

            with ui.row().classes("w-full items-center gap-2"):
                ui.element("div").classes("grow")
                HtmlButton(tx("common.back"), back, classes="btn")
                adding.append(HtmlButton(tx("common.add"), add, classes="pri"))
            ticked()

    @staticmethod
    def _match_text(item: dict, about: dict) -> None:
        """A match: authors and year, title, where it appeared and how often it is
        cited, the start of its abstract, and what to know (open access, a preprint,
        retracted); the sources that found it on hover."""
        who = " · ".join(x for x in (authors_text(item), year_text(item)) if x)
        Text("div", who or tx("references.no_author")).classes("sc-history-name")
        title = Text("div", item.get("title", "")).classes("sc-ref-title")
        title._props["title"] = item.get("title", "")
        cited = about.get("cited")
        where = [item.get("container-title") or item.get("publisher") or ""]
        if isinstance(cited, int):
            where.append(f"cited {cited:,}" if cited != 1 else tx("references.cited_once_2"))
        meta = Text("div", " · ".join(x for x in where if x)).classes("sc-history-meta")
        if about.get("sources"):
            meta._props["title"] = tx("references.found_in") + ", ".join(about["sources"])
        abstract = str(about.get("abstract") or "")
        if abstract:
            snippet = Text("div", abstract).classes("sc-ref-abstract")
            snippet._props["title"] = abstract[:1500]
        tags = []
        if about.get("retracted"):
            tags.append(
                (tx("references.retracted"), "bad", tx("references.this_paper_was_retracted"))
            )
        if about.get("preprint"):
            tags.append((tx("references.preprint"), "", tx("references.not_peer_reviewed_yet")))
        if about.get("open"):
            tags.append(
                (tx("references.open_access"), "", tx("references.a_free_copy_is_available"))
            )
        if tags:
            with ui.element("div").classes("sc-ref-tags"):
                for text, kind, tip in tags:
                    Text("span", text).classes(f"sc-ref-tag {kind}").props(f'title="{q(tip)}"')

    def _show_own(self, item: dict, dialog: ui.dialog) -> None:
        """A match that is already one of the paper's references: shown in the list."""
        key = item.get("id") or ""
        doi = str(item.get("DOI") or "").lower()
        if doi:
            key = next(
                (r.get("id") for r in self.references() if str(r.get("DOI", "")).lower() == doi),
                key,
            )
        dialog.close()
        if key:
            self.highlight([key])

    async def open_file(self) -> None:
        path = await self.pick_file()
        if path is None:
            return
        if path.suffix.lower() == ".pdf":
            # A paper (step 3c): its DOI or title read from the first page and looked
            # up, shown to confirm like any lookup. The PDF is not kept.
            query = await run.io_bound(pdf_query, path)
            if not query:
                ui.notify(tx("references.no_doi_or_title_could"), type="warning")
                return
            self.add_dialog(query)
            return
        try:
            text = path.read_text("utf-8", errors="replace")
        except OSError as exc:
            ui.notify(
                tx("references.could_not_be_read_2", name=path.name, exc=exc.strerror or exc),
                type="warning",
            )
            return
        self._added(text)


async def plugin_action(source: ReferenceSource, action: str) -> None:
    """A plugin's button: its site, or its app started. Also on the Plugins page."""
    if action == "get":
        open_link(source.site)
    elif action == "open" and not await run.io_bound(source.open_app):
        ui.notify(tx("references.could_not_be_started", name=source.name), type="warning")
