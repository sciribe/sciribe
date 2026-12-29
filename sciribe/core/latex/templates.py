"""LaTeX templates (PLAN.md §7.1). Phase 0 has only the one used for the preview test.

Each template records its key facts (font, size, columns, paper), which of them
the user may change, and its colour policy as stated by the template's own
instructions (PLAN.md §2.2.1).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import Any, Literal

from sciribe.core.document.model import TABLE_LINES
from sciribe.core.registry import Registry
from sciribe.core.text import tx

ColourRule = Literal["forbids", "allows", "says-nothing"]
Align = Literal["left", "center", "right", "justify"]
ALIGN_NAMES = {key: tx(f"align.{key}") for key in ("left", "center", "right", "justify")}

# The fonts a template's text can be set in (Phase 7 step 7a): the name users know, the
# OpenType family the PDF uses (TeX Gyre and Latin Modern, fetched by Tectonic) and the
# Word view's CSS stack.
FONTS: dict[str, tuple[str, str]] = {
    "Times": (
        "texgyretermes",
        '"Times New Roman", Times, "TeX Gyre Termes", "Nimbus Roman", "Liberation Serif", serif',
    ),
    "Palatino": (
        "texgyrepagella",
        '"Palatino Linotype", Palatino, "TeX Gyre Pagella", "URW Palladio L", serif',
    ),
    "Latin Modern": (
        "lmroman10",
        '"Latin Modern Roman", "CMU Serif", "Computer Modern", Georgia, serif',
    ),
    "Helvetica": (
        "texgyreheros",
        'Helvetica, Arial, "TeX Gyre Heros", "Nimbus Sans", "Liberation Sans", sans-serif',
    ),
}
# Paper sizes, as users know them and as LaTeX classes name them.
PAPERS: dict[str, str] = {"Letter": "letterpaper", "A4": "a4paper"}
# Their widths in TeX points (\\paperwidth), and points in a millimetre (step 7a-2c).
PAPER_WIDTH_PT: dict[str, float] = {
    "Letter": 614.295,
    "A4": 597.50787,
    "6.75 × 10 in": 487.8225,  # ACM's journals' own page (acmart's acmsmall)
}
MM = 2.845276
# Line spacing, as a share of the class's own (setspace's \\setstretch).
LINE_STRETCHES: dict[float, str] = {1.0: "Single", 1.15: "1.15", 1.5: "1.5", 2.0: "Double"}


def line_stretches(template: Template) -> dict[float, str]:
    """The line spacings offered: the usual ones and the template's own (MDPI's 1.165)."""
    own = {template.line_stretch: f"{template.line_stretch:g}"}
    return dict(sorted({**own, **LINE_STRETCHES}.items()))


MARGIN_SIDES = ("top", "bottom", "left", "right")
# What the template dialog calls each value, in notes listing them.
VALUE_NAMES = {
    "paper": "paper size",
    "columns": "columns",
    "font": "font",
    "size_pt": "size",
    "body_align": "body alignment",
    "citation_style": "citation style",
    "references_heading": "references heading",
    "etal_after": "et al. rule",
    "colour_rule": "colour rule",
    "review_words": "literature review length",
    "related_work_heading": "related work heading",
    # Read from a file (steps 7h–7l).
    "page_limit": "page limit",
    "max_authors": "most authors",
    "abstract_words": "abstract's most words",
    "max_keywords": "most keywords",
    "margin_top": "top margin",
    "margin_bottom": "bottom margin",
    "margin_left": "left margin",
    "margin_right": "right margin",
    "line_stretch": "line spacing",
    "column_gap": "gap between columns",
    "section_numbers": "heading numbers",
    "table_name": "tables' name",
    "table_numbers": "tables' numbers",
    "table_separator": "after a table's number",
    "figure_separator": "after a figure's number",
    "label_abstract": "abstract's label",
    "label_keywords": "keywords' label",
    "keywords_name": "keywords' name",
    "align_h1": "headings' alignment",
    "align_h2": "subheadings' alignment",
    "align_h3": "third-level headings' alignment",
}
COLOUR_RULES: dict[str, str] = {
    "forbids": "Forbidden in the final version",
    "allows": "Allowed",
    "says-nothing": "Not stated",
}
# Body text alignments a template can be set to (headings follow the template).
BODY_ALIGNS: tuple[Align, ...] = ("justify", "left")


@dataclass(frozen=True)
class ColourPolicy:
    rule: ColourRule
    # Where the template states it; for "says-nothing", what was checked.
    source: str

    @property
    def summary(self) -> str:
        if self.rule == "forbids":
            return f"The template forbids coloured text in the final version ({self.source})."
        if self.rule == "allows":
            return f"The template allows coloured text ({self.source})."
        return (
            "The template says nothing about coloured text. "
            "Check the journal's or conference's guidelines."
        )


FieldKey = Literal["title", "authors", "abstract", "keywords"]
# How the template prints a field's name: not at all, run into the text in bold
# italic ("Abstract—…", IEEE), or as a heading above it.
FieldLabel = Literal["none", "run-in", "heading"]


@dataclass(frozen=True)
class PageRules:
    """What a template allows for page numbers, the first-page footer and the running
    header (PLAN.md §2.9, Phase 5 step 7b), its hints, and the preamble lines each
    gives. A template without numbers, a footer or a header gives the reason as its
    hint and no LaTeX."""

    # Page numbers: the positions offered (name → preamble lines), the first the
    # default position; none, no page numbers. `numbers_on`: on in a new paper.
    numbers: tuple[tuple[str, str], ...] = ()
    numbers_on: bool = False
    numbers_hint: str = ""
    # Lines that number the first page too, when it carries no footer.
    numbers_first: str = ""
    # Lines that take the numbers away, for a class that prints them itself (article).
    numbers_off: str = ""
    # The first-page footer: preamble lines with {text} for the paper's text, escaped.
    footer: str = ""
    footer_hint: str = ""
    footer_example: str = ""
    # The running header: preamble lines with {text}; "" with the reason as the hint.
    header: str = ""
    header_hint: str = ""


@dataclass(frozen=True)
class OpeningField:
    """One of the fields a paper opens with (PLAN.md §2.2.2), as the template names it."""

    key: FieldKey
    name: str  # as the template prints it, e.g. "Index Terms" for the keywords
    label: FieldLabel = "none"
    # Keywords: the most the template allows; None when it states no limit.
    max_items: int | None = None
    # The abstract: the most words it may have; None when the template states none
    # (IEEE leaves it to each conference; the paper can set its own: Document.abstract_words).
    max_words: int | None = None
    # Whether the venue requires it (step 7a-2d; the export check, Phase 10).
    required: bool = True
    # What ends a run-in label: IEEE's dash, ACM's colon (step 7c-2).
    separator: str = "—"
    # In a new paper from the start; False: only offered, with its + button (the
    # Document template's keywords, 2026-12-28).
    in_new: bool = True

    @property
    def label_text(self) -> str:
        """The label a new field starts with; the user may retype or delete it."""
        return label_for(self.name, self.label, self.separator)


# How a field's label is shown (step 7a-2d): run into the text, on its own line, none.
FIELD_LABELS: dict[str, str] = {"run-in": "Run-in", "heading": "Heading", "none": "None"}
# The fields, in the order the classes print them (fixed, decided with the user).
FIELD_ORDER_KEYS: tuple[str, ...] = ("title", "authors", "abstract", "keywords")
LABELLED_FIELDS: tuple[str, ...] = ("abstract", "keywords")


def label_for(name: str, style: str, separator: str = "—") -> str:
    """A field's label text in a style: "Abstract—", "Abstract" or none."""
    return f"{name}{separator}" if style == "run-in" else name if style == "heading" else ""


def label_name(label: str) -> str:
    """The name in a label as typed ("Summary:" → "Summary")."""
    return label.strip().rstrip("—–-:.").strip()


