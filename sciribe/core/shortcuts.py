"""Keyboard shortcuts (PLAN.md §2.5): every action that has one, the keys it
is written with, how they are shown on each system, and what may be chosen.

A shortcut is written once for every system, e.g. "Mod+Shift+S":

- Mod is ⌘ on macOS and Ctrl on Windows and Linux; Alt is ⌥ on macOS.
- The key comes last: a letter, a digit, one of / = - , . ; ' [ ] \\ `, or
  Enter, Tab, Space, Backspace, Delete, Escape, Up, Down, Left, Right, F1–F12.

The keys in use are in keybindings.yaml (shipped defaults plus the user's
changes). Cut, Copy, Paste, Select all, Undo and Redo keep the system's keys.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sciribe.core.text import tx

Scope = Literal["window", "editor", "system"]

MODIFIERS = ("Mod", "Alt", "Shift")  # the order they are written in
NAMED_KEYS = (
    "Enter",
    "Tab",
    "Space",
    "Backspace",
    "Delete",
    "Escape",
    "Up",
    "Down",
    "Left",
    "Right",
    *(f"F{n}" for n in range(1, 13)),
)
PUNCTUATION = "/=-,.;'[]\\`"


@dataclass(frozen=True)
class Action:
    id: str
    label: str
    group: str
    scope: Scope  # window: anywhere in the window; editor: the Word view
    phase: str | None = None  # the phase that brings the action, if it isn't there yet
    keys: str = ""  # system actions only: their fixed keys


GROUPS = ("File", "Edit", "Format", "Insert", "View", "Review", "AI", "Help")

ACTIONS: tuple[Action, ...] = (
    Action("file.new", tx("command.file.new"), "File", "window"),
    Action("file.open", tx("command.file.open"), "File", "window"),
    Action("file.save", tx("command.file.save"), "File", "window"),
    Action("file.save_as", tx("command.file.save_as"), "File", "window"),
    Action("file.close", tx("command.file.close"), "File", "window"),
    Action("file.export", tx("command.file.export"), "File", "window"),
    Action("app.settings", tx("command.app.settings"), "File", "window"),
    Action("edit.undo", tx("command.edit.undo"), "Edit", "system", keys="Mod+Z"),
    Action("edit.redo", tx("command.edit.redo"), "Edit", "system", keys="Mod+Shift+Z"),
    Action("edit.cut", tx("command.edit.cut"), "Edit", "system", keys="Mod+X"),
    Action("edit.copy", tx("command.edit.copy"), "Edit", "system", keys="Mod+C"),
    Action("edit.paste", tx("command.edit.paste"), "Edit", "system", keys="Mod+V"),
    Action("edit.select_all", tx("command.edit.select_all"), "Edit", "system", keys="Mod+A"),
    Action("edit.paste_plain", tx("command.edit.paste_plain"), "Edit", "editor"),  # in both editors
    Action("edit.find", tx("command.edit.find"), "Edit", "window"),
    Action("edit.replace", tx("command.edit.replace"), "Edit", "window"),
    Action("edit.find_next", tx("command.edit.find_next"), "Edit", "window"),
    Action("edit.find_previous", tx("command.edit.find_previous"), "Edit", "window"),
    # The paragraph styles and lists (P2): window actions, as the toolbar's buttons,
    # so they work in both views.
    Action("format.normal", tx("command.format.normal"), "Format", "window"),
    Action("format.heading_1", tx("command.format.heading_1"), "Format", "window"),
    Action("format.heading_2", tx("command.format.heading_2"), "Format", "window"),
    Action("format.heading_3", tx("command.format.heading_3"), "Format", "window"),
    Action("format.bold", tx("command.format.bold"), "Format", "editor"),
    Action("format.italic", tx("command.format.italic"), "Format", "editor"),
    Action("format.underline", tx("command.format.underline"), "Format", "editor"),
    Action("format.strike", tx("command.format.strike"), "Format", "editor"),
    Action("format.subscript", tx("command.format.subscript"), "Format", "editor"),
    Action("format.superscript", tx("command.format.superscript"), "Format", "editor"),
    Action(
        "format.quotation", tx("command.format.quotation"), "Format", "editor"
    ),  # in both editors
    Action("format.bullet_list", tx("command.format.bullet_list"), "Format", "window"),
    Action("format.numbered_list", tx("command.format.numbered_list"), "Format", "window"),
    Action("insert.image", tx("command.insert.image"), "Insert", "window"),
    Action("insert.cross_reference", tx("command.insert.cross_reference"), "Insert", "window"),
    Action(
        "insert.page_break", tx("command.insert.page_break"), "Insert", "editor"
    ),  # in both editors
    Action(
        "insert.column_break", tx("command.insert.column_break"), "Insert", "editor"
    ),  # in both editors
    Action(
        "insert.link", tx("command.insert.link"), "Insert", "editor"
    ),  # in both editors (step 8)
    Action("insert.citation", tx("command.insert.citation"), "Insert", "editor"),  # in both editors
    Action("insert.footnote", tx("command.insert.footnote"), "Insert", "editor"),  # in both editors
    Action("view.switch", tx("command.view.switch"), "View", "window"),
    Action("view.outline", tx("command.view.outline"), "View", "window"),
    Action("view.show_in_pdf", tx("command.view.show_in_pdf"), "View", "window"),
    Action("review.track_changes", tx("command.review.track_changes"), "Review", "window"),
    Action("review.previous_change", tx("command.review.previous_change"), "Review", "editor"),
    Action("review.next_change", tx("command.review.next_change"), "Review", "editor"),
    Action(
        "review.accept_change", tx("command.review.accept_change"), "Review", "editor"
    ),  # then the next
    Action("review.reject_change", tx("command.review.reject_change"), "Review", "editor"),
    Action("review.new_comment", tx("command.review.new_comment"), "Review", "editor"),
    Action(
        "ai.ask", tx("command.ai.ask"), "AI", "editor"
    ),  # the Word view; the LaTeX view in step 10
    Action("help.palette", tx("command.help.palette"), "Help", "window"),
)
BY_ID = {a.id: a for a in ACTIONS}

# Keys the operating system keeps for itself.
RESERVED = {
    "Mod+Q": tx("shortcuts.quits_the_app"),
    "Mod+H": tx("shortcuts.hides_the_app_on_macos"),
    "Mod+M": tx("shortcuts.minimizes_the_window_on_macos"),
    "Mod+Tab": "switches apps",
    "Mod+Space": tx("shortcuts.opens_spotlight_on_macos"),
    "Mod+`": tx("shortcuts.switches_windows_on_macos"),
    "Alt+F4": tx("shortcuts.closes_the_window_on_windows"),
    "Alt+Tab": tx("shortcuts.switches_apps_on_windows_and"),
    "Mod+Y": tx("shortcuts.is_redo_on_windows"),
}


@dataclass(frozen=True)
class Keys:
    mod: bool
    alt: bool
    shift: bool
    key: str


def parse(text: str) -> Keys | None:
    """The keys in `text`, or None if it isn't a shortcut as written above."""
    parts = text.strip().split("+")
    if len(parts) < 1 or not parts[-1]:
        return None
    *mods, key = parts
    if len(set(mods)) != len(mods) or any(m not in MODIFIERS for m in mods):
        return None
    if len(key) == 1:
        if key.isascii() and key.isalpha():
            key = key.upper()
        elif not (key.isdigit() or key in PUNCTUATION):
            return None
    elif key not in NAMED_KEYS:
        return None
    return Keys("Mod" in mods, "Alt" in mods, "Shift" in mods, key)


