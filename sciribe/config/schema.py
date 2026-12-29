"""The settings files and what each may hold (PLAN.md §10.2).

The shipped values are in sciribe/defaults/<name>.yaml; these models only say
what is allowed. Files for later phases (citations, captions) are added with
their phase.
"""

from __future__ import annotations

import re
from typing import Annotated, Any, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

VERSION = 1  # the format version every file is written in


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


# app.yaml -------------------------------------------------------------------


class NewDocuments(_Section):
    template: str  # a template key, e.g. ieee-conference (checked against the templates)
    language: str  # "system" (the computer's language) or a code such as en-GB
    spellcheck: bool
    view: Literal["word", "latex"]


class Saving(_Section):
    autosave: bool
    autosave_delay_seconds: int = Field(ge=1, le=60)
    recovery_interval_seconds: int = Field(ge=10, le=600)
    folder: str  # "" = Documents/Sciribe


class Review(_Section):
    your_name: str  # written into the user's tracked changes; kept on this computer only


class Plugins(_Section):
    zotero: bool  # Add reference searches the Zotero library on this computer (step 5c)


class Literature(_Section):
    """The literature sources searched besides Crossref (PLAN.md §3, step 7a)."""

    openalex: bool
    arxiv: bool
    pubmed: bool
    semantic_scholar: bool
    openlibrary: bool = True  # books by ISBN (step 7c)
    # Work that needs OpenAlex refused once its searches for the day are used up; turned
    # on again by itself when searches are back (decided 2026-12-19).
    stop_when_used_up: bool = True

    @model_validator(mode="before")
    @classmethod
    def _no_scholar(cls, data: object) -> object:
        """The Google Scholar link was removed (2026-12-16): a saved switch is dropped."""
        if isinstance(data, dict):
            data = {k: v for k, v in data.items() if k != "google_scholar"}
        return data


class Templates(_Section):
    """Templates from a file (PLAN.md §7.1, Phase 7 step 7i)."""

    # The AI reads uploaded templates and papers: the rules their text states, marked ✦
    # to confirm. Off in Settings ▸ AI: never asked, never used.
    ai_read: bool = True
    # The user said Yes when asked: not asked again. Until then every upload asks (the
    # user, 2026-12-22).
    ai_agreed: bool = False

    @model_validator(mode="before")
    @classmethod
    def _older(cls, data: Any) -> Any:
        # Before 2026-12-22 a second No turned ai_read off (ai_asked 2): undone, as a
        # No now only skips that upload.
        if isinstance(data, dict) and "ai_asked" in data:
            data = dict(data)
            asked = data.pop("ai_asked")
            if asked == 2 and data.get("ai_read") is False and "ai_agreed" not in data:
                data["ai_read"] = True
        return data


class Privacy(_Section):
    statistics: bool = False  # anonymous usage statistics, opt-in (PLAN.md P5c)


class AppSettings(_Section):
    version: int
    new_documents: NewDocuments
    review: Review
    saving: Saving
    plugins: Plugins
    literature: Literature
    templates: Templates = Field(default_factory=Templates)
    privacy: Privacy = Field(default_factory=Privacy)


# editor.yaml ----------------------------------------------------------------


class Preview(_Section):
    panel: Literal["normal", "minimized", "expanded"]  # the PDF panel when a window opens


class EditorSettings(_Section):
    version: int
    preview: Preview


# ai.yaml --------------------------------------------------------------------


class AISettings(_Section):
    version: int
    provider: str = Field(min_length=1)  # a key from the provider catalog (core)
    model: str = Field(min_length=1)
    timeout_seconds: int = Field(ge=10, le=3600)
    context_tokens: int = Field(ge=2048, le=262144)
    thinking: Literal["auto", "on", "off"] = "auto"  # for local models that can think
    apply_edits_directly: bool = False


# ollama.yaml ----------------------------------------------------------------


class OllamaSettings(_Section):
    version: int
    host: str
    auto_start: bool
    leave_running: bool

    @field_validator("host")
    @classmethod
    def _url(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        if not value.startswith(("http://", "https://")):
            raise ValueError("must start with http:// or https://")
        return value


# export.yaml ----------------------------------------------------------------


class ExportSettings(_Section):
    version: int
    tectonic: str  # path to the tectonic program; empty: the bundled one or the system's


# keybindings.yaml -------------------------------------------------------------

# How a shortcut is written (see sciribe/core/shortcuts.py); "" is none.
_KEY_TEXT = re.compile(
    r"((Mod|Alt|Shift)\+){0,3}"
    r"([A-Za-z0-9]|F([1-9]|1[0-2])|Enter|Tab|Space|Backspace|Delete|Escape"
    r"|Up|Down|Left|Right|[/=,.;'`\[\]\\-])"
)


def _key_text(value: str) -> str:
    value = value.strip()
    if value and not _KEY_TEXT.fullmatch(value):
        raise ValueError("is not a shortcut such as Mod+Shift+S")
    return value


KeyText = Annotated[str, AfterValidator(_key_text)]


class KeybindingsSettings(_Section):
    version: int
    keys: dict[str, KeyText]  # action id -> keys, e.g. "file.save": "Mod+S"


FILES: dict[str, type[BaseModel]] = {
    "app": AppSettings,
    "editor": EditorSettings,
    "ai": AISettings,
    "ollama": OllamaSettings,
    "export": ExportSettings,
    "keybindings": KeybindingsSettings,
}
