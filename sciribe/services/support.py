"""When to show the Support Sciribe dialog at start (PLAN.md §2.5.3, P4;
state/support.json). Kept on this computer only, never sent; Settings → Privacy
shows it and can clear it.

A writing day is a day with at least 15 minutes of editing (open but idle doesn't
count). First after 10 writing days and two weeks after installing; after *Not now*
again after 20 more writing days, then 40, then every 60; never twice within 30
days. *I already support Sciribe* (or the support page opened from the dialog)
pauses it for a year."""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path

from sciribe.config.paths import state_dir

PAGE = "https://ko-fi.com/sciribe"
WRITING_MINUTES = 15  # editing in a day that makes it a writing day
PAUSE = 120  # seconds between edits still counted as writing
FIRST_DAYS = 10  # writing days before the first time
SETTLE = timedelta(days=14)  # after installing, before the first time
LATER_DAYS = (20, 40, 60)  # writing days after each *Not now*; 60 from then on
APART = timedelta(days=30)  # never twice within this
SUPPORTER_PAUSE = timedelta(days=365)


class SupportRecord:
    def __init__(self, file: Path | None = None) -> None:
        self.file = file or state_dir() / "support.json"
        self.asked_this_start = False  # at most once per start, whatever the windows
        self._last_edit: datetime | None = None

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

    def _data(self, today: date) -> dict:
        data = self._load()
        if "installed" not in data:
            data["installed"] = today.isoformat()
            self._save(data)
        return data

    # Counting -------------------------------------------------------------

    def edited(self, now: datetime | None = None) -> None:
        """The paper was edited: the time since the last edit counts as writing when
        it is short; a writing day once a day has 15 minutes of it."""
        now = now or datetime.now()
        last, self._last_edit = self._last_edit, now
        if last is None or last.date() != now.date():
            return
        gap = (now - last).total_seconds()
        if not 0 < gap <= PAUSE:
            return
        data = self._data(now.date())
        today = now.date().isoformat()
        if data.get("today") != today:
            data["today"], data["seconds"] = today, 0
        if data.get("last_day") == today:
            return  # already a writing day
        data["seconds"] = data.get("seconds", 0) + gap
        if data["seconds"] >= WRITING_MINUTES * 60:
            data["days"] = int(data.get("days", 0)) + 1
            data["last_day"] = today
        self._save(data)

    def writing_days(self) -> int:
        return int(self._load().get("days", 0))

    # Deciding -------------------------------------------------------------

    def due(self, today: date | None = None) -> bool:
        today = today or date.today()
        data = self._data(today)
        if self.asked_this_start:
            return False
        days = int(data.get("days", 0))
        shown = _day(data.get("shown"))
        paused = _day(data.get("paused_until"))
        if paused and today < paused:
            return False
        if shown is None:
            installed = _day(data.get("installed")) or today
            return days >= FIRST_DAYS and today - installed >= SETTLE
        if today - shown < APART:
            return False
        skips = int(data.get("skips", 0))
        needed = LATER_DAYS[min(max(skips - 1, 0), len(LATER_DAYS) - 1)]
        return days - int(data.get("days_when_shown", 0)) >= needed

    def shown(self, today: date | None = None) -> None:
        today = today or date.today()
        self.asked_this_start = True
        data = self._data(today)
        data["shown"] = today.isoformat()
        data["days_when_shown"] = int(data.get("days", 0))
        self._save(data)

    def not_now(self) -> None:
        data = self._load()
        data["skips"] = int(data.get("skips", 0)) + 1
        self._save(data)

    def supporter(self, today: date | None = None) -> None:
        """*I already support Sciribe*, or the support page was opened: a year's rest."""
        today = today or date.today()
        data = self._data(today)
        data["paused_until"] = (today + SUPPORTER_PAUSE).isoformat()
        self._save(data)

    def clear(self) -> None:
        """Settings → Privacy: everything counted is forgotten (counting starts again)."""
        self._last_edit = None
        try:
            self.file.unlink()
        except FileNotFoundError:
            pass


def _day(text: object) -> date | None:
    try:
        return date.fromisoformat(str(text)) if text else None
    except ValueError:
        return None
