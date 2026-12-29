"""Reads LaTeX back into blocks (PLAN.md §6.3), Phase 0 subset.

Understood: \\section, \\subsection, \\subsubsection, paragraphs, itemize and
enumerate lists (nested), quote and quotation environments of paragraphs, the
title (\\title, with \\maketitle after it), the abstract environment and the
keywords (IEEEkeywords or keywords environment, terms separated by commas),
\\textbf, \\textit, \\emph, \\uline, \\underline, \\sout, \\textsubscript, \\textsuperscript,
\\textcolor and \\schl (highlight) with the palette's colours, and the usual escapes.
Inside text, any other command (\\cite{…}, \\ref{…}, \\footnote{…}) and inline maths
($…$, \\(…\\)) is kept as an inline LaTeX piece. Anything else becomes a LaTeX
block, so nothing is lost.
"""

from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import replace

from sciribe.core import structures as structure_defs
from sciribe.core.document.colours import HIGHLIGHTS, TEXT_COLOURS, latex_colour_name
from sciribe.core.document.model import MAX_LIST_LEVEL, Block, ListItem, Span, merge_spans
from sciribe.core.text import tx

from .writer import BEGIN, END, tabular_latex

# Inline commands and the formatting they give their argument.
_INLINE: dict[str, dict] = {
    "textbf": {"bold": True},
    "textit": {"italic": True},
    "emph": {"italic": True},
    "uline": {"underline": True},
    "underline": {"underline": True},
    "sout": {"strike": True},
    "st": {"strike": True},  # soul's, written inside a highlight
    "textsubscript": {"script": "sub"},
    "textsuperscript": {"script": "super"},
    "sclabel": {"label": True},  # a field's label (PLAN.md §2.2.2)
    "sclabelheading": {"label": True},  # on its own line (step 7a-2d)
}

_HEADING = re.compile(r"\\(chapter|section|subsection|subsubsection)\*?\s*\{")
# The commands for heading levels 1–3 in the paper's template (step 7b-1: report's
# chapters first), set while a source is read back (sync.py).
HEADING_COMMANDS: ContextVar[tuple[str, ...]] = ContextVar(
    "sciribe_heading_commands", default=("section", "subsection", "subsubsection")
)
# A heading's key (Phase 5 step 2a): \label{…} right after it, nothing else.
_LABEL_ONLY = re.compile(r"^\s*\\label\{([^{}\\]+)\}\s*$")
# A cross-reference with its name (Fig.~\ref{fig:a}, Section~\ref{sec:b}, an
# equation's Eq.~\eqref{eq:c}, step 4a-2): one piece.
_XREF = re.compile(r"[A-Z][A-Za-z]*\.?~\\(?:eq)?ref\{[^{}\\]+\}")
_SYMBOLS = {"%", "&", "#", "$", "_", "{", "}", " "}
_WORD_COMMANDS = {
    "textbackslash": "\\",
    "textasciitilde": "~",
    "textasciicircum": "^",
    "LaTeX": "LaTeX",
    "TeX": "TeX",
    "ldots": "…",
    "dots": "…",
}


# Commands that shape the document, not the text: a paragraph holding one is kept as
# a LaTeX block, not read as text with a piece in it.
_STRUCTURE = {
    "begin",
    "end",
    "item",
    "par",
    "section",
    "subsection",
    "subsubsection",
    "paragraph",
    "subparagraph",
    "chapter",
    "part",
    "title",
    "author",
    "maketitle",
    "documentclass",
    "usepackage",
    "newcommand",
    "renewcommand",
    "providecommand",
    "def",
    "let",
    "input",
    "include",
    "bibliography",
    "bibliographystyle",
    "printbibliography",
    "newpage",
    "clearpage",
    "appendix",
    "tableofcontents",
    "noindent",
    "centering",
    "raggedright",
}
# The marks of pending changes (tracked.py) are private-use characters; a piece must
# not hold one, as it can't be split.
_SENTINEL = re.compile("[\ue000-\ue004]")


def _read_piece(text: str, start: int, after_name: int) -> int:
    """The end of an inline piece: the command at `start` (its name ends at
    `after_name`), a *, and the [options] and {arguments} written right after it."""
    j = after_name
    if text[j : j + 1] == "*":
        j += 1
    while j < len(text) and text[j] in "[{":
        if text[j] == "{":
            inner, _ = _read_group(text, j)
            j += len(inner) + 2
        else:
            close = _bracket_end(text, j)
            if close < 0:
                raise Unsupported("unclosed [")
            j = close + 1
    if _SENTINEL.search(text, start, j):
        raise Unsupported(tx("latex.a_pending_change_inside_a"))
    return j


def _bracket_end(text: str, open_index: int) -> int:
    """The ] closing the [ at `open_index` (braces inside are skipped), or -1."""
    depth = 0
    i = open_index + 1
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "]" and depth == 0:
            return i
        i += 1
    return -1


