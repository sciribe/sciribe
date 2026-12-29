"""Help → Command palette (⇧⌘P, polish P3): every menu command, found by typing.

The commands are collected while the menu bar is built (`Palette.group`), so the
palette always matches the menus: the same names, the same shortcuts (read when it
opens, so changed keys show), greyed where the menu is greyed, with its reason. Each
command runs the menu entry's own action. Commands only (decided with the user,
2026-12-27): no recent papers, settings pages or citation styles. Cut, Copy and Paste
are left out: the web engine lets only a click or a key in the text use the clipboard.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from nicegui import ui

from sciribe.core.text import tx
from sciribe.services.statistics import STATS, feature_key
from sciribe.ui.safe import q
from sciribe.ui.theme import MENU_COLLECTOR, Text

MAX_SHOWN = 12  # rows shown at a time; typing narrows them


@dataclass
class Command:
    label: str
    where: str  # "Format" or "Format › Text colour"
    item: Any  # the menu entry: its shortcut and greyed state are read from it
    run: Callable[[], Any] | None
    soon: str | None

    def keys(self) -> str:
        label = getattr(self.item, "keys_label", None)
        return label.text if label is not None else ""

    def why_not(self) -> str | None:
        """Why it can't run now, or None. Greyed menu entries say why in their tooltip."""
        if self.soon:
            return self.soon
        props = getattr(self.item, "props", {})
        if "disable" in props:
            return str(props.get("title") or tx("palette.not_available"))
        return None

    def gone(self) -> bool:
        return bool(getattr(self.item, "is_deleted", False))


def _path(item: Any) -> list[str]:
    """The submenus an entry is in, outermost first (their `palette_label`)."""
    names: list[str] = []
    element = item
    while element is not None:
        slot = getattr(element, "parent_slot", None)
        element = slot.parent if slot is not None else None
        if element is None:
            break
        if getattr(element, "palette_skip", False):
            return ["\0skip"]
        name = getattr(element, "palette_label", None)
        if name:
            names.insert(0, name)
    return names


def matches(command: Command, words: list[str]) -> bool:
    text = f"{command.label} {command.where}".lower()
    return all(word in text for word in words)


def rank(commands: list[Command], query: str) -> list[Command]:
    """Every word typed must appear in the name or the menu; names that start with
    what was typed come first, then the menu order."""
    words = query.lower().split()
    if not words:
        return commands
    found = [c for c in commands if matches(c, words)]
    first = words[0]
    return sorted(
        found,
        key=lambda c: (
            not c.label.lower().startswith(first),
            not any(w.startswith(first) for w in c.label.lower().split()),
        ),
    )


class Palette:
    def __init__(self) -> None:
        self.commands: list[Command] = []
        self.open_now = False

    # Collecting ------------------------------------------------------------
    @contextmanager
    def group(self, name: str) -> Iterator[None]:
        """The menu entries made inside are the `name` menu's commands."""

        def collect(item: Any, label: str, on_click: Callable | None, soon: str | None) -> None:
            path = _path(item)
            if path[:1] == ["\0skip"]:
                return
            if on_click is None and not soon:
                return  # Cut, Copy, Paste, Select all: run in the click itself
            where = " › ".join([name, *path])
            item.feature = feature_key(name, *path, label)
            self.commands.append(Command(label, where, item, on_click, soon))

        token = MENU_COLLECTOR.set(collect)
        try:
            yield
        finally:
            MENU_COLLECTOR.reset(token)

    def available(self) -> list[Command]:
        return [c for c in self.commands if not c.gone()]

    # The box ---------------------------------------------------------------
    def open(self) -> None:
        if self.open_now:
            return
        self.open_now = True
        commands = self.available()
        state = {"shown": commands[:MAX_SHOWN], "index": 0}

        with ui.dialog().props("position=top") as dialog, ui.card().classes("sc-palette"):
            box = (
                ui.input(placeholder=tx("palette.placeholder"))
                .props(f'dense borderless autofocus aria-label="{tx("palette.aria")}"')
                .classes("sc-palette-input w-full")
            )
            rows = ui.element("div").classes("sc-palette-rows").props('role="listbox"')

        def draw() -> None:
            rows.clear()
            shown, index = state["shown"], state["index"]
            with rows:
                if not shown:
                    Text("div", tx("palette.none")).classes("sc-palette-none")
                for n, command in enumerate(shown):
                    why = command.why_not()
                    row = ui.element("div").classes(
                        "sc-palette-row" + (" on" if n == index else "") + (" off" if why else "")
                    )
                    row.props('role="option"' + (f' title="{q(why)}"' if why else ""))
                    row.on("click", lambda c=command: run(c))
                    row.on("mouseenter", lambda n=n: point(n))
                    with row:
                        Text("span", command.label).classes("sc-palette-label")
                        Text("span", command.where).classes("sc-palette-where")
                        Text("span", command.keys()).classes("sc-palette-keys")

        def point(n: int) -> None:
            if n != state["index"]:
                state["index"] = n
                draw()

        def typed(e: Any) -> None:
            state["shown"] = rank(commands, e.value or "")[:MAX_SHOWN]
            state["index"] = 0
            draw()

        def move(step: int) -> None:
            shown = state["shown"]
            if shown:
                state["index"] = (state["index"] + step) % len(shown)
                draw()

        async def run(command: Command | None = None) -> None:
            if command is None:
                shown = state["shown"]
                if not shown:
                    return
                command = shown[state["index"]]
            if command.why_not() or command.run is None:
                return
            dialog.close()
            STATS.count(getattr(command.item, "feature", ""))
            result = command.run()
            if inspect.isawaitable(result):
                await result

        box.on_value_change(typed)
        box.on("keydown.down.prevent", lambda: move(1))
        box.on("keydown.up.prevent", lambda: move(-1))
        box.on("keydown.enter", lambda: run())

        def closed() -> None:
            self.open_now = False
            dialog.delete()

        dialog.on("hide", closed)
        draw()
        dialog.open()
