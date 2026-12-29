"""File → Import… (PLAN.md §7, Phase 11): a LaTeX project, a Word file or a PDF made a
new paper. The file is read with a progress line (and Skip the AI while the AI reads);
the paper opens in this window when it is untouched, else in a new one; then one
summary: what was found, what was left out, the template, and how many things to
check (comments by Import)."""

from __future__ import annotations

import logging
from typing import Any

from nicegui import ui

from sciribe.core.io.import_base import Imported, ImportProblem
from sciribe.core.text import tx
from sciribe.services.importer import FILE_TYPES, ImportOptions, ImportService
from sciribe.ui.theme import HtmlButton, Text

log = logging.getLogger(__name__)

# What the report calls what was found, in this order; the rest as they are named.
FOUND_WORDS = (  # the counts' keys, and their texts' names (import.found.*)
    ("title", "title"),
    ("authors", "authors"),
    ("abstract", "abstract"),
    ("keywords", "keywords"),
    ("heading", "heading"),
    ("paragraph", "paragraph"),
    ("list", "list"),
    ("figures", "figures"),
    ("tables", "tables"),
    (tx("import.tables_as_pictures"), "tables_as_pictures"),
    ("equations", "equations"),
    (tx("import.equations_as_pictures"), "equations_as_pictures"),
    ("latex", "latex"),
    ("statements", "statements"),
    ("footnotes", "footnotes"),
    ("references", "references"),
    ("citations", "citations"),
    (tx("import.citations_linked"), "citations_linked"),
    (tx("import.citations_linked_by_the_ai"), "citations_linked_by_the_ai"),
    (tx("import.references_looked_up"), "references_looked_up"),
    (tx("import.references_read_by_the_ai"), "references_read_by_the_ai"),
    (tx("import.references_kept_as_written"), "references_kept_as_written"),
    ("comments", "comments"),
    (tx("import.tracked_changes"), "tracked_changes"),
)
_QUIET = {"checks", "image", "reference list", "run-in headings", "columnbreak",
          "references from Zotero or Mendeley", "spacing commands left out",
          "equations in the text", "quote"}  # fmt: skip


def found_line(found: dict[str, int]) -> str:
    """ "the title, 4 authors, the abstract, 23 headings…" from the counts."""
    parts = []
    for key, name in FOUND_WORDS:
        if n := found.get(key, 0):
            parts.append(tx(f"import.found.{name}", n=n))
    known = {k for k, _ in FOUND_WORDS} | _QUIET
    for key, n in found.items():
        if n and key not in known:
            parts.append(f"{n} {key}")
    return ", ".join(parts)


class _Busy:
    """The import's one notification, whichever is showing, dismissed at the end."""

    def __init__(self, note: dict[str, Any]) -> None:
        self.note = note

    def dismiss(self) -> None:
        shown = self.note["busy"]
        if shown is not None:
            self.note["busy"] = None
            self.note["ours"].add(id(shown))
            shown.dismiss()


