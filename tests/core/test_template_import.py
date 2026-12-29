"""Phase 7 steps 7e–7l: the magazine look-alikes, page limits, templates made from a file
(LaTeX, Word, PDF) and the AI's reading of them."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import pytest

from sciribe.core.document.model import Document
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.core.latex.templates import (
    COMING_MAGAZINE,
    TEMPLATES,
    custom_extras,
    custom_template,
    pages_over,
)
from sciribe.core.template_import import FileProblem, extract, template_data
from sciribe.core.template_import.ai_read import apply_answer, parse_answer
from sciribe.core.template_import.latex import clean_preamble
from sciribe.core.template_import.measure import read_probe
from sciribe.services.document import DocumentService
from sciribe.services.template_library import TemplateLibrary, name_problem

CLASS = r"""\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{myjournal}
\LoadClass[twocolumn]{article}
"""
SAMPLE = r"""% Papers are limited to 8 pages.
\documentclass[a4paper,11pt,twocolumn,final]{myjournal}
\usepackage{amsmath}
\usepackage[english]{babel}
\journalname{Journal of Testing}
\title{Your Title}
\author{First Author\thanks{Uni}
  \and Second}
\begin{document}
\maketitle
\begin{abstract}At most 200 words.\end{abstract}
\keywords{one, two}
\bibliographystyle{myjournal}
\end{document}
"""


def _zip(tmp_path: Path) -> Path:
    path = tmp_path / "myjournal.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("myjournal-template/myjournal.cls", CLASS)
        zf.writestr("myjournal-template/myjournal.bst", "% a style\n")
        zf.writestr("myjournal-template/template.tex", SAMPLE)
        zf.writestr("myjournal-template/README.txt", "Use 3 to 5 keywords.")
        zf.writestr("../evil.cls", "no")
    return path


def test_magazines_are_listed_under_magazine_with_their_look():
    magazines = [t for t in TEMPLATES.values() if t.category == "Magazine"]
    assert [t.key for t in magazines] == ["magazine", "ieee-computer-style", "cacm-style"]
    assert COMING_MAGAZINE == ()
    for t in magazines:
        assert (t.columns, t.paper, t.title_align, t.class_name) == (2, "Letter", "left", "article")
        assert t.author_style == "numbered" and t.note
        # The abstract is the deck: no label; keywords off but there to switch on.
        assert [f.key for f in t.opening_fields] == ["title", "authors", "abstract"]
        assert t.opening_fields[2].label == "none"
        assert [f.key for f in t.off_fields] == ["keywords"]
        assert "\\setsansfont{texgyreheros}" in t.preamble
        assert "\\sc@deck" in t.preamble


def test_pages_over_the_limit():
    assert pages_over(9, 8) == 1
    assert pages_over(8, 8) == 0
    assert pages_over(9, None) == 0
    assert pages_over(None, 8) == 0


def test_library_renames_moves_and_deletes(tmp_path):
    library = TemplateLibrary(tmp_path)
    saved = library.save("Mine", "General", "document-a4", {"size_pt": 12})
    other = library.save("Other", "General", "document-a4", {})
    assert library.update(saved["key"], name="Renamed")["name"] == "Renamed"
    assert library.update(saved["key"], category="Magazine")["category"] == "Magazine"
    assert library.get(saved["key"])["values"] == {"size_pt": 12}
    assert name_problem(library, "Other", saved["key"]) == "You have a template named “Other”."
    assert name_problem(library, "renamed", saved["key"]) == ""
    assert "built-in" in name_problem(library, "IEEE Conference")
    assert name_problem(library, "  ") == "Type a name."
    library.delete(other["key"])
    assert [d["name"] for d in library.all()] == ["Renamed"]
    with pytest.raises(KeyError):
        library.delete("../x")


def test_a_latex_zip_gives_its_class_files_options_and_bst(tmp_path):
    found = extract(_zip(tmp_path))
    latex = found.latex
    assert latex["class"] == "myjournal"
    assert latex["options"] == ["final"]
    assert found.values == {"paper": "A4", "size_pt": 11} or found.values.get("size_pt") == 11
    assert sorted(latex["files"]) == ["myjournal.bst", "myjournal.cls"]  # not ../evil.cls
    assert latex["bst"] == "myjournal" and found.csl_style == "ieee"
    assert latex["keywords"] == ["command", "keywords"]
    assert found.venue == "Journal of Testing"
    # The paper's own lines dropped; Sciribe's babel too (it loads its own).
    assert "\\title" not in latex["preamble"] and "\\author" not in latex["preamble"]
    assert "babel" not in latex["preamble"] and "\\usepackage{amsmath}" in latex["preamble"]
    assert "limited to 8 pages" in found.text and "3 to 5 keywords" in found.text


def test_clean_preamble_drops_multiline_author_blocks():
    text = "\\usepackage{x}\n\\author{A\\thanks{B {nested}}\n \\and C}\n\\newcommand{\\y}{z}\n"
    assert clean_preamble(text) == "\\usepackage{x}\n\n\\newcommand{\\y}{z}\n"


def test_a_template_from_an_unknown_class_uses_its_measured_layout(tmp_path):
    found = extract(_zip(tmp_path))
    found.latex["measured"] = {
        "paper": "A4",
        "size_pt": 11,
        "columns": 2,
        "text_width_pt": 480.0,
        "column_sep_pt": 20.0,
        "margins": [22.0, 25.0, 18.0, 18.0],
        "font": "Times",
        "abstract": True,
        "keywords": False,
    }
    data = template_data(found, "Testing", "Scientific") | {"key": "user-1"}
    t = custom_template(data)
    assert (t.class_name, t.font, t.class_font, t.size_pt, t.columns) == (
        "myjournal",
        "Times",
        "Times",
        11,
        2,
    )
    assert t.margins == (22.0, 25.0, 18.0, 18.0) and t.text_width_pt == 480.0
    assert t.own_bst == "myjournal" and not t.csl_in_pdf
    # The class sets its font: no fontspec line unless the paper chooses another.
    assert "fontspec" not in t.full_preamble
    assert t.full_preamble.startswith("\\documentclass[final,11pt,a4paper,twocolumn]{myjournal}")
    assert "\\journalname{Journal of Testing}" in t.full_preamble
    assert t.author_style == "blocks" and t.opening_fields[2].label == "none"


def test_the_paper_carries_the_class_files(tmp_path):
    found = extract(_zip(tmp_path))
    data = template_data(found, "Testing", "Scientific") | {"key": "user-1"}
    data = {k: data[k] for k in ("key", "name", "category", "base", "values")} | custom_extras(data)
    doc = Document(template="user-1", template_custom=data)
    path = tmp_path / "paper.sciribe"
    write(doc, path)
    back = read(path).document
    assert back.template_custom["latex"]["files"]["myjournal.cls"] == CLASS
    files = DocumentService(back).compile_files()
    assert files["myjournal.cls"] == CLASS and "myjournal.bst" in files


def test_extras_are_checked():
    data = {
        "latex": {
            "class": "x;rm",
            "files": {"a.cls": "x"},
        }
    }
    assert "latex" not in custom_extras(data)
    data = {"latex": {"class": "ok", "files": {"../a.cls": "x", "b.sty": "y"}, "compiler": "sh"}}
    latex = custom_extras(data)["latex"]
    assert latex["files"] == {"b.sty": "y"} and latex["compiler"] == "tectonic"


def test_the_probe_reads_the_layout_from_the_log():
    log = "\n".join(
        [
            "SCM pw=597.50787pt",
            "SCM ph=845.04684pt",
            "SCM tw=469.75502pt",
            "SCM th=650.43pt",
            "SCM cs=10.0pt",
            "SCM hoff=0.0pt",
            "SCM odd=0.0pt",
            "SCM voff=0.0pt",
            "SCM top=0.0pt",
            "SCM hh=12.0pt",
            "SCM hs=25.0pt",
            "SCM size=10",
            "SCM two=0",
            "SCM abs=1",
            "SCM kw=0",
            'SCM font="[texgyretermes-regular]:mapping=tex-text;" at 10.0pt',
        ]
    )
    m = read_probe(log)
    assert (m["paper"], m["size_pt"], m["columns"], m["font"]) == ("A4", 10, 1, "Times")
    assert m["margins"][2] == 25.4 and m["abstract"] and not m["keywords"]


def _docx(path: Path, paragraphs: list[str]) -> Path:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
    body = "".join(f"<w:p><w:r><w:t>{t}</w:t></w:r></w:p>" for t in paragraphs)
    section = (
        '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:bottom="1440" '
        'w:left="1134" w:right="1134"/><w:cols w:num="2" w:space="425"/></w:sectPr>'
    )
    styles = (
        f"<w:styles {ns}><w:docDefaults><w:rPrDefault><w:rPr>"
        '<w:rFonts w:ascii="Palatino Linotype"/><w:sz w:val="22"/></w:rPr></w:rPrDefault>'
        '</w:docDefaults><w:style w:type="paragraph" w:styleId="Normal" w:default="1">'
        '<w:pPr><w:jc w:val="left"/><w:spacing w:line="360" w:lineRule="auto"/></w:pPr>'
        '</w:style><w:style w:type="paragraph" w:styleId="Heading1"><w:pPr>'
        '<w:jc w:val="center"/></w:pPr></w:style></w:styles>'
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            "word/document.xml", f"<w:document {ns}><w:body>{body}{section}</w:body></w:document>"
        )
        zf.writestr("word/styles.xml", styles)
    return path


def test_a_word_template_gives_its_page_text_and_labels(tmp_path):
    path = _docx(
        tmp_path / "t.docx",
        [
            "Journal of Testing",
            "Abstract",
            "Text.",
            "Keywords: a; b",
            "1. Introduction",
            "Table 1. Results",
        ],
    )
    found = extract(path)
    assert found.kind == "word" and found.venue == "Journal of Testing"
    values = found.values
    # A4 and two columns are the closest General template's: not repeated as values.
    assert "paper" not in values and values["font"] == "Palatino" and values["size_pt"] == 11
    assert values["margin_left"] == 20.0 and values["line_stretch"] == 1.5
    assert values["body_align"] == "left" and values["align_h1"] == "center"
    assert values["column_gap"] == 7.5
    assert found.base == "article-two-columns-a4" and not found.guessed


def test_unreadable_files_are_refused(tmp_path):
    bad = tmp_path / "x.docx"
    bad.write_bytes(b"not a zip")
    with pytest.raises(FileProblem):
        extract(bad)
    with pytest.raises(FileProblem):
        extract(tmp_path / "x.odt")
    with pytest.raises(FileProblem):
        extract(tmp_path / "x.cls", paper=True)


def test_a_pdf_is_read_as_guesses(tmp_path):
    from pypdf import PdfWriter

    path = tmp_path / "blank.pdf"
    writer = PdfWriter()
    writer.add_blank_page(612, 792)
    writer.write(path)
    with pytest.raises(FileProblem, match="no text"):
        extract(path)


def test_the_ai_answer_fills_in_what_the_file_did_not_give(tmp_path):
    found = extract(_zip(tmp_path))
    answer = parse_answer(
        'Sure: {"venue": "JOT", "closest": "elsevier", "page_limit": "8", '
        '"abstract_words": 200, "max_keywords": 5, "max_authors": null, "colour": "allows", '
        '"citation_style": "apa"}'
    )
    assert answer == {
        "page_limit": 8,
        "abstract_words": 200,
        "max_keywords": 5,
        "venue": "JOT",
        "closest": "elsevier",
        "citation_style": "apa",
        "colour": "allows",
    }
    filled = apply_answer(found, answer, {"apa": "APA 7", "ieee": "IEEE"})
    assert found.values["page_limit"] == 8 and "page_limit" in found.guessed
    assert found.venue == "Journal of Testing"  # read from the file: kept
    assert found.csl_style == "ieee"  # its own .bst wins
    assert "page limit 8" in filled
    data = template_data(found, "T", "Scientific")
    assert data["limits"] == {"abstract_words": 200, "max_keywords": 5}
    assert set(data["guessed"]) >= {"page_limit", "abstract_words", "colour_rule"}
    t = custom_template(data | {"key": "user-2"})
    assert t.page_limit == 8 and "page_limit" in t.guessed
    assert next(f for f in t.opening_fields if f.key == "abstract").max_words == 200
    assert parse_answer("no json") == {}
    assert parse_answer('{"page_limit": -3, "colour": "maybe"}') == {}


def test_library_keeps_the_extras(tmp_path):
    library = TemplateLibrary(tmp_path)
    saved = library.save(
        "T", "Scientific", "elsevier", {}, extras={"guessed": ["page_limit"], "bad": 1}
    )
    assert saved["guessed"] == ["page_limit"] and "bad" not in saved
    assert library.update(saved["key"], name="U")["guessed"] == ["page_limit"]
    raw = json.loads((tmp_path / f"{saved['key']}.json").read_text())
    assert raw["guessed"] == ["page_limit"]


CAS_DC = r"""\ProvidesClass{cas-dc}
\LoadClass{article}
\def\maketitle{\twocolumn[\MaketitleBox] % the title across both columns
}
\def\scemail{\includegraphics{thumbnails/logo}}
"""


def _cas(tmp_path: Path, base: str = "elsevier") -> dict:
    """A template made from Elsevier's cas-dc, as the user's Information Systems zip."""
    path = tmp_path / "cas.zip"
    sample = SAMPLE.replace("[a4paper,11pt,twocolumn,final]{myjournal}", "[a4paper,fleqn]{cas-dc}")
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("els/cas-dc.cls", CAS_DC)
        zf.writestr("els/cas-dc-template.tex", sample)
        zf.writestr("els/cas-dc-template.pdf", b"%PDF-1.5 the sample, compiled")
        zf.writestr("els/thumbnails/logo.pdf", b"%PDF-1.5 a picture the class uses")
        zf.writestr("els/figs/photo.jpg", b"a figure of the sample's")
    found = extract(path)
    found.latex["measured"] = {
        "paper": "A4",
        "size_pt": 10,
        "columns": 1,  # as measured before the title
        "text_width_pt": 494.5,
        "column_sep_pt": 18.0,
        "margins": [19.5, 18.2, 18.1, 18.1],
        "font": "Times",
        "abstract": True,
        "keywords": True,
    }
    found.base = base
    return template_data(found, "Information Systems", "Scientific") | {"key": "user-1"}


def test_elsevier_cas_is_written_with_elsevier_authors_without_frontmatter(tmp_path):
    data = _cas(tmp_path)
    # The compiled sample and the sample's figures aren't carried; the class's picture is.
    assert set(data["latex"]["binary"]) == {"thumbnails/logo.pdf"}
    t = custom_template(data)
    assert t.author_style == "elsevier" and t.opening_begin == ""
    assert t.maketitle_command == "\\maketitle" and t.keywords_environment == "keywords"
    assert "preprint" not in t.class_options and "@elsarticleabstitle" not in t.preamble
    # Two columns, as the class turns to them at its title; no column option.
    assert t.columns == 2 and t.class_columns == 2
    assert t.full_preamble.startswith("\\documentclass[fleqn,10pt,a4paper]{cas-dc}")
    assert "mode = title" in t.full_preamble
    one = custom_template(data | {"values": {"columns": 1}})
    assert "\\renewcommand{\\twocolumn}[1][]{#1\\par}" in one.full_preamble


def test_an_unknown_class_made_from_a_builtin_is_written_as_an_article(tmp_path):
    data = _cas(tmp_path)
    data["latex"]["class"] = "otherjournal"
    t = custom_template(data)
    assert t.opening_begin == "" and t.author_style == "blocks"
    assert (
        "\\begin{frontmatter}"
        not in DocumentService(Document(template="user-1", template_custom=data)).preview_source()
    )


def test_old_ai_settings_ask_again():
    from sciribe.config.schema import Templates

    assert Templates(ai_read=False, ai_asked=2).ai_read is True
    assert Templates(ai_read=True, ai_asked=2).ai_agreed is False
    assert Templates(ai_read=False, ai_agreed=False).ai_read is False


def test_elsevier_cas_made_from_a_general_template_too(tmp_path):
    t = custom_template(_cas(tmp_path, base="article-one-column-a4"))
    assert t.author_style == "elsevier" and t.columns == 2


def test_a_class_that_takes_each_author_alone(tmp_path):
    """revtex, aastex, sn-jnl: an \\author for each name, their places and emails as the
    class's \\affiliation and \\email; read back from the LaTeX view."""
    from sciribe.core.latex.authors import read_authors
    from sciribe.core.latex.writer import authors_to_latex
    from sciribe.services.template_trial import sample_paper

    data = _cas(tmp_path, base="article-one-column-a4")
    data["latex"]["class"] = "revtex4-2"
    data["latex"]["form"] = {"authors": "separate", "opening": "before"}
    t = custom_template(data)
    assert t.author_style == "separate" and "\\scplace" in t.preamble
    block = next(b for b in sample_paper(data).blocks if b.type == "authors")
    latex = authors_to_latex(block, t)
    assert "\\and" not in latex and latex.count("\\author{") == 2
    assert "\\scplace{Institute of Examples, Bergen, Norway}" in latex
    authors, places = read_authors(latex, block.authors, block.affiliations, t)
    assert [a.name for a in authors] == ["Ada Sample", "Bo Example"]
    assert [a.email for a in authors] == ["ada@example.org", "bo@example.org"]
    assert len(places) == 2


