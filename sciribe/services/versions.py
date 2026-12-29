"""Versions (PLAN.md §2.6, decided 2026-12-28): earlier states of a document, kept on
this computer apart from the document, so text lost or changed by mistake can be found
again. One folder per document (its id) in state/versions/, with an index.

A version is kept when the document is opened, every ten minutes while it is written
(at a save), before a save that removes most of its text and before another version is
restored. All of today's are kept, then one a day for a month, then one a week; the
oldest go when a document's versions pass the size cap. A saved state is kept as a hard
link to the file (saving replaces the file, so the link keeps the old one): no copy is
written."""

from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from sciribe.config.paths import state_dir
from sciribe.core.document.model import Document
from sciribe.core.fileformat import sciribe_file
from sciribe.core.text import tx

EVERY = timedelta(minutes=10)  # between versions kept while writing
DAILY_FOR = timedelta(days=30)  # one a day for this long, then one a week
CAP = 200 * 1024 * 1024  # bytes of versions a document keeps at most

Reason = str  # "opened", "writing", "removal", "restore"
# Kept for the whole month, not thinned to one a day: the text from before a removal or
# a restore.
PROTECTED = ("removal", "restore")
REASONS = {
    "opened": tx("versions.opened"),
    "writing": tx("versions.while_writing"),
    "removal": tx("versions.before_text_was_removed"),
    "restore": tx("versions.before_a_version_was_restored"),
}


@dataclass(frozen=True)
class Version:
    file: Path
    time: datetime
    words: int
    reason: Reason

    @property
    def said(self) -> str:
        return REASONS.get(self.reason, "")


class Versions:
    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder or state_dir() / "versions"

    def _dir(self, document_id: str) -> Path:
        return self.folder / document_id

    def list(self, document_id: str) -> list[Version]:
        """The document's versions, newest first (those whose file is gone left out)."""
        index = self._dir(document_id) / "index.json"
        try:
            rows = json.loads(index.read_text("utf-8"))
        except (OSError, ValueError):
            return []
        out = []
        for row in rows if isinstance(rows, list) else []:
            try:
                version = Version(
                    self._dir(document_id) / str(row["file"]),
                    datetime.fromisoformat(str(row["time"])),
                    int(row.get("words") or 0),
                    str(row.get("reason") or ""),
                )
            except (KeyError, TypeError, ValueError):
                continue
            if version.file.is_file():
                out.append(version)
        return sorted(out, key=lambda v: v.time, reverse=True)

    def newest(self, document_id: str) -> Version | None:
        found = self.list(document_id)
        return found[0] if found else None

    def due(self, document_id: str, now: datetime | None = None) -> bool:
        """Ten minutes since the last version: one is kept at the next save."""
        last = self.newest(document_id)
        return last is None or (now or datetime.now()) - last.time >= EVERY

    def keep_file(
        self, document_id: str, path: Path, words: int, reason: Reason, now: datetime | None = None
    ) -> Version | None:
        """Keep the saved file `path` as a version (a hard link, or a copy on another
        disk). None when there is no file."""
        if not path.is_file():
            return None
        last = self.newest(document_id)
        if last is not None and _same_file(last.file, path):
            # The file hasn't changed since: nothing new to keep, but a version kept
            # before a removal says so.
            if reason in PROTECTED and last.reason not in PROTECTED:
                last = Version(last.file, last.time, last.words, reason)
                self._write_index(document_id, [last, *self.list(document_id)[1:]])
            return last
        target = self._new_file(document_id, now)
        try:
            os.link(path, target)
        except OSError:
            shutil.copy2(path, target)
        return self._add(document_id, target, words, reason, now)

    def keep_document(
        self, document: Document, reason: Reason, now: datetime | None = None
    ) -> Version:
        """Keep a document that may not be saved (before a restore) as a version."""
        target = self._new_file(document.id, now)
        sciribe_file.write(document, target)
        return self._add(document.id, target, sciribe_file.word_count(document), reason, now)

    def read(self, version: Version) -> Document:
        """The version's document. Raises FileFormatError."""
        return sciribe_file.read(version.file).document

    def _new_file(self, document_id: str, now: datetime | None) -> Path:
        folder = self._dir(document_id)
        folder.mkdir(parents=True, exist_ok=True)
        stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
        target = folder / f"{stamp}.sciribe"
        n = 1
        while target.exists():
            n += 1
            target = folder / f"{stamp}-{n}.sciribe"
        return target

    def _add(
        self, document_id: str, file: Path, words: int, reason: Reason, now: datetime | None
    ) -> Version:
        version = Version(file, (now or datetime.now()).replace(microsecond=0), words, reason)
        kept = thinned([version, *self.list(document_id)], version.time)
        self._write_index(document_id, kept)
        return version

    def _write_index(self, document_id: str, kept: list[Version]) -> None:
        folder = self._dir(document_id)
        names = {v.file.name for v in kept}
        for file in folder.glob("*.sciribe"):
            if file.name not in names:
                file.unlink(missing_ok=True)
        rows = [
            {
                "file": v.file.name,
                "time": v.time.isoformat(timespec="seconds"),
                "words": v.words,
                "reason": v.reason,
            }
            for v in kept
        ]
        temp = folder / "index.tmp"
        temp.write_text(json.dumps(rows, indent=2), "utf-8")
        os.replace(temp, folder / "index.json")


def thinned(versions: list[Version], now: datetime, cap: int = CAP) -> list[Version]:
    """Which versions to keep, newest first: all of today's; for a month the newest of
    each day and every one from before a removal or a restore; then the newest of each
    week. The oldest are dropped while over `cap` bytes (the newest is always kept)."""
    versions = sorted(versions, key=lambda v: v.time, reverse=True)
    kept: list[Version] = []
    seen: set[tuple] = set()
    for v in versions:
        if v.time.date() == now.date() or (v.reason in PROTECTED and now - v.time <= DAILY_FOR):
            kept.append(v)
            continue
        if now - v.time <= DAILY_FOR:
            key: tuple = ("day", v.time.date())
        else:
            year, week, _ = v.time.isocalendar()
            key = ("week", year, week)
        if key not in seen:
            seen.add(key)
            kept.append(v)
    sizes = [_size(v.file) for v in kept]
    while len(kept) > 1 and sum(sizes) > cap:
        kept.pop()
        sizes.pop()
    return kept


def _same_file(a: Path, b: Path) -> bool:
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


def _size(file: Path) -> int:
    try:
        return file.stat().st_size
    except OSError:
        return 0
