from datetime import datetime, timedelta
from pathlib import Path

from sciribe.core.document.model import Block, Document, Span
from sciribe.core.fileformat import sciribe_file
from sciribe.services.versions import Version, Versions, thinned


def doc(words: int) -> Document:
    return Document(blocks=[Block("paragraph", [Span(" ".join(["word"] * words))])])


def test_versions_kept_listed_and_read(tmp_path: Path) -> None:
    versions = Versions(tmp_path / "v")
    d = doc(5)
    path = tmp_path / "paper.sciribe"
    sciribe_file.write(d, path)
    first = versions.keep_file(d.id, path, 5, "opened")
    assert first is not None and versions.keep_file(d.id, path, 5, "opened") == first  # unchanged
    d.blocks = doc(9).blocks
    sciribe_file.write(d, path)  # a save replaces the file: the version keeps the old one
    versions.keep_file(d.id, path, 9, "writing", now=first.time + timedelta(minutes=11))
    listed = versions.list(d.id)
    assert [v.words for v in listed] == [9, 5] and listed[0].said == "While writing"
    assert sciribe_file.word_count(versions.read(listed[1])) == 5
    kept = versions.keep_document(doc(2), "restore")
    assert kept.words == 2 and versions.list(kept.file.parent.name)[0].reason == "restore"


def test_one_due_every_ten_minutes(tmp_path: Path) -> None:
    versions = Versions(tmp_path / "v")
    d = doc(1)
    path = tmp_path / "p.sciribe"
    sciribe_file.write(d, path)
    now = datetime(2026, 12, 28, 10, 0)
    assert versions.due(d.id, now)
    versions.keep_file(d.id, path, 1, "opened", now=now)
    assert not versions.due(d.id, now + timedelta(minutes=9))
    assert versions.due(d.id, now + timedelta(minutes=10))


def test_thinned_today_daily_weekly_and_capped(tmp_path: Path) -> None:
    now = datetime(2026, 12, 28, 18, 0)

    def v(hours_ago: float) -> Version:
        f = tmp_path / f"{hours_ago}.sciribe"
        f.write_bytes(b"x" * 10)
        return Version(f, now - timedelta(hours=hours_ago), 1, "writing")

    today = [v(1), v(2), v(3)]
    yesterday = [v(26), v(30)]  # one kept: the newer
    old_week = [v(24 * 60), v(24 * 61)]  # two months ago, same week: one kept
    kept = thinned([*today, *yesterday, *old_week], now)
    assert kept == [*today, yesterday[0], old_week[0]]
    assert thinned(kept, now, cap=25) == today[:2]  # over the cap: the oldest go


def test_a_large_removal_keeps_a_version_from_before(tmp_path: Path) -> None:
    from tests.services.test_files import _words, docs

    service = docs(tmp_path)
    service.versions = Versions(tmp_path / "v")
    service.document.blocks = _words(1000)
    service.save(tmp_path / "paper")
    service.document.blocks = _words(50)
    service.save()
    reasons = [(v.reason, v.words) for v in service.versions.list(service.document.id)]
    assert ("removal", 1000) in reasons
