"""The paper's own template values (PLAN.md §7.1, Phase 7 step 7a)."""

from __future__ import annotations

from dataclasses import replace

from sciribe.core.document.model import Document
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.core.latex.templates import IEEE_CONFERENCE, clean_values, template_for, with_values
from sciribe.core.latex.writer import document_preamble


def test_the_template_unchanged_writes_its_class_line():
    assert IEEE_CONFERENCE.full_preamble.startswith(
        "\\documentclass[conference,10pt,letterpaper,twocolumn]{IEEEtran}\n"
    )
    assert "texgyretermes" in IEEE_CONFERENCE.full_preamble


def test_the_paper_s_values_change_the_class_line_font_and_widths():
    t = with_values(
        IEEE_CONFERENCE, {"paper": "A4", "columns": 1, "size_pt": 11, "font": "Palatino"}
    )
    assert "[conference,11pt,a4paper,onecolumn]" in t.full_preamble
    assert "texgyrepagella" in t.full_preamble
    assert "Palatino" in t.web_font
    assert t.column_width_pt == 516.0
    assert IEEE_CONFERENCE.column_width_pt == 252.0


def test_left_aligned_body_text():
    t = with_values(IEEE_CONFERENCE, {"body_align": "left"})
    assert "\\AtBeginDocument{\\RaggedRight}" in t.full_preamble
    assert "RaggedRight}" not in IEEE_CONFERENCE.full_preamble.split("% The labels")[0]


def test_odd_or_unchanged_values_are_dropped():
    values = {"paper": "A5", "columns": 3, "size_pt": 13, "font": "Comic", "columns_x": 1}
    values |= {"body_align": "center", "page_limit": -1, "max_authors": True, "font_": 1}
    assert clean_values(IEEE_CONFERENCE, values) == {}
    assert clean_values(IEEE_CONFERENCE, {"paper": "Letter", "page_limit": 6}) == {"page_limit": 6}


def test_the_writer_uses_the_paper_s_values():
    doc = Document(template_values={"columns": 1})
    assert template_for(doc).columns == 1
    assert "onecolumn]{IEEEtran}" in document_preamble(doc)


def test_values_are_saved_and_read_back(tmp_path):
    doc = Document(template_values={"paper": "A4", "page_limit": 8})
    write(doc, tmp_path / "p.sciribe")
    assert read(tmp_path / "p.sciribe").document.template_values == {"paper": "A4", "page_limit": 8}
    write(Document(), tmp_path / "q.sciribe")
    assert read(tmp_path / "q.sciribe").document.template_values == {}


def test_et_al_colour_and_ai_values():
    t = with_values(
        IEEE_CONFERENCE,
        {"etal_after": 3, "colour_rule": "forbids", "review_words": 900},
    )
    assert 'CTLmax_names_forced_etal = "3"' in t.bibliography_control
    assert t.colour_rule == "forbids" and "set for this paper" in t.colour_policy.summary
    assert t.review_words == 900
    assert clean_values(IEEE_CONFERENCE, {"review_words": 50, "colour_rule": "red"}) == {}


def test_the_style_s_et_al_rule_for_the_paper():
    from sciribe.core.citations.styles import style_xml, with_etal

    xml = style_xml("ieee")
    assert with_etal(xml, None) == xml
    three = with_etal(xml, 3)
    assert 'et-al-min="4"' in three and 'et-al-min="7"' not in three
    apa = with_etal(style_xml("apa"), 2)
    assert 'et-al-min="3"' in apa and "et-al-use-last" not in apa
    assert 'et-al-min="21"' not in apa


def test_heading_values_write_class_overrides_only_when_changed():
    from sciribe.core.latex.templates import override_lines

    assert override_lines(IEEE_CONFERENCE, IEEE_CONFERENCE) == []
    t = with_values(IEEE_CONFERENCE, {"section_numbers": "arabic", "align_h1": "left"})
    lines = "\n".join(override_lines(t, IEEE_CONFERENCE))
    assert "\\renewcommand\\thesection{\\arabic{section}}" in lines
    assert "\\patchcmd{\\section}{\\normalfont}{\\normalfont\\raggedright}{}{}" in lines
    assert "subsection}{\\normalfont" not in lines
    assert t.heading_align == {1: "left", 2: "left", 3: "left"}
    assert clean_values(IEEE_CONFERENCE, {"align_h1": "center", "align_h2": "justify"}) == {}


