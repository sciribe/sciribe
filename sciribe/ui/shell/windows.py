"""Windows, seen from the server (PLAN.md §2.1): one document per window.

Each window has a `Session`: its document and its preview, which outlive a
reload of the page. `Windows` opens, finds, focuses and closes windows. In the
desktop app the windows live in the window process (window_host.py); in a
browser (development) each window is a tab.
"""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from nicegui import app, background_tasks, ui

from sciribe.config.bundle import FROZEN
from sciribe.core.document.model import Document
from sciribe.core.text import tx
from sciribe.services.document import DocumentService
from sciribe.services.preview import PreviewService

log = logging.getLogger(__name__)


def window_title(name: str, *, edited: bool = False) -> str:
    """A document window's title bar: "Sciribe: name", and "— Edited" while unsaved."""
    return tx("window.sciribe", name=name) + (tx("window.edited") if edited else "")


WINDOW_SIZE = (1440, 900)
POPOUT_SIZE = (760, 980)
POPOUT = ".pdf"  # suffix of a pop-out window's id


class WindowPage(Protocol):
    """What `Windows` needs from the page shown in a window (MainWindow)."""

    async def request_close(self) -> None: ...

    def popout_closed(self) -> None: ...

    async def show_change(self, change_id: str) -> None: ...

    async def sync_click(self, page: int, x: float, y: float) -> None: ...

    root: Any  # the page's top element, for showing things in that window
    tour: Any  # the window's tour (shell/tour.py)


class Session:
    def __init__(self, id: str, docs: DocumentService, preview: PreviewService) -> None:
        self.id = id
        self.docs = docs
        self.preview = preview
        preview.files = docs.compile_files  # the paper's references.bib (PLAN.md §3)
        # latexmk for a template whose class Tectonic can't compile (step 7h).
        preview.compiler_key = lambda: docs.template.compiler
        self.page: WindowPage | None = None  # set while the window shows its page
        # The pop-out preview's viewer while it is open, for Show in PDF (step 9e).
        self.popout_viewer: Any = None
        # A paper imported into this new window: its summary, shown when it opens.
        self.import_report: Any = None
        # Opened with the tour's sample paper: the tour runs when the window is up.
        self.start_tour = False
        self.tour_from = ""  # the window that started it: shown again when it ends


class WindowHost:
    """The window process (window_host.py): commands in, events out."""

    def __init__(self, on_event: Callable[[dict[str, Any]], None]) -> None:
        self.on_event = on_event
        self.process: subprocess.Popen | None = None
        self._replies: dict[str, asyncio.Future] = {}
        self._lock = threading.Lock()

    def start(self, first: dict[str, Any]) -> None:
        self.loop = asyncio.get_running_loop()
        # The installed app is one program: it starts itself again as the window process.
        if FROZEN:
            command = [sys.executable, "--window-host", json.dumps(first)]
        else:
            command = [sys.executable, "-m", "sciribe.ui.shell.window_host", json.dumps(first)]
        self.process = subprocess.Popen(
            command,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            bufsize=1,
        )
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        assert self.process and self.process.stdout
        for line in self.process.stdout:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            self.loop.call_soon_threadsafe(self._dispatch, event)
        self.loop.call_soon_threadsafe(self._dispatch, {"event": "exit"})

    def _dispatch(self, event: dict[str, Any]) -> None:
        if event.get("event") == "reply":
            future = self._replies.pop(event.get("req", ""), None)
            if future and not future.done():
                future.set_result(event.get("result"))
            return
        self.on_event(event)

    def send(self, **command: Any) -> None:
        if not self.process or not self.process.stdin:
            return
        with self._lock:
            try:
                self.process.stdin.write(json.dumps(command) + "\n")
                self.process.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                log.debug("window process is gone; %s not sent", command.get("cmd"))

    async def dialog(self, wid: str, **options: Any) -> str | None:
        req = secrets.token_hex(4)
        future: asyncio.Future = self.loop.create_future()
        self._replies[req] = future
        self.send(cmd="dialog", id=wid, req=req, **options)
        return await future

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.terminate()