def _maths_end(text: str, start: int) -> int:
    """The end of inline maths starting at `start` ($…$ or \\(…\\))."""
    close = "$" if text[start] == "$" else "\\)"
    i = start + (1 if close == "$" else 2)
    while i < len(text):
        if text.startswith(close, i):
            end = i + len(close)
            if _SENTINEL.search(text, start, end):
                raise Unsupported(tx("latex.a_pending_change_inside_maths"))
            return end
        if text[i] == "\\":
            i += 2
            continue
        i += 1
    raise Unsupported(tx("latex.maths_left_open"))


_TEXT_COLOUR = {latex_colour_name("text", n): n for n in TEXT_COLOURS}
_HIGHLIGHT = {latex_colour_name("highlight", n): n for n in HIGHLIGHTS}


_ALIGN = re.compile(r"\\sc(left|center|right|justify)\s*\{")
_ALIGN_NAMES = {"left": "left", "center": "center", "right": "right", "justify": "justify"}
_LIST_START = re.compile(r"\\begin\{(itemize|enumerate)\}")
# A quotation is written as quote; quotation (common in imported files) is read too.
_QUOTE = re.compile(r"\\begin\{(quote|quotation)\}(.*)\\end\{\1\}\Z", re.S)
# A statement (step 4b-1): a theorem-like environment or a proof, unstarred, its name
# in [ ], its \label; its body paragraphs of text (else it stays LaTeX).
_STATEMENT = re.compile(
    r"\\begin\{([A-Za-z]+)\}(?:\[([^\]]*)\])?\s*(?:\\label\{([^}]*)\})?(.*)\\end\{\1\}\Z", re.S
)
_TITLE = re.compile(r"\\title\s*\{")
_AUTHOR = re.compile(r"\\author\s*(?:\[[^\]]*\])?\s*\{")
_MAKETITLE = re.compile(r"\s*\\maketitle\s*\Z")
_ABSTRACT = re.compile(r"\\begin\{abstract\}(.*)\\end\{abstract\}\Z", re.S)
_KEYWORDS = re.compile(
    r"\\begin\{(IEEEkeywords|keywords|keyword|sckeywords)\}(.*)\\end\{\1\}\Z", re.S
)
# acmart's (step 7c-2): \keywords{…}, and the commands that follow an \author.
_KEYWORDS_COMMAND = re.compile(r"\\keywords\s*\{")
_ACM_AUTHOR_PART = re.compile(
    r"\s*\\(author|orcid|affiliation|email|ead|authorrunning|institute|scplace|scemail)\s*(?:\[[^\]]*\])?\s*\{"
)
# The opening's fields (step 7d-1): elsarticle's frontmatter around them, \maketitle or
# \end{frontmatter} after the last.
_FIELD_START = re.compile(
    r"\\(?:title|author|keywords)\b|\\begin\{(?:abstract|keyword|keywords|IEEEkeywords|sckeywords)\}"
)
_FRONTMATTER_BEGIN = re.compile(r"\A\\begin\{frontmatter\}\s*")
_OPENING_END = re.compile(r"\s*\\(?:maketitle|end\{frontmatter\})\s*\Z")
_LIST_TOKEN = re.compile(r"\\begin\{(itemize|enumerate)\}|\\end\{(itemize|enumerate)\}|\\item\b")


class Unsupported(ValueError):
    """The chunk uses LaTeX that Phase 0 can't show as text."""


def split_source(source: str) -> tuple[str, str] | None:
    """Split a full LaTeX file into (preamble, body). None if it has no body."""
    start = source.find(BEGIN)
    end = source.rfind(END)
    if start < 0 or end < start:
        return None
    return source[:start].rstrip("\n") + "\n", source[start + len(BEGIN) : end]


def split_chunks(body: str) -> list[str]:
    """Split the body into one chunk per block.

    Chunks are separated by blank lines. A heading on its own line is its own
    chunk, and an environment that contains blank lines stays in one piece.
    """
    raw = re.split(r"\n[ \t]*\n", body)
    chunks: list[str] = []
    pending = ""
    for part in raw:
        pending = f"{pending}\n\n{part}" if pending else part
        if _open_environments(pending) > 0:
            continue
        for piece in _split_figures(pending.strip("\n")):
            chunks.extend(_split_headings(piece))
        pending = ""
    if pending:
        for piece in _split_figures(pending.strip("\n")):
            chunks.extend(_split_headings(piece))
    return [c for c in chunks if c.strip()]


_FIGURE_BEGIN = re.compile(r"^[ \t]*\\begin\{((?:figure|table)\*?)\}", re.MULTILINE)


def _split_figures(chunk: str) -> list[str]:
    """A figure written on lines of its own, touching a paragraph without a blank line
    between, in a chunk of its own (step 1b): it stays an image, the text a paragraph."""
    out: list[str] = []
    rest = chunk
    while True:
        begin = _FIGURE_BEGIN.search(rest)
        if not begin:
            break
        end_tag = f"\\end{{{begin.group(1)}}}"
        end = rest.find(end_tag, begin.end())
        if end < 0:
            break
        line_end = rest.find("\n", end)
        line_end = len(rest) if line_end < 0 else line_end
        if rest[end + len(end_tag) : line_end].strip():
            break  # text after \end{figure} on its line: left as written
        before = rest[: begin.start()]
        if before.strip():
            out.append(before.rstrip("\n"))
        out.append(rest[begin.start() : line_end])
        rest = rest[line_end:].lstrip("\n")
    if rest.strip():
        out.append(rest)
    return out or [chunk]