@dataclass(frozen=True)
class Template:
    key: str
    name: str
    short_name: str  # for the minimized preview strip
    document_class: str
    columns: int
    paper: str
    font: str  # the font the PDF uses, as users know it
    size_pt: int
    # The Word view's equivalent of the template font, as a CSS font stack.
    web_font: str
    # Who requires the settings. None for generic templates, whose font,
    # size, columns and paper the user may change (Phase 8).
    required_by: str | None
    citation_style: str  # the template's default; the user may change it (Phase 4)
    body_align: Align  # default alignment of body text; manual alignment overrides it
    heading_align: dict[int, Align]  # by heading level; headings always follow the template
    colour_policy: ColourPolicy
    preamble: str
    # The fields a new paper opens with, in the template's order (PLAN.md §2.2.2).
    opening_fields: tuple[OpeningField, ...] = ()
    # The fields the template has off: a paper can switch them on (the user, 2026-12-22).
    off_fields: tuple[OpeningField, ...] = ()
    # The author details the template can print, in the form's order, and those a new
    # author's form starts with (PLAN.md §2.2.2); the most authors, if it says.
    author_details: tuple[str, ...] = ("email", "affiliations")
    author_details_start: tuple[str, ...] = ("email", "affiliations")
    max_authors: int | None = None
    # Why the template prints no other author details, with its source, if known.
    author_details_reason: str = ""
    # The LaTeX environment the keywords are written in, and between them.
    keywords_environment: str = "keywords"
    keywords_separator: str = ", "
    # The BibTeX style the references are written with (PLAN.md §3; the citation style
    # chosen in the template bar maps to its own with step 6).
    bibliography_style: str = "plain"
    # Whether the PDF prints citations as the Word view draws them (CSL) even in the
    # template's own style: for a style no BibTeX style matches (APA 7, step 7b).
    csl_in_pdf: bool = False
    # The CSL style the Word view draws citations in (PLAN.md §3, step 1b): a file in
    # sciribe/defaults/csl; APA 7 when the template names none.
    csl_style: str = "apa"
    # The References section's heading (PLAN.md §3, step 2) and the macro that names it
    # in LaTeX (\refname in article-like classes, \bibname in book-like ones).
    references_heading: str = "References"
    # The heading Literature review gives a Related work section it adds after the
    # introduction (step 9a-1).
    related_work_heading: str = "Related Work"
    # About how many words Literature review writes for that section (step 9e-1): a
    # conference paper's related work is short, a journal's longer.
    review_words: int = 1200
    # How the class numbers a figure's caption, for the Word view to show it the same:
    # "Figure 1: …" in article, "Fig. 1. …" in IEEEtran (Phase 5 step 1).
    # The text's width and the gap between columns, in points (\textwidth, \columnsep):
    # charts are drawn at the column's width (Phase 5 step 6). IEEEtran: 516 and 12 pt,
    # on Letter and A4 alike, so its two columns are 252 pt (3.5 in).
    text_width_pt: float = 516.0
    column_sep_pt: float = 12.0
    # The class's margins in mm (top, bottom, left, right) by paper and font size, as
    # measured by compiling (step 7a-2c); a paper's own margins override them (None:
    # the class's), written with geometry, the text width following.
    # The paper's own class options, after those the values set (step 7a-2e): "draftcls".
    extra_options: str = ""
    margins_table: tuple[tuple[str, int, float, float, float, float], ...] = ()
    margin_top: float | None = None
    margin_bottom: float | None = None
    margin_left: float | None = None
    margin_right: float | None = None
    line_stretch: float = 1.0
    figure_name: str = "Figure"
    figure_separator: str = ": "
    # Where captions go (step 7a-2b-2): below figures, above tables, as most classes do.
    figure_position: str = "below"
    table_position: str = "above"
    # The class's own caption look in the caption package's terms (all, figures,
    # tables), loaded only when the paper changes a caption's separator or capitals:
    # the package then sets them all. IEEEtran needs `compatibility=false`.
    caption_options: str = ""
    caption_setup: tuple[str, str, str] = ("", "", "")
    # How a cross-reference names a section and numbers it (Phase 5 step 2a): "roman"
    # as IEEEtran (III, III-A, III-A1), "arabic" as article (3, 3.1, 3.1.1).
    section_name: str = "Section"
    section_numbers: str = "arabic"
    # How the class prints a table's caption (Phase 5 step 3), always above the table:
    # "Table 1: …" in article; IEEEtran "TABLE I", a new line, the caption in small caps.
    table_name: str = "Table"
    table_numbers: str = "arabic"
    table_separator: str = ": "  # "\n": the caption on a line of its own
    table_caption_caps: bool = False
    # The lines of the template's sample table (TABLE_LINES); booktabs when it shows
    # none (decided with the user 2026-12-20). `table_sample`: whether it shows one.
    table_lines: str = "booktabs"
    table_sample: bool = False
    # A table referred to in the text (step 3c): IEEE's "Table I" as article's "Table 1".
    table_ref_name: str = "Table"
    # An equation referred to in the text (step 4a-2): "" for its number alone, "(1)", as
    # IEEE writes it in a sentence and amsmath's \eqref prints it; "Eq." gives "Eq. (1)".
    equation_ref_name: str = ""
    # Statements' numbers (step 4b-1): "separate", each kind its own counter (Theorem 1,
    # Lemma 1, Theorem 2), or "shared", one counter for all (Theorem 1, Lemma 2).
    statement_numbering: str = "separate"
    refname_macro: str = "refname"
    # BibTeX entries compiled with the references, and the command that applies them
    # (IEEEtran: list six authors, then "et al.", as IEEE's style and the editor do).
    bibliography_control: str = ""
    bibliography_control_cite: str = ""
    # Page numbers, the first-page footer, the running header (step 7b).
    pages: PageRules = PageRules()
    # The class and its options (Phase 7 step 7a); the size, paper and columns are added
    # from the template's values, so the paper can change them.
    class_name: str = "article"
    class_options: tuple[str, ...] = ()
    # The sizes the class offers.
    sizes: tuple[int, ...] = (10, 11, 12)
    # References: more authors than this are cut to the first and "et al." (step 7a-2a);
    # None when the citation style decides. IEEEtran: 6, as its BSTcontrol says.
    etal_after: int | None = None
    # The values the journal or conference requires (`required_by`), which share one
    # note in the template dialog (the user, 2026-12-22); from the template definition.
    required: tuple[str, ...] = ()
    # The most pages, if the template says (step 7f shows pages beyond it).
    page_limit: int | None = None
    # General, Scientific or Magazine (§7.1).
    category: str = "Scientific"
    # A template the user saved (step 7b-2b): made from the built-in `class_key` with
    # values of its own; the paper carries a copy (Document.template_custom).
    custom: bool = False
    class_key: str = ""
    # The commands for heading levels 1–3 (step 7b-1): report's chapters first.
    heading_commands: tuple[str, str, str] = ("section", "subsection", "subsubsection")
    # How the authors are written (step 7c-1): "blocks", a block per author under the
    # title (IEEE Conference, the General templates); "journal", the names in a line
    # and each one's affiliation and email in a first-page footnote (IEEE journals);
    # "numbered", names with \inst numbers and \email, then \institute (Sciribe's
    # look-alikes, Springer Nature-style and MDPI-style, the same LaTeX for both).
    author_style: str = "blocks"
    # The commands an author's name and lines of affiliation are written with.
    author_macros: tuple[str, str] = ("IEEEauthorblockN", "IEEEauthorblockA")
    # The class sets its layout itself (acmart, step 7c-2): the paper's values are
    # applied after it (geometry for the paper, the title in one column), and
    # `after_stretch` follows a changed line spacing (acmart checks it).
    layout_after_class: bool = False
    after_stretch: str = ""
    # The fields \maketitle follows, whichever comes last (acmart needs the abstract
    # and keywords before it).
    maketitle_after: tuple[str, ...] = ("title", "authors")
    # The keywords as a command (acmart's \keywords{…}) instead of an environment.
    keywords_command: str = ""
    # What ends the opening and what starts it (elsarticle: \begin{frontmatter} …
    # \end{frontmatter} around the fields, step 7d-1).
    maketitle_command: str = "\\maketitle"
    opening_begin: str = ""
    # Packages Sciribe loads that the class has already, or clashes with (acmart's
    # newtxmath defines amssymb's symbols).
    skip_packages: tuple[str, ...] = ()
    # How a run-in label looks, as the template's \\sclabel prints it, for the Word view:
    # "bold italic", "bold", "italic" or "plain" (step 7d-1).
    label_font: str = "bold italic"
    # Where a label on a line of its own sits: "left", or "center" (Springer Nature).
    heading_label_align: str = "left"
    # Where the title and the authors sit: "center", or "left" (MDPI), in the Word view too.
    title_align: str = "center"
    # Grouped in *Change template* (step 7c-2): Scientific ▸ ACM ▸ Conference (sigconf).
    family: str = ""
    variant: str = ""
    # Said once at the top of the template dialog: what the template is (step 7d-2).
    note: str = ""
    # Made from a file (steps 7h–7l): the font its class sets itself (no fontspec line
    # unless the paper chooses another), the compiler it needs, its own .bst, the file,
    # and the values guessed (marked ✦ in the dialog until confirmed).
    class_font: str = ""
    compiler: str = "tectonic"
    own_bst: str = ""
    source_file: str = ""
    guessed: tuple[str, ...] = ()
    # A class that turns to two columns at its title (Elsevier's cas-dc): no column
    # option on the class line, and one column by printing the title in the text.
    class_columns: int = 0

    @property
    def colour_rule(self) -> ColourRule:
        return self.colour_policy.rule

    @property
    def all_fields(self) -> tuple[OpeningField, ...]:
        """Its fields on and off, in the order the classes print them."""
        fields = {f.key: f for f in (*self.opening_fields, *self.off_fields)}
        return tuple(fields[k] for k in FIELD_ORDER_KEYS if k in fields)

    @property
    def class_margins(self) -> tuple[float, float, float, float] | None:
        """The class's margins in mm at this paper and size; None when not measured."""
        for paper, size, *margins in self.margins_table:
            if (paper, size) == (self.paper, self.size_pt):
                return tuple(margins)  # type: ignore[return-value]
        return None

    @property
    def margins(self) -> tuple[float | None, ...]:
        """The margins in mm (top, bottom, left, right): the paper's or the class's."""
        own = [getattr(self, f"margin_{side}") for side in MARGIN_SIDES]
        known = self.class_margins or (None, None, None, None)
        return tuple(o if o is not None else k for o, k in zip(own, known, strict=True))

    @property
    def column_width_pt(self) -> float:
        return (self.text_width_pt - (self.columns - 1) * self.column_sep_pt) / self.columns

    @property
    def full_preamble(self) -> str:
        """The class line from the template's values, the font, then its own preamble."""
        extra = [o for o in self.extra_options.split(",") if o]
        if self.layout_after_class:
            # Checked by compiling 2026-12-22: acmart takes the size and twocolumn as
            # options; the paper is changed with geometry (which it loads), and one
            # column by printing the title box where it calls \twocolumn.
            columns = ["twocolumn"] if self.columns == 2 else []
            options = [*self.class_options, f"{self.size_pt}pt", *columns, *extra]
            lines = [f"\\documentclass[{','.join(options)}]{{{self.class_name}}}"]
            if self.paper in PAPERS:
                lines.append(f"\\geometry{{{PAPERS[self.paper]}}}")
            if self.columns == 1:
                lines.append("\\renewcommand{\\twocolumn}[1][]{#1\\par}")
            else:
                # The one-column formats print the title box in the text: across both
                # columns instead (manuscript, acmsmall, acmlarge, in that order).
                patch = (
                    "\\patchcmd{\\@printtopmatter}{\\box\\mktitle@bx\\par}"
                    "{\\twocolumn[\\box\\mktitle@bx]}{}{}"
                )
                lines += ["\\usepackage{etoolbox}", "\\makeatletter", *[patch] * 3, "\\makeatother"]
        else:
            columns = (
                [] if self.class_columns else ["onecolumn" if self.columns == 1 else "twocolumn"]
            )
            options = [
                *self.class_options,
                f"{self.size_pt}pt",
                PAPERS.get(self.paper, "letterpaper"),
                *columns,
                *extra,
            ]
            lines = [f"\\documentclass[{','.join(options)}]{{{self.class_name}}}"]
            if self.class_columns == 2 and self.columns == 1:
                lines.append("\\renewcommand{\\twocolumn}[1][]{#1\\par}")
        if self.font in FONTS and self.font != self.class_font:
            lines += [
                "\\usepackage{fontspec}",
                f"\\setmainfont{{{FONTS[self.font][0]}}}[Extension=.otf, UprightFont=*-regular, "
                "BoldFont=*-bold,\n  ItalicFont=*-italic, BoldItalicFont=*-bolditalic]",
            ]
        lines.append(self.preamble.rstrip("\n"))
        if self.body_align == "left":
            # ragged2e is loaded with Sciribe's own lines, before the document starts.
            lines.append("\\AtBeginDocument{\\RaggedRight}")
        return "\n".join(lines) + "\n"

    @property
    def choice_name(self) -> str:
        """As a list of templates names it: a General one with its paper (step 7b-1)."""
        return f"{self.name} ({self.paper})" if self.category == "General" else self.name

    @property
    def columns_text(self) -> str:
        return "1 column" if self.columns == 1 else f"{self.columns} columns"

    @property
    def font_text(self) -> str:
        return f"{self.font} · {self.size_pt} pt"

    @property
    def label(self) -> str:
        """Key facts, for the template label: name · font size · columns · paper."""
        return f"{self.name} · {self.font} {self.size_pt} pt · {self.columns_text} · {self.paper}"


IEEE_CONFERENCE = Template(
    key="ieee-conference",
    label_font="italic",
    family="IEEE",
    variant="Conference",
    review_words=600,
    figure_name="Fig.",
    figure_separator=". ",
    section_numbers="roman",
    table_name="TABLE",
    table_numbers="roman",
    table_separator="\n",
    table_caption_caps=True,
    table_lines="grid",
    # Checked by compiling 2026-12-22: with these the caption package prints IEEEtran's
    # captions as the class does (Fig. 1. under figures, TABLE I on its own line).
    # Measured with Tectonic 2026-12-22 (\\oddsidemargin, \\topmargin…, in mm): the
    # sides depend on the paper, the top and bottom a little on the size.
    margins_table=tuple(
        (paper, size, round(top / MM, 1), round((height - top - text) / MM, 1), side, side)
        for paper, height, side in (("Letter", 794.97, 17.3), ("A4", 845.04684, 14.4))
        for size, top, text in (
            (9, 46.54462, 673.90405),
            (10, 47.22125, 672.0),
            (11, 47.90971, 669.22989),
            (12, 48.5873, 668.15991),
        )
    ),
    caption_options="compatibility=false",
    caption_setup=(
        "font=footnotesize",
        "justification=justified,singlelinecheck=false",
        "justification=centering",
    ),
    table_sample=True,
    name="IEEE Conference",
    short_name="IEEE",
    document_class="IEEEtran (conference)",
    columns=2,
    paper="Letter",
    font="Times",
    size_pt=10,
    web_font=(
        '"Times New Roman", Times, "TeX Gyre Termes", "Nimbus Roman", "Liberation Serif", serif'
    ),
    required_by="IEEE",
    etal_after=6,
    required=("paper", "columns", "font", "size_pt", "citation_style"),
    citation_style="IEEE",
    bibliography_style="IEEEtran",
    csl_style="ieee",
    bibliography_control=(
        "@IEEEtranBSTCTL{IEEEexample:BSTcontrol,\n"
        '  CTLuse_forced_etal = "yes",\n'
        '  CTLmax_names_forced_etal = "6",\n'
        '  CTLnames_show_etal = "1"\n}\n'
    ),
    bibliography_control_cite="\\bstctlcite{IEEEexample:BSTcontrol}",
    body_align="justify",
    heading_align={1: "center", 2: "left", 3: "left"},
    # Checked 2026-12-13: IEEEtran.cls makes no statement on coloured text.
    # IEEEtran_HOWTO and the IEEE author guidelines are checked when the
    # templates are finished (Phase 8).
    colour_policy=ColourPolicy("says-nothing", "IEEEtran.cls"),
    class_name="IEEEtran",
    class_options=("conference",),
    sizes=(9, 10, 11, 12),
    preamble="""% The labels of the abstract and the keywords are text the user can change,
% written by Sciribe in IEEEtran's label style; the class's own are switched off.
\\usepackage{etoolbox}
\\patchcmd{\\abstract}{\\textit{\\abstractname}---}{}{}{}
\\patchcmd{\\IEEEkeywords}{\\textit{\\IEEEkeywordsname}---}{}{}{}
\\newcommand{\\sclabel}[1]{\\textit{#1}}
""",
    # IEEEtran prints "Abstract—" and "Index Terms—" run into the text; here the
    # labels start the fields as editable text (PLAN.md §2.2.2).
    opening_fields=(
        OpeningField("title", "Title"),
        OpeningField("authors", "Authors and affiliations"),
        # IEEEtran states no abstract length: each conference sets its own.
        OpeningField("abstract", "Abstract", "run-in"),
        # IEEEtran states no limit on the number of index terms.
        OpeningField("keywords", "Index Terms", "run-in", required=False),
    ),
    keywords_environment="IEEEkeywords",
    # IEEEtran's conference author blocks print a name and lines of affiliation,
    # email or ORCID; \thanks is locked out in conference mode (checked 2026-12-13),
    # so it has no place for funding, corresponding-author or equal-contribution notes.
    author_details=("email", "orcid", "affiliations"),
    author_details_reason="IEEEtran ignores \\thanks in conference mode",
    # Checked by compiling 2026-12-21: IEEEtran's conference mode prints no page
    # numbers; \pagestyle{plain} numbers the pages after the first, \thispagestyle
    # the first, which then loses \IEEEpubid's line; \IEEEpubid is locked out in
    # conference mode unless \IEEEoverridecommandlockouts comes first.
    pages=PageRules(
        numbers=(
            (
                "bottom centre",
                "\\AtBeginDocument{\\pagestyle{plain}}",
            ),
        ),
        numbers_on=False,
        numbers_hint=(
            "IEEE's final papers have none; on, they are at the bottom centre, as for a "
            "submission or a review."
        ),
        numbers_first="\\apptocmd{\\maketitle}{\\thispagestyle{plain}}{}{}",
        footer=(
            "\\IEEEoverridecommandlockouts\n"
            "\\IEEEpubid{\\makebox[\\columnwidth]{{text}\\hfill}"
            "\\hspace{\\columnsep}\\makebox[\\columnwidth]{\\hfill}}"
        ),
        footer_hint=(
            "The copyright line IEEE gives with the acceptance, at the foot of the first "
            "column of page 1. With it, page 1 has no page number."
        ),
        footer_example="979-8-3503-XXXX-X/25/$31.00 ©2025 IEEE",
        header_hint="Not used by IEEE Conference: its papers carry no running header.",
    ),
)

# The General templates (step 7b-1): LaTeX's own classes, their margins set with
# geometry so they are the same on Letter and A4 and the text width follows.
_GENERAL_PREAMBLE = """% The labels of the abstract and the keywords are text the user can change,
% written by Sciribe; the class prints no heading of its own for them.
\\usepackage{etoolbox}
\\usepackage[top={top}mm,bottom={bottom}mm,left={side}mm,right={side}mm]{geometry}
% As the Word view shows them: run-in in bold italics, a heading in bold on its own line.
\\newcommand{\\sclabel}[1]{\\textbf{\\textit{#1}}}
\\newcommand{\\sclabelheading}[1]{%
  \\par\\noindent{\\normalfont\\bfseries #1}\\par\\noindent\\ignorespaces}
\\renewenvironment{abstract}{\\par\\small\\quotation\\noindent\\ignorespaces}{\\endquotation}
\\newenvironment{keywords}{\\par\\small\\quotation\\noindent\\ignorespaces}{\\endquotation}
% Captions spaced from a table below them as from a figure above (caption package).
\\usepackage{caption}
% An author's name, then a line for each detail.
\\newcommand{\\scauthorname}[1]{#1}
\\newcommand{\\scauthorplace}[1]{\\\\#1}
"""
# article and report number the pages at the bottom centre themselves; off, none.
_GENERAL_PAGES = PageRules(
    numbers=(("bottom centre", ""),),
    numbers_on=True,
    numbers_hint="At the bottom centre of every page.",
    numbers_off="\\makeatletter\\let\\ps@plain\\ps@empty\\makeatother\\pagestyle{empty}",
    footer_hint="Not offered by the General templates.",
    header_hint="Not offered by the General templates.",
)
# Every template has the four fields (the user, 2026-12-22); the paper switches off those
# it doesn't want in the template dialog's Opening fields.
_ARTICLE_FIELDS = (
    OpeningField("title", "Title"),
    OpeningField("authors", "Authors and affiliations"),
    OpeningField("abstract", "Abstract", "heading"),
    OpeningField("keywords", "Keywords", "run-in"),
)


