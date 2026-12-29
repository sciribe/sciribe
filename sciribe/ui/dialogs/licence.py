"""The licence terms (PLAN.md §2.5.3, Phase 12): asked once at the first start (and again
when they change), before anything else; Help → Licence shows them again."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from nicegui import app, ui

from sciribe.config.paths import state_dir
from sciribe.core.text import document, tx
from sciribe.services.system import open_link
from sciribe.ui.safe import q
from sciribe.ui.theme import HtmlButton, Text

TERMS_VERSION = "0.3"  # raise when text/en/EULA.md changes: everyone is asked again

SUMMARY = tx("licence.free_to_use_this_is")


def _record() -> Path:
    return state_dir() / "licence.json"


def accepted() -> bool:
    try:
        data = json.loads(_record().read_text("utf-8"))
    except (OSError, ValueError):
        return False
    return data.get("version") == TERMS_VERSION


def _accept() -> None:
    _record().parent.mkdir(parents=True, exist_ok=True)
    _record().write_text(json.dumps({"version": TERMS_VERSION}), "utf-8")


def terms_text() -> str:
    """The EULA; it links the PolyForm Shield licence by its URL (the licence allows that)."""
    return document("EULA.md")


GUIDE_SITE = "https://sciribe.org/guide/"


def linked_markdown(text: str, on_guide: Callable[[str, str], object] | None = None) -> ui.markdown:
    """Markdown whose links open in the browser, not in Sciribe's window. A link
    `guide:chapter#task` opens the user guide there (on_guide), or its page on sciribe.org."""

    def follow(href: str) -> None:
        href = href.removeprefix("#")
        if href.startswith("guide:"):
            slug, _, task = href[6:].partition("#")
            if on_guide:
                on_guide(slug, task)
            else:
                open_link(f"{GUIDE_SITE}{slug}.html" + (f"#{task}" if task else ""))
        else:
            open_link(href)

    return (
        # The page's sanitizer drops an unknown scheme, so guide links go in as #guide:…
        ui.markdown(text.replace("](guide:", "](#guide:"))
        .classes("sc-licence-text px-3 text-sm")
        .on(
            "click",
            lambda e: follow(str(e.args)),
            js_handler="(e) => { const a = e.target.closest('a');"
            " if (a) { e.preventDefault(); emit(a.getAttribute('href')); } }",
        )
    )


def _terms(dialog_card: ui.element) -> None:
    with dialog_card:
        with (
            ui.scroll_area()
            .classes("w-full rounded-lg")
            .style("height:340px;border:1px solid var(--sc-line);background:#fbfbfc")
        ):
            linked_markdown(terms_text())


def ask_first(on_accept: Callable[[], object]) -> None:
    """The first start: Accept goes on (`on_accept`), Decline closes Sciribe."""
    if accepted():
        on_accept()
        return
    with ui.dialog().props("persistent") as dialog, ui.card().classes("p-6 gap-3") as card:
        card.style("max-width:640px;width:640px")
        with ui.row().classes("items-center gap-3 no-wrap"):
            ui.image("/sciribe-assets/logo.svg").style("width:40px;height:40px")
            Text("h2", tx("licence.welcome_to_sciribe")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
        ui.label(SUMMARY)
        _terms(card)

        def accept() -> None:
            _accept()
            dialog.close()
            on_accept()

        with ui.row().classes("w-full justify-end gap-2"):
            HtmlButton(tx("licence.decline"), lambda: app.shutdown(), classes="btn").props(
                f'title="{q(tx("licence.close_sciribe"))}"'
            )
            HtmlButton(tx("licence.accept"), accept, classes="pri")
    dialog.open()


def show() -> None:
    """Help → Licence."""
    with ui.dialog() as dialog, ui.card().classes("p-6 gap-3") as card:
        card.style("max-width:640px;width:640px")
        Text("h2", tx("licence.licence")).style("margin:0;font-size:18px;font-weight:600")
        ui.label(SUMMARY)
        _terms(card)
        with ui.row().classes("w-full justify-end"):
            HtmlButton(tx("common.close"), dialog.close, classes="pri")
    dialog.open()


def show_privacy() -> None:
    """The privacy notice (P5d): from Register and Settings → Privacy."""
    show_text(document("PRIVACY.md"))


def show_text(text: str) -> None:
    """A Markdown document in a dialog: the privacy notice, the third-party notices."""
    with ui.dialog() as dialog, ui.card().classes("p-6 gap-3") as card:
        card.style("max-width:640px;width:640px")
        with (
            ui.scroll_area()
            .classes("w-full rounded-lg")
            .style("height:420px;border:1px solid var(--sc-line);background:#fbfbfc")
        ):
            linked_markdown(text)
        with ui.row().classes("w-full justify-end"):
            HtmlButton(tx("common.close"), dialog.close, classes="pri")
    dialog.on("hide", dialog.delete)
    dialog.open()
