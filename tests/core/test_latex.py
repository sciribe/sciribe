from sciribe.core.document.model import Block, Change, Document, ListItem, Span
from sciribe.core.document.sample import sample_document
from sciribe.core.latex.parser import parse_chunk, split_chunks, split_source
from sciribe.core.latex.sync import LatexSync
from sciribe.core.latex.writer import block_to_latex, escape, inline, write_document


def test_escape_and_parse_round_trip() -> None:
    text = r"50% of A&B cost $3 for x_1 {set} ~ ^ \ #1"
    block = parse_chunk(escape(text))
    assert block.type == "paragraph"
    assert block.text == text


def test_headings_and_formatting() -> None:
    doc = Document(
        [
            Block("heading", [Span("Results")], level=2),
            Block("paragraph", [Span("very ", bold=True), Span("good", bold=True, italic=True)]),
        ]
    )
    body = write_document(doc).body
    assert "\\subsection{Results}" in body
    blocks = [parse_chunk(c) for c in split_chunks(body)]
    assert blocks[0].type == "heading" and blocks[0].level == 2
    assert blocks[1].spans == [Span("very ", bold=True), Span("good", bold=True, italic=True)]


def test_pending_changes_are_written_as_accepted() -> None:
    block = Block(
        "paragraph",
        [
            Span("old ", change=Change("deletion", "c", "AI")),
            Span("new", change=Change("insertion", "c", "AI")),
        ],
    )
    assert write_document(Document([block])).body == "new"


def test_unknown_latex_becomes_a_latex_block() -> None:
    assert parse_chunk(r"Energy is {\small big}.").type == "latex"
    assert parse_chunk(r"Text \begin{tabular}{c}a\end{tabular} more").type == "latex"
    assert parse_chunk(r"Energy is $$E$$ here.").type == "latex"
    assert parse_chunk(r"x^2 in text").type == "latex"
    assert parse_chunk(r"See \section{A}").type == "latex"
    assert parse_chunk("% only a comment").type == "latex"


def _pieces(text: str) -> list[tuple[str, bool]]:
    block = parse_chunk(text)
    assert block.type == "paragraph", block.source
    return [(s.text, s.latex) for s in block.spans]


def test_commands_and_inline_maths_in_text_are_pieces() -> None:
    assert _pieces(r"a good day~\cite{smith} for swimming.") == [
        ("a good day\u00a0", False),
        (r"\cite{smith}", True),
        (" for swimming.", False),
    ]
    assert _pieces(r"see \cite[p.~3]{a,b} and Fig.~\ref{fig:x}") == [
        ("see ", False),
        (r"\cite[p.~3]{a,b}", True),
        (" and ", False),
        (r"Fig.~\ref{fig:x}", True),  # a cross-reference with its name (Phase 5 step 2a)
    ]
    assert _pieces(r"Energy is $E=mc^2$ or \(a+b\).") == [
        ("Energy is ", False),
        ("$E=mc^2$", True),
        (" or ", False),
        (r"\(a+b\)", True),
        (".", False),
    ]
    # Two pieces side by side stay two.
    assert _pieces(r"x $a$$b$") == [("x ", False), ("$a$", True), ("$b$", True)]
    block = parse_chunk(r"a \textbf{bold \cite{n}} b")
    assert [(s.text, s.latex, s.bold) for s in block.spans] == [
        ("a ", False, False),
        ("bold ", False, True),
        (r"\cite{n}", True, True),
        (" b", False, False),
    ]


def test_pieces_are_written_as_they_are() -> None:
    for text in [
        r"a good day~\cite{smith} for swimming.",
        r"Energy is $E=mc^2$ or \(a+b\).",
        r"x \, y and 50\% of \url{http://a.b/c_d}",
    ]:
        assert inline(parse_chunk(text).spans) == text
    # A command without arguments can't join the text after it.
    assert inline([Span(r"\today", latex=True), Span("is")]) == r"\today{}is"