def test_cross_reference_names_rewritten():
    from sciribe.core.document.xref import name_rewrite

    assert name_rewrite("Section", "Sec.")("see Section~\\ref{s:a}") == "see Sec.~\\ref{s:a}"
    assert name_rewrite("", "Eq.", "eqref")("in \\eqref{e:1}") == "in Eq.~\\eqref{e:1}"
    assert name_rewrite("Eq.", "", "eqref")("in Eq.~\\eqref{e:1}") == "in \\eqref{e:1}"
    assert name_rewrite("Table", "Tab.")("Table~\\ref{t} and Tables") == "Tab.~\\ref{t} and Tables"


def test_caption_values_write_the_caption_package_only_when_changed():
    from sciribe.core.latex.templates import override_lines

    t = with_values(IEEE_CONFERENCE, {"table_name": "Table", "table_numbers": "arabic"})
    lines = "\n".join(override_lines(t, IEEE_CONFERENCE))
    assert "\\renewcommand\\tablename{Table}" in lines
    assert "\\renewcommand\\thetable{\\arabic{table}}" in lines
    assert "caption" not in lines
    t = with_values(IEEE_CONFERENCE, {"figure_separator": ": ", "table_caption_caps": False})
    lines = "\n".join(override_lines(t, IEEE_CONFERENCE))
    assert "\\usepackage[compatibility=false]{caption}" in lines
    assert "\\captionsetup[figure]{labelsep=colon,justification=justified" in lines
    assert "\\captionsetup[table]{labelsep=newline,textfont=normalfont" in lines
    # A figure's caption is never on a line of its own; names are one word.
    bad = {"figure_separator": "\n", "table_ref_name": "the table", "section_name": "sec"}
    assert clean_values(IEEE_CONFERENCE, bad) == {}
    assert clean_values(IEEE_CONFERENCE, {"equation_ref_name": "Eq."}) == {
        "equation_ref_name": "Eq."
    }


def test_captions_written_and_read_above_or_below():
    from sciribe.core.document.model import Block, Span
    from sciribe.core.latex.parser import _parse_figure, _parse_table
    from sciribe.core.latex.writer import block_to_latex

    t = with_values(IEEE_CONFERENCE, {"figure_position": "above", "table_position": "below"})
    figure = Block("image", [Span("A plot")], asset="ab/plot.png", width=50, key="fig:p")
    latex = block_to_latex(figure, t)
    assert latex.index("\\caption") < latex.index("\\includegraphics")
    back = _parse_figure(latex, {})
    assert (back.text, back.key, back.width, back.asset) == ("A plot", "fig:p", 50, "ab/plot.png")
    cells = [[Span(x)] for x in "ab12"]
    table = Block("table", [Span("Runs")], paragraphs=cells, columns=["l", "c"], key="tab:r")
    latex = block_to_latex(table, t)
    assert latex.index("\\end{tabular}") < latex.index("\\caption")
    back = _parse_table(latex, {})
    assert back.key == "tab:r" and back.spans[0].text == "Runs"
    assert block_to_latex(back, IEEE_CONFERENCE).index("\\caption") < latex.index("tabular")


def test_kept_latex_of_a_figure_written_again_when_its_caption_moves():
    from sciribe.core.document.model import Block, Span
    from sciribe.core.latex.writer import figure_to_latex, write_document

    figure = Block("image", [Span("A plot")], asset="ab/plot.png", width=50, key="fig:p")
    doc = Document(blocks=[figure])
    kept = {figure.id: (figure.content_hash(), figure_to_latex(figure, "below"))}
    assert write_document(doc, kept).chunks[-1][1] == figure_to_latex(figure, "below")
    doc.template_values = {"figure_position": "above"}
    assert write_document(doc, kept).chunks[-1][1] == figure_to_latex(figure, "above")


def test_margins_spacing_and_the_column_gap():
    from sciribe.core.latex.templates import override_lines, template_value

    assert IEEE_CONFERENCE.margins == (16.6, 26.6, 17.3, 17.3)
    a4 = with_values(IEEE_CONFERENCE, {"paper": "A4"})
    assert a4.margins[2] == 14.4 and a4.text_width_pt == 516.0
    t = with_values(
        IEEE_CONFERENCE,
        {
            "paper": "A4",
            "margin_left": 25,
            "margin_right": 25,
            "line_stretch": 1.5,
            "column_gap": 8,
        },
    )
    assert (t.text_width_pt, t.column_sep_pt, t.column_width_pt) == (455.24, 22.76, 216.24)
    lines = "\n".join(override_lines(t, IEEE_CONFERENCE))
    assert "\\geometry{top=16.6mm,bottom=44.2mm,left=25mm,right=25mm}" in lines
    assert "\\setstretch{1.5}" in lines and "\\setlength\\columnsep{22.76pt}" in lines
    # The class's margin at the paper's own paper is no change; odd values dropped.
    assert clean_values(IEEE_CONFERENCE, {"paper": "A4", "margin_left": 14.4}) == {"paper": "A4"}
    assert clean_values(IEEE_CONFERENCE, {"margin_top": 2, "line_stretch": 3.0}) == {}
    assert template_value(IEEE_CONFERENCE, "column_gap") == 4.2


