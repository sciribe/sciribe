"""Support Sciribe (PLAN.md §2.5.3, P4): from Help → Support Sciribe, and now and then
at start (timed by sciribe.services.support)."""

from __future__ import annotations

from nicegui import ui

from sciribe.core.text import tx
from sciribe.services.support import PAGE, SupportRecord
from sciribe.services.system import open_link
from sciribe.ui.theme import HtmlButton, Text, app_icon

TEXT = tx("support.sciribe_is_free_with_no")
LATER = tx("support.you_can_support_sciribe_any")


def show(record: SupportRecord, asked: bool = False) -> None:
    """The dialog. `asked`: shown by itself at start, with Not now and
    I already support Sciribe."""
    choice = {"made": False}

    def give() -> None:
        choice["made"] = True
        open_link(PAGE)
        record.supporter()
        dialog.close()

    def supporter() -> None:
        choice["made"] = True
        record.supporter()
        dialog.close()

    def hidden() -> None:
        if asked and not choice["made"]:  # Not now, Esc or a click outside
            record.not_now()
        dialog.delete()

    with ui.dialog() as dialog, ui.card().classes("p-6 gap-3 sc-support").style("max-width:480px"):
        with ui.row().classes("items-center gap-2 no-wrap"):
            ui.html(app_icon("heart", 22), sanitize=False).classes("sc-support-heart")
            Text("h2", tx("support.support_sciribe")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
        ui.label(TEXT)
        if asked:
            ui.label(LATER).classes("text-sm").style("color:var(--sc-muted)")
        with ui.row().classes("w-full justify-end gap-2 items-center"):
            if asked:
                HtmlButton(tx("support.i_already_support_sciribe"), supporter, classes="tb link")
                ui.element("div").classes("grow")
                HtmlButton(tx("support.not_now"), dialog.close, classes="btn")
            else:
                HtmlButton(tx("common.close"), dialog.close, classes="btn")
            HtmlButton(tx("support.buy_us_a_coffee"), give, classes="pri")
    dialog.on("hide", hidden)
    if asked:
        record.shown()
    dialog.open()