def _general(
    key: str,
    name: str,
    short_name: str,
    *,
    paper: str,
    columns: int = 1,
    size_pt: int = 10,
    side_mm: float = 25.4,
    top_mm: float = 25.4,
    extra_preamble: str = "",
    on: tuple[str, ...] = FIELD_ORDER_KEYS,
    offered: tuple[str, ...] = (),
    required: tuple[str, ...] = ("title", "authors"),
    **more: Any,
) -> Template:
    """A General template on a paper; its margins the same at every size."""
    class_name = more.pop("class_name", "article")
    sizes = (10, 11, 12)
    preamble = (
        _GENERAL_PREAMBLE.replace("{top}", f"{top_mm:g}")
        .replace("{bottom}", f"{top_mm:g}")
        .replace("{side}", f"{side_mm:g}")
    ) + extra_preamble
    return Template(
        key=f"{key}-{paper.lower()}",
        name=name,
        short_name=short_name,
        document_class=class_name,
        columns=columns,
        paper=paper,
        font="Latin Modern",
        size_pt=size_pt,
        web_font=FONTS["Latin Modern"][1],
        required_by=None,
        # APA 7 (the user, 2026-12-22): printed in the PDF as the Word view draws it, as
        # no BibTeX style is APA; apalike only for a LaTeX source compiled elsewhere.
        citation_style="APA 7",
        bibliography_style="apalike",
        csl_style="apa",
        csl_in_pdf=True,
        body_align="justify",
        heading_align={1: "left", 2: "left", 3: "left"},
        colour_policy=ColourPolicy("allows", "a General template"),
        preamble=preamble,
        # The fields on in a new paper, and those it needs (+ amber while missing).
        # Offered fields: on, but added with their + button (not in a new paper).
        opening_fields=tuple(
            replace(f, required=f.key in required, in_new=f.key in on)
            for f in _ARTICLE_FIELDS
            if f.key in on or f.key in offered
        ),
        off_fields=tuple(
            replace(f, required=f.key in required)
            for f in _ARTICLE_FIELDS
            if f.key not in on and f.key not in offered
        ),
        author_details=("email", "orcid", "affiliations"),
        author_macros=("scauthorname", "scauthorplace"),
        class_name=class_name,
        sizes=sizes,
        margins_table=tuple(
            (on, size, top_mm, top_mm, side_mm, side_mm) for on in PAPERS for size in sizes
        ),
        text_width_pt=round(PAPER_WIDTH_PT[paper] - 2 * side_mm * MM, 2),
        column_sep_pt=10.0,
        pages=_GENERAL_PAGES,
        category="General",
        **more,
    )


# article prints today's date under the authors; only the Preprint keeps it.
_NO_DATE = "\\date{}\n"
GENERAL_TEMPLATES: tuple[Template, ...] = tuple(
    t
    for paper in PAPERS
    for t in (
        _general(
            "document",
            "Document",
            "Document",
            paper=paper,
            on=("title",),
            offered=("keywords",),  # a literature review needs them (2026-12-28)
            required=("title",),
            size_pt=11,
            extra_preamble=_NO_DATE,
        ),
        _general(
            "article-one-column",
            "Article, one column",
            "Article",
            paper=paper,
            extra_preamble=_NO_DATE,
        ),
        _general(
            "article-two-columns",
            "Article, two columns",
            "Article",
            paper=paper,
            columns=2,
            side_mm=19.1,
            top_mm=19.1,
            extra_preamble=_NO_DATE,
        ),
        _general(
            "preprint",
            "Preprint",
            "Preprint",
            paper=paper,
            size_pt=11,
            required=("title", "authors", "abstract"),
        ),
        _general(
            "report",
            "Report",
            "Report",
            paper=paper,
            on=("title", "authors"),
            size_pt=11,
            class_name="report",
            class_options=("notitlepage",),
            heading_commands=("chapter", "section", "subsection"),
            references_heading="Bibliography",
            refname_macro="bibname",
            # Figures, tables and equations numbered through the report (1, 2, 3), as
            # the Word view numbers them, not by chapter (1.1).
            extra_preamble=_NO_DATE + "\\counterwithout{figure}{chapter}\n"
            "\\counterwithout{table}{chapter}\n"
            "\\counterwithout{equation}{chapter}\n",
        ),
    )
)

# The template new papers start with unless the user ticks *Use for new papers* in
# another (the user, 2026-12-22); as sciribe/defaults/app.yaml says.
DEFAULT_NEW_TEMPLATE = "document-a4"

# The built-in templates still to come (§7.1; steps 7c–7e), greyed in *Change template*.
COMING_SCIENTIFIC: tuple[str, ...] = ()
COMING_MAGAZINE: tuple[str, ...] = ()

# IEEE Journal (step 7c-1): IEEEtran in journal mode. Measured with Tectonic 2026-12-22:
# the text 516 pt wide and about 696 pt high at every size, the sides as the conference's.
IEEE_JOURNAL = replace(
    IEEE_CONFERENCE,
    key="ieee-journal",
    name="IEEE Journal",
    variant="Journal",
    short_name="IEEE J.",
    document_class="IEEEtran (journal)",
    class_options=("journal",),
    review_words=1200,
    required=("paper", "columns", "font", "size_pt", "citation_style"),
    margins_table=tuple(
        (paper, size, round(top / MM, 1), round((height - top - text) / MM, 1), side, side)
        for paper, height, side in (("Letter", 794.97, 17.3), ("A4", 845.04684, 14.3))
        for size, top, text in (
            (9, 53.04576, 695.99927),
            (10, 52.77, 696.0),
            (11, 52.07387, 695.99908),
            (12, 52.21605, 695.99991),
        )
    ),
    opening_fields=(
        OpeningField("title", "Title"),
        OpeningField("authors", "Authors and affiliations"),
        OpeningField("abstract", "Abstract", "run-in"),
        # IEEE journals ask for Index Terms.
        OpeningField("keywords", "Index Terms", "run-in"),
    ),
    author_style="journal",
    # The journal prints a membership after the name (Ada Lovelace, Member, IEEE).
    author_details=("email", "orcid", "membership", "affiliations"),
    author_details_reason="",
    pages=PageRules(
        numbers=(("top, with the running header", ""),),
        numbers_on=True,
        numbers_hint="IEEE journals number the pages at the top, with the running header.",
        numbers_off="\\AtBeginDocument{\\pagestyle{empty}}"
        "\\apptocmd{\\maketitle}{\\thispagestyle{empty}}{}{}",
        footer=(
            "\\IEEEpubid{\\makebox[\\columnwidth]{{text}\\hfill}"
            "\\hspace{\\columnsep}\\makebox[\\columnwidth]{\\hfill}}"
        ),
        footer_hint="The copyright line IEEE gives with the acceptance, at the foot of page 1.",
        footer_example="0018-9286/27$31.00 © 2027 IEEE",
        header="\\AtBeginDocument{\\markboth{{text}}{{text}}}",
        header_hint=(
            "The journal's name and issue, at the top of every page, as IEEE gives it with "
            "the acceptance."
        ),
    ),
)

# ACM (step 7c-2): acmart, which sets the paper, columns, font, size and margins
# itself; the paper's own values are applied after it (layout_after_class). A draft:
# nonacm leaves out the rights block, the ACM reference and the conference's lines
# (checked by compiling 2026-12-22); CCS concepts come later.
_ACM_PREAMBLE = """% The labels of the abstract and the keywords are text the user can change,
% written by Sciribe; the class's own are switched off.
\\usepackage{etoolbox}
\\makeatletter
\\patchcmd{\\@mkabstract}{\\section*{\\abstractname}}{}{}{}
\\patchcmd{\\maketitle}{\\@specialsection{\\keywordsname}}{{keywords}}{}{}
\\makeatother
\\newcommand{\\sclabel}[1]{#1}
\\newcommand{\\sclabelheading}[1]{\\section*{#1}}
% The keywords go in the PDF's metadata too: without their label.
\\pdfstringdefDisableCommands{\\def\\sclabel#1{}\\def\\sclabelheading#1{}}
"""


def _acm(
    key: str,
    name: str,
    *,
    option: str,
    columns: int,
    paper: str,
    size_pt: int,
    text_width_pt: float,
    column_sep_pt: float,
    abstract_label: str,
    keywords: OpeningField,
    captions: dict[str, str],
    keywords_start: str,
    pages: PageRules,
    margins_mm: tuple[float, float, float, float],
) -> Template:
    return Template(
        key=key,
        name=name,
        family="ACM",
        label_font="plain",
        variant=f"{name.split()[-1]} ({option})",
        short_name="ACM",
        document_class=f"acmart ({option})",
        columns=columns,
        paper=paper,
        font="Libertine",
        size_pt=size_pt,
        web_font=(
            '"Linux Libertine O", "Linux Libertine", "Libertinus Serif", Libertine, Georgia, serif'
        ),
        required_by="ACM",
        citation_style="ACM",
        bibliography_style="ACM-Reference-Format",
        csl_style="association-for-computing-machinery",
        body_align="justify",
        heading_align={1: "left", 2: "left", 3: "left"},
        # Checked 2026-12-22: acmart.cls makes no statement on coloured text.
        colour_policy=ColourPolicy("says-nothing", "acmart.cls"),
        preamble=_ACM_PREAMBLE.replace("{keywords}", keywords_start),
        opening_fields=(
            OpeningField("title", "Title"),
            OpeningField("authors", "Authors and affiliations"),
            OpeningField("abstract", "Abstract", abstract_label),  # type: ignore[arg-type]
            keywords,
        ),
        keywords_command="keywords",
        keywords_separator=", ",
        maketitle_after=FIELD_ORDER_KEYS,
        author_style="acm",
        author_details=("email", "orcid", "affiliations"),
        layout_after_class=True,
        after_stretch="\\makeatletter\\let\\ACM@origbaselinestretch\\baselinestretch\\makeatother",
        skip_packages=("amssymb",),
        class_name="acmart",
        class_options=(option, "nonacm"),
        sizes=(9, 10, 11, 12),
        # The class's margins, kept on another paper or at another size (geometry).
        margins_table=tuple(
            (on, size, *margins_mm)
            for on in dict.fromkeys((paper, *PAPERS))
            for size in (9, 10, 11, 12)
        ),
        text_width_pt=text_width_pt,
        column_sep_pt=column_sep_pt,
        required=("paper", "columns", "font", "size_pt", "citation_style"),
        pages=pages,
        **captions,
    )


# Measured with Tectonic 2026-12-22: sigconf on Letter, 9 pt, two columns 24 pt apart;
# acmsmall on ACM's own page (6.75 × 10 in), 10 pt, one column.
ACM_CONFERENCE = _acm(
    "acm-conference",
    "ACM Conference",
    option="sigconf",
    columns=2,
    paper="Letter",
    size_pt=9,
    text_width_pt=506.295,
    column_sep_pt=24.0,
    abstract_label="heading",
    keywords=OpeningField("keywords", "Keywords", "heading"),
    keywords_start="",
    # Checked by compiling: Figure 1: and Table 1:, as acmart prints them in sigconf.
    captions={"figure_name": "Figure", "figure_separator": ": ", "table_separator": ": "},
    margins_mm=(29.5, 29.9, 19.0, 19.0),
    # Checked by compiling 2026-12-22: none with nonacm; printfolios at the bottom centre.
    pages=PageRules(
        numbers=(("bottom centre", "\\settopmatter{printfolios=true}"),),
        numbers_on=False,
        numbers_hint="ACM's conference papers have none until ACM adds them; on, at the "
        "bottom centre, as for a submission.",
        footer_hint="Not used by a draft: ACM adds the rights block with the acceptance.",
        header_hint="Not used by ACM Conference: its drafts carry no running header.",
    ),
)
ACM_JOURNAL = _acm(
    "acm-journal",
    "ACM Journal",
    option="acmsmall",
    columns=1,
    paper="6.75 × 10 in",
    size_pt=10,
    text_width_pt=395.8225,
    column_sep_pt=10.0,
    abstract_label="none",
    keywords=OpeningField("keywords", "Additional Key Words and Phrases", "run-in", separator=": "),
    keywords_start="\\par\\medskip\\small",
    # Checked by compiling: Fig. 1. and Table 1., as acmart prints them in acmsmall.
    captions={"figure_name": "Fig.", "figure_separator": ". ", "table_separator": ". "},
    margins_mm=(29.9, 22.4, 16.2, 16.2),
    # Checked by compiling 2026-12-22: at the top with the authors' names, after page 1.
    pages=PageRules(
        numbers=(("top, with the running header", ""),),
        numbers_on=True,
        numbers_hint="At the top of every page after the first, with the authors' names.",
        numbers_off="\\settopmatter{printfolios=false}",
        footer_hint="Not used by a draft: ACM adds the rights block with the acceptance.",
        header_hint="Set by acmart from the authors' names.",
    ),
)

# Springer LNCS and Elsevier (step 7d-1): classes Tectonic has, which take the paper,
# columns and size as class options. Margins measured with Tectonic 2026-12-22 (mm,
# top, bottom, left, right by paper and size).
_LNCS_MARGINS = {
    ("Letter", 10): (40.9, 45.5, 47.5, 46.4),
    ("Letter", 11): (42.6, 43.8, 47.5, 46.4),
    ("Letter", 12): (41.2, 45.2, 47.5, 46.4),
    ("A4", 10): (41.2, 62.8, 47.5, 40.5),
    ("A4", 11): (41.6, 62.4, 47.5, 40.5),
    ("A4", 12): (42.3, 61.7, 47.5, 40.5),
}
_ELSEVIER_MARGINS = {
    ("Letter", 10): (44.0, 42.1, 47.2, 47.5),
    ("Letter", 11): (45.8, 43.3, 44.4, 45.0),
    ("Letter", 12): (44.4, 42.2, 39.1, 39.7),
    ("A4", 10): (44.4, 42.4, 44.0, 44.7),
    ("A4", 11): (44.7, 42.9, 41.6, 41.9),
    ("A4", 12): (45.4, 43.5, 36.3, 36.6),
}