def test_a_form_without_maketitle_and_one_with_sciribes_keywords(tmp_path):
    data = _cas(tmp_path, base="article-one-column-a4")
    data["latex"]["class"] = "aastex701"
    data["latex"]["form"] = {"maketitle": "none", "keywords": "own"}
    t = custom_template(data)
    assert t.maketitle_command == "" and t.keywords_environment == "sckeywords"
    source = DocumentService(Document(template="user-1", template_custom=data)).preview_source()
    assert "\\maketitle" not in source.split("\\begin{document}")[1]
    # A form Sciribe doesn't know isn't kept.
    data["latex"]["form"] = {"authors": "\\evil"}
    assert "form" not in custom_extras(data)["latex"]


def test_what_a_sample_gives_besides_its_class(tmp_path):
    from sciribe.core.template_import.latex import setup_commands

    doc = r"""\begin{document}
\journaltitle{Journal Title Here}
\vol{XX}
\title[Short]{Article Title}
\author[1]{First Author}
\address[1]{\orgdiv{Department}}
\abstract{Text.}
\maketitle
"""
    assert setup_commands(doc) == "\\journaltitle{Journal Title Here}\n\\vol{XX}"
    path = tmp_path / "oup.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("oup/oup.cls", "\\LoadClass{article}\n\\bibliographystyle{oup-num}\n")
        zf.writestr("oup/oup-doc.tex", "\\documentclass{ltxdoc}\\begin{document}\\end{document}")
        zf.writestr(
            "oup/template.tex",
            "\\documentclass{oup}\n\\usepackage{url,hyperref,lineno}\n" + doc + "\\end{document}",
        )
    latex = extract(path).latex
    # The class's sample, not its manual; Sciribe's own package left out of the line.
    assert latex["class"] == "oup" and "\\usepackage{url,lineno}" in latex["preamble"]
    assert latex["setup"].startswith("\\journaltitle") and latex["title_short"]
    assert latex["abstract_command"] and latex["sample_title"] == "Article Title"
    assert latex["bst"] == "oup-num" and latex["class_bst"]
    t = custom_template(template_data(extract(path), "O", "Scientific") | {"key": "user-1"})
    assert "\\scclasstitle[#1]{#1}" in t.preamble and "\\scclassabstract" in t.preamble
    assert "\\renewcommand{\\bibliographystyle}[1]{}" in t.preamble


