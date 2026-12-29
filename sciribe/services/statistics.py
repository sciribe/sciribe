"""Anonymous usage statistics, opt-in (PLAN.md P5c; state/statistics.json).

Only when Settings → Privacy → statistics is on: a random install id (not linked to a
registration), the app version, the system, and how often each feature was used.
Never text, file names, prompts or AI answers. Sent at most once a day; the counts
are cleared once sent. Turned off: the counts and the id are deleted."""

from __future__ import annotations

import json
import os
import re
import sys
import uuid
from datetime import date
from pathlib import Path

import httpx

from sciribe import __version__
from sciribe.config.paths import state_dir
from sciribe.core.citations.lookup import USER_AGENT
from sciribe.services.registration import API

KEY = re.compile(r"[^a-z0-9]+")


def feature_key(*parts: str) -> str:
    """ "Format", "Heading 2" → "format.heading_2" (as the server accepts)."""
    words = (KEY.sub("_", p.lower()).strip("_") for p in parts if p)
    return ".".join(w for w in words if w)[:60]


def system_name() -> str:
    if sys.platform == "darwin":
        return "macOS"
    if sys.platform.startswith("win"):
        return "Windows"
    return "Linux"


class Statistics:
    def __init__(self, file: Path | None = None, api: str = API) -> None:
        self.file = file or state_dir() / "statistics.json"
        self.api = api
        self.on = False  # follows the setting (MainWindow)
        self._data: dict | None = None

    def _load(self) -> dict:
        if self._data is None:
            try:
                data = json.loads(self.file.read_text("utf-8"))
                self._data = data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                self._data = {}
        return self._data

    def _save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps({**self._load(), "version": 1}, indent=1), "utf-8")
        os.replace(temp, self.file)

    def count(self, key: str) -> None:
        if not self.on or not key:
            return
        counts = self._load().setdefault("counts", {})
        counts[key] = int(counts.get(key, 0)) + 1
        self._save()

    def report(self) -> dict:
        """Exactly what would be sent (Show what is sent)."""
        data = self._load()
        if "install_id" not in data:
            data["install_id"] = uuid.uuid4().hex
            self._save()
        return {
            "install_id": data["install_id"],
            "version": __version__,
            "os": system_name(),
            "counts": dict(sorted(data.get("counts", {}).items())),
        }

    def forget(self) -> None:
        """Turned off: nothing kept."""
        self._data = {}
        try:
            self.file.unlink()
        except FileNotFoundError:
            pass

    async def send_due(self, today: date | None = None) -> bool:
        """Send if on, something was counted, and not sent today. Quietly does nothing
        when sciribe.org can't be reached (tried again later)."""
        today = today or date.today()
        data = self._load()
        if not self.on or not data.get("counts") or data.get("sent") == today.isoformat():
            return False
        report = self.report()
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                reply = await client.post(
                    f"{self.api}/stats", json=report, headers={"User-Agent": USER_AGENT}
                )
        except httpx.HTTPError:
            return False
        if reply.status_code != 200:
            return False
        data = self._load()
        for key, times in report["counts"].items():  # counted while sending stays
            left = int(data["counts"].get(key, 0)) - times
            if left > 0:
                data["counts"][key] = left
            else:
                data["counts"].pop(key, None)
        data["sent"] = today.isoformat()
        self._save()
        return True


STATS = Statistics()  # the one for this run; on follows the setting