def test_a_heading_and_the_title_may_hold_pieces() -> None:
    heading = parse_chunk(r"\section{Results on $x$}")
    assert heading.type == "heading" and heading.spans[-1].latex
    assert parse_chunk(r"\begin{IEEEkeywords}a, \cite{b}\end{IEEEkeywords}").type == "latex"


def test_heading_on_its_own_line_is_split_and_environments_stay_whole() -> None:
    body = "\\section{A}\nText\n\n\\begin{figure}\nx\n\ny\n\\end{figure}"
    assert split_chunks(body) == ["\\section{A}", "Text", "\\begin{figure}\nx\n\ny\n\\end{figure}"]


def _doc_with_pending_change() -> Document:
    return Document(
        [
            Block("paragraph", [Span("First.")], id="a"),
            Block("paragraph", [Span("Second", change=Change("insertion", "c1", "AI"))], id="b"),
        ]
    )


def test_sync_keeps_unchanged_blocks_with_their_changes() -> None:
    doc = _doc_with_pending_change()
    sync = LatexSync()
    source = sync.render(doc).text.replace("First.", "First, edited.")
    result = sync.apply(doc, source)
    assert result.ok and result.changed_blocks == 1
    assert [b.id for b in doc.blocks] == ["a", "b"]
    assert doc.blocks[0].text == "First, edited."
    assert doc.blocks[1].spans[0].change is not None  # untouched block keeps its tracked change


def test_sync_keeps_the_users_own_latex() -> None:
    doc = Document([Block("paragraph", [Span("Hello")], id="a")])
    sync = LatexSync()
    source = sync.render(doc).text.replace("Hello", "Hello % my note\nworld")
    sync.apply(doc, source)
    assert doc.blocks[0].text == "Hello world"
    assert "% my note" in sync.render(doc).text


def test_sync_rejects_source_without_document_body() -> None:
    assert not LatexSync().apply(Document(), "no body").ok


def test_custom_preamble_is_kept() -> None:
    doc = Document([Block("paragraph", [Span("x")])])
    sync = LatexSync()
    source = sync.render(doc).text.replace(
        "\\begin{document}", "\\usepackage{amsmath}\n\\begin{document}"
    )
    sync.apply(doc, source)
    assert doc.preamble is not None and "amsmath" in doc.preamble


def test_colour_and_highlight_round_trip() -> None:
    spans = [
        Span("plain "),
        Span("blue", color="blue"),
        Span(" marked", highlight="yellow", bold=True),
        Span(" both", color="red", highlight="pink", italic=True),
    ]
    source = write_document(Document([Block("paragraph", spans)])).text
    assert "\\textcolor{scTextBlue}{blue}" in source
    assert "\\schl{scHlYellow}{\\textbf{ marked}}" in source
    assert "\\usepackage{soul}" in source
    _, body = split_source(source)
    assert parse_chunk(split_chunks(body)[0]).spans == spans


def test_unknown_colour_becomes_latex_block() -> None:
    assert parse_chunk("\\textcolor{magenta}{x}").type == "latex"


def test_language_sets_hyphenation_and_keeps_preamble_generated() -> None:
    doc = Document([Block("paragraph", [Span("Hei")])], language="nb-NO")
    sync = LatexSync()
    source = sync.render(doc).text
    assert "\\usepackage[shorthands=off,norsk]{babel}" in source
    assert sync.apply(doc, source.replace("Hei", "Hallo")).ok
    assert doc.preamble is None  # still the generated preamble, so a language change applies


def test_chunk_lines_point_at_each_block() -> None:
    doc = sample_document()
    source = write_document(doc)
    lines = source.text.split("\n")
    for (block_id, first, last), (chunk_id, chunk) in zip(
        source.chunk_lines(), source.chunks, strict=True
    ):
        assert block_id == chunk_id
        assert "\n".join(lines[first - 1 : last]) == chunk


def _nested_list() -> list[ListItem]:
    return [
        ListItem([Span("first")], 0, False),
        ListItem([Span("step", bold=True)], 1, True),
        ListItem([Span("another step")], 1, True),
        ListItem([Span("aside")], 1, False),
        ListItem([Span("second 50%")], 0, False),
        ListItem([Span("deep")], 1, False),
    ]