def test_a_class_in_a_folder_that_loads_hyperref_itself(tmp_path):
    path = tmp_path / "mdpi.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            "Definitions/mdpi.cls",
            "\\RequirePackage[unicode=true,\n]{hyperref}\n\\input{Definitions/journalnames.tex}\n",
        )
        zf.writestr("Definitions/journalnames.tex", "\\def\\x{}")
        zf.writestr("Definitions/unused.tex", "no")
        zf.writestr("template.tex", "\\documentclass{Definitions/mdpi}\n\\begin{document}\n")
    data = template_data(extract(path), "M", "Scientific") | {"key": "user-1"}
    # The .tex the class reads is kept; one nothing reads isn't.
    assert set(data["latex"]["files"]) == {"Definitions/mdpi.cls", "Definitions/journalnames.tex"}
    assert custom_extras(data)["latex"]["class"] == "Definitions/mdpi"
    t = custom_template(data)
    assert "hyperref" in t.skip_packages
    source = DocumentService(Document(template="user-1", template_custom=data)).preview_source()
    assert "\\usepackage{hyperref}" not in source and "\\hypersetup{hidelinks}" not in source


def test_mdpi_takes_numbered_authors_into_its_own_commands(tmp_path):
    path = tmp_path / "mdpi.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("Definitions/mdpi.cls", "\\LoadClass{article}\n")
        zf.writestr(
            "template.tex",
            "\\documentclass{Definitions/mdpi}\n\\Title{Their title}\n\\Author{Them}\n"
            "\\abstract{Theirs.}\n\\begin{document}\n\\setcounter{section}{-1}\n"
            "\\section{Intro}\n\\end{document}",
        )
    data = template_data(extract(path), "M", "Scientific") | {"key": "user-1"}
    # The sample's own title and authors aren't kept.
    preamble = data["latex"]["preamble"]
    assert "\\Title{" not in preamble and "\\Author{" not in preamble
    t = custom_template(data)
    assert t.author_style == "numbered" and t.maketitle_command == "\\scmdpititle"
    assert t.keywords_command == "keyword" and "\\screadauthors" in t.preamble
    assert "\\AuthorNames{\\scnames}" in t.preamble
    # The sample's \setcounter{section}{-1} isn't taken.
    assert "setcounter{section}" not in t.preamble