class Windows:
    def __init__(self, make_session: Callable[[str], Session], *, native: bool, port: int) -> None:
        self.make_session = make_session
        self.native = native
        self.port = port
        self.sessions: dict[str, Session] = {}
        self.host = WindowHost(self._event) if native else None

    # ------------------------------------------------------------ sessions
    def new_session(
        self,
        document: Document | None = None,
        path: Path | None = None,
        *,
        edited: bool = False,
        created: str | None = None,
        id: str | None = None,
    ) -> Session:
        session = self.make_session(id or secrets.token_hex(6))
        if document is not None:
            session.docs.replace(document, path, edited=edited)
            session.docs.created = created
        self.sessions[session.id] = session
        return session

    def find(self, path: Path) -> Session | None:
        """The window that shows the document at `path`, if any."""
        target = path.resolve()
        for session in self.sessions.values():
            if not self.native and session.page is None:
                continue  # a closed browser tab (kept in case the tab is reloaded)
            if session.docs.path and session.docs.path.resolve() == target:
                return session
        return None

    @staticmethod
    def page_url(wid: str) -> str:
        return f"/w/{wid}"

    def _url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    # ------------------------------------------------------------ windows
    def start(self) -> None:
        """At start-up: the desktop app's first window."""
        if self.host is None:
            return
        session = self.new_session()
        self.host.start(self._window(session.id, window_title(tx("window.untitled"))))

    def _window(self, wid: str, title: str) -> dict[str, Any]:
        width, height = WINDOW_SIZE
        url = self._url(self.page_url(wid))
        return dict(id=wid, url=url, title=title, width=width, height=height, guarded=True)

    def open(
        self,
        document: Document,
        path: Path | None = None,
        *,
        edited: bool = False,
        created: str | None = None,
    ) -> Session:
        """Show a document in a new window."""
        session = self.new_session(document, path, edited=edited, created=created)
        title = window_title(path.stem if path else tx("window.untitled"), edited=edited)
        if self.host is not None:
            self.host.send(cmd="open", **self._window(session.id, title))
        else:
            ui.navigate.to(self.page_url(session.id), new_tab=True)
        return session

    def focus(self, session: Session) -> None:
        if self.host is not None:
            self.host.send(cmd="focus", id=session.id)
        else:
            ui.notify(tx("window.is_open_in_another_tab", name=session.docs.name))

    def set_title(self, wid: str, title: str) -> None:
        if self.host is not None:
            self.host.send(cmd="title", id=wid, title=title)

    def close(self, wid: str) -> None:
        """Close a window without asking (the page has asked already)."""
        if self.host is not None:
            self.host.send(cmd="close", id=wid)

    def popout(self, session: Session) -> None:
        url = f"/pdf/{session.id}"
        if self.host is not None:
            width, height = POPOUT_SIZE
            self.host.send(
                cmd="open",
                id=session.id + POPOUT,
                url=self._url(url),
                title=tx("window.preview", name=session.docs.name),
                width=width,
                height=height,
                guarded=False,
            )
        else:
            ui.navigate.to(url, new_tab=True)

    async def file_dialog(self, wid: str, **options: Any) -> str | None:
        """The system's file dialog for a window (desktop app only)."""
        assert self.host is not None
        return await self.host.dialog(wid, **options)

    # ------------------------------------------------------------ events
    def _event(self, event: dict[str, Any]) -> None:
        kind, wid = event.get("event"), event.get("id", "")
        if kind == "close_requested":
            session = self.sessions.get(wid)
            if session is None or session.page is None:
                self.close(wid)
            else:
                background_tasks.create(session.page.request_close(), name="close window")
        elif kind == "closed":
            if wid.endswith(POPOUT):
                session = self.sessions.get(wid.removesuffix(POPOUT))
                if session and session.page:
                    session.page.popout_closed()
                return
            session = self.sessions.pop(wid, None)
            if session is not None:
                self.close(wid + POPOUT)
                session.preview.close()
        elif kind == "exit":  # the last window closed
            app.shutdown()

    def shutdown(self) -> None:
        for session in self.sessions.values():
            session.preview.close()
        if self.host is not None:
            self.host.stop()
