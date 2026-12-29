"""Writes the document model as LaTeX (PLAN.md §6.3).

Pending tracked changes are written as if accepted, the way the preview shows
them (PLAN.md §2.3). For the preview, `marks` wraps each pending insertion (and marks
each place where text was deleted) in an invisible link, which the PDF viewer finds
and draws as the change's highlight, margin bar and tooltip.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable
from contextvars import ContextVar
from dataclasses import dataclass, field, replace

from sciribe.core import structures as structure_defs
from sciribe.core.document.colours import HIGHLIGHTS, TEXT_COLOURS, latex_colour_name
from sciribe.core.document.model import (
    FIELD_ORDER,
    Block,
    Change,
    Document,
    ListItem,
    Span,
    accepted_spans,
    body_spans,
    normalize_items,
)
from sciribe.core.language import get_language

from .templates import Template, class_template, get_template, override_lines, template_for
from .tracked import DEL_CLOSE, DEL_OPEN, INS_CLOSE, INS_MID, INS_OPEN, Deleted, insert, strip

_ESCAPES = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "%": r"\%",
    "&": r"\&",
    "#": r"\#",
    "$": r"\$",
    "_": r"\_",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    "\u00a0": "~",  # a non-breaking space
}


# Writing the preview with its pending changes marked (write_document(marks=True)).
_MARKS: ContextVar[bool] = ContextVar("sciribe_latex_marks", default=False)


@dataclass
class _Tracker:
    """The LaTeX view's pending changes while writing (tracked.py): the authors of the
    changes and the deleted text behind each deletion mark."""

    block_id: str = ""
    counts: dict[str, int] = field(default_factory=dict)
    authors: dict[str, str] = field(default_factory=dict)
    deleted: dict[str, Deleted] = field(default_factory=dict)

    def key(self, change_id: str) -> str:
        n = self.counts.get(f"{self.block_id}.{change_id}", 0)
        self.counts[f"{self.block_id}.{change_id}"] = n + 1
        return f"{self.block_id}.{change_id}.{n}"


_TRACK: ContextVar[_Tracker | None] = ContextVar("sciribe_latex_track", default=None)
MARK_URL = "https://sciribe.invalid/"  # the links' address: i/<change> or d/<change>
# The preview's marks: an invisible link around inserted text, and around a white dot
# that takes no room where text was deleted (a link needs a glyph to show in the PDF).
MARK_PREAMBLE = [
    "% Pending changes marked for the preview (not in exports)",
    "\\makeatletter\\@ifpackageloaded{hyperref}{}{\\usepackage{hyperref}}\\makeatother",
    "\\DeclareRobustCommand{\\scinslink}[2]{{\\hypersetup{hidelinks}\\href{"
    + MARK_URL
    + "i/#1}{#2}}}",
    "\\DeclareRobustCommand{\\scdellink}[1]{{\\hypersetup{hidelinks}\\href{"
    + MARK_URL
    + "d/#1}{\\makebox[0pt]{\\textcolor{white}{.}}}}}",
    "\\newcommand{\\scins}[2]{\\texorpdfstring{\\scinslink{#1}{#2}}{#2}}",
    "\\newcommand{\\scdel}[1]{\\texorpdfstring{\\scdellink{#1}}{}}",
    # A figure or table deleted as a whole: its mark on a line that takes no room.
    # (the line after it spaced as if it weren't there).
    "\\newcommand{\\scdelblock}[1]{\\par\\edef\\scprevdepth{\\the\\prevdepth}\\nointerlineskip"
    "\\vbox to 0pt{\\noindent\\scdel{#1}\\vss}\\prevdepth=\\scprevdepth\\relax}",
]

BEGIN = "\\begin{document}"
END = "\\end{document}"


def escape(text: str) -> str:
    return "".join(_ESCAPES.get(ch, ch) for ch in text)


LINE_BREAK = "\\\\"  # \\ : a line break inside a paragraph (Shift+Enter)
EMPTY_LINE = "\\mbox{}"  # stands for an empty line, where \\ alone would fail


def inline(spans: list[Span], line_breaks: bool = True) -> str:
    r"""Inline LaTeX for spans. A "\n" in the text is a line break: `\\` and a
    new source line. A break is never inside \textbf etc.; an empty line is
    `\mbox{}`. Without `line_breaks` (headings), a break is a space."""
    marks = _MARKS.get()
    track = _TRACK.get()
    if track:
        pairs = _tracked(spans, track)
    elif marks:
        pairs = _marked(spans)
    else:
        pairs = [(s, None) for s in accepted_spans(spans)]
    # Each piece with the link it is in (step 8): pieces of one link side by side are
    # written in one \\href. A pending change in the preview is marked by a link of its
    # own, which can't be inside another, so marked text isn't part of a link there.
    lines: list[list[tuple[str, str | None, bool]]] = [[]]
    for span, mark in pairs:
        if mark and mark.startswith("d/"):
            lines[-1].append((f"\\scdel{{{mark[2:]}}}", None, False))
            continue
        if mark and mark.startswith("D/"):
            lines[-1].append((f"{DEL_OPEN}{mark[2:]}{DEL_CLOSE}", None, False))
            continue
        if span.note is not None:
            lines[-1].append((_footnote(span, mark), None, False))
            continue
        link = None if mark and mark[0] == "i" else span.link
        for i, part in enumerate(span.text.split("\n")):
            if i:
                if line_breaks:
                    lines.append([])
                else:
                    part = " " + part
            if part:
                text = _format(span, part)
                bare = not mark and part == span.link and text == escape(part)
                if mark and mark.startswith("I/"):
                    text = f"{INS_OPEN}{mark[2:]}{INS_MID}{text}{INS_CLOSE}"
                elif mark:
                    text = f"\\scins{{{mark[2:]}}}{{{text}}}"
                lines[-1].append((text, link, bare))
    joined = [_linked(line) for line in lines]
    out = joined[0] or (EMPTY_LINE if len(joined) > 1 else "")
    for text in joined[1:]:
        text = text or EMPTY_LINE
        # \\ would read a following [ or * as its own argument.
        out += LINE_BREAK + ("{}" if text[0] in "[*" else "") + "\n" + text
    return out


# An address \\url can take as it is, even inside another command's argument.
_URL_SAFE = re.compile(r"[A-Za-z0-9:/.?=&+@!*,;()'\-_]+")


def _linked(pieces: list[tuple[str, str | None, bool]]) -> str:
    """A line's pieces joined, each run of pieces in one link written as a link:
    \\url{address} when its text is the address, else \\href{address}{text}."""
    out: list[str] = []
    k = 0
    while k < len(pieces):
        text, link, bare = pieces[k]
        if not link:
            out.append(text)
            k += 1
            continue
        run = [text]
        k += 1
        while k < len(pieces) and pieces[k][1] == link:
            run.append(pieces[k][0])
            bare = False
            k += 1
        if bare and _URL_SAFE.fullmatch(link):
            out.append(f"\\url{{{link}}}")
        else:
            out.append(f"\\href{{{link_address(link)}}}{{{''.join(run)}}}")
    return "".join(out)


def link_address(address: str) -> str:
    """A link's address for \\href: the characters LaTeX would read otherwise escaped."""
    return re.sub(r"([%#{}])", r"\\\1", address.replace("\\", "%5C").strip())


def _footnote(span: Span, mark: str | None) -> str:
    """A footnote (step 7a), its own pending changes marked inside it. One inserted
    as a whole is marked around it in the LaTeX view; in the preview its text is
    marked, as a link can't hold a footnote."""
    note = list(span.note or ())
    if mark and mark.startswith("i/"):
        change = Change("insertion", mark[2:], "")
        note = [s if s.change else replace(s, change=change) for s in note]
    text = f"\\footnote{{{inline(note, line_breaks=False)}}}"
    if mark and mark.startswith("I/"):
        text = f"{INS_OPEN}{mark[2:]}{INS_MID}{text}{INS_CLOSE}"
    return text


def _marked(spans: list[Span]) -> list[tuple[Span, str | None]]:
    """The spans for the marked preview: accepted text, each inserted span with its
    mark ("i/<change>"), and a mark ("d/<change>") where text was deleted, once per
    deletion; a deletion replaced by an insertion of the same change has none."""
    inserted = {s.change.change_id for s in spans if s.change and s.change.kind == "insertion"}
    out: list[tuple[Span, str | None]] = []
    last_deletion = None
    for span in spans:
        change = span.change
        if change and change.kind == "deletion":
            if change.change_id not in inserted and change.change_id != last_deletion:
                out.append((span, f"d/{change.change_id}"))
            last_deletion = change.change_id
            continue
        last_deletion = None
        if change:
            out.append((replace(span, change=None), f"i/{change.change_id}"))
        else:
            out.append((span, None))
    return out


