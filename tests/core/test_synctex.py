from sciribe.core.latex.synctex import lines_per_page, page_breaks

# Two pages. The page and column boxes carry line 31 (where TeX was when the
# page shipped) and must be ignored. Block "a" (line 26) is a paragraph whose
# printed lines carry line 27, the blank line that ended it: three lines on
# page 1, one on page 2. Heading "b" (line 28) starts the third printed line of page 2.
SYNCTEX = """SyncTeX Version:1
Input:1:/tmp/build/main.tex
Input:2:/fonts/x.sty
Content:
{1
[1,31:0,100:500,90,0
(1,31:0,100:500,90,0
(1,27:0,10:240,5,1
k1,26:5,10:3
)
(1,27:0,20:240,5,1
)
(1,27:260,10:240,5,1
)
(2,9:0,30:240,5,1
)
]
)
}1
{2
[1,31:0,100:500,90,0
(1,27:0,10:240,5,1
)
(1,28:0,20:240,5,1
)
(1,31:0,30:0,0,0
)
]
}2
"""

CHUNKS = [("a", 26, 26), ("b", 28, 28), ("c", 30, 30)]


def test_counts_only_printed_lines_of_main_tex() -> None:
    pages = lines_per_page(SYNCTEX)
    assert {line: len(p) for line, p in pages[1].items()} == {27: 3}
    assert {line: len(p) for line, p in pages[2].items()} == {27: 1, 28: 1}


def test_break_inside_a_paragraph() -> None:
    (only,) = page_breaks(SYNCTEX, CHUNKS)
    assert (only.page, only.block_id, only.fraction) == (2, "a", 0.75)


def test_one_page_has_no_breaks() -> None:
    one_page = SYNCTEX.split("{2")[0]
    assert page_breaks(one_page, CHUNKS) == []


# Jumping between the PDF and the text (Phase 9 step 9e).
SP = 65536 * 72.27 / 72  # scaled points in a PDF point


def test_printed_lines_in_pdf_points():
    from sciribe.core.latex.synctex import printed_lines

    boxes = printed_lines(SYNCTEX)
    # The leaf hboxes of main.tex only: not the page box, nor x.sty's line.
    assert [(b.page, b.line) for b in boxes] == [(1, 27), (1, 27), (1, 27), (2, 27), (2, 28)]
    first = boxes[0]
    assert round(first.left * SP) == 0 and round(first.right * SP) == 240
    assert round(first.top * SP) == 5 and round(first.bottom * SP) == 11


def test_line_at_and_spot_of():
    from sciribe.core.latex.synctex import line_at, printed_lines, spot_of

    boxes = printed_lines(SYNCTEX)
    assert line_at(boxes, 2, 10 / SP, 18 / SP) == 28  # on heading b's line
    assert line_at(boxes, 2, 10 / SP, 500 / SP) == 28  # below everything: the nearest
    assert line_at(boxes, 3, 0, 0) is None
    # Block a (line 26) is printed with line 27: on page 1 first.
    spot = spot_of(boxes, 26, 26)
    assert spot is not None and spot.page == 1
    assert round(spot.right * SP) == 500
    b = spot_of(boxes, 28, 28)
    assert b is not None and b.page == 2 and round(b.top * SP) == 15
    assert spot_of(boxes, 40, 41) is None
