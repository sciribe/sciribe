"""NiceGUI elements for the Word view and the PDF viewer."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from nicegui import ui
from nicegui.events import GenericEventArguments

from . import DIST  # noqa: F401  (fails early with a clear message if not built)

log = logging.getLogger(__name__)


class WordEditor(ui.element, component="vue/word_editor.js", esm={"sciribe-components": "dist"}):
    """The TipTap editor. `on_change` receives (ProseMirror JSON, number of pending changes)."""

    def __init__(
        self,
        content: dict[str, Any] | None = None,
        *,
        placeholder: str = "",
        fields: dict[str, dict[str, str]] | None = None,
        role_words: dict[str, dict[str, list[str]]] | None = None,
        palette: dict[str, Any] | None = None,
        language: str = "en-US",
        spellcheck: bool = True,
        personal_words: list[str] | None = None,
        font: str = "",
        alignment: dict[str, str] | None = None,
        figure_style: dict[str, Any] | None = None,
        shortcuts: dict[str, str] | None = None,
        on_change: Callable[[dict[str, Any], int], Any] | None = None,
        on_stats: Callable[[dict[str, Any]], Any] | None = None,
        on_action: Callable[[str], Any] | None = None,
        on_field_action: Callable[[dict[str, Any]], Any] | None = None,
        on_ask: Callable[[dict[str, Any]], Any] | None = None,
        on_passages: Callable[[dict[str, str]], Any] | None = None,
        on_decided: Callable[[dict[str, str]], Any] | None = None,
        on_latex_changes: Callable[[], Any] | None = None,
        on_cite_uses: Callable[[dict[str, Any]], Any] | None = None,
        on_reference_history: Callable[[dict[str, Any]], Any] | None = None,
        on_open_link: Callable[[str], Any] | None = None,
    ) -> None:
        super().__init__()
        self._props["initial"] = content or {}
        self._props["placeholder"] = placeholder
        # The opening fields: name, labelText (starts a new abstract) and placeholder.
        self._props["fields"] = fields or {}
        # The heading names that give sections their roles, per language (PLAN.md §2.4).
        self._props["roleWords"] = role_words or {}
        self._props["palette"] = palette or {"text": [], "highlight": []}
        self._props["language"] = language
        self._props["spellcheck"] = spellcheck
        self._props["personalWords"] = personal_words or []  # Add to dictionary's words
        self._props["font"] = font
        self._props["alignment"] = alignment or {}
        # How the template numbers captions: {name, separator, columns} (Phase 5 step 1).
        self._props["figureStyle"] = figure_style or {}
        self._props["shortcuts"] = shortcuts or {}  # the Word view's: action id -> keys
        if on_change:

            def handler(e: GenericEventArguments) -> Any:
                return on_change(e.args["doc"], e.args["changes"])

            self.on("doc_change", handler)
        if on_stats:
            self.on("stats", lambda e: on_stats(e.args))
        if on_action:
            self.on("ai_action", lambda e: on_action(e.args["action"]))
        if on_ask:  # Ask's request: {id, request, text, context, sections} or {refused}
            self.on("ask", lambda e: on_ask(e.args))
        # The authors: {kind, index, data}; a field's AI action: {kind: "suggest", field, key}.
        if on_field_action:
            self.on("field_action", lambda e: on_field_action(e.args))
        # The AI tab's answers: passage id -> "added", "ready" or "gone" (Add as comment).
        if on_passages:
            self.on("passages", lambda e: on_passages(e.args))
        # Changes just accepted or rejected: change id -> "accepted" / "rejected".
        if on_decided:
            self.on("decided", lambda e: on_decided(e.args))
        if on_latex_changes:
            # The LaTeX view's pending changes changed without its text (accepted).
            self.on("latex_changes", lambda _: on_latex_changes())
        if on_cite_uses:  # key -> {count, sections}: where the paper cites each reference
            self.on("cite_uses", lambda e: on_cite_uses(e.args))
        if (
            on_reference_history
        ):  # Undo or Redo of a removal: {restore: [{item, index}], remove: [key]}
            self.on("reference_history", lambda e: on_reference_history(e.args))
        if on_open_link:  # a link's Open in the Word view (step 8): its address
            self.on("open_link", lambda e: on_open_link(str(e.args)))

    async def call(self, name: str, *args: Any, timeout: float = 5) -> Any:
        return await self.run_method(name, *args, timeout=timeout)


class Shortcuts(ui.element, component="vue/shortcuts.js", esm={"sciribe-components": "dist"}):
    """The window's keyboard shortcuts (action id -> keys, as in keybindings.yaml).
    `record()` waits for the next keys pressed and passes them to `on_recorded`
    ("" never; None when Escape cancelled), for Settings."""

    def __init__(
        self,
        bindings: dict[str, str] | None = None,
        *,
        on_action: Callable[[str], Any] | None = None,
        on_recorded: Callable[[str | None], Any] | None = None,
    ) -> None:
        super().__init__()
        self._props["bindings"] = bindings or {}
        if on_action:
            self.on("action", lambda e: on_action(e.args["action"]))
        if on_recorded:
            self.on("recorded", lambda e: on_recorded(e.args["keys"]))

    def set_bindings(self, bindings: dict[str, str]) -> None:
        self._props["bindings"] = bindings
        self.update()

    def record(self) -> None:
        self.run_method("record")

    def stop(self) -> None:
        self.run_method("stop")


class ToolbarFit(ui.element, component="vue/toolbar_fit.js", esm={"sciribe-components": "dist"}):
    """Put inside the toolbar: keeps it on one row by shrinking labels and moving
    groups into the "⋯" menu as the window narrows (PLAN.md §2.2), and shows the
    toolbar's tooltips."""