def _tracked(spans: list[Span], track: _Tracker) -> list[tuple[Span, str | None]]:
    """The spans for the LaTeX view: inserted spans marked ("I/<change>"), and one
    deletion mark ("D/<key>") for each run of text deleted by one change."""
    out: list[tuple[Span, str | None]] = []
    run: list[Span] = []

    def close_run() -> None:
        if not run:
            return
        change = run[0].change
        assert change is not None
        key = track.key(change.change_id)
        token = _TRACK.set(None)
        try:
            latex = inline([replace(s, change=None) for s in run])
        finally:
            _TRACK.reset(token)
        track.deleted[key] = Deleted(change.change_id, latex)
        track.authors[change.change_id] = change.author
        out.append((run[0], f"D/{key}"))
        run.clear()

    for span in spans:
        change = span.change
        if change and change.kind == "deletion":
            if run and run[0].change != change:
                close_run()
            run.append(span)
            continue
        close_run()
        if change:
            track.authors[change.change_id] = change.author
            out.append((replace(span, change=None), f"I/{change.change_id}"))
        else:
            out.append((span, None))
    close_run()
    return out


def _tracked_source(block: Block, track: _Tracker) -> str:
    """A LaTeX block's source with its pending changes as sentinels (the LaTeX view)."""
    ranges: list[dict] = []
    for c in block.source_changes:
        track.authors[c.change_id] = c.author
        if c.kind == "insertion":
            ranges.append({"kind": "ins", "id": c.change_id, "from": c.start, "to": c.end})
        else:
            key = track.key(c.change_id)
            track.deleted[key] = Deleted(c.change_id, c.text)
            ranges.append({"kind": "del", "key": key, "at": c.start})
    return insert(block.source, ranges)


def _format(span: Span, part: str) -> str:
    if span.latex:
        # An inline piece, as written; a command without arguments gets {} so text
        # typed right after it can't join its name.
        text = part + "{}" if re.search(r"\\[A-Za-z]+\*?$", part) else part
    else:
        text = escape(part)
    if span.script == "sub":
        text = f"\\textsubscript{{{text}}}"
    elif span.script == "super":
        text = f"\\textsuperscript{{{text}}}"
    if span.label:
        text = f"\\sclabel{{{text}}}"  # the template's label style
    if span.underline:
        # Inside a highlight (soul) ulem fails; soul applies \underline word by word.
        command = "underline" if span.highlight in HIGHLIGHTS else "uline"
        text = f"\\{command}{{{text}}}"
    if span.strike and span.highlight in HIGHLIGHTS:
        return _struck_highlight(span, part)
    if span.strike:
        text = f"\\sout{{{text}}}"  # ulem's
    if span.italic:
        text = f"\\emph{{{text}}}"
    if span.bold:
        text = f"\\textbf{{{text}}}"
    if span.highlight in HIGHLIGHTS:
        text = f"\\schl{{{latex_colour_name('highlight', span.highlight)}}}{{{text}}}"
    if span.color in TEXT_COLOURS:
        # \color ignores spaces after it, so a leading space goes in front.
        lead = text[: len(text) - len(text.lstrip(" "))]
        text = f"{lead}\\textcolor{{{latex_colour_name('text', span.color)}}}{{{text.lstrip(' ')}}}"
    return text


def _struck_highlight(span: Span, part: str) -> str:
    """Struck-through text in a highlight: soul's highlight can't hold a strike, so each
    word is \\schlst (the highlighted word with a rule drawn over it), and the spaces
    between words, where lines may break, are highlighted only."""
    word = replace(span, strike=False, highlight=None, color=None)
    # Spaces only highlighted: anything else around them (\\underline) stops the line
    # breaking there. The parser gives them the words' formatting back.
    space = Span(" ", highlight=span.highlight, change=span.change, comments=span.comments)
    colour = latex_colour_name("highlight", span.highlight)
    out = []
    for chunk in re.split(r"( +)", part):
        if not chunk:
            continue
        if chunk.isspace():
            out.append(_format(space, chunk))
        else:
            inner = _format(word, chunk).replace("\\uline{", "\\underline{")
            out.append(f"\\schlst{{{colour}}}{{{inner}}}")
    text = "".join(out)
    if span.color in TEXT_COLOURS:
        lead = text[: len(text) - len(text.lstrip(" "))]
        text = f"{lead}\\textcolor{{{latex_colour_name('text', span.color)}}}{{{text.lstrip(' ')}}}"
    return text


ALIGN_COMMANDS = {
    "left": "scleft",
    "center": "sccenter",
    "right": "scright",
    "justify": "scjustify",
}


BLANK_LINE = "\\scblank"  # an empty paragraph: one blank line of space
PAGE_BREAK = "\\clearpage"  # \\newpage would only start a new column
# A column break (step 7c): the text goes on at the top of the next column; in one
# column, the next page.
COLUMN_BREAK = "\\newpage"


def block_to_latex(block: Block, template: Template | None = None) -> str:
    if block.type == "latex":
        track = _TRACK.get()
        if track and block.source_changes:
            return _tracked_source(block, track)
        return tidy_maths(block.source)
    if block.type == "quote":
        return quote_to_latex(block.paragraphs)
    if block.type == "title":
        return title_to_latex(block.spans)
    if block.type == "abstract":
        return _label_style(abstract_to_latex(block.paragraphs), "abstract", template)
    if block.type == "keywords":
        latex = keywords_to_latex(block, template or get_template(""))
        return _label_style(latex, "keywords", template)
    if block.type == "authors":
        return authors_to_latex(block, template)
    if block.type == "pagebreak":
        return PAGE_BREAK
    if block.type == "columnbreak":
        return COLUMN_BREAK
    if block.type == "references":
        return references_to_latex(block, template or get_template(""))
    if block.type == "image":
        return figure_to_latex(block, (template or get_template("")).figure_position)
    if block.type == "table":
        return table_to_latex(block, (template or get_template("")).table_position)
    if block.type == "statement":
        return statement_to_latex(block)
    if block.type == "paragraph" and not block.text.strip(" \t") and not block.align:
        return BLANK_LINE
    command = ALIGN_COMMANDS.get(block.align or "") if block.type != "heading" else None
    if block.type == "list":
        body = list_to_latex(block.items)
        return f"\\{command}{{\n{body}\n}}" if command else body
    if command:
        return f"\\{command}{{{inline(block.spans)}}}"
    if block.type == "heading":
        title = inline(block.spans, line_breaks=False)
        label = f"\\label{{{block.key}}}" if block.key else ""
        commands = (template or get_template("")).heading_commands
        return f"\\{commands[min(max(block.level, 1), 3) - 1]}{{{title}}}{label}"
    return inline(block.spans)


IMAGE_WIDTH_LATEX = {100: "", 75: "0.75", 50: "0.5"}


def _label_style(latex: str, key: str, template: Template | None) -> str:
    """A field's label on its own line when the template's style is a heading (step
    7a-2d): \\sclabelheading, defined with the paper's changed values."""
    t = template or get_template("")
    field = next((f for f in t.opening_fields if f.key == key), None)
    if field and field.label == "heading":
        return latex.replace("\\sclabel{", "\\sclabelheading{")
    return latex


def figure_to_latex(block: Block, position: str = "below") -> str:
    """An image in Sciribe's figure form (the parser reads exactly this back): a
    figure (figure* across both columns), centred, its width a share of the column
    (of the page when wide), the caption and key below it, or above (step 7a-2b-2)."""
    env = "figure*" if block.wide else "figure"
    width = IMAGE_WIDTH_LATEX.get(block.width, "") + (
        "\\textwidth" if block.wide else "\\columnwidth"
    )
    caption = f"\\caption{{{inline(block.spans, line_breaks=False)}}}"
    if block.key:
        caption += f"\\label{{{block.key}}}"
    image = f"\\includegraphics[width={width}]{{assets/{block.asset}}}"
    body = [caption, image] if position == "above" else [image, caption]
    lines = [f"\\begin{{{env}}}{_placement(block)}", "\\centering", *body]
    lines.append(f"\\end{{{env}}}")
    return "\n".join(lines)


# The rules of each kind of lines (Phase 5 step 3): above the header, under it,
# between the other rows, at the end.
TABLE_RULES = {
    "booktabs": ("\\toprule", "\\midrule", None, "\\bottomrule"),
    "rules": ("\\hline", "\\hline", None, "\\hline"),
    "grid": ("\\hline", "\\hline", "\\hline", "\\hline"),
}


def _placement(block: Block) -> str:
    return f"[{block.placement}]" if block.placement else ""


def table_to_latex(block: Block, position: str = "above") -> str:
    """A table in Sciribe's form (the parser reads exactly this back): table (table*
    across both columns), centred, the caption and key above `tabular_latex`, or
    below it (step 7a-2b-2)."""
    env = "table*" if block.wide else "table"
    caption = f"\\caption{{{inline(block.spans, line_breaks=False)}}}"
    if block.key:
        caption += f"\\label{{{block.key}}}"
    lines = [f"\\begin{{{env}}}{_placement(block)}", "\\centering"]
    if position == "below":
        lines += [*tabular_latex(block), caption]
    else:
        lines += [caption, *tabular_latex(block)]
    lines.append(f"\\end{{{env}}}")
    return "\n".join(lines)


