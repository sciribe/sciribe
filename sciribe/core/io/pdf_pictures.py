"""PDF pages drawn as pictures for the Word export (Phase 10 step 10c-2): a PDF figure
or chart, and the part of the paper's PDF where an algorithm or LaTeX block is
printed (Word can't hold PDF pictures)."""

from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

import pypdfium2 as pdfium

SCALE = 3.0  # 216 dots per inch


@dataclass(frozen=True)
class Picture:
    png: bytes
    width_pt: float
    height_pt: float


def _png(bitmap) -> bytes:
    image = bitmap.to_pil()
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def first_page(data: bytes) -> Picture:
    """A PDF's first page as a picture (a PDF figure, a chart)."""
    pdf = pdfium.PdfDocument(data)
    try:
        page = pdf[0]
        width, height = page.get_size()
        return Picture(_png(page.render(scale=SCALE)), width, height)
    finally:
        pdf.close()


def cut(
    pdf_path: Path,
    page: int,
    top: float,
    bottom: float,
    left: float,
    right: float,
    pad: float = 5.0,
) -> Picture | None:
    """The part of a page (from 1) between these PDF points from its top left."""
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        if not 1 <= page <= len(pdf):
            return None
        p = pdf[page - 1]
        width, height = p.get_size()
        left, right = max(0.0, left - pad), min(width, right + pad)
        top, bottom = max(0.0, top - pad), min(height, bottom + pad)
        if right - left < 2 or bottom - top < 2:
            return None
        bitmap = p.render(scale=SCALE, crop=(left, height - bottom, width - right, top))
        return Picture(_png(bitmap), right - left, bottom - top)
    finally:
        pdf.close()