def test_frontiers_takes_numbered_authors_and_its_column_switch(tmp_path):
    path = tmp_path / "frontiers.zip"
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(
            "FrontiersinHarvard.cls",
            "\\LoadClass{article}\n\\twocolumn\n\\includegraphics{./logo1.eps}\n",
        )
        zf.writestr("logo1.eps", "%!PS")
        zf.writestr("logo1.pdf", "%PDF")
        zf.writestr(
            "frontiers.tex",
            "\\documentclass[utf8]{FrontiersinHarvard}\n\\begin{document}\n\\onecolumn\n"
            "\\firstpage{1}\n\\title{T}\n\\maketitle\n\\end{document}",
        )
    data = template_data(extract(path), "F", "Scientific") | {"key": "user-1"}
    # The .eps beside the PDF is left out and the class takes the PDF.
    assert set(data["latex"]["binary"]) == {"logo1.pdf"}
    assert "{./logo1}" in data["latex"]["files"]["FrontiersinHarvard.cls"]
    assert data["latex"]["setup"] == "\\onecolumn\n\\firstpage{1}"
    t = custom_template(data)
    assert t.author_style == "numbered" and "\\global\\let\\Authors" in t.preamble
    assert "\\onecolumn" in t.preamble and t.columns == 1 and t.font == "Times"


