"""The FAQ (PLAN.md §2.5.3): one Markdown file per language (text/<language>/FAQ.md),
read by Help → FAQ and built into sciribe.org/faq (tools/build_faq.py).

The file: `# Group`, then `## Question` and its answer."""

from __future__ import annotations

from dataclasses import dataclass

from sciribe.core.text import document


@dataclass(frozen=True)
class Question:
    group: str
    question: str
    answer: str  # Markdown


def questions(text: str | None = None) -> list[Question]:
    """The questions in the file's order."""
    text = document("FAQ.md") if text is None else text
    found: list[Question] = []
    group, question, lines = "", "", []

    def close() -> None:
        if question:
            found.append(Question(group, question, "\n".join(lines).strip()))

    for line in text.splitlines():
        if line.startswith("## "):
            close()
            question, lines = line[3:].strip(), []
        elif line.startswith("# "):
            close()
            group, question, lines = line[2:].strip(), "", []
        elif question:
            lines.append(line)
    close()
    return found


def matches(item: Question, search: str) -> bool:
    """Every word of the search in the question or its answer (case ignored)."""
    words = search.lower().split()
    text = f"{item.question} {item.answer}".lower()
    return all(word in text for word in words)
