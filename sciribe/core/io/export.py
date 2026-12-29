"""What the three exports share (PLAN.md §7.2, Phase 10): the paper as exported
(pending changes accepted or left out, colours kept or removed), its comments as
marked `%` lines, its figures under figures/, the cited references only, and the
LaTeX .zip itself.
"""

from __future__ import annotations

import dataclasses
import io
import re
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import PurePosixPath
from typing import Literal

from sciribe.core.document.model import (
    Block,
    Comment,
    Document,
    Span,
    accepted_spans,
    without_pending,
)

Format = Literal["pdf", "docx", "latex"]
FORMATS: dict[Format, tuple[str, str]] = {
    # format: (the dialog's name, the file's extension)
    "pdf": ("PDF", ".pdf"),
    "docx": ("Word (.docx)", ".docx"),
    "latex": ("LaTeX (.zip)", ".zip"),
}


def format_of(name: str) -> Format | None:
    """The format a file name asks for, by its extension."""
    suffix = PurePosixPath(name.lower()).suffix
    return next((f for f, (_, ext) in FORMATS.items() if ext == suffix), None)


@dataclass
class ExportNotes:
    """What was simplified on the way (the notice's *details*); empty when everything
    went across cleanly."""

    items: list[str] = field(default_factory=list)

    def add(self, text: str) -> None:
        if text not in self.items:
            self.items.append(text)


# ------------------------------------------------------------- the paper as exported
def exported_document(document: Document, *, accept: bool = True, colours: bool = True) -> Document:
    """A copy of the paper as it is exported: pending changes accepted (as the preview
    shows them) or rejected (Show pending changes off), text colours and highlights
    kept or removed. The paper itself is never changed."""
    out = dataclasses.replace(document) if accept else without_pending(document)
    if not colours:
        out = replace(out, blocks=[_without_colours(b) for b in out.blocks])
    return out


def _plain(spans: list[Span]) -> list[Span]:
    return [
        replace(
            s,
            color=None,
            highlight=None,
            note=tuple(_plain(list(s.note))) if s.note is not None else None,
        )
        for s in spans
    ]


def _without_colours(block: Block) -> Block:
    return replace(
        block,
        spans=_plain(block.spans),
        items=[replace(i, spans=_plain(i.spans)) for i in block.items],
        paragraphs=[_plain(p) for p in block.paragraphs],
        children=[_without_colours(c) for c in block.children],
    )


def uses_colours(document: Document) -> bool:
    """Whether any text has a colour or a highlight."""

    def coloured(spans: Iterable[Span]) -> bool:
        return any(
            s.color or s.highlight or (s.note is not None and coloured(s.note)) for s in spans
        )

    return any(coloured(spans) for b in document.blocks for spans in b.span_lists())


def pending_count(authors: dict[str, str]) -> tuple[int, int]:
    """(pending changes, of them by AI), from each pending change's author."""
    return len(authors), sum(1 for a in authors.values() if a == "AI")


# ------------------------------------------------------------------ comments
def _date(iso: str) -> str:
    try:
        day = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return f"{day.day} {day.strftime('%b %Y')}"  # %-d doesn't exist on Windows
    except ValueError:
        return iso[:10]


def commented_text(block: Block, comment_id: str) -> str:
    """The words a comment is on, as they read with the changes accepted."""
    for spans in block.span_lists():
        words = "".join(s.text for s in accepted_spans(spans) if comment_id in s.comments)
        if words.strip():
            return " ".join(words.split())
    for i, keyword in enumerate(block.keywords):
        if comment_id in block.keyword_comment_ids(i):
            return keyword
    return ""


def comment_lines(comment: Comment, words: str) -> list[str]:
    """A comment as marked % lines (PLAN.md §7), read back at import."""
    quoted = f' on "{words}"' if words else ""
    out = [f"%[Sciribe comment · {comment.author} · {_date(comment.time)}]{quoted}:"]
    out += [f"%   {line}" for line in comment.text.splitlines() or [""]]
    for reply in comment.replies:
        lines = reply.text.splitlines() or [""]
        out.append(f"%   ↳ {reply.author} · {_date(reply.time)}: {lines[0]}")
        out += [f"%     {line}" for line in lines[1:]]
    if comment.resolved:
        out.append("%   [resolved]")
    return out


