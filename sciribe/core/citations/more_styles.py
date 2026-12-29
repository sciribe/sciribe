"""More citation styles (PLAN.md §3, step 6b-1): the full list of the CSL project's
styles, as the Zotero Style Repository lists them, downloaded once and searched on this
computer (nothing typed is sent); a chosen style downloaded and kept in the settings
folder (`styles/`), where styles.py finds it. A journal's style that is another style
under its name (a "dependent" style) is kept as that style with the journal's name."""

from __future__ import annotations

import html
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree

import httpx

from sciribe.config.paths import app_dir
from sciribe.core.citations.lookup import USER_AGENT

INDEX_URL = "https://www.zotero.org/styles-files/styles.json"
STYLE_URL = "https://www.zotero.org/styles/{}"
REFRESH = 30 * 24 * 3600  # the list is downloaded again after 30 days
CSL = "{http://purl.org/net/xbiblio/csl}"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,150}")  # a style's name: also its file name


def styles_dir() -> Path:
    return app_dir() / "styles"


@dataclass(frozen=True)
class Listed:
    key: str  # the style's name in the repository (apa, nature, 3-biotech)
    name: str  # its title
    kind: str  # author-date, numeric, note (CSL's citation-format)
    short: str = ""


def _kind(fmt: str) -> str:
    return "author-date" if fmt in ("author", "label") else fmt


_index: list[Listed] | None = None


def _read_index(raw: str) -> list[Listed]:
    found = []
    for entry in json.loads(raw):
        key = str(entry.get("name") or "")
        if not NAME.fullmatch(key):
            continue
        fmt = str((entry.get("categories") or {}).get("format") or "author-date")
        found.append(
            Listed(
                key, str(entry.get("title") or key), _kind(fmt), str(entry.get("titleShort") or "")
            )
        )
    return found


def _client(transport: httpx.AsyncBaseTransport | None) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        headers={"User-Agent": USER_AGENT},
        timeout=20.0,
        follow_redirects=True,
        transport=transport,
    )


async def index(transport: httpx.AsyncBaseTransport | None = None) -> list[Listed]:
    """The list of styles: kept in the settings folder, downloaded again after 30 days
    (the kept one used if that fails). Raises httpx.HTTPError when there is none."""
    global _index
    path = styles_dir() / "index.json"
    fresh = path.exists() and time.time() - path.stat().st_mtime < REFRESH
    if _index is not None and fresh:
        return _index
    if not fresh:
        try:
            async with _client(transport) as client:
                response = await client.get(INDEX_URL)
                response.raise_for_status()
            listed = _read_index(response.text)
            if listed:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(response.text, "utf-8")
                _index = listed
                return _index
        except (httpx.HTTPError, ValueError):
            if not path.exists():
                raise
    _index = _read_index(path.read_text("utf-8"))
    return _index


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def search(listed: list[Listed], text: str, limit: int = 50) -> list[Listed]:
    """The styles whose name (or short name, or key) has a word starting with each word
    typed; the name, short name or key typed exactly first, then names starting with it,
    then the shorter names."""
    words = _words(text)
    if not words:
        return []
    typed = " ".join(words)
    found = []
    for style in listed:
        name = " ".join(_words(style.name))
        name = name[4:] if name.startswith("the ") else name  # The Plant Cell: plant cell
        short = " ".join(_words(style.short))
        haystack = f"{name} {short} {' '.join(_words(style.key))}".split()
        if all(any(h.startswith(w) for h in haystack) for w in words):
            exact = typed in (name, short, " ".join(_words(style.key)))
            rank = 0 if exact else 1 if name.startswith(typed) else 2
            found.append((rank, len(style.name), style.name.lower(), style))
    found.sort(key=lambda f: f[:3])
    return [f[3] for f in found[:limit]]


def checked(xml: str) -> ElementTree.Element:
    """A CSL style's root, or ValueError (what a paper file brings is checked too)."""
    try:
        root = ElementTree.fromstring(xml.encode("utf-8"))
    except ElementTree.ParseError as exc:
        raise ValueError("not a citation style") from exc
    if root.tag != f"{CSL}style":
        raise ValueError("not a citation style")
    return root


def _parent(root: ElementTree.Element) -> str:
    for link in root.iter(f"{CSL}link"):
        if link.get("rel") == "independent-parent":
            return (link.get("href") or "").rstrip("/").rsplit("/", 1)[-1]
    return ""


def title_of(xml: str) -> str:
    title = re.search(r"<title>(.*?)</title>", xml, re.S)
    return html.unescape(title.group(1)).strip() if title else ""


async def download(key: str, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """The style's CSL, ready to draw with: a dependent style becomes its parent's CSL
    under the journal's title."""
    if not NAME.fullmatch(key):
        raise ValueError("not a style name")
    async with _client(transport) as client:
        response = await client.get(STYLE_URL.format(key))
        response.raise_for_status()
        xml = response.text
        root = checked(xml)
        parent = _parent(root)
        if not parent:
            return xml
        if not NAME.fullmatch(parent):
            raise ValueError("not a style name")
        response = await client.get(STYLE_URL.format(parent))
        response.raise_for_status()
        parent_xml = response.text
        checked(parent_xml)
    title = html.escape(title_of(xml) or key, quote=False)
    return re.sub(
        r"<title>.*?</title>", lambda _: f"<title>{title}</title>", parent_xml, count=1, flags=re.S
    )


def keep(key: str, xml: str) -> None:
    """The style kept in the settings folder, offered for every paper (under Added)."""
    if not NAME.fullmatch(key):
        raise ValueError("not a style name")
    checked(xml)
    folder = styles_dir()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{key}.csl").write_text(xml, "utf-8")
    from sciribe.core.citations.styles import forget

    forget()
