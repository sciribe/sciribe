"""A reference from a PDF (PLAN.md §3, step 3c): what to look up for it, read from its
first page: its DOI (or arXiv ID), else its title, to search for. The PDF itself is
not kept or sent anywhere; only the DOI or the title is looked up.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from pypdf import PdfReader

from sciribe.core.citations.lookup import find_dois

logging.getLogger("pypdf").setLevel(logging.ERROR)  # odd PDFs warn a lot

# A title in the PDF's details that is really a file name or a tool's ("Microsoft Word
# - draft.docx", "paper.dvi", "untitled").
_NOT_A_TITLE = re.compile(r"\.(docx?|dvi|pdf|tex|indd)\b|^(untitled|microsoft word)", re.I)


def _title_from_details(reader: PdfReader) -> str:
    title = str((reader.metadata or {}).get("/Title") or "").strip()
    if len(title.split()) < 3 or _NOT_A_TITLE.search(title):
        return ""
    return re.sub(r"\s+", " ", title)


def _title_from_page(page) -> tuple[str, str]:
    """The text set in the largest type on the page, in reading order (the title on a
    paper's first page), and the short line after it (usually the authors)."""
    pieces: list[tuple[float, str]] = []

    def visit(text, cm, tm, font, size) -> None:
        scale = abs(tm[0] * cm[0]) or abs(tm[3] * cm[3]) or 1
        if text.strip():
            pieces.append((round(size * scale, 1), text))

    try:
        page.extract_text(visitor_text=visit)
    except Exception:  # an odd PDF: no title from it
        return "", ""
    if not pieces:
        return "", ""
    largest = max(size for size, _ in pieces)
    big = [i for i, (size, _) in enumerate(pieces) if size >= largest - 0.5]
    title = re.sub(r"\s+", " ", " ".join(pieces[i][1] for i in big)).strip()
    if not 3 <= len(title) <= 300:
        return "", ""
    after = next((t.strip() for _, t in pieces[big[-1] + 1 :] if t.strip()), "")
    return title, after if len(after) <= 100 else ""


def pdf_query(path: Path) -> str | None:
    """What to look up for the PDF: its DOI (or arXiv ID) on the first page, else its
    title. None when neither can be read."""
    try:
        reader = PdfReader(str(path))
        first = reader.pages[0] if reader.pages else None
    except Exception:
        return None
    if first is None:
        return None
    try:
        text = first.extract_text() or ""
    except Exception:
        text = ""
    found = find_dois(text)
    if found:
        return found[0]
    # The title, with the authors' line under it: a named author picks the original
    # over its reprints (lookup._ranked).
    title, after = _title_from_page(first)
    named = _title_from_details(reader)
    if named:
        return f"{named} {after}".strip() if title and title.lower() == named.lower() else named
    return f"{title} {after}".strip() or None
