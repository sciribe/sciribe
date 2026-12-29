"""Gantt charts (PLAN.md §12): a task per row, from its start to its end, drawn as a
bar; a task that starts and ends together (or has one time) is a milestone. Optional
columns: a group (a work package), told apart by colour and a legend or as a bold row
with its tasks beneath, and how much is done.

Times are read from the data, one kind per chart: dates (2026-03-01, 1.3.2026,
3/1/2026), months (2026-03), relative times (M6, W12, Q3, D10) or plain numbers in a
unit chosen in the dialog. Whether 3/1/2026 is March or January is read from the
column (a day above 12 decides); else the paper's language decides (US English month
first) and the cells are marked to check. An end is inclusive: to the end of its day,
month or unit."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any, Literal

if TYPE_CHECKING:
    from sciribe.core.document.charts import Chart, ChartStyle

Unit = Literal["days", "weeks", "months", "quarters"]
UNITS: tuple[Unit, ...] = ("days", "weeks", "months", "quarters")
GroupStyle = Literal["legend", "rows"]
GROUP_STYLES: tuple[GroupStyle, ...] = ("legend", "rows")
_PREFIX: dict[str, Unit] = {"d": "days", "w": "weeks", "m": "months", "q": "quarters"}
_LETTER = {unit: letter.upper() for letter, unit in _PREFIX.items()}

_ISO = re.compile(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ][\d:.]+)?")
_MONTH = re.compile(r"(\d{4})[-/](\d{1,2})")
_DMY = re.compile(r"(\d{1,2})[./-](\d{1,2})[./-](\d{2}|\d{4})")
_RELATIVE = re.compile(r"([dwmq])\s*(\d+(?:\.\d+)?)", re.IGNORECASE)
_PLAIN = re.compile(r"\d+(?:\.\d+)?")

# Month names as the axis shows them, by the paper's language (others: English).
MONTHS = {
    "en": "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec",
    "de": "Jan Feb Mär Apr Mai Jun Jul Aug Sep Okt Nov Dez",
    "fr": "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.",
    "nb": "jan feb mar apr mai jun jul aug sep okt nov des",
    "nn": "jan feb mar apr mai jun jul aug sep okt nov des",
    "ja": "1 2 3 4 5 6 7 8 9 10 11 12",  # the axis font has no 月
}


def month_names(language: str) -> list[str]:
    return MONTHS.get(language.split("-")[0].lower(), MONTHS["en"]).split()


# What a time cell is.
Kind = Literal["date", "month", "dmy", "relative", "plain", "text", "empty"]


def _kind(text: str) -> tuple[Kind, str]:
    """A cell's kind, and its unit for relative times."""
    t = text.strip()
    if not t:
        return "empty", ""
    if _ISO.fullmatch(t):
        return "date", ""
    if _MONTH.fullmatch(t):
        return "month", ""
    if _DMY.fullmatch(t):
        return "dmy", ""
    if m := _RELATIVE.fullmatch(t):
        return "relative", _PREFIX[m.group(1).lower()]
    if _PLAIN.fullmatch(t):
        return "plain", ""
    return "text", ""


@dataclass(frozen=True)
class Reading:
    """How a chart's times are read: absolute dates or relative units, whether a
    d/m or m/d date is told by the data, and the order used."""

    scale: Literal["dates", "units", "none"]
    unit: Unit = "months"
    ambiguous: bool = False  # d/m or m/d not told by the data
    day_first: bool = True
    plain: bool = False  # plain numbers: the unit is chosen in the dialog

    def to_json(self) -> dict[str, Any]:
        return {
            "scale": self.scale,
            "unit": self.unit,
            "ambiguous": self.ambiguous,
            "day_first": self.day_first,
            "plain": self.plain,
        }


def _time_cells(chart: Chart) -> list[str]:
    return [row[c] for row in chart.rows for c in (chart.start, chart.end) if 0 <= c < len(row)]


def reading(chart: Chart, language: str) -> Reading:
    """How the chart's times are read (the kind most cells have)."""
    kinds = [_kind(t) for t in _time_cells(chart)]
    counts = Counter(k for k, _ in kinds if k not in ("empty", "text"))
    if not counts:
        return Reading("none")
    absolute = counts["date"] + counts["month"] + counts["dmy"]
    relative = counts["relative"] + counts["plain"]
    if absolute >= relative:
        day_first, ambiguous = _order(chart, language)
        return Reading("dates", ambiguous=ambiguous, day_first=day_first)
    units = Counter(u for k, u in kinds if k == "relative")
    if units:
        return Reading("units", unit=units.most_common(1)[0][0])
    return Reading("units", unit=chart.unit, plain=True)