class FindBar(ui.element, component="vue/find_bar.js", esm={"sciribe-components": "dist"}):
    """Find and replace over the Word view and the LaTeX view (PLAN.md §2.5.2). It
    lies over the top right of the editors; all searching happens in the browser."""

    def __init__(self, word: ui.element, latex: ui.element) -> None:
        super().__init__()
        self._props["word"] = word.id
        self._props["latex"] = latex.id

    def open(self, replace: bool = False) -> None:
        self.run_method("open", replace)

    def next(self) -> None:
        self.run_method("next")

    def previous(self) -> None:
        self.run_method("previous")

    def view_changed(self) -> None:
        self.run_method("viewChanged")


class PdfViewer(ui.element, component="vue/pdf_viewer.js", esm={"sciribe-components": "dist"}):
    def __init__(
        self,
        on_render_error: Callable[[str], Any] | None = None,
        on_rendered: Callable[[int], Any] | None = None,
        on_change_click: Callable[[str], Any] | None = None,
        on_sync_click: Callable[[int, float, float], Any] | None = None,
    ) -> None:
        super().__init__()
        self._props["url"] = ""
        self._props["changes"] = {}
        self._props["limit"] = None
        if on_change_click:
            self.on("change_click", lambda e: on_change_click(str(e.args["id"])))
        if on_sync_click:
            self.on(
                "sync_click",
                lambda e: on_sync_click(
                    int(e.args["page"]), float(e.args["x"]), float(e.args["y"])
                ),
            )
        if on_render_error:
            self.on("render_error", lambda e: on_render_error(str(e.args)))

        def rendered(e: GenericEventArguments) -> None:
            log.debug("PDF preview drawn: %s", e.args)
            if on_rendered:
                on_rendered(int(e.args["pages"]))

        self.on("rendered", rendered)

    def show_pdf(self, url: str) -> None:
        self._props["url"] = url
        self.update()

    def show_spot(self, page: int, top: float, bottom: float, left: float, right: float) -> None:
        """Scroll to a place on a page, in PDF points, and flash it (step 9e)."""
        self.run_method("showSpot", page, top, bottom, left, right)

    def set_changes(self, authors: dict[str, str]) -> None:
        """The authors of the pending changes marked in the preview, by change id."""
        if self._props["changes"] != authors:
            self._props["changes"] = dict(authors)
            self.update()

    def set_limit(self, pages: int | None) -> None:
        """The template's page limit (step 7f): pages over it bordered red."""
        if self._props["limit"] != pages:
            self._props["limit"] = pages
            self.update()

    def refresh(self) -> None:
        """Re-draw at the current width (after the panel was resized or restored)."""
        self.run_method("reload")


class AiAnswer(ui.element, component="vue/ai_answer.js", esm={"sciribe-components": "dist"}):
    """An AI answer's text (PLAN.md §2.4): Markdown with maths typeset by KaTeX."""

    def __init__(self, text: str = "") -> None:
        super().__init__()
        self._props["text"] = text

    def set_text(self, text: str) -> None:
        self._props["text"] = text
        self.update()