def test_opening_fields_follow_the_paper_s_values():
    from sciribe.core.document.fields import field_has_text, fields_follow
    from sciribe.core.document.model import Block, Span, field_block
    from sciribe.core.latex.writer import block_to_latex

    doc = Document(
        blocks=[
            Block("title", [Span("A paper")]),
            field_block("authors"),
            Block("abstract", paragraphs=[[Span("Abstract—", label=True), Span("Text.")]]),
            Block("keywords", [Span("Index Terms—", label=True)], keywords=["a", "b"]),
            Block("paragraph", [Span("Body.")]),
        ]
    )
    assert field_has_text(doc.blocks[3]) and not field_has_text(doc.blocks[1])
    values = {"field_keywords": False, "label_abstract": "heading"}
    t = with_values(IEEE_CONFERENCE, values)
    fields_follow(doc, IEEE_CONFERENCE, t)
    assert [b.type for b in doc.blocks] == ["title", "authors", "abstract", "paragraph"]
    assert doc.blocks[2].paragraphs[0][0] == Span("Abstract", label=True)
    assert "\\sclabelheading{Abstract}" in block_to_latex(doc.blocks[2], t)
    # Back on, renamed: an empty field with the new name; Reset gives the template's.
    u = with_values(IEEE_CONFERENCE, {"keywords_name": "Keywords", "label_abstract": "none"})
    fields_follow(doc, t, u)
    assert doc.blocks[3].type == "keywords" and doc.blocks[3].spans[0].text == "Keywords—"
    assert all(not s.label for s in doc.blocks[2].paragraphs[0])
    fields_follow(doc, u, IEEE_CONFERENCE)
    assert doc.blocks[2].paragraphs[0][0].text == "Abstract—"
    assert doc.blocks[3].spans[0].text == "Index Terms—"


def test_author_details_printed_and_started_with():
    from sciribe.core.document.model import Affiliation, Author, Block
    from sciribe.core.latex.writer import block_to_latex

    t = with_values(IEEE_CONFERENCE, {"author_details": ["email", "affiliations"]})
    assert t.author_details == ("email", "affiliations")
    assert t.author_details_start == ("email", "affiliations")
    place = Affiliation(id="a1", organisation="Uni")
    author = Author(name="Ada", email="ada@x.org", orcid="0000-0002-1825-0097", affiliations=["a1"])
    block = Block("authors", authors=[author], affiliations=[place])
    assert "orcidlink" in block_to_latex(block, IEEE_CONFERENCE)
    assert "orcidlink" not in block_to_latex(block, t)
    u = with_values(IEEE_CONFERENCE, {"author_details": ("orcid",), "author_details_start": ()})
    latex = block_to_latex(block, u)
    assert "Uni" not in latex and "ada@x.org" not in latex and "orcidlink" in latex
    # Only details the class prints; in its order.
    bad = {"author_details": ("funding",), "author_details_start": ("affiliations", "email")}
    assert clean_values(IEEE_CONFERENCE, bad) == {}


def test_the_paper_s_own_class_options():
    from sciribe.core.latex.templates import option_problem

    t = with_values(IEEE_CONFERENCE, {"extra_options": "draftcls,captionsoff"})
    assert t.full_preamble.startswith(
        "\\documentclass[conference,10pt,letterpaper,twocolumn,draftcls,captionsoff]{IEEEtran}"
    )
    for taken in ("a4paper", "11pt", "onecolumn", "conference"):
        assert option_problem(IEEE_CONFERENCE, taken)
    assert option_problem(IEEE_CONFERENCE, "two words")
    assert clean_values(IEEE_CONFERENCE, {"extra_options": "a4paper"}) == {}


