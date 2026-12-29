"""Which one-time notes the user has seen (PLAN.md §2.3, signal 2; state/hints.json):
how often each was shown, and those the user stopped with "Don't show again"."""

from __future__ import annotations

import json
import os
from pathlib import Path

from sciribe.config.paths import state_dir


class Hints:
    def __init__(self, file: Path | None = None) -> None:
        self.file = file or state_dir() / "hints.json"

    def _load(self) -> dict:
        try:
            data = json.loads(self.file.read_text("utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, data: dict) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps({**data, "version": 1}, indent=1), "utf-8")
        os.replace(temp, self.file)

    def due(self, key: str, times: int) -> bool:
        """Whether the note is to be shown: fewer than `times` so far, and not stopped."""
        data = self._load()
        shown = data.get("shown", {}).get(key, 0)
        return key not in data.get("stopped", []) and isinstance(shown, int) and shown < times

    def shown(self, key: str) -> None:
        data = self._load()
        counts = data.setdefault("shown", {})
        counts[key] = int(counts.get(key, 0)) + 1
        self._save(data)

    def stop(self, key: str) -> None:
        """ "Don't show again"."""
        data = self._load()
        stopped = data.setdefault("stopped", [])
        if key not in stopped:
            stopped.append(key)
        self._save(data)
