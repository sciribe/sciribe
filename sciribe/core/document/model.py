"""The document model (PLAN.md §6): a list of blocks holding inline text.

Phase 0 covers paragraphs, headings, lists and LaTeX blocks (Phase 1 adds
quotations and the opening fields title, authors, abstract and keywords), with bold, italic, text
colour, highlight and tracked changes (insertions and deletions) as inline
marks. Colours are names from the fixed palette in colours.py.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import asdict, dataclass, field, replace
from typing import Any, Literal

BlockType = Literal[
    "paragraph",
    "heading",
    "list",
    "quote",
    "latex",
    "pagebreak",
    "columnbreak",  # Phase 5 step 7c
    "title",
    "authors",
    "abstract",
    "keywords",
    "references",
    "image",
    "table",
    "statement",
]
# How a table's lines are drawn (Phase 5 step 3): a grid of |…| and \hline (IEEE's
# sample), booktabs' three rules, or three \hline rules (Springer, Elsevier).
TABLE_LINES = ("grid", "booktabs", "rules")
TABLE_ALIGNS = ("l", "c", "r")
# The References section (PLAN.md §3, step 2): its heading's text; the list is drawn
# from the paper's references. At most one, always last; added by the user.
REFERENCES = "references"
# The opening fields (PLAN.md §2.2.2) are blocks that sit at the top, in this order,
# each at most once. A field the user removed is simply not there.
FIELD_ORDER = ("title", "authors", "abstract", "keywords")

MAX_LIST_LEVEL = 3  # LaTeX allows four levels of nested lists
ChangeKind = Literal["insertion", "deletion"]


def new_id(prefix: str = "b") -> str:
    return prefix + secrets.token_hex(4)


@dataclass(frozen=True)
class Change:
    """Marks a span as a pending tracked change."""

    kind: ChangeKind
    change_id: str
    author: str


@dataclass(frozen=True)
class SourceChange:
    """A pending change inside a LaTeX block's source (PLAN.md §2.4, step 10b): the
    source holds the text as if it were accepted. An insertion is source[start:end];
    a deletion is `text` (LaTeX), removed at `start`."""

    kind: ChangeKind
    change_id: str
    author: str
    start: int
    end: int
    text: str = ""

    def to_json(self) -> dict:
        out = {"kind": self.kind, "id": self.change_id, "author": self.author}
        out |= {"from": self.start, "to": self.end}
        if self.kind == "deletion":
            out["text"] = self.text
        return out

    @classmethod
    def from_json(cls, data: dict) -> SourceChange:
        start = int(data.get("from", 0))
        return cls(
            data.get("kind", "insertion"),
            str(data.get("id", "")),
            str(data.get("author", "")),
            start,
            int(data.get("to", start)),
            str(data.get("text", "")),
        )


def change_json(change: Change | None) -> dict | None:
    """A figure's or table's pending change (step 3d) as the file and the editor keep it."""
    if change is None:
        return None
    return {"kind": change.kind, "id": change.change_id, "author": change.author}


def change_from_json(data: object) -> Change | None:
    if not isinstance(data, dict) or data.get("kind") not in ("insertion", "deletion"):
        return None
    if not data.get("id"):
        return None
    return Change(data["kind"], str(data["id"]), str(data.get("author") or ""))


def rejected_source(source: str, changes: list[SourceChange]) -> str:
    """A LaTeX block's source as it reads with its pending changes rejected."""
    edits = []
    for c in changes:
        if c.kind == "insertion":
            edits.append((c.start, c.end, ""))
        else:
            edits.append((c.start, c.start, c.text))
    for start, end, text in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        source = source[:start] + text + source[end:]
    return source


Script = Literal["sub", "super"]

# What a paper may call its figures (step 2b): IEEE's short name or the full one.
FIGURE_NAMES = ("Fig.", "Figure")