def test_the_general_templates():
    """Step 7b-1: each in Letter and A4, its margins its own on both, report's chapters,
    the General author blocks read back, page numbers switched off."""
    from sciribe.core.document.model import Affiliation, Author, Block, Document, Span
    from sciribe.core.latex.authors import read_authors
    from sciribe.core.latex.parser import HEADING_COMMANDS, parse_chunk
    from sciribe.core.latex.templates import GENERAL_TEMPLATES, get_template
    from sciribe.core.latex.writer import authors_to_latex, block_to_latex, page_lines

    assert len(GENERAL_TEMPLATES) == 10
    assert {t.category for t in GENERAL_TEMPLATES} == {"General"}
    a4, letter = get_template("article-one-column-a4"), get_template("article-one-column-letter")
    assert (a4.paper, letter.paper) == ("A4", "Letter")
    assert a4.margins == (25.4, 25.4, 25.4, 25.4) == letter.margins
    assert a4.text_width_pt == 452.97 and letter.text_width_pt == 469.75
    assert with_values(a4, {"paper": "Letter"}).text_width_pt == 469.75
    assert "\\date{}" in a4.preamble and "\\date{}" not in get_template("preprint-a4").preamble
    # Every template has the four opening fields, some off (the user, 2026-12-22).
    for t in GENERAL_TEMPLATES:
        assert [f.key for f in t.all_fields] == ["title", "authors", "abstract", "keywords"]
    two = get_template("article-two-columns-letter")
    assert two.columns == 2 and "twocolumn" in two.full_preamble

    report = get_template("report-a4")
    heading = Block("heading", [Span("Intro")], level=1)
    assert block_to_latex(heading, report) == "\\chapter{Intro}"
    assert block_to_latex(replace(heading, level=2), report) == "\\section{Intro}"
    token = HEADING_COMMANDS.set(report.heading_commands)
    try:
        assert parse_chunk("\\chapter{Intro}").level == 1
        assert parse_chunk("\\section{Intro}").level == 2
    finally:
        HEADING_COMMANDS.reset(token)
    assert parse_chunk("\\section{Intro}").level == 1

    place = Affiliation("a1", "Physics", "Uni", "Oslo", "Norway")
    block = Block(
        "authors", authors=[Author(name="Ada", affiliations=["a1"])], affiliations=[place]
    )
    latex = authors_to_latex(block, a4)
    assert "\\scauthorname{Ada}" in latex and "\\scauthorplace{" in latex
    read = read_authors(latex, [], [], a4)
    assert read is not None and read[0][0].name == "Ada"

    doc = Document(template=a4.key)
    assert page_lines(doc, a4) == []  # article numbers the pages itself
    doc.pages = replace(doc.pages, numbers=False)
    assert "\\pagestyle{empty}" in "\n".join(page_lines(doc, a4))


def test_what_switching_changes():
    """Step 7b-2: only what differs, a field with text that goes in amber, the paper's
    own values named."""
    from sciribe.core.document.model import Block, Span
    from sciribe.core.document.switching import switch_changes
    from sciribe.core.latex.templates import get_template

    doc = Document(template="ieee-conference", template_values={"line_stretch": 1.5})
    doc.blocks = [Block("keywords", [Span("Index Terms—", label=True)], keywords=["a"])]
    old = template_for(doc)
    texts = [(c.text, c.warn) for c in switch_changes(old, get_template("document-a4"), doc)]
    assert ("Class: IEEEtran (conference) → article", False) in texts
    # Document offers keywords (2026-12-28): the paper's keep their text, renamed.
    assert ("Index Terms named Keywords", False) in texts
    # A template with keywords off: the paper's, with text, stay on; empty ones go.
    doc_t = get_template("document-a4")
    keywords_off = replace(
        doc_t,
        opening_fields=tuple(f for f in doc_t.opening_fields if f.key != "keywords"),
        off_fields=doc_t.off_fields + tuple(f for f in doc_t.opening_fields if f.key == "keywords"),
    )
    kept = "Index Terms stays, with its text. Document has it off. Switch it off in Opening fields"
    assert (kept, False) in [(c.text, c.warn) for c in switch_changes(old, keywords_off, doc)]
    assert ("Abstract off (it was empty)", False) in texts
    # A field the new template lacks, with text: amber.
    no_keywords = replace(
        get_template("document-a4"), opening_fields=old.opening_fields[:3], off_fields=()
    )
    lost = [(c.text, c.warn) for c in switch_changes(old, no_keywords, doc)]
    assert ("Index Terms removed, with its text", True) in lost
    assert ("Your 1 changed value dropped: line spacing", False) in texts
    assert ("Paper: Letter → A4", False) in texts
    article = switch_changes(old, get_template("article-two-columns-letter"), doc)
    assert "Index Terms named Keywords" in [c.text for c in article]
    assert not [c for c in article if c.text.startswith("Columns")]


