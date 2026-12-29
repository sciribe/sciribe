"""Entry point: the desktop app (PLAN.md §9). Server mode comes later.

sciribe              open the desktop window
sciribe --browser    open in the web browser instead (handy for development)
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import socket
from pathlib import Path
from typing import Any


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="sciribe", description="Sciribe editor (prototype)")
    parser.add_argument("--browser", action="store_true", help="open in the browser, not a window")
    parser.add_argument("--port", type=int, default=0, help="port for the local server")
    parser.add_argument("--no-show", action="store_true", help="do not open a browser (testing)")
    args = parser.parse_args(argv)
    level = os.environ.get("SCIRIBE_LOG_LEVEL", "INFO").upper()
    from sciribe.core.logs import setup as setup_logs

    setup_logs(level)  # secrets (OpenAlex's key in its URLs) taken out of the log

    from fastapi import HTTPException
    from fastapi.responses import FileResponse, RedirectResponse
    from nicegui import app, background_tasks, ui

    from sciribe.config.bundle import tectonic_env
    from sciribe.config.paths import config_dir
    from sciribe.core.events import EventBus
    from sciribe.services.ai import AIService
    from sciribe.services.connection import ConnectionMonitor
    from sciribe.services.document import DocumentService
    from sciribe.services.hints import Hints
    from sciribe.services.models import ModelTools
    from sciribe.services.ollama_manager import OllamaManager
    from sciribe.services.preview import PreviewService
    from sciribe.services.recent import RecentFiles
    from sciribe.services.recovery import Recovery
    from sciribe.services.settings import SettingsService
    from sciribe.services.support import SupportRecord
    from sciribe.services.usage import UsageLog
    from sciribe.services.view_state import ViewState
    from sciribe.ui import theme
    from sciribe.ui.shell import js_errors, tour
    from sciribe.ui.shell.asset_routes import install as install_asset_routes
    from sciribe.ui.shell.main_window import MainWindow
    from sciribe.ui.shell.popout import build_popout_page
    from sciribe.ui.shell.windows import Session, Windows

    port = args.port or _free_port()
    native = not args.browser
    settings = SettingsService(EventBus())
    for problem in settings.errors:
        logging.getLogger("sciribe.settings").warning("%s", problem)
    ai = AIService(settings=settings)
    ai.ollama = OllamaManager(settings)
    ai.models = ModelTools(ai)
    ai.usage = UsageLog()
    ai.prompts_folder = config_dir() / "prompts"
    ai.connection = ConnectionMonitor(ai.needs_internet)
    recent = RecentFiles()
    recovery = Recovery()
    view_state = ViewState()
    hints = Hints()
    support = SupportRecord()

    def make_session(wid: str) -> Session:
        """A window's own document and preview (one document per window, PLAN.md §2.1)."""
        preview = PreviewService(tectonic=lambda: settings.get("export").tectonic)
        return Session(wid, DocumentService(settings=settings), preview)

    windows = Windows(make_session, native=native, port=port)

    def session_for(wid: str) -> Session:
        # An unknown id is a reloaded browser tab after a restart: give it a new document.
        return windows.sessions.get(wid) or windows.new_session(id=wid)

    @app.get("/preview/{wid}/{version}.pdf")
    def preview_pdf(wid: str, version: int) -> FileResponse:
        session = windows.sessions.get(wid)
        path = session.preview.pdf_path(version) if session else None
        if path is None:
            raise HTTPException(404)
        return FileResponse(
            path, media_type="application/pdf", headers={"Cache-Control": "no-store"}
        )

    install_asset_routes(app, windows)  # images in the Word view (Phase 5 step 1)

    @ui.page("/")
    def index() -> RedirectResponse:
        return RedirectResponse(windows.page_url(windows.new_session().id))

    @ui.page("/w/{wid}")
    def window_page(wid: str) -> None:
        theme.install()
        js_errors.install()
        tour.install()
        logging.getLogger("sciribe.windows").debug("window %s: page built", wid)
        MainWindow(
            session_for(wid), windows, ai, settings, recent, recovery, view_state, hints, support
        )

    @ui.page("/pdf/{wid}")
    def popout_page(wid: str) -> None:
        theme.install()
        js_errors.install()
        session = session_for(wid)

        async def change_click(change_id: str) -> None:
            if session.page:
                await session.page.show_change(change_id)

        async def sync_click(page: int, x: float, y: float) -> None:
            if session.page:
                await session.page.sync_click(page, x, y)

        def viewer(found: Any) -> None:
            session.popout_viewer = found

        build_popout_page(
            session.preview,
            lambda v: f"/preview/{wid}/{v}.pdf",
            session.docs.pending_authors,
            change_click,
            lambda: session.docs.template.page_limit,
            on_sync_click=sync_click,
            on_viewer=viewer,
        )

    # The desktop app shows its windows itself (windows.py), so that each
    # document has its own window; NiceGUI's native mode has only one.
    app.on_startup(windows.start)
    # In the background: the window need not wait for Ollama to start.
    app.on_startup(lambda: background_tasks.create(ai.ollama.on_launch()))
    app.on_startup(lambda: background_tasks.create(ai.connection.run()))
    # The installed app: its bundled TeX files copied for Tectonic before the first preview.
    app.on_startup(lambda: background_tasks.create(asyncio.to_thread(tectonic_env)))
    app.on_shutdown(windows.shutdown)
    app.on_shutdown(ai.ollama.stop_if_ours)  # after the last window (PLAN.md §8.3)
    theme.setup_static_files()
    ui.run(
        title="Sciribe",
        port=port,
        reload=False,
        show=not native and not args.no_show,
        show_welcome_message=False,
        favicon=Path(__file__).parent / "assets" / "logo.svg",
    )


if __name__ == "__main__":
    main()