@dataclass(frozen=True)
class Span:
    text: str
    bold: bool = False
    italic: bool = False
    change: Change | None = None
    color: str | None = None  # text colour name (PLAN.md §2.2.1)
    highlight: str | None = None  # highlight colour name
    underline: bool = False
    script: Script | None = None  # subscript or superscript
    # A field's label, typed like any text ("Abstract—"); printed in the template's
    # label style (PLAN.md §2.2.2). Text typed after it is not part of it.
    label: bool = False
    # The comments on this text (PLAN.md §2.4), by id; comments may overlap.
    comments: tuple[str, ...] = ()
    # An inline LaTeX piece (step 10b-3): `text` is LaTeX the Word view can't show as
    # text (\cite{…}, $…$), written as it is and shown as one unit. Never merged.
    latex: bool = False
    strike: bool = False  # strikethrough (\sout), not a tracked deletion
    # A footnote (PLAN.md §2.9, step 7a): `text` is empty and `note` holds the
    # footnote's own text. Written as \footnote{…}; never merged with neighbours.
    note: tuple[Span, ...] | None = None
    # A link's address (PLAN.md §2.9 Links, step 8): the text is the link's text.
    link: str | None = None

    def same_format(self, other: Span) -> bool:
        return self.format() == other.format()

    def format(self) -> tuple:
        return (
            self.bold,
            self.italic,
            self.change,
            self.color,
            self.highlight,
            self.underline,
            self.script,
            self.label,
            self.comments,
            self.latex,
            self.strike,
            self.note,
            self.link,
        )

    def with_text(self, text: str) -> Span:
        return replace(self, text=text)


@dataclass
class ListItem:
    """One item of a list. `level` 0 is the outermost list; `ordered` says
    whether the list holding this item is numbered."""

    spans: list[Span] = field(default_factory=list)
    level: int = 0
    ordered: bool = False


@dataclass
class Affiliation:
    """Where authors work; several authors can share one (PLAN.md §2.2.2)."""

    id: str = field(default_factory=lambda: new_id("a"))
    department: str = ""
    organisation: str = ""
    city: str = ""
    country: str = ""

    def lines(self) -> list[str]:
        place = ", ".join(p for p in (self.city.strip(), self.country.strip()) if p)
        parts = (self.department.strip(), self.organisation.strip(), place)
        return [p for p in parts if p]


@dataclass
class Author:
    """An author, with only the details they keep (PLAN.md §2.2.2): None (or False)
    means the detail was removed; "" means kept but not filled in yet."""

    name: str = ""
    email: str | None = None
    orcid: str | None = None
    # A society membership printed after the name, "Member, IEEE" (step 7c-1).
    membership: str | None = None
    affiliations: list[str] | None = None  # affiliation ids, in order
    corresponding: bool = False
    equal: bool = False
    funding: str | None = None


# The details an author can keep, in the form's order.
AUTHOR_DETAILS = (
    "email",
    "orcid",
    "membership",
    "affiliations",
    "corresponding",
    "equal",
    "funding",
)


