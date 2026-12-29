"""Charts (PLAN.md §12, Phase 5 step 6): a chart is its data and a few settings,
drawn by Sciribe with matplotlib in the template's font and at its column width. No
plot script is kept or run. The drawn PDF is the figure's image file; the file
remembers the chart (its asset.json), so the chart can be edited again.

Cells are kept as typed. Reading them as numbers marks what isn't clean rather than
fixing it silently: empty cells are gaps, text in a number column is left out until it
is edited, and clear cases (12% → 12, 1,5 → 1.5) are read but marked to check."""

from __future__ import annotations

import io
import math
import re
import threading
from dataclasses import dataclass, field
from typing import Any, Literal

from sciribe.core.document.gantt import GROUP_STYLES, UNITS, GroupStyle, Unit, draw_gantt, tasks

ChartKind = Literal["bar", "line", "scatter", "gantt"]
KINDS: tuple[ChartKind, ...] = ("bar", "line", "scatter", "gantt")
# How a cell was read: a number as typed, one read from another form (to check), an
# empty cell (a gap), text that is not a number (left out), or a number a log axis can't
# show (zero or below, left out; step 6c-1); a Gantt task that ends before it starts.
CellNote = Literal["", "read", "empty", "text", "log", "order"]
# The colours (step 6c-1): matplotlib's (charts made before 6c keep them), a palette
# colour-blind readers tell apart (Okabe–Ito), or greys for print, series told apart by
# hatching, dashes and marker shapes.
Palette = Literal["default", "colour", "grey"]
PALETTES: tuple[Palette, ...] = ("default", "colour", "grey")
OKABE_ITO = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000", "#F0E442"]
GREYS = ["#000000", "#8c8c8c", "#d0d0d0", "#4d4d4d", "#b0b0b0", "#ffffff"]
HATCHES = ["", "////", "....", "xxxx", "\\\\", "oo"]
DASHES = ["-", "--", ":", "-."]
MARKERS = ["o", "s", "^", "D", "v", "x"]
LINE_GREYS = ["#000000", "#666666", "#999999"]

# matplotlib's settings are global: one drawing at a time.
_DRAWING = threading.Lock()

MAX_ROWS = 5000
MAX_COLUMNS = 50

_NUMBER = re.compile(r"[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?")
_COMMA_DECIMAL = re.compile(r"[-+]?\d+,(\d{1,2}|\d{4,})")  # 1,5 (not 1,500: thousands?)
_MINUS = str.maketrans({"\u2212": "-", "\u2013": "-"})


def read_number(text: str) -> tuple[float | None, CellNote]:
    """A cell read as a number, and how."""
    t = text.strip().translate(_MINUS)
    if not t:
        return None, "empty"
    if _NUMBER.fullmatch(t):
        return float(t), ""
    if t.endswith("%") and _NUMBER.fullmatch(t[:-1].strip()):
        return float(t[:-1].strip()), "read"
    if _COMMA_DECIMAL.fullmatch(t):
        return float(t.replace(",", ".")), "read"
    return None, "text"


