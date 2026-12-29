"""The side panel's History tab (PLAN.md §2.4): every AI action on this paper, newest
first, with what became of it, Show and Reject; and whether the history is saved with
the paper."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from nicegui import ui

from sciribe.core.text import date_text, tx
from sciribe.services.history import AIHistory, HistoryEntry
from sciribe.ui.safe import q
from sciribe.ui.theme import HtmlButton, Text


def when(started: datetime) -> str:
    """14:02 today; 13 Dec 14:02 on another day."""
    clock = started.strftime("%H:%M")
    if started.date() == datetime.now().date():
        return clock
    return date_text(started.date(), clock=clock)


class HistoryPanel:
    def __init__(
        self,
        container: ui.element,
        history: AIHistory,
        *,
        on_show: Callable[[HistoryEntry], object],
        on_reject: Callable[[HistoryEntry], object],
        on_save_changed: Callable[[bool], object],
    ) -> None:
        self.history = history
        self.on_show = on_show
        self.on_reject = on_reject
        with container:
            self.empty = Text("div", tx("history.every_ai_action_on_this")).classes("sc-ai-empty")
            self.list = ui.element("div").classes("sc-history-list")
            with ui.element("label").classes("sc-history-save"):
                self.save = ui.element("input").props('type="checkbox"')
                self.save.on(
                    "change",
                    lambda e: on_save_changed(bool(e.args)),
                    js_handler="(e) => emit(e.target.checked)",
                )
                Text("span", tx("history.save_the_ai_history_with"))
        self._shown: list[tuple] = []

    def set_saved(self, on: bool) -> None:
        self.save._props["checked"] = on
        self.save.update()

    def render(self) -> None:
        """Draw the rows again, if anything shown on them changed."""
        rows = [(e, self.history.status(e)) for e in reversed(self.history.entries)]
        key = [
            (e.id, e.name, e.author, e.excerpt, e.request, e.model, e.seconds, s) for e, s in rows
        ]
        if key == self._shown:
            return
        self._shown = key
        self.empty.visible = not rows
        self.list.clear()
        with self.list:
            for entry, status in rows:
                self._row(entry, status)

    def _row(self, entry: HistoryEntry, status) -> None:
        with ui.element("div").classes("sc-history-row"):
            with ui.element("div").classes("sc-history-head"):
                Text("span", entry.name).classes("sc-history-name")
                who = " · ".join(p for p in (entry.author, when(entry.started)) if p)
                Text("span", who).classes("sc-history-who")
                ui.element("span").classes("grow")
                badge = Text("span", status.label).classes(f"sc-history-status {status.kind}")
                if status.title:
                    # Set directly: a props string breaks on newlines and backslashes
                    # (a compile message, a \\cite in a refusal).
                    badge._props["title"] = status.title
            quote = tx("history.asked", request=entry.request) if entry.request else entry.excerpt
            if quote:
                Text("div", quote).classes("sc-history-quote")
            with ui.element("div").classes("sc-history-foot"):
                meta = entry.model + (
                    f" · {max(entry.seconds, 0.1):.1f} s" if entry.seconds else ""
                )
                Text("span", meta).classes("sc-history-meta")
                ui.element("span").classes("grow")
                if status.can_show:
                    HtmlButton(
                        tx("history.show"), lambda e=entry: self.on_show(e), classes="tb link"
                    ).props(f'title="{q(tx("history.find_it_in_the_text"))}"')
                if status.can_reject:
                    HtmlButton(
                        tx("history.reject"), lambda e=entry: self.on_reject(e), classes="tb link"
                    ).props(f'title="{q(tx("history.reject_its_changes_still_waiting"))}"')
