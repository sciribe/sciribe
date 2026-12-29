"""The Word (.docx) export (PLAN.md §7.2, Phase 10 step 10c), written straight from the
paper's model with python-docx: no Pandoc, no compiling (Word lays out the pages).

- 10c-1 text: the template's page, columns and fonts; Word styles named after
  Sciribe's (Title, Heading 1–3, Abstract, Keywords, Caption, Quotation); the opening
  fields; formatting, links, lists, quotations, footnotes, breaks, page numbers,
  the first-page footer and running header; citations as text in the paper's style
  and the reference list.
- 10c-2 blocks: figures and charts as pictures with Word captions (SEQ fields); tables
  as Word tables (merged cells, the template's lines); statements with their bold
  label; algorithms and LaTeX blocks as pictures of how they print.
- Cross-references as Word's own: the numbers of captions, equations and statements
  bookmarked, each \\ref a REF field to it (clickable, F9 updates it); citations as
  links to their entry in the reference list, or, chosen when saving, Zotero's fields
  (its Refresh restyles them; the references embedded in the document).
- 10c-3 equations as Word's own maths, numbered (docx_maths.py).
- 10c-4 pending changes as Word tracked changes; comments as Word comments with
  replies, resolved ones marked done.

What the paper's PDF knows (the citations as drawn, the numbers of labelled things,
pictures of LaTeX blocks) comes in DocxInputs, made by the export service.
"""

from __future__ import annotations

import html
import io
import json
import re
import secrets
import string
from collections import defaultdict
from dataclasses import dataclass, field
from html.parser import HTMLParser

import docx
from docx.enum.section import WD_ORIENT, WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import XmlPart
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.oxml.parser import OxmlElement
from docx.shared import Emu, Mm, Pt, RGBColor
from lxml import etree

from sciribe.core import structures as structure_defs
from sciribe.core.document.colours import HIGHLIGHTS, TEXT_COLOURS
from sciribe.core.document.model import (
    Block,
    Change,
    Comment,
    Document,
    Span,
)
from sciribe.core.io.docx_maths import M, MathsError, equation_lines, omml
from sciribe.core.io.export import ExportNotes
from sciribe.core.io.pdf_pictures import Picture
from sciribe.core.latex.templates import Template
from sciribe.core.latex.writer import place_text
from sciribe.core.text import tx

PAPER_MM = {"Letter": (215.9, 279.4), "A4": (210.0, 297.0)}
ALIGN = {
    "left": WD_ALIGN_PARAGRAPH.LEFT,
    "center": WD_ALIGN_PARAGRAPH.CENTER,
    "right": WD_ALIGN_PARAGRAPH.RIGHT,
    "justify": WD_ALIGN_PARAGRAPH.JUSTIFY,
}
W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
W15 = "http://schemas.microsoft.com/office/word/2012/wordml"
RT_COMMENTS_EXTENDED = "http://schemas.microsoft.com/office/2011/relationships/commentsExtended"
CT_COMMENTS_EXTENDED = (
    "application/vnd.openxmlformats-officedocument.wordprocessingml.commentsExtended+xml"
)
CT_CUSTOM = "application/vnd.openxmlformats-officedocument.custom-properties+xml"
RT_CUSTOM = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties"
CT_FOOTNOTES = "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"
THEOREMS = structure_defs.theorems()

_CITE = re.compile(
    r"^\\(?:cite|citep|citet|citealp|citealt|parencite|textcite|autocite)"
    r"\*?\s*(?:\[[^\]]*\]\s*){0,2}\{[^}]*\}$"
)
_XREF = re.compile(r"^(?:([A-Za-z][A-Za-z.]*)~)?\\(ref|eqref|autoref|cref|Cref)\{([^{}]+)\}$")
_MATH = re.compile(r"^(?:\$(.+)\$|\\\((.+)\\\))$", re.S)
_COMMAND = re.compile(r"\\[A-Za-z]+\*?(?:\[[^\]]*\])?")


@dataclass
class ZoteroFields:
    """Citations as Zotero's Word plugin writes them (chosen when saving)."""

    items: dict[str, dict] = field(default_factory=dict)  # citation key → CSL-JSON
    style_id: str = ""  # the CSL style's <id>


@dataclass
class DocxInputs:
    """What the paper's PDF and the Word view know, for the Word file."""

    # A citation's LaTeX → its text as the Word view draws it (HTML), in order of use.
    citations: dict[str, list[str]] = field(default_factory=dict)
    entries: list[dict] = field(default_factory=list)  # the reference list: label, html
    labels: dict[str, str] = field(default_factory=dict)  # \label key → number as printed
    pictures: dict[str, Picture] = field(default_factory=dict)  # LaTeX block id → picture
    figures: dict[str, Picture] = field(default_factory=dict)  # asset path → PDF drawn
    figure_name: str = "Figure"
    zotero: ZoteroFields | None = None
    # How Sciribe made the file (the template, its values, the citation style), as
    # JSON in the custom property "Sciribe", read back at import (Phase 11).
    sciribe: str = ""


# ------------------------------------------------------------------ small XML helpers
def _el(tag: str, **attrs: str) -> etree._Element:
    el = OxmlElement(tag)
    for k, v in attrs.items():
        el.set(qn(k), v)
    return el


def _t(text: str, tag: str = "w:t") -> etree._Element:
    t = OxmlElement(tag)
    t.text = text
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    return t


@dataclass(frozen=True)
class Format:
    bold: bool = False
    italic: bool = False
    underline: bool = False
    strike: bool = False
    script: str | None = None  # "sub" or "sup"
    color: str | None = None  # hex
    highlight: str | None = None  # hex
    small_caps: bool = False
    font: str | None = None
    link: bool = False

    def merged(self, span: Span) -> Format:
        return Format(
            bold=self.bold or span.bold,
            italic=self.italic or span.italic,
            underline=self.underline or span.underline,
            strike=self.strike or span.strike,
            script=span.script or self.script,
            color=TEXT_COLOURS[span.color][1] if span.color in TEXT_COLOURS else self.color,
            highlight=(
                HIGHLIGHTS[span.highlight][1] if span.highlight in HIGHLIGHTS else self.highlight
            ),
            small_caps=self.small_caps,
            font=self.font,
            link=self.link or bool(span.link),
        )