@dataclass
class Chart:
    """A chart's data and settings, as the chart dialog edits them."""

    kind: ChartKind = "bar"
    columns: list[str] = field(default_factory=list)  # the header row
    rows: list[list[str]] = field(default_factory=list)  # cells as typed
    x: int = 0  # the column on the x axis
    series: list[int] = field(default_factory=list)  # the columns drawn
    x_label: str = ""
    y_label: str = ""
    legend: bool = True
    log_x: bool = False  # step 6c-1: only when the x axis is numbers
    log_y: bool = False
    stacked: bool = False  # bars of several series: stacked, else grouped
    palette: Palette = "default"
    # Error bars (step 6c-2): a drawn series' column -> the column of its ± values (not
    # drawn as a series itself).
    errors: dict[int, int] = field(default_factory=dict)
    # A Gantt chart (gantt.py): the task's name is in column `x`; -1: no such column.
    start: int = -1
    end: int = -1
    group: int = -1
    done: int = -1
    group_style: GroupStyle = "legend"
    day_first: bool | None = None  # 3/1/2026: None, as the data or language tells
    unit: Unit = "months"  # plain numbers as times
    wide: bool = True  # across the page in a two-column paper

    @classmethod
    def from_json(cls, data: Any) -> Chart:
        """From the dialog or a saved paper; anything odd is dropped, not trusted."""
        if not isinstance(data, dict):
            return cls()
        kind = data.get("kind") if data.get("kind") in KINDS else "bar"
        columns = [str(c)[:200] for c in data.get("columns", [])][:MAX_COLUMNS]
        rows = [
            [str(c)[:200] for c in row][:MAX_COLUMNS]
            for row in data.get("rows", [])[:MAX_ROWS]
            if isinstance(row, list)
        ]
        width = max([len(columns), *(len(r) for r in rows)], default=0)
        columns += [""] * (width - len(columns))
        rows = [r + [""] * (width - len(r)) for r in rows]  # rows of different lengths
        # Rows left empty at the end are not data.
        while rows and not any(c.strip() for c in rows[-1]):
            rows.pop()
        x = data.get("x", 0)
        x = x if isinstance(x, int) and 0 <= x < max(width, 1) else 0
        series = [s for s in data.get("series", []) if isinstance(s, int) and 0 <= s < width]
        series = [s for i, s in enumerate(series) if s != x and s not in series[:i]]
        errors: dict[int, int] = {}
        raw = data.get("errors")
        for key, value in raw.items() if isinstance(raw, dict) else []:
            try:
                s, e = int(key), int(value)
            except (TypeError, ValueError):
                continue
            if s in series and 0 <= e < width and e != x and e not in errors.values():
                errors[s] = e
        series = [s for s in series if s not in errors.values()]
        errors = {s: e for s, e in errors.items() if s in series}

        def column(key: str) -> int:
            c = data.get(key, -1)
            return c if isinstance(c, int) and 0 <= c < width else -1

        day_first = data.get("day_first")
        return cls(
            kind=kind,
            columns=columns,
            rows=rows,
            x=x,
            series=series,
            x_label=str(data.get("x_label", ""))[:200],
            y_label=str(data.get("y_label", ""))[:200],
            legend=bool(data.get("legend", True)),
            log_x=bool(data.get("log_x", False)),
            log_y=bool(data.get("log_y", False)),
            stacked=bool(data.get("stacked", False)),
            palette=data.get("palette") if data.get("palette") in PALETTES else "default",
            errors=errors,
            start=column("start"),
            end=column("end"),
            group=column("group"),
            done=column("done"),
            group_style=g if (g := data.get("group_style")) in GROUP_STYLES else "legend",
            day_first=day_first if isinstance(day_first, bool) else None,
            unit=u if (u := data.get("unit")) in UNITS else "months",
            wide=bool(data.get("wide", True)),
        )

    def to_json(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "columns": self.columns,
            "rows": self.rows,
            "x": self.x,
            "series": self.series,
            "x_label": self.x_label,
            "y_label": self.y_label,
            "legend": self.legend,
            "log_x": self.log_x,
            "log_y": self.log_y,
            "stacked": self.stacked,
            "palette": self.palette,
            "errors": {str(s): e for s, e in self.errors.items()},
            "start": self.start,
            "end": self.end,
            "group": self.group,
            "done": self.done,
            "group_style": self.group_style,
            "day_first": self.day_first,
            "unit": self.unit,
            "wide": self.wide,
        }

    def log_axis_x(self) -> bool:
        return self.log_x and self.numeric_x()

    def numeric_x(self) -> bool:
        """Whether the x axis is numbers (else categories, in row order): a scatter's
        always is; a line's when every x cell reads as a number."""
        if self.kind == "scatter":
            return True
        if self.kind in ("bar", "gantt"):
            return False
        cells = [read_number(r[self.x]) for r in self.rows if r[self.x].strip()]
        return bool(cells) and all(v is not None for v, _ in cells)

    def notes(self, language: str = "en-US") -> list[dict[str, Any]]:
        """The cells drawn that aren't clean numbers (a Gantt chart's: times):
        {row, col, note}."""
        if self.kind == "gantt":
            return tasks(self, language)[1]
        columns = list(self.series) + ([self.x] if self.numeric_x() else [])
        out = []
        for r, row in enumerate(self.rows):
            for c in columns:
                value, note = read_number(row[c])
                log = self.log_axis_x() if c == self.x else self.log_y
                if value is not None and value <= 0 and log:
                    note = "log"  # a log axis can't show it: left out
                if note:
                    out.append({"row": r, "col": c, "note": note})
            # The ± values (step 6c-2): a negative one is drawn as its size, to check.
            for e in self.errors.values():
                value, note = read_number(row[e])
                if value is not None and value < 0:
                    note = "read"
                if note and note != "empty":
                    out.append({"row": r, "col": e, "note": note})
        return out

    def drawable(self, language: str = "en-US") -> bool:
        """Whether there is anything to draw: a series with at least one number (above
        zero on a log axis); a Gantt chart's task with a time."""
        if self.kind == "gantt":
            return bool(tasks(self, language)[0])
        return any(
            not math.isnan(_value(row[s], self.log_y)) for s in self.series for row in self.rows
        )


