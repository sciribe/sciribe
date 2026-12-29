"""Import (PLAN.md §7, Phase 11): Sciribe's own exports read back, and the readers'
pieces (citations, maths, macros, the AI's answers checked against the file)."""

import asyncio
import json
from pathlib import Path

import pytest

import sciribe.services.import_refs as import_refs
import sciribe.services.importer as importer_service
from sciribe.core.document.model import Block, Document, Span
from sciribe.core.io.import_base import Imported, ImportProblem, PlainReference, add_checks
from sciribe.core.io.import_cites import link_citations
from sciribe.core.io.import_latex import expand_macros, modern_fonts
from sciribe.core.io.import_pdf import (
    HEADING_NUMBER,
    Char,
    Line,
    Page,
    _drop,
    _spans,
    _unreadable_share,
)
from sciribe.services.export import ExportOptions, ExportService
from sciribe.services.import_equations import clean_latex
from sciribe.services.importer import ImportOptions, ImportService, kind_of
from sciribe.services.preview import PreviewService

from .test_export import _paper, _rich, needs_tectonic


@pytest.fixture(autouse=True)
def _no_lookups(monkeypatch):
    """No Crossref in tests: every entry stays as written unless the AI reads it."""

    async def none(entry):
        return None

    monkeypatch.setattr(import_refs, "_look_up", none)


def _import(path: Path, options: ImportOptions | None = None) -> Imported:
    said: list[str] = []
    service = ImportService(Document)
    return asyncio.run(service.read(path, options or ImportOptions(), said.append))


def _on_ieee(docs):
    docs.document.template = "ieee-conference"
    return docs


def _text(block: Block) -> str:
    return " ".join("".join(s.text for s in spans) for spans in block.span_lists())


def test_kinds(tmp_path, monkeypatch):
    monkeypatch.setattr(importer_service, "PDF_IMPORT", True)
    (tmp_path / "a.doc").write_bytes(b"\xd0\xcf\x11\xe0 old Word")
    with pytest.raises(ImportProblem, match="later version"):
        kind_of(tmp_path / "a.doc")
    (tmp_path / "p.pdf").write_bytes(b"%PDF-1.7\n")
    assert kind_of(tmp_path / "p.pdf") == "pdf"
    (tmp_path / "x.src").write_bytes(b"\x1f\x8b\x08\x00")
    assert kind_of(tmp_path / "x.src") == "latex"


@needs_tectonic
def test_word_round_trip(tmp_path):
    service = ExportService(_on_ieee(_rich()), PreviewService(build_root=tmp_path / "build"))

    async def drawn(cites):
        return {
            "texts": ["[1]"] * len(cites),
            "entries": [
                {"id": "smith2020", "label": "[1]", "html": "J. Smith, <i>A cited paper</i>, 2020."}
            ],
        }

    service.print_citations = drawn
    out = tmp_path / "paper.docx"
    asyncio.run(service.docx(out, ExportOptions(zotero=True)))
    imported = _import(out)
    doc = imported.document
    assert imported.from_sciribe and doc.template == "ieee-conference"
    types = [b.type for b in doc.blocks]
    assert types[0] == "title" and _text(doc.blocks[0]) == "Export paper"
    authors = next(b for b in doc.blocks if b.type == "authors")
    assert [a.name for a in authors.authors] == ["Ada Sample", "Bo Test"]
    assert "abstract" in types and "keywords" in types and types[-1] == "references"
    assert [_text(b) for b in doc.blocks if b.type == "heading"] == ["Results", "Method"]
    # Zotero's fields back as citations and references.
    assert [r["id"] for r in doc.references] == ["smith2020"]
    cited = [s.text for b in doc.blocks for sp in b.span_lists() for s in sp if s.latex]
    assert any("\\cite" in c and "smith2020" in c for c in cited)
    # Comments with their replies; tracked changes kept pending.
    asked = next(c for c in doc.comments if c.text == "Is this right?")
    assert asked.replies and asked.replies[0].text == "Yes."
    assert doc.pending_changes()
    # Cross-references back to keys: the theorem's and the figure's.
    statement = next(b for b in doc.blocks if b.type == "statement")
    assert statement.key and statement.title == "Main"
    assert any(f"\\ref{{{statement.key}}}" in c for c in cited)
    assert any(b.type == "table" for b in doc.blocks)
    assert sum(1 for b in doc.blocks if b.type == "latex" and "equation" in b.source) >= 1
    assert imported.found["checks"] == 0  # Sciribe's own file: nothing to check