def test_a_class_alone_without_the_picture_it_names(tmp_path):
    """Frontiers' class uploaded alone: its logo isn't there, so it's left out, and the
    template is one column with the class's header defined for measuring."""
    from sciribe.core.template_import.measure import class_preamble

    path = tmp_path / "FrontiersinHarvard.cls"
    path.write_text(
        "\\LoadClass{article}\n\\twocolumn\n\\includegraphics[width=1pc]{./logo1.eps}\n"
    )
    found = extract(path)
    assert "logo1" not in found.latex["files"]["FrontiersinHarvard.cls"]
    assert any("logo1.eps" in n for n in found.notes)
    assert "\\providecommand{\\firstAuthorLast}{}" in class_preamble(found.latex)
    t = custom_template(template_data(found, "F", "Scientific") | {"key": "user-1"})
    assert t.columns == 1 and "\\onecolumn" in t.preamble


def test_a_theorem_whose_counter_the_class_already_has():
    """MDPI's class has a theorem counter but no theorem environment."""
    from sciribe.core.latex.writer import _packages_for

    lines = "\n".join(_packages_for("\\begin{theorem}x\\end{theorem}"))
    assert "\\expandafter\\let\\csname c@theorem\\endcsname\\relax\\newtheorem{theorem}" in lines


def test_missing_pictures_left_out_when_compiling_too():
    """A template saved before the upload left them out; a picture named by a macro
    (MDPI's \\@journal, #1) is kept."""
    from sciribe.core.template_import.measure import latex_files

    cls = (
        "\\includegraphics{./logo1.eps}\\includegraphics{Definitions/\\@journal-logo.eps}"
        "\\def\\pic#1{\\includegraphics{#1}}"
    )
    files = latex_files({"files": {"x.cls": cls}})
    assert "logo1" not in files["x.cls"] and "\\@journal-logo" in files["x.cls"]
    assert "\\includegraphics{#1}" in files["x.cls"]
