"""What an import gives (PLAN.md §7, Phase 11): the new paper, what was found and taken
out, and the readings Sciribe isn't sure of, which become comments by *Import* on their
words (the user, 2026-12-23: unsure readings are comments, what was changed in the text
is a tracked change)."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime

from sciribe.core.document.model import Block, Comment, Document, Span, new_id
from sciribe.core.latex.comments import comment_text

IMPORT_AUTHOR = "Import"  # the unsure readings' comments, the readers' changes
AI_AUTHOR = "AI"  # what the AI changed


class ImportProblem(ValueError):
    """Why a file can't be imported, worded for the user."""


@dataclass
class Check:
    """A reading to check: a comment on `words` in the block (its first words when
    they aren't found)."""

    block_id: str
    text: str
    words: str = ""


@dataclass
class PlainReference:
    """A reference list entry read as text only: its key when the paper gives one
    (\\bibitem{key}), its number or label as printed ("[3]", "Smith et al. 2020")."""

    text: str
    key: str = ""
    label: str = ""


@dataclass
class Imported:
    document: Document
    kind: str  # "latex", "word" or "pdf"
    source: str  # the file's name
    found: Counter = field(default_factory=Counter)  # what was read, by kind
    dropped: list[str] = field(default_factory=list)  # what was taken out
    notes: list[str] = field(default_factory=list)  # what was simplified
    checks: list[Check] = field(default_factory=list)
    plain_references: list[PlainReference] = field(default_factory=list)
    from_sciribe: bool = False
    numbered: bool = False  # the reference list is numbered ([1], 1.)
    # A check's block → the comment it became (an equation converted takes it away).
    check_comments: dict[str, str] = field(default_factory=dict)
    # The opening part as the reader saw it, for the AI when the reader isn't sure
    # (step 11e): its lines, the blocks the reader made of them, whether it was sure.
    front_lines: list[str] = field(default_factory=list)
    front_ids: list[str] = field(default_factory=list)  # the blocks read from them
    front_sure: bool = True
    template_name: str = ""  # a template made from the file, kept in the paper

    def check(self, block: Block, text: str, words: str = "") -> None:
        self.checks.append(Check(block.id, text, words))


def sciribe_marker(doc: Document) -> dict:
    """What Sciribe's own exports say they were made with (the LaTeX's first line, the
    Word file's custom property "Sciribe"), so an import gets the paper's template back
    as it was."""
    data: dict = {
        "template": doc.template,
        "values": dict(doc.template_values),
        "citation_style": doc.citation_style,
    }
    custom = doc.template_custom
    if custom and custom.get("key") == doc.template:
        data["custom"] = custom
    return data


def apply_marker(doc: Document, data: dict) -> bool:
    """The template a Sciribe export said it was made with, set on the paper; False
    when it names a template this Sciribe doesn't have."""
    from sciribe.core.latex.templates import TEMPLATES

    template = data.get("template")
    custom = data.get("custom")
    if isinstance(custom, dict) and custom.get("key") == template and custom.get("base"):
        doc.template_custom = custom
        doc.template = str(template)
    elif template in TEMPLATES:
        doc.template = str(template)
    else:
        return False
    values = data.get("values")
    doc.template_values = dict(values) if isinstance(values, dict) else {}
    doc.citation_style = str(data.get("citation_style") or "")
    return True


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _first_words(block: Block, most: int = 6) -> str:
    for spans in block.span_lists():
        text = " ".join("".join(s.text for s in spans if not s.latex).split())
        if text:
            return " ".join(text.split()[:most])
    return ""


def add_checks(imported: Imported) -> int:
    """Each check as a comment by *Import* on its words (else on the block's first
    words, else on the nearest block before it with text); how many were placed."""
    doc = imported.document
    by_id = {b.id: n for n, b in enumerate(doc.blocks)}
    placed = 0
    for check in imported.checks:
        n = by_id.get(check.block_id)
        if n is None:
            continue
        comment = Comment(new_id("c"), IMPORT_AUTHOR, now(), check.text)
        targets = [doc.blocks[n]] + [doc.blocks[i] for i in range(n - 1, -1, -1)]
        for k, block in enumerate(targets):
            words = check.words if k == 0 and check.words else _first_words(block)
            if words and comment_text(block, comment.id, words):
                doc.comments.append(comment)
                imported.check_comments[check.block_id] = comment.id
                placed += 1
                break
            if k == 0 and check.words:
                words = _first_words(block)
                if words and comment_text(block, comment.id, words):
                    doc.comments.append(comment)
                    imported.check_comments[check.block_id] = comment.id
                    placed += 1
                    break
    return placed


def plain(spans: list[Span]) -> str:
    return "".join(s.text for s in spans)