def test_list_round_trip_through_latex() -> None:
    source = write_document(Document([Block("list", items=_nested_list())])).text
    assert "\\begin{enumerate}" in source and "\\item \\textbf{step}" in source
    _, body = split_source(source)
    (chunk,) = split_chunks(body)
    block = parse_chunk(chunk)
    assert block.type == "list" and block.items == _nested_list()


def test_list_with_unknown_content_becomes_latex_block() -> None:
    assert parse_chunk("\\begin{itemize}\n\\item[a] x\n\\end{itemize}").type == "latex"
    assert parse_chunk("\\begin{itemize}\nstray\n\\item x\n\\end{itemize}").type == "latex"


def test_manual_alignment_round_trip() -> None:
    doc = Document(
        [
            Block("paragraph", [Span("centred")], align="center"),
            Block("list", items=_nested_list(), align="right"),
            Block("heading", [Span("Results")], level=1),
            Block("paragraph", [Span("follows the template")]),
        ]
    )
    source = write_document(doc).text
    assert "\\sccenter{centred}" in source and "\\scright{\n\\begin{itemize}" in source
    _, body = split_source(source)
    blocks = [parse_chunk(c) for c in split_chunks(body)]
    assert [(b.type, b.align) for b in blocks] == [
        ("paragraph", "center"),
        ("list", "right"),
        ("heading", None),
        ("paragraph", None),
    ]
    assert blocks[1].items == _nested_list()


def test_aligned_heading_is_not_understood() -> None:
    assert parse_chunk("\\sccenter{\\section{Intro}}").type == "latex"


def test_empty_paragraphs_and_page_breaks() -> None:
    doc = Document(
        [
            Block("paragraph", [Span("a")]),
            Block("paragraph"),
            Block("paragraph", [Span("  ")]),
            Block("pagebreak"),
            Block("paragraph", [Span("b")]),
            Block("paragraph"),  # trailing empty paragraphs are left out
            Block("paragraph"),
        ]
    )
    source = write_document(doc).text
    _, body = split_source(source)
    chunks = split_chunks(body)
    assert chunks == ["a", "\\scblank", "\\scblank", "\\clearpage", "b"]
    assert [parse_chunk(c).type for c in chunks] == [
        "paragraph",
        "paragraph",
        "paragraph",
        "pagebreak",
        "paragraph",
    ]
    assert parse_chunk("\\scblank").spans == []


def test_line_breaks() -> None:
    bold = Span("bold\nline", bold=True)
    assert inline([Span("one\ntwo")]) == "one\\\\\ntwo"
    assert inline([bold]) == "\\textbf{bold}\\\\\n\\textbf{line}"  # never inside \textbf
    assert inline([Span("\na\n\nb\n")]) == (
        "\\mbox{}\\\\\na\\\\\n\\mbox{}\\\\\nb\\\\\n\\mbox{}"  # empty lines are \mbox{}
    )
    assert inline([Span("a\n[1]")]) == "a\\\\{}\n[1]"  # not read as \\[length]
    for text in ["one\ntwo", "\na\n\nb\n", "a\n[1]", "a\n*b"]:
        assert parse_chunk(inline([Span(text)])).spans == [Span(text)]
    # The break itself comes back unformatted, between the bold pieces.
    assert parse_chunk(inline([bold])).spans == [
        Span("bold", bold=True),
        Span("\n"),
        Span("line", bold=True),
    ]
    assert parse_chunk("one \\\\ two").spans == [Span("one\ntwo")]
    assert parse_chunk("a\\\\[2pt] b").type == "latex"
    assert parse_chunk("a\\\\* b").type == "latex"


def test_line_breaks_in_lists_and_headings() -> None:
    doc = Document(
        [
            Block("heading", [Span("Two\nlines")], level=1),
            Block("list", items=[ListItem([Span("x\ny")])]),
        ]
    )
    source = write_document(doc).text
    assert "\\section{Two lines}" in source and "\\item x\\\\\n" in source
    _, body = split_source(source)
    blocks = [parse_chunk(c) for c in split_chunks(body)]
    assert blocks[1].items == [ListItem([Span("x\ny")])]
    assert parse_chunk("\\section{A\\\\B}").type == "latex"  # the user's own \\ stays


