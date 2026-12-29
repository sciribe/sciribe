"""Column breaks (PLAN.md §2.9, Phase 5 step 7c): \\newpage, the next column."""

from sciribe.core.document.model import Block, Document, Span
from sciribe.core.document.prosemirror import blocks_from_json, document_to_json
from sciribe.core.latex.parser import parse_chunk
from sciribe.core.latex.writer import block_to_latex, write_document
from sciribe.services.preview import _has_no_text


def test_written_and_read_back():
    block = Block("columnbreak")
    assert block_to_latex(block) == "\\newpage"
    assert parse_chunk("\\newpage").type == "columnbreak"
    assert parse_chunk("\\clearpage").type == "pagebreak"


def test_word_view_round_trip():
    doc = Document(
        [Block("paragraph", [Span("A.")]), Block("columnbreak"), Block("paragraph", [Span("B.")])]
    )
    json = document_to_json(doc)
    assert json["content"][1]["type"] == "columnBreak"
    assert [b.type for b in blocks_from_json(json)] == ["paragraph", "columnbreak", "paragraph"]


def test_a_column_break_alone_prints_nothing():
    assert _has_no_text(write_document(Document([Block("columnbreak")])).text)
