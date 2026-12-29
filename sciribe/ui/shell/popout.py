"""The pop-out preview (PLAN.md §2.3): the page shown in a window's pop-out."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from nicegui import ui

from sciribe.core.text import tx
from sciribe.services.preview import PreviewService, PreviewState
from sciribe.ui.components.elements import PdfViewer
from sciribe.ui.views.pdf_panel import status_text


def build_popout_page(
    preview: PreviewService,
    pdf_url: Callable[[int], str],
    authors: Callable[[], dict[str, str]],
    on_change_click: Callable[[str], Any],
    limit: Callable[[], int | None] = lambda: None,
    on_sync_click: Callable[[int, float, float], Any] | None = None,
    on_viewer: Callable[[PdfViewer | None], None] | None = None,
) -> None:
    ui.context.client.content.classes("p-0 gap-0")
    ui.query("body").style("overflow:hidden")
    status = ui.label("").classes("text-xs text-gray-500 px-2 py-1 border-b w-full bg-gray-100")
    viewer = (
        PdfViewer(on_change_click=on_change_click, on_sync_click=on_sync_click)
        .classes("w-full")
        .style("height: calc(100vh - 26px)")
    )

    def update(state: PreviewState) -> None:
        status.text = tx("preview.preview_4") + status_text(state)
        viewer.set_changes(authors())
        viewer.set_limit(limit())  # the template's page limit (step 7f)
        viewer.show_pdf(pdf_url(state.version) if state.pdf else "")

    unsubscribe = preview.subscribe(update)
    ui.context.client.on_disconnect(unsubscribe)
    if on_viewer:  # Show in PDF scrolls this viewer while the preview is here
        on_viewer(viewer)
        ui.context.client.on_disconnect(lambda: on_viewer(None))
    update(preview.state)
