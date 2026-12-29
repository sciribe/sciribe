"""Statements (Phase 5 step 4b-1): theorems, lemmas, definitions and proofs as blocks of
paragraphs (with equations and lists inside, step 4b-1b), through the Word view, the
file, the LaTeX written and read back, and as whole tracked changes."""

from pathlib import Path

from sciribe.core.document.model import Block, Change, Document, Span, without_pending
from sciribe.core.document.prosemirror import blocks_from_json, document_to_json
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.core.latex.parser import parse_chunk
from sciribe.core.latex.sync import LatexSync
from sciribe.core.latex.writer import block_packages, block_to_latex, write_document

NEW = Change("insertion", "c1", "Ann")
GONE = Change("deletion", "c2", "Bob")


def _statement(text: str, change: Change | None = None, env: str = "theorem") -> Block:
    return Block("statement", children=[_p(Span(text))], env=env, change=change)


def _p(*spans: Span) -> Block:
    return Block("paragraph", list(spans))


def _paper() -> Document:
    named = Block(
        "statement",
        children=[_p(Span("Let "), Span("$x$", latex=True), Span(" be real.")), _p(Span("Then."))],
        env="lemma",
        title="Cauchy",
        key="lem:c",
    )
    return Document(
        blocks=[
            Block("paragraph", [Span("One.")]),
            _statement("New one", NEW),
            named,
            _statement("Old one", GONE),
            _statement("Clear.", env="proof"),
        ]
    )


def test_written_and_read_back() -> None:
    block = _paper().blocks[2]
    latex = block_to_latex(block)
    assert latex == "\\begin{lemma}[Cauchy]\\label{lem:c}\nLet $x$ be real.\n\nThen.\n\\end{lemma}"
    back = parse_chunk(latex)
    assert (back.type, back.env, back.title, back.key) == ("statement", "lemma", "Cauchy", "lem:c")
    assert [[s.text for s in p.spans] for p in back.children] == [
        ["Let ", "$x$", " be real."],
        ["Then."],
    ]
    # Short names are kept as written; a starred one stays LaTeX.
    assert parse_chunk("\\begin{thm}\nA.\n\\end{thm}").env == "thm"
    assert parse_chunk("\\begin{theorem*}\nA.\n\\end{theorem*}").type == "latex"


def test_through_the_word_view_and_the_file(tmp_path: Path) -> None:
    paper = _paper()
    for blocks in (blocks_from_json(document_to_json(paper)), None):
        if blocks is None:
            path = tmp_path / "p.sciribe"
            write(paper, path)
            blocks = read(path).document.blocks
        named = blocks[2]
        assert (named.env, named.title, named.key, named.text) == (
            "lemma",
            "Cauchy",
            "lem:c",
            "Let $x$ be real.\nThen.",
        )
        assert [b.change for b in blocks] == [None, NEW, None, GONE, None]


def test_amsthm_and_the_kinds_the_paper_uses() -> None:
    lines = block_packages(_paper())
    assert lines[0] == "\\usepackage{amsthm}"
    assert any("\\newtheorem{theorem}{Theorem}" in line for line in lines)
    assert any("\\newtheorem{lemma}{Lemma}" in line for line in lines)


def test_whole_changes_pending_exported_and_rejected() -> None:
    paper = _paper()
    assert {"c1", "c2"} <= paper.pending_changes()
    body = write_document(paper).body
    assert "New one" in body and "Old one" not in body
    rejected = without_pending(paper)
    assert [b.text for b in rejected.blocks if b.type == "statement"][1:] == ["Old one", "Clear."]
    marked = write_document(paper, marks=True).body
    assert "\\scdelblock{c2}" in marked and "Old one" not in marked
    assert "\\begin{theorem}\n\\scins{c1}" in marked or "\\scins" in marked.split("New one")[0]


