"""Cross-references (Phase 5 step 2a): heading keys and Fig.~\\ref{…} pieces."""

from pathlib import Path

from sciribe.core.document.model import Block, Document, Span
from sciribe.core.document.prosemirror import blocks_from_json, document_to_json
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.core.latex.parser import parse_chunk
from sciribe.core.latex.templates import get_template
from sciribe.core.latex.writer import block_to_latex


def test_a_heading_keeps_its_key_as_a_label() -> None:
    block = Block("heading", [Span("Method")], level=2, key="sec:method")
    assert block_to_latex(block) == "\\subsection{Method}\\label{sec:method}"
    back = parse_chunk("\\subsection{Method}\\label{sec:method}")
    assert (back.type, back.level, back.key, back.text) == ("heading", 2, "sec:method", "Method")
    assert parse_chunk("\\section{Method} more").type == "latex"
    assert blocks_from_json(document_to_json(Document(blocks=[block])))[0].key == "sec:method"


def test_a_heading_key_is_saved(tmp_path: Path) -> None:
    path = tmp_path / "p.sciribe"
    write(Document(blocks=[Block("heading", [Span("Intro")], key="sec:intro")]), path)
    assert read(path).document.blocks[0].key == "sec:intro"


def test_a_cross_reference_with_its_name_is_one_piece() -> None:
    text = "See Fig.~\\ref{fig:a}, Section~\\ref{sec:b} and \\ref{c}."
    block = parse_chunk(text)
    pieces = [s.text for s in block.spans if s.latex]
    assert pieces == ["Fig.~\\ref{fig:a}", "Section~\\ref{sec:b}", "\\ref{c}"]
    assert block_to_latex(block) == text
    # A name ends at a word boundary: "AFig.~\ref" is not "Fig."
    assert [s.text for s in parse_chunk("xFig.~\\ref{a}").spans if s.latex] == ["\\ref{a}"]


def test_an_equation_reference_is_one_piece() -> None:
    """Step 4a-2: \\eqref alone, and with a name (Eq.~\\eqref{…})."""
    text = "By \\eqref{eq:a} and Eq.~\\eqref{eq:b}."
    block = parse_chunk(text)
    assert [s.text for s in block.spans if s.latex] == ["\\eqref{eq:a}", "Eq.~\\eqref{eq:b}"]
    assert block_to_latex(block) == text
    assert get_template("ieee-conference").equation_ref_name == ""


def test_the_template_names_and_numbers_sections() -> None:
    ieee = get_template("ieee-conference")
    assert (ieee.figure_name, ieee.section_name, ieee.section_numbers) == (
        "Fig.",
        "Section",
        "roman",
    )


# Step 2b: the paper's figure name.


def _paper_with_references() -> Document:
    return Document(
        blocks=[
            Block("paragraph", [Span("See "), Span("Fig.~\\ref{fig:a}", latex=True), Span(".")]),
            Block("paragraph", [Span("Section~\\ref{sec:b}", latex=True)]),
            Block("latex", source="As in Fig.~\\ref{fig:a} and xFig.~\\ref{fig:a}"),
        ]
    )


def test_the_figure_name_renames_the_references(tmp_path: Path) -> None:
    from sciribe.services.document import DocumentService

    docs = DocumentService()
    docs.document = _paper_with_references()
    assert docs.figure_name == "Fig."  # IEEE's
    assert docs.set_figure_name("Figure") == "Fig."
    blocks = docs.document.blocks
    assert blocks[0].spans[1].text == "Figure~\\ref{fig:a}"
    assert blocks[1].spans[0].text == "Section~\\ref{sec:b}"
    assert blocks[2].source == "As in Figure~\\ref{fig:a} and xFig.~\\ref{fig:a}"
    assert "\\renewcommand{\\figurename}" not in docs.latex_source()
    assert docs.set_figure_name("Figure") is None  # no change
    # The template's again: stored as "" (it follows the template).
    assert docs.set_figure_name("Fig.") == "Figure"
    assert docs.document.figure_name == ""
    assert "\\renewcommand{\\figurename}{Fig.}" in docs.latex_source()
    assert blocks[0].spans[1].text == "Fig.~\\ref{fig:a}"


def test_the_figure_name_is_saved(tmp_path: Path) -> None:
    path = tmp_path / "p.sciribe"
    write(Document(figure_name="Figure"), path)
    assert read(path).document.figure_name == "Figure"
    write(Document(), path)
    assert read(path).document.figure_name == ""
