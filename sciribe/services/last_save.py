"""The file as it was before the last save (PLAN.md §2.6): kept apart from the
document, so a save that went wrong can be undone."""

from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path

from sciribe.config.paths import state_dir


class LastSave:
    def __init__(self, folder: Path | None = None) -> None:
        self.folder = folder or state_dir() / "last-save"

    def file(self, document_id: str) -> Path:
        return self.folder / f"{document_id}.sciribe"

    def keep(self, document_id: str, path: Path) -> bool:
        """Keep `path` as it is now, before it is saved over. True if kept."""
        if not path.is_file():
            return False
        self.folder.mkdir(parents=True, exist_ok=True)
        kept = self.file(document_id)
        temp = kept.with_suffix(".tmp")
        temp.unlink(missing_ok=True)
        try:
            os.link(path, temp)  # saving replaces the file, so the link keeps the old one
        except OSError:
            shutil.copy2(path, temp)  # another disk
        os.replace(temp, kept)
        return True

    def put_back(self, document_id: str, path: Path) -> bool:
        """Put the kept file back at `path`. True if there was one."""
        kept = self.file(document_id)
        if not kept.is_file():
            return False
        fd, temp = tempfile.mkstemp(prefix=".sciribe-", suffix=".tmp", dir=path.parent)
        os.close(fd)
        try:
            shutil.copy2(kept, temp)
            os.replace(temp, path)
        except BaseException:
            Path(temp).unlink(missing_ok=True)
            raise
        return True
