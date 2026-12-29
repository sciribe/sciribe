"""A chart's data from a CSV or Excel file (PLAN.md §12, Phase 5 step 6a-2).

What can be told from the file is taken without asking: a CSV's separator when one
splits every row into the same columns, the decimal mark when only one fits, a header
row of names above numbers, the only sheet with data. What can't is asked, with the
choices to show: the separator (a preview of the first rows split each way), the
decimal mark, whether the first row names the columns, which sheet. Excel's values are
read as Excel shows them (formulas not recalculated), dates as dates."""

from __future__ import annotations

import csv
import datetime as dt
import io
import re
from dataclasses import dataclass, field
from typing import Any

from sciribe.core.document.charts import MAX_COLUMNS, MAX_ROWS, read_number
from sciribe.core.text import tx

MAX_BYTES = 20 << 20
SEPARATORS = {
    ",": tx("chart_import.comma"),
    ";": tx("chart_import.semicolon"),
    "\t": tx("chart_import.tab"),
    "|": tx("chart_import.vertical_bar"),
}
DECIMALS = {".": tx("chart_import.point_1_5"), ",": tx("chart_import.comma_1_5")}
PREVIEW_ROWS = 4

_POINT = re.compile(r"[-+]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?")  # 1,234.5 or 12.5
_COMMA = re.compile(r"[-+]?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?")  # 1.234,5 or 12,5
_COMMA_ONLY = re.compile(r"[-+]?\d+,\d+")  # 12,5: a decimal comma (or a thousands one)
_POINT_ONLY = re.compile(r"[-+]?\d+\.\d+")


class ImportRefused(ValueError):
    """The file can't be read, worded for the user."""


@dataclass
class Imported:
    """The table read, what was chosen, and a question when something isn't clear."""

    columns: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    chosen: dict[str, Any] = field(default_factory=dict)  # sep, decimal, header, sheet
    options: dict[str, Any] = field(default_factory=dict)  # what each choice can be
    question: dict[str, Any] | None = None  # {key, text, choices: [{value, label, preview}]}
    note: str = ""  # e.g. rows left out

    def to_json(self) -> dict[str, Any]:
        return {
            "columns": self.columns,
            "rows": self.rows,
            "chosen": self.chosen,
            "options": self.options,
            "question": self.question,
            "note": self.note,
        }


def _decode(data: bytes) -> str:
    """The file's text: UTF-16 with its mark, UTF-8, else Windows' Western encoding."""
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _split(text: str, sep: str) -> list[list[str]]:
    rows = list(csv.reader(io.StringIO(text), delimiter=sep))
    return [[c.strip() for c in r] for r in rows if any(c.strip() for c in r)]


def _fits(rows: list[list[str]]) -> bool:
    """Every row split into the same number of cells, more than one."""
    return bool(rows) and len(rows[0]) > 1 and all(len(r) == len(rows[0]) for r in rows)


def _numberish(cell: str) -> bool:
    return bool(_POINT.fullmatch(cell) or _COMMA.fullmatch(cell))


def _decimal(rows: list[list[str]], sep: str) -> str | None:
    """The decimal mark the cells use; None when both fit (asked)."""
    cells = [c for r in rows for c in r]
    commas = sum(1 for c in cells if _COMMA_ONLY.fullmatch(c))
    points = sum(1 for c in cells if _POINT_ONLY.fullmatch(c))
    if sep == ",":
        return "."  # a comma separates the cells: decimals use points
    if commas and not points:
        # 1,5 is a decimal; 1,500 alone could be a thousand: asked when all are so.
        if all(re.fullmatch(r"[-+]?\d{1,3},\d{3}", c) for c in cells if _COMMA_ONLY.fullmatch(c)):
            return None
        return ","
    if points and not commas:
        return "."
    return "." if not commas else None


def _normal(cell: str, decimal: str) -> str:
    """A number written with the file's marks, as Sciribe reads numbers (1234.5)."""
    if decimal == "," and _COMMA.fullmatch(cell):
        return cell.replace(".", "").replace(",", ".")
    if decimal == "." and _POINT.fullmatch(cell):
        return cell.replace(",", "")
    return cell


def _header(rows: list[list[str]]) -> bool | None:
    """Whether the first row names the columns: names above numbers, yes; numbers in
    it, no; all text, unclear (None)."""
    if not rows:
        return False
    first = [c for c in rows[0] if c]
    if any(read_number(c)[0] is not None for c in first):
        return False
    if any(read_number(c)[0] is not None for r in rows[1:] for c in r):
        return True
    return None