def _open_environments(text: str) -> int:
    """Environments begun and not ended; elsarticle's frontmatter, around the opening's
    fields, doesn't hold them together (each is its own chunk, step 7d-1)."""
    text = _strip_comments(text)
    return len(re.findall(r"\\begin\{(?!frontmatter\})", text)) - len(
        re.findall(r"\\end\{(?!frontmatter\})", text)
    )


def _split_headings(chunk: str) -> list[str]:
    """Put each heading line of a chunk in a chunk of its own."""
    if _open_environments(chunk) > 0 or chunk.lstrip().startswith("\\begin"):
        return [chunk]
    out: list[str] = []
    current: list[str] = []
    for line in chunk.split("\n"):
        if _HEADING.match(line.strip()):
            if current:
                out.append("\n".join(current))
                current = []
            out.append(line)
        else:
            current.append(line)
    if current:
        out.append("\n".join(current))
    return [c for c in out if c.strip()]


def _strip_comments(text: str) -> str:
    return re.sub(r"(?<!\\)%.*", "", text)


# The References section as Sciribe writes it (PLAN.md §3, step 2): its heading's name,
# the BibTeX style and the paper's .bib.
_REFNAME = re.compile(r"\\renewcommand\s*\{?\\(?:refname|bibname)\}?\s*\{")
_BIBLIOGRAPHY = re.compile(r"\\bibliographystyle\s*\{[^{}]*\}\s*\\bibliography\s*\{references\}")


def _parse_references(text: str) -> list[Span] | None:
    """The heading of a References section chunk, or None when it isn't one."""
    name: list[Span] = []
    rest = text
    refname = _REFNAME.match(text)
    if refname:
        inner, rest = _read_group(text, refname.end() - 1)
        name = _parse_inline(inner.strip())
        rest = rest.strip()
    return name if _BIBLIOGRAPHY.fullmatch(rest) else None


def parse_chunk(chunk: str, block_id: str | None = None) -> Block:
    """Turn one chunk into a block, falling back to a LaTeX block."""
    kwargs = {"id": block_id} if block_id else {}
    text = _strip_comments(chunk).strip()
    try:
        if not text:
            raise Unsupported("only comments")
        if text == "\\scblank":
            return Block("paragraph", **kwargs)
        if text == "\\clearpage":
            return Block("pagebreak", **kwargs)
        if text == "\\newpage":  # a column break (step 7c)
            return Block("columnbreak", **kwargs)
        align = _ALIGN.match(text)
        if align:
            inner, rest = _read_group(text, align.end() - 1)
            if rest.strip():
                raise Unsupported(tx("latex.text_after_an_aligned_block"))
            block = parse_chunk(inner.strip(), block_id)
            if block.type not in ("paragraph", "list"):
                raise Unsupported(tx("latex.only_paragraphs_and_lists_can"))
            block.align = _ALIGN_NAMES[align.group(1)]
            return block
        if _LIST_START.match(text):
            return Block("list", items=_parse_list(text), **kwargs)
        statement = _STATEMENT.match(text)
        if statement and (
            statement.group(1) in structure_defs.theorems() or statement.group(1) == "proof"
        ):
            env, title, key, body = statement.groups()
            return Block(
                "statement",
                children=_statement_body(body),
                env=env,
                title=(title or "").strip(),
                key=(key or "").strip(),
                **kwargs,
            )
        quote = _QUOTE.match(text)
        if quote:
            return Block("quote", paragraphs=_parse_quote(quote.group(2)), **kwargs)
        opening = _FRONTMATTER_BEGIN.sub("", text)
        if _FIELD_START.match(opening):
            # The opening's start and end are the template's, written again around it.
            text = _OPENING_END.sub("", opening)
            chunk = _OPENING_END.sub("", _FRONTMATTER_BEGIN.sub("", chunk.strip()))
        keywords_command = _KEYWORDS_COMMAND.match(text)
        if keywords_command:
            inner, rest = _read_group(text, keywords_command.end() - 1)
            if rest.strip():
                raise Unsupported(tx("latex.text_after_the_keywords"))
            label, terms = _parse_keywords(inner)
            return Block("keywords", label, keywords=terms, **kwargs)
        keywords = _KEYWORDS.match(text)
        if keywords:
            label, terms = _parse_keywords(keywords.group(2))
            return Block("keywords", label, keywords=terms, **kwargs)
        abstract = _ABSTRACT.match(text)
        if abstract:
            return Block("abstract", paragraphs=_parse_quote(abstract.group(1)), **kwargs)
        author = _AUTHOR.match(text)
        if author:
            # Written by hand in the LaTeX view: kept as written (PLAN.md §2.2.2).
            _, rest = _read_group(text, author.end() - 1)
            rest = _acm_author_rest(rest)
            if rest.strip() and not _MAKETITLE.match(rest):
                raise Unsupported(tx("latex.text_after_the_authors"))
            source = _MAKETITLE.sub("", chunk.rstrip()).rstrip()
            return Block("authors", source=source, **kwargs)
        title = _TITLE.match(text)
        if title:
            inner, rest = _read_group(text, title.end() - 1)
            if rest.strip() and not _MAKETITLE.match(rest):
                raise Unsupported(tx("latex.text_after_the_title"))
            return Block("title", _parse_inline(inner), **kwargs)
        figure = _parse_figure(text, kwargs) or _parse_table(text, kwargs)
        if figure:
            return figure
        references = _parse_references(text)
        if references is not None:
            return Block("references", references, **kwargs)
        match = _HEADING.match(text)
        if match:
            title, rest = _read_group(text, match.end() - 1)
            label = _LABEL_ONLY.match(rest)
            if rest.strip() and not label:
                raise Unsupported(tx("latex.text_after_a_heading"))
            spans = _parse_inline(title)
            if any("\n" in s.text for s in spans):
                raise Unsupported(tx("latex.line_break_in_a_heading"))
            commands = HEADING_COMMANDS.get()
            name = match.group(1)
            # A command the template's levels lack: a chapter at the top, else the third.
            level = commands.index(name) + 1 if name in commands else 1 if name == "chapter" else 3
            block = Block("heading", spans, level=level, **kwargs)
            block.key = label.group(1).strip() if label else ""
            return block
        return Block("paragraph", _parse_inline(text), **kwargs)
    except Unsupported:
        return Block("latex", source=chunk, **kwargs)


