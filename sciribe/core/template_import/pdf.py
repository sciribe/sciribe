"""A PDF read as a template (step 7k): its look guessed from where the text sits and
how large it is, for the user to confirm (every value marked ✦): the paper, the body's
size and font, the columns, the margins; and from the text, as from Word's."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from sciribe.core.text import tx

from .extracted import Extracted, FileProblem, words
from .text_facts import text_facts

MM = 72 / 25.4  # PDF points in a millimetre
PDF_FONTS = (
    (("times", "nimbusrom", "termes", "ptmr", "stix"), "Times"),
    (("palatino", "pagella", "palladio", "pplr"), "Palatino"),
    (("lmroman", "cmr", "lmr", "sfrm", "computermodern"), "Latin Modern"),
    (("helvetica", "arial", "heros", "nimbussan", "phvr"), "Helvetica"),
)


def read_pdf(path: Path) -> Extracted:
    found = Extracted("pdf", path.name)
    try:
        reader = PdfReader(path)
        pages = list(reader.pages[:4])
    except (PdfReadError, OSError, ValueError) as exc:
        raise FileProblem(tx("template_import.the_pdf_could_not_be")) from exc
    if not pages:
        raise FileProblem(tx("template_import.the_pdf_has_no_pages"))
    if reader.is_encrypted:
        raise FileProblem(tx("template_import.the_pdf_is_protected"))
    width = float(pages[0].mediabox.width)
    height = float(pages[0].mediabox.height)
    values = found.values
    if abs(width - 612) < 4 and abs(height - 792) < 4:
        values["paper"] = "Letter"
    elif abs(width - 595.3) < 4 and abs(height - 841.9) < 4:
        values["paper"] = "A4"
    runs: list[tuple[str, float, float, float, str]] = []  # text, x, y, size, font
    texts = []
    for page in pages:
        found_runs: list[tuple[str, float, float, float, str]] = []

        def visit(text, cm, tm, font, size, found_runs=found_runs):
            if not text.strip():
                return
            scale = abs(tm[3] * cm[3]) or abs(tm[0] * cm[0]) or 1
            x = tm[4] * cm[0] + cm[4]
            y = tm[5] * cm[3] + cm[5]
            name = str((font or {}).get("/BaseFont", "")).lower() if font else ""
            found_runs.append((text, x, y, round(size * scale, 1), name))

        try:
            texts.append(page.extract_text(visitor_text=visit))
        except Exception:  # noqa: BLE001 - a page pypdf can't read is skipped
            continue
        runs += found_runs
    text = "\n".join(texts)
    if not text.strip():
        raise FileProblem(tx("template_import.the_pdf_has_no_text"))
    sizes = Counter()
    fonts = Counter()
    for t, _, _, size, font in runs:
        sizes[size] += len(t)
        if font:
            fonts[(size, font)] += len(t)
    if sizes:
        body = sizes.most_common(1)[0][0]
        if 8 <= body <= 13:
            values["size_pt"] = round(body)
        body_fonts = Counter({f: n for (s, f), n in fonts.items() if s == body})
        if body_fonts:
            name = body_fonts.most_common(1)[0][0]
            for keys, family in PDF_FONTS:
                if any(k in name for k in keys):
                    values["font"] = family
                    break
        body_runs = [r for r in runs if abs(r[3] - body) < 0.6 and len(r[0].strip()) > 3]
        xs = [r[1] for r in body_runs if 0 < r[1] < width]
        ys = [r[2] for r in body_runs if 0 < r[2] < height]
        if xs:
            left = min(Counter(round(x) for x in xs).most_common(5))[0]
            right_starts = [x for x in xs if x > width * 0.45]
            values["columns"] = 2 if len(right_starts) > len(xs) * 0.25 else 1
            if left > 5:
                values["margin_left"] = round(left / MM, 1)
                values["margin_right"] = round(left / MM, 1)
        if ys:
            values["margin_top"] = round((height - max(ys) - body) / MM, 1)
            values["margin_bottom"] = round(min(ys) / MM, 1)
    shown, base, venue = text_facts(text)
    for key, value in shown.items():
        values.setdefault(key, value)
    found.base, found.venue = base, venue
    # Everything read from a PDF is a guess the user confirms (PLAN.md §7.1).
    found.guessed = set(values)
    found.text = words(text)
    return found