@needs_tectonic
def test_latex_round_trip(tmp_path):
    service = ExportService(_on_ieee(_paper()), PreviewService(build_root=tmp_path / "build"))
    out = tmp_path / "paper.zip"
    asyncio.run(service.latex(out, ExportOptions()))
    imported = _import(out)
    doc = imported.document
    assert imported.from_sciribe and doc.template == "ieee-conference"
    assert _text(doc.blocks[0]) == "Export paper"
    assert any(b.type == "image" and b.asset for b in doc.blocks)
    assert [r["id"] for r in doc.references] == ["smith2020"]
    comment = next(c for c in doc.comments if c.text == "Is this right?")
    assert comment.author == "Ada Sample" and comment.replies[0].author == "Bo Test"


@needs_tectonic
def test_pdf_import(tmp_path, monkeypatch):
    monkeypatch.setattr(importer_service, "PDF_IMPORT", True)
    service = ExportService(_on_ieee(_paper()), PreviewService(build_root=tmp_path / "build"))
    out = tmp_path / "paper.pdf"
    asyncio.run(service.pdf(out, ExportOptions(comments=True)))
    imported = _import(out)
    doc = imported.document
    assert imported.from_sciribe and imported.kind == "pdf"
    assert _text(doc.blocks[0]) == "Export paper"
    authors = next(b for b in doc.blocks if b.type == "authors")
    assert [a.name for a in authors.authors] == ["Ada Sample", "Bo Test"]
    assert any(b.type == "heading" and "RESULTS" in _text(b).upper() for b in doc.blocks)
    assert any(c.text.startswith("Is this right?") for c in doc.comments)
    assert any(b.type == "image" and b.asset for b in doc.blocks)


def test_citations_linked():
    doc = Document(
        blocks=[
            Block("paragraph", [Span("As shown [1, 3] and by Smith (2020), it holds [9].")]),
            Block("references", [Span("References")]),
        ]
    )
    doc.references = [
        {"id": "a1", "title": "One", "author": [{"family": "Ames"}],
         "issued": {"date-parts": [[2019]]}},
        {"id": "s2", "title": "Two", "author": [{"family": "Smith"}],
         "issued": {"date-parts": [[2020]]}},
        {"id": "c3", "title": "Three", "author": [{"family": "Cole"}],
         "issued": {"date-parts": [[2018]]}},
    ]  # fmt: skip
    imported = Imported(doc, "word", "x.docx")
    imported.numbered = True
    imported.plain_references = [
        PlainReference("Ames, One, 2019.", "a1", "[1]"),
        PlainReference("Smith, Two, 2020.", "s2", "[2]"),
        PlainReference("Cole, Three, 2018.", "c3", "[3]"),
    ]
    unmatched = link_citations(imported)
    spans = doc.blocks[0].spans
    cites = [s.text for s in spans if s.latex and not (s.change and s.change.kind == "deletion")]
    assert "\\cite{a1,c3}" in cites
    assert [u.text for u in unmatched] == ["[9]"]
    # What the import changed is a tracked change by Import.
    assert all(s.change.author == "Import" for s in spans if s.change)


def test_omml_round_trip():
    from lxml import etree

    from sciribe.core.io.docx_maths import omml
    from sciribe.core.io.omml_latex import convert

    for latex in ("\\frac{a}{b}=\\sum_{i=1}^{n} x_i", "x^{2}+\\sqrt{y}", "\\alpha_{k}"):
        element = omml(latex)
        if isinstance(element, (bytes, str)):
            element = etree.fromstring(element)
        back = convert(element).replace(" ", "")
        assert back.replace("{", "").replace("}", "") == latex.replace(" ", "").replace(
            "{", ""
        ).replace("}", "")


def test_latex_helpers():
    preamble = (
        "\\newcommand\\bert{BERT\\xspace}\n\\def\\arraystretch{1.2}\n"
        "\\newcommand{\\R}{\\mathbb{R}}\n"
    )
    body = "We use \\bert and $x\\in\\R$. \\renewcommand{\\arraystretch}{1.05}"
    out = expand_macros(preamble, body)
    assert "We use BERT and $x\\in\\mathbb{R}$." in out
    assert "\\renewcommand{\\arraystretch}{1.05}" in out  # a setting, not text
    assert modern_fonts("{\\em new} and {\\bf bold}") == "\\emph{new} and \\textbf{bold}"
    assert "\u201cquoted\u201d" in modern_fonts("``quoted''")


