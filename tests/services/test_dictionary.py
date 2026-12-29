from pathlib import Path

from sciribe.services.dictionary import PersonalDictionary


def test_add_once_sorted_and_checked(tmp_path: Path) -> None:
    d = PersonalDictionary(tmp_path / "state" / "dictionary.txt")
    assert d.words() == []
    for word in ("Sciribe", "arXiv", "Sciribe", " ", "two words", "x" * 101):
        d.add(word)
    assert d.words() == ["arXiv", "Sciribe"]  # once, no blanks, spaces or long junk
    assert d.file.read_text("utf-8") == "arXiv\nSciribe\n"  # editable by hand
