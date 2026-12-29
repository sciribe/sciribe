"""The exports (PLAN.md §7.2, Phase 10): PDF and LaTeX .zip with real Tectonic."""

import asyncio
import html
import io
import json
import re
import shutil
import zipfile
from pathlib import Path

import pytest
from pypdf import PdfReader

from sciribe.core.document.images import new_asset
from sciribe.core.document.model import Author, Block, Change, Comment, Reply, Span
from sciribe.core.io.export import (
    comment_lines,
    exported_document,
    figures_renamed,
    format_of,
    uses_colours,
)
from sciribe.services.document import DocumentService
from sciribe.services.export import ExportOptions, ExportService
from sciribe.services.preview import PreviewService

needs_tectonic = pytest.mark.skipif(shutil.which("tectonic") is None, reason="no Tectonic")


def _png() -> bytes:
    import struct
    import zlib

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    raw = b"".join(b"\x00" + b"\xff\x00\x00" * 4 for _ in range(4))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


PNG = _png()


def _paper() -> DocumentService:
    docs = DocumentService()
    doc = docs.document
    doc.template = "article"
    doc.blocks = [b for b in doc.blocks if b.type not in ("title", "authors")]
    doc.blocks[:0] = [
        Block("title", [Span("Export paper")]),
        Block("authors", authors=[Author(name="Ada Sample"), Author(name="Bo Test")]),
    ]
    asset = new_asset(PNG, "plot.png")
    doc.assets[asset.id] = asset
    doc.references = [
        {
            "id": "smith2020",
            "type": "article-journal",
            "title": "A cited paper",
            "author": [{"family": "Smith", "given": "J"}],
            "issued": {"date-parts": [[2020]]},
        },
        {
            "id": "unused2021",
            "type": "article-journal",
            "title": "Not cited",
            "author": [{"family": "Jones", "given": "K"}],
            "issued": {"date-parts": [[2021]]},
        },
    ]
    ins = Change("insertion", "c1", "AI")
    doc.blocks += [
        Block("heading", [Span("Results")]),
        Block(
            "paragraph",
            [
                Span("We found "),
                Span("red", color="red", comments=("k1",)),
                Span(" things "),
                Span("new words", change=ins),
                Span(" here "),
                Span("\\cite{smith2020}", latex=True),
                Span("."),
            ],
        ),
        Block("image", [Span("A plot.")], asset=f"{asset.id}/plot.png", key="fig:plot"),
    ]
    doc.comments = [
        Comment(
            "k1",
            "Ada Sample",
            "2026-12-23T10:00:00Z",
            "Is this right?",
            replies=[Reply("Bo Test", "2026-12-23T11:00:00Z", "Yes.")],
        ),
    ]
    return docs


def test_formats_and_the_paper_as_exported():
    assert format_of("My paper.PDF") == "pdf" and format_of("x.zip") == "latex"
    assert format_of("x.docx") == "docx" and format_of("x.txt") is None
    doc = _paper().document
    assert uses_colours(doc)
    plain = exported_document(doc, colours=False)
    assert not uses_colours(plain) and uses_colours(doc)  # the paper itself unchanged
    rejected = exported_document(doc, accept=False)
    text = "".join(s.text for s in rejected.blocks[-2].spans)
    assert "new words" not in text


def test_comment_lines_and_figures():
    c = Comment(
        "k",
        "AI",
        "2026-12-16T09:00:00Z",
        "Granovetter 1973",
        resolved=True,
        replies=[Reply("Ada", "2026-12-17T09:00:00Z", "Thanks")],
    )
    lines = comment_lines(c, "Weak ties spread")
    assert lines[0] == '%[Sciribe comment · AI · 16 Dec 2026] on "Weak ties spread":'
    assert lines[1] == "%   Granovetter 1973"
    assert lines[2] == "%   ↳ Ada · 17 Dec 2026: Thanks"
    assert lines[-1] == "%   [resolved]"
    text, files = figures_renamed(
        "\\includegraphics{assets/a1/x.png} \\includegraphics{assets/b2/x.png}",
        {"assets/a1/x.png": b"1", "assets/b2/x.png": b"2"},
    )
    assert text == "\\includegraphics{figures/x.png} \\includegraphics{figures/x-2.png}"
    assert files == {"figures/x.png": b"1", "figures/x-2.png": b"2"}


def _service(tmp_path: Path) -> ExportService:
    return ExportService(_paper(), PreviewService(build_root=tmp_path / "build"))


