"""Recently opened documents and the folder last saved to (PLAN.md §10.2:
state/recent.json)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from sciribe.config.paths import state_dir

MAX_RECENT = 10  # as many as File → Open recent shows


@dataclass(frozen=True)
class RecentFile:
    path: Path
    title: str


class RecentFiles:
    def __init__(self, file: Path | None = None) -> None:
        self.file = file or state_dir() / "recent.json"

    def _load(self) -> dict:
        try:
            data = json.loads(self.file.read_text("utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _store(self, data: dict) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps({"version": 1, **data}, indent=2), "utf-8")
        os.replace(temp, self.file)

    def list(self) -> list[RecentFile]:
        """Most recent first; files that were moved or deleted are left out."""
        out = []
        for entry in self._load().get("files", []):
            path = Path(entry.get("path", ""))
            if path.is_file():
                out.append(RecentFile(path, entry.get("title", "")))
        return out[:MAX_RECENT]

    def add(self, path: Path, title: str = "") -> None:
        data = self._load()
        files = [f for f in data.get("files", []) if Path(f.get("path", "")) != path]
        data["files"] = [{"path": str(path), "title": title}, *files][:MAX_RECENT]
        data["last_folder"] = str(path.parent)
        self._store(data)

    def clear(self) -> None:
        """File → Open recent → Clear recent: the list emptied (the folders kept)."""
        data = self._load()
        data["files"] = []
        self._store(data)

    @property
    def export_folder(self) -> Path | None:
        """The folder last exported to (Phase 10)."""
        folder = self._load().get("export_folder")
        return Path(folder) if folder and Path(folder).is_dir() else None

    def exported_to(self, folder: Path) -> None:
        data = self._load()
        data["export_folder"] = str(folder)
        self._store(data)

    @property
    def last_folder(self) -> Path | None:
        folder = self._load().get("last_folder")
        return Path(folder) if folder and Path(folder).is_dir() else None
