"""Keyboard shortcuts (PLAN.md §2.5)."""

from __future__ import annotations

import pytest

from sciribe.config.store import SettingsStore
from sciribe.core import shortcuts
from sciribe.core.events import EventBus
from sciribe.services.settings import SettingsService


def test_written_the_standard_way():
    assert shortcuts.normalise("shift+mod+s") == "Mod+Shift+S"
    assert shortcuts.normalise("Mod+Enter") == "Mod+Enter"
    assert shortcuts.normalise("Mod+Hyper+S") is None
    assert shortcuts.normalise("Mod+Mod+S") is None
    assert shortcuts.normalise("Mod+Ä") is None


@pytest.mark.parametrize(
    ("keys", "mac", "other"),
    [
        ("Mod+Shift+S", "⇧⌘S", "Ctrl+Shift+S"),
        ("Mod+Enter", "⌘↵", "Ctrl+Enter"),
        ("Mod+/", "⌘/", "Ctrl+/"),
        ("Mod+Alt+Shift+=", "⌥⇧⌘=", "Ctrl+Alt+Shift+="),
        ("F5", "F5", "F5"),
    ],
)
def test_shown_for_each_system(keys, mac, other):
    assert shortcuts.display(keys, mac=True) == mac
    assert shortcuts.display(keys, mac=False) == other


@pytest.mark.parametrize(
    ("keys", "fine"),
    [
        ("Mod+L", True),
        ("Mod+Shift+L", True),
        ("F7", True),
        ("Shift+L", False),  # types a capital L
        ("Alt+L", False),  # types a character on macOS
        ("Mod+Alt+L", False),  # Ctrl+Alt+L is AltGr+L on Windows
        ("Mod+Q", False),  # the system's
        ("Mod+C", False),  # Copy keeps the system's keys
        ("Mod+Shift+Z", False),  # Redo
    ],
)
def test_what_may_be_chosen(keys, fine):
    assert (shortcuts.problem(keys) is None) == fine


def test_shipped_shortcuts_are_valid_and_distinct(tmp_path):
    settings = SettingsService(EventBus(), SettingsStore(tmp_path, environ={}))
    keys = settings.shortcuts()
    shipped = settings.get("keybindings").keys
    for action in shortcuts.ACTIONS:
        if action.scope == "system":
            assert action.id not in shipped
            continue
        assert action.id in shipped, f"{action.id} has no default in keybindings.yaml"
        if not keys[action.id]:  # shipped without a shortcut (e.g. Close window)
            continue
        assert shortcuts.problem(keys[action.id]) is None, action.id
        assert shortcuts.clash(keys, action.id, keys[action.id]) is None, action.id
    assert set(shipped) <= set(shortcuts.BY_ID), "keybindings.yaml names unknown actions"


def test_changing_a_shortcut(tmp_path):
    settings = SettingsService(EventBus(), SettingsStore(tmp_path, environ={}))
    settings.set_shortcut("view.switch", "shift+mod+l")
    assert settings.shortcuts()["view.switch"] == "Mod+Shift+L"
    with pytest.raises(ValueError, match="already used for Bold"):
        settings.set_shortcut("view.switch", "Mod+B")
    settings.set_shortcut("view.switch", "Mod+B", swap=True)  # Bold takes Mod+Shift+L
    keys = settings.shortcuts()
    assert (keys["view.switch"], keys["format.bold"]) == ("Mod+B", "Mod+Shift+L")
    settings.set_shortcut("format.bold", "")
    assert settings.shortcuts()["format.bold"] == ""
    with pytest.raises(ValueError, match="AltGr"):
        settings.set_shortcut("format.bold", "Mod+Alt+B")
    with pytest.raises(ValueError, match="system's keys"):
        settings.set_shortcut("edit.copy", "Mod+K")
