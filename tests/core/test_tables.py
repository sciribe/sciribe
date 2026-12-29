"""Tables (Phase 5 step 3a): the block, the Word view's nodes, the file, LaTeX both ways."""

from pathlib import Path

import pytest

from sciribe.core.document.model import Block, Document, Span
from sciribe.core.document.prosemirror import blocks_from_json, document_to_json
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.core.latex.parser import parse_chunk, split_chunks
from sciribe.core.latex.templates import Template, get_template
from sciribe.core.latex.writer import block_to_latex


def _table(lines: str = "booktabs", rows: int = 3) -> Block:
    cells = [[Span("Method")], [Span("Acc. & time", bold=True)]]
    for r in range(1, rows):
        cells += [[Span(f"Ours {r}")], [Span(f"9{r}.2")]]
    return Block(
        "table",
        [Span("Results on "), Span("\\cite{a}", latex=True)],
        paragraphs=cells,
        columns=["l", "r"],
        lines=lines,
        key="tab:results",
    )


def test_a_table_is_written_in_the_template_lines() -> None:
    assert block_to_latex(_table("booktabs")) == "\n".join(
        [
            "\\begin{table}",
            "\\centering",
            "\\caption{Results on \\cite{a}}\\label{tab:results}",
            "\\begin{tabular}{lr}",
            "\\toprule",
            "Method & \\textbf{Acc. \\& time} \\\\",
            "\\midrule",
            "Ours 1 & 91.2 \\\\",
            "Ours 2 & 92.2 \\\\",
            "\\bottomrule",
            "\\end{tabular}",
            "\\end{table}",
        ]
    )
    grid = block_to_latex(_table("grid"))
    assert "\\begin{tabular}{|l|r|}" in grid
    assert grid.count("\\hline") == 4  # above, under each of the three rows
    assert block_to_latex(_table("rules")).count("\\hline") == 3


@pytest.mark.parametrize("lines", ["booktabs", "rules", "grid"])
@pytest.mark.parametrize("rows", [1, 2, 3])
def test_a_table_is_read_back(lines: str, rows: int) -> None:
    table = _table(lines, rows)
    table.wide = lines == "grid"
    latex = block_to_latex(table)
    back = parse_chunk(latex)
    assert back.type == "table"
    assert (back.columns, back.lines, back.key, back.wide) == (
        ["l", "r"],
        lines,
        "tab:results",
        table.wide,
    )
    assert back.paragraphs == table.paragraphs
    assert back.spans == table.spans
    assert block_to_latex(back) == latex


def test_hand_edits_come_back_and_other_tables_stay_latex() -> None:
    edited = block_to_latex(_table()).replace("Ours 1", "Theirs").replace("{lr}", "{cc}")
    back = parse_chunk(edited)
    assert (back.type, back.columns, back.paragraphs[2][0].text) == ("table", ["c", "c"], "Theirs")
    for other in [
        block_to_latex(_table()).replace("{lr}", "{p{2cm}r}"),  # a paragraph column
        block_to_latex(_table()).replace("\\midrule\n", ""),  # rules of no kind
        block_to_latex(_table()).replace("91.2 \\\\", "91.2 & 3 \\\\"),  # a cell too many
        block_to_latex(_table("grid")).replace("{|l|r|}", "{lr}"),
    ]:
        assert parse_chunk(other).type == "latex"


def test_a_table_touching_a_paragraph_is_its_own_block() -> None:
    chunks = split_chunks("Text before.\n" + block_to_latex(_table()) + "\nText after.")
    assert [parse_chunk(c).type for c in chunks] == ["paragraph", "table", "paragraph"]


def test_a_table_in_the_word_view_and_the_file(tmp_path: Path) -> None:
    table = _table("grid")
    back = blocks_from_json(document_to_json(Document(blocks=[table])))[0]
    assert (back.type, back.columns, back.lines, back.key) == (
        "table",
        ["l", "r"],
        "grid",
        "tab:results",
    )
    assert back.paragraphs == table.paragraphs and back.spans == table.spans
    path = tmp_path / "p.sciribe"
    write(Document(blocks=[table]), path)
    saved = read(path).document.blocks[0]
    assert (saved.columns, saved.lines, saved.paragraphs) == (
        table.columns,
        "grid",
        table.paragraphs,
    )
    assert table.content_hash() != _table("booktabs").content_hash()
    assert "Ours 1\t91.2" in table.text


def test_the_template_says_how_tables_look() -> None:
    ieee = get_template("ieee-conference")
    assert (ieee.table_name, ieee.table_numbers, ieee.table_lines, ieee.table_sample) == (
        "TABLE",
        "roman",
        "grid",
        True,
    )
    # A template whose sample shows no table: booktabs (decided with the user).
    fields = Template.__dataclass_fields__
    assert (fields["table_lines"].default, fields["table_sample"].default) == ("booktabs", False)


# Step 3b: tables typed by hand.

HAND = """\\begin{table}[htbp]
\\begin{center}
\\caption{Hand made\\label{tab:hand}}
\\begin{tabular}{| c | r |}
\\hline
\\textbf{A} & B \\\\
\\hline
1 & 2 \\\\
\\hline
\\end{tabular}
\\end{center}
\\end{table}"""