@dataclass
class Block:
    type: BlockType
    spans: list[Span] = field(default_factory=list)
    level: int = 1  # headings only
    # A heading's section role as the user chose it in the outline (PLAN.md §2.4):
    # introduction, related_work…, "none" for no role; "" means detected from the
    # heading. Not part of the LaTeX.
    role: str = ""
    # The heading last held the Literature review role and lost it by Reset role: it
    # stays a candidate for Literature review's button, whatever its name (step 9).
    last_review: bool = False
    source: str = ""  # LaTeX blocks only
    # A LaTeX block's pending changes (step 10b); `source` reads as if accepted.
    source_changes: list[SourceChange] = field(default_factory=list)
    id: str = field(default_factory=new_id)
    items: list[ListItem] = field(default_factory=list)  # lists only, in reading order
    # Quotations and the abstract: their paragraphs (PLAN.md §2.2).
    paragraphs: list[list[Span]] = field(default_factory=list)
    # The keywords field: its terms, in order (its label is in `spans`).
    keywords: list[str] = field(default_factory=list)
    # A keyword's pending tracked change (an AI suggestion, PLAN.md §2.4), by its
    # place in `keywords`; empty when none is pending.
    keyword_changes: list[Change | None] = field(default_factory=list)

    # The comments on each keyword, by its place in `keywords`; empty when none has any.
    keyword_comments: list[tuple[str, ...]] = field(default_factory=list)

    def keyword_change(self, index: int) -> Change | None:
        return self.keyword_changes[index] if index < len(self.keyword_changes) else None

    def keyword_comment_ids(self, index: int) -> tuple[str, ...]:
        return self.keyword_comments[index] if index < len(self.keyword_comments) else ()

    def span_lists(self) -> list[list[Span]]:
        """Every run of text the block holds: its spans, list items and paragraphs."""
        inner = [run for child in self.children for run in child.span_lists()]
        return [self.spans, *(i.spans for i in self.items), *self.paragraphs, *inner]

    def comment_ids(self) -> set[str]:
        """The comments anchored in this block."""
        ids = {c for spans in self.span_lists() for s in spans for c in s.comments}
        return ids | {c for chip in self.keyword_comments for c in chip}

    # The authors field: the authors in order and their affiliations. Its `source`,
    # when not empty, is LaTeX written by hand in the LaTeX view, kept as written.
    authors: list[Author] = field(default_factory=list)
    affiliations: list[Affiliation] = field(default_factory=list)
    # Manual alignment of a paragraph or list: left, center, right or justify.
    # None follows the template (PLAN.md §2.2).
    align: str | None = None
    # An image (PLAN.md §4, Phase 5 step 1): its asset as "<id>/<name>" (the file is
    # assets/<id>/<name>, the asset Document.assets[<id>]), its width in percent of the
    # column (100, 75 or 50), whether it spans both columns, its key for
    # cross-references ("" until the caption is first written); the caption is `spans`.
    asset: str = ""
    width: int = 100
    wide: bool = False
    key: str = ""
    # A table (Phase 5 step 3): its cells are `paragraphs`, row by row, the first row
    # its header; `columns` each column's alignment (l, c, r), so the rows are
    # `columns` long; `lines` one of TABLE_LINES. Its caption is `spans`, `key` and
    # `wide` as an image's.
    columns: list[str] = field(default_factory=list)
    lines: str = "booktabs"
    # A figure's or table's placement as written by hand ("htbp", "!t"; step 3b);
    # "" for LaTeX's default, as Sciribe writes them.
    placement: str = ""
    # Merged cells (step 3c): each cell's (columns, rows) it spans, in `paragraphs`'
    # order; (0, 0) for a cell another covers; empty when none is merged.
    cell_spans: list[tuple[int, int]] = field(default_factory=list)
    # A figure or table inserted or deleted as a whole with Track changes on (step 3d):
    # the change it is pending as; None otherwise.
    change: Change | None = None
    # A statement (Phase 5 step 4b-1): its environment (theorem, lemma… or proof, as
    # written: thm stays thm) and its name, the [optional argument], as LaTeX; its body
    # is `children`, its \label `key`, a whole insertion or deletion `change`.
    env: str = ""
    title: str = ""
    # A statement's body (step 4b-1b): paragraphs, lists and LaTeX blocks (equations),
    # in order; a paragraph first.
    children: list[Block] = field(default_factory=list)

    def cell_span(self, index: int) -> tuple[int, int]:
        return self.cell_spans[index] if index < len(self.cell_spans) else (1, 1)

    @property
    def header_rows(self) -> int:
        """A table's header: its first row and the rows its cells span down to."""
        n = max(1, len(self.columns))
        rows = max(1, len(self.paragraphs) // n)
        header = 1
        grown = True
        while grown:
            grown = False
            for i in range(header * n):
                down = self.cell_span(i)[1]
                if down and i // n + down > header:
                    header, grown = i // n + down, True
        return min(header, rows)

    @property
    def rows(self) -> list[list[list[Span]]]:
        """A table's cells, row by row."""
        n = max(1, len(self.columns))
        return [self.paragraphs[i : i + n] for i in range(0, len(self.paragraphs), n)]

    @property
    def text(self) -> str:
        """The text as it reads with all pending changes accepted."""
        if self.type == "list":
            return "\n".join(_accepted_text(i.spans) for i in self.items)
        if self.type == "statement":
            return "\n".join(c.text if c.type != "latex" else c.source for c in self.children)
        if self.type in ("quote", "abstract"):
            return "\n".join(_accepted_text(p) for p in self.paragraphs)
        if self.type == "keywords":
            return ", ".join(self.keywords)
        if self.type == "authors":
            return ", ".join(a.name for a in self.authors)
        if self.type == "table":
            cells = ["\t".join(_accepted_text(c) for c in row) for row in self.rows]
            return "\n".join([_accepted_text(self.spans), *cells]).strip("\n")
        return _accepted_text(self.spans)

    def content_hash(self) -> str:
        """Identifies the block's content, independent of its id."""
        payload = json.dumps(
            [
                self.type,
                self.level,
                self.source,
                [c.to_json() for c in self.source_changes],
                self.align,
                [[i.level, i.ordered, _spans_key(i.spans)] for i in self.items],
                _spans_key(self.spans),
                [_spans_key(p) for p in self.paragraphs],
                self.keywords,
                [[c.kind, c.change_id, c.author] if c else None for c in self.keyword_changes],
                [list(c) for c in self.keyword_comments],
                authors_json(self.authors, self.affiliations),
                [
                    self.asset,
                    self.width,
                    self.wide,
                    self.key,
                    self.columns,
                    self.lines,
                    self.placement,
                    [list(c) for c in self.cell_spans],
                    [self.change.kind, self.change.change_id, self.change.author]
                    if self.change
                    else None,
                    self.env,
                    self.title,
                    [c.content_hash() for c in self.children],
                ],
            ]
        )
        return hashlib.sha1(payload.encode()).hexdigest()


def fit_table(block: Block) -> Block:
    """A table with at least one column and a full last row (a damaged file, a table
    written by hand)."""
    if not block.columns:
        block.columns = ["l"]
    n = len(block.columns)
    while not block.paragraphs or len(block.paragraphs) % n:
        block.paragraphs.append([])
    if block.cell_spans and not _spans_fit(block):
        block.cell_spans = []  # merged cells that don't fit the grid: none merged
    return block


def _spans_fit(block: Block) -> bool:
    """Whether every cell is covered exactly once by the merged cells."""
    n = len(block.columns)
    total = len(block.paragraphs)
    if len(block.cell_spans) != total:
        return False
    covered = [0] * total
    for i, (across, down) in enumerate(block.cell_spans):
        if (across, down) == (0, 0):
            continue
        row, col = divmod(i, n)
        if across < 1 or down < 1 or col + across > n or (row + down) * n > total:
            return False
        for r in range(row, row + down):
            for c in range(col, col + across):
                covered[r * n + c] += 1
                if (r, c) != (row, col) and block.cell_spans[r * n + c] != (0, 0):
                    return False
    return all(c == 1 for c in covered)


@dataclass
class Reply:
    author: str
    time: str  # ISO 8601, UTC
    text: str
    id: str = field(default_factory=lambda: new_id("r"))


@dataclass
class Comment:
    """A comment on a passage (PLAN.md §2.4). The passage carries a comment mark with
    its id; a comment whose passage is gone entirely is deleted with it, as in Word."""

    id: str
    author: str
    time: str  # ISO 8601, UTC
    text: str
    resolved: bool = False
    replies: list[Reply] = field(default_factory=list)
    # An Ask answer added as a comment: the question asked (shown above the answer).
    question: str = ""
    # Find citations' comment (step 8a): its lines, each a claim's paper (to insert or
    # dismiss), a contradicting paper, or a claim without one.
    citations: list[dict] = field(default_factory=list)


def comments_json(comments: list[Comment]) -> list[dict]:
    return [asdict(c) for c in comments]


def comments_from_json(data: object) -> list[Comment]:
    """Comments as saved or sent by the Word view; malformed entries are skipped."""
    out: list[Comment] = []
    for c in data if isinstance(data, list) else []:
        if not isinstance(c, dict) or not c.get("id"):
            continue
        replies = [
            Reply(
                str(r.get("author", "")),
                str(r.get("time", "")),
                str(r.get("text", "")),
                str(r.get("id") or new_id("r")),
            )
            for r in c.get("replies") or []
            if isinstance(r, dict)
        ]
        out.append(
            Comment(
                id=str(c["id"]),
                author=str(c.get("author", "")),
                time=str(c.get("time", "")),
                text=str(c.get("text", "")),
                resolved=c.get("resolved") is True,
                replies=replies,
                question=str(c.get("question") or ""),
                citations=[x for x in c.get("citations") or [] if isinstance(x, dict)],
            )
        )
    return out


IMAGE_WIDTHS = (100, 75, 50)


@dataclass
class Asset:
    """A file kept in the paper (PLAN.md §4): an image's bytes, under assets/<id>/<name>.
    Kept when its block is removed, so Undo brings it back (deleted in the Assets tab)."""

    id: str
    name: str  # the file name, as written in the LaTeX (safe characters only)
    data: bytes = field(repr=False, default=b"")
    mime: str = ""
    # The key of the figure that last showed it, kept after the figure is removed, so
    # deleting the file can warn of references to it (Phase 5 step 5b).
    key: str = ""
    # A chart's data and settings (Phase 5 step 6, charts.Chart.to_json()): the file is
    # its drawing, made again from them when the chart is edited.
    chart: dict | None = None
    # The style it was drawn in (charts.ChartStyle.to_json(): the template's font, size
    # and column width, step 6b-2): drawn again when the paper's differs.
    chart_style: dict | None = None

    @property
    def ref(self) -> str:
        """How an image block names it: <id>/<name>."""
        return f"{self.id}/{self.name}"

    @property
    def path(self) -> str:
        return f"assets/{self.ref}"


def new_document_id() -> str:
    return secrets.token_hex(16)


@dataclass
class PageSettings:
    """The paper's page settings (PLAN.md §2.9, Phase 5 step 7b), set in the template
    dialog as its template allows; shown in the PDF only. `numbers` None: the
    template's default."""

    numbers: bool | None = None
    position: str = ""  # one of the template's positions; "" for its first
    footer: str = ""  # the first-page footer (a copyright line); "" for none
    header: str = ""  # the running header, where the template has one

    def to_json(self) -> dict:
        out: dict = {}
        if self.numbers is not None:
            out["numbers"] = self.numbers
        for key in ("position", "footer", "header"):
            if getattr(self, key):
                out[key] = getattr(self, key)
        return out

    @classmethod
    def from_json(cls, data: object) -> PageSettings:
        if not isinstance(data, dict):
            return cls()
        numbers = data.get("numbers")
        return cls(
            numbers if isinstance(numbers, bool) else None,
            *(str(data.get(k) or "").strip() for k in ("position", "footer", "header")),
        )


@dataclass
class Document:
    blocks: list[Block] = field(default_factory=list)
    # Stays the same for the life of the document, across saves and renames
    # (the key for remembered view state, PLAN.md §10.2).
    id: str = field(default_factory=new_document_id)
    template: str = "ieee-conference"
    # Phase 0: the preamble is a document setting; None means "use the template's".
    preamble: str | None = None
    language: str = "en-US"  # see core/language.py (PLAN.md §2.10)
    spellcheck: bool = True
    # The most words this paper's abstract may have; None for the template's (PLAN.md
    # §2.4: set in the template dialog, as conferences using one template differ).
    abstract_words: int | None = None
    # The most keywords this paper may have; None for the template's (likewise).
    max_keywords: int | None = None
    # Track changes (PLAN.md §2.4): the user's own edits are recorded with their name.
    # Saved with the paper, so it stays on for co-authors.
    track_changes: bool = False
    # Comments (PLAN.md §2.4); only those whose passage is still there count.
    comments: list[Comment] = field(default_factory=list)
    # The AI history (PLAN.md §2.4), as saved rows (services/history.py reads them);
    # saved with the paper unless switched off for it.
    ai_history: list[dict] = field(default_factory=list)
    save_history: bool = True
    # The paper's references (PLAN.md §3, step 1a) as CSL-JSON items, each with its
    # key as "id" (core/citations/references.py).
    references: list[dict] = field(default_factory=list)
    # The files kept in the paper (PLAN.md §4), by id: images so far.
    assets: dict[str, Asset] = field(default_factory=dict)
    # The last literature review search (PLAN.md §12 step 9e-1): its cards and choices,
    # an optimisation kept in the .sciribe file only (core/review/cache.py); None if none.
    review: dict | None = None
    # The citations that passed the citation check (decided 2026-12-28): each one's mark,
    # its sentence and key (citing.check_mark), so it isn't judged again until the
    # sentence changes.
    checked_citations: list[str] = field(default_factory=list)
    # The References section's heading as last named (PLAN.md §3, step 2): kept when
    # the section is removed, for when it is added again; "" for the template's.
    references_heading: str = ""
    # The paper's citation style (PLAN.md §3, step 6a): a CSL style's key; "" for the
    # one its template suggests.
    citation_style: str = ""
    # That style's CSL when it was added (More styles…, step 6b-1), so the paper opens
    # in it on another computer; "" for a bundled one.
    citation_style_csl: str = ""
    # What figures are called in this paper ("Fig." or "Figure", PLAN.md §12 Phase 5
    # step 2b); "" for the template's.
    figure_name: str = ""
    # Page numbers, the first-page footer, the running header (step 7b).
    pages: PageSettings = field(default_factory=PageSettings)
    # The paper's own template values (Phase 7 step 7a: font, size, columns, paper…),
    # over its template's; only those that differ are kept.
    template_values: dict[str, Any] = field(default_factory=dict)
    # A template the user saved, when the paper is on one (step 7b-2b): its copy,
    # {key, name, category, base, values}, so the paper opens the same anywhere.
    template_custom: dict[str, Any] | None = None

    def figure_label(self, template_name: str) -> str:
        """What figures are called: the paper's choice, else the template's."""
        return self.figure_name or template_name

    def anchored_comments(self) -> list[Comment]:
        """The comments whose passage is still in the paper."""
        ids = {c for b in self.blocks for c in b.comment_ids()}
        return [c for c in self.comments if c.id in ids]

    def pending_changes(self) -> set[str]:
        # Statements' inner blocks too (step 4b-1b).
        inner = [c for b in self.blocks for c in b.children]
        spans = [s for b in self.blocks for run in b.span_lists() for s in run]
        keywords = [c for b in self.blocks for c in b.keyword_changes if c]
        source = {c.change_id for b in [*self.blocks, *inner] for c in b.source_changes}
        # Figures, tables and statements pending as a whole (steps 3d, 4b-1).
        whole = {b.change.change_id for b in self.blocks if b.change}
        return (
            {s.change.change_id for s in spans if s.change}
            | {c.change_id for c in keywords}
            | source
            | whole
        )


def is_field(block: Block) -> bool:
    return block.type in FIELD_ORDER


def field_block(key: str, label: str = "") -> Block:
    """An empty opening field; `label` starts the abstract or the keywords ("Abstract—").
    The authors field starts with no authors (its "+ Add author" shows)."""
    spans = [Span(label, label=True)] if label else []
    if key == "abstract":
        return Block("abstract", paragraphs=[spans])
    if key == "keywords":
        return Block("keywords", spans)
    return Block(key)  # type: ignore[arg-type]


def authors_json(authors: list[Author], affiliations: list[Affiliation]) -> dict:
    """The authors field's data, as stored in .sciribe files and the Word view."""
    return {
        "authors": [asdict(a) for a in authors],
        "affiliations": [asdict(a) for a in affiliations],
    }


def authors_from_json(data: dict | None) -> tuple[list[Author], list[Affiliation]]:
    data = data or {}
    affiliations = [
        Affiliation(**{k: str(v) for k, v in a.items() if k in _AFFILIATION_KEYS})
        for a in data.get("affiliations", []) or []
        if isinstance(a, dict) and a.get("id")
    ]
    known = {a.id for a in affiliations}
    authors = []
    for a in data.get("authors", []) or []:
        if not isinstance(a, dict):
            continue
        ids = a.get("affiliations")
        authors.append(
            Author(
                name=str(a.get("name", "")),
                email=_text_or_none(a.get("email")),
                orcid=_text_or_none(a.get("orcid")),
                membership=_text_or_none(a.get("membership")),
                affiliations=None if ids is None else [i for i in ids if i in known],
                corresponding=bool(a.get("corresponding", False)),
                equal=bool(a.get("equal", False)),
                funding=_text_or_none(a.get("funding")),
            )
        )
    return authors, affiliations


_AFFILIATION_KEYS = {"id", "department", "organisation", "city", "country"}


def _text_or_none(value: object) -> str | None:
    return None if value is None else str(value)


def body_spans(spans: list[Span]) -> list[Span]:
    """The spans without the field's label."""
    return [s for s in spans if not s.label]


def insert_field(blocks: list[Block], field_: Block) -> int:
    """Put a field in its place among the fields at the top; returns its index."""
    rank = FIELD_ORDER.index(field_.type)
    index = 0
    while (
        index < len(blocks)
        and is_field(blocks[index])
        and FIELD_ORDER.index(blocks[index].type) < rank
    ):
        index += 1
    blocks.insert(index, field_)
    return index


def normalize_items(items: list[ListItem]) -> list[ListItem]:
    """Each item at most one level deeper than the one before; the first at level 0."""
    out: list[ListItem] = []
    previous = -1
    for item in items:
        level = max(0, min(item.level, previous + 1, MAX_LIST_LEVEL))
        out.append(replace(item, level=level))
        previous = level
    return out


def _spans_key(spans: list[Span]) -> list:
    return [
        [
            s.text,
            s.bold,
            s.italic,
            s.change and [s.change.kind, s.change.change_id],
            s.color,
            s.highlight,
            s.underline,
            s.script,
            s.label,
            list(s.comments),
            s.latex,
            s.strike,
            None if s.note is None else _spans_key(list(s.note)),
            s.link,
        ]
        for s in spans
    ]


def _accepted_text(spans: list[Span]) -> str:
    return "".join(s.text for s in spans if not _is_deletion(s))


def _is_deletion(span: Span) -> bool:
    return span.change is not None and span.change.kind == "deletion"


def comment_first_word(block: Block, comment_id: str) -> bool:
    """Put a comment on the block's first word (a passage rewritten in the LaTeX view
    loses its comment marks, PLAN.md §2.4). False when the block has no text."""
    if block.type == "keywords" and block.keywords:
        while len(block.keyword_comments) < len(block.keywords):
            block.keyword_comments.append(())
        block.keyword_comments[0] = (*block.keyword_comments[0], comment_id)
        return True
    for spans in block.span_lists():
        for i, span in enumerate(spans):
            if span.label or not span.text.strip():
                continue
            lead = len(span.text) - len(span.text.lstrip())
            end = lead + len(span.text[lead:].split()[0])
            parts = [
                span.with_text(span.text[:lead]),
                replace(span, text=span.text[lead:end], comments=(*span.comments, comment_id)),
                span.with_text(span.text[end:]),
            ]
            spans[i : i + 1] = [p for p in parts if p.text]
            return True
    return False


def rejected_spans(spans: list[Span]) -> list[Span]:
    """The spans as they read once every pending change is rejected."""
    kept = [s for s in spans if not (s.change and s.change.kind == "insertion")]
    return merge_spans([replace(s, change=None) for s in kept])


def without_pending(document: Document) -> Document:
    """A copy of the document with every pending change rejected (the preview's view
    without pending changes, PLAN.md §2.3). Block ids are kept."""
    blocks = [r for b in document.blocks if (r := _rejected_block(b)) is not None]
    return replace(document, blocks=blocks)


def _rejected_block(block: Block) -> Block | None:
    """The block with its pending changes rejected; None when it was new as a whole."""
    if block.change is not None:
        # A figure, table or statement new as a whole goes; one deleted as a whole stays.
        if block.change.kind == "insertion":
            return None
        block = replace(block, change=None)
    keep = [
        i
        for i in range(len(block.keywords))
        if not ((c := block.keyword_change(i)) and c.kind == "insertion")
    ]
    return replace(
        block,
        children=[r for c in block.children if (r := _rejected_block(c)) is not None],
        spans=rejected_spans(block.spans),
        items=[replace(i, spans=rejected_spans(i.spans)) for i in block.items],
        paragraphs=[rejected_spans(p) for p in block.paragraphs],
        keywords=[block.keywords[i] for i in keep],
        keyword_changes=[],
        keyword_comments=[block.keyword_comment_ids(i) for i in keep]
        if block.keyword_comments
        else [],
        source=rejected_source(block.source, block.source_changes)
        if block.source_changes
        else block.source,
        source_changes=[],
    )


def merge_spans(spans: list[Span]) -> list[Span]:
    """Join neighbouring spans with the same formatting; drop empty ones."""
    merged: list[Span] = []
    for span in spans:
        if not span.text and span.note is None:
            continue
        if span.note is not None:
            merged.append(replace(span, note=tuple(merge_spans(list(span.note)))))
            continue
        if merged and merged[-1].same_format(span) and not span.latex:
            last = merged[-1]
            merged[-1] = last.with_text(last.text + span.text)
        else:
            merged.append(span)
    return merged


def accepted_spans(spans: list[Span]) -> list[Span]:
    """The spans as they read once every pending change is accepted."""
    return merge_spans(
        [
            replace(
                s, change=None, note=None if s.note is None else tuple(accepted_spans(list(s.note)))
            )
            for s in spans
            if not _is_deletion(s)
        ]
    )
