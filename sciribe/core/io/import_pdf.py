"""A PDF paper read as a Sciribe paper (PLAN.md §7, Phase 11).

A PDF keeps only where each letter is printed, its font and its size, so the paper is
read by its look: the letters made lines, the lines put in reading order (columns),
the page headers, footers, numbers and arXiv's stamp left out, then each line taken as
a title, heading, paragraph line, caption, equation, table row, footnote or reference
entry. Figures, tables and displayed equations are cut from the page as pictures with
a comment to check them (the user, 2026-12-23); the opening part (title, authors,
abstract) goes to the AI when one is set up. A PDF Sciribe made (Producer "Sciribe")
gives its title and authors from its properties and its notes back as comments.
"""

from __future__ import annotations

import ctypes
import re
import statistics
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from sciribe.core.document.images import ImageRefused, figure_key, new_asset
from sciribe.core.document.model import (
    Author,
    Block,
    Comment,
    Document,
    Reply,
    Span,
)
from sciribe.core.latex.templates import TEMPLATES, built_fields, paper_template
from sciribe.core.template_import.extracted import Extracted, FileProblem, closest_builtin
from sciribe.core.text import tx

from .import_base import IMPORT_AUTHOR, Check, Imported, ImportProblem, PlainReference, now
from .import_word import CAPTION_START, EMAIL, HEADING_NUMBER, REFERENCES_HEADINGS, _entry
from .pdf_pictures import cut

_MATH_FONT = re.compile(
    r"cmmi|cmsy|cmex|msbm|msam|math|symbol|eufm|rsfs|esint|cmbsy|cmmib|stixtwomath"
    r"|stixgeneral-italic|txsy|pxsy|txmi|pxmi|mt-extra|mtextra|euclid",
    re.I,
)
_BOLD_FONT = re.compile(r"bold|black|heavy|semibold|demi|cmbx|medi\b|-medi|\.b\b|,bold", re.I)
_ITALIC_FONT = re.compile(r"italic|oblique|cmti|cmsl|-ital|reguital|\bit\b|-it\b", re.I)
_MATH_CHARS = set("=+−×·∑∏∫√≤≥≈∈∉∂∇∞±∓⊂⊆∪∩→←↦⇒⇔∀∃αβγδεζηθικλμνξπρστυφχψωΓΔΘΛΞΠΣΦΨΩ‖")
_LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl", "ﬅ": "st", "ﬆ": "st"}
_ORGANISATION = re.compile(
    r"univ|institut|college|school|department|dept\.?|lab\b|laborator|research|google|"
    r"microsoft|meta\b|facebook|openai|deepmind|amazon|ibm\b|inc\.?$|ltd|gmbh|centre|center|"
    r"academy|hospital|faculty|corporation|company|\bAI\b",
    re.I,
)
_NUMBER_ONLY = re.compile(r"^\(\s*\d+(?:\.\d+)?[a-z]?\s*\)$")
_EQUATION_NUMBER = re.compile(r"\(\s*\d+(?:\.\d+)?[a-z]?\s*\)\s*$")
ABSTRACT_LINE = re.compile(r"^\s*(abstract|summary)\b\s*[—–:.\-]?\s*", re.I)
KEYWORDS_LINE = re.compile(r"^\s*(keywords|key words|index terms)\b\s*[—–:.\-]?\s*", re.I)
_ARXIV_STAMP = re.compile(r"arXiv:\d{4}\.\d{4,5}(v\d+)?", re.I)
_PAGE_NUMBER = re.compile(r"^\s*(?:page\s+)?\d{1,4}(?:\s*(?:of|/)\s*\d{1,4})?\s*$", re.I)


# ------------------------------------------------------------------ letters and lines
@dataclass
class Char:
    ch: str
    left: float
    top: float  # from the page's top
    right: float
    bottom: float
    size: float
    bold: bool
    italic: bool
    math: bool


@dataclass
class Line:
    page: int  # from 1
    chars: list[Char]
    left: float = 0.0
    top: float = 0.0
    right: float = 0.0
    bottom: float = 0.0
    size: float = 0.0
    column: int = -1  # 0, 1, or -1 across the page
    used: bool = False
    kind: str = ""

    def finish(self) -> Line:
        real = [c for c in self.chars if not c.ch.isspace()] or self.chars
        self.left = min(c.left for c in real)
        self.right = max(c.right for c in real)
        self.top = min(c.top for c in real)
        self.bottom = max(c.bottom for c in real)
        self.size = statistics.median(c.size for c in real)
        return self

    @property
    def text(self) -> str:
        return "".join(c.ch for c in self.chars).strip()

    @property
    def height(self) -> float:
        return self.bottom - self.top

    def share(self, test) -> float:
        real = [c for c in self.chars if not c.ch.isspace()]
        return sum(1 for c in real if test(c)) / len(real) if real else 0.0

    @property
    def bold(self) -> float:
        return self.share(lambda c: c.bold)

    @property
    def italic_share(self) -> float:
        return self.share(lambda c: c.italic)

    @property
    def maths(self) -> float:
        return self.share(lambda c: c.math or c.ch in _MATH_CHARS)


@dataclass
class Page:
    number: int
    width: float
    height: float
    lines: list[Line] = field(default_factory=list)
    graphics: list[tuple[float, float, float, float]] = field(default_factory=list)
    two_columns: bool = False
    middle: float = 0.0
    scanned: bool = False  # a page picture with a recognised text layer over it
    unmapped: int = 0  # characters whose font doesn't say which letter they are


def _font(raw, i: int, buffer, flags) -> str:
    n = pdfium_c.FPDFText_GetFontInfo(raw, i, buffer, len(buffer), ctypes.byref(flags))
    return buffer.raw[: max(0, n - 1)].decode("latin-1", "replace") if n else ""