def test_leading_space_of_coloured_text_is_kept() -> None:
    # \color would swallow a space at the start of \textcolor's text.
    assert inline([Span("a"), Span(" b", color="blue")]) == "a \\textcolor{scTextBlue}{b}"


def test_underline_subscript_superscript_round_trip():
    from sciribe.core.document.model import Block, Span
    from sciribe.core.latex.parser import parse_chunk
    from sciribe.core.latex.writer import block_to_latex

    spans = [
        Span("H"),
        Span("2", script="sub"),
        Span("O and x"),
        Span("2", script="super", bold=True),
        Span(" under", underline=True),
        Span("lined", underline=True, highlight="yellow"),
    ]
    latex = block_to_latex(Block(type="paragraph", spans=spans))
    assert "\\textsubscript{2}" in latex and "\\textbf{\\textsuperscript{2}}" in latex
    assert "\\uline{ under}" in latex
    assert "\\underline{lined}" in latex  # inside a highlight, which ulem can't enter
    assert parse_chunk(latex).spans == spans


def test_strikethrough_round_trip() -> None:
    plain = [Span("a "), Span("gone text", strike=True), Span(" b")]
    latex = block_to_latex(Block("paragraph", plain))
    assert latex == "a \\sout{gone text} b"
    assert parse_chunk(latex).spans == plain
    # In a highlight soul can't hold a strike: each word is \schlst, the spaces
    # between them are highlighted only (lines break there), and read back struck.
    marked = [
        Span("a ", highlight="yellow"),
        Span("gone text", strike=True, highlight="yellow", bold=True, color="red"),
        Span(" b", highlight="yellow"),
    ]
    latex = block_to_latex(Block("paragraph", marked))
    assert "\\schlst{scHlYellow}{\\textbf{gone}}\\schl{scHlYellow}{ }" in latex
    assert parse_chunk(latex).spans == marked


def test_quotation_round_trip() -> None:
    quote = Block("quote", paragraphs=[[Span("As "), Span("Smith", italic=True)], [], [Span("x")]])
    source = block_to_latex(quote)
    assert source == "\\begin{quote}\nAs \\emph{Smith}\n\n\\scblank\n\nx\n\\end{quote}"
    assert split_chunks(source) == [source]  # blank lines inside stay one chunk
    block = parse_chunk(source)
    assert block.type == "quote" and block.paragraphs == quote.paragraphs


def test_quotation_environment_is_read_and_nested_environments_are_kept() -> None:
    assert parse_chunk("\\begin{quotation}\nSaid.\n\\end{quotation}").type == "quote"
    nested = "\\begin{quote}\n\\begin{itemize}\n\\item a\n\\end{itemize}\n\\end{quote}"
    assert parse_chunk(nested).type == "latex"


def test_sync_edits_a_quotation() -> None:
    doc = Document([Block("quote", paragraphs=[[Span("Old words.")]], id="q")])
    sync = LatexSync()
    result = sync.apply(doc, sync.render(doc).text.replace("Old", "New"))
    assert result.ok and result.changed_blocks == 1
    assert doc.blocks[0].type == "quote" and doc.blocks[0].text == "New words."


# Opening fields (PLAN.md §2.2.2) ------------------------------------------------


def test_title_and_abstract_round_trip() -> None:
    title = Block("title", [Span("A "), Span("study", italic=True)])
    assert block_to_latex(title) == "\\title{A \\emph{study}}"
    assert parse_chunk(block_to_latex(title)).spans == title.spans
    abstract = Block("abstract", paragraphs=[[Span("One.")], [Span("Two.")], []])
    source = block_to_latex(abstract)
    assert source == "\\begin{abstract}\nOne.\n\nTwo.\n\\end{abstract}"  # no empty end
    assert split_chunks(source) == [source]
    block = parse_chunk(source)
    assert block.type == "abstract" and block.paragraphs == abstract.paragraphs[:2]
    assert parse_chunk("\\title{X} and more").type == "latex"