_FIGURE = re.compile(
    r"\\begin\{(figure\*?)\}(?:\[([htbpH!]{1,6})\])?\s*\\centering\s*"
    r"\\includegraphics\[width=(0\.75|0\.5|1|1\.0)?\\(columnwidth|textwidth|linewidth)\]"
    r"\{assets/([A-Za-z0-9_-]+/[A-Za-z0-9_.-]+)\}\s*\\caption\{"
)
# The caption above the image (a template's position, step 7a-2b-2).
_FIGURE_ABOVE = re.compile(
    r"\\begin\{(figure\*?)\}(?:\[([htbpH!]{1,6})\])?\s*\\centering\s*\\caption\{"
)
_GRAPHICS = re.compile(
    r"\s*\\includegraphics\[width=(0\.75|0\.5|1|1\.0)?\\(columnwidth|textwidth|linewidth)\]"
    r"\{assets/([A-Za-z0-9_-]+/[A-Za-z0-9_.-]+)\}\s*\\end\{(figure\*?)\}\s*$"
)
_FIGURE_END = re.compile(r"\s*(?:\\label\{([^{}\\]*)\})?\s*\\end\{(figure\*?)\}\s*$")
_FIGURE_WIDTHS = {None: 100, "1": 100, "1.0": 100, "0.75": 75, "0.5": 50}


def _parse_figure(text: str, kwargs: dict) -> Block | None:
    """An image in the form Sciribe writes it (`figure_to_latex`), with the widths
    and environments a hand edit gives it; None for any other text. A figure written
    another way (other widths, more images) stays a LaTeX block."""
    match = _FIGURE.match(text)
    if not match:
        return _parse_figure_above(text, kwargs)
    # The environment says whether it spans the columns (figure* with \columnwidth,
    # as typed by hand, is read as spanning; Sciribe writes \textwidth).
    env, placement, share, _, asset = match.groups()
    wide = env == "figure*"
    caption, rest = _read_group(text, match.end() - 1)
    end = _FIGURE_END.match(rest)
    if not end or end.group(2) != env:
        return None
    spans = _parse_inline(caption)
    if any("\n" in s.text for s in spans):
        return None
    return Block(
        "image",
        spans,
        asset=asset,
        width=_FIGURE_WIDTHS[share],
        wide=wide,
        key=(end.group(1) or "").strip(),
        placement=placement or "",
        **kwargs,
    )


def _parse_figure_above(text: str, kwargs: dict) -> Block | None:
    """A figure with its caption (and key) above the image, as `figure_to_latex`
    writes it for a template that puts captions there; None for any other text."""
    match = _FIGURE_ABOVE.match(text)
    if not match:
        return None
    env, placement = match.groups()
    caption, rest = _read_group(text, match.end() - 1)
    key = ""
    inside = re.search(r"\\label\{([^{}\\]*)\}\s*$", caption)
    if inside:
        key, caption = inside.group(1), caption[: inside.start()]
    label = _LABEL.match(rest)
    if label:
        if key:
            return None
        key, rest = label.group(1), rest[label.end() :]
    graphics = _GRAPHICS.match(rest)
    if not graphics or graphics.group(4) != env:
        return None
    share, _, asset, _ = graphics.groups()
    spans = _parse_inline(caption)
    if any("\n" in s.text for s in spans):
        return None
    return Block(
        "image",
        spans,
        asset=asset,
        width=_FIGURE_WIDTHS[share],
        wide=env == "figure*",
        key=key.strip(),
        placement=placement or "",
        **kwargs,
    )