def _read_page(pdf, n: int, dropped: Counter) -> Page:
    page = pdf[n]
    width, height = page.get_size()
    out = Page(n + 1, width, height)
    text = page.get_textpage()
    raw = text.raw
    buffer = ctypes.create_string_buffer(256)
    flags = ctypes.c_int()
    matrix = pdfium_c.FS_MATRIX()
    fonts: dict[tuple, tuple[bool, bool, bool]] = {}
    chars: list[Char] = []
    for i in range(text.count_chars()):
        code = pdfium_c.FPDFText_GetUnicode(raw, i)
        ch = chr(code) if code else ""
        if not code and pdfium_c.FPDFText_IsGenerated(raw, i) != 1:
            out.unmapped += 1  # a drawn letter with no Unicode: an old font
        if ch in "\x02\xad" or (ch and pdfium_c.FPDFText_IsHyphen(raw, i) == 1):
            ch = "-"  # a word broken at the line's end
        if not ch or ch in "\r\n\ufffe":
            chars.append(Char("\n", 0, 0, 0, 0, 0, False, False, False))
            continue
        if abs(pdfium_c.FPDFText_GetCharAngle(raw, i)) > 0.05:
            dropped["rotated text (arXiv's stamp)"] += 1
            continue
        _, bottom, _, top = text.get_charbox(i)
        left, _, right, _ = text.get_charbox(i, loose=True)  # the letter's advance
        size = pdfium_c.FPDFText_GetFontSize(raw, i)
        if pdfium_c.FPDFText_GetMatrix(raw, i, ctypes.byref(matrix)):
            scale = (matrix.c**2 + matrix.d**2) ** 0.5  # the text matrix's height
            size *= scale if scale > 1e-3 else 1
        weight = pdfium_c.FPDFText_GetFontWeight(raw, i)
        name = _font(raw, i, buffer, flags)
        key = (name, weight)
        if key not in fonts:
            fonts[key] = (
                weight >= 600 or bool(_BOLD_FONT.search(name)),
                bool(_ITALIC_FONT.search(name)) or bool(flags.value & 64),
                bool(_MATH_FONT.search(name)),
            )
        bold, italic, math = fonts[key]
        ch = _LIGATURES.get(ch, ch)
        if ch.isspace() and pdfium_c.FPDFText_IsGenerated(raw, i) == 1:
            ch = " "
        chars.append(Char(ch, left, height - top, right, height - bottom, size, bold, italic, math))
    text.close()
    out.lines = _lines(chars, n + 1)
    out.graphics = _graphics(page, height)
    # A scan with a text layer: a picture of the whole page under the text. The picture
    # isn't a figure; the text is read as text, figures cut from the page by their captions.
    whole = _page_pictures(page, width, height)
    if whole and out.lines:
        out.scanned = True
        out.graphics = [
            g for g in out.graphics
            if not any(abs(g[0] - w[0]) < 2 and abs(g[1] - w[1]) < 2 for w in whole)
        ]  # fmt: skip
    page.close()
    return out


def _lines(chars: list[Char], page: int) -> list[Line]:
    """The letters, in the PDF's order, made lines: a new line where the next letter
    isn't on the same baseline, goes back, or jumps far."""
    lines: list[Line] = []
    current: list[Char] = []

    def close() -> None:
        nonlocal current
        while current and current[-1].ch.isspace():
            current.pop()
        if any(not c.ch.isspace() for c in current):
            lines.append(Line(page, current).finish())
        current = []

    last: Char | None = None
    for c in chars:
        if c.ch == "\n":
            close()
            last = None
            continue
        if c.ch.isspace():
            if current:
                current.append(c)
            continue
        if last is not None:
            size = max(last.size, c.size, 1.0)
            same_line = (
                abs(c.bottom - last.bottom) < 0.45 * size
                or (c.size < 0.85 * last.size and last.top - 0.3 * size < c.bottom < last.bottom)
                or (last.size < 0.85 * c.size and c.top - 0.3 * size < last.bottom < c.bottom)
            )
            gap = c.left - last.right
            if not same_line or gap < -size or gap > 2.5 * size:
                close()
            elif gap > 0.15 * size and current and not current[-1].ch.isspace():
                wide = "   " if gap > 0.9 * size else " "  # names set apart on one line
                current.append(Char(wide, last.right, c.top, c.left, c.bottom, c.size,
                                    False, False, False))  # fmt: skip
            elif gap > 0.9 * size and current and current[-1].ch == " ":
                current[-1].ch = "   "
        current.append(c)
        last = c
    close()
    return _join_fragments(lines)


def _join_fragments(lines: list[Line]) -> list[Line]:
    """Pieces of one printed line the PDF wrote apart (a citation, a footnote mark)
    joined again when they touch."""
    out: list[Line] = []
    for line in lines:
        prev = out[-1] if out else None
        if (
            prev is not None
            and abs(prev.bottom - line.bottom) < 0.35 * max(prev.size, 1)
            and -0.5 < line.left - prev.right < 0.6 * max(prev.size, 1)
        ):
            gap = Char(" ", prev.right, line.top, line.left, line.bottom, line.size,
                       False, False, False)  # fmt: skip
            prev.chars += ([gap] if line.left - prev.right > 0.15 * prev.size else []) + line.chars
            prev.finish()
            continue
        out.append(line)
    return out


def _graphics(page, height: float) -> list[tuple[float, float, float, float]]:
    """Where pictures and drawings are on the page (left, top, right, bottom)."""
    boxes = []
    try:
        kinds = (pdfium_c.FPDF_PAGEOBJ_IMAGE, pdfium_c.FPDF_PAGEOBJ_PATH,
                 pdfium_c.FPDF_PAGEOBJ_FORM)  # fmt: skip
        objects = page.get_objects(max_depth=1)
        for obj in objects:
            if obj.type not in kinds:
                continue
            left, bottom, right, top = obj.get_bounds()
            if right - left < 1 and top - bottom < 1:
                continue
            boxes.append((left, height - top, right, height - bottom))
    except Exception:  # noqa: BLE001 - a page whose objects pdfium can't list
        return []
    return boxes


def _page_pictures(page, width: float, height: float) -> list[tuple[float, float, float, float]]:
    """Pictures covering most of the page (a scanned page), measured inside the page."""
    found = []
    try:
        for obj in page.get_objects(max_depth=2):
            if obj.type != pdfium_c.FPDF_PAGEOBJ_IMAGE:
                continue
            left, bottom, right, top = obj.get_bounds()
            inside_w = min(right, width) - max(left, 0)
            inside_h = min(top, height) - max(bottom, 0)
            if inside_w > 0 and inside_h > 0 and inside_w * inside_h >= 0.7 * width * height:
                found.append((left, height - top, right, height - bottom))
    except Exception:  # noqa: BLE001 - a page whose objects pdfium can't list
        return []
    return found


# ------------------------------------------------------------------ the page's order
def _columns(page: Page, body: float) -> None:
    lines = [ln for ln in page.lines if abs(ln.size - body) < 1.2 and len(ln.text) > 15]
    if len(lines) < 10:  # a page of smaller print (the references)
        lines = [ln for ln in page.lines if len(ln.text) > 15]
    middle = page.width / 2
    if lines:
        left = sum(1 for ln in lines if ln.right < middle + 6)
        right = sum(1 for ln in lines if ln.left > middle - 6)
        page.two_columns = left > 0.25 * len(lines) and right > 0.25 * len(lines)
    if page.two_columns:
        rights = [round(ln.left) for ln in lines if ln.left > middle - 6]
        page.middle = Counter(rights).most_common(1)[0][0] - 3 if rights else middle


def _assign_columns(page: Page) -> None:
    for ln in page.lines:
        if not page.two_columns:
            ln.column = 0
        elif ln.right <= page.middle + 4:
            ln.column = 0
        elif ln.left >= page.middle - 4:
            ln.column = 1
        else:
            ln.column = -1


