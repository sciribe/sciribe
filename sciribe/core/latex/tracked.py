"""Pending changes in the LaTeX view (PLAN.md §2.4, Phase 3 step 10a).

The LaTeX view shows the text as if its pending changes were accepted, with each
inserted run marked and a struck-through mark where text was deleted. The marks
are ranges in the editor, not text. To carry them through the writer and the
parser, the LaTeX is written with private-use characters around them
(*sentinels*), which never reach the editor, a compile or an export:

    INS_OPEN <change id> INS_MID  inserted text  INS_CLOSE
    DEL_OPEN <key> DEL_CLOSE      where text was deleted

A deletion's key names its deleted LaTeX, kept beside the text (`Deleted`), so the
deleted text never passes through the parser as part of the source.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from sciribe.core.document.model import Block, Change, SourceChange, Span, merge_spans

INS_OPEN = ""
INS_MID = ""
INS_CLOSE = ""
DEL_OPEN = ""
DEL_CLOSE = ""

_TOKEN = re.compile(
    f"{INS_OPEN}(?P<ins>[^{INS_MID}]*){INS_MID}"
    f"|(?P<close>{INS_CLOSE})"
    f"|{DEL_OPEN}(?P<del>[^{DEL_CLOSE}]*){DEL_CLOSE}"
)
_SENTINEL = _TOKEN
_BLANK_LINE = re.compile(r"\n[ \t]*\n")


@dataclass(frozen=True)
class Deleted:
    """Text pending deletion at one place in the LaTeX view."""

    change_id: str
    latex: str  # the deleted text as LaTeX, read back when the change is kept
    chip: str = ""  # a keyword chip's term; then `latex` is empty


def has_sentinels(text: str) -> bool:
    return bool(_SENTINEL.search(text))


def strip(text: str) -> str:
    """The text without its marks: what the editor shows and LaTeX compiles."""
    return _SENTINEL.sub("", text)


def extract(text: str) -> tuple[str, list[dict]]:
    """The clean text and its ranges, positions counted in the clean text:
    {"kind": "ins", "id", "from", "to"} and {"kind": "del", "key", "at"}."""
    out: list[str] = []
    ranges: list[dict] = []
    open_: dict | None = None
    length = 0
    last = 0
    for m in _TOKEN.finditer(text):
        piece = text[last : m.start()]
        out.append(piece)
        length += len(piece)
        last = m.end()
        if m.group("ins") is not None:
            if open_:  # an unclosed run ends where the next begins
                open_["to"] = length
                ranges.append(open_)
            open_ = {"kind": "ins", "id": m.group("ins"), "from": length}
        elif m.group("close"):
            if open_:
                open_["to"] = length
                ranges.append(open_)
                open_ = None
        else:
            ranges.append({"kind": "del", "key": m.group("del"), "at": length})
    out.append(text[last:])
    length += len(text) - last
    if open_:
        open_["to"] = length
        ranges.append(open_)
    return "".join(out), [r for r in ranges if r["kind"] == "del" or r["to"] > r["from"]]


def insert(text: str, ranges: list[dict]) -> str:
    """The text with the ranges written back as sentinels (the reverse of `extract`).
    An inserted run is cut at blank lines, so that each chunk holds whole runs."""
    events: list[tuple[int, int, int, str]] = []  # (position, order, sequence, sentinel)
    for n, r in enumerate(ranges):
        if r.get("kind") == "del":
            at = max(0, min(len(text), int(r["at"])))
            events.append((at, 1, n, f"{DEL_OPEN}{r['key']}{DEL_CLOSE}"))
            continue
        start, end = max(0, int(r["from"])), min(len(text), int(r["to"]))
        if end <= start:
            continue
        pieces = [start]
        for m in _BLANK_LINE.finditer(text, start, end):
            pieces += [m.start(), m.end()]
        pieces.append(end)
        for a, b in zip(pieces[::2], pieces[1::2], strict=True):
            if b > a:
                events.append((a, 2, n, f"{INS_OPEN}{r['id']}{INS_MID}"))
                events.append((b, 0, n, INS_CLOSE))
    events.sort()
    out: list[str] = []
    last = 0
    for at, _, _, sentinel in events:
        out.append(text[last:at])
        out.append(sentinel)
        last = at
    out.append(text[last:])
    return "".join(out)


class Resolver:
    """Turns the sentinels the parser left in a block's text into pending changes."""

    def __init__(self, authors: dict[str, str], deleted: dict[str, Deleted]) -> None:
        self.authors = authors
        self.deleted = deleted
        self.open: str | None = None  # the change of the inserted run being read

    def change(self, kind: str, change_id: str) -> Change:
        return Change(kind, change_id, self.authors.get(change_id) or "AI")  # type: ignore[arg-type]

    def spans(self, spans: list[Span]) -> list[Span]:
        from .parser import Unsupported, _parse_inline

        out: list[Span] = []
        for span in spans:
            if span.note is not None:
                # A footnote: inserted as a whole inside an inserted run; the marks
                # inside it are its own text's changes.
                change = self.change("insertion", self.open) if self.open else span.change
                outer, self.open = self.open, None
                note = tuple(self.spans(list(span.note)))
                self.open = outer
                out.append(replace(span, change=change, note=note))
                continue
            last = 0
            for m in _TOKEN.finditer(span.text):
                self._piece(out, span, span.text[last : m.start()])
                last = m.end()
                if m.group("ins") is not None:
                    self.open = m.group("ins")
                elif m.group("close"):
                    self.open = None
                else:
                    info = self.deleted.get(m.group("del"))
                    if not info or not info.latex:
                        continue
                    try:
                        parsed = _parse_inline(info.latex)
                    except Unsupported:
                        parsed = [Span(strip(info.latex))]
                    deletion = self.change("deletion", info.change_id)
                    out += [replace(s, change=deletion) for s in parsed]
            self._piece(out, span, span.text[last:])
        return merge_spans(out)

    def _piece(self, out: list[Span], span: Span, text: str) -> None:
        if not text:
            return
        change = self.change("insertion", self.open) if self.open else span.change
        out.append(replace(span, text=text, change=change))

    def keywords(self, block: Block) -> None:
        """Keyword chips: a term inside an inserted run is a suggested chip; a
        deletion mark beside a term brings back the chip pending deletion."""
        terms: list[str] = []
        changes: list[Change | None] = []
        for term in block.keywords:
            before: list[tuple[str, Change]] = []
            after: list[tuple[str, Change]] = []
            inserted: str | None = self.open
            last = 0
            clean: list[str] = []
            for m in _TOKEN.finditer(term):
                clean.append(term[last : m.start()])
                last = m.end()
                if m.group("ins") is not None:
                    self.open = inserted = m.group("ins")
                elif m.group("close"):
                    self.open = None
                else:
                    info = self.deleted.get(m.group("del"))
                    if info and info.chip:
                        side = after if "".join(clean).strip() else before
                        side.append((info.chip, self.change("deletion", info.change_id)))
            clean.append(term[last:])
            text = "".join(clean).strip()
            for chip, change in before:
                terms.append(chip)
                changes.append(change)
            if text:
                terms.append(text)
                changes.append(self.change("insertion", inserted) if inserted else None)
            for chip, change in after:
                terms.append(chip)
                changes.append(change)
        block.keywords = terms
        block.keyword_changes = changes if any(changes) else []
        block.keyword_comments = []

    def block(self, block: Block) -> Block:
        self.open = None
        block.spans = self.spans(block.spans)
        for item in block.items:
            item.spans = self.spans(item.spans)
        block.paragraphs = [self.spans(p) for p in block.paragraphs]
        block.children = [self.block(c) for c in block.children]  # a statement's body
        if block.type == "keywords":
            self.keywords(block)
        if block.type == "latex":
            self.latex_block(block)
        elif block.source:
            block.source = strip(block.source)
        return block

    def inserted(self, block: Block, change_id: str) -> Block:
        """A block inserted as a whole: every piece of its text is the insertion."""
        change = self.change("insertion", change_id)
        mark = lambda spans: [replace(s, change=change) for s in spans]  # noqa: E731
        block.spans = mark(block.spans)
        for item in block.items:
            item.spans = mark(item.spans)
        block.paragraphs = [mark(p) for p in block.paragraphs]
        block.children = [self.inserted(c, change_id) for c in block.children]
        if block.type == "latex" and block.source:
            block.source_changes = [
                SourceChange("insertion", change_id, change.author, 0, len(block.source))
            ]
        return block

    def latex_block(self, block: Block) -> None:
        """Raw LaTeX keeps its pending changes as ranges in its source."""
        clean, ranges = extract(block.source)
        changes: list[SourceChange] = []
        for r in ranges:
            if r["kind"] == "ins":
                author = self.authors.get(r["id"]) or "AI"
                changes.append(SourceChange("insertion", r["id"], author, r["from"], r["to"]))
                continue
            info = self.deleted.get(r["key"])
            if info and info.latex:
                author = self.authors.get(info.change_id) or "AI"
                at = r["at"]
                changes.append(SourceChange("deletion", info.change_id, author, at, at, info.latex))
        block.source = clean
        block.source_changes = changes