SPRINGER_LNCS = Template(
    key="springer-lncs",
    name="Springer LNCS",
    family="Springer",
    variant="LNCS (llncs)",
    label_font="bold",
    short_name="LNCS",
    document_class="llncs",
    columns=1,
    paper="A4",
    font="Latin Modern",
    size_pt=10,
    web_font=FONTS["Latin Modern"][1],
    required_by="Springer",
    citation_style="Springer LNCS",
    bibliography_style="splncs04",
    csl_style="springer-lecture-notes-in-computer-science",
    body_align="justify",
    heading_align={1: "left", 2: "left", 3: "left"},
    # Checked 2026-12-22: llncs.cls makes no statement on coloured text.
    colour_policy=ColourPolicy("says-nothing", "llncs.cls"),
    preamble="""% The labels of the abstract and the keywords are text the user can change,
% written by Sciribe; the class's own are switched off.
\\usepackage{etoolbox}
\\patchcmd{\\abstract}{\\bfseries\\abstractname}{}{}{}
\\newcommand{\\sclabel}[1]{\\textbf{#1}}
% llncs has its own theorems and proof (amsthm is left out): their styles as it sets them.
\\providecommand{\\theoremstyle}[1]{}
% The keywords after the abstract, set as llncs sets them inside it.
\\newcommand{\\keywords}[1]{\\begin{abstract}\\def\\and{\\unskip{} \\textperiodcentered{} }%
\\ignorespaces#1\\end{abstract}}
""",
    # Springer's sample: the abstract in 150–250 words; keywords as many as wanted.
    opening_fields=(
        OpeningField("title", "Title"),
        OpeningField("authors", "Authors and affiliations"),
        OpeningField("abstract", "Abstract", "run-in", max_words=250, separator=". "),
        OpeningField("keywords", "Keywords", "run-in", separator=": "),
    ),
    keywords_command="keywords",
    keywords_separator=" \\and ",
    author_style="lncs",
    # llncs prints the name with its ORCID and institute numbers, and each institute
    # with its authors' emails; \thanks for a funding note comes later.
    author_details=("email", "orcid", "affiliations"),
    figure_name="Fig.",
    figure_separator=". ",
    table_separator=". ",
    skip_packages=("amsthm",),
    class_name="llncs",
    class_options=("runningheads",),
    sizes=(10, 11, 12),
    margins_table=tuple((p, z, *m) for (p, z), m in _LNCS_MARGINS.items()),
    text_width_pt=347.12,
    required=("paper", "columns", "font", "size_pt", "citation_style"),
    pages=PageRules(
        numbers=(("top, with the running header", ""),),
        numbers_on=True,
        numbers_hint="At the top of every page after the first, with the running header.",
        numbers_off="\\pagestyle{empty}",
        footer_hint="Not used by Springer LNCS: Springer adds its lines to the volume.",
        header_hint="Set by llncs from the title and authors.",
    ),
)

ELSEVIER = Template(
    key="elsevier",
    name="Elsevier",
    label_font="italic",
    short_name="Elsevier",
    document_class="elsarticle (preprint)",
    columns=1,
    paper="Letter",
    font="Latin Modern",
    size_pt=12,
    web_font=FONTS["Latin Modern"][1],
    required_by="Elsevier",
    citation_style="Elsevier numbered",
    bibliography_style="elsarticle-num",
    csl_style="elsevier-with-titles",
    body_align="justify",
    heading_align={1: "left", 2: "left", 3: "left"},
    # Checked 2026-12-22: elsarticle.cls makes no statement on coloured text.
    colour_policy=ColourPolicy("says-nothing", "elsarticle.cls"),
    preamble="""% The labels of the abstract and the keywords are text the user can change,
% written by Sciribe; the class's own are switched off.
\\usepackage{etoolbox}
\\makeatletter
\\patchcmd{\\abstract}{\\textbf{\\@elsarticleabstitle} \\par\\medskip}{}{}{}
% No figure above the title on page 1, as article's \\maketitle has it.
\\apptocmd{\\endfrontmatter}{\\global\\@topnum\\z@}{}{}
\\makeatother
\\keywordtitle{}
\\keywordtitlesep{}
% Captions spaced from a table below them as from a figure above (caption package).
\\usepackage{caption}
\\newcommand{\\sclabel}[1]{\\textit{#1}}
\\newcommand{\\sclabelheading}[1]{\\textbf{#1}\\par\\medskip\\noindent\\ignorespaces}
""",
    opening_fields=(
        OpeningField("title", "Title"),
        OpeningField("authors", "Authors and affiliations"),
        OpeningField("abstract", "Abstract", "heading"),
        OpeningField("keywords", "Keywords", "run-in", separator=": "),
    ),
    keywords_environment="keyword",
    keywords_separator=" \\sep ",
    maketitle_after=FIELD_ORDER_KEYS,
    maketitle_command="\\end{frontmatter}",
    opening_begin="\\begin{frontmatter}",
    author_style="elsevier",
    author_details=("email", "orcid", "affiliations"),
    class_name="elsarticle",
    class_options=("preprint",),
    sizes=(10, 11, 12),
    margins_table=tuple((p, z, *m) for (p, z), m in _ELSEVIER_MARGINS.items()),
    text_width_pt=390.0,
    required=("citation_style",),
    pages=PageRules(
        numbers=(("bottom centre", ""),),
        numbers_on=True,
        numbers_hint="At the bottom centre of every page.",
        numbers_off="\\pagestyle{empty}",
        footer_hint="Set by elsarticle: Preprint submitted to Elsevier, and the date.",
        header_hint="Not used by Elsevier's preprints.",
    ),
)

# Springer Nature-style (step 7d-2): Sciribe's own on article, as sn-jnl.cls's licence
# is uncertain (the user, 2026-12-22). Measured from Springer's December 2024 template
# (sn-jnl, one column): the text 31 pc (372 pt) wide and 194.25 mm high, 26 mm from the
# top; the sides here equal, (210 - 130.8) / 2 mm.
_SN_TOP, _SN_BOTTOM, _SN_SIDE = 26.0, 76.75, 39.6
SPRINGER_NATURE = Template(
    key="springer-nature-style",
    name="Springer Nature-style journal",
    family="Springer",
    variant="Nature-style journal",
    note=(
        "Sciribe's look-alike of Springer Nature's journal layout. To submit with "
        "Springer Nature's own class, use From a template."
    ),
    label_font="bold",
    heading_label_align="center",
    short_name="SN-style",
    document_class="article",
    columns=1,
    paper="A4",
    font="Latin Modern",
    size_pt=10,
    web_font=FONTS["Latin Modern"][1],
    required_by=None,
    citation_style="Springer numbered",
    # The PDF's references drawn from the CSL style, as no BibTeX style in Tectonic is
    # Springer's; plain for the LaTeX source compiled elsewhere.
    bibliography_style="plain",
    csl_style="springer-basic-brackets",
    csl_in_pdf=True,
    body_align="justify",
    heading_align={1: "left", 2: "left", 3: "left"},
    # Springer's template: coloured font is not kept in the typeset article.
    colour_policy=ColourPolicy("forbids", "Springer Nature's template"),
    preamble=f"""% Springer Nature's journal look, set by Sciribe on article (step 7d-2).
\\usepackage{{etoolbox}}
\\usepackage[top={_SN_TOP:g}mm,bottom={_SN_BOTTOM:g}mm,left={_SN_SIDE:g}mm,right={_SN_SIDE:g}mm]{{geometry}}
\\makeatletter
% Headings bold, 14, 12 and 11 pt, ragged right.
\\renewcommand\\section{{\\@startsection{{section}}{{1}}{{\\z@}}%
  {{-12pt \\@plus -4pt \\@minus -2pt}}{{9pt}}%
  {{\\normalfont\\fontsize{{14}}{{16}}\\selectfont\\bfseries\\raggedright}}}}
\\renewcommand\\subsection{{\\@startsection{{subsection}}{{2}}{{\\z@}}%
  {{-12pt \\@plus -4pt \\@minus -2pt}}{{6pt}}%
  {{\\normalfont\\fontsize{{12}}{{14}}\\selectfont\\bfseries\\raggedright}}}}
\\renewcommand\\subsubsection{{\\@startsection{{subsubsection}}{{3}}{{\\z@}}%
  {{-12pt \\@plus -4pt \\@minus -2pt}}{{6pt}}%
  {{\\normalfont\\fontsize{{11}}{{13}}\\selectfont\\bfseries\\raggedright}}}}
% The authors: names with their affiliations' numbers (\\inst) and emails (\\email),
% printed in a line; the affiliations (\\institute) one per line; then the emails.
\\newcommand{{\\inst}}[1]{{\\textsuperscript{{#1}}}}
\\newcommand{{\\institute}}[1]{{\\gdef\\sc@places{{#1}}}}
\\let\\sc@places\\@empty
\\newcommand{{\\email}}[1]{{}}
\\newcounter{{scnames}}\\newcounter{{scname}}
\\def\\sc@addemail#1{{%
  \\ifx\\sc@emails\\@empty\\gdef\\sc@emails{{#1}}\\else\\g@addto@macro\\sc@emails{{; #1}}\\fi}}
\\def\\@maketitle{{%
  \\newpage\\null\\vskip 2em
  \\begin{{center}}
  {{\\fontsize{{17}}{{20}}\\selectfont\\@title\\par}}\\vskip 1.5em
  \\setcounter{{scnames}}{{1}}\\gdef\\sc@emails{{}}%
  \\setbox\\z@\\hbox{{\\def\\and{{\\stepcounter{{scnames}}}}\\let\\email\\sc@addemail\\@author}}%
  {{\\large\\setcounter{{scname}}{{1}}\\def\\and{{\\unskip\\stepcounter{{scname}}%
    \\ifnum\\value{{scname}}=\\value{{scnames}}\\space and \\else, \\fi\\ignorespaces}}%
    \\@author\\par}}
  \\ifx\\sc@places\\@empty\\else\\vskip 1em
    {{\\setcounter{{scname}}{{1}}\\def\\and{{\\par\\stepcounter{{scname}}\\textsuperscript{{\\arabic{{scname}}}}\\ignorespaces}}%
    \\textsuperscript{{1}}\\sc@places\\par}}\\fi
  \\ifx\\sc@emails\\@empty\\else\\vskip 1em E-mail(s): \\sc@emails\\par\\fi
  \\end{{center}}\\par\\vskip 1.5em}}
% No figure above the abstract on page 1, in two columns too.
\\apptocmd{{\\maketitle}}{{\\global\\@topnum\\z@}}{{}}{{}}
\\makeatother
% The abstract 9 pt and the keywords 8 pt, indented 24 pt both sides; the labels text
% the user can change, written by Sciribe.
\\newcommand{{\\sclabel}}[1]{{\\textbf{{#1}}}}
\\newcommand{{\\sclabelheading}}[1]{{{{\\centering\\bfseries #1\\par}}%
  \\vskip 3pt\\noindent\\ignorespaces}}
\\renewenvironment{{abstract}}{{\\par\\small\\leftskip 24pt\\rightskip 24pt%
  \\noindent\\ignorespaces}}%
  {{\\par\\addvspace{{10pt}}}}
\\newenvironment{{keywords}}{{\\par\\addvspace{{10pt}}\\footnotesize\\leftskip 24pt\\rightskip 24pt
  \\noindent\\ignorespaces}}{{\\par\\addvspace{{18pt}}}}
% Captions 8 pt, the label bold with a space after it, ragged right.
\\usepackage{{caption}}
\\captionsetup{{font=footnotesize,labelfont=bf,labelsep=space,justification=raggedright,singlelinecheck=false}}
""",
    opening_fields=(
        OpeningField("title", "Title"),
        OpeningField("authors", "Authors and affiliations"),
        OpeningField("abstract", "Abstract", "heading"),
        OpeningField("keywords", "Keywords", "run-in", separator=": "),
    ),
    author_style="numbered",
    author_details=("email", "affiliations"),
    figure_name="Fig.",
    figure_separator=" ",
    table_separator=" ",
    caption_setup=(
        "font=footnotesize,labelfont=bf",
        "justification=raggedright,singlelinecheck=false",
        "justification=raggedright,singlelinecheck=false",
    ),
    sizes=(10, 11, 12),
    margins_table=tuple(
        (p, z, _SN_TOP, _SN_BOTTOM, _SN_SIDE, _SN_SIDE) for p in PAPERS for z in (10, 11, 12)
    ),
    text_width_pt=372.0,
    column_sep_pt=14.23,
    pages=PageRules(
        numbers=(("bottom centre", ""),),
        numbers_on=True,
        numbers_hint="At the bottom centre of every page.",
        numbers_off="\\makeatletter\\let\\ps@plain\\ps@empty\\makeatother\\pagestyle{empty}",
        footer_hint="Not used: Springer Nature adds its lines when typesetting.",
        header_hint="Not used: Springer Nature adds its lines when typesetting.",
    ),
)