def test_the_latex_view_shows_them_and_reads_them_back() -> None:
    paper = _paper()
    sync = LatexSync()
    text = sync.render(paper).text
    assert "New one" in text and "Old one" not in text
    changes = sync.changes()
    assert [r["kind"] for r in changes["ranges"]] == ["ins", "del"]
    assert sync.apply(paper, text.replace("Clear.", "Clear!"), changes).ok  # after them
    assert [b.change for b in paper.blocks] == [None, NEW, None, GONE, None]
    assert paper.blocks[2].title == "Cauchy"


def test_references_to_them_read_back_as_chips() -> None:
    """Theorem~\\ref{…} (step 4b-2): one piece, as a figure's reference is."""
    block = parse_chunk("By Theorem~\\ref{thm:a} and Corollary~\\ref{cor:b}.")
    pieces = [s.text for s in block.spans if s.latex]
    assert pieces == ["Theorem~\\ref{thm:a}", "Corollary~\\ref{cor:b}"]


def test_equations_and_lists_inside() -> None:
    """Step 4b-1b: an equation or a list sits on its own lines, no paragraph break
    around it; read back as the same blocks, through the Word view and the file too."""
    latex = (
        "\\begin{theorem}\\label{thm:s}\nFor all $n$,\n\\begin{equation}\\label{eq:s}\n"
        "\\sum_{i=1}^n i = \\frac{n(n+1)}{2}\n\\end{equation}\nand moreover\n"
        "\\begin{enumerate}\n\\item one\n\\item two\n\\end{enumerate}\n"
        "\\begin{align}\na &= b \\\\\n\\begin{split}c\\end{split}\n\\end{align}\n"
        "Done.\n\\end{theorem}"
    )
    block = parse_chunk(latex)
    assert block.type == "statement" and block.key == "thm:s"
    assert [c.type for c in block.children] == [
        "paragraph",
        "latex",
        "paragraph",
        "list",
        "latex",
        "paragraph",
    ]
    assert block.children[1].source.startswith("\\begin{equation}\\label{eq:s}")
    assert "\\begin{split}" in block.children[4].source
    assert block_to_latex(block) == latex
    # A blank line after an equation is not kept (the Word view has no place for it).
    spaced = parse_chunk(latex.replace("\\end{align}\n", "\\end{align}\n\n"))
    assert block_to_latex(spaced) == latex
    # Starting with an equation: an empty paragraph first (the Word view's), not written.
    first = parse_chunk("\\begin{lemma}\n\\[ x \\]\nso.\n\\end{lemma}")
    assert [c.type for c in first.children] == ["paragraph", "latex", "paragraph"]
    assert block_to_latex(first) == "\\begin{lemma}\n\\[ x \\]\nso.\n\\end{lemma}"
    paper = Document(blocks=[block])
    again = blocks_from_json(document_to_json(paper))[0]
    assert block_to_latex(again) == latex


def test_inside_through_the_file_and_tracked(tmp_path: Path) -> None:
    block = parse_chunk(
        "\\begin{lemma}\nA:\n\\begin{itemize}\n\\item b\n\\end{itemize}\n\\end{lemma}"
    )
    path = tmp_path / "p.sciribe"
    write(Document(blocks=[block]), path)
    back = read(path).document.blocks[0]
    assert [c.type for c in back.children] == ["paragraph", "list", "paragraph"]
    assert back.content_hash() == block.content_hash()
    # Typed in the LaTeX view with Track changes on: pending inside, in its list item.
    paper = Document(blocks=[back])
    sync = LatexSync()
    text = sync.render(paper).text
    at = text.index("\\item b") + len("\\item ")
    changes = sync.changes()
    changes["ranges"].append({"kind": "ins", "id": "t9", "from": at, "to": at + 4})
    changes["authors"]["t9"] = "Ann"
    assert sync.apply(paper, text[:at] + "big " + text[at:], changes).ok
    item = paper.blocks[0].children[1].items[0]
    assert [(s.text, s.change and s.change.change_id) for s in item.spans] == [
        ("big ", "t9"),
        ("b", None),
    ]
    assert "t9" in paper.pending_changes()
    assert without_pending(paper).blocks[0].children[1].items[0].spans[0].text == "b"