def _acm_author_rest(rest: str) -> str:
    """What follows acmart's \\orcid, \\affiliation, \\email and further \\author
    after an \\author (step 7c-2)."""
    while m := _ACM_AUTHOR_PART.match(rest):
        _, rest = _read_group(rest, m.end() - 1)
    return rest


def _parse_keywords(inner: str) -> tuple[list[Span], list[str]]:
    """The label (\\sclabel) and the terms, separated by commas or semicolons (MDPI);
    terms are plain text."""
    # llncs separates the keywords with \and, elsarticle with \sep.
    inner = re.sub(r"\s*\\(?:and|sep)\b\s*", ", ", inner)
    spans = _parse_inline(inner.strip())
    label = [s for s in spans if s.label]
    rest = [s for s in spans if not s.label]
    if any(s.format() != Span("").format() for s in rest):
        raise Unsupported("formatted keywords")
    terms = [t.strip() for t in re.split(r"[,;]", "".join(s.text for s in rest))]
    if terms and terms[-1].endswith("."):
        terms[-1] = terms[-1][:-1].rstrip()
    return label, [t for t in terms if t]


_ENV = re.compile(r"\\(begin|end)\{([A-Za-z]+\*?)\}|(?<!\\)\\(\[|\])")


def _statement_body(body: str) -> list[Block]:
    """A statement's body (step 4b-1b): paragraphs of text (separated by blank lines)
    and, between them, lists and other environments (equations) on their own; a list
    that can't be read, or any other environment, is kept as LaTeX. A paragraph first
    and last, as the Word view has them (for its heading, and to write on after an
    equation); empty ones there aren't written."""
    children: list[Block] = []

    def text(part: str) -> None:
        for piece in re.split(r"\n[ \t]*\n", part):
            piece = piece.strip()
            if piece:
                spans = [] if piece == "\\scblank" else _parse_inline(piece)
                children.append(Block("paragraph", spans))

    pos = 0
    start = None  # where the outermost environment began
    stack: list[str] = []
    for m in _ENV.finditer(body):
        name = m.group(2) if m.group(1) else "\\["
        opening = m.group(1) == "begin" or m.group(3) == "["
        if opening:
            if not stack:
                text(body[pos : m.start()])
                start = m.start()
            stack.append(name)
            continue
        if not stack or stack[-1] != name:
            raise Unsupported(tx("latex.an_environment_ends_that_didn"))
        stack.pop()
        if not stack and start is not None:
            segment = body[start : m.end()]
            block = None
            if name in ("itemize", "enumerate"):
                try:
                    block = parse_chunk(segment)
                except Unsupported:
                    block = None
            children.append(
                block if block and block.type == "list" else Block("latex", source=segment)
            )
            pos = m.end()
    if stack:
        raise Unsupported(tx("latex.an_environment_that_doesn_t"))
    text(body[pos:])
    if not children or children[0].type != "paragraph":
        children.insert(0, Block("paragraph"))
    if children[-1].type != "paragraph":
        children.append(Block("paragraph"))
    return children


def _parse_quote(inner: str) -> list[list[Span]]:
    """The paragraphs of a quotation or the abstract, separated by blank lines."""
    if "\\begin{" in inner or "\\end{" in inner:
        raise Unsupported(tx("latex.an_environment_inside_a_quotation"))
    paragraphs = []
    for part in re.split(r"\n[ \t]*\n", inner):
        part = part.strip()
        if part:
            paragraphs.append([] if part == "\\scblank" else _parse_inline(part))
    return paragraphs or [[]]


def _parse_list(text: str) -> list[ListItem]:
    """Read a (nested) itemize/enumerate environment into list items."""
    items: list[ListItem] = []
    stack: list[bool] = []
    current: list[str] | None = None  # LaTeX text of the item being read
    item_at: list[tuple[int, bool]] = []  # level and ordered of each item

    def finish() -> None:
        if current is not None:
            level, ordered = item_at[-1]
            items.append(ListItem(_parse_inline(" ".join(current).strip()), level, ordered))

    pos = 0
    for m in _LIST_TOKEN.finditer(text):
        between = text[pos : m.start()]
        if between.strip():
            if current is None:
                raise Unsupported(tx("latex.text_outside_an_item"))
            current.append(between)
        pos = m.end()
        token = m.group(0)
        if token.startswith("\\begin"):
            if len(stack) > MAX_LIST_LEVEL:
                raise Unsupported(tx("latex.list_nested_too_deeply"))
            stack.append(m.group(1) == "enumerate")
        elif token.startswith("\\end"):
            if not stack or stack[-1] != (m.group(2) == "enumerate"):
                raise Unsupported("unbalanced list")
            stack.pop()
            if not stack:
                if text[pos:].strip():
                    raise Unsupported(tx("latex.text_after_the_list"))
                break
        else:
            if not stack:
                raise Unsupported(tx("latex.item_outside_a_list"))
            if text[pos : pos + 1] == "[":
                raise Unsupported(tx("latex.item_with_its_own_label"))
            finish()
            current = []
            item_at.append((len(stack) - 1, stack[-1]))
    if stack:
        raise Unsupported("unclosed list")
    finish()
    return items


