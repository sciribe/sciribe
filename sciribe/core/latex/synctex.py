"""Where each PDF page starts in the document, read from SyncTeX (PLAN.md §2.3).

The Word view shows a page break where each PDF page starts. SyncTeX tells us
which source lines have text on each page. Each block is written on its own
lines (LatexSource.chunk_lines), so a source line names a block. A paragraph
that runs over a page boundary is one source line on both pages; the break is
placed inside it in proportion to how many of its printed lines fall on the
earlier pages.
"""

from __future__ import annotations

import gzip
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

# A box record: ( for an hbox, [ for a vbox, then tag,line[,column]:x,y:width,...
_BOX = re.compile(r"^[(\[](\d+),(\d+)(?:,-?\d+)?:(-?\d+),(-?\d+):(-?\d+)")


@dataclass(frozen=True)
class PageBreak:
    page: int  # the page that starts here, from 2
    block_id: str
    # How far into the block's text the page starts: 0 = before the block,
    # 0.5 = halfway through its text. Approximate inside a paragraph.
    fraction: float


def read_synctex(path: Path) -> str:
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8", errors="replace") as f:
        return f.read()


def lines_per_page(
    synctex: str, main_name: str = "main.tex"
) -> dict[int, dict[int, set[tuple[int, int]]]]:
    """For each page, the source lines printed on it, with the position (x, y)
    of each printed line.

    Only leaf hboxes (boxes holding no other box) are counted: those are the
    printed lines of text. Page and column boxes carry the line TeX was reading
    when the page was finished, which is not where their content came from.
    """
    tags = set()
    pages: dict[int, dict[int, set[tuple[int, int]]]] = {}
    page: dict[int, set[tuple[int, int]]] | None = None
    # Open boxes: [kind, tag, line, (x, y), width, holds another box]
    stack: list[list] = []
    for line in synctex.splitlines():
        if line.startswith("Input:"):
            _, tag, path = line.split(":", 2)
            if path.endswith(main_name):
                tags.add(int(tag))
        elif line.startswith("{"):
            page = defaultdict(set)
            pages[int(line[1:])] = page
            stack = []
        elif line.startswith("}"):
            page = None
        elif page is None or not line:
            continue
        elif line[0] in "([":
            if stack:
                stack[-1][5] = True
            m = _BOX.match(line)
            if m:
                stack.append(
                    [
                        line[0],
                        int(m.group(1)),
                        int(m.group(2)),
                        (int(m.group(3)), int(m.group(4))),
                        int(m.group(5)),
                        False,
                    ]
                )
            else:
                stack.append([line[0], -1, 0, (0, 0), 0, True])
        elif line[0] in ")]" and stack:
            kind, tag, source_line, position, width, holds_box = stack.pop()
            if kind == "(" and not holds_box and width > 0 and tag in tags:
                page[source_line].add(position)
    return pages


def page_breaks(synctex: str, chunk_lines: list[tuple[str, int, int]]) -> list[PageBreak]:
    """The page breaks for the Word view.

    `chunk_lines` gives (block id, first line, last line) for each block, as
    written in the compiled source.
    """
    return breaks_from_pages(lines_per_page(synctex), chunk_lines)


def breaks_from_pages(
    pages: dict[int, dict[int, set[tuple[int, int]]]], chunk_lines: list[tuple[str, int, int]]
) -> list[PageBreak]:
    """page_breaks() for an already read SyncTeX file."""
    if len(pages) < 2:
        return []

    def block_at(line: int) -> tuple[str, int, int] | None:
        # A paragraph's printed lines carry the line where TeX saw it end: the
        # blank line after it. So each block owns the line that follows it.
        for chunk in chunk_lines:
            if chunk[1] <= line <= chunk[2] + 1:
                return chunk
        return None

    # Printed lines of each block on each page.
    printed: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for number, lines in pages.items():
        for source_line, ys in lines.items():
            chunk = block_at(source_line)
            if chunk:
                printed[chunk[0]][number] += len(ys)

    breaks: list[PageBreak] = []
    for number in sorted(pages):
        if number == 1:
            continue
        body_lines = sorted(line for line in pages[number] if block_at(line))
        if not body_lines:
            continue
        block_id = block_at(body_lines[0])[0]  # type: ignore[index]
        counts = printed[block_id]
        before = sum(n for p, n in counts.items() if p < number)
        total = sum(counts.values())
        fraction = before / total if total else 0.0
        breaks.append(PageBreak(number, block_id, round(fraction, 3)))
    return breaks


# Jumping between the PDF and the text (Phase 9 step 9e). SyncTeX gives
# positions in scaled points from the page's top left; the PDF viewer works in
# PDF points (1/72 in).
_SP_TO_BP = 72 / 72.27 / 65536
_LEAF = re.compile(r"^\((\d+),(\d+)(?:,-?\d+)?:(-?\d+),(-?\d+):(-?\d+),(-?\d+),(-?\d+)")


@dataclass(frozen=True)
class Box:
    """A printed line of the main file, in PDF points from the page's top left."""

    page: int
    line: int  # the source line SyncTeX gives it
    left: float
    top: float
    right: float
    bottom: float


def printed_lines(synctex: str, main_name: str = "main.tex") -> list[Box]:
    """The leaf hboxes of the main file: the printed lines of text."""
    tags = set()
    boxes: list[Box] = []
    page = 0
    stack: list[list] = []  # [record or None, holds another box]
    for line in synctex.splitlines():
        if line.startswith("Input:"):
            _, tag, path = line.split(":", 2)
            if path.endswith(main_name):
                tags.add(int(tag))
        elif line.startswith("{"):
            page = int(line[1:])
            stack = []
        elif line.startswith("}"):
            page = 0
        elif not page or not line:
            continue
        elif line[0] in "([":
            if stack:
                stack[-1][1] = True
            stack.append([_LEAF.match(line) if line[0] == "(" else None, False])
        elif line[0] in ")]" and stack:
            m, holds_box = stack.pop()
            if m is None or holds_box or int(m.group(1)) not in tags:
                continue
            x, y, w, h, d = (int(m.group(i)) * _SP_TO_BP for i in range(3, 8))
            if w > 0:
                boxes.append(Box(page, int(m.group(2)), x, y - h, x + w, y + max(d, 0)))
    return boxes


def line_at(boxes: list[Box], page: int, x: float, y: float) -> int | None:
    """The source line printed nearest to (x, y) on the page: a line the point is
    on, else the closest one."""
    on_page = [b for b in boxes if b.page == page]
    if not on_page:
        return None

    def distance(b: Box) -> float:
        dx = max(b.left - x, 0.0, x - b.right)
        dy = max(b.top - y, 0.0, y - b.bottom)
        return dy * 4 + dx  # the same printed line first, then the same column

    return min(on_page, key=distance).line


@dataclass(frozen=True)
class Spot:
    page: int
    top: float
    bottom: float
    left: float
    right: float


def spot_of(boxes: list[Box], first: int, last: int) -> Spot | None:
    """Where source lines first..last are printed, on the first page they reach.

    A paragraph's printed lines carry the line where TeX saw it end (the blank
    line after it), so the line after `last` counts too."""
    found = [b for b in boxes if first <= b.line <= last + 1]
    if not found:
        return None
    page = min(b.page for b in found)
    on = [b for b in found if b.page == page]
    return Spot(
        page,
        min(b.top for b in on),
        max(b.bottom for b in on),
        min(b.left for b in on),
        max(b.right for b in on),
    )