def test_empty_fields_write_nothing() -> None:
    doc = Document(
        [Block("title"), Block("abstract", paragraphs=[[]]), Block("paragraph", [Span("Body")])]
    )
    source = write_document(doc)
    assert [chunk for _, chunk in source.chunks] == ["Body"]
    assert "\\maketitle" not in source.text


def test_sync_keeps_empty_fields_and_reads_new_ones() -> None:
    doc = Document(
        [
            Block("title", id="t"),
            Block("abstract", paragraphs=[[]], id="a"),
            Block("paragraph", [Span("Body")], id="p"),
        ]
    )
    sync = LatexSync()
    text = sync.render(doc).text.replace("Body", "\\title{New}\n\\maketitle\n\nBody")
    assert sync.apply(doc, text).ok
    assert [b.type for b in doc.blocks] == ["title", "abstract", "paragraph"]
    assert doc.blocks[0].text == "New"
    assert doc.blocks[1].id == "a"  # the empty abstract stays, not shown in the LaTeX


def test_sync_keeps_a_misplaced_title_as_latex() -> None:
    doc = Document([Block("paragraph", [Span("Body")])])
    sync = LatexSync()
    text = sync.render(doc).text.replace("Body", "Body\n\n\\title{Late}")
    assert sync.apply(doc, text).ok
    assert [b.type for b in doc.blocks] == ["paragraph", "latex"]
    assert doc.blocks[1].source == "\\title{Late}"


def test_abstract_label_is_text_the_user_can_change() -> None:
    label = Span("Abstract—", label=True)
    abstract = Block("abstract", paragraphs=[[label, Span("We study.")]])
    source = block_to_latex(abstract)
    assert source == "\\begin{abstract}\n\\sclabel{Abstract—}We study.\n\\end{abstract}"
    assert parse_chunk(source).paragraphs == abstract.paragraphs
    # Only the label: the field is empty and writes nothing.
    assert block_to_latex(Block("abstract", paragraphs=[[label]])) == ""
    # Retyped or deleted labels are written as they are.
    assert "\\sclabel{Summary: }" in block_to_latex(
        Block("abstract", paragraphs=[[Span("Summary: ", label=True), Span("x")]])
    )


def test_keywords_round_trip() -> None:
    label = Span("Index Terms—", label=True)
    block = Block("keywords", [label], keywords=["language models", "a_b"])
    source = block_to_latex(block)
    assert source == (
        "\\begin{IEEEkeywords}\n\\sclabel{Index Terms—}language models, a\\_b\n\\end{IEEEkeywords}"
    )
    back = parse_chunk(source)
    assert back.type == "keywords" and back.spans == [label] and back.keywords == block.keywords
    assert block_to_latex(Block("keywords", [label])) == ""  # no terms: nothing
    # IEEE's own sample ends with a full stop; formatted terms stay LaTeX.
    assert parse_chunk("\\begin{IEEEkeywords}a, b.\\end{IEEEkeywords}").keywords == ["a", "b"]
    assert parse_chunk("\\begin{IEEEkeywords}\\textbf{a}\\end{IEEEkeywords}").type == "latex"


def _authors() -> Block:
    from sciribe.core.document.model import Affiliation, Author

    uis = Affiliation("a1", "Dept. of Computing", "University of Stavanger", "Stavanger", "Norway")
    return Block(
        "authors",
        authors=[
            Author(
                "Ada Lovelace",
                email="ada@example.org",
                orcid="0000-0002-1825-0097",
                affiliations=["a1"],
            ),
            Author("Alan Turing", email=None, affiliations=["a1"]),
            Author(""),  # a nameless author writes nothing
        ],
        affiliations=[uis],
        id="au",
    )


def test_authors_in_ieee_conference_format() -> None:
    source = block_to_latex(_authors())
    assert source.startswith("\\author{\n\\IEEEauthorblockN{Ada Lovelace\\,\\orcidlink{")
    assert "\\textit{Dept. of Computing} \\\\\n\\textit{University of Stavanger}" in source
    assert "Stavanger, Norway \\\\\nada@example.org}" in source
    assert source.count("\\and") == 1 and source.endswith("\n}")
    assert block_to_latex(Block("authors")) == ""


