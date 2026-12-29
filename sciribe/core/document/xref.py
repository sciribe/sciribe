"""Cross-references renamed (PLAN.md §12, Phase 5 step 2b) when the paper calls its
figures by another name. The Word view does the same in xref.js."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import replace

from sciribe.core.document.model import Document

Rewrite = Callable[[str], str]


def figure_name_rewrite(old: str, new: str) -> Rewrite:
    """\"Fig.~\\ref{…}" written "Figure~\\ref{…}" (only the figure name, as a word)."""
    if old == new:
        return lambda text: text
    pattern = re.compile(f"(?<![A-Za-z]){re.escape(old)}~(?=\\\\ref\\{{)")
    return lambda text: pattern.sub(lambda _m: f"{new}~", text)


def name_rewrite(old: str, new: str, command: str = "ref") -> Rewrite:
    """A cross-reference's name changed through the paper (Phase 7 step 7a-2b):
    "Section~\\ref{…}" written "Sec.~\\ref{…}"; an empty name is the number alone
    ("\\eqref{…}"), so the name is added or removed before the command."""
    if old == new:
        return lambda text: text
    target = f"\\{command}{{"
    if old:
        pattern = re.compile(f"(?<![A-Za-z]){re.escape(old)}~(?={re.escape(target)})")
        return lambda text: pattern.sub(lambda _m: f"{new}~" if new else "", text)
    pattern = re.compile(f"(?<!~){re.escape(target)}")
    return lambda text: pattern.sub(lambda _m: f"{new}~{target}", text)


def rename_references(document: Document, rewrite: Rewrite) -> bool:
    """Every reference in the paper rewritten: its inline LaTeX pieces, and LaTeX
    blocks without pending changes (their changes are kept by offsets). Whether any
    changed."""
    changed = False
    for block in document.blocks:
        if block.type == "latex" and block.source and not block.source_changes:
            text = rewrite(block.source)
            if text != block.source:
                block.source, changed = text, True
        for spans in block.span_lists():
            for i, span in enumerate(spans):
                if span.latex:
                    text = rewrite(span.text)
                    if text != span.text:
                        spans[i], changed = replace(span, text=text), True
                elif span.note:  # a footnote's references (step 7a)
                    note = tuple(
                        replace(s, text=rewrite(s.text)) if s.latex else s for s in span.note
                    )
                    if note != span.note:
                        spans[i], changed = replace(span, note=note), True
    return changed
