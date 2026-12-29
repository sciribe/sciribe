"""The Zotero plugin: the user's Zotero library, searched through Zotero 7's local
connection on the same computer (PLAN.md §3, Phase 4 step 5c). Only read: Zotero is
never changed, and nothing leaves the computer.

Zotero answers on localhost:23119: /connector/ping while it runs (Zotero 6 and 7);
/api/ (Zotero 7) answers 403 *Local API is not enabled* until the user allows other
applications to connect in Zotero's Settings → Advanced. Zotero 6 has no /api/.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import httpx

from sciribe.core.text import tx

from .lookup import SHOWN, Found, find_dois, to_csl
from .source_types import SourceState

URL = "http://127.0.0.1:23119"
TIMEOUT = 2.0  # on this computer: an answer comes at once or not at all
SITE = "https://www.zotero.org/download/"

# The states the References tab's line shows (decided 2026-12-16).
MISSING = "missing"  # not installed
CLOSED = "closed"  # installed, not running
NOT_ALLOWED = "not_allowed"  # running, the connection not allowed in its settings
OLD = "old"  # Zotero 6: no local connection
CONNECTED = "connected"


def _url() -> str:
    return os.environ.get("SCIRIBE_ZOTERO_URL", URL).rstrip("/")


def app_path() -> Path | None:
    """Where Zotero is installed, if it is (or SCIRIBE_ZOTERO_APP, for tests)."""
    named = os.environ.get("SCIRIBE_ZOTERO_APP")
    if named is not None:
        return Path(named) if named and Path(named).exists() else None
    home = Path.home()
    if sys.platform == "darwin":
        places = [Path("/Applications/Zotero.app"), home / "Applications/Zotero.app"]
    elif sys.platform.startswith("win"):
        places = [
            Path(os.environ.get(var, "")) / "Zotero" / "zotero.exe"
            for var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
            if os.environ.get(var)
        ]
    else:
        found = shutil.which("zotero")
        places = [Path(found)] if found else []
        places += [
            Path("/opt/zotero/zotero"),
            Path("/usr/lib/zotero/zotero"),
            home / "Zotero/zotero",
            Path("/var/lib/flatpak/app/org.zotero.Zotero"),
            home / ".local/share/flatpak/app/org.zotero.Zotero",
        ]
    return next((p for p in places if p.exists()), None)


def open_app() -> bool:
    """Start Zotero; whether it could be started."""
    path = app_path()
    if path is None:
        return False
    try:
        if sys.platform == "darwin":
            subprocess.Popen(["open", "-a", str(path)])
        elif sys.platform.startswith("win"):
            os.startfile(str(path))  # type: ignore[attr-defined]
        elif "flatpak" in str(path):
            subprocess.Popen(["flatpak", "run", "org.zotero.Zotero"])
        else:
            subprocess.Popen([str(path)], start_new_session=True)
    except OSError:
        return False
    return True


def _client(transport: httpx.AsyncBaseTransport | None) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT, transport=transport)


async def status(transport: httpx.AsyncBaseTransport | None = None) -> str:
    """Which of the states Zotero is in."""
    async with _client(transport) as client:
        try:
            ping = await client.get(f"{_url()}/connector/ping")
        except httpx.HTTPError:
            ping = None
        if ping is None or ping.status_code != 200:
            return CLOSED if app_path() else MISSING
        try:
            api = await client.get(
                f"{_url()}/api/users/0/items/top", params={"limit": 1, "format": "keys"}
            )
        except httpx.HTTPError:
            return CLOSED if app_path() else MISSING
    if api.status_code == 200:
        return CONNECTED
    if api.status_code == 404:
        return OLD
    return NOT_ALLOWED


def _items(data) -> list[dict]:
    if isinstance(data, dict):
        data = data.get("items") or []
    return [w for w in data if isinstance(w, dict)] if isinstance(data, list) else []


def _from_zotero(work: dict) -> dict:
    """A Zotero item (its CSL-JSON) as the paper keeps a reference: its citation key
    if Zotero has one, else one is made when it is added."""
    item = to_csl(work)
    key = str(work.get("citation-key") or "").strip()
    if key and re.fullmatch(r"[\w:.\-]+", key):
        item["id"] = key
    return item


async def search(text: str, transport: httpx.AsyncBaseTransport | None = None) -> Found:
    """The best matches in the Zotero library: by DOI anywhere in it (if the text has
    one), else by title, author and year."""
    dois = find_dois(text)
    query = dois[0] if dois else re.sub(r"\s+", " ", text).strip()[:200]
    if len(query) < 3:
        return Found()
    params = {
        "q": query,
        "qmode": "everything" if dois else "titleCreatorYear",
        "format": "csljson",
        "itemType": "-attachment",
        "limit": SHOWN,
    }
    async with _client(transport) as client:
        try:
            response = await client.get(f"{_url()}/api/users/0/items/top", params=params)
            works = _items(response.json()) if response.status_code == 200 else []
        except (httpx.HTTPError, ValueError):
            works = []
    items = [_from_zotero(w) for w in works if w.get("title")]
    return Found(items, searched=not dois)


# What the Plugins page and the References tab say in each state (decided 2026-12-16).
STATES = {
    MISSING: SourceState(
        MISSING,
        tx("zotero.not_installed"),
        tx("zotero.not_installed_2"),
        "red",
        tx("zotero.zotero_isn_t_installed"),
        "get",
    ),
    CLOSED: SourceState(
        CLOSED,
        tx("zotero.installed_not_running"),
        tx("zotero.not_running"),
        "orange",
        tx("zotero.zotero_isn_t_running"),
        "open",
    ),
    NOT_ALLOWED: SourceState(
        NOT_ALLOWED,
        tx("zotero.allow_other_apps_to_connect"),
        tx("zotero.connection_not_allowed"),
        "orange",
        tx("zotero.in_zotero_allow_other_apps"),
    ),
    OLD: SourceState(
        OLD,
        tx("zotero.zotero_6_update_to_zotero"),
        tx("zotero.needs_zotero_7"),
        "orange",
        tx("zotero.update_to_zotero_7"),
    ),
    CONNECTED: SourceState(
        CONNECTED,
        tx("zotero.connected"),
        "connected",
        "green",
        tx("zotero.your_zotero_library_is_searched"),
        ready=True,
    ),
}


class Zotero:
    """Zotero as a reference source plugin (sources.py)."""

    key = "zotero"
    name = "Zotero"
    description = tx("zotero.description")
    site = SITE
    actions = {"get": tx("zotero.get_zotero"), "open": tx("zotero.open_zotero")}

    def installed(self) -> bool:
        return app_path() is not None

    def open_app(self) -> bool:
        return open_app()

    async def state(self) -> SourceState:
        return STATES[await status()]

    async def search(self, text: str) -> Found:
        return await search(text)