def test_the_general_templates_required_fields():
    """Step 7b-1: which opening fields each General template needs."""
    from sciribe.core.latex.templates import get_template

    def on(key: str) -> list[str]:
        return [f.key for f in get_template(key).opening_fields]

    def required(key: str) -> list[str]:
        return [f.key for f in get_template(key).all_fields if f.required]

    every = ["title", "authors", "abstract", "keywords"]
    # As agreed with the user, 2026-12-22.
    assert (on("document-a4"), required("document-a4")) == (["title", "keywords"], ["title"])
    # Keywords only offered (2026-12-28): a + button, not in a new paper.
    assert [f.key for f in get_template("document-a4").opening_fields if f.in_new] == ["title"]
    assert (on("article-one-column-letter"), required("article-two-columns-a4")) == (
        every,
        ["title", "authors"],
    )
    assert (on("preprint-letter"), required("preprint-a4")) == (
        every,
        ["title", "authors", "abstract"],
    )
    assert (on("report-a4"), required("report-a4")) == (["title", "authors"], ["title", "authors"])
    # A field the template has off can be switched on, and reads back.
    doc = with_values(get_template("report-a4"), {"field_abstract": True})
    assert on("report-a4") != [f.key for f in doc.opening_fields]
    assert [f.key for f in doc.opening_fields] == ["title", "authors", "abstract"]


def test_ieee_journal_authors_written_and_read_back():
    """Step 7c-1: the names in a line with memberships, a footnote per author; names,
    ORCIDs and memberships edited in the LaTeX view read back into the form."""
    from sciribe.core.document.model import Affiliation, Author, Block
    from sciribe.core.latex.authors import read_authors
    from sciribe.core.latex.templates import IEEE_CONFERENCE, IEEE_JOURNAL
    from sciribe.core.latex.writer import authors_to_latex

    place = Affiliation("a1", "Physics", "Analytical University", "London", "UK")
    authors = [
        Author(
            "Ada King Lovelace", email="ada@x.org", membership="Member, IEEE", affiliations=["a1"]
        ),
        Author("Bob Smith", affiliations=["a1"]),
    ]
    block = Block("authors", authors=authors, affiliations=[place])
    latex = authors_to_latex(block, IEEE_JOURNAL)
    assert latex.startswith(
        "\\author{Ada King Lovelace,~\\IEEEmembership{Member, IEEE} and Bob Smith"
    )
    assert (
        "\\thanks{A. K. Lovelace is with Physics, Analytical University, London, UK "
        "(e-mail: ada@x.org).}" in latex
    )
    # The conference doesn't print memberships.
    assert "IEEEmembership" not in authors_to_latex(block, IEEE_CONFERENCE)
    edited = latex.replace("Member, IEEE", "Fellow, IEEE").replace("Bob Smith", "Bob Smith")
    read = read_authors(edited, authors, [place], IEEE_JOURNAL)
    assert read is not None
    assert [(a.name, a.membership, a.email) for a in read[0]] == [
        ("Ada King Lovelace", "Fellow, IEEE", "ada@x.org"),
        ("Bob Smith", None, None),
    ]
    # A footnote changed by hand: kept as written.
    assert read_authors(latex.replace("London", "Paris"), authors, [place], IEEE_JOURNAL) is None


def test_acm_authors_written_and_read_back():
    """Step 7c-2: \\author, \\orcid, an \\affiliation per place and \\email for each
    author, as acmart takes them; edited in the LaTeX view, read back into the form."""
    from sciribe.core.document.model import Affiliation, Author, Block
    from sciribe.core.latex.authors import read_authors
    from sciribe.core.latex.templates import ACM_CONFERENCE
    from sciribe.core.latex.writer import authors_to_latex

    place = Affiliation("a1", "Physics", "Analytical University", "London", "UK")
    authors = [
        Author("Ada Lovelace", email="ada@x.org", orcid="0000-0002", affiliations=["a1"]),
        Author("Bob Smith", affiliations=["a1"]),
    ]
    block = Block("authors", authors=authors, affiliations=[place])
    latex = authors_to_latex(block, ACM_CONFERENCE)
    assert latex == (
        "\\author{Ada Lovelace}\n\\orcid{0000-0002}\n"
        "\\affiliation{\\institution{Analytical University}\\department{Physics}"
        "\\city{London}\\country{UK}}\n\\email{ada@x.org}\n"
        "\\author{Bob Smith}\n"
        "\\affiliation{\\institution{Analytical University}\\department{Physics}"
        "\\city{London}\\country{UK}}"
    )
    read = read_authors(latex.replace("London", "Paris"), authors, [place], ACM_CONFERENCE)
    assert read is not None
    new_authors, places = read
    assert [(a.name, a.orcid, a.email) for a in new_authors] == [
        ("Ada Lovelace", "0000-0002", "ada@x.org"),
        ("Bob Smith", None, None),
    ]
    assert [(p.organisation, p.city) for p in places] == [("Analytical University", "Paris")]
    # Text the form can't write: kept as written.
    assert read_authors(latex + "\n\\thanks{x}", authors, [place], ACM_CONFERENCE) is None