def canonical(keys: Keys) -> str:
    mods = [m for m, on in zip(MODIFIERS, (keys.mod, keys.alt, keys.shift), strict=True) if on]
    return "+".join([*mods, keys.key])


def normalise(text: str) -> str | None:
    """`text` written the standard way ("shift+mod+s" → "Mod+Shift+S"), or None."""
    words = text.strip().split("+")
    fixed = [w.capitalize() if w.lower() in ("mod", "alt", "shift") else w for w in words]
    keys = parse("+".join(fixed))
    return canonical(keys) if keys else None


_MAC_KEYS = {
    "Enter": "↵",
    "Tab": "⇥",
    "Backspace": "⌫",
    "Delete": "⌦",
    "Escape": "⎋",
    "Up": "↑",
    "Down": "↓",
    "Left": "←",
    "Right": "→",
}


def display(text: str, mac: bool) -> str:
    """How a shortcut is shown: ⇧⌘S on macOS, Ctrl+Shift+S elsewhere."""
    keys = parse(text) if text else None
    if keys is None:
        return ""
    if mac:
        mods = ("⌥" if keys.alt else "") + ("⇧" if keys.shift else "") + ("⌘" if keys.mod else "")
        return mods + (_MAC_KEYS.get(keys.key) or key_name(keys.key))
    mods = [
        tx(f"keys.{m}")
        for m, on in (("ctrl", keys.mod), ("alt", keys.alt), ("shift", keys.shift))
        if on
    ]
    return "+".join([*mods, key_name(keys.key)])


def key_name(key: str) -> str:
    """A named key as the text file says it (Enter, Tab…); letters and F-keys as they are."""
    return tx(f"keys.{key.lower()}") if key in NAMED_KEYS and not key.startswith("F") else key


def problem(text: str) -> str | None:
    """Why these keys can't be a shortcut, or None if they can."""
    keys = parse(text)
    if keys is None:
        return tx("shortcuts.that_isn_t_a_key")
    is_function_key = keys.key.startswith("F") and len(keys.key) > 1
    if not keys.mod and not is_function_key:
        return tx("shortcuts.shortcuts_need_ctrl_on_windows")
    if keys.mod and keys.alt and len(keys.key) == 1 and keys.key.isalpha():
        return tx("shortcuts.with_a_letter_is_ctrl")
    name = canonical(keys)
    if name in RESERVED:
        return tx("shortcuts.the_system_keeps_these_keys", name=RESERVED[name])
    for action in ACTIONS:
        if action.scope == "system" and action.keys == name:
            return tx("shortcuts.these_are_the_system_s", label=action.label)
    return None


def clash(bindings: dict[str, str], action_id: str, text: str) -> str | None:
    """The other action already using these keys, if any."""
    keys = parse(text)
    if keys is None:
        return None
    name = canonical(keys)
    for other, other_keys in bindings.items():
        if other != action_id and other_keys and normalise(other_keys) == name:
            return other
    return None