@dataclass(frozen=True)
class ChartStyle:
    """The template's facts a chart follows: its font, size and column width."""

    font: str = "Times"
    size_pt: float = 8.0
    width_pt: float = 252.0
    # The paper's language, for a Gantt chart's month names and dates (else unused,
    # and not kept: other charts don't change with it).
    language: str = ""

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "font": self.font,
            "size_pt": self.size_pt,
            "width_pt": self.width_pt,
        }
        if self.language:
            out["language"] = self.language
        return out

    @classmethod
    def from_json(cls, data: Any) -> ChartStyle | None:
        """As saved with a chart (step 6b-2); None when missing or odd."""
        if not isinstance(data, dict):
            return None
        try:
            return cls(
                str(data["font"]),
                float(data["size_pt"]),
                float(data["width_pt"]),
                str(data.get("language", "")),
            )
        except (KeyError, TypeError, ValueError):
            return None


def _font(style: ChartStyle) -> dict[str, Any]:
    serif = style.font.lower() in (
        "times",
        "times new roman",
        "computer modern",
        "palatino",
        "latin modern",
    )
    return {
        "font.family": "serif" if serif else "sans-serif",
        "font.serif": ["STIXGeneral", "DejaVu Serif"],
        "mathtext.fontset": "stix" if serif else "dejavusans",
        "font.size": style.size_pt,
        "axes.titlesize": style.size_pt,
        "axes.labelsize": style.size_pt,
        "xtick.labelsize": style.size_pt,
        "ytick.labelsize": style.size_pt,
        "legend.fontsize": style.size_pt,
        "axes.linewidth": 0.6,
        "lines.linewidth": 1.2,
        "lines.markersize": 3.5,
        "xtick.major.width": 0.6,
        "ytick.major.width": 0.6,
        "svg.fonttype": "path",
        "pdf.fonttype": 42,
    }


def _value(text: str, log: bool = False) -> float:
    """A cell as drawn: a gap (NaN) when it isn't a number, or can't go on a log axis."""
    value, _ = read_number(text)
    return math.nan if value is None or (log and value <= 0) else value


# Error bars (step 6c-2): thin, with small caps, drawn over the series.
_ERROR_BAR: dict[str, Any] = {
    "fmt": "none",
    "ecolor": "#000000",
    "elinewidth": 0.6,
    "capsize": 2,
    "capthick": 0.6,
}


def _errors(chart: Chart, s: int) -> list[float]:
    """A series' ± values: a negative one as its size, a gap where there is none."""
    out = []
    for row in chart.rows:
        value, _ = read_number(row[chart.errors[s]])
        out.append(math.nan if value is None else abs(value))
    return out


@dataclass(frozen=True)
class _Look:
    """How each series is drawn in a palette (step 6c-1)."""

    palette: Palette

    def _colour(self, i: int) -> dict[str, Any]:
        if self.palette == "colour":
            return {"color": OKABE_ITO[i % len(OKABE_ITO)]}
        return {}  # matplotlib's own cycle

    def bar(self, i: int) -> dict[str, Any]:
        if self.palette != "grey":
            return self._colour(i)
        return {
            "color": GREYS[i % len(GREYS)],
            "edgecolor": "#000000",
            "linewidth": 0.5,
            "hatch": HATCHES[i % len(HATCHES)],
        }

    def line(self, i: int) -> dict[str, Any]:
        if self.palette != "grey":
            return {"marker": "o", **self._colour(i)}
        return {
            "color": LINE_GREYS[i % len(LINE_GREYS)],
            "linestyle": DASHES[i % len(DASHES)],
            "marker": MARKERS[i % len(MARKERS)],
            "markerfacecolor": "white" if i % 2 else None,
        }

    def point(self, i: int) -> dict[str, Any]:
        if self.palette != "grey":
            return self._colour(i)
        return {
            "marker": MARKERS[i % len(MARKERS)],
            "facecolors": "#000000" if i % 2 == 0 else "white",
            "edgecolors": "#000000",
            "linewidths": 0.6,
        }