def test_acm_writes_the_abstract_and_keywords_before_maketitle_and_reads_them_back():
    """Step 7c-2: acmart needs the abstract and \\keywords{…} before \\maketitle; its
    class line has only its own options, and amssymb (which clashes) is left out."""
    from sciribe.core.document.model import Block, Span
    from sciribe.core.latex.parser import parse_chunk
    from sciribe.core.latex.writer import write_document

    doc = Document(
        template="acm-conference",
        blocks=[
            Block("title", [Span("A Title")]),
            Block("abstract", paragraphs=[[Span("Abstract", label=True), Span("Text.")]]),
            Block("keywords", [Span("Keywords", label=True)], keywords=["one", "two"]),
            Block("paragraph", [Span("Body.")]),
        ],
    )
    preamble = document_preamble(doc)
    assert preamble.startswith("\\documentclass[sigconf,nonacm,9pt,twocolumn]{acmart}\n")
    assert "\\usepackage{amssymb}" not in preamble
    assert "fontspec" not in preamble
    chunks = [chunk for _, chunk in write_document(doc).chunks]
    assert chunks[0] == "\\title{A Title}"
    assert chunks[2] == "\\keywords{\\sclabelheading{Keywords}one, two}\n\\maketitle"
    keywords = parse_chunk(chunks[2])
    assert keywords.type == "keywords" and keywords.keywords == ["one", "two"]
    assert parse_chunk(chunks[1] + "\n\\maketitle").type == "abstract"


def test_acm_values_stay_choices_applied_after_the_class():
    """Step 7c-2: every value of an ACM template can be changed (the user: everything
    configurable); acmart takes the size and twocolumn as options, the paper through
    geometry, one column by printing the title box in it, a font through fontspec,
    and a changed line spacing passes its check."""
    from sciribe.core.latex.templates import ACM_CONFERENCE, ACM_JOURNAL, override_lines

    t = with_values(
        ACM_CONFERENCE,
        {"paper": "A4", "columns": 1, "size_pt": 11, "font": "Times", "line_stretch": 1.5},
    )
    assert t.full_preamble.startswith(
        "\\documentclass[sigconf,nonacm,11pt]{acmart}\n\\geometry{a4paper}\n"
        "\\renewcommand{\\twocolumn}[1][]{#1\\par}\n"
    )
    assert "texgyretermes" in t.full_preamble
    assert round(t.text_width_pt, 1) == round(597.50787 - 2 * 19.0 * 2.845276, 1)
    assert any("ACM@origbaselinestretch" in line for line in override_lines(t, ACM_CONFERENCE))
    # The journal's own page and Libertine are among the choices, and the defaults.
    assert clean_values(ACM_JOURNAL, {"paper": "6.75 × 10 in", "font": "Libertine"}) == {}
    two = with_values(ACM_JOURNAL, {"columns": 2})
    assert "\\twocolumn[\\box\\mktitle@bx]" in two.full_preamble


def _two_authors():
    from sciribe.core.document.model import Affiliation, Author, Block

    places = [
        Affiliation("a1", "Physics", "Analytical University", "London", "UK"),
        Affiliation("a2", "", "Engine Works", "Paris", "France"),
    ]
    authors = [
        Author("Ada Lovelace", email="ada@x.org", orcid="0000-0002", affiliations=["a1"]),
        Author("Bob Smith", email="bob@y.org", affiliations=["a1", "a2"]),
        Author("Cy Young", email="cy@z.org"),
    ]
    return Block("authors", authors=authors, affiliations=places), authors, places