class ImportActions:
    def __init__(self, window: Any) -> None:
        self.w = window  # the MainWindow: its paper, files, windows and AI
        self.running = False

    async def run(self) -> None:
        if self.running:
            return
        self.running = True
        try:
            with self.w._client:  # notes and dialogs in this window, after each await
                await self._run()
        finally:
            self.running = False

    async def _run(self) -> None:
        w = self.w
        path = await w.files.ask_file(tx("import.import_a_paper"), FILE_TYPES)
        if path is None:
            return
        ai_ready = (await w.ai.readiness()) is None  # no question: the AI is used if set up
        skipped = {"yes": False}

        async def ask(key: str, user: str) -> str:
            return await w.ai.ask(key, w.ai.system_prompt(key), user)

        options = ImportOptions(
            tectonic=w.settings.get("export").tectonic or "",
            ai=ask if ai_ready else None,
            skip_ai=lambda: skipped["yes"],
        )
        # One notification: the progress line, with Skip the AI on it while the AI reads.
        note: dict[str, Any] = {"busy": None, "ai": False, "ours": set()}

        def show(message: str, skip_button: bool = False) -> None:
            if note["busy"] is not None:
                note["ours"].add(id(note["busy"]))  # dismissed by Sciribe, not by Skip
                note["busy"].dismiss()
            note["busy"] = ui.notification(
                message, spinner=True, timeout=None, multi_line=True,
                close_button=tx("import.skip_the_ai") if skip_button else False,
            )  # fmt: skip
            if skip_button:
                note["busy"].on_dismiss(skip)

        def skip(event: Any) -> None:
            if id(event.sender) in note["ours"] or skipped["yes"]:
                return
            # What the AI hasn't read yet is marked to check instead.
            skipped["yes"] = True
            note["busy"] = None
            show(tx("import.going_on_without_the_ai"))

        def say(message: str) -> None:
            # The AI's steps get Skip the AI (by their text, in any language).
            ai_step = message in (
                tx("import.the_ai_is_reading_the"),
                tx("import.the_ai_is_reading_the_2"),
            )
            if ai_step and not note["ai"] and not skipped["yes"]:
                note["ai"] = True
                show(message, skip_button=True)
            elif note["busy"] is not None:
                note["busy"].message = message

        show(tx("import.reading", name=path.name))
        busy = _Busy(note)

        service = ImportService(w.docs.new_document)
        try:
            imported = await service.read(path, options, say)
        except ImportProblem as exc:
            busy.dismiss()
            ui.notify(
                tx("import.wasn_t_imported", name=path.name, exc=exc),
                type="negative",
                multi_line=True,
                close_button=tx("common.ok"),
                timeout=0,
            )
            return
        except Exception as exc:  # noqa: BLE001 - said, and logged for a report
            log.exception("import of %s failed", path.name)
            busy.dismiss()
            ui.notify(
                tx("import.wasn_t_imported_2", name=path.name, exc=exc),
                type="negative",
                multi_line=True,
                close_button=tx("common.ok"),
                timeout=0,
            )
            return
        busy.dismiss()
        await self._open(imported)

    async def _open(self, imported: Imported) -> None:
        """In this window when it is untouched (the report here), else in a new one
        (the report there, when it opens)."""
        w = self.w
        await w.files.sync_editors()
        if w.docs.is_untouched:
            await w._show_document(imported.document, None, edited=True)
            await w.files.replaced()
            w.files.changed()
            self.report(imported)
        else:
            session = w.windows.open(imported.document, None, edited=True)
            session.import_report = imported

    # ------------------------------------------------------------ the report
    def report(self, imported: Imported) -> None:
        w = self.w
        doc = imported.document
        checks = imported.found.get("checks", 0)
        custom = doc.template_custom if doc.template_custom else None
        kept = custom is not None and custom.get("key") == doc.template
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("width:600px"):
            Text("h2", tx("import.imported", source=imported.source)).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            found = found_line(imported.found)
            if found:
                Text("div", tx("import.found_line", found=found)).classes("sc-set-help")
            if imported.from_sciribe and imported.kind != "pdf":
                Text("div", tx("import.made_with_sciribe_its_template")).classes("sc-set-help")
            if kept:
                Text(
                    "div",
                    tx(
                        "import.template_kept_in_this_paper",
                        name=imported.template_name or custom["name"],
                    ),
                ).classes("sc-set-help")
            if imported.dropped:
                Text("div", tx("import.left_out") + "; ".join(imported.dropped) + ".").classes(
                    "sc-set-help"
                )
            for note in imported.notes:
                Text("div", f"{note[0].upper()}{note[1:]}.").classes("sc-set-help")
            if checks:
                Text(
                    "div",
                    tx(
                        "import.thing_to_check_comments_by",
                        checks=checks,
                        n=checks,
                    ),
                ).style("font-weight:600")
            else:
                Text("div", tx("import.nothing_to_check")).style("font-weight:600")
            equations = self._equations(imported)
            with ui.row().classes("w-full justify-end gap-2").style("margin-top:8px"):
                if kept and w.library.get(doc.template) is None:
                    HtmlButton(
                        tx("import.save_as_one_of_your"),
                        lambda: self._save_template(imported, dialog),
                        classes="btn",
                    )
                if equations:
                    HtmlButton(
                        tx(
                            "import.convert_equation_with_ai",
                            equations=equations,
                            n=equations,
                        ),
                        lambda: self._convert(imported, dialog),
                        classes="btn",
                    )
                HtmlButton(tx("common.ok"), dialog.close, classes="pri")
        dialog.on("hide", dialog.delete)
        dialog.open()

    def _equations(self, imported: Imported) -> int:
        from sciribe.services.import_equations import equation_pictures

        return len(equation_pictures(imported.document)) if imported.kind == "pdf" else 0

    def _save_template(self, imported: Imported, dialog) -> None:
        """The paper's own template saved to the user's templates, with the same key so
        the paper stays on it."""
        w = self.w
        data = imported.document.template_custom or {}
        name = str(data.get("name") or tx("import.imported_template"))
        if w.library.by_name(name):
            name = f"{name} ({imported.source})"
        saved = w.library.save(
            name,
            str(data.get("category") or "Scientific"),
            str(data.get("base") or "article"),
            dict(data.get("values") or {}),
            str(data.get("key")),
            data,
        )
        imported.document.template_custom = {**data, "name": saved["name"]}
        w.files.changed()
        ui.notify(tx("import.saved_as_under", name=saved["name"], category=saved["category"]))
        dialog.close()

    async def _convert(self, imported: Imported, dialog) -> None:
        """Convert with AI: only with a model that sees images."""
        from sciribe.services.import_equations import convert_equations

        w = self.w
        dialog.close()
        if not await w._ai_ready():
            return
        if "image/png" not in await w.ai.pictures_seen():
            ui.notify(
                tx("import.can_t_see_pictures_choose", model=w.ai.model),
                multi_line=True,
                close_button=tx("common.ok"),
                timeout=0,
            )
            return
        busy = ui.notification(tx("import.converting_the_equations"), spinner=True, timeout=None)

        async def see(text: str, picture) -> str:
            system = w.ai.system_prompt("import_equation")
            user = (
                tx("import.the_equation_s_text_as", text=text)
                if text
                else tx("import.the_equation")
            )
            return await w.ai.ask_seeing("import_equation", system, user, picture)

        def progress(n: int, total: int) -> None:
            busy.message = tx("import.converting_the_equations_of", n_value=n, total=total)

        try:
            done = await convert_equations(imported, see, progress)
        except Exception as exc:  # noqa: BLE001 - a used-up credit, no connection: said
            busy.dismiss()
            ui.notify(tx("import.the_ai_stopped", exc=exc), type="negative", multi_line=True,
                      close_button=tx("common.ok"), timeout=0)  # fmt: skip
            return
        busy.dismiss()
        await w._show_document(imported.document, w.docs.path, edited=True)
        w.files.changed()
        ui.notify(
            tx(
                "import.equation_converted_each_has_a",
                done=done,
                n=done,
            )
        )