def _runs(columns: list[int]) -> list[tuple[int, int]]:
    """Consecutive column numbers (0-based) as 1-based ranges for \\cline."""
    out: list[tuple[int, int]] = []
    for c in columns:
        if out and out[-1][1] == c:
            out[-1] = (out[-1][0], c + 1)
        else:
            out.append((c + 1, c + 1))
    return out


def tabular_latex(block: Block) -> list[str]:
    """The tabular of a table: its columns' alignments, the rules of its kind of lines
    (step 3a), merged cells as \\multicolumn and \\multirow (step 3c). The header is
    the first row and the rows its cells span; under it the rule. Inside the header,
    a cell spanning columns is underlined (\\cmidrule, or \\cline); in a grid, a rule
    stops where a cell spans down across it."""
    columns = block.columns or ["l"]
    n = len(columns)
    grid = block.lines == "grid"
    top, under_header, between, end = TABLE_RULES.get(block.lines, TABLE_RULES["booktabs"])
    rows = block.rows
    header = block.header_rows
    # The cell that covers each place: its index.
    origin = list(range(len(block.paragraphs)))
    for i in range(len(block.paragraphs)):
        across, down = block.cell_span(i)
        row, col = divmod(i, n)
        for r in range(row, row + down):
            for c in range(col, col + across):
                if (r, c) != (row, col):
                    origin[r * n + c] = i
    spec = "|" + "|".join(columns) + "|" if grid else "".join(columns)
    out = [f"\\begin{{tabular}}{{{spec}}}", top]

    def multi_spec(col: int) -> str:
        return ("|" if col == 0 else "") + "c|" if grid else "c"

    for r, row in enumerate(rows):
        if r > 0:
            # Columns a cell from above goes on across this rule.
            crossed = {c for c in range(n) if origin[r * n + c] // n < r}
            if r == header:
                out.append(under_header)
            elif grid:
                free = [c for c in range(n) if c not in crossed]
                if len(free) == n:
                    out.append(between)
                elif free:
                    out.append(" ".join(f"\\cline{{{a}-{b}}}" for a, b in _runs(free)))
            elif r < header:
                # Under the header's cells spanning columns that end on the row above.
                under = []
                for c in range(n):
                    i = (r - 1) * n + c
                    o = origin[i]
                    across, down = block.cell_span(o)
                    if o == i and across > 1 and o // n + down == r:
                        under.append((c + 1, c + across))
                rule = (
                    "\\cmidrule(lr){{{}-{}}}" if block.lines == "booktabs" else "\\cline{{{}-{}}}"
                )
                if under:
                    out.append(" ".join(rule.format(a, b) for a, b in under))
            elif between:
                out.append(between)
        cells: list[str] = []
        c = 0
        while c < n:
            i = r * n + c
            o = origin[i]
            across, down = block.cell_span(o)
            if o != i:
                if o // n < r and o % n == c:
                    # Under a cell spanning down: empty, as wide as it.
                    cells.append(
                        f"\\multicolumn{{{across}}}{{{multi_spec(c)}}}{{}}" if across > 1 else ""
                    )
                    c += across
                else:
                    c += 1  # part of a cell spanning columns, written with it
                continue
            text = inline(row[c], line_breaks=False)
            if down > 1:
                text = f"\\multirow{{{down}}}{{*}}{{{text}}}"
            if across > 1:
                text = f"\\multicolumn{{{across}}}{{{multi_spec(c)}}}{{{text}}}"
            cells.append(text)
            c += max(1, across)
        out.append(" & ".join(cells) + " \\\\")
    out += [end, "\\end{tabular}"]
    return out


def keywords_to_latex(block: Block, template: Template) -> str:
    """The keywords in the template's environment, after their label. None: nothing."""
    terms = []
    track = _TRACK.get()
    waiting = ""  # deletion marks before the first term shown (the LaTeX view)
    for i, keyword in enumerate(block.keywords):
        change = block.keyword_change(i)
        if track and change and change.kind == "deletion" and keyword.strip():
            # The LaTeX view: the chip pending deletion is a mark beside a term.
            key = track.key(change.change_id)
            track.deleted[key] = Deleted(change.change_id, "", chip=keyword.strip())
            track.authors[change.change_id] = change.author
            mark = f"{DEL_OPEN}{key}{DEL_CLOSE}"
            if terms:
                terms[-1] += mark
            else:
                waiting += mark
            continue
        if not keyword.strip() or (change and change.kind == "deletion"):
            continue  # printed as if the pending changes were accepted
        term = escape(keyword.strip())
        if change and track:
            track.authors[change.change_id] = change.author
            term = f"{INS_OPEN}{change.change_id}{INS_MID}{term}{INS_CLOSE}"
        elif change and _MARKS.get():
            term = f"\\scins{{{change.change_id}}}{{{term}}}"
        terms.append(waiting + term)
        waiting = ""
    if waiting:
        terms.append(waiting)
    if not terms:
        return ""
    text = inline(block.spans) + template.keywords_separator.join(terms)
    if template.keywords_command:
        return f"\\{template.keywords_command}{{{text}}}"
    env = template.keywords_environment
    return f"\\begin{{{env}}}\n{text}\n\\end{{{env}}}"


def _paragraphs(paragraphs: list[list[Span]]) -> str:
    """Paragraphs inside an environment: a blank line between them."""
    parts = []
    for spans in paragraphs or [[]]:
        empty = not "".join(s.text for s in accepted_spans(spans)).strip(" \t")
        parts.append(BLANK_LINE if empty else inline(spans))
    return "\n\n".join(parts)


def quote_to_latex(paragraphs: list[list[Span]]) -> str:
    """A block quotation: the quote environment, a blank line between paragraphs. The
    template's class sets its look (indent, size)."""
    return "\\begin{quote}\n" + _paragraphs(paragraphs) + "\n\\end{quote}"


def statement_to_latex(block: Block) -> str:
    """A statement (step 4b-1): its environment, its name as the optional argument, its
    key, its body. The preamble defines the environment (block_packages). Paragraphs
    have a blank line between them; an equation or a list sits on its own lines, with
    no paragraph break around it (step 4b-1b)."""
    env = block.env or "theorem"
    title = f"[{block.title}]" if block.title.strip() else ""
    label = f"\\label{{{block.key}}}" if block.key else ""
    body = ""
    previous = None
    children = block.children or [Block("paragraph")]
    # An empty paragraph at either end beside an equation or a list (the Word view's
    # place for the cursor) writes nothing.
    while len(children) > 1 and children[0].type == "paragraph" and not children[0].text.strip():
        children = children[1:]
    while len(children) > 1 and children[-1].type == "paragraph" and not children[-1].text.strip():
        children = children[:-1]
    for child in children:
        if child.type == "paragraph":
            empty = not "".join(s.text for s in accepted_spans(child.spans)).strip(" \t")
            latex = BLANK_LINE if empty else inline(child.spans)
        else:
            latex = block_to_latex(child)
        if not latex.strip():
            continue
        if previous is not None:
            body += "\n\n" if previous == child.type == "paragraph" else "\n"
        body += latex
        previous = child.type
    return f"\\begin{{{env}}}{title}{label}\n{body or BLANK_LINE}\n\\end{{{env}}}"


def _is_empty(paragraphs: list[list[Span]]) -> bool:
    """No text, or only the field's label."""
    return not any(
        "".join(s.text for s in body_spans(accepted_spans(p))).strip() for p in paragraphs
    )


MAKETITLE = "\\maketitle"


def title_to_latex(spans: list[Span]) -> str:
    """The title (PLAN.md §2.2.2). Empty: nothing, so an empty field leaves no trace
    in the PDF. \\maketitle follows the title or the authors (write_document)."""
    title = inline(spans)
    return f"\\title{{{title}}}" if title.strip() else ""


def authors_to_latex(block: Block, template: Template | None = None) -> str:
    """The authors in IEEEtran's conference format: a block per author with the name,
    then a line for each affiliation (department and organisation in italics, city and
    country), the email and the ORCID logo; only the details the paper's template prints
    (step 7a-2d-2). Written by hand: as written. None: nothing."""
    if block.source.strip():
        return block.source.strip()
    printed = (template or get_template("")).author_details
    if template is not None and template.author_style == "journal":
        return _journal_authors(block, printed)
    if template is not None and template.author_style == "acm":
        return _acm_authors(block, printed)
    if template is not None and template.author_style == "lncs":
        return _lncs_authors(block, printed)
    if template is not None and template.author_style == "elsevier":
        return _elsevier_authors(block, printed)
    if template is not None and template.author_style == "numbered":
        return _numbered_authors(block, printed)
    if template is not None and template.author_style == "separate":
        return _separate_authors(block, printed)
    places = {a.id: a for a in block.affiliations}
    parts = []
    for author in block.authors:
        if not author.name.strip():
            continue
        name = escape(author.name.strip())
        if "orcid" in printed and author.orcid and author.orcid.strip():
            name += f"\\,\\orcidlink{{{escape(author.orcid.strip())}}}"
        lines: list[str] = []
        shown = author.affiliations if "affiliations" in printed else []
        for place in (places[i] for i in shown or [] if i in places):
            italic = [place.department.strip(), place.organisation.strip()]
            lines += [f"\\textit{{{escape(p)}}}" for p in italic if p]
            where = ", ".join(p for p in (place.city.strip(), place.country.strip()) if p)
            if where:
                lines.append(escape(where))
        if "email" in printed and author.email and author.email.strip():
            lines.append(escape(author.email.strip()))
        name_macro, place_macro = (template or get_template("")).author_macros
        part = f"\\{name_macro}{{{name}}}"
        if lines:
            part += f"\n\\{place_macro}{{" + " \\\\\n".join(lines) + "}"
        parts.append(part)
    if not parts:
        return ""
    return "\\author{\n" + "\n\\and\n".join(parts) + "\n}"


def short_name(name: str) -> str:
    """An author as a footnote names them: the given names' initials and the surname
    ("Ada King Lovelace" → "A. K. Lovelace")."""
    words = name.split()
    if len(words) < 2:
        return name.strip()
    initials = [w[0] + "." for w in words[:-1] if w[0].isalpha()]
    return " ".join([*initials, words[-1]])


def _journal_authors(block: Block, printed: tuple[str, ...]) -> str:
    """The authors as IEEE journals print them (step 7c-1): the names in a line under
    the title, each with its membership, and a first-page footnote per author with
    their affiliations and email ("A. Lovelace is with …, London, UK (e-mail: …).")."""
    places = {a.id: a for a in block.affiliations}
    names, notes = [], []
    for author in block.authors:
        if not author.name.strip():
            continue
        name = escape(author.name.strip())
        if "orcid" in printed and author.orcid and author.orcid.strip():
            name += f"\\,\\orcidlink{{{escape(author.orcid.strip())}}}"
        if "membership" in printed and author.membership and author.membership.strip():
            name += f",~\\IEEEmembership{{{escape(author.membership.strip())}}}"
        names.append(name)
        shown = author.affiliations if "affiliations" in printed else []
        where = []
        for place in (places[i] for i in shown or [] if i in places):
            parts = (place.department, place.organisation, place.city, place.country)
            text = ", ".join(p.strip() for p in parts if p.strip())
            if text:
                where.append(escape(text))
        email = author.email.strip() if "email" in printed and author.email else ""
        who = escape(short_name(author.name))
        note = f"{who} is with {' and also with '.join(where)}" if where else ""
        if email:
            note = f"{note} (e-mail: {escape(email)})" if note else f"{who}: e-mail {escape(email)}"
        if note:
            notes.append(f"\\thanks{{{note}.}}")
    if not names:
        return ""
    if len(names) == 1:
        line = names[0]
    elif len(names) == 2:
        line = f"{names[0]} and {names[1]}"
    else:
        line = ", ".join(names[:-1]) + ", and " + names[-1]
    return "\\author{" + line + "".join(f"%\n{n}" for n in notes) + "}"


def _acm_authors(block: Block, printed: tuple[str, ...]) -> str:
    """The authors as acmart takes them (step 7c-2): \\author for each, then its ORCID,
    an \\affiliation per place (institution, department, city, country) and email."""
    places = {a.id: a for a in block.affiliations}
    parts = []
    for author in block.authors:
        if not author.name.strip():
            continue
        lines = [f"\\author{{{escape(author.name.strip())}}}"]
        if "orcid" in printed and author.orcid and author.orcid.strip():
            lines.append(f"\\orcid{{{escape(author.orcid.strip())}}}")
        shown = author.affiliations if "affiliations" in printed else []
        for place in (places[i] for i in shown or [] if i in places):
            fields = (
                ("institution", place.organisation),
                ("department", place.department),
                ("city", place.city),
                ("country", place.country),
            )
            inner = "".join(f"\\{k}{{{escape(v.strip())}}}" for k, v in fields if v.strip())
            if inner:
                lines.append(f"\\affiliation{{{inner}}}")
        if "email" in printed and author.email and author.email.strip():
            lines.append(f"\\email{{{escape(author.email.strip())}}}")
        parts.append("\n".join(lines))
    return "\n".join(parts)


def _numbered_places(block: Block, printed: tuple[str, ...]) -> tuple[list, dict[str, int]]:
    """The affiliations the authors use, numbered in the order they first appear; two
    with the same text share a number and are printed once."""
    places = {a.id: a for a in block.affiliations}
    used: list = []
    number: dict[str, int] = {}
    texts: dict[str, int] = {}
    for author in block.authors:
        if not author.name.strip() or "affiliations" not in printed:
            continue
        for i in author.affiliations or []:
            if i not in places or i in number:
                continue
            text = place_text(places[i]) or i
            if text not in texts:
                used.append(places[i])
                texts[text] = len(used)
            number[i] = texts[text]
    return used, number


def place_text(place) -> str:
    """An affiliation on one line: department, organisation, city, country."""
    parts = (place.department, place.organisation, place.city, place.country)
    return ", ".join(p.strip() for p in parts if p.strip())


def running_authors(names: list[str]) -> str:
    """The running head's authors, as Springer asks: one, two, or the first et al."""
    short = [short_name(n) for n in names]
    if len(short) > 2:
        return f"{short[0]} et al."
    return " and ".join(short)


def _lncs_authors(block: Block, printed: tuple[str, ...]) -> str:
    """The authors as llncs takes them (step 7d-1): the names with their institutes'
    numbers and ORCIDs, separated by \\and; the running head's names; the institutes,
    numbered in order, each with the emails of the authors it is the first of. An
    author with an email and no institute gets an institute of the email alone, as
    llncs prints emails only under the institutes."""
    used, number = _numbered_places(block, printed)
    authors = [a for a in block.authors if a.name.strip()]
    if not authors:
        return ""
    names = []
    emails: dict[int, list[str]] = {}
    alone: list[str] = []
    for author in authors:
        name = escape(author.name.strip())
        mine = list(dict.fromkeys(number[i] for i in author.affiliations or [] if i in number))
        email = author.email.strip() if "email" in printed and author.email else ""
        if not mine and email:
            alone.append(f"\\email{{{escape(email)}}}")
            mine = [len(used) + len(alone)]
        elif email:
            emails.setdefault(mine[0], []).append(f"\\email{{{escape(email)}}}")
        if mine:
            name += f"\\inst{{{','.join(map(str, mine))}}}"
        if "orcid" in printed and author.orcid and author.orcid.strip():
            name += f"\\orcidID{{{escape(author.orcid.strip())}}}"
        names.append(name)
    lines = [
        "\\author{" + " \\and\n".join(names) + "}",
        f"\\authorrunning{{{escape(running_authors([a.name.strip() for a in authors]))}}}",
    ]
    if used or alone:
        institutes = []
        for n, place in enumerate(used, 1):
            text = escape(place_text(place))
            if n in emails:
                text += "\\\\\n" + ", ".join(emails[n])
            institutes.append(text)
        institutes += alone
        lines.append("\\institute{" + " \\and\n".join(institutes) + "}")
    return "\n".join(lines)


def _numbered_authors(block: Block, printed: tuple[str, ...]) -> str:
    """The authors in Sciribe's look-alikes (steps 7d-2, 7d-3; its own commands): each
    name with its affiliations' numbers and its email, separated by \\and; then the
    affiliations, numbered. Springer Nature-style prints the names in a line, the
    affiliations one per line and the emails in an *E-mail(s):* line; MDPI-style each
    email after its author's first affiliation."""
    used, number = _numbered_places(block, printed)
    names = []
    for author in block.authors:
        if not author.name.strip():
            continue
        name = escape(author.name.strip())
        mine = list(dict.fromkeys(number[i] for i in author.affiliations or [] if i in number))
        if mine:
            name += f"\\inst{{{','.join(map(str, mine))}}}"
        if "email" in printed and author.email and author.email.strip():
            name += f"\\email{{{escape(author.email.strip())}}}"
        names.append(name)
    if not names:
        return ""
    lines = ["\\author{" + " \\and\n".join(names) + "}"]
    if used:
        places = " \\and\n".join(escape(place_text(place)) for place in used)
        lines.append("\\institute{" + places + "}")
    return "\n".join(lines)


def _elsevier_authors(block: Block, printed: tuple[str, ...]) -> str:
    """The authors as elsarticle takes them (step 7d-1): \\author with its affiliations'
    numbers, its ORCID beside the name and \\ead for the email; then each affiliation
    with organization (the department first), city and country."""
    used, number = _numbered_places(block, printed)
    lines = []
    for author in block.authors:
        if not author.name.strip():
            continue
        name = escape(author.name.strip())
        if "orcid" in printed and author.orcid and author.orcid.strip():
            name += f"\\,\\orcidlink{{{escape(author.orcid.strip())}}}"
        mine = list(dict.fromkeys(number[i] for i in author.affiliations or [] if i in number))
        marks = f"[{','.join(map(str, mine))}]" if mine else ""
        lines.append(f"\\author{marks}{{{name}}}")
        if "email" in printed and author.email and author.email.strip():
            lines.append(f"\\ead{{{escape(author.email.strip())}}}")
    if not lines:
        return ""
    for n, place in enumerate(used, 1):
        organisation = ", ".join(
            p.strip() for p in (place.department, place.organisation) if p.strip()
        )
        keys = (("organization", organisation), ("city", place.city), ("country", place.country))
        values = ", ".join(f"{k}={{{escape(v.strip())}}}" for k, v in keys if v.strip())
        lines.append(f"\\affiliation[{n}]{{{values}}}")
    return "\n".join(lines)


def _separate_authors(block: Block, printed: tuple[str, ...]) -> str:
    """An \\author for each name, then \\scplace for each affiliation and \\scemail: a
    class of the user's own that takes no \\and (revtex, aastex, sn-jnl), where they are
    its \\affiliation (or \\affil) and \\email (services/template_trial.py)."""
    places = {a.id: a for a in block.affiliations}
    lines = []
    for author in block.authors:
        if not author.name.strip():
            continue
        lines.append(f"\\author{{{escape(author.name.strip())}}}")
        shown = author.affiliations if "affiliations" in printed else []
        for place in (places[i] for i in shown or [] if i in places):
            lines.append(f"\\scplace{{{escape(place_text(place))}}}")
        if "email" in printed and author.email and author.email.strip():
            lines.append(f"\\scemail{{{escape(author.email.strip())}}}")
    return "\n".join(lines)


def uses_orcid(document: Document) -> bool:
    template = template_for(document)
    if "orcid" not in template.author_details or template.author_style in ("acm", "lncs"):
        return False  # acmart and llncs print the ORCID themselves
    return any(
        a.orcid and a.orcid.strip() and not b.source.strip()
        for b in document.blocks
        if b.type == "authors"
        for a in b.authors
    )


def abstract_to_latex(paragraphs: list[list[Span]]) -> str:
    """The abstract environment; the template's class prints its heading. Empty: nothing."""
    if _is_empty(paragraphs):
        return ""
    # Empty paragraphs at the end add nothing.
    while paragraphs and _is_empty(paragraphs[-1:]):
        paragraphs = paragraphs[:-1]
    return "\\begin{abstract}\n" + _paragraphs(paragraphs) + "\n\\end{abstract}"


def _env(ordered: bool) -> str:
    return "enumerate" if ordered else "itemize"


def list_to_latex(items: list[ListItem]) -> str:
    """itemize / enumerate, nested by level; one line per item (no blank lines)."""
    lines: list[str] = []
    stack: list[bool] = []  # ordered flag of each open list

    def indent() -> str:
        return "  " * (len(stack) - 1)

    for item in normalize_items(items) or [ListItem()]:
        while len(stack) - 1 > item.level:
            ordered = stack.pop()
            lines.append(f"{'  ' * len(stack)}\\end{{{_env(ordered)}}}")
        if stack and len(stack) - 1 == item.level and item.level > 0 and stack[-1] != item.ordered:
            ordered = stack.pop()
            lines.append(f"{'  ' * len(stack)}\\end{{{_env(ordered)}}}")
        if len(stack) - 1 < item.level or not stack:
            lines.append(f"{'  ' * len(stack)}\\begin{{{_env(item.ordered)}}}")
            stack.append(item.ordered)
        text = inline(item.spans)
        lines.append(f"{indent()}\\item {text}".rstrip())
    while stack:
        ordered = stack.pop()
        lines.append(f"{'  ' * len(stack)}\\end{{{_env(ordered)}}}")
    return "\n".join(lines)


@dataclass
class LatexSource:
    """The LaTeX for a whole document, and the chunk written for each block."""

    preamble: str
    chunks: list[tuple[str, str]] = field(default_factory=list)  # (block id, LaTeX)
    # The LaTeX view's pending changes (tracked.py): chunks then hold sentinels.
    authors: dict[str, str] = field(default_factory=dict)  # change id -> author
    deleted: dict[str, Deleted] = field(default_factory=dict)  # deletion key -> text

    @property
    def body(self) -> str:
        return strip(self.tracked_body)

    @property
    def tracked_body(self) -> str:
        return "\n\n".join(chunk for _, chunk in self.chunks)

    @property
    def text(self) -> str:
        """The LaTeX as shown and compiled."""
        return f"{self.preamble}\n{BEGIN}\n\n{self.body}\n\n{END}\n"

    @property
    def tracked_text(self) -> str:
        """The LaTeX with the pending changes' sentinels (tracked.py)."""
        return f"{self.preamble}\n{BEGIN}\n\n{self.tracked_body}\n\n{END}\n"

    def chunk_lines(self) -> list[tuple[str, int, int]]:
        """(block id, first line, last line) of each chunk in `text`, counted from 1."""
        # The preamble, a blank line, \begin{document} and a blank line come first.
        line = self.preamble.count("\n") + 4
        out = []
        for block_id, chunk in self.chunks:
            last = line + chunk.count("\n")
            out.append((block_id, line, last))
            line = last + 2  # the blank line between chunks
        return out


# Theorem-like environments (step 10b-2b), from defaults/structures.yaml: their name
# and heading. Defined only when used and when the template hasn't defined them.
THEOREMS = structure_defs.theorems()
_ALGORITHM2E = re.compile(
    r"\\(KwIn|KwOut|KwData|KwResult|KwRet|SetAlgo\w*|eIf|uIf|ForEach|DontPrintSemicolon)\b|\\;"
)
_ALGORITHM_ENV = re.compile(r"\\begin\{(algorithm\*?|algorithm2e|algorithmic)\}[\s\S]*?\\end\{\1\}")
_ALGORITHMIC_OLD = re.compile(
    r"\\(STATE|IF|ENDIF|FOR|ENDFOR|WHILE|ENDWHILE|REQUIRE|ENSURE|RETURN)\b"
)


def block_packages(document: Document) -> list[str]:
    """Preamble lines for the LaTeX blocks the paper holds: an algorithm package in the
    style its algorithms are written in (the three can't be loaded together), and the
    theorem-like environments it uses that the template doesn't define."""
    text = "\n".join(
        b.source if b.type == "latex" else f"\\begin{{{b.env}}}"
        for b in [*document.blocks, *(c for b in document.blocks for c in b.children)]
        if b.type == "latex" or b.type == "statement"
    )
    shared = template_for(document).statement_numbering == "shared"
    return _packages_for(text, shared)


def with_block_packages(source: str, shared: bool = False) -> str:
    """The LaTeX view's text as the preview compiles it: the lines `block_packages`
    would add for its blocks, when its preamble lacks one. They go on the
    \\begin{document} line, so every line keeps its number (errors and the jump between
    PDF and text point at the right line)."""
    start = source.find(BEGIN)
    if start < 0:
        return source
    lines = _packages_for(source[start:], shared)
    preamble = source[:start]
    if all(line in preamble for line in lines):
        return source
    return preamble + "".join(lines) + source[start:]


def algorithm_style(text: str) -> str | None:
    """The algorithm package the text's algorithms are written for, or None without
    algorithms: "algorithm2e", "algorithmic" (the older, uppercase one) or
    "algpseudocode"."""
    if not re.search(r"\\begin\{(algorithm|algorithmic)\}", text):
        return None
    # Only inside algorithms: \; is a space in maths too.
    inside = "\n".join(m.group(0) for m in _ALGORITHM_ENV.finditer(text))
    if _ALGORITHM2E.search(inside):
        return "algorithm2e"
    if _ALGORITHMIC_OLD.search(inside):
        return "algorithmic"
    return "algpseudocode"


# amsthm's three styles (step 4b-1): plain (italic text), definition and remark.
_THEOREM_STYLES = {
    "Definition": "definition",
    "Assumption": "definition",
    "Example": "definition",
    "Problem": "definition",
    "Remark": "remark",
    "Note": "remark",
}


def _packages_for(text: str, shared: bool = False) -> list[str]:
    lines: list[str] = []
    if "\\includegraphics" in text:
        lines.append("\\usepackage{graphicx}")
    if re.search(r"\\(toprule|midrule|bottomrule|cmidrule)\b", text):
        lines.append("\\usepackage{booktabs}")
    if "\\multirow" in text:
        lines.append("\\usepackage{multirow}")
    style = algorithm_style(text)
    if style:
        lines += structure_defs.algorithm_packages(style)
    used = [name for name in THEOREMS if re.search(rf"\\begin\{{{name}\*?\}}", text)]
    proof = re.search(r"\\begin\{proof\}", text) is not None
    if used or proof:
        # amsthm: its styles and its proof with the ∎ (step 4b-1). Each kind its own
        # counter, or with the template's shared numbering the first one's.
        lines.append("\\usepackage{amsthm}")
        lines.append("\\makeatletter")
        order = ("plain", "definition", "remark")
        ordered = sorted(used, key=lambda n: order.index(_THEOREM_STYLES.get(THEOREMS[n], "plain")))
        first = ordered[0] if ordered else ""
        for name in ordered:
            style = _THEOREM_STYLES.get(THEOREMS[name], "plain")
            counter = f"[{first}]" if shared and name != first else ""
            label = THEOREMS[name]
            # A class with the counter but not the environment (MDPI's theorem): the
            # counter is made again (\\relax counts as undefined).
            new = f"\\newtheorem{{{name}}}{counter}{{{label}}}"
            if not counter:
                new = f"\\expandafter\\let\\csname c@{name}\\endcsname\\relax{new}"
            lines.append(f"\\theoremstyle{{{style}}}\\@ifundefined{{{name}}}{{{new}}}{{}}")
        if proof:
            lines.append(
                "\\@ifundefined{proof}{\\newenvironment{proof}[1][Proof]"
                "{\\par\\noindent\\textit{#1.}\\ }{\\hfill\\rule{0.5em}{0.5em}\\par}}{}"
            )
        lines.append("\\makeatother")
    return lines


def page_lines(document: Document, template: Template) -> list[str]:
    """The preamble lines for the paper's page numbers, first-page footer and running
    header (PLAN.md §2.9, Phase 5 step 7b), as its template writes them."""
    rules, pages = template.pages, document.pages
    lines: list[str] = []
    footer = pages.footer.strip() if rules.footer else ""
    numbers = rules.numbers_on if pages.numbers is None else pages.numbers
    if numbers and rules.numbers:
        positions = dict(rules.numbers)
        lines.append(positions.get(pages.position, rules.numbers[0][1]))
        if not footer and rules.numbers_first:
            lines.append(rules.numbers_first)
    elif not numbers:
        lines.append(rules.numbers_off)
    lines = [line for line in lines if line]
    if footer:
        lines.append(rules.footer.replace("{text}", escape(footer)))
    header = pages.header.strip() if rules.header else ""
    if header:
        lines.append(rules.header.replace("{text}", escape(header)))
    return ["% Page numbers and the first-page footer, set by Sciribe", *lines] if lines else []


def document_preamble(document: Document) -> str:
    """The preamble Sciribe writes: the template's, then language and colours."""
    template = template_for(document)
    language = get_language(document.language)
    lines = [
        template.full_preamble.rstrip("\n"),
        *override_lines(template, class_template(document)),
        "% Language, colours and the packages blocks need, set by Sciribe",
        f"\\usepackage[shorthands=off,{language.babel}]{{babel}}",
        *language.script,
        # Always loaded, so an equation or a listing typed in the LaTeX view compiles
        # (a package loaded only when used would make the preamble change under the
        # user's edits). A template that loads them itself is not affected.
        "\\usepackage{amsmath}",
        # The maths keyboard's and the visual editor's symbols (\\mathbb, \\therefore…);
        # not where the template's fonts have them (newtxmath, mnras's sample: \\Bbbk).
        "\\ifdefined\\Bbbk\\else\\usepackage{amssymb}\\fi",
        "\\usepackage{graphicx}",
        "\\usepackage{booktabs}",  # tables with three rules (Phase 5 step 3)
        "\\usepackage{multirow}",  # cells merged down (step 3c)
        "\\usepackage{listings}",
        "\\usepackage{xcolor}",
        "\\usepackage{soul}",
        # Underline that breaks across lines; normalem keeps \emph italic.
        "\\usepackage[normalem]{ulem}",
    ]
    figure_name = document.figure_label(template.figure_name)
    if figure_name != "Figure" and language.code.startswith("en"):
        # babel names figures "Figure" at \begin{document}; the paper's name (IEEE's
        # "Fig.") is put back after it, as the Word view shows it.
        lines.append(f"\\AtBeginDocument{{\\renewcommand{{\\figurename}}{{{figure_name}}}}}")
    skipped = {f"\\usepackage{{{name}}}" for name in template.skip_packages}
    if "hyperref" in template.skip_packages:
        # The class loads hyperref with its own link colours (MDPI's, at \\begin{document}).
        skipped.add("\\hypersetup{hidelinks}")
    lines = [line for line in lines if not any(name in line for name in skipped)]
    lines += page_lines(document, template)
    # \maketitle needs a \title: an empty one until the paper's title is typed.
    # A class of the user's own may need its document started first (OUP's \\title).
    lines.append("\\AtBeginDocument{\\title{}}" if template.source_file else "\\title{}")
    if uses_orcid(document):
        lines.append("\\usepackage{orcidlink}")  # the ORCID logo next to a name
    lines += [line for line in block_packages(document) if line not in skipped]
    for name, (_, hex_value) in TEXT_COLOURS.items():
        lines.append(f"\\definecolor{{{latex_colour_name('text', name)}}}{{HTML}}{{{hex_value}}}")
    for name, (_, hex_value) in HIGHLIGHTS.items():
        lines.append(
            f"\\definecolor{{{latex_colour_name('highlight', name)}}}{{HTML}}{{{hex_value}}}"
        )
    lines += [
        # An empty paragraph in the Word view is a blank line in the PDF (PLAN.md §2.3).
        "\\newcommand{\\scblank}{\\par\\vspace{\\baselineskip}}",
        # Manual alignment of paragraphs and lists (PLAN.md §2.2); \\item is
        # redefined inside so each list item is aligned too.
        "\\usepackage{ragged2e}",
        "\\setlength{\\RaggedRightParindent}{\\parindent}",
        "\\setlength{\\JustifyingParindent}{\\parindent}",
        "\\newcommand{\\scAlign}[2]{\\par{#1\\let\\scItem\\item\\renewcommand{\\item}{\\scItem#1}#2\\par}}",
        "\\newcommand{\\scleft}[1]{\\scAlign{\\RaggedRight}{#1}}",
        "\\newcommand{\\sccenter}[1]{\\scAlign{\\Centering}{#1}}",
        "\\newcommand{\\scright}[1]{\\scAlign{\\RaggedLeft}{#1}}",
        "\\newcommand{\\scjustify}[1]{\\scAlign{\\justifying}{#1}}",
        "\\soulregister{\\textbf}{1}",
        "\\soulregister{\\emph}{1}",
        "\\soulregister{\\underline}{1}",
        "\\soulregister{\\textsubscript}{1}",
        "\\soulregister{\\textsuperscript}{1}",
        # French spacing before : ; ! ? breaks soul, so it is off inside highlights.
        "\\providecommand{\\NoAutoSpacing}{}",
        "\\newcommand{\\schl}[2]{{\\NoAutoSpacing\\sethlcolor{#1}\\hl{#2}}}",
        # A struck-through highlighted word: the rule is drawn over the highlight.
        "\\newcommand{\\schlst}[2]{{\\setbox0\\hbox{#2}\\setbox2\\hbox{\\schl{#1}{#2}}"
        "\\box2\\llap{\\rule[0.55ex]{\\wd0}{0.4pt}}}}",
        # Links (step 8), clickable but not boxed or coloured in print; loaded last,
        # as hyperref asks, and always, so a link typed in the LaTeX view compiles.
        "\\usepackage{hyperref}",
        "\\hypersetup{hidelinks}",
    ]
    lines = [line for line in lines if line not in skipped or line.startswith("%")]
    return "\n".join(lines) + "\n"


def write_document(
    document: Document,
    kept_sources: dict[str, tuple[str, str]] | None = None,
    *,
    marks: bool = False,
    tracked: bool = False,
):
    """Write the document as LaTeX.

    `kept_sources` maps a block id to (content hash, LaTeX the user wrote). If the
    block hasn't changed since, the user's own LaTeX is reused, so their
    formatting and % comments survive a trip through the Word view.

    `marks` (the preview only): pending changes are marked for the PDF viewer; a
    block with pending changes is then written afresh.

    `tracked` (the LaTeX view): pending changes are written with sentinels
    (tracked.py); `text` is still the clean LaTeX.
    """
    token = _MARKS.set(marks)
    tracker = _Tracker() if tracked else None
    track_token = _TRACK.set(tracker)
    try:
        source = _write_document(document, kept_sources or {}, marks, tracker)
    finally:
        _MARKS.reset(token)
        _TRACK.reset(track_token)
    if tracker:
        source.authors, source.deleted = tracker.authors, tracker.deleted
    return source


def _write_document(
    document: Document,
    kept_sources: dict[str, tuple[str, str]],
    marks: bool,
    tracker: _Tracker | None = None,
) -> LatexSource:
    preamble = document.preamble
    if preamble is None:
        preamble = document_preamble(document)
    if marks:
        preamble = preamble.rstrip("\n") + "\n" + "\n".join(MARK_PREAMBLE)
    source = LatexSource(preamble.rstrip("\n") + "\n")
    template = template_for(document)
    # Empty paragraphs at the end add nothing (the editor always keeps one there).
    blocks = list(document.blocks)
    while blocks and blocks[-1].type == "paragraph" and not blocks[-1].text.strip():
        blocks.pop()
    for block in blocks:
        kept = kept_sources.get(block.id)
        if tracker:
            tracker.block_id = block.id
        if kept and _caption_moved(block, kept[1], template):
            kept = None  # written again with the caption where the template puts it
        if kept and kept[0] == block.content_hash() and not (marks and _has_pending(block)):
            # The LaTeX view's own text; its sentinels only where it is shown again.
            chunk = kept[1] if tracker else strip(kept[1])
        elif block.change is not None:
            chunk = _float_change(block, template, tracker, marks)
        else:
            chunk = _whole_insertion(block, template, tracker) or block_to_latex(block, template)
        # An empty paragraph at the end, or an empty field, writes nothing; nor does a
        # figure or table pending deletion, outside the LaTeX view.
        if not chunk.strip() and (block.change is not None or _deleted_whole(block)):
            continue
        if chunk.strip() or block.type not in ("paragraph", *FIELD_ORDER):
            source.chunks.append((block.id, chunk))
    _place_maketitle(
        source,
        {b.id: b.type for b in blocks},
        template.maketitle_after,
        template.maketitle_command,
        template.opening_begin,
    )
    return source


def _caption_moved(block: Block, latex: str, template: Template) -> bool:
    """Whether a figure's or table's LaTeX has its caption on the other side from the
    paper's template (step 7a-2b-2: the position changed since it was written)."""
    if block.type not in ("image", "table"):
        return False
    other = "\\includegraphics" if block.type == "image" else "\\begin{tabular}"
    at, body = latex.find("\\caption"), latex.find(other)
    if at < 0 or body < 0:
        return False
    position = template.figure_position if block.type == "image" else template.table_position
    return (at < body) != (position == "above")


def _whole_insertion(block: Block, template, tracker: _Tracker | None) -> str | None:
    """In the LaTeX view, a list, heading, quotation or paragraph that is one pending
    insertion as a whole (Ask's new list): marked as a whole, its commands too, so
    rejecting it there takes \\begin{enumerate} and \\item with the text. None
    otherwise."""
    if tracker is None or block.type not in ("paragraph", "heading", "list", "quote"):
        return None
    spans = [s for run in block.span_lists() for s in run]
    changes = {s.change for s in spans}
    if not spans or len(changes) != 1:
        return None
    (change,) = changes
    if change is None or change.kind != "insertion":
        return None
    plain = replace(block)
    plain.spans = [replace(s, change=None) for s in block.spans]
    plain.items = [
        replace(i, spans=[replace(s, change=None) for s in i.spans]) for i in block.items
    ]
    plain.paragraphs = [[replace(s, change=None) for s in p] for p in block.paragraphs]
    token = _TRACK.set(None)
    try:
        latex = block_to_latex(plain, template)
    finally:
        _TRACK.reset(token)
    tracker.authors[change.change_id] = change.author
    return f"{INS_OPEN}{change.change_id}{INS_MID}{latex}{INS_CLOSE}"


def _all_changed(block: Block, change: Change) -> Block:
    """The block with all its text (a statement's body's too) one pending change."""
    return replace(
        block,
        spans=[replace(s, change=change) for s in block.spans],
        items=[replace(i, spans=[replace(s, change=change) for s in i.spans]) for i in block.items],
        paragraphs=[[replace(s, change=change) for s in p] for p in block.paragraphs],
        children=[_all_changed(c, change) for c in block.children],
    )


def _float_change(block: Block, template, tracker: _Tracker | None, marks: bool) -> str:
    """A figure or table pending as a whole (step 3d). In the LaTeX view an insertion
    is marked as a whole and a deletion is a deletion mark in its place, its LaTeX kept
    beside the text; in the marked preview an insertion's image or tabular is the mark
    and a deletion a mark that takes no room; elsewhere they read as accepted."""
    change = block.change
    assert change is not None
    if block.type == "statement" and marks and tracker is None and change.kind == "insertion":
        # Its text marked as one insertion, as typed text is (a deletion takes no room,
        # as a figure's).
        return block_to_latex(_all_changed(replace(block, change=None), change), template)
    plain = replace(block, change=None)
    token = _TRACK.set(None)
    mark_token = _MARKS.set(False)
    try:
        latex = block_to_latex(plain, template)
    finally:
        _TRACK.reset(token)
        _MARKS.reset(mark_token)
    if tracker is not None:
        tracker.authors[change.change_id] = change.author
        if change.kind == "insertion":
            return f"{INS_OPEN}{change.change_id}{INS_MID}{latex}{INS_CLOSE}"
        key = tracker.key(change.change_id)
        tracker.deleted[key] = Deleted(change.change_id, latex)
        return f"{DEL_OPEN}{key}{DEL_CLOSE}"
    if change.kind == "deletion":
        return f"\\scdelblock{{{change.change_id}}}" if marks else ""
    if not marks:
        return latex
    # The image or the tabular as the insertion's mark.
    lines = latex.split("\n")
    first = next(
        i
        for i, line in enumerate(lines)
        if line.startswith(("\\includegraphics", "\\begin{tabular}"))
    )
    last = (
        first
        if block.type == "image"
        else max(i for i, line in enumerate(lines) if line.startswith("\\end{tabular}"))
    )
    lines[first] = f"\\scins{{{change.change_id}}}{{%\n{lines[first]}"
    lines[last] += "}"
    return "\n".join(lines)


_DISPLAY_MATHS = re.compile(
    r"\\begin\{(equation|align|gather|multline|flalign|alignat|eqnarray|displaymath)(\*?)\}"
    r"[\s\S]*?\\end\{\1\2\}|(?<!\\)\\\[[\s\S]*?\\\]"
)
_BLANK_LINES = re.compile(r"\n[ \t]*(?=\n)")


def tidy_maths(source: str) -> str:
    """Display maths without blank lines (step 4a-1): in maths a blank line ends the
    paragraph, an error ("Missing $ inserted"). An equation left empty in the Word view
    has one, and Enter in a new equation in the LaTeX view makes one; each equation in
    the text is tidied, the text around them left as it is. Each blank line becomes a
    "%" line, so the lines keep their numbers (errors, the preview's clicks)."""
    return _DISPLAY_MATHS.sub(lambda m: _BLANK_LINES.sub("\n%", m.group()), source)


def _deleted_whole(block: Block) -> bool:
    """A LaTeX block (an equation) pending deletion as a whole (step 4a-1)."""
    changes = block.source_changes
    return (
        block.type == "latex"
        and not block.source.strip()
        and bool(changes)
        and all(c.kind == "deletion" for c in changes)
    )


def _has_pending(block: Block) -> bool:
    if block.change is not None:
        return True
    spans = [s for run in block.span_lists() for s in run]
    return any(s.change for s in spans) or any(block.keyword_changes)


def _place_maketitle(
    source: LatexSource,
    types: dict[str, str],
    after: tuple[str, ...] = ("title", "authors"),
    command: str = MAKETITLE,
    begin: str = "",
) -> None:
    """\\maketitle goes after the title or the authors, whichever comes last at the top
    (IEEEtran needs \\title and \\author before it); acmart's after the abstract and
    keywords too (`after`); without any of them, none. elsarticle's opening starts with
    `begin` (\\begin{frontmatter}) and ends with `command` (\\end{frontmatter})."""
    first = last = -1
    for i, (block_id, chunk) in enumerate(source.chunks):
        if types.get(block_id) not in FIELD_ORDER:
            break
        chunk = _without_maketitle(chunk, command, begin)
        source.chunks[i] = (block_id, chunk)
        if chunk.strip() and first < 0:
            first = i
        if types[block_id] in after and chunk.strip():
            last = i
    if last >= 0 and command:  # none: the class prints the title itself (aastex)
        block_id, chunk = source.chunks[last]
        source.chunks[last] = (block_id, f"{chunk}\n{command}")
        if begin and first >= 0:
            block_id, chunk = source.chunks[first]
            source.chunks[first] = (block_id, f"{begin}\n{chunk}")


def _without_maketitle(chunk: str, command: str = MAKETITLE, begin: str = "") -> str:
    chunk = chunk.strip()
    for end in {MAKETITLE, command}:
        if end and chunk.endswith(end):
            chunk = chunk[: -len(end)].rstrip()
    if begin and chunk.startswith(begin):
        chunk = chunk[len(begin) :].lstrip()
    return chunk


# References (PLAN.md §3, step 1a) ---------------------------------------------

# \cite{a,b}, \cite[p.~5]{a}, \citep, \citet, \parencite, \textcite, \nocite…
_CITE = re.compile(r"\\(?:no)?cite[a-zA-Z]*\*?\s*(?:\[[^\]]*\]\s*){0,2}\{([^}]*)\}")
BIBLIOGRAPHY_FILE = "references"  # the .bib written beside main.tex


def cited_keys(source: str) -> list[str]:
    """The keys the body cites, in order, each once."""
    start = source.find(BEGIN)
    body = source[start:] if start >= 0 else source
    keys: dict[str, None] = {}
    for match in _CITE.finditer(body):
        for key in match.group(1).split(","):
            if key.strip():
                keys[key.strip()] = None
    return list(keys)


def references_to_latex(block: Block, template: Template) -> str:
    """The References section (PLAN.md §3, step 2): its heading's name, the BibTeX
    style and the paper's .bib; LaTeX prints the list of the papers cited."""
    name = inline(block.spans, line_breaks=False).strip() or template.references_heading
    return (
        f"\\renewcommand{{\\{template.refname_macro}}}{{{name}}}\n"
        f"\\bibliographystyle{{{template.bibliography_style}}}\n"
        f"\\bibliography{{{BIBLIOGRAPHY_FILE}}}"
    )


# The References section's BibTeX style as typed in the LaTeX view; it is always the
# paper's (the template's .bst), chosen in the template bar (a paper's own .bst: Phase 7).
_SECTION_STYLE = re.compile(
    r"\\bibliographystyle\s*\{[^{}\n]*\}(?=\s*\\bibliography\s*\{" + BIBLIOGRAPHY_FILE + r"\})"
)

# An empty list every class accepts (IEEEtran stops at one without an item): the
# References heading alone, as the Word view shows it while nothing is cited.
EMPTY_LIST = "\\begin{thebibliography}{}\n\\item[]\n\\end{thebibliography}"


def with_bibliography(source: str, template: Template, keys: Iterable[str] | None = None) -> str:
    """What compiling needs for the paper's references (references.bib beside it):
    the template's BibTeX control (IEEE: six authors, then et al.); and while the
    paper cites something but has no References section (no \\bibliography), the
    list typeset into a box that is thrown away: LaTeX still records each citation's
    number, so the PDF shows them without a list, as the Word view does (PLAN.md §3,
    step 2). Not bibentry's \\nobibliography: it breaks on entries with a blank line,
    which IEEEtran writes for those with a URL or DOI.

    `keys`, the paper's references: while it cites none of them (nothing cited yet,
    or only keys it lacks), BibTeX would write an empty list, which some classes
    refuse; our References section is then written as an empty list instead."""
    begin, end = source.find(BEGIN), source.rfind(END)
    if begin < 0 or end < 0:
        return source
    ours = f"\\bibliographystyle{{{template.bibliography_style}}}"
    source = source[:begin] + _SECTION_STYLE.sub(lambda _: ours, source[begin:end]) + source[end:]
    cited = cited_keys(source)
    if keys is not None:
        known = set(keys)
        if not (known and "*" in cited) and not known.intersection(cited):
            ours = f"\\bibliography{{{BIBLIOGRAPHY_FILE}}}"
            return source[:begin] + source[begin:end].replace(ours, EMPTY_LIST) + source[end:]
    if not cited:
        return source
    body = source[begin:end]
    has_list = "\\bibliography{" in body or "\\printbibliography" in body
    if not has_list:
        lines = (
            f"\\bibliographystyle{{{template.bibliography_style}}}\n"
            f"{{\\setbox0=\\vbox{{\\bibliography{{{BIBLIOGRAPHY_FILE}}}}}}}\n\n"
        )
        source = source[:end] + lines + source[end:]
    if template.bibliography_control_cite:
        at = begin + len(BEGIN)
        source = source[:at] + "\n" + template.bibliography_control_cite + source[at:]
    return source


# The PDF in a style other than the template's (PLAN.md §3, step 6a-2) ------------
# The citations and the reference list as the Word view draws them (citeproc-js, as
# HTML), written into the LaTeX the preview compiles, so the two are the same in every
# style. The LaTeX view keeps its \cite commands; only what is compiled changes.

# Every citation command, as the editor finds them (latex_cite_links.js, cite_uses.js).
_PRINT_CITE = re.compile(r"\\([A-Za-z]*cite[A-Za-z]*)\*?\s*(?:\[[^\]\n]*\]\s*){0,2}\{[^}\n]*\}")
_NOT_PRINTED = {"nocite", "bstctlcite"}
_HTML_TAG = re.compile(r"<(/?)([a-zA-Z]+)([^>]*)>")
_URL = re.compile(r"https?://[^\s<>]+")


def printed_cites(source: str) -> list[re.Match]:
    """The body's citation commands, in order (not \\nocite)."""
    begin = source.find(BEGIN)
    return [
        m
        for m in _PRINT_CITE.finditer(source, max(begin, 0))
        if m.group(1).lower() not in _NOT_PRINTED
    ]


def _text(text: str) -> str:
    """Plain text from citeproc's HTML for LaTeX: entities read, specials escaped, and
    web addresses allowed to break after their slashes."""
    out, at = [], 0
    text = html.unescape(text)
    for m in _URL.finditer(text):
        out.append(escape(text[at : m.start()]))
        out.append(escape(m.group()).replace("/", "/\\allowbreak{}"))
        at = m.end()
    out.append(escape(text[at:]))
    return "".join(out)


def html_to_latex(text: str) -> str:
    """citeproc's HTML (italics, bold, superscript, small caps…) as LaTeX."""
    out: list[str] = []
    closers: list[str] = []
    at = 0
    for m in _HTML_TAG.finditer(text):
        out.append(_text(text[at : m.start()]))
        at = m.end()
        closing, tag, attrs = m.group(1), m.group(2).lower(), m.group(3).replace(" ", "")
        if tag == "br":
            out.append(" ")
            continue
        if closing:
            out.append(closers.pop() if closers else "")
            continue
        opener = {
            "i": "\\textit{",
            "em": "\\textit{",
            "b": "\\textbf{",
            "strong": "\\textbf{",
            "sup": "\\textsuperscript{",
            "sub": "\\textsubscript{",
        }.get(tag, "")
        if tag == "span":
            if "small-caps" in attrs:
                opener = "\\textsc{"
            elif "font-style:normal" in attrs:
                opener = "\\textup{"
            elif "font-weight:normal" in attrs:
                opener = "\\textmd{"
        out.append(opener)
        closers.append("}" if opener else "")
    out.append(_text(text[at:]))
    return "".join(out) + "".join(reversed(closers))


def _printed_list(entries: list[dict]) -> str:
    """The reference list as the class's thebibliography (its heading and spacing),
    with the style's own labels ([1], 1.) or none, hanging indented."""
    if not entries:
        return EMPTY_LIST
    labels = [html_to_latex(e.get("label") or "") for e in entries]
    if any(labels):
        widest = max(labels, key=len)
        items = [
            f"\\item[{{{lab}}}] {html_to_latex(e['html'])}"
            for lab, e in zip(labels, entries, strict=True)
        ]
        return (
            "\\begin{thebibliography}{"
            + widest
            + "}\n"
            + "\n".join(items)
            + "\n\\end{thebibliography}"
        )
    # Author-date: no labels, each entry's later lines indented.
    indent = "\\setlength{\\itemindent}{-\\leftmargin}"  # hanging, as styles print them
    items = [f"\\item[] {html_to_latex(e['html'])}" for e in entries]
    return (
        "\\begin{thebibliography}{\\hspace{1em}}"
        + indent
        + "\n"
        + "\n".join(items)
        + "\n\\end{thebibliography}"
    )


_HIDDEN_LIST = re.compile(
    r"\\bibliographystyle\{[^}]*\}\n\{\\setbox0=\\vbox\{\\bibliography\{[^}]*\}\}\}\n*"
)
_LIST = re.compile(r"\\bibliographystyle\{[^}]*\}\n\\bibliography\{" + BIBLIOGRAPHY_FILE + r"\}")


def with_printed_citations(source: str, printed: dict) -> str:
    """`source` with each citation replaced by its text as the Word view draws it and
    the References section's list by the style's (printed: the editor's
    printCitations). A raised citation (Nature, AMA…) takes no space before it."""
    texts = printed.get("texts") or []
    cites = printed_cites(source)
    if len(texts) != len(cites):
        return source  # the editor drew another text: compiled as it is
    out, at = [], 0
    for m, drawn in zip(cites, texts, strict=True):
        if drawn is None:
            continue
        before = source[at : m.start()]
        latex = html_to_latex(drawn)
        if latex.startswith("\\textsuperscript{"):
            before = before.rstrip(" ~")
        out.append(before + latex)
        at = m.end()
    out.append(source[at:])
    source = "".join(out)
    source = _HIDDEN_LIST.sub("", source)
    listing = _printed_list(printed.get("entries") or [])
    return _LIST.sub(lambda _: listing, source, count=1)