def _rpr(fmt: Format) -> etree._Element | None:
    rpr = OxmlElement("w:rPr")
    if fmt.font:
        rpr.append(_el("w:rFonts", **{"w:ascii": fmt.font, "w:hAnsi": fmt.font}))
    if fmt.bold:
        rpr.append(_el("w:b"))
    if fmt.italic:
        rpr.append(_el("w:i"))
    if fmt.small_caps:
        rpr.append(_el("w:smallCaps"))
    if fmt.strike:
        rpr.append(_el("w:strike"))
    if fmt.link:
        rpr.append(_el("w:color", **{"w:val": "1F5FBF"}))
    elif fmt.color:
        rpr.append(_el("w:color", **{"w:val": fmt.color}))
    if fmt.underline or fmt.link:
        rpr.append(_el("w:u", **{"w:val": "single"}))
    if fmt.highlight:
        rpr.append(_el("w:shd", **{"w:val": "clear", "w:color": "auto", "w:fill": fmt.highlight}))
    if fmt.script:
        val = "subscript" if fmt.script == "sub" else "superscript"
        rpr.append(_el("w:vertAlign", **{"w:val": val}))
    return rpr if len(rpr) else None


def _run(text: str, fmt: Format) -> etree._Element:
    r = OxmlElement("w:r")
    rpr = _rpr(fmt)
    if rpr is not None:
        r.append(rpr)
    parts = text.split("\n")
    for i, part in enumerate(parts):
        if i:
            r.append(_el("w:br"))
        if part:
            r.append(_t(part))
    return r


def _code(kind: str) -> etree._Element:
    r = OxmlElement("w:r")
    r.append(_el("w:fldChar", **{"w:fldCharType": kind}))
    return r


def _instr(text: str) -> etree._Element:
    r = OxmlElement("w:r")
    r.append(_t(f" {text} ", "w:instrText"))
    return r


def _field(instr: str, result: list[etree._Element]) -> list[etree._Element]:
    """A Word field (begin, code, separate, result, end): runs, so it can sit in a
    tracked change or a link."""
    return [_code("begin"), _instr(instr), _code("separate"), *result, _code("end")]


_CITE_PARTS = re.compile(r"^\\([A-Za-z]*cite[A-Za-z]*)\*?\s*((?:\[[^\]]*\]\s*){0,2})\{([^}]*)\}$")
_PAGES = re.compile(r"^[0-9ivxlc]+(?:\s*[–-]+\s*[0-9ivxlc]+)?$", re.I)
_LOCATOR = re.compile(r"^(?:p|pp|page|pages)\.?\s+(.+)$", re.I)


def _cite_parts(piece: str) -> tuple[list[str], str, str]:
    """A citation's keys, prenote and postnote (as citations.js reads them)."""
    m = _CITE_PARTS.match(piece.strip())
    if not m:
        return [], "", ""
    notes = re.findall(r"\[([^\]]*)\]", m.group(2))
    pre, post = notes if len(notes) == 2 else ("", notes[0] if notes else "")
    keys = [k.strip() for k in m.group(3).split(",") if k.strip()]
    return keys, _strip_latex(pre).strip(), _strip_latex(post).strip()