def _reading_order(page: Page) -> list[Line]:
    """Lines across the page in order; between them, the left column, then the right."""
    out: list[Line] = []
    band: list[Line] = []
    for ln in sorted(page.lines, key=lambda x: (x.top, x.left)):
        if ln.column == -1:
            out += sorted(band, key=lambda x: (x.column, x.top, x.left))
            band = []
            out.append(ln)
        else:
            band.append(ln)
    out += sorted(band, key=lambda x: (x.column, x.top, x.left))
    return out


def _furniture(pages: list[Page], dropped: Counter) -> None:
    """Running heads, footers and page numbers: lines at a page's top or bottom whose
    text (numbers aside) comes back on other pages, or that are only a number."""

    def shape(text: str) -> str:
        return re.sub(r"\d+", "#", text.lower()).strip()

    seen: Counter = Counter()
    for page in pages:
        for ln in page.lines:
            if ln.top < page.height * 0.09 or ln.bottom > page.height * 0.91:
                seen[shape(ln.text)] += 1
    repeated = max(2, len(pages) // 3)
    for page in pages:
        keep = []
        for ln in page.lines:
            edge = ln.top < page.height * 0.09 or ln.bottom > page.height * 0.91
            if edge and (_PAGE_NUMBER.match(ln.text) or seen[shape(ln.text)] >= repeated):
                dropped["page headers, footers and numbers"] += 1
                continue
            if _ARXIV_STAMP.search(ln.text) and len(ln.text) < 80:
                dropped["rotated text (arXiv's stamp)"] += 1
                continue
            keep.append(ln)
        page.lines = keep


# ------------------------------------------------------------------ the reader
class PdfPaper:
    def __init__(self, path: Path, document: Document) -> None:
        self.path = path
        self.doc = document
        self.imported = Imported(document, "pdf", path.name)
        self.dropped: Counter = Counter()
        try:
            self.pdf = pdfium.PdfDocument(str(path))
        except pdfium.PdfiumError as exc:
            raise ImportProblem(tx("import.the_pdf_can_t_be")) from exc
        self.meta = {}
        try:
            self.meta = self.pdf.get_metadata_dict()
        except Exception:  # noqa: BLE001
            self.meta = {}
        self.taken_keys: set[str] = set()

    def read(self) -> Imported:
        pages = [_read_page(self.pdf, n, self.dropped) for n in range(len(self.pdf))]
        if sum(len(p.lines) for p in pages) < 5:
            raise ImportProblem(tx("import.the_pdf_has_no_text"))
        self._say_text_quality(pages)
        sizes: Counter = Counter()
        for page in pages:
            for ln in page.lines:
                sizes[round(ln.size * 2) / 2] += len(ln.text)
        self.body = sizes.most_common(1)[0][0]
        for page in pages:
            _columns(page, self.body)
        # The paper's columns, not each page's: a page of figures keeps them.
        two = [p for p in pages if p.two_columns]
        if len(two) * 2 >= len(pages):
            middle = statistics.median(p.middle for p in two)
            for page in pages:
                page.two_columns, page.middle = True, middle
        for page in pages:
            _assign_columns(page)
        _furniture(pages, self.dropped)
        ordered = [ln for page in pages for ln in _reading_order(page)]
        self.pages = {p.number: p for p in pages}
        self.leading = self._leading(ordered)
        front_lines, ordered = self._split_front(ordered)
        self._pictures(pages)
        given, after = self._front_blocks(front_lines)
        blocks, references = self._blocks(ordered)
        self.doc.blocks = blocks
        self._front(given, after)
        if references:
            self.imported.plain_references = references
            self.imported.numbered = any(r.label for r in references)
            self.imported.found["references"] = len(references)
            if not any(b.type == "references" for b in self.doc.blocks):
                heading = paper_template(self.doc).references_heading
                self.doc.blocks.append(Block("references", [Span(heading)]))
        refs = [b for b in self.doc.blocks if b.type == "references"]
        if refs:
            self.doc.blocks = [b for b in self.doc.blocks if b.type != "references"] + refs[:1]
        if self.made_by_sciribe:
            self._notes(pages)
        for what, n in self.dropped.items():
            self.imported.dropped.append(f"{what} ({n})" if n > 1 else what)
        self.pdf.close()
        return self.imported

    def _say_text_quality(self, pages: list[Page]) -> None:
        """A scan's recognised text, or text an old font doesn't spell: said in the
        report, the paper imported all the same."""
        scanned = sum(1 for p in pages if p.scanned)
        if scanned:
            self.imported.notes.append(
                tx("import.the_pdf_is_a_scan")
                + (f" ({scanned} of {len(pages)} pages)" if scanned < len(pages) else "")
                + ": the text is the scan's own recognition and can have mistakes; "
                "figures are cut from the page pictures."
            )
        share = _unreadable_share(pages)
        if share >= 0.05:
            self.imported.notes.append(tx("import.about_of_the_pdf_s", share=round(share * 100)))

    # .............................................................. page 1's top
    def _split_front(self, ordered: list[Line]) -> tuple[list[Line], list[Line]]:
        """The opening part's lines (title, authors, abstract): up to Introduction or
        the first numbered heading after the abstract; marked so nothing else takes
        them (an author grid isn't a table)."""
        end = None
        abstract_at = None
        for n, ln in enumerate(ordered):
            if ln.page > 2:
                break
            text = ln.text
            if abstract_at is None and ABSTRACT_LINE.match(text):
                abstract_at = n
            if re.match(r"^\s*(?:1\.?|I\.)?\s*introduction\b", text, re.I) and len(text) < 40:
                end = n
                break
            if (
                abstract_at is not None
                and n > abstract_at
                and HEADING_NUMBER.match(text)
                and (ln.bold > 0.8 or ln.size > self.body * 1.1)
                and len(text) < 80
            ):
                end = n
                break
        if end is None:
            end = self._front_end(ordered)
        if end is None:
            self._front_notes = []
            return [], ordered
        front = ordered[:end]
        notes = [ln for ln in front if self._front_note(ln)]
        for ln in front:
            ln.kind = "front"
        self._front_notes = notes
        return [ln for ln in front if ln not in notes], ordered[end:]

    def _front_end(self, ordered: list[Line]) -> int | None:
        """Without an abstract or an Introduction: the title (page 1's largest line)
        and the short lines after it, up to a numbered heading, a paragraph's line or a
        caption."""
        first = [n for n, ln in enumerate(ordered) if ln.page == 1]
        if not first:
            return None
        big = max(ordered[n].size for n in first)
        if big < self.body * 1.3:
            return None
        title = next(n for n in first if ordered[n].size >= big - 0.5)
        for n in first:
            if n <= title:
                continue
            ln = ordered[n]
            if ln.size >= big - 0.5:
                continue  # the title's next line
            if (
                HEADING_NUMBER.match(ln.text)
                or len(ln.text) > 60
                or CAPTION_START.match(ln.text)
                or n - title > 12
            ):
                return n
        return first[-1] + 1

    def _front_note(self, ln: Line) -> bool:
        """A footnote of the opening part (∗Equal contribution), or the venue's line
        at the page's foot."""
        page = self.pages[ln.page]
        return ln.size < self.body * 0.92 and ln.top > page.height * 0.7

    def _front_blocks(self, lines: list[Line]) -> tuple[list[Block], list[Block]]:
        """Title, author lines, abstract and keywords as blocks for _front; lines above
        the title (a licence note) after them."""
        if not lines:
            return [], []
        big = max(ln.size for ln in lines)
        title: list[Line] = []
        before: list[Line] = []
        rest: list[Line] = []
        for ln in lines:
            if not title:
                if ln.size >= big - 0.5:
                    title.append(ln)
                else:
                    before.append(ln)
            elif not rest and ln.size >= big - 0.5 and ln.top - title[-1].bottom < ln.size:
                title.append(ln)
            else:
                rest.append(ln)
        blocks = [Block("title", _spans(title))]
        abstract: list[Line] = []
        authors: dict[tuple[int, int], list[Line]] = {}
        keywords: list[Line] = []
        for ln in rest:
            if abstract or ABSTRACT_LINE.match(ln.text):
                if KEYWORDS_LINE.match(ln.text) or keywords:
                    keywords.append(ln)
                else:
                    abstract.append(ln)
            else:
                authors.setdefault((ln.page, round(ln.bottom / 2)), []).append(ln)
        for row in authors.values():
            text = "   ".join(x.text for x in sorted(row, key=lambda x: x.left))
            text = re.sub(r"(?<=[\w\-]) ?\. ?(?=[a-z]{2,}\b)", ".", text) if "@" in text else text
            blocks.append(Block("paragraph", [Span(text)]))
        if abstract:
            first = abstract[0]
            word = ABSTRACT_LINE.match(first.text)
            paragraphs: list[list[Line]] = []
            body = abstract[1:] if word and word.end() >= len(first.text.strip()) else abstract
            for ln in body:
                if paragraphs and not self._new_paragraph(paragraphs[-1][-1], ln, False):
                    paragraphs[-1].append(ln)
                else:
                    paragraphs.append([ln])
            for n, group in enumerate(paragraphs):
                spans = _spans(group)
                if n == 0 and body is not abstract:
                    spans = [Span("Abstract ")] + spans
                blocks.append(Block("paragraph", spans))
        if keywords:
            blocks.append(Block("paragraph", [Span(_join(keywords))]))
        after = [Block("paragraph", _spans(before))] if before else []
        for ln in self._front_notes:
            note = Block("paragraph", _spans([ln]))
            after.append(note)
            if re.match(r"^\s*(?:\d{1,2}|[*∗†‡§¶])", ln.text):
                self.imported.checks.append(
                    Check(
                        note.id,
                        tx("import.a_footnote_of_the_pdf"),
                    )  # fmt: skip
                )
        return blocks, after

    @property
    def made_by_sciribe(self) -> bool:
        return "sciribe" in (self.meta.get("Producer") or "").lower()

    def _leading(self, lines: list[Line]) -> float:
        steps = []
        for a, b in zip(lines, lines[1:], strict=False):
            if a.page == b.page and a.column == b.column and abs(a.size - self.body) < 0.6:
                step = b.bottom - a.bottom
                if 0.8 * self.body < step < 2.0 * self.body:
                    steps.append(round(step, 1))
        return Counter(steps).most_common(1)[0][0] if steps else self.body * 1.2

    # .............................................................. pictures
    def _pictures(self, pages: list[Page]) -> None:
        """Figures and tables (with their captions) and displayed equations marked, to
        be cut from the page."""
        for page in pages:
            lines = sorted(page.lines, key=lambda x: (x.top, x.left))
            # Text drawn inside a picture (a diagram's labels) is the picture's.
            for g in page.graphics:
                if (g[2] - g[0]) * (g[3] - g[1]) < 3000 or g[3] - g[1] < 25 or g[2] - g[0] < 25:
                    continue
                for ln in lines:
                    if (
                        not ln.kind
                        and ln.left >= g[0] - 2
                        and ln.right <= g[2] + 2
                        and ln.top >= g[1] - 2
                        and ln.bottom <= g[3] + 2
                        and not CAPTION_START.match(ln.text)
                    ):
                        ln.kind = "figure text"
            for ln in lines:
                if ln.used or ln.kind:
                    continue
                m = CAPTION_START.match(ln.text)
                if (
                    m
                    and len(ln.text) > m.end()
                    and (re.search(r"[.:—–|]\s*$", m.group(0)) or ln.chars[0].bold)
                ):
                    ln.kind = "caption"
            for ln in lines:
                if ln.kind != "caption":
                    continue
                kind = "table" if ln.text.lower().startswith("tab") else "figure"
                ln.region = self._region(page, ln, kind)  # type: ignore[attr-defined]
            for ln in lines:
                if ln.kind or ln.used or not _NUMBER_ONLY.match(ln.text):
                    continue
                left, right = self._column_edges(page, ln)
                if ln.right < right - 2 * self.body:
                    continue
                # An equation's number printed apart: the pieces beside it are the equation.
                centre = (ln.top + ln.bottom) / 2
                ln.kind = "equation"
                for x in lines:
                    if x.kind or x.used or x.column != ln.column:
                        continue
                    if abs((x.top + x.bottom) / 2 - centre) < 1.6 * self.body and (
                        x.right - x.left < 0.8 * (right - left)
                    ):
                        x.kind = "equation"
            for ln in lines:
                if ln.kind or ln.used:
                    continue
                if self._equation_line(page, ln):
                    ln.kind = "equation"
            self._uncaptioned(page, lines)
            self._table_rows(page, lines)

    def _equation_line(self, page: Page, ln: Line) -> bool:
        if len(ln.text) < 2:
            return False
        maths = ln.maths
        numbered = bool(_EQUATION_NUMBER.search(ln.text))
        left, right = self._column_edges(page, ln)
        centred = ln.left > left + 2 * self.body and ln.right < right - (
            0 if numbered else 2 * self.body
        )
        words = re.findall(r"[A-Za-z]{4,}", ln.text)
        if maths >= 0.5 and (centred or numbered) and len(words) <= 3:
            return True
        if centred and "=" in ln.text and len(ln.text) < 90 and len(words) <= 3:
            return not ln.text.rstrip().endswith(".")
        return numbered and maths >= 0.25 and centred and len(words) <= 4

    def _column_edges(self, page: Page, ln: Line) -> tuple[float, float]:
        same = [x for x in page.lines if x.column == ln.column and len(x.text) > 30]
        if not same:
            return 0.0, page.width
        lefts = Counter(round(x.left) for x in same).most_common(1)[0][0]
        rights = Counter(round(x.right) for x in same).most_common(1)[0][0]
        return float(lefts), float(rights)

    def _region(self, page: Page, caption: Line, kind: str):
        """The part of the page a figure (above its caption) or a table (below its
        caption, or above when nothing is below) takes; the lines inside it used."""
        left, right = (0.0, page.width)
        if page.two_columns and caption.column == 0:
            right = page.middle
        elif page.two_columns and caption.column == 1:
            left = page.middle

        def wide_body(x: Line) -> bool:
            col_left, col_right = self._column_edges(page, x)
            return (
                abs(x.size - self.body) < 0.6
                and x.right - x.left > 0.75 * (col_right - col_left)
                and x.maths < 0.3
                and x.kind in ("", "front")
                and "   " not in x.text  # a table's row has its columns apart
                and len(re.findall(r"[A-Za-z]{2,}", x.text)) >= 5
            )

        inside = [x for x in page.lines if x is not caption and x.right > left and x.left < right]
        if kind == "figure":
            above = [x for x in inside if x.bottom <= caption.top + 1]
            stop = max((x.bottom for x in above if wide_body(x)), default=page.height * 0.06)
            top, bottom = stop, caption.top
        else:
            below = [x for x in inside if x.top >= caption.bottom - 1]
            stop = min((x.top for x in below if wide_body(x)), default=page.height * 0.94)
            above = [x for x in inside if x.bottom <= caption.top + 1]
            start = max((x.bottom for x in above if wide_body(x)), default=page.height * 0.06)
            # The side with the table's rows: Table 1 above its table, or below it.
            rows_below = sum(1 for x in below if x.top < stop and _tabular(x))
            rows_above = sum(1 for x in above if x.bottom > start and _tabular(x))
            if rows_below >= rows_above and stop - caption.bottom >= 20:
                top, bottom = caption.bottom, stop
            else:
                top, bottom = start, caption.top
        drawn = [
            g for g in page.graphics
            if g[2] > left and g[0] < right and g[1] >= top - 2 and g[3] <= bottom + 2
        ]  # fmt: skip
        solid = [g for g in drawn if g[3] - g[1] > 3 and g[2] - g[0] > 3]  # not rules
        if solid and kind == "figure":
            top = min(g[1] for g in solid)  # the drawing's top, not the text above it
        if drawn:
            g_left = min(g[0] for g in drawn)
            g_right = max(g[2] for g in drawn)
            left, right = (
                max(left, min(g_left, caption.left)),
                min(right, max(g_right, caption.right)),
            )
        if bottom - top < 12:
            return None
        for x in inside:
            if x.top >= top - 1 and x.bottom <= bottom + 1:
                x.used = True
        # The cut adds 5 pt around: not into the caption.
        if abs(bottom - caption.top) < 0.5:
            bottom -= 5
        if abs(top - caption.bottom) < 0.5:
            top += 5
        return (page.number, top, bottom, left, right)

    def _uncaptioned(self, page: Page, lines: list[Line]) -> None:
        """A drawing with text in it that no caption took: one picture, placed where
        its first text is."""
        for g in page.graphics:
            inside = [
                ln for ln in lines
                if ln.kind == "figure text" and not ln.used
                and ln.left >= g[0] - 2 and ln.right <= g[2] + 2
                and ln.top >= g[1] - 2 and ln.bottom <= g[3] + 2
            ]  # fmt: skip
            if not inside:
                continue
            inside[0].region = (page.number, g[1], g[3], g[0], g[2])  # type: ignore[attr-defined]
            for ln in inside[1:]:
                ln.used = True

    def _cut_picture(self, region) -> Block | None:
        page, top, bottom, left, right = region
        made = self._cut(page, top, bottom, left, right, f"figure-{page}.png")
        if not made:
            return None
        asset, width = made
        block = Block("image", [], asset=f"{asset.id}/{asset.name}", width=width)
        block.key = figure_key(f"figure {page}", self.taken_keys)
        self.taken_keys.add(block.key)
        self.imported.found["figures"] += 1
        self.imported.checks.append(
            Check(
                block.id,
                tx("import.a_picture_without_a_caption"),
            )  # fmt: skip
        )
        return block

    def _table_rows(self, page: Page, lines: list[Line]) -> None:
        """Rows of a table without a caption: several pieces on one baseline, line
        after line, kept as one picture."""
        rows: dict[int, list[Line]] = {}
        for ln in lines:
            if ln.used or ln.kind:
                continue
            rows.setdefault(round(ln.bottom), []).append(ln)
        tabular = {k for k, v in rows.items() if len({x.column for x in v}) == 1 and len(v) >= 3}
        for k in tabular:
            for ln in rows[k]:
                ln.kind = "table row"

    # .............................................................. blocks
    def _blocks(self, lines: list[Line]) -> tuple[list[Block], list[PlainReference]]:
        blocks: list[Block] = []
        references: list[PlainReference] = []
        in_references = False
        paragraph: list[Line] = []
        heading_sizes = sorted(
            {round(ln.size) for ln in lines if ln.size > self.body * 1.12}, reverse=True
        )
        found = self.imported.found
        pending_rows: list[Line] = []
        notes: list[Line] = []

        def flush() -> None:
            nonlocal paragraph
            if paragraph:
                if in_references:
                    references.extend(self._entries(paragraph))
                else:
                    blocks.append(Block("paragraph", _spans(paragraph)))
                    found["paragraph"] += 1
            paragraph = []

        def flush_rows() -> None:
            nonlocal pending_rows
            if pending_rows:
                block = self._cut_block(pending_rows, "table")
                if block is not None:
                    blocks.append(block)
            pending_rows = []

        previous: Line | None = None
        for ln in lines:
            if ln.used:
                continue
            if ln.kind == "figure text":
                region = getattr(ln, "region", None)
                if region is not None:  # a picture without a caption
                    flush()
                    block = self._cut_picture(region)
                    if block is not None:
                        blocks.append(block)
                continue
            text = ln.text
            if ln.kind == "table row":
                flush()
                if pending_rows and (
                    pending_rows[-1].page != ln.page
                    or ln.top - pending_rows[-1].bottom > 2.5 * self.body
                ):
                    flush_rows()  # fmt: skip
                pending_rows.append(ln)
                continue
            flush_rows()
            if ln.kind == "caption":
                flush()
                blocks.append(self._caption_block(ln))
                previous = None
                continue
            if ln.kind == "equation":
                flush()
                if blocks and blocks[-1].type == "image" and getattr(blocks[-1], "_eq", None):
                    last = blocks[-1]._eq  # type: ignore[attr-defined]
                    if last[-1].page == ln.page and ln.top - last[-1].bottom < 1.2 * self.body:
                        last.append(ln)
                        continue
                block = Block("image", [])
                block._eq = [ln]  # type: ignore[attr-defined]
                blocks.append(block)
                previous = None
                continue
            if self._footnote(ln):
                notes.append(ln)
                continue
            level = self._heading(ln, heading_sizes)
            if level:
                flush()
                if (
                    blocks
                    and blocks[-1].type == "heading"
                    and previous is not None
                    and previous.page == ln.page
                    and ln.top - previous.bottom < 0.8 * ln.size
                    and abs(previous.size - ln.size) < 0.5
                ):
                    blocks[-1].spans = blocks[-1].spans + [Span(" ")] + _spans([ln])
                    previous = ln
                    continue
                if REFERENCES_HEADINGS.match(text):
                    in_references = True
                    blocks.append(Block("references", [Span(_unnumbered(text))]))
                    previous = None
                    continue
                if in_references and level:
                    in_references = False  # an appendix after the references
                spans = _spans([ln])
                m = HEADING_NUMBER.match("".join(s.text for s in spans))
                if m:
                    spans = _drop(spans, m.end())
                blocks.append(Block("heading", [s for s in spans if s.text], level=level))
                found["heading"] += 1
                previous = ln
                continue
            if paragraph and self._new_paragraph(paragraph[-1], ln, in_references):
                flush()
            paragraph.append(ln)
            previous = ln
        flush()
        flush_rows()
        for block in blocks:
            eq = getattr(block, "_eq", None)
            if eq:
                self._equation_picture(block, eq)
        for note in notes:
            block = Block("paragraph", _spans([note]))
            blocks.append(block)
            self.imported.checks.append(
                Check(
                    block.id,
                    tx("import.a_footnote_on_page_of", page=note.page),
                )  # fmt: skip
            )
            found["footnotes"] += 1
        blocks = [b for b in blocks if not (b.type == "image" and not b.asset)]
        return self._attach_captions(blocks), references

    def _footnote(self, ln: Line) -> bool:
        page = self.pages[ln.page]
        return (
            ln.size < self.body * 0.93
            and ln.top > page.height * 0.6
            and bool(re.match(r"^\s*(?:\d{1,2}|[*∗†‡§¶])\s*\S", ln.text))
            and not CAPTION_START.match(ln.text)
        )

    def _heading(self, ln: Line, sizes: list[int]) -> int:
        text = ln.text
        words = text.split()
        if not words or len(words) > 16 or len(text) < 2:
            return 0
        if REFERENCES_HEADINGS.match(text) and (ln.bold > 0.5 or ln.size > self.body * 1.05
                                                or text.isupper()):  # fmt: skip
            return 1
        numbered = HEADING_NUMBER.match(text)
        if ln.size > self.body * 1.12 and round(ln.size) in sizes:
            if text.rstrip().endswith((".", ",")) and not numbered and len(words) > 6:
                return 0
            return min(3, sizes.index(round(ln.size)) + 1) if not numbered else _depth(numbered)
        if ln.bold > 0.85 and abs(ln.size - self.body) < 1.2:
            if text.rstrip()[-1:] in ".:," and not numbered:
                return 0  # a run-in heading: part of its paragraph
            if numbered:
                return min(3, _depth(numbered) + (1 if sizes else 0))
            return 0 if len(words) > 8 else min(3, len(sizes) + 1 if sizes else 2)
        if numbered and text.isupper() and len(words) <= 8:
            return 1  # IEEE: I. INTRODUCTION
        if re.match(r"^[A-Z]\.\s+[A-Z]", text) and ln.italic_share > 0.7 and len(words) <= 10:
            return 2  # IEEE: A. Subsection, in italics
        return 0

    def _new_paragraph(self, prev: Line, ln: Line, in_references: bool) -> bool:
        if prev.page != ln.page or prev.column != ln.column:
            return prev.text.rstrip()[-1:] in ".!?" and _short(prev, self)
        gap = ln.bottom - prev.bottom
        if (ln.size < self.body * 0.85 or prev.size < self.body * 0.85) and abs(
            gap
        ) < self.leading * 1.3:
            return False  # a fraction's or a symbol's pieces within the text
        if gap > self.leading * 1.45 or gap < -2:
            return True
        left, right = self._column_edges(self.pages[ln.page], ln)
        if in_references:
            if re.match(r"^\s*(\[\d+\]|\d{1,3}\.\s)", ln.text):
                return True
            return ln.left < prev.left - 3 and not re.match(r"^\s*\[", prev.text)
        if ln.left - left > 0.7 * self.body and ln.left - prev.left > 0.7 * self.body:
            return True  # its first line indented
        if prev.right < right - 3 * self.body and prev.text.rstrip()[-1:] in ".!?:":
            return True  # the last one ended short
        return False

    def _entries(self, lines: list[Line]) -> list[PlainReference]:
        text = _join(lines)
        text = re.sub(r"\s+", " ", text).strip()
        if not text:
            return []
        parts = re.split(r"\s(?=\[\d+\]\s)", text)
        return [_entry(p.strip()) for p in parts if len(p.strip()) > 8]

    # .............................................................. cut pictures
    def _cut(self, page: int, top: float, bottom: float, left: float, right: float, name: str):
        picture = cut(self.path, page, top, bottom, left, right)
        if picture is None:
            return None
        try:
            asset = new_asset(picture.png, name)
        except ImageRefused:
            return None
        self.doc.assets[asset.id] = asset
        page_width = self.pages[page].width
        width = (right - left) / (page_width * (0.42 if self.pages[page].two_columns else 0.75))
        return asset, (100 if width > 0.8 else 75 if width > 0.6 else 50)

    def _caption_block(self, caption: Line) -> Block:
        kind = "table" if caption.text.lower().startswith("tab") else "image"
        spans = _spans([caption] + self._caption_rest(caption))
        m = CAPTION_START.match("".join(s.text for s in spans))
        spans = _drop(spans, m.end()) if m else spans
        block = Block("image", [s for s in spans if s.text])
        region = getattr(caption, "region", None)
        if region is not None:
            page, top, bottom, left, right = region
            made = self._cut(page, top, bottom, left, right, f"{kind}-{page}.png")
            if made:
                asset, width = made
                block.asset = f"{asset.id}/{asset.name}"
                block.width = width
                block.wide = self.pages[page].two_columns and caption.column == -1
        text = "".join(s.text for s in block.spans)
        key = figure_key(text, self.taken_keys)
        if kind == "table":
            key = key.replace("fig:", "tab:", 1)
        block.key = key
        self.taken_keys.add(key)
        if block.asset:
            self.imported.found["tables as pictures" if kind == "table" else "figures"] += 1
            if kind == "table":
                self.imported.checks.append(
                    Check(
                        block.id,
                        tx("import.this_table_is_a_picture"),
                    )  # fmt: skip
                )
        else:
            self.imported.checks.append(Check(block.id, tx("import.the_picture_for_this_caption")))
        return block

    def _caption_rest(self, caption: Line) -> list[Line]:
        """A caption's following lines: close below it, not yet used, same size."""
        page = self.pages[caption.page]
        out: list[Line] = []
        last = caption
        for ln in sorted(page.lines, key=lambda x: x.top):
            if ln is caption or ln.used or ln.kind:
                continue
            if (
                ln.column == caption.column
                and 0 <= ln.top - last.bottom < 0.8 * caption.size
                and abs(ln.size - caption.size) < 0.6
            ):
                out.append(ln)
                ln.used = True
                last = ln
        return out

    def _cut_block(self, rows: list[Line], kind: str) -> Block | None:
        page = rows[0].page
        top = min(r.top for r in rows)
        bottom = max(r.bottom for r in rows)
        left = min(r.left for r in rows)
        right = max(r.right for r in rows)
        made = self._cut(page, top, bottom, left, right, f"{kind}-{page}.png")
        if not made:
            return None
        asset, width = made
        block = Block("image", [], asset=f"{asset.id}/{asset.name}", width=width)
        block.key = figure_key(f"table {page}", self.taken_keys).replace("fig:", "tab:", 1)
        self.taken_keys.add(block.key)
        self.imported.found["tables as pictures"] += 1
        self.imported.checks.append(
            Check(
                block.id,
                tx("import.this_looks_like_a_table"),
            )  # fmt: skip
        )
        return block

    def _equation_picture(self, block: Block, lines: list[Line]) -> None:
        page = lines[0].page
        top = min(x.top for x in lines) - 2
        bottom = max(x.bottom for x in lines) + 2
        p = self.pages[page]
        left, right = self._column_edges(p, lines[0])
        made = self._cut(page, top, bottom, left, right, f"equation-{page}.png")
        if not made:
            return
        asset, _ = made
        block.asset = f"{asset.id}/{asset.name}"
        block.width = 100
        block.key = figure_key(f"equation {page}", self.taken_keys).replace("fig:", "eq:", 1)
        self.taken_keys.add(block.key)
        block.equation_text = " ".join(x.text for x in lines)  # type: ignore[attr-defined]
        self.imported.found["equations as pictures"] += 1
        self.imported.checks.append(
            Check(
                block.id,
                tx("import.the_equation_just_after_this"),
            )  # fmt: skip
        )

    def _attach_captions(self, blocks: list[Block]) -> list[Block]:
        """A figure the PDF showed without its caption picked up is kept as it is."""
        return blocks

    # .............................................................. the opening part
    def _front(self, given: list[Block] | None = None, after: list[Block] | None = None) -> None:
        blocks = self.doc.blocks
        if given:
            front, rest = given, (after or []) + blocks
        else:
            first = next(
                (n for n, b in enumerate(blocks) if b.type in ("heading", "references")),
                len(blocks),
            )
            front, rest = blocks[:first], (after or []) + blocks[first:]
        template = paper_template(self.doc)
        fields = {f.key: f for f in built_fields(template)}
        lines = []
        for b in front:
            for spans in b.span_lists():
                line = "".join(s.text for s in spans if not s.latex).strip()
                if line:
                    lines.append(line)
        title_block = None
        if front:
            title_block = front[0]
            title_text = self.meta.get("Title") or ""
            if self.made_by_sciribe and title_text:
                title_block = Block("title", [Span(title_text)])
                front = [title_block] + [
                    b for b in front[1:] if "".join(s.text for s in b.spans) != title_text
                ]
            else:
                title_block.type = "title"
                title_block.spans = [s for s in title_block.spans if not s.script]
            self.imported.found["title"] = 1
        out: list[Block] = [title_block] if title_block else []
        authors_lines: list[Block] = []
        abstract: Block | None = None
        keywords: Block | None = None
        others: list[Block] = []
        for b in front[1:]:
            text = "".join(s.text for s in b.spans)
            if ABSTRACT_LINE.match(text) and abstract is None:
                spans = _drop(b.spans, ABSTRACT_LINE.match(text).end())
                label = fields["abstract"].label_text if "abstract" in fields else ""
                abstract = Block("abstract", paragraphs=[([Span(label, label=True)]
                                                          if label else []) + spans])  # fmt: skip
                continue
            if abstract is not None and b.type == "paragraph" and keywords is None:
                if KEYWORDS_LINE.match(text):
                    keywords = Block("keywords", [])
                    rest_text = text[KEYWORDS_LINE.match(text).end() :]
                    keywords.keywords = [k.strip(" .") for k in re.split(r"[,;·]", rest_text)
                                         if k.strip(" .")]  # fmt: skip
                    continue
                abstract.paragraphs.append(b.spans)
                continue
            if abstract is None and b.type == "paragraph":
                authors_lines.append(b)
                continue
            others.append(b)
        authors = self._authors(authors_lines)
        if authors is not None:
            out.append(authors)
        else:
            out += authors_lines  # as written, before the abstract; the AI reads them
        if abstract is not None:
            out.append(abstract)
            self.imported.found["abstract"] = 1
        if keywords is not None:
            label = fields["keywords"].label_text if "keywords" in fields else ""
            keywords.spans = [Span(label, label=True)] if label else []
            out.append(keywords)
            self.imported.found["keywords"] = len(keywords.keywords)
        out += others
        self.doc.blocks = out + rest
        self.imported.front_lines = lines
        self.imported.front_ids = [b.id for b in out]
        self.imported.front_sure = self.made_by_sciribe and bool(self.meta.get("Title"))
        self.imported.found["paragraph"] = sum(1 for b in self.doc.blocks if b.type == "paragraph")

    def _authors(self, lines: list[Block]) -> Block | None:
        from .import_word import _looks_like_names

        names: list[str] = []
        if self.made_by_sciribe and self.meta.get("Author"):
            names = [n.strip() for n in self.meta["Author"].split(",") if n.strip()]
        else:
            for b in lines[:3]:
                text = re.sub(r"[\d*†‡§¶∗]+", " ", "".join(s.text for s in b.spans))
                if EMAIL.search(text) or not _looks_like_names(text):
                    continue
                for part in re.split(r",|\band\b|&|;|\s{3,}", text):
                    part = " ".join(part.split())
                    if 2 <= len(part.split()) <= 5 and not _ORGANISATION.search(part):
                        names.append(part)
        if not names:
            return None
        block = Block("authors")
        emails = [e for b in lines for e in EMAIL.findall("".join(s.text for s in b.spans))]
        for n, name in enumerate(names):
            author = Author(name=name)
            if n < len(emails):
                author.email = emails[n]
            block.authors.append(author)
        self.imported.found["authors"] = len(block.authors)
        return block

    # .............................................................. Sciribe's notes
    def _notes(self, pages: list[Page]) -> None:
        """A Sciribe PDF's notes (its comments) back as comments on the block nearest."""
        from pypdf import PdfReader

        try:
            reader = PdfReader(self.path)
        except Exception:  # noqa: BLE001
            return
        time = now()
        for n, page in enumerate(reader.pages):
            for ref in page.get("/Annots") or []:
                note = ref.get_object()
                if note.get("/Subtype") != "/Text":
                    continue
                text = str(note.get("/Contents") or "")
                author = str(note.get("/T") or IMPORT_AUTHOR)
                words = ""
                m = re.match(r'On "(.*?)":\n', text, re.S)
                if m:
                    words, text = m.group(1), text[m.end() :]
                resolved = text.rstrip().endswith("[resolved]")
                text = text.rstrip().removesuffix("[resolved]").rstrip()
                parts = text.split("\n\n")
                comment = Comment(id=_new_comment_id(), author=author, time=time, text=parts[0],
                                  resolved=resolved)  # fmt: skip
                for part in parts[1:]:
                    who, _, said = part.partition(": ")
                    if said:
                        comment.replies.append(Reply(who, time, said))
                    else:
                        comment.text += "\n\n" + part
                self._place_comment(comment, words, n + 1)

    def _place_comment(self, comment: Comment, words: str, page: int) -> None:
        from sciribe.core.latex.comments import comment_text

        for block in self.doc.blocks:
            text = " ".join("".join(s.text for s in spans) for spans in block.span_lists())
            if words and words in text and comment_text(block, comment.id, words):
                self.doc.comments.append(comment)
                self.imported.found["comments"] += 1
                return
        self.imported.notes.append(
            tx("import.a_note_by_on_page", author=comment.author, page=page, text=comment.text[:60])
        )


def _new_comment_id() -> str:
    from sciribe.core.document.model import new_id

    return new_id("c")


def _unreadable_share(pages: list[Page]) -> float:
    """The share of the text that can't be right: letters with no Unicode, private-use
    or replacement characters, and, for text in the Latin alphabet, words with no vowel
    (a font whose letters were numbered its own way)."""
    letters = bad = 0
    latin_words = vowelless = 0
    for page in pages:
        bad += page.unmapped
        letters += page.unmapped
        for ln in page.lines:
            for ch in ln.text:
                if ch.isspace():
                    continue
                letters += 1
                if ch == "\ufffd" or unicodedata.category(ch) in ("Co", "Cn", "Cc"):
                    bad += 1
            for word in re.findall(r"\b[a-z]{4,}\b", ln.text):
                latin_words += 1
                if not re.search(r"[aeiouy]", word):
                    vowelless += 1
    share = bad / letters if letters else 0.0
    if latin_words >= 100:
        share = max(share, vowelless / latin_words - 0.02)  # a few odd words are fine
    return share


def _tabular(line: Line) -> bool:
    """A line that looks like a table's row: columns set apart, or mostly numbers."""
    text = line.text
    digits = sum(ch.isdigit() for ch in text)
    return "   " in text or digits > 0.3 * max(1, len(text.replace(" ", "")))


def _depth(m: re.Match[str]) -> int:
    number = m.group(0).strip().rstrip(".)")
    if re.fullmatch(r"[IVXLC]+", number):
        return 1
    if re.fullmatch(r"[A-Z]", number):
        return 2
    return min(3, number.count(".") + 1)


def _short(line: Line, paper: PdfPaper) -> bool:
    _, right = paper._column_edges(paper.pages[line.page], line)
    return line.right < right - 2 * paper.body


def _unnumbered(text: str) -> str:
    m = HEADING_NUMBER.match(text)
    return text[m.end() :].strip() if m else text.strip()


def _join(lines: list[Line]) -> str:
    """The lines' text as one, words broken at a line's end joined again."""
    out = ""
    for ln in lines:
        text = ln.text
        if out.endswith("-") and text[:1].islower() and out[-2:-1].isalpha():
            out = out[:-1] + text
        elif out:
            out += " " + text
        else:
            out = text
    return out


def _spans(lines: list[Line]) -> list[Span]:
    """The lines as spans: bold, italic, superscript runs kept; words broken at a
    line's end joined again."""
    out: list[Span] = []
    body = statistics.median(ln.size for ln in lines) if lines else 10.0
    for n, ln in enumerate(lines):
        chars = list(ln.chars)
        if n > 0:
            prev = out[-1].text if out else ""
            if prev.endswith("-") and ln.text[:1].islower() and prev[-2:-1].isalpha():
                out[-1] = out[-1].with_text(prev[:-1])
            elif prev and not prev.endswith(" "):
                out.append(Span(" "))
        baseline = statistics.median(c.bottom for c in chars if not c.ch.isspace()) if chars else 0
        for c in chars:
            script = None
            if not c.ch.isspace() and c.size < body * 0.8 and c.bottom < baseline - 0.2 * body:
                script = "super"
            elif not c.ch.isspace() and c.size < body * 0.8 and c.top > baseline - 0.6 * body:
                script = "sub" if c.math else None
            span = Span(c.ch, bold=c.bold and not c.math, italic=c.italic and not c.math,
                        script=script)  # fmt: skip
            if c.ch.isspace():
                span = Span(" ", bold=out[-1].bold if out else False,
                            italic=out[-1].italic if out else False)  # fmt: skip
            if out and out[-1].same_format(span) and not out[-1].latex:
                out[-1] = out[-1].with_text(out[-1].text + span.text)
            else:
                out.append(span)
    text = [s.with_text(re.sub(r" {2,}", " ", s.text)) for s in out]
    if text:
        text[0] = text[0].with_text(text[0].text.lstrip())
        text[-1] = text[-1].with_text(text[-1].text.rstrip())
    return [s for s in text if s.text]


def _drop(spans: list[Span], count: int) -> list[Span]:
    out: list[Span] = []
    for span in spans:
        if count <= 0:
            out.append(span)
            continue
        if len(span.text) <= count:
            count -= len(span.text)
            continue
        out.append(span.with_text(span.text[count:]))
        count = 0
    if out:
        out[0] = out[0].with_text(out[0].text.lstrip())
    return out


def read_pdf_paper(path: Path, document: Document) -> tuple[Imported, Extracted | None]:
    """A PDF paper read into `document`; the template its look suggests (or None)."""
    from sciribe.core.template_import.pdf import read_pdf

    found: Extracted | None = None
    try:
        found = read_pdf(path)
        if not found.base:
            found.base = closest_builtin(found)
    except FileProblem:
        found = None
    except Exception:  # noqa: BLE001 - the look is a guess; the text still comes in
        found = None
    if found is not None and found.base in TEMPLATES:
        document.template = found.base
    reader = PdfPaper(path, document)
    imported = reader.read()
    if reader.made_by_sciribe:
        imported.from_sciribe = True
    return imported, found


__all__ = ["read_pdf_paper", "PdfPaper"]