def test_a_hand_made_table_is_read_with_its_lines_and_placement() -> None:
    block = parse_chunk(HAND)
    assert (block.type, block.lines, block.columns, block.key, block.placement) == (
        "table",
        "grid",
        ["c", "r"],
        "tab:hand",
        "htbp",
    )
    assert block.paragraphs[0] == [Span("A", bold=True)]
    written = block_to_latex(block)
    assert written.startswith(
        "\\begin{table}[htbp]\n\\centering\n\\caption{Hand made}\\label{tab:hand}"
    )
    assert parse_chunk(written).paragraphs == block.paragraphs
    # The label after the tabular; booktabs in an IEEE paper stays booktabs.
    after = (
        block_to_latex(_table())
        .replace("\\label{tab:results}", "")
        .replace("\\end{tabular}", "\\end{tabular}\n\\label{tab:after}")
    )
    back = parse_chunk(after)
    assert (back.type, back.key, back.lines) == ("table", "tab:after", "booktabs")


@pytest.mark.parametrize(
    "change",
    [
        ("\\caption{Hand made\\label{tab:hand}}\n", ""),  # no caption
        ("\\begin{center}\n", ""),  # not centred
        ("1 & 2 \\\\", "\\multicolumn{2}{c}{1} \\\\"),  # merged, not as Sciribe writes it
        ("\\textbf{A} & B \\\\", "\\textbf{A} & B \\\\[2pt]"),  # spacing
        ("\\hline\n1", "\\hline\\hline\n1"),  # a double rule
        ("\\end{tabular}\n", "\\end{tabular}\nA note.\n"),  # text after it
    ],
)
def test_other_hand_made_tables_stay_latex(change: tuple[str, str]) -> None:
    assert change[0] in HAND
    assert parse_chunk(HAND.replace(*change)).type == "latex"


def test_the_placement_is_kept_through_the_word_view_and_the_file(tmp_path: Path) -> None:
    block = parse_chunk(HAND)
    back = blocks_from_json(document_to_json(Document(blocks=[block])))[0]
    assert back.placement == "htbp"
    path = tmp_path / "p.sciribe"
    write(Document(blocks=[block]), path)
    assert read(path).document.blocks[0].placement == "htbp"


# Step 3c: merged cells.


def _merged(lines: str) -> Block:
    """Method (2 rows) | Dataset A (2 columns) / P | R / Ours | 0.9 | 0.8."""
    texts = ["Method", "Dataset A", "", "", "P", "R", "Ours", "0.9", "0.8"]
    spans = [(1, 2), (2, 1), (0, 0), (0, 0), (1, 1), (1, 1), (1, 1), (1, 1), (1, 1)]
    return Block(
        "table",
        [Span("Merged")],
        paragraphs=[[Span(t)] if t else [] for t in texts],
        columns=["l", "c", "c"],
        lines=lines,
        cell_spans=spans,
    )


def test_merged_cells_are_written_with_multicolumn_and_multirow() -> None:
    booktabs = block_to_latex(_merged("booktabs"))
    assert _merged("booktabs").header_rows == 2
    assert "\\multirow{2}{*}{Method} & \\multicolumn{2}{c}{Dataset A} \\\\" in booktabs
    assert "\\cmidrule(lr){2-3}\n & P & R \\\\\n\\midrule\nOurs" in booktabs
    rules = block_to_latex(_merged("rules"))
    assert "\\cline{2-3}\n & P & R \\\\\n\\hline\nOurs" in rules
    grid = block_to_latex(_merged("grid"))
    assert "\\multicolumn{2}{c|}{Dataset A}" in grid
    assert "\\cline{2-3}\n & P & R" in grid


@pytest.mark.parametrize("lines", ["booktabs", "rules", "grid"])
def test_merged_cells_are_read_back(lines: str) -> None:
    table = _merged(lines)
    latex = block_to_latex(table)
    back = parse_chunk(latex)
    assert back.type == "table", latex
    assert back.cell_spans == table.cell_spans
    assert back.paragraphs == table.paragraphs
    assert block_to_latex(back) == latex
    word = blocks_from_json(document_to_json(Document(blocks=[table])))[0]
    assert (word.cell_spans, word.paragraphs, word.columns) == (
        table.cell_spans,
        table.paragraphs,
        table.columns,
    )


def test_a_cell_spanning_down_in_the_body_of_a_grid() -> None:
    # "B" spans down two rows: the grid's rule under it stops there.
    texts = ["A", "B", "x", "C", "D", "y", "1", "", "2"]
    table = Block(
        "table",
        [],
        paragraphs=[[Span(t)] if t else [] for t in texts],
        columns=["l", "l", "l"],
        lines="grid",
        cell_spans=[(1, 1), (1, 1), (1, 1), (1, 1), (1, 2), (1, 1), (1, 1), (0, 0), (1, 1)],
    )
    latex = block_to_latex(table)
    assert "\\cline{1-1} \\cline{3-3}" in latex
    back = parse_chunk(latex)
    assert (back.type, back.cell_spans) == ("table", table.cell_spans)


def test_merged_cells_that_dont_fit_are_dropped(tmp_path: Path) -> None:
    table = _merged("booktabs")
    table.cell_spans[4] = (2, 1)  # overlaps R
    path = tmp_path / "p.sciribe"
    write(Document(blocks=[table]), path)
    assert read(path).document.blocks[0].cell_spans == []
    good = _merged("grid")
    write(Document(blocks=[good]), path)
    assert read(path).document.blocks[0].cell_spans == good.cell_spans