def test_lncs_authors_written_and_read_back():
    """Step 7d-1: llncs's names with \\inst and \\orcidID, the running head, the
    institutes with their first authors' emails; read back into the form."""
    from sciribe.core.latex.authors import read_authors
    from sciribe.core.latex.templates import SPRINGER_LNCS
    from sciribe.core.latex.writer import authors_to_latex

    block, authors, places = _two_authors()
    latex = authors_to_latex(block, SPRINGER_LNCS)
    assert latex == (
        "\\author{Ada Lovelace\\inst{1}\\orcidID{0000-0002} \\and\nBob Smith\\inst{1,2} \\and\n"
        "Cy Young\\inst{3}}\n\\authorrunning{A. Lovelace et al.}\n"
        "\\institute{Physics, Analytical University, London, UK\\\\\n"
        "\\email{ada@x.org}, \\email{bob@y.org} \\and\nEngine Works, Paris, France \\and\n"
        "\\email{cy@z.org}}"
    )
    read = read_authors(latex.replace("Paris", "Lyon"), authors, places, SPRINGER_LNCS)
    assert read is not None
    new_authors, new_places = read
    assert [(a.name, a.email, a.orcid) for a in new_authors] == [
        ("Ada Lovelace", "ada@x.org", "0000-0002"),
        ("Bob Smith", "bob@y.org", None),
        ("Cy Young", "cy@z.org", None),  # an institute of the email alone
    ]
    assert not new_authors[2].affiliations
    assert [(p.department, p.organisation, p.city) for p in new_places] == [
        ("Physics", "Analytical University", "London"),
        ("", "Engine Works", "Lyon"),
    ]


def test_identical_places_share_a_number():
    """Two affiliations with the same text are printed once, both authors under it; read
    back as one."""
    from sciribe.core.document.model import Affiliation, Author, Block
    from sciribe.core.latex.authors import read_authors
    from sciribe.core.latex.templates import ELSEVIER, SPRINGER_LNCS
    from sciribe.core.latex.writer import authors_to_latex

    places = [Affiliation(i, "CS", "Uni", "Oslo", "Norway") for i in ("a1", "a2")]
    authors = [
        Author("Ada Lovelace", email="ada@x.org", affiliations=["a1"]),
        Author("Bob Smith", email="bob@y.org", affiliations=["a2"]),
    ]
    block = Block("authors", authors=authors, affiliations=places)
    lncs = authors_to_latex(block, SPRINGER_LNCS)
    assert "Ada Lovelace\\inst{1} \\and\nBob Smith\\inst{1}" in lncs
    assert lncs.count("Uni") == 1 and "\\email{ada@x.org}, \\email{bob@y.org}" in lncs
    els = authors_to_latex(block, ELSEVIER)
    assert els.count("\\affiliation[") == 1 and els.count("\\author[1]") == 2
    for template, latex in ((SPRINGER_LNCS, lncs), (ELSEVIER, els)):
        read = read_authors(latex, authors, places, template)
        assert read is not None
        new_authors, new_places = read
        assert len(new_places) == 1
        assert [a.affiliations for a in new_authors] == [[new_places[0].id]] * 2
        assert [a.email for a in new_authors] == ["ada@x.org", "bob@y.org"]


def test_elsevier_authors_and_frontmatter():
    """Step 7d-1: elsarticle's \\author[n], \\ead and \\affiliation[n]{key=value}, read
    back; the opening inside frontmatter; keywords separated by \\sep."""
    from sciribe.core.document.model import Block, Span
    from sciribe.core.latex.authors import read_authors
    from sciribe.core.latex.parser import parse_chunk
    from sciribe.core.latex.templates import ELSEVIER
    from sciribe.core.latex.writer import authors_to_latex, write_document

    block, authors, places = _two_authors()
    latex = authors_to_latex(block, ELSEVIER)
    assert latex.startswith("\\author[1]{Ada Lovelace\\,\\orcidlink{0000-0002}}\n\\ead{ada@x.org}")
    assert (
        "\\affiliation[1]{organization={Physics, Analytical University}, city={London}, "
        "country={UK}}" in latex
    )
    read = read_authors(latex.replace("Paris", "Lyon"), authors, places, ELSEVIER)
    assert read is not None
    assert [p.city for p in read[1]] == ["London", "Lyon"]
    assert read[1][0].department == "Physics"

    doc = Document(
        template="elsevier",
        blocks=[
            Block("title", [Span("A Title")]),
            block,
            Block("keywords", [Span("Keywords: ", label=True)], keywords=["one", "two"]),
            Block("paragraph", [Span("Body.")]),
        ],
    )
    chunks = [chunk for _, chunk in write_document(doc).chunks]
    assert chunks[0] == "\\begin{frontmatter}\n\\title{A Title}"
    assert chunks[2] == (
        "\\begin{keyword}\n\\sclabel{Keywords: }one \\sep two\n\\end{keyword}\n\\end{frontmatter}"
    )
    assert parse_chunk(chunks[0]).type == "title"
    assert parse_chunk(chunks[2]).keywords == ["one", "two"]