def _plain_html(text: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", text or ""))


def _deleted(el: etree._Element) -> etree._Element:
    """Runs inside a w:del: their text is w:delText."""
    for t in el.iter(qn("w:t")):
        t.tag = qn("w:delText")
    for t in el.iter(qn("w:instrText")):
        t.tag = qn("w:delInstrText")
    return el


def _small_html(text: str) -> list[tuple[str, Format]]:
    """citeproc's HTML (i, b, sup, sub, small caps) as (text, format) pieces."""
    pieces: list[tuple[str, Format]] = []

    class Reader(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=True)
            self.stack: list[Format] = [Format()]

        def handle_starttag(self, tag: str, attrs: list) -> None:
            top = self.stack[-1]
            style = dict(attrs).get("style") or ""
            if tag in ("i", "em"):
                top = Format(**{**top.__dict__, "italic": True})
            elif tag in ("b", "strong"):
                top = Format(**{**top.__dict__, "bold": True})
            elif tag == "sup":
                top = Format(**{**top.__dict__, "script": "sup"})
            elif tag == "sub":
                top = Format(**{**top.__dict__, "script": "sub"})
            elif "small-caps" in style:
                top = Format(**{**top.__dict__, "small_caps": True})
            elif "font-style:italic" in style.replace(" ", ""):
                top = Format(**{**top.__dict__, "italic": True})
            elif "font-weight:bold" in style.replace(" ", ""):
                top = Format(**{**top.__dict__, "bold": True})
            if tag not in ("br",):
                self.stack.append(top)

        def handle_endtag(self, tag: str) -> None:
            if len(self.stack) > 1 and tag != "br":
                self.stack.pop()

        def handle_data(self, data: str) -> None:
            if data:
                pieces.append((data, self.stack[-1]))

    Reader().feed(text)
    return pieces


def _strip_latex(text: str) -> str:
    """LaTeX the Word view keeps as a piece, as readable text."""
    text = text.replace("~", "\u00a0").replace("\\%", "%").replace("\\&", "&")
    text = _COMMAND.sub("", text)
    return text.replace("{", "").replace("}", "")


def _roman(n: int) -> str:
    out = ""
    for v, s in (
        (1000, "M"),
        (900, "CM"),
        (500, "D"),
        (400, "CD"),
        (100, "C"),
        (90, "XC"),
        (50, "L"),
        (40, "XL"),
        (10, "X"),
        (9, "IX"),
        (5, "V"),
        (4, "IV"),
        (1, "I"),
    ):
        while n >= v:
            out += s
            n -= v
    return out


# ------------------------------------------------------------------ the writer
class DocxWriter:
    def __init__(self, document: Document, template: Template, inputs: DocxInputs) -> None:
        self.paper = document
        self.template = template
        self.inputs = inputs
        self.notes = ExportNotes()
        self.doc = docx.Document()
        self.body_font = template.font
        self._change_ids = iter(range(1, 1_000_000))
        self._comment_word: dict[str, list[int]] = {}  # Sciribe comment → Word ids
        self._comment_para: dict[int, str] = {}  # Word comment id → its paraId
        self._parents: dict[int, int] = {}  # reply's Word id → the comment's
        self._done: set[int] = set()
        self._anchored: set[str] = set()
        self._footnotes: list[etree._Element] = []
        self._cited: dict[str, int] = defaultdict(int)
        self._counts = [0, 0, 0]
        self._figure = 0
        self._table = 0
        self._equation = 0
        self._statements: dict[str, int] = defaultdict(int)
        self._latex_text = 0
        self._whole: Change | None = None
        self._numbered_lists = 0
        self._columns_set = False
        self._open: dict = {}  # paragraph → its comment ranges still open
        self._marks: dict[str, str] = {}  # a label key (or "cite:key") → its bookmark
        self._placed: set[str] = set()  # bookmarks put in the document
        self._refs: list[tuple[str, list[etree._Element]]] = []  # REF fields' code runs
        self._mark_ids = iter(range(1, 1_000_000))
        self._entry_ids = {str(e.get("id") or "") for e in inputs.entries} - {""}

    # .............................................................. setup
    def _setup(self) -> None:
        t = self.template
        styles = self.doc.styles
        normal = styles["Normal"]
        normal.font.name = self.body_font
        normal.font.size = Pt(t.size_pt)
        rfonts = normal.element.get_or_add_rPr().get_or_add_rFonts()
        rfonts.set(qn("w:eastAsia"), self.body_font)
        normal.paragraph_format.alignment = ALIGN.get(t.body_align, WD_ALIGN_PARAGRAPH.LEFT)
        normal.paragraph_format.space_after = Pt(4)
        normal.paragraph_format.line_spacing = t.line_stretch or 1.0
        for level in (1, 2, 3):
            style = styles[f"Heading {level}"]
            style.font.name = self.body_font
            style.font.color.rgb = RGBColor(0, 0, 0)
            style.font.size = Pt(t.size_pt + (2 if level == 1 else 1 if level == 2 else 0))
            style.font.bold = level < 3
            style.font.italic = level == 3
            style.paragraph_format.alignment = ALIGN.get(
                t.heading_align.get(level, "left"), WD_ALIGN_PARAGRAPH.LEFT
            )
            style.paragraph_format.space_before = Pt(10 if level == 1 else 6)
            style.paragraph_format.space_after = Pt(4)
        title = styles["Title"]
        title.font.name = self.body_font
        title.font.size = Pt(t.size_pt + 12)
        title.font.color.rgb = RGBColor(0, 0, 0)
        title.paragraph_format.alignment = ALIGN.get(t.title_align, WD_ALIGN_PARAGRAPH.CENTER)
        # No rule under the title (the default template draws one).
        ppr = title.element.get_or_add_pPr()
        for border in ppr.findall(qn("w:pBdr")):
            ppr.remove(border)
        caption = styles["Caption"]
        caption.font.name = self.body_font
        caption.font.size = Pt(max(t.size_pt - 1, 7))
        caption.font.color.rgb = RGBColor(0, 0, 0)
        caption.font.italic = False
        caption.font.bold = False
        self._style("Abstract", "Normal", size=t.size_pt - 1)
        self._style("Keywords", "Normal", size=t.size_pt - 1)
        quotation = self._style("Quotation", "Normal")
        quotation.paragraph_format.left_indent = Pt(24)
        quotation.paragraph_format.right_indent = Pt(24)
        self._page()

    def _style(self, name: str, base: str, size: int | None = None):
        styles = self.doc.styles
        style = styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
        style.base_style = styles[base]
        if size:
            style.font.size = Pt(size)
        return style

    def _page(self) -> None:
        t = self.template
        section = self.doc.sections[0]
        width, height = PAPER_MM.get(t.paper, PAPER_MM["Letter"])
        section.orientation = WD_ORIENT.PORTRAIT
        section.page_width = Mm(width)
        section.page_height = Mm(height)
        top, bottom, left, right = t.margins
        side = max(10.0, (width - t.text_width_pt / 2.845276) / 2)
        section.top_margin = Mm(top if top is not None else 25.4)
        section.bottom_margin = Mm(bottom if bottom is not None else 25.4)
        section.left_margin = Mm(left if left is not None else side)
        section.right_margin = Mm(right if right is not None else side)
        self._headers(section)

    def _headers(self, section) -> None:
        rules, pages = self.template.pages, self.paper.pages
        numbers = rules.numbers_on if pages.numbers is None else pages.numbers
        numbers = bool(numbers and rules.numbers)
        footer_text = pages.footer.strip() if rules.footer else ""
        header_text = pages.header.strip() if rules.header else ""
        position = (pages.position or (rules.numbers[0][0] if rules.numbers else "")).lower()
        if footer_text or header_text:
            section.different_first_page_header_footer = True
        if numbers:
            where = section.header if "top" in position else section.footer
            p = where.paragraphs[0]
            p.alignment = (
                WD_ALIGN_PARAGRAPH.RIGHT
                if "right" in position
                else WD_ALIGN_PARAGRAPH.LEFT
                if "left" in position
                else WD_ALIGN_PARAGRAPH.CENTER
            )
            self._page_field(p)
        if header_text:
            p = section.header.paragraphs[0]
            if p.text or len(p._p.findall(qn("w:fldSimple"))):
                p = section.header.add_paragraph()
            p.add_run(header_text).italic = True
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        if footer_text:
            p = section.first_page_footer.paragraphs[0]
            p.add_run(footer_text).font.size = Pt(max(self.template.size_pt - 2, 7))
            if numbers and rules.numbers_first:
                self._page_field(section.first_page_footer.add_paragraph())
        elif section.different_first_page_header_footer and numbers:
            self._page_field(section.first_page_footer.paragraphs[0])

    def _page_field(self, p) -> None:
        f = _el("w:fldSimple", **{"w:instr": "PAGE"})
        f.append(_run("1", Format()))
        p._p.append(f)

    # .............................................................. writing
    def write(self) -> tuple[bytes, ExportNotes]:
        self._setup()
        blocks = list(self.paper.blocks)
        while blocks and blocks[-1].type == "paragraph" and not blocks[-1].text.strip():
            blocks.pop()
        title_block = set(self.template.maketitle_after)
        opening = True
        for block in blocks:
            if opening and block.type not in title_block:
                opening = False
                self._columns()
            self._block(block)
        if opening:
            self._columns()
        self._finish_refs()
        self._finish_comments()
        self._finish_footnotes()
        self._finish_custom()
        out = io.BytesIO()
        self.doc.save(out)
        if self._latex_text:
            n = self._latex_text
            self.notes.add(tx("export.piece_of_latex_kept_as", n_value=n, n=n))
        return out.getvalue(), self.notes

    def _columns(self) -> None:
        """Two-column templates: the title and authors across the page, then two columns."""
        if self._columns_set or self.template.columns < 2:
            return
        self._columns_set = True
        section = self.doc.add_section(WD_SECTION.CONTINUOUS)
        cols = section._sectPr.find(qn("w:cols"))
        if cols is None:
            cols = _el("w:cols")
            section._sectPr.append(cols)
        cols.set(qn("w:num"), str(self.template.columns))
        cols.set(qn("w:space"), str(int(self.template.column_sep_pt * 20)))

    def _block(self, block: Block) -> None:
        kind = block.type
        self._whole = block.change
        try:
            handler = getattr(self, f"_b_{kind}", None)
            if handler is not None:
                handler(block)
        finally:
            self._whole = None

    def _para(self, style: str | None = None, align: str | None = None):
        p = self.doc.add_paragraph(style=style)
        if align and align in ALIGN:
            p.alignment = ALIGN[align]
        return p

    # .............................................................. fields
    def _b_title(self, block: Block) -> None:
        self._spans(self._para("Title"), block.spans)

    def _b_authors(self, block: Block) -> None:
        if not block.authors:
            if block.source.strip():
                self._para(align="center").add_run(block.source.strip())
                self._latex_text += 1
            return
        places = {a.id: a for a in block.affiliations}
        size = Pt(self.template.size_pt)
        if self.template.author_style == "blocks":
            for author in block.authors:
                p = self._para(align="center")
                run = p.add_run(author.name)
                run.font.size = size
                for place_id in author.affiliations or []:
                    if place_id in places:
                        p.add_run().add_break()
                        p.add_run(place_text(places[place_id])).italic = True
                if author.email:
                    p.add_run().add_break()
                    p.add_run(author.email)
            return
        order: list[str] = []
        for author in block.authors:
            for place_id in author.affiliations or []:
                if place_id in places and place_id not in order:
                    order.append(place_id)
        p = self._para(align="center")
        for i, author in enumerate(block.authors):
            if i:
                p.add_run(", ")
            p.add_run(author.name).font.size = size
            marks = [str(order.index(a) + 1) for a in author.affiliations or [] if a in order]
            if author.corresponding:
                marks.append("*")
            if marks:
                p.add_run(",".join(marks)).font.superscript = True
        for n, place_id in enumerate(order, 1):
            q = self._para(align="center")
            q.add_run(str(n)).font.superscript = True
            q.add_run(place_text(places[place_id])).italic = True
        emails = [a.email for a in block.authors if a.email]
        if emails:
            self._para(align="center").add_run("E-mail: " + ", ".join(emails))

    def _label_format(self) -> Format:
        font = self.template.label_font
        return Format(bold="bold" in font, italic="italic" in font, small_caps="caps" in font)

    def _b_abstract(self, block: Block) -> None:
        for i, paragraph in enumerate(block.paragraphs or [[]]):
            p = self._para("Abstract")
            self._spans(p, paragraph, label=self._label_format() if i == 0 else None)

    def _b_keywords(self, block: Block) -> None:
        p = self._para("Keywords")
        self._spans(p, block.spans, label=self._label_format())
        separator = self.template.keywords_separator or ", "
        first = True
        for i, keyword in enumerate(block.keywords):
            change = block.keyword_change(i)
            if not first and not (change and change.kind == "deletion"):
                p._p.append(_run(separator, Format()))
            span = Span(keyword, change=change, comments=block.keyword_comment_ids(i))
            self._spans(p, [span], close=False)
            if not (change and change.kind == "deletion"):
                first = False
        self._close_comments(p)

    # .............................................................. text blocks
    def _heading_number(self, level: int) -> str:
        counts = self._counts
        counts[level - 1] += 1
        for i in range(level, 3):
            counts[i] = 0
        if self.template.section_numbers == "roman":
            if level == 1:
                return f"{_roman(counts[0])}. "
            if level == 2:
                return f"{chr(64 + min(counts[1], 26))}. "
            return f"{counts[2]}) "
        return ".".join(str(c) for c in counts[:level]) + " "

    def _b_heading(self, block: Block) -> None:
        level = max(1, min(3, block.level))
        p = self._para(f"Heading {level}")
        if self.template.section_numbers != "none":
            p._p.append(_run(self._heading_number(level), Format()))
        self._spans(p, block.spans, line_breaks=False)

    def _b_paragraph(self, block: Block) -> None:
        self._spans(self._para(align=block.align), block.spans)

    def _b_quote(self, block: Block) -> None:
        for paragraph in block.paragraphs or [block.spans]:
            self._spans(self._para("Quotation"), paragraph)

    def _b_list(self, block: Block) -> None:
        restart: dict[int, str] = {}
        for item in block.items:
            level = max(0, min(2, item.level))
            base = "List Number" if item.ordered else "List Bullet"
            style = base if level == 0 else f"{base} {level + 1}"
            p = self._para(style, align=block.align)
            if item.ordered:
                if level not in restart:
                    restart[level] = self._restart_numbering(style)
                if restart[level]:
                    numpr = p._p.get_or_add_pPr().get_or_add_numPr()
                    numpr.get_or_add_ilvl().val = 0
                    numpr.get_or_add_numId().val = int(restart[level])
            self._spans(p, item.spans)

    def _restart_numbering(self, style_name: str) -> str:
        """A numbered list starts again at 1: a new numbering instance of the style's."""
        try:
            style = self.doc.styles[style_name]
            num = style.element.find(f"{qn('w:pPr')}/{qn('w:numPr')}/{qn('w:numId')}")
            numbering = self.doc.part.numbering_part.element
        except (KeyError, NotImplementedError):
            return ""
        if num is None:
            return ""
        abstract = next(
            (
                n.find(qn("w:abstractNumId")).get(qn("w:val"))
                for n in numbering.findall(qn("w:num"))
                if n.get(qn("w:numId")) == num.get(qn("w:val"))
            ),
            None,
        )
        if abstract is None:
            return ""
        ids = [int(n.get(qn("w:numId"))) for n in numbering.findall(qn("w:num"))]
        new_id = str(max(ids, default=0) + 1)
        new = _el("w:num", **{"w:numId": new_id})
        new.append(_el("w:abstractNumId", **{"w:val": abstract}))
        override = _el("w:lvlOverride", **{"w:ilvl": "0"})
        override.append(_el("w:startOverride", **{"w:val": "1"}))
        new.append(override)
        numbering.append(new)
        return new_id

    def _b_pagebreak(self, block: Block) -> None:
        self._para().add_run().add_break(WD_BREAK.PAGE)

    def _b_columnbreak(self, block: Block) -> None:
        self._para().add_run().add_break(WD_BREAK.COLUMN)

    def _b_references(self, block: Block) -> None:
        heading = "".join(s.text for s in block.spans).strip() or self.template.references_heading
        p = self._para("Heading 1")
        p._p.append(_run(heading, Format()))
        zotero = self.inputs.zotero is not None
        entries = self.inputs.entries
        for n, entry in enumerate(entries):
            q = self._para()
            q.paragraph_format.left_indent = Pt(18)
            q.paragraph_format.first_line_indent = Pt(-18)
            if zotero and n == 0:
                instr = 'ADDIN ZOTERO_BIBL {"uncited":[],"omitted":[],"custom":[]} CSL_BIBLIOGRAPHY'
                for el in _field(instr, [])[:3]:
                    q._p.append(el)
            runs = []
            label = _plain_html(entry.get("label") or "")
            if label:
                runs.append(_run(label + " ", Format()))
            for text, fmt in _small_html(entry.get("html") or ""):
                runs.append(_run(text, fmt))
            target = "" if zotero else f"cite:{entry.get('id') or ''}"
            for el in self._marked(target, runs):
                q._p.append(el)
            if zotero and n == len(entries) - 1:
                q._p.append(_code("end"))

    # .............................................................. LaTeX blocks
    def _b_latex(self, block: Block, parent: Block | None = None) -> None:
        lines = equation_lines(block.source)
        if lines is not None:
            try:
                self._equation_block(lines, block)
                return
            except MathsError:
                pass
        picture = self.inputs.pictures.get(block.id) if parent is None else None
        if picture is not None:
            p = self._para(align="center")
            self._picture(p, picture, min(picture.width_pt, self._column_pt(False)))
            if lines is not None:
                self.notes.add(tx("export.an_equation_word_s_maths"))
            else:
                self.notes.add(tx("export.algorithms_and_latex_blocks_are"))
            return
        p = self._para()
        r = _run(block.source.strip(), Format(font="Courier New"))
        p._p.append(r)
        self._latex_text += 1

    def _equation_block(self, lines, block: Block) -> None:
        maths = [omml(line.latex) for line in lines]  # all or nothing: raises first
        width = self._column_pt(False)
        for line, math in zip(lines, maths, strict=True):
            p = self._para(align="left")
            tabs = p.paragraph_format.tab_stops
            tabs.add_tab_stop(Pt(width / 2), WD_TAB_ALIGNMENT.CENTER)
            tabs.add_tab_stop(Pt(width), WD_TAB_ALIGNMENT.RIGHT)
            p._p.append(_run("\t", Format()))
            p._p.append(math)
            if line.numbered:
                self._equation += 1
                number = self.inputs.labels.get(line.label) or str(self._equation)
                p._p.append(_run("\t(", Format()))
                if number == str(self._equation):  # Word numbers it again on F9
                    shown = _el("w:fldSimple", **{"w:instr": "SEQ Equation \\* ARABIC"})
                    shown.append(_run(number, Format()))
                else:  # numbered by section: as printed
                    shown = _run(number, Format())
                for el in self._marked(line.label, [shown]):
                    p._p.append(el)
                p._p.append(_run(")", Format()))

    # .............................................................. figures, tables
    def _column_pt(self, wide: bool) -> float:
        t = self.template
        return t.text_width_pt if wide or t.columns < 2 else t.column_width_pt

    def _picture(self, p, picture: Picture, width_pt: float) -> None:
        run = p.add_run()
        run.add_picture(io.BytesIO(picture.png), width=Emu(int(width_pt * 12700)))
        if self._whole is not None:
            self._wrap_existing(p._p, run._r, self._whole)

    def _wrap_existing(self, parent, run_el, change: Change) -> None:
        wrapper = self._change_element(change)
        run_el.addprevious(wrapper)
        wrapper.append(run_el)
        if change.kind == "deletion":
            _deleted(wrapper)

    def _caption(self, kind: str, block: Block) -> None:
        t = self.template
        if kind == "figure":
            self._figure += 1
            name = self.inputs.figure_name or t.figure_name
            separator = t.figure_separator
            number, fmt = self._figure, "ARABIC"
        else:
            self._table += 1
            name = t.table_name
            separator = t.table_separator
            number = self._table
            fmt = "ROMAN" if t.table_numbers == "roman" else "ARABIC"
        p = self._para("Caption", align="center" if kind == "table" else None)
        shown = _roman(number) if fmt == "ROMAN" else str(number)
        caps = kind == "table" and t.table_caption_caps
        label = name.upper() if caps else name
        container = self._change_container(p._p, self._whole)
        container.append(_run(label + " ", Format()))
        if self._whole is None:
            # Word's own sequence names, whatever the label says ("Fig.", "TABLE").
            sequence = "Figure" if kind == "figure" else "Table"
            seq = _el("w:fldSimple", **{"w:instr": f"SEQ {sequence} \\* {fmt}"})
            seq.append(_run(shown, Format()))
            number_els = [seq]
        else:  # a simple field can't be inside a tracked change
            number_els = [_run(shown, Format())]
        for el in self._marked(block.key, number_els):
            container.append(el)
        if separator == "\n":
            container.append(_run("\n", Format()))
        else:
            container.append(_run(separator, Format()))
        if self._whole is not None and self._whole.kind == "deletion":
            _deleted(container)
        self._spans(p, block.spans)

    def _b_image(self, block: Block) -> None:
        asset_id = block.asset.split("/", 1)[0]
        asset = self.paper.assets.get(asset_id)
        picture: Picture | None = None
        if asset is not None:
            if asset.name.lower().endswith(".pdf"):
                picture = self.inputs.figures.get(asset.path)
            else:
                picture = Picture(asset.data, 0, 0)
        width = self._column_pt(block.wide) * max(10, min(100, block.width)) / 100
        below = self.template.figure_position != "above"
        if not below:
            self._caption("figure", block)
        p = self._para(align="center")
        if picture is not None:
            try:
                self._picture(p, picture, width)
            except Exception:  # an image Word can't take (the format)
                p.add_run(f"[{asset.name if asset else 'picture'}]")
                self.notes.add(tx("export.a_picture_couldn_t_be"))
        if below:
            self._caption("figure", block)

    def _b_table(self, block: Block) -> None:
        n = max(1, len(block.columns))
        cells = block.paragraphs
        rows = max(1, len(cells) // n)
        above = self.template.table_position != "below"
        if above:
            self._caption("table", block)
        table = self.doc.add_table(rows=rows, cols=n)
        lines = block.lines or self.template.table_lines
        if lines == "grid":
            table.style = self.doc.styles["Table Grid"]
        else:
            self._rules(table, block.header_rows)
        for index, spans in enumerate(cells[: rows * n]):
            across, down = block.cell_span(index)
            if (across, down) == (0, 0):
                continue
            r, c = divmod(index, n)
            cell = table.cell(r, c)
            if across > 1 or down > 1:
                end = table.cell(min(rows, r + max(down, 1)) - 1, min(n, c + max(across, 1)) - 1)
                cell = cell.merge(end)
            p = cell.paragraphs[0]
            align = block.columns[c] if c < len(block.columns) else "l"
            p.alignment = {
                "l": WD_ALIGN_PARAGRAPH.LEFT,
                "c": WD_ALIGN_PARAGRAPH.CENTER,
                "r": WD_ALIGN_PARAGRAPH.RIGHT,
            }.get(align, WD_ALIGN_PARAGRAPH.LEFT)
            base = Format(bold=r < block.header_rows and lines == "grid")
            self._spans(p, spans, base=base)
        if self._whole is not None:
            for tr in table._tbl.findall(qn("w:tr")):
                trpr = tr.find(qn("w:trPr"))
                if trpr is None:
                    trpr = _el("w:trPr")
                    tr.insert(0, trpr)
                mark = "w:ins" if self._whole.kind == "insertion" else "w:del"
                trpr.append(
                    _el(
                        mark,
                        **{"w:id": str(next(self._change_ids)), "w:author": self._whole.author},
                    )
                )
        if not above:
            self._caption("table", block)
        self._para()  # Word joins a table to what follows without a paragraph

    def _rules(self, table, header_rows: int) -> None:
        """booktabs' or Springer's rules: a line above and below, one under the header."""
        tblpr = table._tbl.tblPr
        borders = _el("w:tblBorders")
        for side in ("top", "bottom"):
            borders.append(
                _el(
                    f"w:{side}",
                    **{"w:val": "single", "w:sz": "8", "w:space": "0", "w:color": "000000"},
                )
            )
        for side in ("left", "right", "insideH", "insideV"):
            borders.append(_el(f"w:{side}", **{"w:val": "nil"}))
        later = [tblpr.find(qn(t)) for t in ("w:shd", "w:tblLayout", "w:tblCellMar", "w:tblLook")]
        follow = next((el for el in later if el is not None), None)
        if follow is not None:
            follow.addprevious(borders)
        else:
            tblpr.append(borders)
        rows = table.rows
        if header_rows and len(rows) > header_rows:
            for cell in rows[header_rows - 1].cells:
                tcpr = cell._tc.get_or_add_tcPr()
                tcb = _el("w:tcBorders")
                tcb.append(
                    _el(
                        "w:bottom",
                        **{"w:val": "single", "w:sz": "4", "w:space": "0", "w:color": "000000"},
                    )
                )
                tcpr.append(tcb)

    # .............................................................. statements
    def _b_statement(self, block: Block) -> None:
        env = block.env or "theorem"
        base = env.rstrip("*")
        name = THEOREMS.get(base, base.capitalize())
        proof = base == "proof"
        number = ""
        if not proof and not env.endswith("*"):
            counter = "shared" if self.template.statement_numbering == "shared" else base
            self._statements[counter] += 1
            number = self.inputs.labels.get(block.key) or str(self._statements[counter])
        label = f"{name} {number}".strip() if not proof else "Proof"
        title = f" ({_strip_latex(block.title)})" if block.title.strip() else ""
        first = True
        for child in block.children or [Block("paragraph")]:
            if child.type == "paragraph":
                p = self._para()
                if first:
                    fmt = Format(italic=True) if proof else Format(bold=True)
                    container = self._change_container(p._p, self._whole)
                    if number:
                        container.append(_run(f"{name} ", fmt))
                        for el in self._marked(block.key, [_run(number, fmt)]):
                            container.append(el)
                        container.append(_run(f"{title}. ", fmt))
                    else:
                        container.append(_run(f"{label}{title}. ", fmt))
                    if self._whole is not None and self._whole.kind == "deletion":
                        _deleted(container)
                self._spans(p, child.spans, base=Format(italic=not proof and base in _ITALIC))
            elif child.type == "list":
                self._b_list(child)
            elif child.type == "latex":
                self._b_latex(child, parent=block)
            first = False
        if proof:
            self.doc.paragraphs[-1]._p.append(_run(" ∎", Format()))

    # .............................................................. inline
    def _change_element(self, change: Change) -> etree._Element:
        tag = "w:ins" if change.kind == "insertion" else "w:del"
        return _el(tag, **{"w:id": str(next(self._change_ids)), "w:author": change.author})

    def _change_container(self, parent, change: Change | None) -> etree._Element:
        if change is None:
            return parent
        el = self._change_element(change)
        parent.append(el)
        return el

    def _spans(
        self,
        p,
        spans: list[Span],
        *,
        base: Format | None = None,
        label: Format | None = None,
        line_breaks: bool = True,
        close: bool = True,
    ) -> None:
        base = base or Format()
        parent = p._p
        for span in spans:
            self._comments_at(parent, span.comments)
            fmt = base.merged(span)
            if span.label and label is not None:
                fmt = Format(
                    **{
                        **fmt.__dict__,
                        "bold": label.bold or fmt.bold,
                        "italic": label.italic or fmt.italic,
                        "small_caps": label.small_caps,
                    }
                )
            change = span.change or self._whole
            container = parent
            anchor = self._cite_anchor(span)
            if span.link:
                rel = p.part.relate_to(span.link, RT.HYPERLINK, is_external=True)
                link = _el("w:hyperlink", **{"r:id": rel})
                parent.append(link)
                container = link
            elif anchor:  # a citation: a link to its entry in the reference list
                link = _el("w:hyperlink", **{"w:anchor": anchor, "w:history": "1"})
                parent.append(link)
                container = link
            container = self._change_container(container, change)
            for el in self._pieces(span, fmt, line_breaks):
                # Maths can't be inside a tracked change or a link: beside it.
                (parent if etree.QName(el).namespace == M else container).append(el)
            if change is not None and change.kind == "deletion":
                _deleted(container)
        if close:
            self._close_comments(p)

    def _pieces(self, span: Span, fmt: Format, line_breaks: bool) -> list[etree._Element]:
        if span.note is not None:
            return [self._footnote(list(span.note))]
        if span.latex:
            return self._latex_piece(span.text, fmt)
        text = span.text if line_breaks else span.text.replace("\n", " ")
        return [_run(text, fmt)] if text else []

    def _latex_piece(self, text: str, fmt: Format) -> list[etree._Element]:
        piece = text.strip()
        if _CITE.match(piece):
            printed = self.inputs.citations.get(piece) or []
            i = self._cited[piece]
            self._cited[piece] += 1
            drawn = printed[min(i, len(printed) - 1)] if printed else "[?]"
            runs = [
                _run(t, Format(**{**fmt.__dict__, **{k: v for k, v in f.__dict__.items() if v}}))
                for t, f in _small_html(drawn)
            ]
            if self.inputs.zotero is not None:
                instr = self._zotero_citation(piece, _plain_html(drawn))
                if instr:
                    return _field(instr, runs)
            return runs
        m = _XREF.match(piece)
        if m:
            name, command, keys = m.group(1), m.group(2), m.group(3)
            out: list[etree._Element] = []
            if name:
                out.append(_run(f"{name}\u00a0", fmt))
            if command == "eqref":
                out.append(_run("(", fmt))
            for n, key in enumerate(k.strip() for k in keys.split(",")):
                if n:
                    out.append(_run(", ", fmt))
                number = self.inputs.labels.get(key)
                out += self._ref(key, number, fmt) if number else [_run("??", fmt)]
            if command == "eqref":
                out.append(_run(")", fmt))
            return out
        m = _MATH.match(piece)
        if m:
            try:
                return [omml(m.group(1) or m.group(2))]
            except MathsError:
                pass
        self._latex_text += 1
        return [_run(_strip_latex(piece) or piece, fmt)]

    # .............................................................. cross-references
    def _mark_name(self, target: str) -> str:
        """The bookmark for a label key: hidden, as Word's own (_Ref…)."""
        return self._marks.setdefault(target, f"_Ref{482000001 + len(self._marks)}")

    def _marked(self, target: str, els: list[etree._Element]) -> list[etree._Element]:
        """`els` inside a bookmark for `target` (once: the first place wins)."""
        if not target or target.endswith(":"):
            return els
        name = self._mark_name(target)
        if name in self._placed:
            return els
        self._placed.add(name)
        mark = str(next(self._mark_ids))
        start = _el("w:bookmarkStart", **{"w:id": mark, "w:name": name})
        return [start, *els, _el("w:bookmarkEnd", **{"w:id": mark})]

    def _ref(self, key: str, number: str, fmt: Format) -> list[etree._Element]:
        """A REF field to the label's number: clickable, updated by F9. Made plain
        text at the end when nothing in the document has that label."""
        name = self._mark_name(key)
        runs = _field(f"REF {name} \\h", [_run(number, fmt)])
        self._refs.append((name, [runs[0], runs[1], runs[2], runs[-1]]))
        return runs

    def _finish_refs(self) -> None:
        for name, code in self._refs:
            if name in self._placed:
                continue
            for run in code:
                parent = run.getparent()
                if parent is not None:
                    parent.remove(run)

    def _cite_anchor(self, span: Span) -> str:
        """The bookmark of the reference list entry a citation links to (its first
        key that has one), or ""."""
        if not span.latex or self.inputs.zotero is not None:
            return ""
        keys, _, _ = _cite_parts(span.text)
        for key in keys:
            if key in self._entry_ids:
                return self._mark_name(f"cite:{key}")
        return ""

    # .............................................................. Zotero
    def _zotero_citation(self, piece: str, plain: str) -> str:
        """The field code Zotero's Word plugin writes for a citation; "" when none of
        its keys is in the paper."""
        zotero = self.inputs.zotero
        keys, pre, post = _cite_parts(piece)
        items = []
        for key in keys:
            data = zotero.items.get(key) if zotero else None
            if not data:
                continue
            item: dict = {"id": key, "itemData": {**data, "id": key}}  # embedded: no uris
            items.append(item)
        if not items:
            return ""
        if pre:
            items[0]["prefix"] = pre
        if post:
            m = _LOCATOR.match(post)
            if _PAGES.match(post) or m:
                items[-1]["locator"] = m.group(1) if m else post
                items[-1]["label"] = "page"
            else:
                items[-1]["suffix"] = f", {post}"
        alphabet = string.ascii_letters + string.digits
        citation = {
            "citationID": "".join(secrets.choice(alphabet) for _ in range(8)),
            "properties": {"formattedCitation": plain, "plainCitation": plain, "noteIndex": 0},
            "citationItems": items,
            "schema": "https://github.com/citation-style-language/schema/raw/master/"
            "csl-citation.json",
        }
        text = json.dumps(citation, ensure_ascii=False, separators=(",", ":"))
        return f"ADDIN ZOTERO_ITEM CSL_CITATION {text}"

    def _finish_custom(self) -> None:
        """The custom properties: Sciribe's own (how it made the file) and Zotero's
        document preferences (the style, fields), where its Word plugin looks, 255
        characters each."""
        ns = "http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"
        vt = "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes"
        properties = [("Sciribe", self.inputs.sciribe)] if self.inputs.sciribe else []
        properties += [
            (f"ZOTERO_PREF_{n}", chunk) for n, chunk in enumerate(self._zotero_prefs(), start=1)
        ]
        if not properties:
            return
        root = etree.Element(f"{{{ns}}}Properties", nsmap={None: ns, "vt": vt})
        for pid, (name, value) in enumerate(properties, start=2):
            prop = etree.SubElement(root, f"{{{ns}}}property")
            prop.set("fmtid", "{D5CDD505-2E9C-101B-9397-08002B2CF9AE}")
            prop.set("pid", str(pid))
            prop.set("name", name)
            etree.SubElement(prop, f"{{{vt}}}lpwstr").text = value
        package = self.doc.part.package
        part = XmlPart(PackURI("/docProps/custom.xml"), CT_CUSTOM, root, package)
        package.relate_to(part, RT_CUSTOM)

    def _zotero_prefs(self) -> list[str]:
        zotero = self.inputs.zotero
        if zotero is None:
            return []
        alphabet = string.ascii_letters + string.digits
        session = "".join(secrets.choice(alphabet) for _ in range(8))
        style = html.escape(zotero.style_id, quote=True)
        data = (
            f'<data data-version="3" zotero-version="7.0"><session id="{session}"/>'
            f'<style id="{style}" hasBibliography="1" bibliographyStyleHasBeenSet="1"/>'
            '<prefs><pref name="fieldType" value="Field"/></prefs></data>'
        )
        return [data[i : i + 255] for i in range(0, len(data), 255)]

    # .............................................................. footnotes
    def _footnote(self, spans: list[Span]) -> etree._Element:
        number = len(self._footnotes) + 1
        note = _el("w:footnote", **{"w:id": str(number)})
        p = OxmlElement("w:p")
        note.append(p)
        ref = OxmlElement("w:r")
        rpr = OxmlElement("w:rPr")
        rpr.append(_el("w:vertAlign", **{"w:val": "superscript"}))
        ref.append(rpr)
        ref.append(OxmlElement("w:footnoteRef"))
        p.append(ref)
        p.append(_run(" ", Format()))
        for span in spans:
            for el in self._pieces(span, Format().merged(span), True):
                p.append(el)
        self._footnotes.append(note)
        r = OxmlElement("w:r")
        rpr = OxmlElement("w:rPr")
        rpr.append(_el("w:vertAlign", **{"w:val": "superscript"}))
        r.append(rpr)
        r.append(_el("w:footnoteReference", **{"w:id": str(number)}))
        return r

    def _finish_footnotes(self) -> None:
        if not self._footnotes:
            return
        root = parse_xml(f"<w:footnotes {nsdecls('w', 'r')}/>")
        for kind, number in (("separator", "-1"), ("continuationSeparator", "0")):
            note = _el("w:footnote", **{"w:type": kind, "w:id": number})
            p = OxmlElement("w:p")
            r = OxmlElement("w:r")
            r.append(OxmlElement(f"w:{kind}"))
            p.append(r)
            note.append(p)
            root.append(note)
        for note in self._footnotes:
            root.append(note)
        package = self.doc.part.package
        part = XmlPart(PackURI("/word/footnotes.xml"), CT_FOOTNOTES, root, package)
        self.doc.part.relate_to(part, RT.FOOTNOTES)

    # .............................................................. comments
    def _comment(self, comment: Comment) -> list[int]:
        """The Word comment and its replies, made once; their ids."""
        if comment.id in self._comment_word:
            return self._comment_word[comment.id]
        words = self.doc.comments
        ids = []
        items = [(comment.author, comment.time, comment.text)]
        items += [(r.author, r.time, r.text) for r in comment.replies]
        for author, time, text in items:
            initials = "".join(w[0] for w in author.split()[:3]).upper() or "AI"
            made = words.add_comment(text=text, author=author, initials=initials)
            element = made._comment_elm
            if time:
                element.set(qn("w:date"), time)
            para = element.findall(qn("w:p"))
            if para:
                pid = f"{secrets.randbits(31):08X}"
                para[-1].set(f"{{{W14}}}paraId", pid)
                self._comment_para[made.comment_id] = pid
            ids.append(made.comment_id)
        for reply in ids[1:]:
            self._parents[reply] = ids[0]
        if comment.resolved:
            self._done.update(ids)
        self._comment_word[comment.id] = ids
        return ids

    def _comments_at(self, parent, ids: tuple[str, ...]) -> None:
        """Ranges opened for comments that start here, closed for ones that ended."""
        open_now = self._open.setdefault(parent, {})
        wanted = set(ids)
        for cid in [c for c in open_now if c not in wanted]:
            self._end_range(parent, open_now.pop(cid))
        by_id = {c.id: c for c in self.paper.comments}
        for cid in ids:
            if cid in open_now or cid in self._anchored or cid not in by_id:
                continue
            word_ids = self._comment(by_id[cid])
            for wid in word_ids:
                parent.append(_el("w:commentRangeStart", **{"w:id": str(wid)}))
            open_now[cid] = word_ids
            self._anchored.add(cid)

    def _close_comments(self, p) -> None:
        parent = p._p
        open_now = self._open.pop(parent, {})
        for cid in list(open_now):
            self._end_range(parent, open_now.pop(cid))

    def _end_range(self, parent, word_ids: list[int]) -> None:
        for wid in word_ids:
            parent.append(_el("w:commentRangeEnd", **{"w:id": str(wid)}))
            r = OxmlElement("w:r")
            r.append(_el("w:commentReference", **{"w:id": str(wid)}))
            parent.append(r)

    def _finish_comments(self) -> None:
        if not self._comment_para:
            return
        root = parse_xml(
            f'<w15:commentsEx xmlns:w15="{W15}" xmlns:mc="http://schemas.openxmlformats.org/'
            'markup-compatibility/2006"/>'
        )
        for wid, pid in self._comment_para.items():
            ex = etree.SubElement(root, f"{{{W15}}}commentEx")
            ex.set(f"{{{W15}}}paraId", pid)
            parent = self._parents.get(wid)
            if parent is not None and parent in self._comment_para:
                ex.set(f"{{{W15}}}paraIdParent", self._comment_para[parent])
            ex.set(f"{{{W15}}}done", "1" if wid in self._done else "0")
        package = self.doc.part.package
        part = XmlPart(PackURI("/word/commentsExtended.xml"), CT_COMMENTS_EXTENDED, root, package)
        self.doc.part.relate_to(part, RT_COMMENTS_EXTENDED)


# Theorem-like statements printed in italics (amsthm's plain style).
_ITALIC = {
    "theorem",
    "lemma",
    "corollary",
    "proposition",
    "conjecture",
    "claim",
    "thm",
    "lem",
    "cor",
    "prop",
}


def write_docx(
    document: Document, template: Template, inputs: DocxInputs
) -> tuple[bytes, ExportNotes]:
    return DocxWriter(document, template, inputs).write()


__all__ = ["DocxInputs", "ZoteroFields", "write_docx", "M"]
