"""The token usage meter (PLAN.md §8.2): the tokens each AI request used, exactly as the
provider reported them, per month, provider, model and action. Kept in
state/usage.json on this computer only; 12 months are kept."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sciribe.config.paths import state_dir
from sciribe.core.ai.providers import Usage

KEEP_MONTHS = 12


@dataclass
class Count:
    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: Count) -> None:
        self.requests += other.requests
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens


def this_month(today: date | None = None) -> str:
    return (today or date.today()).strftime("%Y-%m")


class UsageLog:
    def __init__(self, file: Path | None = None) -> None:
        self.file = file or state_dir() / "usage.json"

    def _load(self) -> dict:
        try:
            data = json.loads(self.file.read_text("utf-8"))
            months = data.get("months") if isinstance(data, dict) else None
            return months if isinstance(months, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save(self, months: dict) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temp = self.file.with_suffix(".tmp")
        temp.write_text(json.dumps({"version": 1, "months": months}, indent=1), "utf-8")
        os.replace(temp, self.file)

    def record(
        self,
        provider: str,
        model: str,
        action: str,
        usage: Usage,
        *,
        requests: int = 1,
        today: date | None = None,
    ) -> None:
        """Add one answer's usage (or a few, for a model test)."""
        months = self._load()
        month = this_month(today)
        entry = (
            months.setdefault(month, {})
            .setdefault(provider, {})
            .setdefault(model, {})
            .setdefault(action, {"requests": 0, "input": 0, "output": 0})
        )
        entry["requests"] += requests
        entry["input"] += usage.input_tokens
        entry["output"] += usage.output_tokens
        for old in sorted(months)[:-KEEP_MONTHS]:
            del months[old]
        self._save(months)

    def months(self) -> list[str]:
        """The months with usage, oldest first."""
        return sorted(self._load())

    def month(self, month: str) -> dict[str, dict[str, dict[str, Count]]]:
        """{provider: {model: {action: Count}}} for one month ("2026-12")."""
        result: dict[str, dict[str, dict[str, Count]]] = {}
        for provider, models in self._load().get(month, {}).items():
            for model, actions in models.items():
                for action, n in actions.items():
                    result.setdefault(provider, {}).setdefault(model, {})[action] = Count(
                        int(n.get("requests", 0)), int(n.get("input", 0)), int(n.get("output", 0))
                    )
        return result