def test_ai_front_checked_against_the_file():
    """The AI's answer is used only where the file says it; its authors a check."""
    doc = Document(
        blocks=[
            Block("paragraph", [Span("A Study of Things")]),
            Block("paragraph", [Span("Ada Sample and Bo Test, University of Somewhere")]),
            Block(
                "paragraph", [Span("We study things carefully and report what we found in them.")]
            ),
            Block("heading", [Span("Introduction")], level=1),
            Block("paragraph", [Span("Text.")]),
        ]
    )
    imported = Imported(doc, "pdf", "x.pdf")
    imported.front_lines = [_text(b) for b in doc.blocks[:3]]
    imported.front_ids = [b.id for b in doc.blocks[:3]]
    imported.front_sure = False
    answers = {
        "import_front": json.dumps(
            {
                "title": "A Study of Things",
                "authors": [
                    {"name": "Ada Sample", "affiliations": [1], "email": None},
                    {"name": "Bo Test", "affiliations": [1], "email": None},
                    {"name": "Invented Person", "affiliations": [], "email": None},
                ],
                "affiliations": ["University of Somewhere"],
                "abstract": "We study things carefully and report what we found in them.",
                "keywords": [],
            }
        )
    }

    async def ai(key, user):
        return answers.get(key, "")

    asyncio.run(import_refs.finish(imported, ImportOptions(ai=ai), lambda m: None))
    types = [b.type for b in doc.blocks]
    assert types[:3] == ["title", "authors", "abstract"]
    authors = doc.blocks[1].authors
    assert [a.name for a in authors] == ["Ada Sample", "Bo Test"]  # not the invented one
    assert any("The AI read the authors" in c.text for c in imported.checks)


def test_ai_error_stops_the_ai():
    """A used-up credit: the AI isn't asked again, the report says why, the entries
    stay as written with a check."""
    doc = Document(blocks=[Block("paragraph", [Span("Text [1].")])])
    imported = Imported(doc, "word", "x.docx")
    imported.plain_references = [PlainReference("J. Smith. A paper. 2020.", "", "[1]")]
    imported.numbered = True
    calls = []

    async def ai(key, user):
        calls.append(key)
        raise RuntimeError("Your credit balance is too low.")

    options = ImportOptions(ai=ai)
    asyncio.run(import_refs.finish(imported, options, lambda m: None))
    assert calls == ["import_references"]
    assert any("the AI stopped (Your credit balance is too low)" in n for n in imported.notes)
    assert doc.references[0]["note"] == "imported as written"
    assert doc.references[0]["id"] == "smith2020"
    add_checks(imported)


def test_equation_answers_cleaned():
    assert clean_latex("```latex\n$$E = mc^2$$\n```") == "E = mc^2"
    assert clean_latex("\\begin{equation}a+b\\end{equation}") == "a+b"
    assert clean_latex("I can't read this picture.") == ""


def _scanned(pdf_path: Path, out: Path) -> None:
    """The PDF as a scan with a text layer: each page's picture laid over its text."""
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(pdf_path)
    for n in range(len(pdf)):
        page = pdf[n]
        width, height = page.get_size()
        picture = pdfium.PdfImage.new(pdf)
        picture.set_bitmap(pdfium.PdfBitmap.from_pil(page.render(scale=1).to_pil()))
        picture.set_matrix(pdfium.PdfMatrix().scale(width, height))
        page.insert_obj(picture)
        page.gen_content()
    pdf.save(out)


@needs_tectonic
def test_scanned_pdf_with_text_layer(tmp_path, monkeypatch):
    monkeypatch.setattr(importer_service, "PDF_IMPORT", True)
    service = ExportService(_on_ieee(_paper()), PreviewService(build_root=tmp_path / "build"))
    out = tmp_path / "paper.pdf"
    asyncio.run(service.pdf(out, ExportOptions()))
    scan = tmp_path / "scan.pdf"
    _scanned(out, scan)
    imported = _import(scan)
    doc = imported.document
    assert any("scan with recognised text" in note for note in imported.notes)
    assert _text(doc.blocks[0]) == "Export paper"  # the text read, not one page picture
    assert any(b.type == "heading" and "RESULTS" in _text(b).upper() for b in doc.blocks)


def _line(text: str) -> Line:
    chars = [Char(ch, i, 0, i + 1, 10, 10, False, False, False) for i, ch in enumerate(text)]
    return Line(1, chars).finish()


def test_unreadable_text_said():
    words = "the model reads every paper and finds its parts with care " * 20
    clean = Page(1, 600, 800, [_line(words)])
    assert _unreadable_share([clean]) < 0.05
    # An old font's own numbering: letters shifted, words with no vowels.
    shifted = "".join(chr(ord(c) + 1) if c.isalpha() else c for c in words)
    assert _unreadable_share([Page(1, 600, 800, [_line(shifted)])]) > 0.3
    unmapped = Page(1, 600, 800, [_line("short text")], unmapped=40)
    assert _unreadable_share([unmapped]) > 0.5