# MDPI-style (step 7d-3): Sciribe's own on article, as mdpi.cls states no licence (the
# user, 2026-12-22). Measured from MDPI's class v7.0a (2026-12-15) and its sample: the
# text 5.87 cm from the left and 1.27 cm from the right, the left column (4.61 cm) left
# empty, the title and authors across it; the top and bottom are the text's, the
# header's and footer's space (24 and 36 pt) added to MDPI's 1.27 and 1.08 cm.
_MDPI_TOP, _MDPI_BOTTOM, _MDPI_LEFT, _MDPI_RIGHT = 25.4, 23.4, 58.7, 12.7
_MDPI_PREAMBLE = r"""% MDPI's journal look, set by Sciribe on article (step 7d-3).
\usepackage{etoolbox}
\usepackage[top=@T@mm,bottom=@B@mm,left=@L@mm,right=@R@mm]{geometry}
\linespread{1.165}
\setlength{\parindent}{0.75cm}
\makeatletter
% Headings numbered "1.", "2.1.": bold 12 pt, italic, plain; the paragraph after indented.
\renewcommand\@seccntformat[1]{\csname the#1\endcsname.\space}
\renewcommand\section{\@startsection{section}{1}{\z@}{12pt}{3pt}%
  {\normalfont\fontsize{12}{14}\selectfont\bfseries\raggedright}}
\renewcommand\subsection{\@startsection{subsection}{2}{\z@}{12pt}{3pt}%
  {\normalfont\normalsize\itshape\raggedright}}
\renewcommand\subsubsection{\@startsection{subsubsection}{3}{\z@}{12pt}{3pt}%
  {\normalfont\normalsize\raggedright}}
% The authors: names with their affiliations' numbers (\inst) and emails (\email); each
% email after its author's first affiliation, those without one in an E-mail line.
\newcommand{\inst}[1]{\textsuperscript{#1}}
\newcommand{\institute}[1]{\gdef\sc@places{#1}}
\let\sc@places\@empty
\newcommand{\email}[1]{}
\newcounter{scnames}\newcounter{scname}
\def\sc@firstinst#1,#2\@nil{\gdef\sc@cur{#1}}
\def\sc@addmail#1{%
  \ifx\sc@cur\@empty
    \ifx\sc@emails\@empty\gdef\sc@emails{#1}\else\g@addto@macro\sc@emails{; #1}\fi
  \else
    \@ifundefined{sc@mail@\sc@cur}{\global\expandafter\def\csname sc@mail@\sc@cur\endcsname{#1}}%
      {\expandafter\g@addto@macro\csname sc@mail@\sc@cur\endcsname{; #1}}%
  \fi}
\def\sc@placeline{\hangindent 1.7em\hangafter 1\noindent
  \makebox[1.7em][l]{\textsuperscript{\arabic{scname}}}}
\def\sc@placemails{\@ifundefined{sc@mail@\arabic{scname}}{}%
  {; \@nameuse{sc@mail@\arabic{scname}}}}
\def\@maketitle{%
  \newpage\null
  % The title and the names across the left column: as wide as the right margin allows.
  \dimen@\dimexpr 2in+2\hoffset+2\oddsidemargin+\textwidth-\paperwidth\relax
  \ifdim\dimen@<\z@\dimen@\z@\fi
  \setcounter{scnames}{1}\gdef\sc@emails{}\gdef\sc@cur{}%
  \setbox\z@\hbox{\def\and{\stepcounter{scnames}\gdef\sc@cur{}}%
    \def\inst##1{\sc@firstinst##1,\@nil}\let\email\sc@addmail\@author}%
  \moveleft\dimen@\vbox{\hsize\dimexpr\textwidth+\dimen@\relax
    \raggedright\hyphenpenalty\@M
    {\fontsize{18}{22}\selectfont\bfseries\@title\par}\vskip 12pt
    {\bfseries\setcounter{scname}{1}\def\and{\unskip\stepcounter{scname}%
      \ifnum\value{scname}=\value{scnames}\space and \else, \fi\ignorespaces}%
      \@author\par}}%
  \vskip 12pt
  {\fontsize{9}{12}\selectfont\raggedright\leftskip 0.2cm
    \ifx\sc@places\@empty\else
      \setcounter{scname}{1}%
      \def\and{\unskip\sc@placemails\par\stepcounter{scname}\sc@placeline\ignorespaces}%
      \sc@placeline\sc@places\unskip\sc@placemails\par\fi
    \ifx\sc@emails\@empty\else
      \hangindent 1.7em\hangafter 1\noindent\makebox[1.7em]{}E-mail: \sc@emails\par\fi}%
  \par\vskip 6pt}
% No figure above the abstract on page 1, in two columns too.
\apptocmd{\maketitle}{\global\@topnum\z@}{}{}
\makeatother
% The labels text the user can change, written by Sciribe: the abstract under a bold
% heading, the keywords run-in in bold; a rule under the keywords.
\newcommand{\sclabel}[1]{\textbf{#1}}
\newcommand{\sclabelheading}[1]{{\noindent\bfseries #1\par}\vskip 6pt\noindent\ignorespaces}
\renewenvironment{abstract}{\par\addvspace{6pt}\noindent\ignorespaces}{\par\addvspace{12pt}}
\newenvironment{keywords}{\par\addvspace{12pt}\noindent\ignorespaces}%
  {\par\vskip 12pt\noindent\rule{\linewidth}{0.4pt}\par\addvspace{12pt}}
% Captions small, the label bold with a period after it, justified.
\usepackage{caption}
\captionsetup{font=small,labelfont=bf,labelsep=period,justification=justified,singlelinecheck=false}
"""
_MDPI_PAGES_TOP = (
    "\\usepackage{fancyhdr}\\usepackage{lastpage}\\fancyhf{}"
    "\\renewcommand\\headrulewidth{0pt}"
    "\\fancyhead[R]{\\fontsize{8}{8}\\selectfont\\thepage\\ of \\pageref{LastPage}}"
    "\\pagestyle{fancy}\\fancypagestyle{plain}{\\fancyhf{}\\renewcommand\\headrulewidth{0pt}}"
)
MDPI = Template(
    key="mdpi-style",
    name="MDPI-style journal",
    family="MDPI",
    variant="MDPI-style journal",
    note=(
        "Sciribe's look-alike of MDPI's journal layout. To submit with MDPI's own class, "
        "use From a template."
    ),
    label_font="bold",
    title_align="left",
    short_name="MDPI-style",
    document_class="article",
    columns=1,
    paper="A4",
    font="Palatino",
    size_pt=10,
    web_font=FONTS["Palatino"][1],
    required_by=None,
    citation_style="MDPI",
    # The PDF's references drawn from the CSL style; unsrt (numbered in the order cited)
    # for the LaTeX source compiled elsewhere.
    bibliography_style="unsrt",
    csl_style="multidisciplinary-digital-publishing-institute",
    csl_in_pdf=True,
    body_align="justify",
    heading_align={1: "left", 2: "left", 3: "left"},
    colour_policy=ColourPolicy("says-nothing", "MDPI's template, mdpi.cls v7.0a"),
    preamble=_MDPI_PREAMBLE.replace("@T@", f"{_MDPI_TOP:g}")
    .replace("@B@", f"{_MDPI_BOTTOM:g}")
    .replace("@L@", f"{_MDPI_LEFT:g}")
    .replace("@R@", f"{_MDPI_RIGHT:g}"),
    opening_fields=(
        OpeningField("title", "Title"),
        OpeningField("authors", "Authors and affiliations"),
        OpeningField("abstract", "Abstract", "heading"),
        OpeningField("keywords", "Keywords", "run-in", separator=": "),
    ),
    keywords_separator="; ",
    author_style="numbered",
    author_details=("email", "affiliations"),
    figure_separator=". ",
    table_separator=". ",
    caption_setup=(
        "font=small,labelfont=bf",
        "justification=justified,singlelinecheck=false",
        "justification=justified,singlelinecheck=false",
    ),
    line_stretch=1.165,
    sizes=(10, 11, 12),
    margins_table=tuple(
        (p, z, _MDPI_TOP, _MDPI_BOTTOM, _MDPI_LEFT, _MDPI_RIGHT)
        for p in PAPERS
        for z in (10, 11, 12)
    ),
    text_width_pt=394.4,
    column_sep_pt=14.23,
    pages=PageRules(
        numbers=(("top right, 2 of 9", _MDPI_PAGES_TOP), ("bottom centre", "")),
        numbers_on=True,
        numbers_hint="MDPI numbers the pages at the top right, “2 of 9”, none on page 1.",
        numbers_off="\\makeatletter\\let\\ps@plain\\ps@empty\\makeatother\\pagestyle{empty}",
        footer_hint="Not used: MDPI adds its lines when publishing.",
        header_hint="Not used: MDPI adds its lines when publishing.",
    ),
)

# Magazines (step 7e): Sciribe's own look-alikes on article (the user, 2026-12-22), as
# neither IEEE Computer's nor Communications of the ACM's layout has a class whose
# licence is certain. A large sans-serif title on the left, the abstract as the deck
# (standfirst) under it across both columns, the byline, then the text in two columns
# with sans-serif headings and captions. Printed in three columns, these magazines are
# shown in two (article's twocolumn; floats in three columns need multicol, which
# drops them).
_MAGAZINE_PREAMBLE = r"""% @NAME@'s look, set by Sciribe on article (step 7e).
\usepackage{etoolbox}
\usepackage[top=@T@mm,bottom=@T@mm,left=@S@mm,right=@S@mm]{geometry}
\setsansfont{texgyreheros}[Extension=.otf, UprightFont=*-regular, BoldFont=*-bold,
  ItalicFont=*-italic, BoldItalicFont=*-bolditalic]
\setlength{\columnsep}{@G@pt}
\makeatletter
% Headings in the sans-serif, bold; the second level @H2@, the third italic.
\renewcommand\section{\@startsection{section}{1}{\z@}{-14pt \@plus -4pt \@minus -2pt}{5pt}%
  {\normalfont\sffamily\fontsize{@H1@}{@H1L@}\selectfont\bfseries\raggedright@CASE@}}
\renewcommand\subsection{\@startsection{subsection}{2}{\z@}{-10pt \@plus -3pt \@minus -2pt}{4pt}%
  {\normalfont\sffamily\normalsize\bfseries\raggedright}}
\renewcommand\subsubsection{\@startsection{subsubsection}{3}{\z@}{-8pt \@plus -2pt}{3pt}%
  {\normalfont\sffamily\normalsize\itshape\raggedright}}
% The authors: names with their affiliations' numbers (\inst) and emails (\email), as
% Sciribe's other look-alikes write them; the byline, then the affiliations and emails.
\newcommand{\inst}[1]{\textsuperscript{#1}}
\newcommand{\institute}[1]{\gdef\sc@places{#1}}
\let\sc@places\@empty
\newcommand{\email}[1]{}
\newcounter{scnames}\newcounter{scname}
\def\sc@addemail#1{%
  \ifx\sc@emails\@empty\gdef\sc@emails{#1}\else\g@addto@macro\sc@emails{; #1}\fi}
% The deck (the abstract) and the keywords, written before \maketitle, kept in boxes
% across the page and printed under the title.
\newsavebox\sc@deck
\newsavebox\sc@kw
\def\@maketitle{%
  \newpage\null\vskip -1.5em
  {\raggedright\hyphenpenalty\@M
  @KICKER@%
  {\sffamily\fontsize{@TS@}{@TL@}\selectfont\bfseries\@title\par}\vskip 10pt
  \ifvoid\sc@deck\else\usebox\sc@deck\par\vskip 10pt\fi
  \setcounter{scnames}{1}\gdef\sc@emails{}%
  \setbox\z@\hbox{\def\and{\stepcounter{scnames}}\let\email\sc@addemail\@author}%
  {\sffamily\small\bfseries\setcounter{scname}{1}\def\and{\unskip\stepcounter{scname}%
    \ifnum\value{scname}=\value{scnames}\space and \else, \fi\ignorespaces}%
    \@author\par}
  {\sffamily\footnotesize
  \ifx\sc@places\@empty\else\vskip 3pt
    {\setcounter{scname}{1}\def\and{\par\stepcounter{scname}\textsuperscript{\arabic{scname}}\ignorespaces}%
    \textsuperscript{1}\sc@places\par}\fi
  \ifx\sc@emails\@empty\else\vskip 2pt E-mail: \sc@emails\par\fi}
  \ifvoid\sc@kw\else\vskip 6pt\usebox\sc@kw\par\fi
  \vskip 8pt\hrule height @RULE@\vskip 14pt}}
% No figure above the text on page 1.
\apptocmd{\maketitle}{\global\@topnum\z@}{}{}
\renewenvironment{abstract}{\global\setbox\sc@deck\vbox\bgroup\hsize\textwidth
  \raggedright\noindent@DECK@\ignorespaces}{\par\egroup}
\newenvironment{keywords}{\global\setbox\sc@kw\vbox\bgroup\hsize\textwidth
  \raggedright\sffamily\footnotesize\noindent\ignorespaces}{\par\egroup}
\makeatother
% The labels text the user can change, written by Sciribe.
\newcommand{\sclabel}[1]{\textbf{#1}}
\newcommand{\sclabelheading}[1]{{\noindent\sffamily\bfseries #1\par}\vskip 3pt%
  \noindent\ignorespaces}
% Captions small in the sans-serif, the label bold.
\usepackage{caption}
\captionsetup{font={small,sf},labelfont=bf,labelsep=@CAPSEP@,justification=raggedright,singlelinecheck=false}
"""


def _magazine(
    key: str,
    name: str,
    short_name: str,
    *,
    font: str,
    citation_style: str,
    bibliography_style: str,
    csl_style: str,
    title_pt: int,
    deck: str,
    kicker: str = "",
    heading_pt: int = 11,
    caps: bool = False,
    rule: str = "0.8pt",
    figure_separator: str = ". ",
    side_mm: float = 19.05,
    top_mm: float = 19.05,
    gap_pt: float = 18.0,
    note: str = "",
    family: str = "",
    variant: str = "",
) -> Template:
    """A magazine look-alike (step 7e) on Letter, two columns; every value a choice."""
    capsep = {". ": "period", ": ": "colon", " ": "space"}[figure_separator]
    preamble = (
        _MAGAZINE_PREAMBLE.replace("@NAME@", name)
        .replace("@T@", f"{top_mm:g}")
        .replace("@S@", f"{side_mm:g}")
        .replace("@G@", f"{gap_pt:g}")
        .replace("@H1@", str(heading_pt))
        .replace("@H1L@", str(heading_pt + 3))
        .replace("@H2@", "bold")
        .replace("@CASE@", "\\MakeUppercase" if caps else "")
        .replace("@TS@", str(title_pt))
        .replace("@TL@", str(round(title_pt * 1.15)))
        .replace("@KICKER@", kicker)
        .replace("@DECK@", deck)
        .replace("@RULE@", rule)
        .replace("@CAPSEP@", capsep)
    )
    return Template(
        key=key,
        name=name,
        family=family,
        variant=variant,
        note=note,
        label_font="bold",
        title_align="left",
        short_name=short_name,
        document_class="article",
        columns=2,
        paper="Letter",
        font=font,
        size_pt=10,
        web_font=FONTS[font][1],
        required_by=None,
        citation_style=citation_style,
        bibliography_style=bibliography_style,
        csl_style=csl_style,
        csl_in_pdf=True,
        body_align="justify",
        heading_align={1: "left", 2: "left", 3: "left"},
        colour_policy=ColourPolicy("allows", f"{name}, Sciribe's own look-alike"),
        preamble=preamble,
        # The abstract is the deck, without a label; keywords off, as magazines print none.
        opening_fields=(
            OpeningField("title", "Title", required=True),
            OpeningField("authors", "Authors and affiliations"),
            OpeningField("abstract", "Abstract", "none"),
        ),
        off_fields=(OpeningField("keywords", "Keywords", "run-in", separator=": "),),
        maketitle_after=FIELD_ORDER_KEYS,
        author_style="numbered",
        author_details=("email", "affiliations"),
        figure_separator=figure_separator,
        table_separator=figure_separator,
        caption_setup=(
            "font={small,sf},labelfont=bf",
            "justification=raggedright,singlelinecheck=false",
            "justification=raggedright,singlelinecheck=false",
        ),
        sizes=(10, 11, 12),
        margins_table=tuple(
            (p, z, top_mm, top_mm, side_mm, side_mm) for p in PAPERS for z in (10, 11, 12)
        ),
        text_width_pt=round(PAPER_WIDTH_PT["Letter"] - 2 * side_mm * MM, 2),
        column_sep_pt=gap_pt,
        category="Magazine",
        pages=PageRules(
            numbers=(("bottom centre", ""),),
            numbers_on=True,
            numbers_hint="At the bottom centre of every page.",
            numbers_off="\\makeatletter\\let\\ps@plain\\ps@empty\\makeatother\\pagestyle{empty}",
            footer_hint="Not used: the magazine adds its lines when publishing.",
            header_hint="Not used: the magazine adds its lines when publishing.",
        ),
    )