@needs_tectonic
def test_pdf_export(tmp_path):
    service = _service(tmp_path)
    out = tmp_path / "out" / "My paper.pdf"
    notes = asyncio.run(service.pdf(out, ExportOptions(comments=True)))
    assert notes.items == []
    reader = PdfReader(out)
    assert reader.metadata.title == "Export paper"
    assert reader.metadata.author == "Ada Sample, Bo Test"
    text = reader.pages[0].extract_text()
    assert "new words" in text and "RESULTS" in text
    annots = [a.get_object() for a in reader.pages[0].get("/Annots", [])]
    notes_found = [a for a in annots if a["/Subtype"] == "/Text"]
    assert len(notes_found) == 1
    assert "Is this right?" in notes_found[0]["/Contents"]
    assert notes_found[0]["/T"] == "Ada Sample"
    # Without comments and with the changes rejected.
    asyncio.run(service.pdf(out, ExportOptions(accept=False)))
    reader = PdfReader(out)
    assert "new words" not in reader.pages[0].extract_text()
    assert not [
        a for a in reader.pages[0].get("/Annots", []) if a.get_object()["/Subtype"] == "/Text"
    ]


@needs_tectonic
def test_latex_export(tmp_path):
    service = _service(tmp_path)
    out = tmp_path / "paper.zip"
    asyncio.run(service.latex(out, ExportOptions()))
    z = zipfile.ZipFile(io.BytesIO(out.read_bytes()))
    names = set(z.namelist())
    assert {"main.tex", "main.pdf", "main.bbl", "references.bib", "figures/plot.png"} <= names
    assert not any(n.startswith("assets/") or n.endswith((".aux", ".log")) for n in names)
    main = z.read("main.tex").decode()
    assert "figures/plot.png" in main and "assets/" not in main
    assert '%[Sciribe comment · Ada Sample · 23 Dec 2026] on "red":' in main
    assert "%   ↳ Bo Test · 23 Dec 2026: Yes." in main
    assert "scins" not in main and "new words" in main
    bib = z.read("references.bib").decode()
    assert "smith2020" in bib and "unused2021" not in bib


def _rich() -> DocumentService:
    from sciribe.core.document.model import Affiliation, ListItem

    docs = _paper()
    doc = docs.document
    place = Affiliation(organisation="University of Somewhere", country="Norway")
    for b in doc.blocks:
        if b.type == "authors":
            b.affiliations = [place]
            b.authors[0].affiliations = [place.id]
            b.authors[0].email = "ada@example.org"
    ins, dele = Change("insertion", "c2", "AI"), Change("deletion", "c3", "Ada Sample")
    doc.blocks += [
        Block("abstract", paragraphs=[[Span("Abstract—", label=True), Span("We study things.")]]),
        Block(
            "keywords",
            [Span("Index Terms—", label=True)],
            keywords=["alpha", "beta"],
            keyword_changes=[None, ins],
        ),
        Block("heading", [Span("Method")], level=1),
        Block(
            "paragraph",
            [
                Span("Bold", bold=True),
                Span(" and "),
                Span("gone", change=dele),
                Span(" "),
                Span("a link", link="https://example.org"),
                Span(" note"),
                Span("", note=(Span("A footnote."),)),
                Span(" see "),
                Span("Fig.~\\ref{fig:plot}", latex=True),
                Span(" and "),
                Span("$x^2+1$", latex=True),
                Span(" and "),
                Span("\\eqref{eq:e}", latex=True),
                Span(" and "),
                Span("\\cite[p.~5]{smith2020}", latex=True),
                Span(" and Theorem~"),
                Span("\\ref{thm:m}", latex=True),
                Span(" and "),
                Span("\\ref{nowhere}", latex=True),
            ],
        ),
        Block(
            "list",
            items=[ListItem([Span("one")], ordered=True), ListItem([Span("two")], ordered=True)],
        ),
        Block("list", items=[ListItem([Span("dot")])]),
        Block("quote", paragraphs=[[Span("A quotation.")]]),
        Block(
            "latex",
            source="\\begin{equation}\n\\frac{a}{b} = \\sum_{i=1}^{n} x_i"
            "\\label{eq:e}\n\\end{equation}",
        ),
        Block("latex", source="\\begin{align}\na &= b\\\\\nc &= d\\nonumber\n\\end{align}"),
        Block("latex", source="\\begin{center}\\fbox{A box \\LaTeX{} draws}\\end{center}"),
        Block(
            "table",
            [Span("Results.")],
            columns=["l", "c"],
            key="tab:r",
            paragraphs=[[Span("Name")], [Span("Value")], [Span("x")], [Span("1")]],
        ),
        Block(
            "statement",
            env="theorem",
            title="Main",
            key="thm:m",
            children=[Block("paragraph", [Span("Every thing holds.")])],
        ),
        Block("pagebreak"),
        Block("references", [Span("References")]),
    ]
    doc.references = [
        {
            "id": "smith2020",
            "type": "article-journal",
            "title": "A cited paper",
            "author": [{"family": "Smith", "given": "J."}],
            "issued": {"date-parts": [[2020]]},
        }
    ]
    doc.comments.append(Comment("k2", "AI", "2026-12-23T12:00:00Z", "Resolved one.", resolved=True))
    method = next(b for b in doc.blocks if b.spans and b.spans[0].text == "Bold")
    method.spans[0] = Span("Bold", bold=True, comments=("k2",))
    return docs


