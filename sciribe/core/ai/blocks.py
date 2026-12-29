"""The blocks in an AI action's selection, described for the model (PLAN.md §12, Phase 5
step 6a-1b): a chart as its data and settings, a table as its cells, an equation or an
algorithm as its LaTeX, a theorem as its text, an image by its caption and, for models
that can see images, the picture itself. The Word view says which blocks are selected
(ai_blocks.js); in the LaTeX view they are in the selected text, so only figures' files
are looked up there."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from sciribe.core.ai.providers.base import Picture
from sciribe.core.document.charts import Chart
from sciribe.core.document.model import Asset

MAX_CHARS = 8000  # all the descriptions together
MAX_ROWS = 60  # a chart's or a table's rows shown; the rest counted
MAX_PICTURES = 4
PICTURE_MIMES = ("image/png", "image/jpeg", "image/gif", "image/webp", "application/pdf")
KIND_NAMES = {
    "bar": "a bar chart",
    "line": "a line chart",
    "scatter": "a scatter plot",
    "gantt": "a Gantt chart",
}
_INCLUDE = re.compile(r"\\includegraphics(?:\[[^\]]*\])?\{assets/([A-Za-z0-9]+)/([^{}]+)\}")


@dataclass
class Described:
    """What the model is told about the selection's blocks, and the pictures to send
    to a model that can see them."""

    text: str = ""
    pictures: list[Picture] | None = None


def _rows(rows: list[list[str]]) -> str:
    lines = [" | ".join(cell.strip() for cell in row) for row in rows[:MAX_ROWS]]
    if len(rows) > MAX_ROWS:
        lines.append(f"… {len(rows) - MAX_ROWS} more rows")
    return "\n".join(lines)


def _chart(label: str, caption: str, chart: Chart) -> str:
    kind = KIND_NAMES.get(chart.kind, "a chart")
    head = f"{label or 'A figure'}: {kind} drawn by Sciribe from the data below."
    lines = [head]
    if caption:
        lines.append(f"Caption: {caption}")
    if chart.kind == "gantt":
        return "\n".join([*lines, *_gantt(chart)])
    x = chart.columns[chart.x] if chart.x < len(chart.columns) else ""
    series = [chart.columns[s] or f"Series {i + 1}" for i, s in enumerate(chart.series)]
    shown = chart.x_label or x or "unlabelled"
    column = x or f"column {chart.x + 1}"
    lines.append(f"X axis: {shown}" + (f" (column {column})" if shown != column else ""))
    lines.append(
        f"Y axis: {chart.y_label or 'unlabelled'}; drawn: {', '.join(series) or 'nothing'}"
    )
    options = []
    if chart.log_y:
        options.append("log scale on the y axis")
    if chart.log_axis_x():
        options.append("log scale on the x axis")
    if chart.kind == "bar" and chart.stacked and len(chart.series) > 1:
        options.append("bars stacked")
    if chart.palette == "grey":
        options.append("in greys for print")
    for s, e in chart.errors.items():
        name = chart.columns[s] or f"column {s + 1}"
        options.append(f"error bars on {name} (± column {chart.columns[e] or e + 1})")
    if options:
        lines.append("Drawn with: " + ", ".join(options))
    lines.append("Data (first row: column names; empty cells are gaps in the chart):")
    lines.append(_rows([chart.columns, *chart.rows]))
    return "\n".join(lines)


def _gantt(chart: Chart) -> list[str]:
    """A Gantt chart's columns and data: tasks as bars from start to end."""

    def name(c: int) -> str:
        return (chart.columns[c] or f"column {c + 1}") if 0 <= c < len(chart.columns) else ""

    parts = [f"task: {name(chart.x)}", f"start: {name(chart.start)}", f"end: {name(chart.end)}"]
    if chart.group >= 0:
        parts.append(f"work package: {name(chart.group)}")
    if chart.done >= 0:
        parts.append(f"share done: {name(chart.done)}")
    lines = ["Columns: " + "; ".join(p for p in parts if not p.endswith(": "))]
    lines.append("Each task is a bar from its start to its end (inclusive); a task that starts")
    lines.append("and ends together, or has one time, is a milestone.")
    if chart.x_label:
        lines.append(f"Time axis: {chart.x_label}")
    lines.append("Data (first row: column names):")
    lines.append(_rows([chart.columns, *chart.rows]))
    return lines


