"""The interface's words (Phase 8d): every text the user reads, in one file per
language (sciribe/assets/text/en.yaml), so it can be reviewed in one place and
translated later. Python calls tx() with a dotted key; the window's JavaScript gets the same
texts (`texts()`) and its own tx().

A value is a text, with {name} placeholders filled from tx()'s keywords, or a count's
forms {one: …, other: …}, chosen by tx(…, n=…). Keys are grouped by area in the file and
written there as nested names; tx() takes them joined with dots."""

from __future__ import annotations

from datetime import date
from functools import cache
from pathlib import Path
from typing import Any

import yaml

LANGUAGE = "en"  # the interface's language (English only for now)
FOLDER = Path(__file__).parent.parent / "assets" / "text"


class MissingText(KeyError):
    """A key that isn't in the text file: a mistake in the code."""


def _flatten(data: dict, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in data.items():
        name = f"{prefix}{key}"
        if isinstance(value, dict) and not ({"one", "other"} >= set(value) and "other" in value):
            out.update(_flatten(value, f"{name}."))
        else:
            out[name] = value
    return out


@cache
def texts(language: str = LANGUAGE) -> dict[str, Any]:
    """Every text by its dotted key."""
    raw = (FOLDER / f"{language}.yaml").read_text("utf-8")
    return _flatten(yaml.safe_load(raw) or {})


def tx(key: str, /, **values: Any) -> str:
    """The text for `key`, its placeholders filled; a count's form chosen by `n`."""
    try:
        text = texts()[key]
    except KeyError:
        raise MissingText(key) from None
    if isinstance(text, dict):
        text = text["one"] if values.get("n") == 1 and "one" in text else text["other"]
    if values:
        return str(text).format_map(values)
    return str(text)


def month(number: int, short: bool = True) -> str:
    """The month's name (1–12) as the text file writes it."""
    return tx("dates.months_short" if short else "dates.months").split()[number - 1]


def date_text(day: date, year: bool = False, clock: str = "") -> str:
    """27 Dec, 27 Dec 2025 or 27 Dec 14:20, in the order the text file gives."""
    key = "dates.day_month_year" if year else "dates.day_month"
    text = tx(key, day=day.day, month=month(day.month), year=day.year)
    return tx("dates.with_clock", date=text, clock=clock) if clock else text


def month_year(day: date) -> str:
    """December 2026."""
    return tx("dates.month_year", month=month(day.month, short=False), year=day.year)


def document(name: str, language: str = LANGUAGE) -> str:
    """A longer text kept as its own file beside the language's texts (the terms, the
    privacy notice): sciribe/assets/text/<language>/<name>."""
    return (FOLDER / language / name).read_text("utf-8")