MAGAZINE = _magazine(
    "magazine",
    "Magazine, two columns",
    "Magazine",
    font="Palatino",
    citation_style="IEEE",
    bibliography_style="IEEEtran",
    csl_style="ieee",
    title_pt=26,
    deck="\\fontsize{12}{15}\\selectfont\\itshape",
    note=(
        "A general magazine layout: a large title, the abstract as the deck under it, "
        "the text in two columns."
    ),
)
IEEE_COMPUTER = _magazine(
    "ieee-computer-style",
    "IEEE Computer-style",
    "Computer-style",
    font="Times",
    citation_style="IEEE",
    bibliography_style="IEEEtran",
    csl_style="ieee",
    title_pt=28,
    deck="\\sffamily\\fontsize{11}{14}\\selectfont",
    kicker="\\textcolor[HTML]{0B5CAD}{\\rule{3em}{4pt}}\\par\\vskip 8pt",
    heading_pt=10,
    caps=True,
    figure_separator=". ",
    family="IEEE",
    variant="Computer-style (magazine)",
    note=(
        "Sciribe's look-alike of IEEE Computer magazine, in two columns (the magazine "
        "prints three). To submit, follow the magazine's author guidelines; its own "
        "files can be used through From a template."
    ),
)
CACM = _magazine(
    "cacm-style",
    "Communications of the ACM-style",
    "CACM-style",
    font="Times",
    citation_style="ACM",
    bibliography_style="ACM-Reference-Format",
    csl_style="association-for-computing-machinery",
    title_pt=30,
    deck="\\fontsize{13}{16}\\selectfont",
    kicker="",
    heading_pt=11,
    rule="2pt",
    figure_separator=". ",
    family="ACM",
    variant="Communications of the ACM-style (magazine)",
    note=(
        "Sciribe's look-alike of Communications of the ACM, in two columns (the magazine "
        "prints three). To submit, follow the magazine's author guidelines; its own "
        "files can be used through From a template."
    ),
)


# The templates (PLAN.md §7.1, §11.2), registered by key; imported ones join in Phase 8.
TEMPLATES: Registry[Template] = Registry("template")
TEMPLATES.register(IEEE_CONFERENCE.key, IEEE_CONFERENCE)
TEMPLATES.register(IEEE_JOURNAL.key, IEEE_JOURNAL)
TEMPLATES.register(ACM_CONFERENCE.key, ACM_CONFERENCE)
TEMPLATES.register(ACM_JOURNAL.key, ACM_JOURNAL)
TEMPLATES.register(SPRINGER_LNCS.key, SPRINGER_LNCS)
TEMPLATES.register(ELSEVIER.key, ELSEVIER)
TEMPLATES.register(SPRINGER_NATURE.key, SPRINGER_NATURE)
TEMPLATES.register(MDPI.key, MDPI)
for _t in (MAGAZINE, IEEE_COMPUTER, CACM):
    TEMPLATES.register(_t.key, _t)
for _t in GENERAL_TEMPLATES:
    TEMPLATES.register(_t.key, _t)


# The fields built so far (PLAN.md §12.1.19).
BUILT_FIELDS: tuple[FieldKey, ...] = ("title", "authors", "abstract", "keywords")


def pages_over(pages: int | None, limit: int | None) -> int:
    """How many pages are over the template's page limit (step 7f): bordered red in the
    preview, and said at export (Phase 10)."""
    return max(0, pages - limit) if pages and limit else 0


def built_fields(template: Template) -> list[OpeningField]:
    """The template's opening fields that Sciribe can show yet."""
    return [f for f in template.opening_fields if f.key in BUILT_FIELDS]


def get_template(key: str) -> Template:
    return TEMPLATES.get(key, IEEE_CONFERENCE)


# The values a paper can change in its template (Phase 7 step 7a; more with 7a-2).
TEMPLATE_VALUES = (
    "paper",
    "columns",
    "font",
    "size_pt",
    "body_align",
    "page_limit",
    "max_authors",
    # Step 7a-2a: References, Colour, AI.
    "etal_after",
    "colour_rule",
    "review_words",
    "related_work_heading",
    # Step 7a-2b: Headings.
    "section_numbers",
    "align_h1",
    "align_h2",
    "align_h3",
    "section_name",
    # Step 7a-2b-2: Captions and numbering.
    "figure_separator",
    "figure_position",
    "table_name",
    "table_numbers",
    "table_separator",
    "table_caption_caps",
    "table_position",
    "table_lines",
    "table_ref_name",
    "equation_ref_name",
    "statement_numbering",
    # Step 7a-2d-1: Opening fields.
    *(f"field_{k}" for k in FIELD_ORDER_KEYS),
    *(f"required_{k}" for k in FIELD_ORDER_KEYS),
    *(f"label_{k}" for k in LABELLED_FIELDS),
    "keywords_name",
    # Step 7a-2d-2: Authors (the details printed; those a new author starts with).
    "author_details",
    "author_details_start",
    # Step 7a-2e: LaTeX (advanced).
    "extra_options",
    # Step 7a-2c: Margins and spacing.
    "margin_top",
    "margin_bottom",
    "margin_left",
    "margin_right",
    "line_stretch",
    "column_gap",
)
# Captions' separators, by the caption package's name for each (tables also on a line
# of their own), and where captions go.
CAPTION_SEPARATORS = {" ": "space", ": ": "colon", ". ": "period", " – ": "endash", "\n": "newline"}
# A name cross-references are written with: one word, a capital first, maybe a full
# stop ("Sec.", "Table"), as the parser and the Word view read it back.
REF_NAME = re.compile(r"[A-Z][A-Za-z]{0,29}\.?")
CAPTION_POSITIONS = ("above", "below")
NUMBERINGS = {"arabic": "1, 2, 3", "roman": "I, II, III"}
STATEMENT_NUMBERINGS = {
    "separate": "Theorem 1, Lemma 1, Theorem 2 (each kind its own)",
    "shared": "Theorem 1, Lemma 2, Theorem 3 (one count for all)",
}
# Headings aligned per level (a value each, "align_h1"…), as the dialog offers them.
HEADING_ALIGNS: tuple[Align, ...] = ("left", "center", "right")
SECTION_NUMBERS = {"arabic": "1, 1.1, 1.1.1", "roman": "I, I-A, I-A1"}


def valid_value(template: Template, key: str, value: Any) -> bool:
    if key == "paper":
        return value in PAPERS or value == template.paper
    if key == "columns":
        return value in (1, 2)
    if key == "font":
        return value in FONTS or value == template.font
    if key == "size_pt":
        return value in template.sizes
    if key == "body_align":
        return value in BODY_ALIGNS
    if key == "section_numbers":
        return value in SECTION_NUMBERS
    if key in ("align_h1", "align_h2", "align_h3"):
        return value in HEADING_ALIGNS
    if key == "colour_rule":
        return value in COLOUR_RULES
    if key.startswith("margin_") or key == "column_gap":
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        low, high = (2, 30) if key == "column_gap" else (5, 80)
        return number and low <= value <= high
    if key == "line_stretch":
        return value in line_stretches(template)
    if key.startswith(("field_", "required_")):
        return isinstance(value, bool) and key.split("_", 1)[1] in FIELD_ORDER_KEYS
    if key.startswith("label_"):
        return value in FIELD_LABELS and key[len("label_") :] in LABELLED_FIELDS
    if key == "keywords_name":
        return isinstance(value, str) and 0 < len(value.strip()) <= 30
    if key == "extra_options":
        return isinstance(value, str) and not option_problem(template, value)
    if key in ("author_details", "author_details_start"):
        # Among the details the class can print, in its order.
        can = template.author_details
        return isinstance(value, tuple) and value == tuple(k for k in can if k in value)
    if key == "figure_separator":
        return value in CAPTION_SEPARATORS and value != "\n"
    if key == "table_separator":
        return value in CAPTION_SEPARATORS
    if key in ("figure_position", "table_position"):
        return value in CAPTION_POSITIONS
    if key == "table_numbers":
        return value in NUMBERINGS
    if key == "table_caption_caps":
        return isinstance(value, bool)
    if key == "table_lines":
        return value in TABLE_LINES
    if key == "statement_numbering":
        return value in STATEMENT_NUMBERINGS
    if key == "table_name":
        return isinstance(value, str) and 0 < len(value.strip()) <= 30
    if key in ("section_name", "table_ref_name", "equation_ref_name"):
        # As both views read a reference back (Fig.~\\ref{…}); equations also none.
        empty = key == "equation_ref_name" and value == ""
        return isinstance(value, str) and (empty or bool(REF_NAME.fullmatch(value)))
    if key == "related_work_heading":
        return isinstance(value, str) and 0 < len(value.strip()) <= 80
    if key == "review_words":
        return isinstance(value, int) and not isinstance(value, bool) and 100 <= value <= 5000
    if key == "etal_after":
        whole = isinstance(value, int) and not isinstance(value, bool)
        return value is None or (whole and 1 <= value <= 50)
    if key in ("page_limit", "max_authors"):
        whole = isinstance(value, int) and not isinstance(value, bool)
        return value is None or (whole and value > 0)
    return False


# Class options: words, maybe with a value (draftcls, captionsoff, 11pt is the size's).
CLASS_OPTION = re.compile(r"[A-Za-z][A-Za-z0-9.\-]*(?:=[A-Za-z0-9.\-]+)?")


def option_problem(template: Template, options: str) -> str:
    """Why class options can't be used ("" when they can): each a word, and none
    the dialog's own values or the template's set."""
    taken = {*PAPERS.values(), "onecolumn", "twocolumn", *template.class_options}
    for option in (o for o in options.split(",") if o):
        if not CLASS_OPTION.fullmatch(option) or len(options) > 200:
            return f"“{option}” isn't a class option: words separated by commas."
        if option in taken or re.fullmatch(r"\d+pt", option):
            return f"“{option}” is set by the template or by Paper size, Size or Columns."
    return ""


def clean_values(template: Template, values: dict[str, Any]) -> dict[str, Any]:
    """The paper's changes that are valid and differ from the template's (margins
    compared with the class's at the paper's own paper and size)."""
    values = {k: tuple(v) if isinstance(v, list) else v for k, v in values.items()}
    sized = template
    for key in ("paper", "size_pt"):
        if key in values and valid_value(template, key, values[key]):
            sized = replace(sized, **{key: values[key]})
    return {
        k: v
        for k, v in values.items()
        if k in TEMPLATE_VALUES
        and valid_value(template, k, v)
        and template_value(sized if k.startswith("margin_") else template, k) != v
    }


def template_value(template: Template, key: str) -> Any:
    """A template's value by the name the paper stores it under."""
    if key.startswith("align_h"):
        return template.heading_align.get(int(key[-1]), "left")
    if key.startswith("margin_"):
        return template.margins[MARGIN_SIDES.index(key[len("margin_") :])]
    if key == "column_gap":
        return round(template.column_sep_pt / MM, 1)
    if key.startswith(("field_", "required_", "label_")) or key == "keywords_name":
        kind, field_key = ("name", "keywords") if key == "keywords_name" else key.split("_", 1)
        if kind == "field":
            return any(f.key == field_key for f in template.opening_fields)
        f = next((f for f in template.all_fields if f.key == field_key), None)
        if f is None:
            return None
        return {"required": f.required, "label": f.label, "name": f.name}[kind]
    return getattr(template, key)


def with_values(template: Template, values: dict[str, Any]) -> Template:
    """The template with the paper's changes (Phase 7 §7.1: defaults, then the template,
    then the paper). A changed font brings its Word view stack."""
    changes = clean_values(template, values)
    if "font" in changes:
        changes["web_font"] = FONTS[changes["font"]][1]
    aligns = {k: changes.pop(k) for k in ("align_h1", "align_h2", "align_h3") if k in changes}
    if aligns:
        changes["heading_align"] = {
            **template.heading_align,
            **{int(k[-1]): v for k, v in aligns.items()},
        }
    field_keys = [k for k in changes if k.split("_", 1)[0] in ("field", "required", "label")]
    if field_keys or "keywords_name" in changes:
        fields = []
        on = {f.key for f in template.opening_fields}
        for f in template.all_fields:
            if not changes.get(f"field_{f.key}", f.key in on):
                continue
            fields.append(
                replace(
                    f,
                    required=changes.get(f"required_{f.key}", f.required),
                    label=changes.get(f"label_{f.key}", f.label),
                    name=changes.get("keywords_name", f.name) if f.key == "keywords" else f.name,
                )
            )
        for k in [*field_keys, "keywords_name"]:
            changes.pop(k, None)
        changes["opening_fields"] = tuple(fields)
        # The rest stay the template's off fields, so they can be switched on again.
        kept = {f.key for f in fields}
        changes["off_fields"] = tuple(f for f in template.all_fields if f.key not in kept)
    if "author_details" in changes:
        # A new author starts only with details that are printed.
        start = changes.get("author_details_start", template.author_details_start)
        printed = changes["author_details"]
        changes["author_details_start"] = tuple(k for k in start if k in printed)
    if "column_gap" in changes:
        changes["column_sep_pt"] = round(changes.pop("column_gap") * MM, 2)
    # A template that sets its margins with geometry (the General ones) keeps them on
    # either paper, so its text width follows the paper; IEEEtran's is 516 pt on both.
    sets_margins = "{geometry}" in template.preamble or template.layout_after_class
    if any(k.startswith("margin_") for k in changes) or ("paper" in changes and sets_margins):
        # geometry sets the text width from the paper and the side margins.
        sized = replace(template, **{k: v for k, v in changes.items() if k != "web_font"})
        _, _, left, right = sized.margins
        if left is not None and right is not None:
            changes["text_width_pt"] = round(PAPER_WIDTH_PT[sized.paper] - (left + right) * MM, 2)
    if "colour_rule" in changes:
        changes["colour_policy"] = ColourPolicy(changes.pop("colour_rule"), "set for this paper")
    if "etal_after" in changes and "CTLmax_names_forced_etal" in template.bibliography_control:
        # IEEEtran's BSTcontrol: more names than this are cut to the first and et al.
        n = changes["etal_after"] or 99
        changes["bibliography_control"] = re.sub(
            r'CTLmax_names_forced_etal = "\d+"',
            f'CTLmax_names_forced_etal = "{n}"',
            template.bibliography_control,
        )
    return replace(template, **changes) if changes else template


