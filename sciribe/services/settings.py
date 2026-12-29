"""The user's settings (PLAN.md §10), shared by every window."""

from __future__ import annotations

from typing import Any

from sciribe.config.locale import system_locales
from sciribe.config.store import SettingsError, SettingsStore
from sciribe.core import shortcuts
from sciribe.core.events import EventBus
from sciribe.core.language import LANGUAGES, RETIRED, Language, get_language, match_locale
from sciribe.core.latex.templates import TEMPLATES
from sciribe.core.text import tx


class SettingsService:
    def __init__(self, bus: EventBus | None = None, store: SettingsStore | None = None) -> None:
        self.bus = bus or EventBus()
        self.store = store or SettingsStore()

    @property
    def errors(self) -> list[SettingsError]:
        return self.store.errors

    def get(self, name: str) -> Any:
        return self.store.get(name)

    def set(self, name: str, path: tuple, value: Any) -> None:
        """Change a setting; raises ValueError worded for the user if not allowed."""
        if (name, path) == ("app", ("new_documents", "template")) and not _known(value):
            raise ValueError(tx("settings.there_is_no_template", value=value))
        self.store.set(name, path, value)
        self.bus.publish("settings.changed", file=name, path=path)

    def is_default(self, name: str, path: tuple) -> bool:
        value = self.store.get(name).model_dump()
        for key in path:
            value = value[key]
        return value == self.store.default(name, path)

    def env_var(self, name: str, path: tuple) -> str | None:
        return self.store.env_var(name, path)

    # Keyboard shortcuts (PLAN.md §2.5) --------------------------------------

    def shortcuts(self) -> dict[str, str]:
        """Every action's keys, written the standard way ("" for none)."""
        keys = self.get("keybindings").keys
        out: dict[str, str] = {}
        for action in shortcuts.ACTIONS:
            text = action.keys if action.scope == "system" else keys.get(action.id, "")
            out[action.id] = (shortcuts.normalise(text) or "") if text else ""
        return out

    def set_shortcut(self, action_id: str, text: str, *, swap: bool = False) -> None:
        """Give an action new keys ("" for none). Raises ValueError worded for the
        user. Keys another action has raise ValueError too, unless `swap`: then
        that action takes this one's keys."""
        action = shortcuts.BY_ID[action_id]
        if action.scope == "system":
            raise ValueError(tx("settings.keeps_the_system_s_keys", label=action.label))
        if text:
            normal = shortcuts.normalise(text)
            reason = shortcuts.problem(normal or text)
            if normal is None or reason:
                raise ValueError(reason or tx("settings.that_isn_t_a_key"))
            current = self.shortcuts()
            other = shortcuts.clash(current, action_id, normal)
            if other:
                if not swap:
                    label = shortcuts.BY_ID[other].label
                    raise ValueError(tx("settings.these_keys_are_already_used", label=label))
                self.set("keybindings", ("keys", other), current[action_id])
            text = normal
        self.set("keybindings", ("keys", action_id), text)

    def shortcuts_changed(self) -> bool:
        """Whether any shortcut differs from the shipped one."""
        return not self.is_default("keybindings", ("keys",))

    def reset_shortcuts(self) -> None:
        """Every shortcut back to the shipped one."""
        self.set("keybindings", ("keys",), self.store.default("keybindings", ("keys",)))

    # Values worked out from several settings ------------------------------

    @staticmethod
    def system_language() -> Language:
        return get_language(match_locale(system_locales()))

    def new_document_template(self) -> str:
        """The template new documents start with; an unknown key falls back to the
        shipped default (the file may name a template this version lacks)."""
        key = self.get("app").new_documents.template
        return key if _known(key) else self.store.default("app", ("new_documents", "template"))

    def new_document_language(self) -> str:
        """The language code new documents start in (PLAN.md §2.10)."""
        code = RETIRED.get(
            self.get("app").new_documents.language, self.get("app").new_documents.language
        )
        if code == "system" or code not in LANGUAGES:
            return self.system_language().code
        return code


def _known(key: str) -> bool:
    """A built-in template, or one the user saved (step 7b-2b)."""
    from sciribe.services.template_library import PREFIX, TemplateLibrary

    if key in TEMPLATES:
        return True
    return key.startswith(PREFIX) and TemplateLibrary().get(key) is not None
