"""File → Export… and the preview's Export PDF (PLAN.md §7.2, Phase 10): the paper
saved first, where and in which format (the save dialog), the questions only when
needed, then the export and a short notice."""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nicegui import ui

from sciribe.core.io.export import (
    FORMATS,
    Format,
    format_of,
    pending_count,
    uses_colours,
)
from sciribe.core.latex.writer import cited_keys
from sciribe.core.text import tx
from sciribe.services.export import ExportFailed, ExportOptions, ExportService
from sciribe.services.statistics import STATS, feature_key
from sciribe.ui.theme import HtmlButton, Text
from sciribe.ui.views.pdf_panel import NO_PAPER

log = logging.getLogger(__name__)


@dataclass
class Where:
    path: Path
    format: Format
    comments: bool | None  # None: not asked yet (or not a PDF, or no comments)
    zotero: bool | None = None  # Word: citations as Zotero fields; None not asked


class ExportActions:
    def __init__(
        self,
        window: Any,  # the MainWindow: its paper, preview, files and navigation
        service: ExportService,
    ) -> None:
        self.w = window
        self.service = service
        self.running = False

    @property
    def docs(self):
        return self.w.docs

    # ------------------------------------------------------------ the flow
    async def export(self, default: Format = "pdf") -> None:
        if self.running:
            return
        self.running = True
        try:
            with self.w._client:  # also from a background task (the preview's button)
                await self._export(default)
        finally:
            self.running = False

    async def _export(self, default: Format) -> None:
        if self.w.preview.state.status == "empty":  # the shortcut, or the palette
            ui.notify(NO_PAPER)
            return
        if not await self._saved():
            return
        where = await self._ask_where(default)
        if where is None:
            return
        options = await self._questions(where)
        if options is None:
            return
        name = where.path.name
        busy = ui.notification(tx("export.exporting", name=name), spinner=True, timeout=None)
        try:
            if where.format == "pdf":
                notes = await self.service.pdf(where.path, options)
            elif where.format == "latex":
                notes = await self.service.latex(where.path, options)
            else:
                notes = await self.service.docx(where.path, options)
        except ExportFailed as exc:
            busy.dismiss()
            ui.notify(
                tx("export.wasn_t_exported", name=name, exc=exc),
                type="negative",
                multi_line=True,
                close_button=tx("common.ok"),
                timeout=0,
            )
            return
        except OSError as exc:
            busy.dismiss()
            ui.notify(
                tx("export.could_not_write", path=where.path, exc=exc.strerror or exc),
                type="negative",
                multi_line=True,
                close_button=tx("common.ok"),
                timeout=0,
            )
            return
        busy.dismiss()
        self.w.recent.exported_to(where.path.parent)
        STATS.count(feature_key("export", where.format))
        if self.w.registration.ask_due():  # once, after the first export (P5)
            ui.timer(1.5, lambda: self.w._register(asked=True), once=True)
        if not notes.items:
            ui.notify(tx("export.exported", name=name), type="positive")
            return
        n = len(notes.items)
        lines = "\n".join(f"· {item[0].upper()}{item[1:]}." for item in notes.items)
        ui.notify(
            tx("export.simplified", name=name, n=n, lines=lines),
            type="positive",
            multi_line=True,
            close_button=tx("common.ok"),
            timeout=0,
        )

    # ------------------------------------------------------------ saved first
    async def _saved(self) -> bool:
        """Made from the saved paper: a new paper is saved first; unsaved changes are
        saved at once with AutoSave on, else after asking once."""
        files = self.w.files
        await files.sync_editors()
        if self.docs.path is None:
            if not await self._ask(
                tx("export.save_the_paper_first"),
                tx("export.an_export_is_made_from"),
                tx("common.save"),
            ):
                return False
            return await files.save_as()
        if not self.docs.is_edited:
            return True
        if files.autosave:
            return await files.save()
        if not await self._ask(
            tx("export.you_have_unsaved_changes_save"),
            tx("export.an_export_is_made_from"),
            tx("export.save_and_export"),
        ):
            return False
        return await files.save()

    async def _ask(self, title: str, text: str, action: str) -> bool:
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:440px"):
            Text("h2", title).style("margin:0;font-size:18px;font-weight:600")
            ui.label(text).classes("text-sm")
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: dialog.submit(False), classes="btn")
                HtmlButton(action, lambda: dialog.submit(True), classes="pri")
        answer = await dialog
        dialog.delete()
        return bool(answer)

    # ------------------------------------------------------------ where
    def _has_comments(self) -> bool:
        return any(b.comment_ids() for b in self.docs.document.blocks)

    def _cites(self) -> bool:
        return bool(cited_keys(self.service.written(self.docs.document).text))

    async def _ask_where(self, default: Format) -> Where | None:
        folder = self.w.recent.export_folder or (self.docs.path.parent if self.docs.path else None)
        stem = self.docs.name
        keys = list(FORMATS)
        formats = [[k, FORMATS[k][0], FORMATS[k][1]] for k in keys]
        comments = False if self._has_comments() else None
        zotero = False if self._cites() else None
        if self.w.windows.native:
            result = await self.w.windows.file_dialog(
                self.w.session.id,
                kind="export",
                directory=str(folder or ""),
                filename=stem + FORMATS[default][1],
                formats=formats,
                index=keys.index(default),
                comments=comments,
                zotero=zotero,
            )
            if isinstance(result, dict) and result.get("error"):
                log.warning("Export dialog failed: %s", result["error"])
                return await self._dialog(folder, stem, default, comments, zotero)
            if not isinstance(result, dict) or not result.get("path"):
                return None
            path = Path(result["path"])
            fmt = result.get("format") or format_of(path.name)
            if fmt not in FORMATS:
                fmt = default
                path = path.with_name(path.name + FORMATS[fmt][1])
            asked = result.get("comments") if "format" in result else None
            if fmt == "pdf" and comments is not None and asked is None:
                asked = await self._ask(
                    tx("export.include_the_comments_as_pdf"),
                    tx("export.each_comment_becomes_a_note"),
                    tx("export.include_them"),
                )
            as_fields = result.get("zotero") if "format" in result else None
            if fmt == "docx" and zotero is not None and as_fields is None:
                as_fields = await self._ask(
                    tx("export.citations_as_zotero_fields"),
                    tx("export.zotero_s_word_plugin_can"),
                    tx("export.zotero_fields"),
                )
            return Where(
                path,
                fmt,
                bool(asked) if fmt == "pdf" else None,
                bool(as_fields) if fmt == "docx" else None,
            )
        return await self._dialog(folder, stem, default, comments, zotero)

    async def _dialog(
        self,
        folder: Path | None,
        stem: str,
        default: Format,
        comments: bool | None,
        zotero: bool | None = None,
    ) -> Where | None:
        """The browser's stand-in for the system's save dialog: the file, the format,
        the comments box for a PDF of a paper with comments, the Zotero box for Word
        when it cites."""
        start = (folder or Path.home()) / (stem + FORMATS[default][1])
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("width:560px"):
            Text("h2", tx("export.export")).style("margin:0;font-size:18px;font-weight:600")
            box = ui.input(tx("export.file"), value=str(start)).props("dense outlined autofocus")
            box.classes("w-full sc-export-file")
            fmt = (
                ui.select(
                    {k: FORMATS[k][0] for k in FORMATS}, value=default, label=tx("export.format")
                )
                .props("dense outlined")
                .classes("w-64 sc-export-format")
            )
            check = ui.checkbox(tx("export.include_comments_as_pdf_notes"), value=False)
            check.classes("sc-export-comments")
            check.visible = comments is not None and default == "pdf"
            fields = ui.checkbox(tx("export.citations_as_zotero_fields_2"), value=False)
            fields.classes("sc-export-zotero")
            fields.visible = zotero is not None and default == "docx"
            message = Text("div", "").classes("sc-set-help").style("color:#a3281d")

            def format_changed(e: Any) -> None:
                key = e.value
                path = Path(box.value.strip() or str(start))
                if format_of(path.name):
                    path = path.with_suffix(FORMATS[key][1])
                box.value = str(path)
                check.visible = comments is not None and key == "pdf"
                fields.visible = zotero is not None and key == "docx"
                message.text = ""

            fmt.on_value_change(format_changed)

            def finish() -> None:
                text = box.value.strip()
                if not text:
                    return
                path = Path(text).expanduser()
                key = fmt.value
                if format_of(path.name) != key:
                    path = path.with_name(path.name + FORMATS[key][1])
                if not path.parent.is_dir():
                    message.text = tx("export.there_is_no_such_folder")
                    return
                if path.exists() and not message.text.startswith("Click"):
                    message.text = tx("export.click_export_again_to_replace", name=path.name)
                    return
                dialog.submit(
                    Where(
                        path,
                        key,
                        bool(check.value) if key == "pdf" else None,
                        bool(fields.value) if key == "docx" else None,
                    )
                )

            box.on("keydown.enter", finish)
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: dialog.submit(None), classes="btn")
                HtmlButton(tx("export.export"), finish, classes="pri")
        result = await dialog
        dialog.delete()
        return result

    # ------------------------------------------------------------ questions
    async def _questions(self, where: Where) -> ExportOptions | None:
        """The questions that apply, in one small message; none, no message."""
        options = ExportOptions(
            accept=self.w.show_pending,
            comments=bool(where.comments),
            zotero=bool(where.zotero),
        )
        authors = self.docs.pending_authors()
        pending, by_ai = pending_count(authors)
        ask_pending = pending and where.format != "docx"
        state = self.w.preview.state
        left = (
            state.problem.left_out
            if state.problem is not None and state.problem.kind == "block"
            else []
        )
        template = self.docs.template
        ask_colours = template.colour_rule == "forbids" and uses_colours(self.docs.document)
        if not (ask_pending or left or ask_colours):
            return options
        go: dict[str, Callable[[], Awaitable[Any] | Any]] = {}
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-4").style("width:520px"):
            Text("h2", tx("export.export_2", name=where.path.name)).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            if ask_pending:
                ai = tx("export.by_ai", by_ai=by_ai) if by_ai else ""
                shown = tx("export.as_accepted") if self.w.show_pending else tx("export.left_out")
                with ui.column().classes("gap-1 sc-export-pending"):
                    ui.label(
                        tx(
                            "export.pending_change_exported_as_shown",
                            pending=pending,
                            n=pending,
                            ai=ai,
                            shown=shown,
                        )
                    ).classes("text-sm")
                    go["review"] = lambda: self.w._go_to_change(1)
                    HtmlButton(
                        tx("export.review_them_first"),
                        lambda: dialog.submit("review"),
                        classes="tb link",
                    ).classes("text-sm self-start")
            if left:
                n = len(left)
                with ui.column().classes("gap-1 sc-export-left"):
                    ui.label(
                        tx(
                            "export.block_can_t_be_printed",
                            n_value=n,
                            n=n,
                        )
                    ).classes("text-sm")
                    go["fix"] = lambda: self.w._show_left_out(state, left[0])
                    HtmlButton(
                        tx("export.fix_it_first"), lambda: dialog.submit("fix"), classes="tb link"
                    ).classes("text-sm self-start")
            colours = None
            if ask_colours:
                with ui.column().classes("gap-1 sc-export-colours"):
                    ui.label(
                        tx(
                            "export.the_paper_uses_coloured_text",
                            summary=template.colour_policy.summary,
                        )
                    ).classes("text-sm")
                    colours = (
                        ui.radio(
                            {
                                "remove": tx("export.remove_colours_in_the_export"),
                                "keep": tx("export.keep_them"),
                            },
                            value="remove",
                        )
                        .props("dense")
                        .classes("text-sm")
                    )
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: dialog.submit(None), classes="btn")
                HtmlButton(tx("export.export"), lambda: dialog.submit("export"), classes="pri")
        answer = await dialog
        keep = colours is None or colours.value == "keep"
        dialog.delete()
        if answer in go:
            result = go[answer]()
            if hasattr(result, "__await__"):
                await result
            return None
        if answer != "export":
            return None
        options.colours = keep
        return options