def test_maketitle_follows_the_title_or_the_authors() -> None:
    body = Block("paragraph", [Span("Body")])
    both = write_document(Document([Block("title", [Span("T")]), _authors(), body]))
    assert both.body.count("\\maketitle") == 1
    assert both.chunks[1][1].endswith("}\n\\maketitle") and "\\maketitle" not in both.chunks[0][1]
    alone = write_document(Document([Block("title", [Span("T")]), Block("authors"), body]))
    assert alone.chunks[0][1] == "\\title{T}\n\\maketitle"
    assert "orcidlink" in both.preamble and "orcidlink" not in alone.preamble


def test_authors_edited_in_latex_are_kept_as_written_with_the_form_data() -> None:
    doc = Document(
        [Block("title", [Span("T")], id="t"), _authors(), Block("paragraph", [Span("x")])]
    )
    sync = LatexSync()
    # Bold in a name: the form can't write it, so the LaTeX stays as written.
    text = sync.render(doc).text.replace("Alan Turing", "\\textbf{Alan} Turing")
    assert sync.apply(doc, text).ok
    authors = doc.blocks[1]
    assert authors.type == "authors" and "\\textbf{Alan}" in authors.source
    assert [a.name for a in authors.authors][:2] == ["Ada Lovelace", "Alan Turing"]  # kept
    assert write_document(doc).chunks[1][1] == authors.source + "\n\\maketitle"


def test_authors_edited_in_latex_are_read_back_into_the_form() -> None:
    from sciribe.core.document.model import Author

    block = _authors()
    block.authors[1] = Author("Alan Turing", affiliations=["a1"], corresponding=True)
    doc = Document([Block("title", [Span("T")], id="t"), block, Block("paragraph", [Span("x")])])
    sync = LatexSync()
    text = sync.render(doc).text
    text = text.replace("Alan Turing", "A. M. Turing").replace(
        "ada@example.org", "ada@example.org "
    )
    text = text.replace("Stavanger, Norway \\\\\nada", "Oslo, Norway \\\\\nada")
    assert sync.apply(doc, text).ok
    authors = doc.blocks[1]
    assert authors.source == ""  # form data again
    ada, alan = authors.authors
    assert (ada.name, ada.email, ada.orcid) == (
        "Ada Lovelace",
        "ada@example.org",
        "0000-0002-1825-0097",
    )
    assert alan.name == "A. M. Turing"
    # Ada's affiliation moved to Oslo; Alan keeps the Stavanger one.
    assert [p.city for p in authors.affiliations] == ["Oslo", "Stavanger"]
    assert alan.affiliations == [authors.affiliations[1].id]
    assert ada.affiliations != alan.affiliations
    # The user's LaTeX stays as typed.
    assert "ada@example.org " in sync.render(doc).text


def test_authors_keep_details_the_template_does_not_print() -> None:
    from sciribe.core.document.model import Author
    from sciribe.core.latex.authors import read_authors

    old = [Author("Ada", email="", corresponding=True, funding="Grant 1")]
    read = read_authors("\\author{\\IEEEauthorblockN{Ada}}", old, [])
    assert read is not None
    (ada,), places = read
    assert ada.corresponding and ada.funding == "Grant 1" and ada.email == "" and places == []
    assert read_authors("\\author{\\IEEEauthorblockN{Ada}\\thanks{x}}", old, []) is None


def _blocks(*sources: str) -> Document:
    return Document([Block("paragraph", [Span("Text.")])] + [parse_chunk(s) for s in sources])