# A table as Sciribe writes it or as typed by hand (step 3b): the environment and a
# placement; \centering or a center environment; the caption above.
_TABLE = re.compile(r"\\begin\{(table\*?)\}(?:\[([htbpH!]{1,6})\])?\s*")
_CENTER = re.compile(r"\\centering\s*|\\begin\{center\}\s*")
_LABEL = re.compile(r"\s*\\label\{([^{}\\]*)\}\s*")
_TABULAR = re.compile(r"\s*\\begin\{tabular\}\{([^{}]*)\}(.*?)\\end\{tabular\}\s*", re.S)
# What a cell can't hold: rules in a row (a rule goes between rows).
_TABLE_COMMANDS = re.compile(r"\\(hline|cline|toprule|midrule|bottomrule|cmidrule)\b")
# A rule between rows: Sciribe's tables are checked by writing them again.
_RULE = re.compile(
    r"\s*\\(?:hline|toprule|midrule|bottomrule|cline\{\d+-\d+\}|cmidrule(?:\([lr]*\))?\{\d+-\d+\})"
)
_MULTICOLUMN = re.compile(r"\\multicolumn\{(\d+)\}\{[^{}]*\}\{")
_MULTIROW = re.compile(r"\\multirow\{(\d+)\}\{\*\}\{")


def _table_rows(body: str) -> list[tuple[list[str], list[str]]] | None:
    """The tabular's rows as (rules before it, its cells), the last entry the rules
    after the last row with no cells; None when it isn't plain rows of cells."""
    segments: list[list[str]] = [[]]  # cells of each segment between row breaks
    cell_start = 0
    depth = 0
    i = 0
    pieces: list[str] = []
    while i < len(body):
        ch = body[i]
        if ch == "\\":
            if depth == 0 and body[i + 1 : i + 2] == "\\":
                pieces.append(body[cell_start:i])
                segments[-1] = pieces
                segments.append([])
                pieces = []
                i += 2
                cell_start = i
                continue
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        elif ch == "&" and depth == 0:
            pieces.append(body[cell_start:i])
            cell_start = i + 1
        i += 1
    pieces.append(body[cell_start:])
    segments[-1] = pieces
    rows: list[tuple[list[str], list[str]]] = []
    for cells in segments:
        rules: list[str] = []
        first = cells[0]
        while match := _RULE.match(first):
            rules.append(match.group(0).strip())
            first = first[match.end() :]
        cells = [first, *cells[1:]]
        if rows and first.lstrip().startswith(("[", "*")):
            return None  # \\[2pt] or \\*: spacing Sciribe doesn't keep
        if any(_TABLE_COMMANDS.search(c) for c in cells):
            return None
        rows.append((rules, cells))
    *body_rows, (end_rules, end_cells) = rows
    if any(c.strip() for c in end_cells) or not body_rows:
        return None
    return [*body_rows, (end_rules, [])]


def _parse_table(text: str, kwargs: dict) -> Block | None:
    """A table Sciribe can show: in the form it writes it (`table_to_latex`) or as
    typed by hand (step 3b): a placement, \\centering or a center environment, the
    caption above a tabular of l, c, r columns, its \\label in the caption, after it or
    after the tabular, the rules of one kind of lines (grid, booktabs, three \\hline).
    None for any other table (a LaTeX block, kept as written)."""
    match = _TABLE.match(text)
    if not match:
        return None
    env, placement = match.group(1), match.group(2) or ""
    end_tag = f"\\end{{{env}}}"
    if not text.endswith(end_tag):
        return None
    inner = text[match.end() : -len(end_tag)].strip()
    center = _CENTER.match(inner)
    if not center:
        return None
    inner = inner[center.end() :]
    if center.group(0).startswith("\\begin"):
        if not inner.rstrip().endswith("\\end{center}"):
            return None
        inner = inner.rstrip()[: -len("\\end{center}")]
    keys: list[str] = []

    def read_caption(rest: str) -> tuple[str, str] | None:
        """The caption at the start of `rest` and its key (inside or after it)."""
        if not rest.startswith("\\caption{"):
            return None
        caption, rest = _read_group(rest, len("\\caption"))
        inside = re.search(r"\\label\{([^{}\\]*)\}\s*$", caption)
        if inside:
            keys.append(inside.group(1))
            caption = caption[: inside.start()]
        label = _LABEL.match(rest)
        if label:
            keys.append(label.group(1))
            rest = rest[label.end() :]
        return caption, rest

    # The caption above the tabular, or below it (a template's position, step 7a-2b-2).
    above = read_caption(inner)
    rest = above[1] if above else inner
    tabular = _TABULAR.match(rest)
    if not tabular:
        return None
    rest = rest[tabular.end() :]
    if above:
        caption = above[0]
        label = _LABEL.match(rest)
        if label:
            keys.append(label.group(1))
            rest = rest[label.end() :]
    else:
        below = read_caption(rest.lstrip())
        if below is None:
            return None
        caption, rest = below
    if rest.strip() or len(keys) > 1:
        return None
    key = keys[0] if keys else ""
    spec, body = tabular.group(1).replace(" ", ""), tabular.group(2)
    grid = re.fullmatch(r"\|(?:[lcr]\|)+", spec)
    if not grid and not re.fullmatch(r"[lcr]+", spec):
        return None
    columns = list(spec.replace("|", ""))
    rows = _table_rows(body)
    if rows is None:
        return None
    *cells_rows, _ = rows
    placed = _place_cells([cells for _, cells in cells_rows], len(columns))
    if placed is None:
        return None
    cells, cell_spans = placed
    first_rule = cells_rows[0][0][:1]
    lines = "grid" if grid else "booktabs" if first_rule == ["\\toprule"] else "rules"
    spans = _parse_inline(caption)
    if any("\n" in s.text for s in spans + [s for c in cells for s in c]):
        return None
    table = Block(
        "table",
        spans,
        paragraphs=cells,
        columns=columns,
        lines=lines,
        wide=env == "table*",
        key=key.strip(),
        placement=placement,
        cell_spans=cell_spans if any(c != (1, 1) for c in cell_spans) else [],
        **kwargs,
    )
    # Only what Sciribe writes the same way again (the rules, merged cells): anything
    # else stays a LaTeX block, as typed.
    written = "".join(tabular_latex(table))
    typed = f"\\begin{{tabular}}{{{spec}}}{body}\\end{{tabular}}"
    if re.sub(r"\s+", "", written) != re.sub(r"\s+", "", typed):
        return None
    return table


