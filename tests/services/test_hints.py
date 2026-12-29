from pathlib import Path

from sciribe.services.hints import Hints


def test_a_note_shows_the_first_few_times_until_stopped(tmp_path: Path) -> None:
    hints = Hints(tmp_path / "hints.json")
    key = "template-layout:ieee-conference"
    for _ in range(3):
        assert hints.due(key, 3)
        hints.shown(key)
    assert not hints.due(key, 3)
    other = "template-layout:acm"
    assert hints.due(other, 3)
    hints.stop(other)
    assert not hints.due(other, 3)
    assert not Hints(tmp_path / "hints.json").due(other, 3)  # kept in the file


def test_a_damaged_file_shows_the_notes_again(tmp_path: Path) -> None:
    (tmp_path / "hints.json").write_text("{not json", "utf-8")
    assert Hints(tmp_path / "hints.json").due("x", 1)