# The sectioning commands by heading level.
SECTION_COMMANDS = {1: "section", 2: "subsection", 3: "subsubsection"}
ALIGN_COMMANDS = {"left": "\\raggedright", "center": "\\centering", "right": "\\raggedleft"}


def override_lines(template: Template, base: Template) -> list[str]:
    """LaTeX that makes the class print what the paper changed (Phase 7 step 7a-2b):
    the base template's values say how its class prints them, so only changed values
    write lines. Checked with IEEEtran (numbers, \\thesectiondis, alignment)."""
    lines: list[str] = []
    if template.section_numbers != base.section_numbers:
        if template.section_numbers == "roman":
            sub, subsub = (
                "\\thesection-\\Alph{subsection}",
                "\\thesubsection\\arabic{subsubsection}",
            )
            top = "\\Roman{section}"
        else:
            sub, subsub = (
                "\\thesection.\\arabic{subsection}",
                "\\thesubsection.\\arabic{subsubsection}",
            )
            top = "\\arabic{section}"
        lines += [
            f"\\renewcommand\\thesection{{{top}}}",
            f"\\renewcommand\\thesubsection{{{sub}}}",
            f"\\renewcommand\\thesubsubsection{{{subsub}}}",
            # IEEEtran prints headings' numbers with \\the…dis.
            "\\makeatletter\\@ifundefined{thesectiondis}{}{"
            "\\renewcommand\\thesectiondis{\\thesection.}"
            "\\renewcommand\\thesubsectiondis{\\thesubsection.}"
            "\\renewcommand\\thesubsubsectiondis{\\thesubsubsection.}}\\makeatother",
        ]
    for level, command in SECTION_COMMANDS.items():
        align = template.heading_align.get(level, "left")
        if align == base.heading_align.get(level, "left"):
            continue
        lines += [
            f"\\patchcmd{{\\{command}}}{{\\centering}}{{}}{{}}{{}}",
            f"\\patchcmd{{\\{command}}}{{\\normalfont}}{{\\normalfont{ALIGN_COMMANDS[align]}}}{{}}{{}}",
        ]
    if template.table_name != base.table_name:
        lines.append(f"\\renewcommand\\tablename{{{template.table_name}}}")
    if template.table_numbers != base.table_numbers:
        counter = "Roman" if template.table_numbers == "roman" else "arabic"
        lines.append(f"\\renewcommand\\thetable{{\\{counter}{{table}}}}")
    own = {side: getattr(template, f"margin_{side}") for side in MARGIN_SIDES}
    if any(v is not None for v in own.values()):
        sides = zip(MARGIN_SIDES, template.margins, strict=True)
        options = ",".join(f"{side}={value:g}mm" for side, value in sides if value is not None)
        # Loaded without options, so a template that loads it already doesn't clash.
        lines += ["\\usepackage{geometry}", f"\\geometry{{{options}}}"]
    if template.line_stretch != base.line_stretch:
        lines += ["\\usepackage{setspace}", f"\\setstretch{{{template.line_stretch:g}}}"]
        if template.after_stretch:
            lines.append(template.after_stretch)
    if template.column_sep_pt != base.column_sep_pt:
        lines.append(f"\\setlength\\columnsep{{{template.column_sep_pt:g}pt}}")
    heading = any(f.label == "heading" for f in template.opening_fields)
    if heading and "\\sclabelheading" not in template.preamble:
        lines.append(
            "\\providecommand{\\sclabelheading}[1]"
            "{\\par\\noindent{\\normalfont\\bfseries #1}\\par\\noindent\\ignorespaces}"
        )
    if (
        template.figure_separator != base.figure_separator
        or template.table_separator != base.table_separator
        or template.table_caption_caps != base.table_caption_caps
    ):
        lines += caption_lines(template)
    if lines:
        lines.insert(0, "% The template's values changed for this paper, set by Sciribe")
        if any("patchcmd" in line for line in lines):
            lines.insert(1, "\\usepackage{etoolbox}")
    return lines


def custom_template(data: dict) -> Template:
    """A template the user saved (step 7b-2b): `data` as the library and the paper keep
    it, {key, name, category, base, values}; its base a built-in, or one made from a
    file (steps 7h–7l, custom_base)."""
    base = custom_base(data)
    values = data.get("values") if isinstance(data.get("values"), dict) else {}
    made = with_values(base, values)
    return replace(
        made,
        key=str(data.get("key") or ""),
        name=str(data.get("name") or "Custom template"),
        short_name=str(data.get("name") or "Custom")[:20],
        category=str(data.get("category") or base.category),
        custom=True,
        class_key=get_template(str(data.get("base") or "")).key,
    )


# Sciribe's commands for a class of the user's own (step 7h), where the class has none:
# the labels, the authors' lines, the keywords; the class's abstract is kept.
_UPLOAD_GLUE = r"""% Sciribe's commands, where the template's class has none of its own (step 7h)
\usepackage{etoolbox}
\makeatletter
\providecommand{\sclabel}[1]{\textbf{#1}}
\providecommand{\sclabelheading}[1]{\par\noindent{\normalfont\bfseries #1}\par%
  \noindent\ignorespaces}
\@ifundefined{abstract}{\newenvironment{abstract}%
  {\par\small\quotation\noindent\ignorespaces}{\endquotation}}{}
\newenvironment{sckeywords}{\par\small\noindent\ignorespaces}{\par}
\providecommand{\scauthorname}[1]{#1}
\providecommand{\scauthorplace}[1]{\\#1}
% No date under the authors, as Sciribe's other templates.
\@ifundefined{date}{}{\date{}}
\makeatother
"""
# A web font for the fonts the measuring finds that the dialog doesn't offer.
_WEB_FONTS = {
    "Libertine": '"Linux Libertine O", "Linux Libertine", "Libertinus Serif", Georgia, serif',
    "Charter": '"Charter", "Bitstream Charter", "XCharter", Georgia, serif',
}
# A class's name; in a folder of the template's too (MDPI's Definitions/mdpi).
CLASS_NAME = re.compile(r"(?:[A-Za-z][A-Za-z0-9_-]{0,60}/){0,3}[A-Za-z][A-Za-z0-9_-]{0,60}")


def custom_base(data: dict) -> Template:
    """The template a saved one is made from: the built-in, or with what a file brought
    (steps 7h–7l): a LaTeX class with its files and its measured layout, its own .bst,
    a citation style."""
    base = get_template(str(data.get("base") or ""))
    extras = custom_extras(data)
    latex = extras.get("latex")
    if latex and latex["class"] in _CAS:
        base = get_template("elsevier")  # whatever it was made from: Elsevier's authors
    elif latex and not _related(base, latex["class"]):
        # A class Sciribe doesn't know (Elsevier's cas-dc, made from Elsevier): written
        # as an article is, not with the built-in's class commands (its frontmatter).
        m = latex.get("measured") or {}
        name = "article-two-columns" if m.get("columns") == 2 else "article-one-column"
        general = get_template(f"{name}-{'a4' if m.get('paper') == 'A4' else 'letter'}")
        base = replace(general, csl_style=base.csl_style, citation_style=base.citation_style)
    changes: dict[str, Any] = {"source_file": extras.get("source", "")}
    if extras.get("csl_style"):
        changes["csl_style"] = extras["csl_style"]
    if latex:
        changes.update(_uploaded_class(base, latex, extras.get("source", "")))
    if latex and latex.get("form"):
        changes.update(_form_changes(changes, base, latex["form"]))
    limits = extras.get("limits") or {}
    if limits:
        # The abstract's words and the keywords the template allows (steps 7i–7l).
        fields = changes.get("opening_fields", base.opening_fields)
        changes["opening_fields"] = tuple(
            replace(f, max_words=limits.get("abstract_words", f.max_words))
            if f.key == "abstract"
            else replace(f, max_items=limits.get("max_keywords", f.max_items))
            if f.key == "keywords"
            else f
            for f in fields
        )
    if extras.get("guessed"):
        changes["guessed"] = tuple(extras["guessed"])
    return replace(base, **changes)


def _uploaded_class(base: Template, latex: dict, source: str) -> dict[str, Any]:
    """The values a LaTeX class of the user's own sets (step 7h)."""
    cls = latex["class"]
    same = _related(base, cls) and base.category != "General"
    m = latex.get("measured") or {}
    changes: dict[str, Any] = {
        "class_name": cls,
        "document_class": cls,
        "class_options": (*(base.class_options if same else ()), *latex.get("options", [])),
        "required_by": None,
        "required": (),
        "compiler": latex.get("compiler", "tectonic"),
        "note": f"Made from {source}, with its class {cls}."
        if source
        else f"With the class {cls}.",
    }
    own = latex.get("preamble", "")
    code = "\n".join(
        t for n, t in (latex.get("files") or {}).items() if n.endswith((".cls", ".sty"))
    )
    if latex.get("class_bst"):
        # The class sets its citation style itself (MDPI's): the paper's line is left out.
        own = own.rstrip("\n") + "\n\\AtBeginDocument{\\renewcommand{\\bibliographystyle}[1]{}}\n"
    if re.search(r"\\RequirePackage\s*(?:\[[^\]]*\])?\s*\{hyperref\}", code):
        # The class loads hyperref itself, with its own options (MDPI's).
        changes["skip_packages"] = (*base.skip_packages, "hyperref")
    if latex.get("title_short") and cls not in _CAS:
        own = own.rstrip("\n") + "\n" + _SHORT_TITLE
    if latex.get("abstract_command"):
        own = own.rstrip("\n") + "\n" + _ABSTRACT_COMMAND
    if m.get("setup") and latex.get("setup"):
        own = own.rstrip("\n") + "\n% Set up as the template's sample does\n" + latex["setup"]
    glue = base.preamble if same else _UPLOAD_GLUE
    if cls in _CAS:
        # Elsevier's cas classes (checked by compiling 2026-12-22): authors as elsarticle
        # takes them, the abstract and keywords before \maketitle with their own
        # headings, no frontmatter.
        glue = _UPLOAD_GLUE + _CAS_TITLE
        changes.update(
            class_options=tuple(latex.get("options", [])),
            opening_begin="",
            maketitle_command="\\maketitle",
            keywords_environment="keywords",
            pages=PageRules(),
            opening_fields=(
                OpeningField("title", "Title"),
                OpeningField("authors", "Authors and affiliations"),
                OpeningField("abstract", "Abstract", "none"),
                OpeningField("keywords", "Keywords", "none"),
            ),
        )
    changes["preamble"] = (
        glue.rstrip("\n") + ("\n% From the template's file\n" + own if own.strip() else "") + "\n"
    )
    bst = latex.get("bst", "")
    if bst:
        changes["bibliography_style"] = bst
        changes["csl_in_pdf"] = False
        if f"{bst}.bst" in (latex.get("files") or {}):
            changes["own_bst"] = bst
    if not same:
        form = latex.get("keywords") or []
        keywords = OpeningField("keywords", "Keywords", "run-in", separator=": ")
        if form and form[0] == "command":
            changes["keywords_command"] = form[1]
            keywords = replace(keywords, label="none")
        elif form and form[0] == "env":
            changes["keywords_environment"] = form[1]
        else:
            changes["keywords_environment"] = "sckeywords"
        abstract = OpeningField(
            "abstract", "Abstract", "none" if m.get("abstract", True) else "heading"
        )
        changes.update(
            opening_fields=(
                OpeningField("title", "Title", required=True),
                OpeningField("authors", "Authors and affiliations"),
                abstract,
                keywords,
            ),
            off_fields=(),
            author_style="blocks",
            author_macros=("scauthorname", "scauthorplace"),
            layout_after_class=False,
        )
    if not same or cls in _CAS:
        # The class's own layout, as measured.
        font = m.get("font") or "The class's font"
        changes.update(
            font=font,
            class_font=font,
            web_font=FONTS[font][1] if font in FONTS else _WEB_FONTS.get(font, base.web_font),
        )
        if m:
            size = int(m.get("size_pt") or base.size_pt)
            paper = m.get("paper") or base.paper
            changes.update(
                size_pt=size,
                sizes=tuple(sorted({size, 10, 11, 12})),
                paper=paper,
                columns=2 if m.get("columns") == 2 or _title_columns(latex) else 1,
                class_columns=2 if _title_columns(latex) else 0,
                text_width_pt=float(m.get("text_width_pt") or base.text_width_pt),
                column_sep_pt=float(m.get("column_sep_pt") or base.column_sep_pt),
                margins_table=((paper, size, *[float(x) for x in m["margins"]]),)
                if len(m.get("margins") or []) == 4
                else (),
            )
    family = _publisher_form(cls)
    if family:
        # MDPI's and Frontiers' own classes: the numbered authors handed to their commands,
        # after the sample's preamble (whose placeholders they replace).
        changes["preamble"] = changes["preamble"].rstrip("\n") + "\n" + _NUMBERED_GLUE
        changes["preamble"] += _MDPI_GLUE if family == "mdpi" else _FRONTIERS_GLUE
        switch = re.search(r"\\(one|two)column\b", latex.get("setup", ""))
        if not switch and family == "frontiers":
            # Uploaded without its sample: one column, as the sample sets.
            switch = re.search(r"\\(one)column", "\\onecolumn")
        if switch and not m.get("setup"):
            # The sample's column switch (Frontiers' \onecolumn), measured without it; its
            # other set-up (MDPI's \setcounter{section}{-1}) is the sample's.
            changes["preamble"] += f"\\{switch.group(1)}column\n"
            columns = 1 if switch.group(1) == "one" else 2
            changes.update(columns=columns, class_columns=0 if columns == 1 else 2)
        changes.update(
            author_style="numbered",
            author_details=("email", "affiliations"),
            author_details_start=("email", "affiliations"),
        )
        if family == "mdpi":
            changes["preamble"] += _ABSTRACT_COMMAND
            changes.update(
                maketitle_after=FIELD_ORDER_KEYS,
                maketitle_command="\\scmdpititle",
                keywords_command="keyword",
                keywords_environment="",
                keywords_separator="; ",
                opening_fields=(
                    OpeningField("title", "Title"),
                    OpeningField("authors", "Authors and affiliations"),
                    OpeningField("abstract", "Abstract", "none"),
                    OpeningField("keywords", "Keywords", "none"),
                ),
            )
        else:
            # Frontiers' text is Times (measured as Latin Modern, its ptm missing under
            # XeTeX without T1).
            changes.update(font="Times", class_font="Times", web_font=FONTS["Times"][1])
            changes.update(
                keywords_command="",
                keywords_environment="sckeywords",
                opening_fields=(
                    OpeningField("title", "Title"),
                    OpeningField("authors", "Authors and affiliations"),
                    OpeningField("abstract", "Abstract", "none"),
                    OpeningField("keywords", "Keywords", "run-in", separator=": "),
                ),
            )
    return changes


