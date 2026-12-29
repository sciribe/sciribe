"""Page settings (PLAN.md §2.9, Phase 5 step 7b): page numbers, the first-page footer
and the running header, written as the template allows; saved with the paper."""

from sciribe.core.document.model import Block, Document, PageSettings, Span
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.core.latex.templates import get_template
from sciribe.core.latex.writer import document_preamble, page_lines


def _doc(**pages):
    return Document([Block("paragraph", [Span("Text.")])], pages=PageSettings(**pages))


def test_ieee_writes_nothing_by_default():
    doc = _doc()
    assert page_lines(doc, get_template(doc.template)) == []
    assert "pagestyle" not in document_preamble(doc)


def test_ieee_page_numbers_number_page_one_too():
    lines = page_lines(_doc(numbers=True), get_template("ieee-conference"))
    assert "\\AtBeginDocument{\\pagestyle{plain}}" in lines
    assert "\\apptocmd{\\maketitle}{\\thispagestyle{plain}}{}{}" in lines


def test_ieee_footer_escaped_and_page_one_left_to_it():
    lines = page_lines(
        _doc(numbers=True, footer="979-8 $31.00 & 50% ©2025 IEEE"),
        get_template("ieee-conference"),
    )
    text = "\n".join(lines)
    assert "\\IEEEoverridecommandlockouts" in text
    assert (
        "\\IEEEpubid{\\makebox[\\columnwidth]{979-8 \\$31.00 \\& 50\\% ©2025 IEEE\\hfill}" in text
    )
    assert "thispagestyle" not in text  # page 1 carries the footer, not a number


def test_ieee_has_no_running_header():
    assert get_template("ieee-conference").pages.header == ""
    assert page_lines(_doc(header="Short title"), get_template("ieee-conference")) == []


def test_saved_with_the_paper(tmp_path):
    doc = _doc(numbers=True, footer="©2025 IEEE")
    write(doc, tmp_path / "p.sciribe")
    assert read(tmp_path / "p.sciribe").document.pages == PageSettings(True, "", "©2025 IEEE", "")
    write(_doc(), tmp_path / "q.sciribe")
    assert read(tmp_path / "q.sciribe").document.pages == PageSettings()
