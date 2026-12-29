"""Keyboard shortcuts in a window (PLAN.md §2.5): the keys each action has, and
every menu entry and tooltip that shows them, kept up to date when the keys
change in Settings."""

from __future__ import annotations

import sys
from collections.abc import Callable
from typing import Any

from nicegui import ui

from sciribe.core import shortcuts
from sciribe.services.settings import SettingsService
from sciribe.ui.safe import q
from sciribe.ui.theme import menu_item

MAC = sys.platform == "darwin"


def key_text(keys: str) -> str:
    """⇧⌘S on macOS, Ctrl+Shift+S on Windows and Linux."""
    return shortcuts.display(keys, MAC)


class KeyLabels:
    def __init__(self, settings: SettingsService) -> None:
        self.settings = settings
        self.keys = settings.shortcuts()
        self._shown: list[Callable[[], None]] = []

    def text(self, action: str) -> str:
        return key_text(self.keys.get(action, ""))

    def tip(self, label: str, action: str) -> str:
        keys = self.text(action)
        return f"{label} ({keys})" if keys else label

    def bindings(self, scope: str) -> dict[str, str]:
        """The keys of the actions that work now, in `scope` (window or editor)."""
        return {
            a.id: self.keys[a.id]
            for a in shortcuts.ACTIONS
            if a.scope == scope and not a.phase and self.keys.get(a.id)
        }

    # Things that show a shortcut ------------------------------------------

    def menu_item(
        self,
        label: str,
        action: str,
        on_click: Callable[[], Any] | None = None,
        *,
        soon: str | None = None,
        icon: str | None = None,
    ):
        item = menu_item(label, on_click, soon=soon, keys=self.text(action), icon=icon)
        self._shown.append(lambda: item.keys_label.set_text(self.text(action)))
        return item

    def tooltip(self, element: ui.element, label: str, action: str) -> None:
        def show() -> None:
            element.props(f'title="{q(self.tip(label, action))}"')

        show()
        self._shown.append(show)

    def refresh(self) -> None:
        """The keys changed in Settings."""
        self.keys = self.settings.shortcuts()
        for show in self._shown:
            show()
