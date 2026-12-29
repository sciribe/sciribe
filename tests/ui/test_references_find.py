"""The Add box's search asks Zotero first (PLAN.md §3, step 7a)."""

import asyncio
from types import SimpleNamespace

from sciribe.core.citations.lookup import Found
from sciribe.ui.panels.references_panel import FOUND, ReferencesPanel

PAPER = {"title": "Social capital in the creation of human capital", "DOI": "10.1086/228943"}


def _panel(library_items: list[dict]):
    zotero = SimpleNamespace(name="Zotero")

    async def search(text):
        return Found(list(library_items), searched=True)

    async def check(source):
        return SimpleNamespace(ready=True)

    async def look_up(text):
        return Found([], searched=True)

    zotero.search = search
    return SimpleNamespace(
        _own=lambda text: [],
        _on=lambda: [zotero],
        check=check,
        offline=lambda: False,
        look_up=look_up,
        references=lambda: [],
        stop_used_up=lambda: False,
    )


def test_zotero_is_searched() -> None:
    found = asyncio.run(ReferencesPanel._find(_panel([PAPER]), "social capital"))
    assert [i["DOI"] for i in found.items] == [PAPER["DOI"]]
    assert found.items[0][FOUND] == {"where": "library", "library": "Zotero"}


def test_zotero_is_left_out_when_the_caller_says_so() -> None:
    found = asyncio.run(ReferencesPanel._find(_panel([PAPER]), "social capital", library=False))
    assert found.items == []
