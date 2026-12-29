"""Gantt charts: times read from the data, tasks and milestones, the page's width."""

from pathlib import Path

from sciribe.config.store import SettingsStore
from sciribe.core.ai.blocks import _chart
from sciribe.core.document.charts import Chart, ChartStyle, draw
from sciribe.core.document.gantt import month_names, reading, tasks
from sciribe.core.events import EventBus
from sciribe.services.document import DocumentService
from sciribe.services.settings import SettingsService


def gantt(rows: list[list[str]], **more) -> Chart:
    columns = ["Task", "Start", "End", "WP", "Done"][: len(rows[0])]
    return Chart(kind="gantt", columns=columns, rows=rows, x=0, start=1, end=2, **more)


def test_dates_are_read_and_an_end_is_inclusive() -> None:
    chart = gantt([["A", "2026-01-01", "2026-01-31"], ["B", "2026-02", "2026-03"]])
    found, notes = tasks(chart, "en-US")
    assert notes == []
    a, b = found
    assert a.end - a.start == 31  # to the end of the 31st
    assert b.end - b.start == 28 + 31  # February and March whole


def test_day_and_month_are_told_by_the_data_else_by_the_language() -> None:
    told = gantt([["A", "1/2/2026", "13/2/2026"]])
    assert reading(told, "en-US").day_first and not reading(told, "en-US").ambiguous
    unsure = gantt([["A", "1/2/2026", "3/4/2026"]])
    assert not reading(unsure, "en-US").day_first
    assert reading(unsure, "nb-NO").day_first and reading(unsure, "nb-NO").ambiguous
    assert {n["note"] for n in tasks(unsure, "nb-NO")[1]} == {"read"}
    chosen = gantt([["A", "1/2/2026", "3/4/2026"]], day_first=False)
    assert not reading(chosen, "nb-NO").day_first


def test_relative_times_plain_numbers_and_milestones() -> None:
    chart = gantt([["Survey", "M1", "M6"], ["Review", "M12", "M12"], ["Report", "", "M18"]])
    found, _ = tasks(chart, "en-US")
    assert [(t.start, t.end) for t in found] == [(0, 6), (12, 12), (18, 18)]
    assert [t.milestone for t in found] == [False, True, True]
    plain = gantt([["A", "1", "4"]], unit="weeks")
    how = reading(plain, "en-US")
    assert how.plain and how.unit == "weeks"


def test_what_cant_be_drawn_is_marked() -> None:
    chart = gantt([["A", "2026-05-01", "2026-04-01"], ["B", "soon", "2026-06-01"]])
    found, notes = tasks(chart, "en-US")
    assert {(n["row"], n["note"]) for n in notes} == {(0, "order"), (1, "text")}
    assert [t.name for t in found] == ["B"]  # a milestone at its one time
    assert not gantt([["A", "", ""]]).drawable()


def test_done_shares_groups_and_the_drawing() -> None:
    rows = [["A", "M1", "M3", "WP1", "50"], ["B", "M2", "M5", "WP2", "100"]]
    chart = gantt(rows, group=3, done=4, group_style="rows")
    found, _ = tasks(chart, "en-US")
    assert [t.done for t in found] == [0.5, 1.0]
    assert [t.group for t in found] == ["WP1", "WP2"]
    assert Chart.from_json(chart.to_json()) == chart
    assert draw(chart, ChartStyle(language="de-DE"), "svg").startswith(b"<?xml")
    assert month_names("de-DE")[2] == "Mär" and month_names("xx")[0] == "Jan"
    assert "a Gantt chart" in _chart("Figure 1", "", chart)


def test_a_gantt_chart_spans_the_page_and_follows_the_language(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "config", environ={})
    service = DocumentService(settings=SettingsService(EventBus(), store))
    service.document.template = "ieee-conference"
    t = service.template
    chart = gantt([["A", "2026-01-01", "2026-03-31"]])
    style = service.chart_style(chart)
    assert style.width_pt == t.text_width_pt and style.language
    assert service.chart_style(Chart(kind="gantt", wide=False)).width_pt == t.column_width_pt
    assert "language" not in service.chart_style().to_json()  # other charts: not kept
    asset = service.add_chart(chart)
    service.document.blocks.append(_figure(asset.ref))
    assert service.stale_charts() == []
    service.document.language = "de-DE" if style.language != "de-DE" else "en-US"
    assert [a.id for a in service.stale_charts()] == [asset.id]  # month names change


def _figure(ref: str):
    from sciribe.core.document.model import Block

    return Block(type="image", asset=ref, key="fig:g")