def _place_cells(
    rows: list[list[str]], n: int
) -> tuple[list[list[Span]], list[tuple[int, int]]] | None:
    """The typed rows' cells on the grid: \\multicolumn and \\multirow unwrapped into
    the cells they span; under a cell spanning down an empty cell (or an empty
    \\multicolumn as wide). None when the cells don't fill the grid."""
    total = len(rows) * n
    cells: list[list[Span]] = [[] for _ in range(total)]
    spans: list[tuple[int, int]] = [(1, 1)] * total
    taken = [False] * total
    for r, typed in enumerate(rows):
        c = 0
        for source in typed:
            if c >= n:
                return None
            text = source.strip()
            if taken[r * n + c]:
                # Under a cell spanning down: this typed cell is its place here, empty
                # (an empty \\multicolumn as wide as it).
                origin = next(
                    (i for i in range(r * n + c, -1, -n) if spans[i] != (0, 0) and i // n < r),
                    None,
                )
                if origin is None:
                    return None
                across = spans[origin][0]
                multi = _MULTICOLUMN.match(text)
                if (multi and int(multi.group(1)) != across) or (not multi and across > 1):
                    return None
                if multi:
                    inner, rest = _read_group(text, multi.end() - 1)
                    if inner.strip() or rest.strip():
                        return None
                elif text:
                    return None
                c += across
                continue
            across = down = 1
            multi = _MULTICOLUMN.match(text)
            if multi:
                across = int(multi.group(1))
                text, rest = _read_group(text, multi.end() - 1)
                if rest.strip():
                    return None
                text = text.strip()
            multi = _MULTIROW.match(text)
            if multi:
                down = int(multi.group(1))
                text, rest = _read_group(text, multi.end() - 1)
                if rest.strip():
                    return None
            if across < 1 or down < 1 or c + across > n or r + down > len(rows):
                return None
            i = r * n + c
            cells[i] = _parse_inline(text.strip())
            spans[i] = (across, down)
            for rr in range(r, r + down):
                for cc in range(c, c + across):
                    if taken[rr * n + cc]:
                        return None
                    taken[rr * n + cc] = True
                    if (rr, cc) != (r, c):
                        spans[rr * n + cc] = (0, 0)
            c += across
        if c != n:
            return None
    return cells, spans


def _read_group(text: str, open_index: int) -> tuple[str, str]:
    """Read a {...} group starting at `open_index`; return (inside, rest)."""
    if open_index >= len(text) or text[open_index] != "{":
        raise Unsupported("expected {")
    depth = 0
    i = open_index
    while i < len(text):
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[open_index + 1 : i], text[i + 1 :]
        i += 1
    raise Unsupported("unbalanced braces")


def _parse_inline(text: str, fmt: Span | None = None) -> list[Span]:
    """Read inline LaTeX; `fmt` holds the formatting of the enclosing commands."""
    fmt = fmt or Span("")
    spans: list[Span] = []
    buf: list[str] = []

    def flush() -> None:
        if buf:
            spans.append(fmt.with_text("".join(buf)))
            buf.clear()

    def piece(end: int) -> None:
        flush()
        spans.append(replace(fmt, text=text[i:end], latex=True))

    text = re.sub(r"[^\S\u00a0]+", " ", text)  # a non-breaking space is kept
    i = 0
    while i < len(text):
        ch = text[i]
        if ch.isupper() and (i == 0 or not text[i - 1].isalnum()):
            xref = _XREF.match(text, i)
            if xref:
                piece(xref.end())
                i = xref.end()
                continue
        if ch == "\\":
            nxt = text[i + 1 : i + 2]
            if nxt in _SYMBOLS:
                buf.append(nxt)
                i += 2
                continue
            if nxt == "\\":
                # A line break; \\[2pt] and \\* stay LaTeX.
                j = i + 2
                if text[j : j + 2] == "{}":
                    j += 2
                elif text[j : j + 1] in ("[", "*"):
                    raise Unsupported(tx("latex.line_break_with_options"))
                if text[j : j + 1] == " ":
                    j += 1
                while buf and buf[-1] == " ":
                    buf.pop()
                buf.append("\n")
                i = j
                continue
            if nxt == "(":
                end = _maths_end(text, i)
                piece(end)
                i = end
                continue
            m = re.match(r"[A-Za-z]+", text[i + 1 :])
            if not m:
                # \, \; \- and the like: a piece of their own.
                if not nxt or nxt.isspace():
                    raise Unsupported(f"command at {i}")
                piece(i + 2)
                i += 2
                continue
            name = m.group(0)
            j = i + 1 + len(name)
            if name in _INLINE:
                inner, _ = _read_group(text, j)
                end = j + len(inner) + 2
                flush()
                inner_fmt = replace(fmt, **_INLINE[name])
                spans.extend(_parse_inline(inner, inner_fmt))
                i = end
                continue
            if name in ("textcolor", "schl", "schlst"):
                colour, _ = _read_group(text, j)
                k = j + len(colour) + 2
                inner, _ = _read_group(text, k)
                end = k + len(inner) + 2
                names = _TEXT_COLOUR if name == "textcolor" else _HIGHLIGHT
                if colour.strip() not in names:
                    raise Unsupported(f"colour {colour}")
                flush()
                if name == "textcolor":
                    inner_fmt = replace(fmt, color=names[colour.strip()])
                else:
                    inner_fmt = replace(fmt, highlight=names[colour.strip()])
                    if name == "schlst":
                        inner_fmt = replace(inner_fmt, strike=True)
                spans.extend(_parse_inline(inner, inner_fmt))
                i = end
                continue
            if name == "mbox" and text[j : j + 2] == "{}":
                i = j + 2  # an empty line between line breaks
                continue
            if name in _WORD_COMMANDS:
                buf.append(_WORD_COMMANDS[name])
                if text[j : j + 2] == "{}":
                    j += 2
                elif text[j : j + 1] == " ":
                    j += 1
                i = j
                continue
            if name == "href" and text[j : j + 1] == "{":
                # A link (step 8): its text read like any text, carrying the address.
                address, _ = _read_group(text, j)
                k = j + len(address) + 2
                if text[k : k + 1] == "{":
                    inner, _ = _read_group(text, k)
                    flush()
                    link = replace(fmt, link=_url_text(address))
                    spans.extend(_parse_inline(inner, link))
                    i = k + len(inner) + 2
                    continue
            if name == "url" and text[j : j + 1] == "{":
                address, _ = _read_group(text, j)
                flush()
                url = _url_text(address)
                spans.append(replace(fmt, text=url, link=url))
                i = j + len(address) + 2
                continue
            if name == "footnote" and text[j : j + 1] == "{":
                # A footnote (step 7a): its text read like any text; one the Word
                # view can't show (a footnote inside it, display maths) stays LaTeX.
                inner, _ = _read_group(text, j)
                end = j + len(inner) + 2
                try:
                    note = _parse_inline(inner)
                except Unsupported:
                    note = None
                if note is not None and not any(s.note is not None for s in note):
                    flush()
                    spans.append(Span("", note=tuple(merge_spans(note))))
                    i = end
                    continue
            if name in _STRUCTURE:
                raise Unsupported(f"\\{name}")
            end = _read_piece(text, i, j)
            piece(end)
            i = end
            continue
        if ch == "$":
            if text[i + 1 : i + 2] == "$":
                raise Unsupported(tx("latex.display_maths_inside_text"))
            end = _maths_end(text, i)
            piece(end)
            i = end
            continue
        if ch in "{}^_&#":
            raise Unsupported(ch)
        if ch == "~":
            buf.append("\u00a0")
        elif text.startswith("---", i):
            buf.append("—")
            i += 3
            continue
        elif text.startswith("--", i):
            buf.append("–")
            i += 2
            continue
        else:
            buf.append(ch)
        i += 1
    flush()
    return merge_spans(_struck_spaces(merge_spans(spans)))


def _url_text(address: str) -> str:
    """A link's address as written in \\href or \\url, its escapes undone."""
    return re.sub(r"\\([%#{}&_$~])", r"\1", address.strip())


def _struck_spaces(spans: list[Span]) -> list[Span]:
    """The highlighted spaces between \\schlst words take the words' formatting: the
    writer leaves them only highlighted so lines can break there."""
    out = list(spans)
    for k in range(1, len(out) - 1):
        before, span, after = out[k - 1], out[k], out[k + 1]
        if (
            span.text.isspace()
            and span.highlight
            and not span.strike
            and before.strike
            and before.same_format(after)
            and before.highlight == span.highlight
            and before.change == span.change
        ):
            out[k] = before.with_text(span.text)
    return out