def test_packages_follow_the_algorithms_and_theorems_used() -> None:
    from sciribe.core.latex.writer import block_packages

    assert block_packages(_blocks()) == []
    pseudo = r"\begin{algorithm}\begin{algorithmic}[1]\State x\end{algorithmic}\end{algorithm}"
    assert block_packages(_blocks(pseudo)) == [
        r"\usepackage{algorithm}",
        r"\usepackage{algpseudocode}",
    ]
    old = r"\begin{algorithm}\begin{algorithmic}\STATE x\end{algorithmic}\end{algorithm}"
    assert block_packages(_blocks(old))[1] == r"\usepackage{algorithmic}"
    a2e = r"\begin{algorithm}\KwIn{x}$y$\;\end{algorithm}"
    assert block_packages(_blocks(a2e)) == [r"\usepackage[ruled]{algorithm2e}"]
    lines = block_packages(
        _blocks(
            r"\begin{theorem}a\end{theorem}", r"\begin{lem}b\end{lem}", r"\begin{proof}c\end{proof}"
        )
    )
    # amsthm, each kind in its style with its own counter (step 4b-1).
    assert lines[0] == r"\usepackage{amsthm}"
    plain = (
        r"\theoremstyle{plain}\@ifundefined{theorem}"
        r"{\expandafter\let\csname c@theorem\endcsname\relax\newtheorem{theorem}{Theorem}}{}"
    )
    assert plain in lines
    assert (
        r"\theoremstyle{plain}\@ifundefined{lem}"
        r"{\expandafter\let\csname c@lem\endcsname\relax\newtheorem{lem}{Lemma}}{}" in lines
    )
    assert any(line.startswith(r"\@ifundefined{proof}") for line in lines)
    # The template's shared numbering: one counter, the first kind's.
    from sciribe.core.latex.writer import _packages_for

    shared = _packages_for(r"\begin{definition}a\end{definition}\begin{lem}b\end{lem}", True)
    assert (
        r"\theoremstyle{plain}\@ifundefined{lem}"
        r"{\expandafter\let\csname c@lem\endcsname\relax\newtheorem{lem}{Lemma}}{}" in shared
    )
    assert (
        r"\theoremstyle{definition}\@ifundefined{definition}{\newtheorem{definition}[lem]{Definition}}{}"
        in shared
    )


def test_packages_added_for_blocks_do_not_make_the_preamble_the_user_s() -> None:
    doc = _blocks()
    sync = LatexSync()
    source = sync.render(doc).text
    at = source.index("Text.") + 5
    edited = source[:at] + "\n\n\\begin{theorem}\nT.\n\\end{theorem}" + source[at:]
    assert sync.apply(doc, edited).ok
    assert doc.preamble is None
    assert r"\newtheorem{theorem}{Theorem}" in write_document(doc).text


def test_the_latex_view_compiles_with_the_packages_its_blocks_need() -> None:
    from sciribe.core.latex.writer import with_block_packages

    source = write_document(_blocks()).text
    typed = source.replace("Text.", "Text.\n\n\\begin{theorem}\nT.\n\\end{theorem}")
    compiled = with_block_packages(typed)
    assert compiled.count("\n") == typed.count("\n")  # every line keeps its number
    assert "\\newtheorem{theorem}{Theorem}}{}\\makeatother\\begin{document}" in compiled
    assert with_block_packages(compiled) == compiled
    assert with_block_packages(source) == source


def test_the_ai_is_told_the_paper_s_algorithm_style() -> None:
    from sciribe.core.latex.style import latex_style

    assert "\\State" in latex_style(_blocks()) and "algorithm2e" not in latex_style(_blocks())
    a2e = r"\begin{algorithm}\KwIn{x}$y$\;\end{algorithm}"
    note = latex_style(_blocks(a2e))
    assert "algorithm2e" in note and "\\tcp" in note and "\\State" not in note
    assert "[H]" in note and "theorem, lemma" in note


def test_structures_drive_the_notes_and_the_writer() -> None:
    from sciribe.core import structures
    from sciribe.core.latex import writer

    assert writer.THEOREMS["lemma"] == "Lemma" and writer.THEOREMS["thm"] == "Theorem"
    assert structures.algorithm_packages("algorithm2e") == ["\\usepackage[ruled]{algorithm2e}"]
    latex = structures.latex_note("algorithm2e")
    assert "\\sout{…}" in latex and "\\KwIn" in latex and "lemma" in latex
    assert "named theorem, lemma" in latex and " thm," not in latex  # short names: read only
    assert "can't show images and figures, tables or charts yet" in latex
    word = structures.word_note()
    assert "**bold**" in word and "~~struck~~" in word and "\\sout" not in word


