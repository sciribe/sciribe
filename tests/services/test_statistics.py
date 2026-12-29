import asyncio
from datetime import date
from pathlib import Path

from sciribe.services.statistics import Statistics, feature_key


def test_feature_keys_as_the_server_accepts() -> None:
    assert feature_key("Format", "Text colour", "Blue") == "format.text_colour.blue"
    assert feature_key("shortcut", "format.heading_2") == "shortcut.format_heading_2"
    assert feature_key("AI", "") == "ai"


def test_counts_only_when_on_and_forgets_when_off(tmp_path: Path) -> None:
    stats = Statistics(tmp_path / "s.json")
    stats.count("ai.ask")
    assert stats.report()["counts"] == {}
    stats.on = True
    stats.count("ai.ask")
    stats.count("ai.ask")
    report = stats.report()
    assert report["counts"] == {"ai.ask": 2}
    assert set(report) == {"install_id", "version", "os", "counts"}
    first_id = report["install_id"]
    stats.forget()
    assert not (tmp_path / "s.json").exists()
    assert stats.report()["install_id"] != first_id  # a new id after turning off


def test_sent_once_a_day_and_cleared(tmp_path: Path, monkeypatch) -> None:
    sent = []

    class Reply:
        status_code = 200

    class Client:
        def __init__(self, **_):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return False

        async def post(self, url, json, headers):
            sent.append(json)
            return Reply()

    monkeypatch.setattr("sciribe.services.statistics.httpx.AsyncClient", Client)
    stats = Statistics(tmp_path / "s.json")
    day = date(2027, 1, 5)
    assert not asyncio.run(stats.send_due(day))  # off
    stats.on = True
    assert not asyncio.run(stats.send_due(day))  # nothing counted
    stats.count("export.pdf")
    assert asyncio.run(stats.send_due(day))
    assert sent[0]["counts"] == {"export.pdf": 1}
    assert stats.report()["counts"] == {}
    stats.count("export.pdf")
    assert not asyncio.run(stats.send_due(day))  # once a day
    assert asyncio.run(stats.send_due(date(2027, 1, 6)))