def _figure(
    block: dict[str, Any], assets: dict[str, Asset], pictures: list[Picture], seen: set[str]
) -> str:
    label, caption = str(block.get("label") or ""), str(block.get("caption") or "")
    ref = str(block.get("asset") or "")
    asset = assets.get(ref.split("/")[0]) if ref else None
    if asset and asset.chart:
        return _chart(label, caption, Chart.from_json(asset.chart))
    lines = [f"{label or 'A figure'}: an image ({asset.name if asset else 'its file is missing'})."]
    if caption:
        lines.append(f"Caption: {caption}")
    if asset and asset.mime in seen and len(pictures) < MAX_PICTURES:
        pictures.append(Picture(asset.mime, asset.data, label or asset.name))
        lines.append("The picture is attached.")
    elif asset:
        lines.append(
            "The picture is not sent to you (this model can't be sent it): only the caption "
            "is known. If the request needs the picture, say so."
        )
    return "\n".join(lines)


def describe(
    blocks: list[dict[str, Any]],
    assets: dict[str, Asset],
    latex: str = "",
    seen: set[str] | frozenset[str] = frozenset(),
) -> Described:
    """The blocks the Word view sent, or, with `latex` (the LaTeX view's selection),
    the figures whose files it includes. `seen`: the kinds of picture the model can be
    sent (none: images by their caption only)."""
    seen = set(seen)
    pictures: list[Picture] = []
    parts: list[str] = []
    if latex:
        for match in _INCLUDE.finditer(latex):
            ref = f"{match.group(1)}/{match.group(2)}"
            part = _figure(
                {"asset": ref, "label": f"The figure showing assets/{ref}"}, assets, pictures, seen
            )
            parts.append(part)
    for block in blocks if isinstance(blocks, list) else []:
        if not isinstance(block, dict):
            continue
        kind, label = block.get("kind"), str(block.get("label") or "")
        if kind == "figure":
            parts.append(_figure(block, assets, pictures, seen))
        elif kind == "table":
            rows = [[str(c) for c in r] for r in block.get("rows") or [] if isinstance(r, list)]
            caption = str(block.get("caption") or "")
            head = f"{label or 'A table'}: a table" + (f", caption: {caption}" if caption else "")
            parts.append(f"{head}\nCells (rows; | between cells):\n{_rows(rows)}")
        elif kind == "equation":
            parts.append(
                f"Equation {label}:\n{block.get('source', '')}".replace(
                    "Equation :", "An equation:"
                )
            )
        elif kind == "algorithm":
            parts.append(
                f"{label or 'An algorithm'} (pseudocode, LaTeX):\n{block.get('source', '')}"
            )
        elif kind == "statement":
            name = str(block.get("name") or "")
            head = (label or str(block.get("env") or "A statement")) + (
                f" ({name})" if name else ""
            )
            parts.append(f"{head}:\n{block.get('text', '')}")
        elif kind == "latex":
            parts.append(f"A block of LaTeX:\n{block.get('source', '')}")
        elif kind == "footnote":  # step 7a-2: its marker in the passage, ⟦fn2⟧
            marker = f" (⟦fn{block.get('number')}⟧ in the passage)" if block.get("number") else ""
            parts.append(f"{label or 'A footnote'}{marker}, its text:\n{block.get('text', '')}")
    text = "\n\n".join(p.strip() for p in parts if p.strip())
    if len(text) > MAX_CHARS:
        text = text[:MAX_CHARS].rsplit("\n", 1)[0] + "\n… (cut: the blocks are longer)"
    return Described(text, pictures)