def test_results_adding_what_sciribe_lacks_or_unknown_keys_are_refused() -> None:
    from sciribe.core.structures import not_available, unknown_keys

    assert not_available("x", "x ![plot](a.png)", "word") == [
        "images: insert them yourself with Insert → Image"
    ]
    table = "| a | b |\n|---|---|\n| 1 | 2 |"
    assert not_available("x", table, "word") == ["tables: insert them yourself with Insert → Table"]
    figure = "\\begin{figure}\\includegraphics{a}\\end{figure}"
    assert not_available("", figure, "latex") == [
        "images: insert them yourself with Insert → Image"
    ]
    assert not_available(figure, figure + " more", "latex") == []  # one it already had
    paper = "\\cite{smith20} \\label{sec:intro}"
    assert unknown_keys("as \\cite{smith20} in \\ref{sec:intro}", paper) == []
    assert unknown_keys("\\cite{smith20,doe99} \\eqref{eq:new}", paper) == [
        "unknown citation keys: doe99",
        "unknown reference keys: eq:new",
    ]
    assert unknown_keys("\\label{eq:a} see \\eqref{eq:a}", paper) == []  # its own label
    assert unknown_keys("\\href{http://x}{y}", paper) == []


def test_a_word_view_result_is_compiled_as_a_paragraph_at_the_end() -> None:
    from sciribe.core.document.diff import split_pieces

    assert split_pieces("50% of $x$ see \\cite{a}.") == [
        ("50% of ", False),
        ("$x$", True),
        (" see ", False),
        ("\\cite{a}", True),
        (".", False),
    ]


def test_a_heading_edited_in_latex_keeps_its_outline_role() -> None:
    doc = Document(
        [
            Block("heading", [Span("Setup")], level=1, id="h", role="methods"),
            Block("paragraph", [Span("Text.")], id="p"),
        ]
    )
    sync = LatexSync()
    source = sync.render(doc).text.replace("Setup", "Our setup")
    assert sync.apply(doc, source).ok
    assert doc.blocks[0].text == "Our setup" and doc.blocks[0].role == "methods"


def test_the_algorithm_style_is_read_inside_algorithms_only() -> None:
    """Step 4c-1: \\; in maths (a thin space) doesn't make algpseudocode algorithm2e."""
    from sciribe.core.latex.writer import algorithm_style

    maths = "\\begin{equation}\na \\; b\n\\end{equation}\n"
    alg = (
        "\\begin{algorithm}\n\\caption{A}\n\\begin{algorithmic}[1]\n\\State x\n"
        "\\end{algorithmic}\n\\end{algorithm}"
    )
    assert algorithm_style(maths + alg) == "algpseudocode"
    assert algorithm_style(alg.replace("\\State x", "\\STATE x")) == "algorithmic"
    assert algorithm_style("\\begin{algorithm}\n\\KwIn{a}\nx\\;\n\\end{algorithm}") == "algorithm2e"
    assert algorithm_style(maths) is None


def test_references_to_algorithms_read_back_as_chips() -> None:
    """Step 4c-2: Algorithm~\\ref{…} is one piece, as a figure's reference is; the
    algorithm with its \\label after the caption stays one block."""
    block = parse_chunk("As Algorithm~\\ref{alg:gcd} shows.")
    assert [s.text for s in block.spans if s.latex] == ["Algorithm~\\ref{alg:gcd}"]
    alg = (
        "\\begin{algorithm}\n\\caption{Gcd}\\label{alg:gcd}\n\\begin{algorithmic}[1]\n"
        "\\State x\n\\end{algorithmic}\n\\end{algorithm}"
    )
    assert split_chunks(alg) == [alg]
    assert parse_chunk(alg).type == "latex" and parse_chunk(alg).source == alg