def test_pdf_heading_number_with_a_wide_gap():
    gap = Char("   ", 10, 0, 20, 10, 12, True, False, False)
    chars = [Char("1", 0, 0, 6, 10, 12, True, False, False), gap]
    chars += [Char(ch, 20 + i * 6, 0, 26 + i * 6, 10, 12, True, False, False)
              for i, ch in enumerate("Introduction")]  # fmt: skip
    spans = _spans([Line(1, chars).finish()])
    m = HEADING_NUMBER.match("".join(s.text for s in spans))
    assert "".join(s.text for s in _drop(spans, m.end())) == "Introduction"


def test_simple_latex_paper(tmp_path):
    tex = tmp_path / "rw.tex"
    tex.write_text(
        "\\documentclass{article}\n\\title{Graph Methods}\n\\author{Ada Sample}\n"
        "\\begin{document}\n\\maketitle\n\\begin{abstract}\nWe study graph methods for "
        "text classification on several tasks.\n\\end{abstract}\n\\section{Related Work}\n"
        "Graphs \\cite{kipf}.\n\\section{Methods}\nWe build a graph per document.\n"
        "\\begin{thebibliography}{9}\n\\bibitem{kipf} T. N. Kipf and M. Welling, "
        "``Semi-supervised classification with graph convolutional networks,'' in ICLR, "
        "2017.\n\\end{thebibliography}\n\\end{document}\n"
    )
    imported = _import(tex)
    doc = imported.document
    authors = next(b for b in doc.blocks if b.type == "authors")
    assert [a.name for a in authors.authors] == ["Ada Sample"]  # read by its look
    assert any(b.type == "paragraph" and _text(b) == "We build a graph per document."
               for b in doc.blocks)  # fmt: skip
    assert not any(b.type == "latex" for b in doc.blocks)
    kipf = next(r for r in doc.references if r["id"] == "kipf")
    assert kipf["author"] == [{"literal": "T. N. Kipf and M. Welling"}]
    assert kipf["title"] == "Semi-supervised classification with graph convolutional networks"
    assert kipf["issued"] == {"date-parts": [[2017]]}


def test_pdf_import_is_off(tmp_path):
    pdf = tmp_path / "paper.pdf"
    pdf.write_bytes(b"%PDF-1.7\n")
    with pytest.raises(ImportProblem, match="PDF import comes in a later version"):
        kind_of(pdf)


def _numbered(paragraph, num_id: str) -> None:
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn

    ppr = paragraph._p.get_or_add_pPr()
    numpr = OxmlElement("w:numPr")
    for tag, value in (("w:ilvl", "0"), ("w:numId", num_id)):
        el = OxmlElement(tag)
        el.set(qn("w:val"), value)
        numpr.append(el)
    ppr.append(numpr)


def test_word_sections_as_a_numbered_list(tmp_path):
    """No heading styles, sections written as items of one numbered list, a long body:
    nothing dropped, the items read as headings (with checks), "References –" read."""
    import docx
    from docx.oxml.ns import qn

    word = docx.Document()
    numbering = word.part.numbering_part.element
    decimal = {
        a.get(qn("w:abstractNumId"))
        for a in numbering.findall(qn("w:abstractNum"))
        if a.find(qn("w:lvl")).find(qn("w:numFmt")).get(qn("w:val")) == "decimal"
    }
    num_id = next(
        n.get(qn("w:numId"))
        for n in numbering.findall(qn("w:num"))
        if n.find(qn("w:abstractNumId")).get(qn("w:val")) in decimal
    )
    word.add_paragraph("A Research Plan")
    word.add_paragraph("Ada Sample")
    body = "This paragraph is long body text about the study and its many careful parts. " * 4
    for name in ("Background", "Methods", "Expected Results"):
        heading = word.add_paragraph()
        heading.add_run(name).bold = True
        _numbered(heading, num_id)
        word.add_paragraph(body)
        word.add_paragraph("A short closing line.")
    word.add_paragraph("References –")
    word.add_paragraph("Smith, J. (2020). A study of things. Journal of X, 3, 1-2.")
    path = tmp_path / "plan.docx"
    word.save(path)
    imported = _import(path)
    doc = imported.document
    headings = [_text(b) for b in doc.blocks if b.type == "heading"]
    assert headings == ["Background", "Methods", "Expected Results"]
    assert sum(1 for b in doc.blocks if b.type == "paragraph" and "long body" in _text(b)) == 3
    assert (
        sum(1 for b in doc.blocks if b.type == "paragraph" and _text(b) == "A short closing line.")
        == 3
    )
    assert [a.name for a in next(b for b in doc.blocks if b.type == "authors").authors] == [
        "Ada Sample"
    ]
    assert _text(next(b for b in doc.blocks if b.type == "references")) == "References"
    assert len(doc.references) == 1
    assert sum(1 for c in doc.comments if c.text.startswith("Sciribe made this a heading")) == 3
