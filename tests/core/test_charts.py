"""Charts (Phase 5 step 6a-1): cells read as numbers, the chart's data kept, drawn."""

from pathlib import Path

from sciribe.config.store import SettingsStore
from sciribe.core.document.charts import Chart, ChartStyle, draw, read_number
from sciribe.core.events import EventBus
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.services.document import DocumentService
from sciribe.services.settings import SettingsService

DATA = {
    "kind": "bar",
    "columns": ["Model", "Accuracy", "F1"],
    "rows": [["BERT", "0.91", "0.88"], ["RoBERTa", "n/a", "0.90"], ["Ours", "95%"]],
    "x": 0,
    "series": [1, 2],
    "y_label": "Score",
}


def test_cells_are_read_as_numbers_and_what_is_not_clean_is_marked() -> None:
    assert read_number("3") == (3.0, "")
    assert read_number(" -2.5e1 ") == (-25.0, "")
    assert read_number("\u22124") == (-4.0, "")
    assert read_number("12%") == (12.0, "read")
    assert read_number("1,5") == (1.5, "read")
    assert read_number("1,500") == (None, "text")  # thousands or decimals: not guessed
    assert read_number("n/a") == (None, "text")
    assert read_number("  ") == (None, "empty")


def test_a_chart_from_the_dialog_is_checked_not_trusted() -> None:
    chart = Chart.from_json(DATA)
    assert chart.rows[2] == ["Ours", "95%", ""]  # a short row gets blank cells
    assert chart.notes() == [
        {"row": 1, "col": 1, "note": "text"},
        {"row": 2, "col": 1, "note": "read"},
        {"row": 2, "col": 2, "note": "empty"},
    ]
    assert chart.drawable() and not chart.numeric_x()
    odd = Chart.from_json({"kind": "pie", "x": 9, "series": [0, 0, 5, "a"], "columns": ["a"]})
    assert (odd.kind, odd.x, odd.series) == ("bar", 0, [])
    assert Chart.from_json("nonsense") == Chart()
    trailing = Chart.from_json({"columns": ["x", "y"], "rows": [["1", "2"], ["", ""]]})
    assert trailing.rows == [["1", "2"]]
    line = Chart.from_json({**DATA, "kind": "line", "rows": [["1", "2"], ["2", "3"]]})
    assert line.numeric_x()
    assert Chart.from_json(chart.to_json()) == chart


def test_a_chart_is_drawn_the_same_each_time() -> None:
    chart = Chart.from_json(DATA)
    pdf = draw(chart, ChartStyle())
    assert pdf.startswith(b"%PDF") and draw(chart, ChartStyle()) == pdf
    assert b"<svg" in draw(chart, ChartStyle(), "svg")
    assert draw(Chart(), ChartStyle()).startswith(b"%PDF")  # nothing yet: an empty frame


def test_a_chart_is_kept_in_the_paper_with_its_data(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "config", environ={})
    service = DocumentService(settings=SettingsService(EventBus(), store))
    chart = Chart.from_json(DATA)
    asset = service.add_chart(chart)
    assert asset.name == "chart.pdf" and asset.mime == "application/pdf"
    assert service.add_chart(chart) is asset  # the same chart kept once
    path = tmp_path / "p.sciribe"
    write(service.document, path)
    back = read(path).document.assets[asset.id]
    assert back.chart == chart.to_json() and back.data == asset.data


def test_a_chart_no_figure_shows_is_left_out_when_saved(tmp_path: Path) -> None:
    """Step 6b-1: a chart's older versions are kept for Undo while the paper is open,
    not saved; the one a figure shows (or a figure typed in LaTeX) is."""
    from sciribe.core.document.model import Block

    store = SettingsStore(tmp_path / "config", environ={})
    service = DocumentService(settings=SettingsService(EventBus(), store))
    old = service.add_chart(Chart.from_json(DATA))
    new = service.add_chart(Chart.from_json({**DATA, "kind": "line"}))
    typed = service.add_chart(Chart.from_json({**DATA, "kind": "scatter"}))
    service.document.blocks.append(Block(type="image", asset=new.ref))
    service.document.blocks.append(Block(type="latex", source=f"\\includegraphics{{{typed.path}}}"))
    assert service.unused_charts() == {old.id}
    path = service.save(tmp_path / "p.sciribe")
    saved = read(path).document.assets
    assert new.id in saved and typed.id in saved and old.id not in saved
    assert old.id in service.document.assets  # still there for Undo


