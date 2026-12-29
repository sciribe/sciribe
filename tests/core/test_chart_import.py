"""Reading a chart's data from CSV and Excel files (PLAN.md §12, Phase 5 step 6a-2)."""

import datetime as dt
import io

import pytest
from openpyxl import Workbook

from sciribe.core.document.chart_import import ImportRefused, read_table


def test_comma_csv_is_read_without_asking():
    t = read_table(b"Year,Acc\n2020,0.81\n2021,0.85\n", "a.csv")
    assert t.question is None
    assert t.chosen == {"sep": ",", "decimal": ".", "header": True}
    assert t.columns == ["Year", "Acc"] and t.rows == [["2020", "0.81"], ["2021", "0.85"]]


def test_semicolon_csv_with_decimal_commas():
    t = read_table("Land;Wert\nA;1.234,5\nB;2,25\n".encode("cp1252"), "a.csv")
    assert t.question is None and t.chosen["sep"] == ";" and t.chosen["decimal"] == ","
    assert t.rows == [["A", "1234.5"], ["B", "2.25"]]


def test_unclear_separator_is_asked_and_a_choice_is_taken():
    data = b"x;y,z\n1;2,3\n4;5,6\n"
    t = read_table(data, "a.csv")
    assert t.question["key"] == "sep"
    assert {c["value"] for c in t.question["choices"]} == {",", ";"}
    assert all(c["preview"] for c in t.question["choices"])
    t = read_table(data, "a.csv", sep=";")
    assert t.question is None and t.columns == ["x", "y,z"]


def test_thousands_or_decimal_comma_is_asked():
    data = b"a;b\n1;1,500\n2;2,500\n"
    t = read_table(data, "a.csv")
    assert t.question["key"] == "decimal"
    assert read_table(data, "a.csv", decimal=".").rows[0] == ["1", "1500"]
    assert read_table(data, "a.csv", decimal=",").rows[0] == ["1", "1.500"]


def test_header_asked_when_all_text_and_not_when_all_numbers():
    t = read_table(b"a,b\nc,d\n", "a.csv")
    assert t.question["key"] == "header"
    assert read_table(b"a,b\nc,d\n", "a.csv", header=False).rows == [["a", "b"], ["c", "d"]]
    t = read_table(b"1\t2\n3\t4\n", "a.tsv")
    assert t.question is None and t.chosen["header"] is False and len(t.rows) == 2


def _book() -> bytes:
    book = Workbook()
    a = book.active
    a.title = "Summary"
    a.append(["Date", "n"])
    a.append([dt.datetime(2024, 3, 1), 1.0])
    raw = book.create_sheet("Raw")
    raw.append([1, 2.5])
    raw.append([2, "=A2*2"])
    book.create_sheet("Empty")
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def test_excel_sheets_asked_and_values_as_shown():
    t = read_table(_book(), "b.xlsx")
    assert t.question["key"] == "sheet" and t.options["sheet"] == ["Summary", "Raw"]
    assert t.columns == ["Date", "n"] and t.rows == [["2024-03-01", "1"]]
    t = read_table(_book(), "b.xlsx", sheet="Raw")
    assert t.question is None and t.chosen["header"] is False
    assert t.rows == [["1", "2.5"], ["2", ""]]  # a formula never calculated: empty


@pytest.mark.parametrize(
    ("data", "name", "message"),
    [
        (b"x", "old.xls", "old .xls"),
        (b"PK\x03\x04junk", "b.xlsx", "Excel workbook"),
        (b"Year,Acc\n", "a.csv", "no rows"),
    ],
)
def test_files_refused_with_a_reason(data, name, message):
    with pytest.raises(ImportRefused, match=message):
        read_table(data, name)
