"""The PDF export's last touches (PLAN.md §7.2, Phase 10 step 10a): the title and
authors in the PDF's properties, and the comments as PDF notes when chosen."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Text
from pypdf.generic import NameObject, TextStringObject

NOTE_SIZE = 16.0  # a note's icon, in PDF points


@dataclass(frozen=True)
class Note:
    """A comment as a PDF note: on `page` (from 1), its top at `top` PDF points from
    the page's top, beside the text that starts at `left`."""

    page: int
    top: float
    left: float
    author: str
    text: str


def finish_pdf(
    built: Path, out: Path, *, title: str, authors: list[str], notes: list[Note] | None = None
) -> None:
    """Copy the compiled PDF to `out` with its properties set and its notes added."""
    reader = PdfReader(built)
    writer = PdfWriter(clone_from=reader)
    meta = {"/Producer": "Sciribe"}
    if title:
        meta["/Title"] = title
    if authors:
        meta["/Author"] = ", ".join(authors)
    writer.add_metadata(meta)
    for note in notes or []:
        if not 1 <= note.page <= len(writer.pages):
            continue
        page = writer.pages[note.page - 1]
        box = page.mediabox
        height = float(box.top) - float(box.bottom)
        # In the margin beside the text, or at its start when there is none.
        x = max(float(box.left) + 4, note.left - NOTE_SIZE - 6)
        y = float(box.bottom) + height - note.top - NOTE_SIZE
        annotation = Text(rect=(x, y, x + NOTE_SIZE, y + NOTE_SIZE), text=note.text, open=False)
        annotation[NameObject("/T")] = TextStringObject(note.author)
        writer.add_annotation(page_number=note.page - 1, annotation=annotation)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("wb") as f:
        writer.write(f)
