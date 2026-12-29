"""Comments in the LaTeX view (PLAN.md §2.4, step 8a-2).

The comments stay with the document, as in the Word view; the LaTeX view shows them
on the source by finding each comment's words there, whatever formatting commands
sit around or between them. The view keeps those places in step with its edits and
sends them back, so a paragraph rewritten there can have its comments put back on
their words.
"""

from __future__ import annotations

import re
from dataclasses import replace

from sciribe.core.document.model import Block, Span, accepted_spans

from .parser import Unsupported, parse_chunk
from .writer import escape

# Formatting opened or closed between two characters of the text: \textbf{, \schl{yellow}{, }
_BETWEEN = r"(?:\\[A-Za-z]+\*?(?:\{[\w!.:-]*\})*\{|[{}])*"
# A space: spaces and newlines, a non-breaking space, a line break (\\).
_SPACE = r"(?:\s|~|\\\\(?:\{\})?)+"


def _pattern(spans: list[Span]) -> str:
    """A regular expression for the spans' text as the LaTeX writes it."""
    parts: list[str] = []
    for span in spans:
        if span.latex:
            parts.append(re.escape(span.text))
            continue
        for ch in span.text:
            if ch.isspace():
                if parts and parts[-1] == _SPACE:
                    continue
                parts.append(_SPACE)
            else:
                parts.append(re.escape(escape(ch)))
    return _BETWEEN.join(parts)


def _runs(block: Block) -> list[tuple[str, list[Span], int, str]]:
    """Each stretch of commented text in the block, as it reads with its pending
    changes accepted: (comment id, its spans, its place in the block's text, the
    block's text)."""
    lists = [accepted_spans(spans) for spans in block.span_lists()]
    text = "\n".join("".join(s.text for s in spans) for spans in lists)
    out: list[tuple[str, list[Span], int, str]] = []
    at = 0
    for spans in lists:
        open_runs: dict[str, tuple[list[Span], int]] = {}
        pos = at
        for span in spans:
            for cid in list(open_runs):
                if cid not in span.comments:
                    run, start = open_runs.pop(cid)
                    out.append((cid, run, start, text))
            for cid in span.comments:
                if cid in open_runs:
                    open_runs[cid][0].append(span)
                else:
                    open_runs[cid] = ([span], pos)
            pos += len(span.text)
        for cid, (run, start) in open_runs.items():
            out.append((cid, run, start, text))
        at = pos + 1
    if block.type == "keywords":
        for i, term in enumerate(block.keywords):
            for cid in block.keyword_comment_ids(i):
                out.append((cid, [Span(term)], 0, ""))
    return out


def comment_ranges(block: Block, chunk: str, offset: int = 0) -> list[dict]:
    """Where the block's comments are in its LaTeX `chunk` (without sentinels):
    {"id", "from", "to"}, counted from `offset`. Text that can't be found there (the
    user's own LaTeX may say it differently) has none."""
    out: list[dict] = []
    for cid, run, start, text in _runs(block):
        pattern = _pattern(run)
        if not pattern:
            continue
        found = list(re.finditer(pattern, chunk))
        if not found:
            continue
        # The same words earlier in the block: the match after as many others.
        words = "".join(s.text for s in run)
        nth = text[:start].count(words) if text and words.strip() else 0
        m = found[min(nth, len(found) - 1)]
        out.append({"id": cid, "from": offset + m.start(), "to": offset + m.end()})
    return out


_COMMAND = re.compile(r"\\[A-Za-z]+\*?(?:\{[\w!.:-]*\})*\{|[{}]")
_UNESCAPE = re.compile(r"\\([%&#$_{}])")


def plain_text(latex: str) -> str:
    """What a piece of the LaTeX view's text reads as in the Word view, for finding it
    in a paragraph read back from there."""
    try:
        block = parse_chunk(latex)
    except Unsupported:
        block = None
    if block is not None and block.type in ("paragraph", "heading", "list", "quote", "statement"):
        return "\n".join("".join(s.text for s in spans) for spans in block.span_lists()).strip()
    return _UNESCAPE.sub(r"\1", _COMMAND.sub("", latex)).replace("~", " ").strip()


def comment_text(block: Block, comment_id: str, text: str, struck: bool = False) -> bool:
    """Put a comment on the first place where `text` reads in the block (its pending
    changes accepted; spaces may differ). With `struck`, in its text pending deletion
    (words deleted with Track changes on keep their comment, as in the Word view).
    False when it isn't there."""
    words = text.split()
    if not words:
        return False
    pattern = re.compile(r"\s+".join(re.escape(w) for w in words))
    if block.type == "keywords":
        for i, term in enumerate(block.keywords):
            if pattern.search(term):
                while len(block.keyword_comments) < len(block.keywords):
                    block.keyword_comments.append(())
                block.keyword_comments[i] = (*block.keyword_comments[i], comment_id)
                return True
        return False
    for spans in block.span_lists():
        if struck:
            for i, span in enumerate(spans):
                m = pattern.search(span.text) if _deleted(span) else None
                if m:
                    parts = [
                        span.with_text(span.text[: m.start()]),
                        _add(span.with_text(m.group(0)), comment_id),
                        span.with_text(span.text[m.end() :]),
                    ]
                    spans[i : i + 1] = [p for p in parts if p.text]
                    return True
            continue
        accepted = "".join(s.text for s in spans if not _deleted(s))
        m = pattern.search(accepted)
        if m:
            spans[:] = _with_comment(spans, comment_id, m.start(), m.end())
            return True
    return False


def _deleted(span: Span) -> bool:
    return span.change is not None and span.change.kind == "deletion"


def _with_comment(spans: list[Span], cid: str, start: int, end: int) -> list[Span]:
    """The spans with `cid` added on the accepted text from `start` to `end` (text
    pending deletion inside it too); an inline piece is taken whole."""
    out: list[Span] = []
    pos = 0
    for span in spans:
        if _deleted(span):
            inside = start < pos < end
            out.append(_add(span, cid) if inside else span)
            continue
        a, b = pos, pos + len(span.text)
        pos = b
        lo, hi = max(a, start), min(b, end)
        if lo >= hi:
            out.append(span)
        elif span.latex or (lo == a and hi == b):
            out.append(_add(span, cid))
        else:
            parts = [
                span.with_text(span.text[: lo - a]),
                _add(span.with_text(span.text[lo - a : hi - a]), cid),
                span.with_text(span.text[hi - a :]),
            ]
            out += [p for p in parts if p.text]
    return out


def _add(span: Span, cid: str) -> Span:
    return span if cid in span.comments else replace(span, comments=(*span.comments, cid))


def commented_words(block: Block, comment_id: str) -> list[str]:
    """The text of each stretch of the block a comment is on."""
    return ["".join(s.text for s in run) for cid, run, _, _ in _runs(block) if cid == comment_id]


def drop_comments(block: Block, ids: set[str]) -> None:
    """Take the marks of deleted comments off the block's text."""
    if not ids:
        return
    for spans in block.span_lists():
        spans[:] = [
            replace(s, comments=tuple(c for c in s.comments if c not in ids)) if s.comments else s
            for s in spans
        ]
    block.keyword_comments = [
        tuple(c for c in chip if c not in ids) for chip in block.keyword_comments
    ]