def test_frontmatter_does_not_hold_the_opening_in_one_chunk():
    """Step 7d-1: elsarticle's \\begin{frontmatter} … \\end{frontmatter} around the
    fields; each field still its own chunk, read back as a field."""
    from sciribe.core.latex.parser import parse_chunk, split_chunks

    body = (
        "\\begin{frontmatter}\n\\title{A}\n\n\\begin{abstract}\nText.\n\\end{abstract}\n\n"
        "\\begin{keyword}\n\\sclabel{Keywords: }one \\sep two\n\\end{keyword}\n"
        "\\end{frontmatter}\n\nBody."
    )
    chunks = split_chunks(body)
    assert [parse_chunk(c).type for c in chunks] == ["title", "abstract", "keywords", "paragraph"]


def test_springer_nature_style_authors_written_and_read_back():
    """Step 7d-2: Sciribe's own Springer Nature look: names with \\inst and \\email,
    the affiliations in \\institute (identical ones once); read back into the form."""
    from sciribe.core.latex.authors import read_authors
    from sciribe.core.latex.templates import SPRINGER_NATURE, get_template
    from sciribe.core.latex.writer import authors_to_latex

    assert get_template("springer-nature-style") is SPRINGER_NATURE
    assert SPRINGER_NATURE.class_name == "article" and SPRINGER_NATURE.note
    block, authors, places = _two_authors()
    latex = authors_to_latex(block, SPRINGER_NATURE)
    assert latex == (
        "\\author{Ada Lovelace\\inst{1}\\email{ada@x.org} \\and\n"
        "Bob Smith\\inst{1,2}\\email{bob@y.org} \\and\nCy Young\\email{cy@z.org}}\n"
        "\\institute{Physics, Analytical University, London, UK \\and\n"
        "Engine Works, Paris, France}"
    )
    read = read_authors(latex.replace("bob@y.org", "bob@w.org"), authors, places, SPRINGER_NATURE)
    assert read is not None
    new_authors, new_places = read
    assert [(a.name, a.email) for a in new_authors] == [
        ("Ada Lovelace", "ada@x.org"),
        ("Bob Smith", "bob@w.org"),
        ("Cy Young", "cy@z.org"),
    ]
    assert [a.affiliations for a in new_authors] == [["a1"], ["a1", "a2"], None]
    assert [p.id for p in new_places] == ["a1", "a2"]


def test_mdpi_style_writes_the_authors_as_nature_style_and_offers_its_spacing():
    """Step 7d-3: Sciribe's own MDPI look: the authors in the same LaTeX as Springer
    Nature-style, so a switch keeps them; MDPI's 1.165 offered beside the usual
    spacings; its keywords, separated by semicolons, read back."""
    from sciribe.core.latex.authors import read_authors
    from sciribe.core.latex.parser import parse_chunk
    from sciribe.core.latex.templates import (
        MDPI,
        SPRINGER_NATURE,
        get_template,
        line_stretches,
        valid_value,
    )
    from sciribe.core.latex.writer import authors_to_latex

    assert get_template("mdpi-style") is MDPI
    assert (MDPI.family, MDPI.class_name, MDPI.font, MDPI.paper) == (
        "MDPI",
        "article",
        "Palatino",
        "A4",
    )
    block, authors, places = _two_authors()
    latex = authors_to_latex(block, MDPI)
    assert latex == authors_to_latex(block, SPRINGER_NATURE)
    read = read_authors(latex, authors, places, MDPI)
    assert read is not None and [a.email for a in read[0]] == [
        "ada@x.org",
        "bob@y.org",
        "cy@z.org",
    ]
    assert list(line_stretches(MDPI)) == [1.0, 1.15, 1.165, 1.5, 2.0]
    assert valid_value(MDPI, "line_stretch", 1.165) and valid_value(MDPI, "line_stretch", 2.0)
    assert not valid_value(SPRINGER_NATURE, "line_stretch", 1.165)
    keywords = parse_chunk("\\begin{keywords}\n\\sclabel{Keywords: }one; two\n\\end{keywords}")
    assert keywords.keywords == ["one", "two"]