def test_charts_drawn_in_another_style_are_drawn_again(tmp_path: Path) -> None:
    """Step 6b-2: a chart remembers the style it was drawn in; one drawn in another
    (another template, other defaults) is drawn again and the figures point to it."""
    from sciribe.core.document.charts import ChartStyle
    from sciribe.core.document.model import Block

    store = SettingsStore(tmp_path / "config", environ={})
    service = DocumentService(settings=SettingsService(EventBus(), store))
    chart = Chart.from_json(DATA)
    current = service.add_chart(chart)
    assert current.chart_style == service.chart_style().to_json()
    other = ChartStyle(font="Helvetica", size_pt=7, width_pt=300)
    old = service.add_chart(Chart.from_json({**DATA, "kind": "line"}), style=other)
    legacy = service.add_chart(Chart.from_json({**DATA, "kind": "scatter"}))
    legacy.chart_style = None  # saved before styles were kept: drawn in the paper's
    for asset in (current, old, legacy):
        service.document.blocks.append(Block(type="image", asset=asset.ref, key="fig:a"))
    service.document.blocks.append(Block(type="latex", source=f"\\includegraphics{{{old.path}}}"))
    assert [a.id for a in service.stale_charts()] == [old.id]
    assert legacy.chart_style == service.chart_style().to_json()
    style = service.chart_style()
    refs = service.use_redrawn({old.id: draw(Chart.from_json(old.chart), style, "pdf")}, style)
    new = service.document.assets[refs[old.ref].split("/")[0]]
    assert new.chart == old.chart and new.chart_style == style.to_json()
    assert new.ref in [b.asset for b in service.document.blocks]
    assert old.ref not in [b.asset for b in service.document.blocks]
    assert new.path in service.document.blocks[-1].source
    assert service.stale_charts() == []
    path = service.save(tmp_path / "p.sciribe")
    back = read(path).document.assets
    assert back[new.id].chart_style == style.to_json() and old.id not in back


def test_more_options_are_kept_and_log_axes_mark_what_they_cannot_show() -> None:
    """Step 6c-1: log axes, stacked bars and the palette; zero and below are marked and
    left out on a log axis; a chart saved before keeps matplotlib's colours."""
    old = Chart.from_json(DATA)
    assert (old.log_x, old.log_y, old.stacked, old.palette) == (False, False, False, "default")
    data = {
        **DATA,
        "kind": "line",
        "columns": ["Size", "Time"],
        "rows": [["0", "5"], ["10", "-1"], ["100", "2"]],
        "x": 0,
        "series": [1],
        "log_x": True,
        "log_y": True,
        "stacked": True,
        "palette": "grey",
    }
    chart = Chart.from_json(data)
    assert Chart.from_json(chart.to_json()) == chart
    marked = {(n["row"], n["col"]): n["note"] for n in chart.notes()}
    assert marked == {(0, 0): "log", (1, 1): "log"}
    assert chart.drawable()
    for kind in ("bar", "line", "scatter"):
        for palette in ("colour", "grey"):
            again = Chart.from_json({**data, "kind": kind, "palette": palette})
            assert draw(again, ChartStyle(), "svg").startswith(b"<?xml")
    assert Chart.from_json({**data, "palette": "pink"}).palette == "default"


def test_error_bars_come_from_a_column_not_drawn_itself() -> None:
    """Step 6c-2: a drawn series' ± values from another column, which is then not a
    series; odd choices dropped; the cells checked as the series' are."""
    data = {
        **DATA,
        "columns": ["Model", "Acc", "SD"],
        "rows": [["A", "0.8", "0.05"], ["B", "0.9", "n/a"], ["C", "0.85", "-0.02"]],
        "x": 0,
        "series": [1, 2],
        "errors": {"1": 2, "0": 1, "9": 2, "x": "y"},
    }
    chart = Chart.from_json(data)
    assert chart.series == [1] and chart.errors == {1: 2}
    assert Chart.from_json(chart.to_json()) == chart
    marked = {(n["row"], n["col"]): n["note"] for n in chart.notes()}
    assert marked == {(1, 2): "text", (2, 2): "read"}
    for kind in ("bar", "line", "scatter"):
        for stacked in (False, True):
            again = Chart.from_json({**data, "kind": kind, "stacked": stacked})
            assert draw(again, ChartStyle(), "svg").startswith(b"<?xml")
    assert Chart.from_json({**data, "errors": {"1": 0}}).errors == {}  # not the x axis
