"""Saving and opening in a window (PLAN.md §2.1, §2.6): Save, Save As, Open,
Recent, Show in Finder, AutoSave, the save status, crash recovery and the
"Save changes?" question when a window closes.

The desktop app uses the system's file dialogs; in a browser (development
and tests) a simple dialog asks for the path instead.
"""

from __future__ import annotations

import dataclasses
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from nicegui import context, ui

from sciribe.core.document.model import Document, new_document_id
from sciribe.core.fileformat import sciribe_file
from sciribe.core.fileformat.sciribe_file import (
    EXTENSION,
    FileFormatError,
    content_key,
    document_title,
    word_count,
)
from sciribe.core.text import date_text, tx
from sciribe.services.recent import RecentFiles
from sciribe.services.recovery import Recovery
from sciribe.services.system import REVEAL_LABEL, reveal
from sciribe.services.versions import Version
from sciribe.ui.safe import q
from sciribe.ui.theme import HtmlButton, Text, menu_item, menu_separator, submenu

if TYPE_CHECKING:
    from sciribe.services.settings import SettingsService
    from sciribe.ui.shell.keys import KeyLabels
    from sciribe.ui.shell.windows import Session, Windows

FILE_TYPES = (tx("files.sciribe_documents_sciribe"),)


def _when(time_: datetime) -> str:
    """Today 14:20, Yesterday 09:05, 27 Dec 14:20, or 27 Dec 2025 14:20."""
    today = datetime.now().date()
    day = time_.date()
    clock = time_.strftime("%H:%M")
    if day == today:
        return tx("files.today", clock=clock)
    if (today - day).days == 1:
        return tx("files.yesterday", clock=clock)
    return date_text(day, year=day.year != today.year, clock=clock)


TICK = 2.0  # seconds between checks for the recovery copy


def short_folder(folder: Path, limit: int = 48) -> str:
    """A folder as the Open recent menu shows it: ~ for the home folder, and when long
    only its last parts, which tell papers apart (…/Papers/Review)."""
    try:
        text = "~/" + folder.relative_to(Path.home()).as_posix()
    except ValueError:
        text = folder.as_posix()
    if len(text) <= limit:
        return text
    parts = folder.parts
    for n in (2, 1):
        tail = "…/" + "/".join(parts[-n:])
        if len(tail) <= limit or n == 1:
            return tail
    return text


