from datetime import date, datetime, timedelta
from pathlib import Path

from sciribe.services.support import SupportRecord

START = date(2027, 1, 4)


def write(record: SupportRecord, day: date, minutes: int) -> None:
    """Edits every minute for `minutes` minutes on `day`."""
    t = datetime.combine(day, datetime.min.time()).replace(hour=9)
    for i in range(minutes + 1):
        record.edited(t + timedelta(minutes=i))


def days(record: SupportRecord, first: date, count: int) -> date:
    for i in range(count):
        write(record, first + timedelta(days=i), 16)
    return first + timedelta(days=count)


def fresh(tmp_path: Path) -> SupportRecord:
    record = SupportRecord(tmp_path / "support.json")
    record.due(START)  # installed today
    return record


def test_a_writing_day_needs_fifteen_minutes_of_editing(tmp_path: Path) -> None:
    record = fresh(tmp_path)
    write(record, START, 10)
    assert record.writing_days() == 0
    write(record, START, 4)  # minutes add up through the day: 14
    assert record.writing_days() == 0
    write(record, START, 1)  # 15
    assert record.writing_days() == 1
    write(record, START + timedelta(days=1), 16)
    write(record, START + timedelta(days=1), 30)  # once per day
    assert record.writing_days() == 2
    # Idle gaps longer than two minutes don't count.
    t = datetime(2027, 1, 10, 9)
    for i in range(20):
        record.edited(t + timedelta(minutes=5 * i))
    assert record.writing_days() == 2


def test_first_after_ten_days_and_two_weeks(tmp_path: Path) -> None:
    record = fresh(tmp_path)
    after = days(record, START, 10)
    assert not record.due(after)  # 10 days written, but not two weeks yet
    assert record.due(START + timedelta(days=14))


def test_not_now_then_twenty_forty_sixty(tmp_path: Path) -> None:
    record = fresh(tmp_path)
    day = days(record, START, 10) + timedelta(days=4)
    for needed in (20, 40, 60, 60):
        assert record.due(day)
        record.shown(day)
        record.not_now()
        record.asked_this_start = False
        day = days(record, day, needed - 1)
        assert not record.due(day + timedelta(days=30))
        day = days(record, day, 1) + timedelta(days=30)


def test_never_twice_within_thirty_days(tmp_path: Path) -> None:
    record = fresh(tmp_path)
    day = days(record, START, 14)
    record.shown(day)
    record.not_now()
    record.asked_this_start = False
    day = days(record, day, 20)
    assert not record.due(START + timedelta(days=14 + 29))
    assert record.due(day + timedelta(days=30))


def test_supporters_rest_a_year_and_once_per_start(tmp_path: Path) -> None:
    record = fresh(tmp_path)
    day = days(record, START, 14)
    record.shown(day)
    assert not record.due(day)  # once per start
    record.asked_this_start = False
    record.supporter(day)
    day2 = days(record, day, 100)
    assert not record.due(day + timedelta(days=364))
    assert record.due(day + timedelta(days=365)) and day2 < day + timedelta(days=365)


def test_clear_forgets_everything(tmp_path: Path) -> None:
    record = fresh(tmp_path)
    days(record, START, 3)
    record.clear()
    assert record.writing_days() == 0
    assert not (tmp_path / "support.json").exists()
