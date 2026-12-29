"""Crash recovery (PLAN.md §2.6): while a document has unsaved changes, a copy
is kept in state/recovery/, apart from the document itself. The copy is
removed when the document is saved or closed without changes. Copies left at
start-up are from a crash (or a window closed without saving) and are offered
back to the user."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sciribe.config.paths import state_dir
from sciribe.core.document.model import Document
from sciribe.core.fileformat import sciribe_file


@dataclass(frozen=True)
class RecoveredCopy:
    document_id: str
    file: Path
    original: Path | None  # the document's own file; None if it was never saved
    title: str
    saved_at: datetime


class Recovery:
    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder or state_dir() / "recovery"
        self.offered = False  # the start-up offer was shown

    def _files(self, document_id: str) -> tuple[Path, Path]:
        return self.folder / f"{document_id}.sciribe", self.folder / f"{document_id}.json"

    def keep(self, document: Document, original: Path | None) -> None:
        """Write (or overwrite) the recovery copy of `document`."""
        copy, info = self._files(document.id)
        sciribe_file.write(document, copy)
        record = {
            "document_id": document.id,
            "original": str(original) if original else None,
            "title": sciribe_file.document_title(document),
            "saved_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }
        temp = info.with_suffix(".tmp")
        temp.write_text(json.dumps(record, indent=2), "utf-8")
        os.replace(temp, info)

    def discard(self, document_id: str) -> None:
        for path in self._files(document_id):
            path.unlink(missing_ok=True)

    def left_over(self) -> list[RecoveredCopy]:
        """Copies found now, newest first."""
        out = []
        for info in self.folder.glob("*.json"):
            try:
                record = json.loads(info.read_text("utf-8"))
                copy = self._files(record["document_id"])[0]
                if not copy.is_file():
                    continue
                out.append(
                    RecoveredCopy(
                        record["document_id"],
                        copy,
                        Path(record["original"]) if record.get("original") else None,
                        record.get("title", ""),
                        datetime.fromisoformat(record["saved_at"]),
                    )
                )
            except (OSError, ValueError, KeyError):
                continue
        return sorted(out, key=lambda c: c.saved_at, reverse=True)

    def restore(self, copy: RecoveredCopy) -> Document:
        """The recovered document. Raises FileFormatError."""
        return sciribe_file.read(copy.file).document