@needs_tectonic
def test_word_export(tmp_path):
    import docx as python_docx

    service = ExportService(_rich(), PreviewService(build_root=tmp_path / "build"))

    async def drawn(cites):
        return {
            "texts": ["[1]"] * len(cites),
            "entries": [
                {"id": "smith2020", "label": "[1]", "html": "J. Smith, <i>A cited paper</i>, 2020."}
            ],
        }

    service.print_citations = drawn
    out = tmp_path / "paper.docx"
    notes = asyncio.run(service.docx(out, ExportOptions()))
    d = python_docx.Document(out)
    w_t = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
    # Every paragraph's text, fields' results and bookmarked numbers included.
    text = "\n".join("".join(t.text or "" for t in p._p.iter(w_t)) for p in d.paragraphs)
    xml = d.element.xml
    assert "Export paper" in text and "I. Results" in text and "II. Method" in text
    assert "Fig.\u00a01" in text and "(1)" in text  # cross-references as numbers
    assert "Theorem 1" in text and "(2)" in text  # the align's numbered line
    assert "[1]" in text and "J. Smith, A cited paper, 2020." in text
    assert "Theorem 1 (Main). Every thing holds." in text
    assert "<w:ins " in xml and "<w:del " in xml and "w:delText" in xml
    assert "m:oMath" in xml and "w:footnoteReference" in xml and "w:hyperlink" in xml
    assert "SEQ Figure" in xml and "SEQ Table" in xml
    assert "commentRangeStart" in xml
    styles = {p.style.name for p in d.paragraphs}
    assert {"Title", "Abstract", "Keywords", "Heading 1", "Caption", "Quotation"} <= styles
    names = set(d.part.package.parts and [str(p.partname) for p in d.part.package.parts])
    assert {"/word/footnotes.xml", "/word/comments.xml", "/word/commentsExtended.xml"} <= names
    assert len(d.inline_shapes) >= 2  # the figure and the LaTeX block's picture
    assert any("pictures of how they print" in n for n in notes.items)
    assert len(d.tables) == 1
    # Cross-references as Word's own: bookmarked numbers, REF fields to them.
    assert xml.count("<w:bookmarkStart") >= 4  # figure, table, equation, theorem, entry
    assert "REF _Ref" in xml and "SEQ Equation" in xml
    assert "Theorem\u00a01" in text or "Theorem 1" in text
    assert "??" in text and xml.count("REF _Ref") == 3  # \ref{nowhere}: plain text
    # A citation links to its entry in the reference list.
    anchors = re.findall(r'w:anchor="(_Ref\d+)"', xml)
    assert anchors and f'w:name="{anchors[0]}"' in xml
    assert "ZOTERO" not in xml

    # Chosen when saving: citations as Zotero's fields.
    out = tmp_path / "zotero.docx"
    notes = asyncio.run(service.docx(out, ExportOptions(zotero=True)))
    d = python_docx.Document(out)
    xml = d.element.xml
    assert "ADDIN ZOTERO_ITEM CSL_CITATION" in xml and "ZOTERO_BIBL" in xml
    codes = [t for t in re.findall(r"<w:instrText[^>]*>([^<]+)<", xml) if "ZOTERO_ITEM" in t]
    cited = [json.loads(html.unescape(c).split("CSL_CITATION", 1)[1]) for c in codes]
    item = next(c["citationItems"][0] for c in cited if "locator" in c["citationItems"][0])
    assert item["itemData"]["title"] == "A cited paper"
    assert item["locator"] == "5" and item["label"] == "page"
    assert 'w:anchor="' not in xml  # Zotero's fields, no links
    names = [str(p.partname) for p in d.part.package.parts]
    assert "/docProps/custom.xml" in names
    custom = next(p for p in d.part.package.parts if str(p.partname) == "/docProps/custom.xml")
    assert b"ZOTERO_PREF_1" in custom.blob and b"fieldType" in custom.blob
    assert any("Zotero fields" in n for n in notes.items)
