"""More styles… (PLAN.md §3, step 6b-1): a journal or style name typed, the matching
styles of the CSL project listed (searched on this computer), the one clicked downloaded,
kept and chosen for the paper."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import httpx
from nicegui import ui

from sciribe.core.citations import more_styles
from sciribe.core.citations.styles import forget, styles
from sciribe.core.text import tx
from sciribe.ui.theme import HtmlButton, Text

KIND_WORDS = {
    "author-date": tx("more_styles.author_date"),
    "numeric": tx("more_styles.numbered"),
    "note": tx("more_styles.footnotes_not_yet"),
}


def more_styles_dialog(pick: Callable[[str], Any], *, failed: Callable[[], None]) -> None:
    """The search dialog; `pick(key)` with the chosen style once it is kept; `failed()`
    when the internet could not be reached (the connection is checked again)."""
    listed: list[more_styles.Listed] = []
    rows: list[ui.element] = []
    busy = {"on": False}

    with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("width:600px"):
        Text("h2", tx("more_styles.more_citation_styles")).style(
            "margin:0;font-size:18px;font-weight:600"
        )
        box = (
            ui.input(placeholder=tx("more_styles.journal_or_style_name"))
            .props("outlined dense autofocus clearable")
            .classes("w-full")
        )
        status = ui.label(tx("more_styles.getting_the_list_of_styles")).classes("sc-history-meta")
        results = ui.element("div").classes("sc-style-results")
        with ui.row().classes("w-full justify-end"):
            HtmlButton(tx("common.cancel"), dialog.close, classes="btn")

    def draw() -> None:
        results.clear()
        rows.clear()
        if not listed:
            return
        text = box.value or ""
        found = more_styles.search(listed, text)
        if not text.strip():
            status.set_text(tx("more_styles.styles_type_a_name", count=f"{len(listed):,}"))
            return
        status.set_text(tx("more_styles.no_style_by_that_name") if not found else "")
        known = styles()
        with results:
            for style in found:
                have = known.get(style.key)
                note = KIND_WORDS.get(style.kind, style.kind)
                if have:
                    note = f"{note} · {'added' if have.added else tx('more_styles.built_in')}"
                with (
                    ui.element("button")
                    .classes("sc-style-row")
                    .props('type="button"')
                    .on("click", lambda s=style: add(s)) as row
                ):
                    Text("span", style.name).classes("sc-style-name")
                    Text("span", note).classes("sc-style-kind")
                if style.kind == "note":
                    row.props("disabled")
                rows.append(row)

    async def add(style: more_styles.Listed) -> None:
        if busy["on"]:
            return
        if style.key in styles():
            dialog.close()
            pick(style.key)
            return
        busy["on"] = True
        for row in rows:
            row.props("disabled")
        status.set_text(tx("more_styles.adding", name=style.name))
        try:
            xml = await more_styles.download(style.key)
            more_styles.keep(style.key, xml)
        except (httpx.HTTPError, ValueError, OSError):
            busy["on"] = False
            failed()
            status.set_text(tx("more_styles.the_style_couldn_t_be"))
            draw()
            return
        forget()
        dialog.close()
        pick(style.key)

    async def load() -> None:
        nonlocal listed
        try:
            listed = await more_styles.index()
        except (httpx.HTTPError, ValueError, OSError):
            failed()
            status.set_text(tx("more_styles.the_list_of_styles_couldn"))
            return
        draw()

    box.on_value_change(lambda _: draw())
    dialog.on("hide", dialog.delete)
    dialog.open()
    with dialog:
        ui.timer(0.05, load, once=True)
