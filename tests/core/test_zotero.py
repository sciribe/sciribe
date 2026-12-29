"""Zotero's local connection (PLAN.md §3, Phase 4 step 5c), against a fake Zotero."""

from __future__ import annotations

import asyncio

import httpx
import pytest

from sciribe.core.citations import zotero
from sciribe.core.citations.lookup import Found
from sciribe.core.citations.sources import SOURCES, combined

ITEM = {
    "id": "local/ABCD",
    "type": "article-journal",
    "title": "Deep roots in dry soil",
    "author": [{"family": "Smith", "given": "John"}],
    "container-title": "Plant Science",
    "issued": {"date-parts": [["2021", 3, 15]]},
    "DOI": "10.1000/XYZ",
    "citation-key": "smith2021roots",
}


def fake(ping: int | None = 200, api: int = 200, seen: list | None = None):
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if ping is None:
            raise httpx.ConnectError("refused")
        if request.url.path == "/connector/ping":
            return httpx.Response(ping, text="Zotero is running")
        if api != 200:
            return httpx.Response(api, text="Local API is not enabled")
        if request.url.params.get("format") == "keys":
            return httpx.Response(200, text="ABCD\n")
        return httpx.Response(200, json=[ITEM, {"id": "n", "type": "document"}])

    return httpx.MockTransport(handle)


@pytest.fixture(autouse=True)
def no_app(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SCIRIBE_ZOTERO_APP", "")  # not installed, unless a test says so
    monkeypatch.delenv("SCIRIBE_ZOTERO_URL", raising=False)


def test_each_state_is_told_apart(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    status = lambda **kw: asyncio.run(zotero.status(fake(**kw)))  # noqa: E731
    assert status(ping=None) == zotero.MISSING
    monkeypatch.setenv("SCIRIBE_ZOTERO_APP", str(tmp_path))
    assert status(ping=None) == zotero.CLOSED
    assert status(api=403) == zotero.NOT_ALLOWED
    assert status(api=404) == zotero.OLD  # Zotero 6 has no /api/
    assert status() == zotero.CONNECTED


def test_the_library_is_searched_by_title_or_doi() -> None:
    seen: list[httpx.Request] = []
    found = asyncio.run(zotero.search("deep roots smith", fake(seen=seen)))
    params = seen[-1].url.params
    assert seen[-1].url.host == "127.0.0.1" and seen[-1].url.port == 23119
    assert params["q"] == "deep roots smith" and params["qmode"] == "titleCreatorYear"
    assert params["format"] == "csljson" and params["itemType"] == "-attachment"
    assert found.searched and len(found.items) == 1  # the item without a title left out
    item = found.items[0]
    assert item["id"] == "smith2021roots"  # Zotero's citation key kept
    assert item["issued"] == {"date-parts": [[2021, 3]]} and item["DOI"] == "10.1000/XYZ"
    asyncio.run(zotero.search("see https://doi.org/10.1000/XYZ.", fake(seen=seen)))
    assert seen[-1].url.params["q"] == "10.1000/XYZ"
    assert seen[-1].url.params["qmode"] == "everything"
    assert asyncio.run(zotero.search("x", fake())).items == []
    assert asyncio.run(zotero.search("deep roots", fake(ping=None))).items == []


def test_zotero_matches_come_first_without_the_same_paper_twice() -> None:
    mine = Found([zotero._from_zotero(ITEM)], searched=True)
    online = Found(
        [
            {"id": "", "title": "Deep Roots in Dry Soil.", "DOI": "10.1000/other"},
            {"id": "", "title": "Other", "DOI": "10.1000/xyz"},
            {"id": "", "title": "Shallow roots"},
        ],
        searched=True,
    )
    both = combined(mine, online, "Zotero")
    assert [i["title"] for i in both.items] == ["Deep roots in dry soil", "Shallow roots"]
    assert both.in_library == 1 and both.library == "Zotero" and both.searched
    assert combined(Found(), online) is online
    nothing = Found(problem="Crossref has nothing for it.", searched=True)
    assert combined(mine, nothing).problem == ""


def test_zotero_is_a_plugin_saying_what_to_do(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    plugin = SOURCES["zotero"]
    assert plugin.name == "Zotero" and not plugin.installed()
    monkeypatch.setattr(zotero, "status", lambda: _state(zotero.CLOSED))
    state = asyncio.run(plugin.state())
    assert state.action == "open" and plugin.actions["open"] == "Open Zotero" and not state.ready
    monkeypatch.setattr(zotero, "status", lambda: _state(zotero.CONNECTED))
    state = asyncio.run(plugin.state())
    assert state.ready and state.short == "connected" and state.colour == "green"
    assert state.page == "Connected"
    assert zotero.STATES[zotero.MISSING].action == "get"
    assert zotero.STATES[zotero.MISSING].colour == "red"


async def _state(value: str) -> str:
    return value