def block_comments(document: Document) -> dict[str, list[tuple[Comment, str]]]:
    """Each block's comments with the words they are on, by block id, in the paper's
    order of comments."""
    out: dict[str, list[tuple[Comment, str]]] = {}
    for block in document.blocks:
        ids = block.comment_ids()
        found = [(c, commented_text(block, c.id)) for c in document.comments if c.id in ids]
        if found:
            out[block.id] = found
    return out


def with_comment_lines(text: str, chunks: list[tuple[str, str]], document: Document) -> str:
    """The LaTeX with each block's comments as % lines just before it."""
    comments = block_comments(document)
    if not comments:
        return text
    at = 0
    pieces: list[str] = []
    for block_id, chunk in chunks:
        found = comments.get(block_id)
        if not found or not chunk.strip():
            continue
        where = text.find(chunk, at)
        if where < 0:
            continue
        lines = [line for comment, words in found for line in comment_lines(comment, words)]
        pieces.append(text[at:where])
        pieces.append("\n".join(lines) + "\n")
        at = where
    pieces.append(text[at:])
    return "".join(pieces)


def chunk_lines_in(text: str, chunks: list[tuple[str, str]]) -> list[tuple[str, int, int]]:
    """(block id, first line, last line) of each chunk as found in `text`, in order;
    a chunk not found (rewritten on the way) is left out."""
    out = []
    at = 0
    for block_id, chunk in chunks:
        if not chunk.strip():
            continue
        where = text.find(chunk, at)
        if where < 0:
            continue
        first = text.count("\n", 0, where) + 1
        out.append((block_id, first, first + chunk.count("\n")))
        at = where + len(chunk)
    return out


# -------------------------------------------------------------------- files
_ASSET = re.compile(r"assets/([A-Za-z0-9_-]+)/([^}\s]+)")


def figures_renamed(text: str, files: dict[str, str | bytes]) -> tuple[str, dict[str, bytes]]:
    """The paper's files under figures/ with their own names (a number added when two
    share one), and the LaTeX pointing to them; only the files it uses."""
    names: dict[str, str] = {}
    taken: set[str] = set()
    out: dict[str, bytes] = {}

    def new_name(old: str) -> str:
        if old in names:
            return names[old]
        base = PurePosixPath(old).name
        stem, suffix = PurePosixPath(base).stem, PurePosixPath(base).suffix
        name, n = base, 2
        while name.lower() in taken:
            name, n = f"{stem}-{n}{suffix}", n + 1
        taken.add(name.lower())
        names[old] = f"figures/{name}"
        data = files.get(old, b"")
        out[names[old]] = data if isinstance(data, bytes) else data.encode()
        return names[old]

    def swap(m: re.Match) -> str:
        old = m.group(0)
        return new_name(old) if old in files else old

    return _ASSET.sub(swap, text), out


def cited_references(references: list[dict], cited: Iterable[str]) -> list[dict]:
    """The references the paper cites (uncited ones stay in Sciribe); all of them
    for \\nocite{*}."""
    keys = set(cited)
    if "*" in keys:
        return list(references)
    return [r for r in references if r.get("id") in keys]


def latex_zip(
    main: str,
    files: dict[str, str | bytes],
    *,
    pdf: bytes | None = None,
    bbl: str | None = None,
) -> bytes:
    """The LaTeX export: main.tex, its files, main.pdf and main.bbl."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("main.tex", main)
        for name in sorted(files):
            data = files[name]
            z.writestr(name, data if isinstance(data, bytes) else data.encode("utf-8"))
        if bbl is not None:
            z.writestr("main.bbl", bbl)
        if pdf is not None:
            z.writestr("main.pdf", pdf)
    return buffer.getvalue()