def _order(chart: Chart, language: str) -> tuple[bool, bool]:
    """(day first, ambiguous) for d/m/y cells: a part above 12 decides; else the
    choice made in the dialog, else the paper's language."""
    firsts, seconds = [], []
    for text in _time_cells(chart):
        if m := _DMY.fullmatch(text.strip()):
            firsts.append(int(m.group(1)))
            seconds.append(int(m.group(2)))
    if not firsts:
        return True, False
    if any(a > 12 for a in firsts):
        return True, False
    if any(b > 12 for b in seconds):
        return False, False
    if all(a == b for a, b in zip(firsts, seconds, strict=True)):
        return True, False  # 1.1., 2.2.: the same either way
    if chart.day_first is not None:
        return chart.day_first, True
    return language != "en-US", True


def _date(text: str, how: Reading) -> tuple[date, date] | None:
    """A date cell as (first day, the day after its last): a day or a month."""
    t = text.strip()
    try:
        if m := _ISO.fullmatch(t):
            day = date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            return day, day + timedelta(days=1)
        if m := _MONTH.fullmatch(t):
            first = date(int(m.group(1)), int(m.group(2)), 1)
            return first, _next_month(first)
        if m := _DMY.fullmatch(t):
            a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            y = y + 2000 if y < 100 else y
            day = date(y, b, a) if how.day_first else date(y, a, b)
            return day, day + timedelta(days=1)
    except ValueError:
        return None
    return None


