"""The Export dialog on macOS (PLAN.md §7.2, Phase 10): the system's save panel with
a Format menu (PDF, Word, LaTeX) and, for PDF when the paper has comments, *Include
comments as PDF notes*; for Word when it cites, *Citations as Zotero fields*.
pywebview's save panel shows neither. Runs in the window process (window_host.py), on
its main thread."""

from __future__ import annotations

import threading
from pathlib import PurePosixPath
from typing import Any

import AppKit  # type: ignore[import-not-found]
import Foundation  # type: ignore[import-not-found]
import objc  # type: ignore[import-not-found]
from PyObjCTools import AppHelper  # type: ignore[import-not-found]

from sciribe.core.text import tx


class SciribeExportFormat(AppKit.NSObject):
    """The Format menu's target: the file's extension and the format's box follow."""

    def changed_(self, sender: Any) -> None:
        index = int(sender.indexOfSelectedItem())
        key, _, ext = self.formats[index]
        self.panel.setAllowedFileTypes_([ext.lstrip(".")])
        name = str(self.panel.nameFieldStringValue() or "")
        stem = PurePosixPath(name).stem if PurePosixPath(name).suffix else name
        self.panel.setNameFieldStringValue_(stem + ext)
        for box_key, box in self.boxes.items():
            box.setHidden_(key != box_key)

    @objc.python_method
    def setup(self, panel: Any, formats: list, boxes: dict) -> None:
        self.panel = panel
        self.formats = formats
        self.boxes = boxes


def export_panel(
    directory: str,
    filename: str,
    formats: list,
    index: int,
    comments: bool | None,
    zotero: bool | None = None,
) -> dict[str, Any] | None:
    """{"path", "format", "comments", "zotero"} or None when cancelled. `formats`
    holds [key, label, extension]; `comments` (PDF) and `zotero` (Word) None hide
    their box (no comments, no citations in the paper), else its first state."""
    result: dict[str, Any] = {}
    done = threading.Event()

    def run() -> None:
        try:
            panel = AppKit.NSSavePanel.savePanel()
            panel.setTitle_(tx("export.export"))
            panel.setPrompt_(tx("export.export"))
            if directory:
                panel.setDirectoryURL_(Foundation.NSURL.fileURLWithPath_(directory))
            panel.setNameFieldStringValue_(filename)
            panel.setAllowedFileTypes_([formats[index][2].lstrip(".")])
            panel.setAllowsOtherFileTypes_(False)
            panel.setCanSelectHiddenExtension_(False)

            asked = {"pdf": (tx("export.include_comments_as_pdf_notes"), comments)}
            asked["docx"] = (tx("export.citations_as_zotero_fields_2"), zotero)
            height = 64 if comments is not None or zotero is not None else 40
            view = AppKit.NSView.alloc().initWithFrame_(((0, 0), (440, height)))
            label = AppKit.NSTextField.labelWithString_(tx("export.format_2"))
            label.setFrame_(((20, height - 32), (70, 22)))
            label.setAlignment_(AppKit.NSTextAlignmentRight)
            view.addSubview_(label)
            popup = AppKit.NSPopUpButton.alloc().initWithFrame_pullsDown_(
                ((96, height - 36), (220, 28)), False
            )
            popup.addItemsWithTitles_([f[1] for f in formats])
            popup.selectItemAtIndex_(index)
            view.addSubview_(popup)
            boxes: dict[str, Any] = {}
            for key, (title, state) in asked.items():
                if state is None:
                    continue
                box = AppKit.NSButton.checkboxWithTitle_target_action_(title, None, None)
                box.setFrame_(((96, 8), (300, 22)))
                box.setState_(1 if state else 0)
                box.setHidden_(formats[index][0] != key)
                view.addSubview_(box)
                boxes[key] = box
            target = SciribeExportFormat.alloc().init()
            target.setup(panel, formats, boxes)
            popup.setTarget_(target)
            popup.setAction_("changed:")
            panel.setAccessoryView_(view)
            if panel.runModal() == AppKit.NSModalResponseOK:
                key = formats[int(popup.indexOfSelectedItem())][0]
                result.update(
                    path=str(panel.URL().path()),
                    format=key,
                    comments=bool("pdf" in boxes and boxes["pdf"].state() == 1),
                    zotero=bool("docx" in boxes and boxes["docx"].state() == 1),
                )
            del target
        except Exception as exc:  # reported; the app falls back to asking itself
            result["error"] = str(exc)
        finally:
            done.set()

    AppHelper.callAfter(run)
    done.wait()
    return result or None