def _cell(value: Any) -> str:
    """An Excel value as Excel shows it, near enough: whole numbers without .0, dates as
    dates (and times when they have one)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time() else value.isoformat(" ")
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() and abs(value) < 1e15 else repr(value)
    return str(value).strip()


def _sheets(data: bytes) -> dict[str, list[list[str]]]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:  # pragma: no cover - a dependency
        raise ImportRefused(tx("chart_import.excel_files_can_t_be")) from exc
    try:
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:  # openpyxl raises many kinds for a damaged file
        raise ImportRefused(tx("chart_import.the_file_couldn_t_be")) from exc
    out: dict[str, list[list[str]]] = {}
    try:
        for sheet in book.worksheets:
            rows = []
            for row in sheet.iter_rows(values_only=True):
                cells = [_cell(v) for v in row[:MAX_COLUMNS]]
                rows.append(cells)
                if len(rows) > MAX_ROWS + 1:
                    break
            while rows and not any(rows[-1]):
                rows.pop()
            width = max(
                (max((i + 1 for i, c in enumerate(r) if c), default=0) for r in rows), default=0
            )
            out[sheet.title] = [r[:width] + [""] * (width - len(r[:width])) for r in rows if any(r)]
    finally:
        book.close()
    return out


def _preview(rows: list[list[str]]) -> list[list[str]]:
    return [r[:6] for r in rows[:PREVIEW_ROWS]]


def read_table(
    data: bytes,
    name: str,
    *,
    sep: str | None = None,
    decimal: str | None = None,
    header: bool | None = None,
    sheet: str | None = None,
) -> Imported:
    """The file read; a choice given is used as it is, one not given is detected or
    asked (the first unclear one, in `question`, the table read with the likeliest)."""
    if len(data) > MAX_BYTES:
        raise ImportRefused(tx("chart_import.the_file_is_larger_than", max_bytes=MAX_BYTES >> 20))
    lower = name.lower()
    out = Imported()
    if lower.endswith(".xls"):
        raise ImportRefused(tx("chart_import.old_xls_files_can_t"))
    if lower.endswith((".xlsx", ".xlsm")) or data[:2] == b"PK":
        sheets = {k: v for k, v in _sheets(data).items() if v}
        if not sheets:
            raise ImportRefused(tx("chart_import.the_workbook_has_no_data"))
        names = list(sheets)
        out.options["sheet"] = names
        if sheet not in sheets:
            if len(names) > 1:
                out.question = {
                    "key": "sheet",
                    "text": tx("chart_import.the_workbook_has_several_sheets"),
                    "choices": [
                        {"value": n, "label": n, "preview": _preview(sheets[n])} for n in names
                    ],
                }
            sheet = names[0]
        out.chosen["sheet"] = sheet
        rows = sheets[sheet]
        decimal = "."
    else:
        text = _decode(data)
        split = {s: _split(text, s) for s in SEPARATORS}
        fitting = [s for s, rows in split.items() if _fits(rows)]
        out.options["sep"] = list(SEPARATORS)
        if sep not in SEPARATORS:
            if len(fitting) == 1:
                sep = fitting[0]
            else:
                candidates = (
                    fitting
                    or sorted(SEPARATORS, key=lambda s: -sum(len(r) > 1 for r in split[s]))[:2]
                )
                out.question = {
                    "key": "sep",
                    "text": (
                        tx("chart_import.two_separators_fit_this_file")
                        if len(fitting) > 1
                        else tx("chart_import.the_rows_don_t_split")
                    ),
                    "choices": [
                        {"value": s, "label": SEPARATORS[s], "preview": _preview(split[s])}
                        for s in candidates
                    ],
                }
                # A semicolon file with decimal commas, as European Excel writes.
                sep = ";" if ";" in candidates else candidates[0]
        out.chosen["sep"] = sep
        rows = split[sep]
        if decimal not in DECIMALS:
            decimal = _decimal(rows, sep)
            if decimal is None:
                sample = next((c for r in rows for c in r if _COMMA_ONLY.fullmatch(c)), "1,500")
                if out.question is None:
                    out.question = {
                        "key": "decimal",
                        "text": tx("chart_import.is_the_comma_in_numbers", sample=sample),
                        "choices": [
                            {
                                "value": ",",
                                "label": f"Yes: {sample} is {float(sample.replace(',', '.')):g}",
                            },
                            {
                                "value": ".",
                                "label": tx(
                                    "chart_import.no_is",
                                    sample=sample,
                                    replace=sample.replace(",", ""),
                                ),
                            },
                        ],
                    }
                decimal = ","
        out.options["decimal"] = list(DECIMALS)
    out.chosen["decimal"] = decimal
    rows = [[_normal(c, decimal) for c in r][:MAX_COLUMNS] for r in rows]
    if header is None:
        header = _header(rows)
        if header is None:
            if out.question is None:
                out.question = {
                    "key": "header",
                    "text": tx("chart_import.does_the_first_row_name"),
                    "choices": [
                        {
                            "value": True,
                            "label": tx("chart_import.yes_names"),
                            "preview": _preview(rows[:1]),
                        },
                        {"value": False, "label": tx("chart_import.no_it_is_data")},
                    ],
                }
            header = True
    out.chosen["header"] = header
    width = max((len(r) for r in rows), default=0)
    rows = [r + [""] * (width - len(r)) for r in rows]
    out.columns = rows[0] if header and rows else [""] * width
    body = rows[1:] if header else rows
    if len(body) > MAX_ROWS:
        out.note = tx("chart_import.the_first_of_rows_were", max_rows=MAX_ROWS, body=len(body))
        body = body[:MAX_ROWS]
    out.rows = body
    if not body:
        raise ImportRefused(tx("chart_import.the_file_has_no_rows"))
    return out