class FileActions:
    def __init__(
        self,
        session: Session,
        windows: Windows,
        settings: SettingsService,
        recent: RecentFiles,
        recovery: Recovery,
        *,
        show_document: Callable[[Document, Path | None, bool], Awaitable[None]],
        sync_editors: Callable[[], Awaitable[bool]],
    ) -> None:
        self.session = session
        self.windows = windows
        self.docs = session.docs
        self.settings = settings
        self.recent = recent
        self.recovery = recovery
        self.show_document = show_document  # puts a document in this window
        self.sync_editors = sync_editors  # reads edits not yet sent into the document
        self.autosave = settings.get("app").saving.autosave  # this window's switch
        # This window's client: the AutoSave timer is made in it, also when a change
        # comes from a background task (step 7a: a template value of a saved paper).
        self._client = context.client
        self.discarded = False  # "Don't save" was chosen as the window closed
        self.error: str | None = None
        self.saved_at: float | None = None
        self._autosave_timer: ui.timer | None = None
        self._kept_key: str | None = None
        self._kept_at = 0.0
        self._offered_empty = False  # the empty document's offer was made
        self.labels: list[Callable[[], None]] = []  # called when the save state changes

    # ------------------------------------------------------------ building
    def build_save_status(self, keys: KeyLabels) -> None:
        """The save status in the status bar (PLAN.md §2.6; the toolbar's Save button
        went in P2): Not saved, Edited, Saving… or Saved, red after a failed save; a
        click saves, the tooltip says where."""
        self.keys = keys
        self.save_button = HtmlButton("", self.save, classes="tb sc-save")
        self.labels.append(self._show_status)

    def build_autosave_switch(self) -> None:
        """AutoSave On/Off, in the status bar."""
        self.autosave_button = HtmlButton("", self._toggle_autosave, classes="tb sc-autosave")
        self.labels.append(self._show_autosave)

    def build_menu_items(self, keys: KeyLabels) -> None:
        """Save, Save As and Show in Finder, for the File menu."""
        keys.menu_item(tx("command.file.save"), "file.save", self.save, icon="save")
        keys.menu_item(tx("command.file.save_as"), "file.save_as", self.save_as, icon="save_edit")
        self.reveal_item = menu_item(REVEAL_LABEL, self._reveal, icon="folder_search")
        self.labels.append(self._show_reveal)
        self.versions_item = menu_item(tx("menu.file.versions"), self.show_versions, icon="history")
        self.labels.append(self._show_versions_item)

    def build_recent(self, top: ui.menu) -> None:
        """File → Open recent: the recent documents in a menu of their own, so File stays
        short (the user, 2026-12-27); rebuilt when they change. Choosing one closes File
        (`top`) too."""
        self.file_menu = top
        self.recent_menu = submenu(tx("menu.file.open_recent"), "")
        self.recent_item = self.recent_menu.entry
        self.recent_menu.palette_skip = True  # papers, not commands (the palette, P3)
        self.labels.append(self._show_recent)

    def start(self) -> None:
        ui.timer(TICK, self._keep_recovery)
        # Another window saved or opened a document: its Recent list changed.
        self._unsubscribe = self.settings.bus.subscribe("recent.changed", self._show_recent)
        self.refresh()
        ui.timer(1.0, self.offer_empty_restore, once=True)  # a document opened empty

    # ------------------------------------------------------------ state shown
    def refresh(self) -> None:
        for show in self.labels:
            show()

    def _show_status(self) -> None:
        docs = self.docs
        unsaved = docs.path is None or docs.is_edited
        if self.error:
            text, tip = tx("status.not_saved"), self.error
        else:
            if docs.path is None:
                text = tx("status.not_saved")
                tip = tx("status.tip_not_saved")
            elif docs.is_edited and self.autosave and docs.is_emptied():
                text = tx("status.edited")
                tip = tx("status.tip_empty")
            elif docs.is_edited:
                text = tx("status.saving") if self.autosave else tx("status.edited")
                tip = f"{docs.path}"
            else:
                when = (
                    datetime.fromtimestamp(self.saved_at).strftime("%H:%M") if self.saved_at else ""
                )
                text = tx("status.saved")
                tip = (
                    tx("status.tip_saved_at", path=docs.path, time=when) if when else f"{docs.path}"
                )
        button = self.save_button
        button.text = text
        button.classes(add="error" if self.error else None, remove=None if self.error else "error")
        button.classes(add="unsaved" if unsaved else None, remove=None if unsaved else "unsaved")
        shortcut = self.keys.text("file.save")
        save = tx("command.file.save")
        label = tx("status.save_label", keys=shortcut) if shortcut else save
        tip = tip.replace('"', "&quot;")
        title = tx("status.save_tip", label=label, status=text, tip=tip)
        button.props(f'title="{q(title)}" aria-label="{q(tx("status.save_aria", status=text))}"')

    def _show_autosave(self) -> None:
        self.autosave_button.text = tx(
            "status.autosave_on" if self.autosave else "status.autosave_off"
        )
        if self.docs.path is None:
            key = (
                "status.autosave_tip_unsaved_on"
                if self.autosave
                else "status.autosave_tip_unsaved_off"
            )
            tip = tx(key)
        elif self.autosave:
            tip = tx("status.autosave_tip_on")
        else:
            tip = tx("status.autosave_tip_off")
        self.autosave_button.props(f'title="{q(tip)}"')
        self.autosave_button.classes(
            add="on" if self.autosave and self.docs.path else None,
            remove="on" if not (self.autosave and self.docs.path) else None,
        )

    def _show_reveal(self) -> None:
        if self.docs.path:
            self.reveal_item.props(remove="disable")
        else:
            self.reveal_item.props("disable")

    def _show_versions_item(self) -> None:
        """Greyed, with a tooltip saying why, while the paper has no versions."""
        if self.docs.versions.newest(self.docs.document.id):
            self.versions_item.props(remove="disable").props('title=""')
        else:
            self.versions_item.props(f'disable title="{q(tx("menu.file.no_versions"))}"')

    def _show_recent(self) -> None:
        """Each document's name, cut with … when long, its folder under it in grey; the
        whole path in the tooltip."""
        entries = self.recent.list()
        # Greyed when empty; its menu then doesn't open either (no empty box).
        if entries:
            self.recent_item.props(remove="disable")
            self.recent_menu.props(remove="no-parent-event")
        else:
            self.recent_item.props("disable")
            self.recent_menu.props("no-parent-event")
        self.recent_menu.clear()
        with self.recent_menu:
            for entry in entries:
                with (
                    ui.menu_item(on_click=lambda p=entry.path: self._open_recent(p))
                    .classes("sc-recent")
                    .props(f'title="{q(entry.path)}"')
                ):
                    with ui.column().classes("gap-0 sc-recent-text"):
                        Text("span", entry.path.stem).classes("sc-recent-name")
                        Text("span", short_folder(entry.path.parent)).classes("sc-recent-folder")
            if entries:  # nothing to clear otherwise
                menu_separator()
                menu_item(tx("menu.file.clear_recent"), self._clear_recent, icon=None)

    async def _open_recent(self, path: Path) -> None:
        self.file_menu.close()  # the submenu closes itself; File too
        await self.open_path(path)

    def _clear_recent(self) -> None:
        self.file_menu.close()
        self.recent.clear()
        self.settings.bus.publish("recent.changed")

    # ------------------------------------------------------------ changes
    def changed(self) -> None:
        """The document changed: AutoSave soon, if on."""
        if self._autosave_timer:
            self._autosave_timer.cancel()
            self._autosave_timer = None
        if self.docs.path and self.autosave and self.docs.is_edited and not self.docs.is_emptied():
            delay = self.settings.get("app").saving.autosave_delay_seconds
            with self._client:
                self._autosave_timer = ui.timer(delay, self._autosave_now, once=True)
        self.refresh()

    async def _autosave_now(self) -> None:
        self._autosave_timer = None
        if (
            self.docs.path
            and self.autosave
            and self.docs.is_edited
            and not self.docs.is_emptied()  # never an empty document over a file with text
        ):
            await self._write(self.docs.path)

    def _keep_recovery(self) -> None:
        """Keep a recovery copy while there are unsaved changes (PLAN.md §2.6)."""
        docs = self.docs
        if not docs.is_edited:
            return
        interval = self.settings.get("app").saving.recovery_interval_seconds
        if time.monotonic() - self._kept_at < interval:
            return
        key = content_key(docs.document)
        if key == self._kept_key:
            return
        try:
            self.recovery.keep(docs.document, docs.path)
            self._kept_key, self._kept_at = key, time.monotonic()
        except OSError:
            pass  # tried again at the next tick

    def closed(self) -> None:
        """The window closed: keep unsaved changes for the next start."""
        self._unsubscribe()
        if self.docs.is_edited and not self.discarded:
            try:
                self.recovery.keep(self.docs.document, self.docs.path)
            except OSError:
                pass
        else:
            self.recovery.discard(self.docs.document.id)

    # ------------------------------------------------------------ saving
    async def _write(self, path: Path) -> bool:
        await self.sync_editors()
        try:
            path = self.docs.save(path)
        except OSError as exc:
            self.error = tx("files.could_not_save_to", path=path, exc=exc.strerror or exc)
            ui.notify(self.error, type="negative", multi_line=True)
            self.refresh()
            return False
        self.error = None
        self.saved_at = time.time()
        self.recovery.discard(self.docs.document.id)
        self._add_recent(path, self.docs.title)
        self.refresh()
        return True

    def _add_recent(self, path: Path, title: str) -> None:
        self.recent.add(path, title)
        self.settings.bus.publish("recent.changed")

    async def save(self) -> bool:
        """Save (⌘S); the first save asks where. True if saved."""
        if self.docs.path is None:
            return await self.save_as()
        return await self._write(self.docs.path)

    async def save_as(self) -> bool:
        """Save As (⇧⌘S). True if saved."""
        await self.sync_editors()
        suggested = (
            self.docs.path if self.docs.path else self.docs.suggested_path(self.recent.last_folder)
        )
        path = await self._ask_save_path(suggested)
        if path is None:
            return False
        return await self._write(path)

    def set_autosave(self, on: bool) -> None:
        """AutoSave changed in Settings: every window follows."""
        self.autosave = on
        self.changed()

    async def _toggle_autosave(self) -> None:
        """On / Off, saved or not (the user): a paper without a file starts saving once
        it is saved; saving itself is File → Save."""
        self.autosave = not self.autosave
        path = self.docs.path
        if path and self.autosave and self.docs.is_edited and not self.docs.is_emptied():
            await self._write(path)
        self.refresh()

    def _reveal(self) -> None:
        if self.docs.path:
            reveal(self.docs.path)

    # ------------------------------------------------------------ opening
    async def ok_to_close(self) -> bool:
        """Before the window closes: save or confirm. True to close."""
        docs = self.docs
        await self.sync_editors()
        if not docs.is_edited:
            return True
        if docs.path and self.autosave and not docs.is_emptied():
            return await self._write(docs.path)
        answer = await self._ask_save_changes()
        if answer == "save":
            return await self.save()
        if answer == "discard":
            self.discarded = True
            self.recovery.discard(docs.document.id)
            return True
        return False

    async def open(self) -> None:
        """Open (⌘O)."""
        folder = self.docs.path.parent if self.docs.path else self.recent.last_folder
        path = await self._ask_open_path(folder)
        if path:
            await self.open_path(path)

    async def open_path(self, path: Path) -> None:
        """Open a document: in this window if it is untouched, else in a new one.
        A document that is open already has its window brought to the front."""
        showing = self.windows.find(path)
        if showing is not None:
            if showing is not self.session:
                self.windows.focus(showing)
            return
        try:
            loaded = sciribe_file.read(path)
        except FileFormatError as exc:
            ui.notify(
                tx("files.could_not_open", name=path.name, exc=exc),
                type="negative",
                multi_line=True,
            )
            return
        words = word_count(loaded.document)
        try:  # a version as opened (PLAN.md §2.6)
            self.docs.versions.keep_file(loaded.document.id, path, words, "opened")
        except OSError:
            pass
        await self.sync_editors()
        if self.docs.is_untouched:
            await self.show_document(loaded.document, path, False)
            self.docs.created = loaded.manifest.created
            await self.replaced()
            await self.offer_empty_restore()
        else:
            self.windows.open(loaded.document, path, created=loaded.manifest.created)
        self._add_recent(path, document_title(loaded.document))

    async def replaced(self) -> None:
        """Another document was put in this window (Open, Sample paper, restore)."""
        self.error = None
        self.saved_at = None
        self.autosave = self.settings.get("app").saving.autosave
        self.refresh()

    # ------------------------------------------------------------ versions
    async def offer_empty_restore(self) -> None:
        """A saved document that opens with no text, and a version with text: offered
        back (the blank-file case, PLAN.md §2.6)."""
        docs = self.docs
        if not docs.path or word_count(docs.document) or self._offered_empty:
            return
        self._offered_empty = True
        found = next((v for v in docs.versions.list(docs.document.id) if v.words), None)
        if found is None:
            return
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:460px"):
            Text("h2", tx("files.this_document_is_empty")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            when = _when(found.time).replace("Today", "today").replace("Yesterday", "yesterday")
            ui.label(tx("files.version_has_words", when=when, words=f"{found.words:,}"))
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("files.not_now"), lambda: dialog.submit(False), classes="btn")
                HtmlButton(tx("files.restore_it"), lambda: dialog.submit(True), classes="pri")
        answer = await dialog
        dialog.delete()
        if answer:
            await self.restore_version(found)

    async def restore_version(self, version: Version) -> None:
        """Put a version in this window; the text there now is kept as a version first,
        so restoring can be undone."""
        docs = self.docs
        try:
            document = docs.versions.read(version)
        except FileFormatError as exc:
            ui.notify(tx("files.could_not_restore", exc=exc), type="negative")
            return
        await self.sync_editors()
        try:
            docs.versions.keep_document(docs.document, "restore")
        except OSError as exc:
            ui.notify(tx("files.could_not_keep_the_text", exc=exc), type="negative")
            return
        path, created = docs.path, docs.created
        document = dataclasses.replace(document, id=docs.document.id)
        await self.show_document(document, path, True)
        docs.created = created
        await self.replaced()
        self.changed()  # AutoSave saves it
        ui.notify(tx("files.restored_the_version_from", time=_when(version.time)))

    async def open_version_copy(self, version: Version) -> None:
        """A version in a window of its own, as a new document (Save asks where)."""
        try:
            document = self.docs.versions.read(version)
        except FileFormatError as exc:
            ui.notify(tx("files.could_not_open_it", exc=exc), type="negative")
            return
        self.windows.open(dataclasses.replace(document, id=new_document_id()), None, edited=True)

    async def show_versions(self) -> None:
        """File → Version history…: the versions kept, each one's text to read, and
        Restore or Open as copy."""
        await self.sync_editors()
        found = self.docs.versions.list(self.docs.document.id)
        with (
            ui.dialog() as dialog,
            ui.card().classes("p-6 gap-3").style("width:820px;max-width:92vw"),
        ):
            Text("h2", tx("files.version_history")).style("margin:0;font-size:18px;font-weight:600")
            if not found:  # greyed in the menu; a shortcut or the palette
                dialog.close()
                ui.notify(tx("files.no_version_history_for_this"))
                return
            chosen: dict = {"v": found[0]}
            with ui.row().classes("w-full no-wrap gap-4").style("height:460px"):
                with ui.column().classes("gap-2 no-wrap").style("width:260px;height:100%"):
                    rows = ui.element("div").classes("sc-version-list")
                    Text("div", tx("files.kept_on_this_computer_only")).classes("sc-set-help")
                with ui.column().classes("grow gap-2 no-wrap").style("min-width:0;height:100%"):
                    with ui.row().classes("w-full justify-end gap-2"):
                        HtmlButton(tx("common.close"), dialog.close, classes="btn")
                        copy_button = HtmlButton(tx("files.open_as_copy"), None, classes="btn")
                        restore_button = HtmlButton(tx("files.restore"), None, classes="pri")
                        restore_button.props(f'title="{q(tx("files.your_text_now_is_kept"))}"')
                    preview = ui.element("div").classes("sc-version-text")

            def show(version: Version) -> None:
                chosen["v"] = version
                for row in rows:
                    row.classes(remove="on")
                    if getattr(row, "version", None) is version:
                        row.classes(add="on")
                preview.clear()
                try:
                    document = self.docs.versions.read(version)
                except FileFormatError as exc:
                    with preview:
                        Text("div", tx("files.can_t_be_read", exc=exc)).classes("sc-set-help")
                    return
                with preview:
                    for block in document.blocks:
                        text = block.text.strip()
                        if not text:
                            continue
                        heading = block.type in ("title", "heading")
                        Text("div", text).classes("sc-version-h" if heading else "sc-version-p")

            with rows:
                for version in found:
                    with ui.element("div").classes("sc-version-row") as row:
                        row.version = version  # type: ignore[attr-defined]
                        Text("div", _when(version.time)).style("font-weight:600")
                        Text(
                            "div",
                            tx(
                                "files.version_words", words=f"{version.words:,}", said=version.said
                            ),
                        ).classes("sc-set-help")
                    row.on("click", lambda v=version: show(v))

            async def restore() -> None:
                dialog.close()
                await self.restore_version(chosen["v"])

            async def copy() -> None:
                dialog.close()
                await self.open_version_copy(chosen["v"])

            copy_button.on("click", copy)
            restore_button.on("click", restore)
            show(found[0])
        dialog.open()

    # ------------------------------------------------------------ recovery
    def offer_recovery(
        self, on_restore: Callable[[Document, Path | None], Awaitable[None]]
    ) -> bool:
        """After a crash: offer the recovery copies left from the last run."""
        copies = [c for c in self.recovery.left_over() if c.document_id != self.docs.document.id]
        if not copies:
            return False
        with (
            ui.dialog().props("persistent") as dialog,
            ui.card().classes("p-6 gap-3").style("max-width:560px"),
        ):
            Text("h2", tx("files.restore_unsaved_changes")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            ui.label(tx("files.sciribe_closed_before_these_changes"))
            with ui.element("div").classes("sc-recovery-list"):
                for copy in copies:
                    with ui.element("div").classes("sc-recovery-row"):
                        with ui.element("div").classes("grow"):
                            Text("div", copy.title or tx("files.untitled")).style("font-weight:600")
                            where = str(copy.original) if copy.original else tx("files.never_saved")
                            at = copy.saved_at.astimezone()
                            when = date_text(at.date(), year=True, clock=at.strftime("%H:%M"))
                            Text("div", f"{where} · {when}").classes("sc-set-help")

                        async def restore(c=copy) -> None:
                            dialog.close()
                            try:
                                document = self.recovery.restore(c)
                            except FileFormatError as exc:
                                ui.notify(tx("files.could_not_restore", exc=exc), type="negative")
                                return
                            await on_restore(document, c.original)

                        HtmlButton(tx("files.restore"), restore, classes="tb boxed")

            def discard_all() -> None:
                for c in copies:
                    self.recovery.discard(c.document_id)
                dialog.close()

            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("files.discard_all"), discard_all, classes="btn")
                HtmlButton(tx("files.later"), dialog.close, classes="btn").props(
                    f'title="{q(tx("files.keep_them_and_ask_again"))}"'
                )
        dialog.open()
        return True

    # ------------------------------------------------------------ dialogs
    async def _ask_save_path(self, suggested: Path) -> Path | None:
        if self.windows.native:
            suggested.parent.mkdir(parents=True, exist_ok=True)
            result = await self.windows.file_dialog(
                self.session.id,
                kind="save",
                directory=str(suggested.parent),
                filename=suggested.name,
                file_types=FILE_TYPES,
            )
            return Path(result) if result else None
        return await self._path_dialog(
            tx("files.save_as"), tx("common.save"), suggested, must_exist=False
        )

    async def ask_file(self, title: str, file_types: tuple[str, ...]) -> Path | None:
        """A file to read in (references): the system's dialog, or the browser's stand-in."""
        folder = self.docs.path.parent if self.docs.path else self.recent.last_folder
        if self.windows.native:
            result = await self.windows.file_dialog(
                self.session.id, kind="open", directory=str(folder or ""), file_types=file_types
            )
            return Path(result) if result else None
        return await self._path_dialog(title, tx("common.open"), folder, must_exist=True)

    async def _ask_open_path(self, folder: Path | None) -> Path | None:
        if self.windows.native:
            result = await self.windows.file_dialog(
                self.session.id, kind="open", directory=str(folder or ""), file_types=FILE_TYPES
            )
            return Path(result) if result else None
        return await self._path_dialog(
            tx("common.open"), tx("common.open"), folder, must_exist=True
        )

    async def _path_dialog(
        self, title: str, action: str, start: Path | None, *, must_exist: bool
    ) -> Path | None:
        """The browser's stand-in for the system's file dialog."""
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("width:560px"):
            Text("h2", title).style("margin:0;font-size:18px;font-weight:600")
            box = (
                ui.input(tx("files.file"), value=str(start or ""))
                .props("dense outlined autofocus")
                .classes("w-full")
            )
            message = Text("div", "").classes("sc-set-help").style("color:#a3281d")

            def finish() -> None:
                path = Path(box.value.strip()).expanduser()
                if not box.value.strip():
                    return
                if not must_exist and path.suffix != EXTENSION:
                    path = path.with_name(path.name + EXTENSION)
                if must_exist and not path.is_file():
                    message.text = tx("files.there_is_no_such_file")
                    return
                if not must_exist and path.exists() and not message.text.startswith("Click"):
                    message.text = tx("files.click_again_to_replace", action=action, name=path.name)
                    return
                dialog.submit(path)

            box.on("keydown.enter", finish)
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: dialog.submit(None), classes="btn")
                HtmlButton(action, finish, classes="pri")
        result = await dialog
        dialog.delete()
        return result

    async def _ask_save_changes(self) -> str:
        """'save', 'discard' or 'cancel'."""
        name = self.docs.name
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:480px"):
            Text("h2", tx("files.save_changes_to", name=name)).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            ui.label(tx("files.your_changes_are_lost_if"))
            with ui.row().classes("w-full justify-between gap-2"):
                HtmlButton(tx("files.don_t_save"), lambda: dialog.submit("discard"), classes="btn")
                with ui.row().classes("gap-2"):
                    HtmlButton(tx("common.cancel"), lambda: dialog.submit("cancel"), classes="btn")
                    HtmlButton(tx("common.save"), lambda: dialog.submit("save"), classes="pri")
        answer = await dialog
        dialog.delete()
        return answer or "cancel"