def _publisher_form(cls: str) -> str:
    """'mdpi' or 'frontiers' for those publishers' own classes, else ""."""
    name = cls.rsplit("/", 1)[-1].lower()
    if name == "mdpi":
        return "mdpi"
    return "frontiers" if name.startswith("frontiersin") else ""


# Sciribe's numbered authors (\\author{A\\inst{1}\\email{…} \\and …}, \\institute{P \\and Q})
# read into the pieces a publisher's class wants: the names with their numbers, the
# names alone, the first author, the emails and the numbered affiliations.
_NUMBERED_GLUE = r"""% Sciribe's numbered authors given to the class's own commands
\makeatletter
\newcounter{scplace}
\def\screadauthors#1{%
  {\def\and{\unskip, }\def\inst##1{\textsuperscript{##1}}\def\email##1{}%
    \protected@xdef\scnamesmarked{#1}}%
  {\def\and{\unskip, }\def\inst##1{}\def\email##1{}\protected@xdef\scnames{#1}}%
  \gdef\scemails{}\setbox0\hbox{\def\and{}\def\inst##1{}%
    \def\email##1{\ifx\scemails\@empty\gdef\scemails{##1}\else
    \g@addto@macro\scemails{; ##1}\fi}#1}%
  \scfirst#1\and\@nil}
\def\scfirst#1\and#2\@nil{{\def\inst##1{}\def\email##1{}\protected@xdef\scfirstname{#1}}%
  \if\relax\detokenize{#2}\relax\gdef\scetal{}\else\gdef\scetal{ et~al.}\fi}
\def\scplaces#1#2{\setcounter{scplace}{0}\gdef\scaddr{}\scplacenext{#1}#2\and\@nil}
\def\scplacenext#1#2\and#3\@nil{\stepcounter{scplace}%
  \protected@xdef\scaddr{\scaddr\ifnum\value{scplace}>1 \protect\\\fi
    \protect\textsuperscript{\arabic{scplace}}#1\ignorespaces#2}%
  \if\relax\detokenize{#3}\relax\else\scplacenext{#1}#3\@nil\fi}
\makeatother
"""
# MDPI's mdpi.cls: \\Title, \\Author, \\AuthorNames, \\address, \\corres; its title printed
# where Sciribe puts it (\\scmdpititle), not before the document as the class does.
_MDPI_GLUE = r"""\makeatletter
\renewcommand{\title}[1]{\Title{#1}}
\renewcommand{\author}[1]{\screadauthors{#1}%
  \Author{\scnamesmarked}\AuthorNames{\scnames}%
  \ifx\scemails\@empty\else\corres{Correspondence: \scemails}\fi}
\providecommand{\institute}[1]{\scplaces{\quad}{#1}\address{\scaddr}}
\AtEndPreamble{\let\scmdpimaketitle\maketitle\let\scmdpimaketitlen\maketitlen
  \let\scmdpiabstractkeywords\abstractkeywords
  \let\maketitle\relax\let\maketitlen\relax\let\abstractkeywords\relax}
\newcommand{\scmdpititle}{\scmdpimaketitle\scmdpimaketitlen\scmdpiabstractkeywords}
\makeatother
"""
# Frontiers' classes: \\Authors, \\Address, \\firstAuthorLast, \\corrAuthor, \\corrEmail.
_FRONTIERS_GLUE = r"""% The class's Times and Helvetica (ptm, phv) need T1 under XeTeX
\ifdefined\XeTeXrevision\usepackage[T1]{fontenc}\fi
\makeatletter
\gdef\Authors{}\gdef\Address{}\gdef\firstAuthorLast{}\gdef\corrAuthor{}\gdef\corrEmail{}
\NewCommandCopy{\scclassauthor}{\author}
\renewcommand{\author}[1]{\screadauthors{#1}%
  \global\let\Authors\scnamesmarked\xdef\firstAuthorLast{\scfirstname\scetal}%
  \global\let\corrAuthor\scfirstname\global\let\corrEmail\scemails
  \scclassauthor[\firstAuthorLast]{\Authors}\address{}\correspondance{}\extraAuth{}}
\providecommand{\institute}[1]{\scplaces{}{#1}\global\let\Address\scaddr}
\makeatother
"""


# The separate authors' affiliation and email as the class takes them, if it does.
_SEPARATE_GLUE = r"""\makeatletter
\providecommand{\scplace}[1]{\@ifundefined{affiliation}%
  {\@ifundefined{affil}{}{\affil{#1}}}{\affiliation{#1}}}
\providecommand{\scemail}[1]{\@ifundefined{email}{}{\email{#1}}}
\makeatother
"""


# The title with its short form too, as the sample writes it (OUP's class needs one).
_SHORT_TITLE = r"""\NewCommandCopy{\scclasstitle}{\title}
\RenewDocumentCommand{\title}{m}{\scclasstitle[#1]{#1}}
"""


# The abstract environment Sciribe writes, given to a class's \\abstract{…} command.
_ABSTRACT_COMMAND = r"""\NewCommandCopy{\scclassabstract}{\abstract}
\def\scabstractgive{\expandafter\scclassabstract\expandafter{\scabstracttext}}
\RenewDocumentEnvironment{abstract}{+b}%
  {\gdef\scabstracttext{#1}\aftergroup\scabstractgive}{}
"""


def _form_changes(changes: dict[str, Any], base: Template, form: dict) -> dict[str, Any]:
    """A simpler form the sample paper compiled in (services/template_trial.py)."""
    out: dict[str, Any] = {}
    fields = changes.get("opening_fields", base.opening_fields)
    if form.get("opening") == "before":
        out["maketitle_after"] = FIELD_ORDER_KEYS
    if form.get("maketitle") == "none":
        out["maketitle_command"] = ""
    if form.get("keywords") == "own":
        out["keywords_command"] = ""
        out["keywords_environment"] = "sckeywords"
        preamble = changes.get("preamble", base.preamble)
        if "{sckeywords}" not in preamble:
            out["preamble"] = (
                preamble.rstrip("\n")
                + "\n\\newenvironment{sckeywords}{\\par\\small\\noindent\\ignorespaces}{\\par}\n"
            )
        fields = tuple(
            replace(f, label="run-in", separator=": ") if f.key == "keywords" else f for f in fields
        )
    if form.get("authors") == "separate":
        out["author_style"] = "separate"
        out["author_details"] = ("email", "affiliations")
        preamble = out.get("preamble", changes.get("preamble", base.preamble))
        out["preamble"] = preamble.rstrip("\n") + "\n" + _SEPARATE_GLUE
    elif form.get("authors") == "elsevier":
        out["author_style"] = "elsevier"
        out["author_details"] = ("email", "orcid", "affiliations")
    elif form.get("authors") == "names":
        out["author_style"] = "blocks"
        out["author_details"] = ()
        out["author_details_start"] = ()
    out["opening_fields"] = fields
    return out


# Elsevier's newer classes, written as elsarticle's authors are; the title as its
# samples write it, \title[mode = title]{…}.
_CAS = ("cas-dc", "cas-sc")
_CAS_TITLE = r"""\NewCommandCopy{\sccastitle}{\title}
\RenewDocumentCommand{\title}{m}{\sccastitle[mode = title]{#1}}
"""


def _related(base: Template, cls: str) -> bool:
    """The built-in writes the class's commands: the same class, or Elsevier's."""
    return base.class_name == cls or (base.class_name == "elsarticle" and cls in _CAS)


def _title_columns(latex: dict) -> bool:
    """The class turns to two columns at its title; templates saved before it was
    measured are checked again."""
    m = latex.get("measured") or {}
    if "title_columns" in m:
        return bool(m["title_columns"])
    from sciribe.core.template_import.measure import title_two_columns

    return m.get("columns") == 1 and title_two_columns(latex)


def custom_extras(data: dict) -> dict[str, Any]:
    """What a template made from a file carries besides its values (steps 7h–7l),
    checked: the file's name, the values guessed, the venue, a citation style, and a
    LaTeX class with its files. Anything else is dropped."""
    out: dict[str, Any] = {}
    if isinstance(data.get("source"), str):
        out["source"] = data["source"][:200]
    if isinstance(data.get("venue"), str) and data["venue"].strip():
        out["venue"] = data["venue"][:200]
    if isinstance(data.get("guessed"), list):
        out["guessed"] = [g for g in data["guessed"] if isinstance(g, str)][:100]
    if isinstance(data.get("csl_style"), str) and re.fullmatch(
        r"[a-z0-9-]{1,100}", data["csl_style"]
    ):
        out["csl_style"] = data["csl_style"]
    limits = data.get("limits")
    if isinstance(limits, dict):
        out["limits"] = {
            k: v
            for k, v in limits.items()
            if k in ("abstract_words", "max_keywords")
            and isinstance(v, int)
            and not isinstance(v, bool)
            and 0 < v <= 5000
        }
    latex = data.get("latex")
    if isinstance(latex, dict) and isinstance(latex.get("class"), str):
        if CLASS_NAME.fullmatch(latex["class"]):
            out["latex"] = _clean_latex(latex)
    return out


def _safe_name(name: Any) -> bool:
    if not isinstance(name, str) or not name or len(name) > 200 or name.startswith("/"):
        return False
    parts = name.split("/")
    return ".." not in parts and "" not in parts and "\\" not in name


def _clean_latex(latex: dict) -> dict[str, Any]:
    out: dict[str, Any] = {"class": latex["class"]}
    options = latex.get("options")
    for key in ("all_options",):
        given = latex.get(key)
        if isinstance(given, list):
            out[key] = [o for o in given if isinstance(o, str) and len(o) < 80][:40]
    out["options"] = (
        [o for o in options if isinstance(o, str) and CLASS_OPTION.fullmatch(o)]
        if isinstance(options, list)
        else []
    )
    out["preamble"] = latex["preamble"][:200_000] if isinstance(latex.get("preamble"), str) else ""
    if isinstance(latex.get("sample_title"), str):
        out["sample_title"] = latex["sample_title"][:200]
    for flag in ("title_short", "abstract_command", "class_bst"):
        if latex.get(flag) is True:
            out[flag] = True
    if isinstance(latex.get("setup"), str) and latex["setup"].strip():
        out["setup"] = latex["setup"][:20_000]
    for key in ("files", "binary"):
        files = latex.get(key)
        out[key] = (
            {n: t for n, t in files.items() if _safe_name(n) and isinstance(t, str)}
            if isinstance(files, dict)
            else {}
        )
    form = latex.get("keywords")
    if isinstance(form, list) and len(form) == 2 and form[0] in ("env", "command"):
        if isinstance(form[1], str) and re.fullmatch(r"[A-Za-z]{1,40}", form[1]):
            out["keywords"] = form
    out["compiler"] = (
        latex.get("compiler") if latex.get("compiler") in ("tectonic", "latexmk") else "tectonic"
    )
    bst = latex.get("bst")
    if isinstance(bst, str) and re.fullmatch(r"[A-Za-z0-9_./-]{1,80}", bst) and ".." not in bst:
        out["bst"] = bst
    form = latex.get("form")
    if isinstance(form, dict):
        allowed = {
            "opening": ("before",),
            "maketitle": ("none",),
            "keywords": ("own",),
            "authors": ("separate", "elsevier", "names"),
        }
        kept = {k: v for k, v in form.items() if v in allowed.get(k, ())}
        if kept:
            out["form"] = kept
    measured = latex.get("measured")
    if isinstance(measured, dict):
        out["measured"] = {
            k: v
            for k, v in measured.items()
            if isinstance(k, str)
            and (
                isinstance(v, (int, float, str, bool))
                or (isinstance(v, list) and all(isinstance(x, (int, float)) for x in v))
            )
        }
    return out


def paper_template(document: Any) -> Template:
    """The template the paper is on, before its own values: a saved one from the copy
    the paper carries, else the built-in."""
    data = getattr(document, "template_custom", None)
    if data and data.get("key") == document.template:
        return custom_template(data)
    return get_template(document.template)


def class_template(document: Any) -> Template:
    """The built-in the paper's template is made from (with what a file brought, steps
    7h–7l): how its class prints things, so the LaTeX for every value that differs from
    it is written (override_lines)."""
    t = paper_template(document)
    return custom_base(document.template_custom) if t.custom else t


def template_for(document: Any) -> Template:
    """The paper's template: its template with the paper's own values."""
    return with_values(paper_template(document), getattr(document, "template_values", {}))


def caption_lines(template: Template) -> list[str]:
    """The caption package set to the paper's captions (step 7a-2b-2), from the class's
    own look (`caption_setup`): checked by compiling with IEEEtran."""
    every, figures, tables = template.caption_setup
    options = f"[{template.caption_options}]" if template.caption_options else ""
    figure = [f"labelsep={CAPTION_SEPARATORS[template.figure_separator]}", figures]
    table = [
        f"labelsep={CAPTION_SEPARATORS[template.table_separator]}",
        f"textfont={'sc' if template.table_caption_caps else 'normalfont'}",
        tables,
    ]
    lines = [f"\\usepackage{options}{{caption}}"]
    if every:
        lines.append(f"\\captionsetup{{{every}}}")
    lines += [
        f"\\captionsetup[figure]{{{','.join(o for o in figure if o)}}}",
        f"\\captionsetup[table]{{{','.join(o for o in table if o)}}}",
    ]
    return lines
