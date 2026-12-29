"""Whole tables and figures as tracked changes (Phase 5 step 3d): the block's pending
change through the Word view, the file, LaTeX written three ways and the LaTeX view."""

from pathlib import Path

from sciribe.core.document.model import (
    Block,
    Change,
    Document,
    SourceChange,
    Span,
    without_pending,
)
from sciribe.core.document.prosemirror import blocks_from_json, document_to_json
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.core.latex.sync import LatexSync
from sciribe.core.latex.writer import write_document

NEW = Change("insertion", "c1", "Ann")
GONE = Change("deletion", "c2", "Bob")


def _table(caption: str, change: Change | None) -> Block:
    cells = [[Span("A")], [Span("B")], [Span("1")], [Span("2")]]
    key = "tab:" + caption.split()[0].lower()
    return Block(
        "table", [Span(caption)], paragraphs=cells, columns=["l", "c"], key=key, change=change
    )


def _figure(caption: str, change: Change | None) -> Block:
    return Block("image", [Span(caption)], asset="a1/plot.png", key="fig:x", change=change)


def _paper(make=_table) -> Document:
    return Document(
        blocks=[
            Block("paragraph", [Span("One.")]),
            make("New one", NEW),
            Block("paragraph", [Span("Mid.")]),
            make("Old one", GONE),
            Block("paragraph", [Span("Two.")]),
        ]
    )


def test_the_change_goes_through_the_word_view_and_the_file(tmp_path: Path) -> None:
    for make in (_table, _figure):
        paper = _paper(make)
        back = blocks_from_json(document_to_json(paper))
        assert [b.change for b in back] == [None, NEW, None, GONE, None]
        path = tmp_path / "p.sciribe"
        write(paper, path)
        assert [b.change for b in read(path).document.blocks] == [None, NEW, None, GONE, None]


def test_the_change_is_part_of_the_content() -> None:
    assert _table("T", NEW).content_hash() != _table("T", None).content_hash()


def test_exported_as_accepted_and_without_pending_as_rejected() -> None:
    body = write_document(_paper()).body
    assert "New one" in body and "Old one" not in body and "\\scdel" not in body
    rejected = without_pending(_paper())
    assert [(b.type, b.change) for b in rejected.blocks if b.type == "table"] == [("table", None)]
    assert rejected.blocks[2].spans[0].text == "Old one"


def test_the_marked_preview_marks_the_tabular_and_the_image() -> None:
    body = write_document(_paper(), marks=True).body
    assert "\\scins{c1}{%\n\\begin{tabular}" in body and "\\end{tabular}}\n\\end{table}" in body
    assert "\\scdelblock{c2}" in body and "Old one" not in body
    body = write_document(_paper(_figure), marks=True).body
    assert "\\scins{c1}{%\n\\includegraphics[width=\\columnwidth]{assets/a1/plot.png}}" in body


def test_the_latex_view_shows_them_and_reads_them_back() -> None:
    for make in (_table, _figure):
        paper = _paper(make)
        sync = LatexSync()
        text = sync.render(paper).text
        assert "New one" in text and "Old one" not in text
        changes = sync.changes()
        kinds = [r["kind"] for r in changes["ranges"]]
        assert kinds == ["ins", "del"]
        (deleted,) = changes["deleted"].values()
        assert deleted["id"] == "c2" and "Old one" in deleted["latex"]
        # An edit elsewhere: both stay pending.
        assert sync.apply(paper, text.replace("Two.", "Second."), changes).ok
        assert [b.change for b in paper.blocks] == [None, NEW, None, GONE, None]


def test_edited_in_the_latex_view_a_new_table_stays_new() -> None:
    paper = _paper()
    sync = LatexSync()
    text = sync.render(paper).text
    changes = sync.changes()
    start = text.index("\\caption{New one}")
    # The caption retyped inside the insertion (the view maps its range through it).
    text = text.replace("\\caption{New one}", "\\caption{New ones}")
    for r in changes["ranges"]:
        if r["kind"] == "ins":
            r["to"] += 1
        elif r["at"] > start:
            r["at"] += 1
    assert sync.apply(paper, text, changes).ok
    table = paper.blocks[1]
    assert (table.type, table.spans[0].text, table.change) == ("table", "New ones", NEW)
    assert paper.blocks[3].change == GONE


def test_an_equation_deleted_as_a_whole() -> None:
    """Step 4a-1: a LaTeX block deleted with Track changes on keeps its source as one
    pending deletion; exported as gone, read back from the LaTeX view as it was."""
    source = "\\begin{equation}\nE = mc^2\n\\end{equation}"
    gone = SourceChange("deletion", "c3", "Ann", 0, 0, source)
    paper = Document(
        blocks=[
            Block("paragraph", [Span("One.")]),
            Block("latex", source="", source_changes=[gone]),
            Block("paragraph", [Span("Two.")]),
        ]
    )
    assert write_document(paper).body == "One.\n\nTwo."
    sync = LatexSync()
    text = sync.render(paper).text
    assert "mc^2" not in text
    changes = sync.changes()
    assert [r["kind"] for r in changes["ranges"]] == ["del"]
    assert sync.apply(paper, text.replace("Two.", "Second."), changes).ok
    block = paper.blocks[1]
    assert (block.type, block.source, block.source_changes) == ("latex", "", [gone])
    rejected = without_pending(paper)
    assert rejected.blocks[1].source == source


def test_an_empty_equation_has_no_blank_line() -> None:
    """A blank line in maths is an error: it becomes a "%" line, in the paper and in
    the LaTeX view's preview, the lines keeping their numbers (step 4a-1)."""
    from sciribe.core.latex.writer import block_to_latex, tidy_maths

    empty = Block("latex", source="\\begin{equation}\n\n\\end{equation}")
    assert block_to_latex(empty) == "\\begin{equation}\n%\n\\end{equation}"
    two = Block("latex", source="\\begin{align}\na &= b \\\\\n  \nc &= d\n\\end{align}")
    assert block_to_latex(two) == "\\begin{align}\na &= b \\\\\n%\nc &= d\n\\end{align}"
    # A whole text (the LaTeX view): each equation tidied, paragraphs kept.
    text = "A \\\\[2pt]\n\nB.\n\\begin{equation}\nx\n\\end{equation}\n\nC.\n\\[\n\n\\]\n"
    want = "A \\\\[2pt]\n\nB.\n\\begin{equation}\nx\n\\end{equation}\n\nC.\n\\[\n%\n\\]\n"
    assert tidy_maths(text) == want
    other = Block("latex", source="\\begin{verbatim}\na\n\nb\n\\end{verbatim}")
    assert block_to_latex(other) == other.source