def _next_month(day: date) -> date:
    return date(day.year + day.month // 12, day.month % 12 + 1, 1)


def _units(text: str, how: Reading) -> tuple[float, float] | None:
    """A relative cell (M6, or 6 in months) as (its start, its end) on the axis: unit
    6 is from 5 to 6."""
    t = text.strip()
    if how.plain:
        if not _PLAIN.fullmatch(t):
            return None
        n = float(t)
    else:
        m = _RELATIVE.fullmatch(t)
        if not m or _PREFIX[m.group(1).lower()] != how.unit:
            return None
        n = float(m.group(2))
    return n - 1, n


def _span(text: str, how: Reading) -> tuple[float, float] | None:
    """A time cell on the axis, (start, end): days since 1970 or units."""
    if how.scale == "dates":
        got = _date(text, how)
        if got is None:
            return None
        epoch = date(1970, 1, 1)
        return float((got[0] - epoch).days), float((got[1] - epoch).days)
    if how.scale == "units":
        return _units(text, how)
    return None


@dataclass
class Task:
    row: int
    name: str
    start: float
    end: float
    group: str
    done: float | None  # 0..1

    @property
    def milestone(self) -> bool:
        return self.start == self.end


def _done(chart: Chart) -> list[float | None]:
    """The done column as shares: percentages, or shares when no value is above 1."""
    from sciribe.core.document.charts import read_number

    if not 0 <= chart.done < len(chart.columns):
        return [None] * len(chart.rows)
    values = [read_number(r[chart.done])[0] for r in chart.rows]
    shares = all(v is None or v <= 1 for v in values)
    return [None if v is None else max(0.0, min(1.0, v if shares else v / 100)) for v in values]


def tasks(chart: Chart, language: str) -> tuple[list[Task], list[dict[str, Any]]]:
    """The tasks drawn, and the cells marked: {row, col, note}."""
    how = reading(chart, language)
    done = _done(chart)
    out: list[Task] = []
    notes: list[dict[str, Any]] = []
    for r, row in enumerate(chart.rows):
        if not any(c.strip() for c in row):
            continue
        spans = {}
        for c in (chart.start, chart.end):
            if not 0 <= c < len(row):
                continue
            text = row[c]
            span = _span(text, how) if text.strip() else None
            if text.strip() and span is None:
                notes.append({"row": r, "col": c, "note": "text"})
            elif not text.strip():
                notes.append({"row": r, "col": c, "note": "empty"})
            elif how.ambiguous and chart.day_first is None and _kind(text)[0] == "dmy":
                notes.append({"row": r, "col": c, "note": "read"})
            spans[c] = span
        first, last = spans.get(chart.start), spans.get(chart.end)
        if first is None and last is None:
            continue
        if first is None or last is None:
            # One time: a milestone there.
            # One time: a milestone at its end (M12: by the end of month 12).
            start = end = (first or last)[1]  # type: ignore[index]
        elif _same(row[chart.start], row[chart.end]):
            start = end = first[1]  # starts and ends together: a milestone
        else:
            start, end = first[0], last[1]
            if end <= start:
                notes.append({"row": r, "col": chart.end, "note": "order"})
                continue
        name = row[chart.x].strip() if 0 <= chart.x < len(row) else ""
        group = row[chart.group].strip() if 0 <= chart.group < len(row) else ""
        out.append(Task(r, name, start, end, group, done[r]))
    return out, notes


def _same(a: str, b: str) -> bool:
    return a.strip().lower() == b.strip().lower()


# Drawing.


def _ticks_dates(lo: float, hi: float, width_pt: float, language: str):
    """Ticks and labels on a date axis: weeks, months, quarters, half years or years,
    as many as fit."""
    epoch = date(1970, 1, 1)
    first = epoch + timedelta(days=math.floor(lo))
    last = epoch + timedelta(days=math.ceil(hi))
    room = max(3, int(width_pt / 30))
    months = month_names(language)
    days = (last - first).days
    if days <= 7 * room and days <= 75:
        start = first - timedelta(days=first.weekday())
        step = max(1, math.ceil(days / 7 / room)) * 7
        ticks, labels = [], []
        day = start
        while day <= last:
            ticks.append(float((day - epoch).days))
            labels.append(f"{day.day} {months[day.month - 1]}")
            day += timedelta(days=step)
        return ticks, labels
    span = (last.year - first.year) * 12 + last.month - first.month + 1
    step = next((s for s in (1, 2, 3, 6, 12, 24, 60) if span / s <= room), 120)
    if step >= 12:
        year = first.year - first.year % (step // 12)
        ticks, labels = [], []
        while date(year, 1, 1) <= last:
            ticks.append(float((date(year, 1, 1) - epoch).days))
            labels.append(str(year))
            year += step // 12
        return ticks, labels
    month = date(first.year, first.month - (first.month - 1) % step, 1)
    ticks, labels = [], []
    shown_year = None
    while month <= last:
        ticks.append(float((month - epoch).days))
        name = months[month.month - 1]
        labels.append(f"{name}\n{month.year}" if month.year != shown_year else name)
        shown_year = month.year
        for _ in range(step):
            month = _next_month(month)
    return ticks, labels


def _ticks_units(lo: float, hi: float, unit: Unit, width_pt: float):
    """(lines, names) on a relative axis: each unit's name in its middle (M1, M2, …)
    with lines between; when they don't all fit, every few units' ends named (M6,
    M12, …) at their lines. Names are (positions, labels)."""
    first, last = math.floor(lo), math.ceil(hi)
    room = max(3, int(width_pt / 22))
    step = next((s for s in (1, 2, 3, 4, 6, 12, 24, 52) if (last - first) / s <= room), 100)
    letter = _LETTER[unit]
    if step == 1:
        lines = [float(n) for n in range(first, last + 1)]
        names = [n + 0.5 for n in range(first, last)]
        return lines, ([], []), (names, [f"{letter}{n + 1}" for n in range(first, last)])
    ends = [float(n) for n in range(first - first % step, last + 1, step)]
    labels = [f"{letter}{int(n)}" if n > 0 else "" for n in ends]
    return ends, (ends, labels), ([], [])


def _short(name: str, most: int = 48) -> str:
    return name if len(name) <= most else name[: most - 1] + "…"


def draw_gantt(fig, chart: Chart, style: ChartStyle) -> None:
    """The Gantt chart drawn on `fig` (sized here: its height grows with the rows)."""
    from matplotlib.patches import Patch

    from sciribe.core.document.charts import GREYS, HATCHES, OKABE_ITO

    language = style.language or "en-US"
    how = reading(chart, language)
    found, _ = tasks(chart, language)
    groups = list(dict.fromkeys(t.group for t in found if t.group))
    as_rows = chart.group_style == "rows" and bool(groups)
    # The rows top to bottom: (label, task or None for a group's row, its group).
    lines: list[tuple[str, Task | None, str]] = []
    if as_rows:
        placed: set[str] = set()
        for t in found:
            if not t.group:
                lines.append((t.name, t, ""))
            elif t.group not in placed:
                placed.add(t.group)
                lines.append((t.group, None, t.group))
                lines += [(u.name, u, u.group) for u in found if u.group == t.group]
    else:
        lines = [(t.name, t, t.group) for t in found]

    row_in = style.size_pt * 2.1 / 72
    width = style.width_pt / 72
    legend_in = style.size_pt * 2.4 / 72 if groups and not as_rows and chart.legend else 0
    axis_in = style.size_pt * (4.2 if how.scale == "dates" else 3.0) / 72
    label_in = style.size_pt * 1.8 / 72 if chart.x_label else 0
    fig.set_size_inches(width, max(1.0, len(lines) * row_in + axis_in + label_in + legend_in + 0.1))
    ax = fig.add_subplot()
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.tick_params(axis="y", length=0)

    def colour(i: int) -> dict[str, Any]:
        if chart.palette == "grey":
            return {
                "color": GREYS[i % (len(GREYS) - 1)],  # not white: a bar must show
                "edgecolor": "#000000",
                "linewidth": 0.5,
                "hatch": HATCHES[i % len(HATCHES)],
            }
        if chart.palette == "colour":
            return {"color": OKABE_ITO[i % len(OKABE_ITO)]}
        return {"color": f"C{i % 10}"}

    height = 0.6
    for y, (_label, task, group) in enumerate(lines):
        i = groups.index(group) if group and not as_rows else 0
        if task is None:  # a group's row: a thin dark bar over its tasks
            members = [t for t in found if t.group == group]
            lo = min(t.start for t in members)
            hi = max(t.end for t in members)
            ax.barh(y, hi - lo, 0.28, left=lo, color="#333333")
            continue
        look = colour(i)
        if task.milestone:
            face = "#000000" if chart.palette == "grey" else look["color"]
            ax.scatter(
                [task.start],
                [y],
                marker="D",
                s=22,
                color=face,
                zorder=3,
                linewidths=0,
                clip_on=False,
            )
            continue
        length = task.end - task.start
        if task.done is None:
            ax.barh(y, length, height, left=task.start, **look)
            continue
        # The part done in full colour, the rest pale.
        pale = (
            {**look, "alpha": 0.35}
            if chart.palette != "grey"
            else {
                "color": "#ffffff",
                "edgecolor": "#000000",
                "linewidth": 0.5,
            }
        )
        ax.barh(y, length, height, left=task.start, **pale)
        if task.done > 0:
            ax.barh(y, length * task.done, height, left=task.start, **look)

    ax.set_yticks(range(len(lines)), [_short(label) for label, _, _ in lines])
    for tick, (_, task, _) in zip(ax.get_yticklabels(), lines, strict=True):
        if task is None:
            tick.set_fontweight("bold")
    ax.set_ylim(len(lines) - 0.5, -0.5)  # the first task on top
    if found:
        lo = min(t.start for t in found)
        hi = max(t.end for t in found)
        if hi == lo:
            lo, hi = lo - 1, hi + 1
        pad = (hi - lo) * 0.01
        ax.set_xlim(lo - pad, hi + pad)
        if how.scale == "dates":
            ticks, labels = _ticks_dates(lo, hi, style.width_pt, language)
        else:
            lines_at, (ticks, labels), (middles, names) = _ticks_units(
                lo, hi, how.unit, style.width_pt
            )
            ax.set_xticks(lines_at, [""] * len(lines_at))
            if middles:
                ax.set_xticks(middles, names, minor=True)
                ax.tick_params(axis="x", which="minor", length=0)
        if ticks:
            ax.set_xticks(ticks, labels)
        ax.set_xlim(lo - pad, hi + pad)
        ax.grid(axis="x", color="#dddddd", linewidth=0.5)
        ax.set_axisbelow(True)
    else:
        ax.set_xticks([])
    ax.set_xlabel(chart.x_label)
    if legend_in:
        handles = [Patch(label=g, **colour(i)) for i, g in enumerate(groups)]
        fig.legend(
            handles=handles,
            loc="outside upper center",
            ncol=min(len(groups), 4),
            frameon=False,
            handlelength=1.2,
        )
