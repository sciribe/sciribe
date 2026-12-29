"""What every reference source plugin is (sources.py lists them)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .lookup import Found


@dataclass(frozen=True)
class SourceState:
    """A source's state: what the Plugins page says, with its button there ("get":
    the site; "open": start the app; "": none); and in the References tab a short
    word, a dot's colour (green, orange, red) and the dot's text in full."""

    key: str
    page: str
    short: str
    colour: str
    full: str
    action: str = ""
    ready: bool = False  # it can be searched


class ReferenceSource(Protocol):
    key: str  # its switch: app.plugins.<key>
    name: str
    description: str
    site: str  # where to get it
    actions: dict[str, str]  # "get" / "open": the button's words

    def installed(self) -> bool: ...
    def open_app(self) -> bool: ...
    async def state(self) -> SourceState: ...
    async def search(self, text: str) -> Found: ...
