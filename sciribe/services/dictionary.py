"""The user's own words for spellcheck (PLAN.md Phase 8a): Add to dictionary in either
view. One list for every language, for all papers, in state/dictionary.txt (one word a
line), so it can also be edited by hand."""

from __future__ import annotations

from pathlib import Path

from sciribe.config.paths import state_dir


class PersonalDictionary:
    def __init__(self, file: Path | None = None) -> None:
        self.file = file or state_dir() / "dictionary.txt"

    def words(self) -> list[str]:
        try:
            lines = self.file.read_text("utf-8").splitlines()
        except OSError:
            return []
        return sorted({line.strip() for line in lines if line.strip()}, key=str.lower)

    def add(self, word: str) -> None:
        word = word.strip()
        if not word or len(word) > 100 or any(c.isspace() for c in word):
            return
        words = self.words()
        if word in words:
            return
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text("\n".join(sorted([*words, word], key=str.lower)) + "\n", "utf-8")
