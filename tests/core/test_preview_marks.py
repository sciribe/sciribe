"""Pending changes marked in the preview (PLAN.md §2.3)."""

from sciribe.core.document.model import Block, Change, Document, Span, without_pending
from sciribe.core.latex.writer import MARK_URL, write_document
from sciribe.services.document import DocumentService


def ins(text: str, change_id: str, author: str = "AI") -> Span:
    return Span(text, change=Change("insertion", change_id, author))


def dele(text: str, change_id: str, author: str = "AI") -> Span:
    return Span(text, change=Change("deletion", change_id, author))


def paper() -> Document:
    return Document(
        [
            Block("title", [Span("Soil "), ins("Moisture", "t1")]),
            Block(
                "keywords",
                keywords=["soil", "drought", "tillage"],
                keyword_changes=[
                    None,
                    Change("insertion", "k1", "AI"),
                    Change("deletion", "k2", "Ada"),
                ],
            ),
            Block(
                "paragraph",
                [
                    Span("We "),
                    dele("dont", "c1"),
                    ins("do not", "c1"),
                    Span(" expect "),
                    dele("a lot of ", "c2", "Ada"),
                    Span("change."),
                ],
            ),
        ]
    )


def test_marks_wrap_insertions_and_mark_deletions_once():
    text = write_document(paper(), marks=True).text
    assert MARK_URL in text and "\\newcommand{\\scins}" in text
    assert "\\title{Soil \\scins{t1}{Moisture}}" in text
    # A replacement is marked by its inserted text only; a deletion alone gets a marker.
    assert "We \\scins{c1}{do not} expect \\scdel{c2}change." in text
    assert "dont" not in text and "a lot of" not in text
    # Keyword chips: insertions marked, deletions left out.
    assert "soil, \\scins{k1}{drought}" in text and "tillage" not in text


def test_no_marks_in_the_ordinary_latex():
    text = write_document(paper()).text
    assert "scins" not in text and "scdel" not in text and MARK_URL not in text
    assert "We do not expect change." in text


def test_without_pending_rejects_everything():
    original = paper()
    document = without_pending(original)
    assert not document.pending_changes()
    text = write_document(document).text
    assert "\\scins" not in text and "Moisture" not in text
    assert "We dont expect a lot of change." in text
    assert "soil, tillage" in text and "drought" not in text
    assert [b.id for b in document.blocks] == [b.id for b in original.blocks]
    assert original.pending_changes()  # the paper itself is unchanged


def test_preview_source_and_authors():
    docs = DocumentService(paper())
    marked = docs.preview_source(True)
    assert "\\scins{c1}" in marked
    assert docs.preview_last.text == marked
    plain = docs.preview_source(False)
    assert "scins" not in plain and "We dont expect" in plain
    assert docs.pending_authors() == {"t1": "AI", "k1": "AI", "k2": "Ada", "c1": "AI", "c2": "Ada"}
    # The LaTeX view's text is never marked.
    assert "scins" not in docs.latex_source()


def test_no_mark_preamble_without_pending_changes():
    docs = DocumentService(Document([Block("paragraph", [Span("Plain.")])]))
    assert "scins" not in docs.preview_source(True)