def _look(palette: Palette) -> _Look:
    return _Look(palette)


def draw(chart: Chart, style: ChartStyle, fmt: Literal["pdf", "svg"] = "pdf") -> bytes:
    """The chart drawn at the column's width; an empty frame when there is nothing yet."""
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import rc_context
    from matplotlib.figure import Figure

    width = style.width_pt / 72
    with _DRAWING, rc_context(_font(style)):
        fig = Figure(figsize=(width, width * 0.62), layout="constrained")
        if chart.kind == "gantt":
            draw_gantt(fig, chart, style)
            return _saved(fig, fmt)
        ax = fig.add_subplot()
        ax.spines[["top", "right"]].set_visible(False)
        names = [chart.columns[s] or f"Series {i + 1}" for i, s in enumerate(chart.series)]
        look = _look(chart.palette)
        if chart.log_y:
            ax.set_yscale("log", nonpositive="clip")  # bars from zero start at the axis
        if chart.kind == "bar":
            labels = [row[chart.x] for row in chart.rows]
            n = max(len(chart.series), 1)
            stacked = chart.stacked and n > 1
            step = 0.8 if stacked else 0.8 / n
            base = [0.0] * len(labels)
            for i, s in enumerate(chart.series):
                heights = [_value(r[s], chart.log_y) for r in chart.rows]
                if stacked:
                    offsets = list(range(len(labels)))
                    bottom = list(base)
                    base = [
                        b + (0 if math.isnan(h) else h) for b, h in zip(base, heights, strict=True)
                    ]
                else:
                    offsets = [p - 0.4 + step * (i + 0.5) for p in range(len(labels))]
                    bottom = None
                ax.bar(offsets, heights, step, bottom=bottom, label=names[i], **look.bar(i))
                if s in chart.errors:
                    tops = [
                        h if b is None else b + h
                        for b, h in zip(bottom or [None] * len(heights), heights, strict=True)
                    ]
                    ax.errorbar(offsets, tops, yerr=_errors(chart, s), **_ERROR_BAR)
            ax.set_xticks(range(len(labels)), labels)
            if chart.log_y:
                # Bars grow from the axis: it starts at the power of ten below the
                # smallest bar, so that one shows.
                lowest = [
                    v for s in chart.series for r in chart.rows if (v := _value(r[s], True)) == v
                ]
                if lowest:
                    ax.set_ylim(bottom=10 ** math.floor(math.log10(min(lowest)) - 1e-9))
        else:
            numeric = chart.numeric_x()
            log_x = chart.log_axis_x()
            if log_x:
                ax.set_xscale("log", nonpositive="mask")
            for i, s in enumerate(chart.series):
                xs = [_value(r[chart.x], log_x) if numeric else p for p, r in enumerate(chart.rows)]
                ys = [_value(r[s], chart.log_y) for r in chart.rows]
                if chart.kind == "line":
                    (line,) = ax.plot(xs, ys, label=names[i], **look.line(i))
                    colour = line.get_color()
                else:
                    dots = ax.scatter(xs, ys, label=names[i], s=10, **look.point(i))
                    colour = "#000000" if chart.palette == "grey" else dots.get_edgecolor()[0]
                if s in chart.errors:
                    bars = {**_ERROR_BAR, "ecolor": colour}
                    ax.errorbar(xs, ys, yerr=_errors(chart, s), **bars)
            if not numeric:
                ax.set_xticks(range(len(chart.rows)), [r[chart.x] for r in chart.rows])
        ax.set_xlabel(chart.x_label)
        ax.set_ylabel(chart.y_label)
        if chart.legend and len(chart.series) > 1:
            ax.legend(frameon=False)
        return _saved(fig, fmt)


def _saved(fig: Any, fmt: Literal["pdf", "svg"]) -> bytes:
    """The drawing as a file (inside the chart's rc_context: fonts are used here)."""
    out = io.BytesIO()
    # No dates in the file: the same chart drawn again is the same file.
    meta = (
        {"Creator": None, "Producer": None, "CreationDate": None}
        if fmt == "pdf"
        else {"Date": None}
    )
    fig.savefig(out, format=fmt, metadata=meta)
    return out.getvalue()
