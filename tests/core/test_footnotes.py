"""Footnotes (PLAN.md §2.9, Phase 5 step 7a): a span holding the note's text, written
as \\footnote{…}, read back from LaTeX, kept in the file and the Word view's JSON, and
tracked as a whole or inside."""

from sciribe.core.document.model import Block, Change, Document, Span, accepted_spans
from sciribe.core.document.prosemirror import blocks_from_json, document_to_json
from sciribe.core.fileformat.sciribe_file import _span, _span_json
from sciribe.core.latex.parser import parse_chunk
from sciribe.core.latex.writer import inline, write_document
from sciribe.services.document import DocumentService


def note(*spans, change=None):
    return Span("", change=change, note=tuple(spans))


def test_latex_round_trip():
    block = parse_chunk(r"Cells change\footnote{See \textbf{Smith} \cite{s1}.} over time.")
    assert [s.text for s in block.spans] == ["Cells change", "", " over time."]
    fn = block.spans[1].note
    assert [(s.text, s.bold, s.latex) for s in fn] == [
        ("See ", False, False),
        ("Smith", True, False),
        (" ", False, False),
        (r"\cite{s1}", False, True),
        (".", False, False),
    ]
    assert inline(block.spans) == r"Cells change\footnote{See \textbf{Smith} \cite{s1}.} over time."


def test_nested_or_odd_footnotes_stay_latex():
    block = parse_chunk(r"a\footnote{x\footnote{y}} b")
    assert block.spans[1].latex and block.spans[1].note is None
    block = parse_chunk(r"a\footnote[3]{x} b")
    assert block.spans[1].latex


def test_notes_never_merge():
    spans = accepted_spans([Span("a"), note(Span("1")), note(Span("1")), Span("b")])
    assert [s.note for s in spans] == [None, (Span("1"),), (Span("1"),), None]


def test_file_and_word_view_round_trip():
    span = note(Span("A "), Span("note", italic=True), change=Change("insertion", "c1", "Ada"))
    assert _span(_span_json(span)) == span
    doc = Document([Block("paragraph", [Span("Text"), span, Span(" more.")])])
    json = document_to_json(doc)
    para = json["content"][0]
    fn = para["content"][1]
    assert fn["type"] == "footnote"
    assert fn["marks"] == [{"type": "insertion", "attrs": {"changeId": "c1", "author": "Ada"}}]
    assert [n["text"] for n in fn["content"]] == ["A ", "note"]
    back = blocks_from_json(json)
    assert back[0].spans == doc.blocks[0].spans


def test_an_empty_footnote_is_kept():
    doc = Document([Block("paragraph", [Span("Text"), note()])])
    back = blocks_from_json(document_to_json(doc))
    assert back[0].spans[1].note == ()
    assert inline(back[0].spans) == r"Text\footnote{}"


def _para(*spans):
    return Document([Block("paragraph", list(spans))])


def test_tracked_footnotes_through_the_latex_view():
    ada = lambda kind, cid: Change(kind, cid, "Ada")  # noqa: E731
    doc = _para(
        Span("One"),
        note(Span("new"), change=ada("insertion", "n1")),
        Span(" two"),
        note(Span("old"), change=ada("deletion", "n2")),
        Span(" three"),
        note(Span("kept "), Span("added", change=ada("insertion", "n3"))),
    )
    docs = DocumentService(doc)
    source = docs.latex_source()
    assert r"One\footnote{new} two three\footnote{kept added}" in source
    changes = docs.latex_changes()
    shown = {source[r["from"] : r["to"]] for r in changes["ranges"] if r["kind"] == "ins"}
    assert shown == {r"\footnote{new}", "added"}
    assert {d["latex"] for d in changes["deleted"].values()} == {r"\footnote{old}"}
    assert docs.update_from_latex(source, changes).ok
    spans = docs.document.blocks[0].spans
    notes = [s for s in spans if s.note is not None]
    assert [(s.change.kind if s.change else None) for s in notes] == [
        "insertion",
        "deletion",
        None,
    ]
    assert notes[0].note == (Span("new"),)
    assert notes[2].note == (Span("kept "), Span("added", change=ada("insertion", "n3")))


def test_the_preview_marks_footnote_changes():
    doc = _para(
        Span("One"),
        note(Span("new"), change=Change("insertion", "n1", "Ada")),
        note(Span("old"), change=Change("deletion", "n2", "Ada")),
        note(Span("a"), Span("b", change=Change("insertion", "n3", "Ada"))),
    )
    latex = write_document(doc, marks=True).text
    assert r"One\footnote{\scins{n1}{new}}\scdel{n2}\footnote{a\scins{n3}{b}}" in latex


def test_a_footnote_edit_changes_the_block():
    a = Block("paragraph", [Span("Text"), note(Span("one"))])
    b = Block("paragraph", [Span("Text"), note(Span("two"))])
    assert a.content_hash() != b.content_hash()
