from pathlib import Path

from sciribe.core.citations.styles import (
    citation_setup,
    locale_xml,
    paper_style,
    style_name,
    style_xml,
    styles,
)
from sciribe.core.document.model import Block, Document, Span
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.core.latex.templates import IEEE_CONFERENCE
from sciribe.services.document import DocumentService


def test_the_template_names_its_csl_style() -> None:
    assert IEEE_CONFERENCE.csl_style == "ieee"
    assert "<id>http://www.zotero.org/styles/ieee</id>" in style_xml("ieee")


def test_an_unknown_style_falls_back_to_apa() -> None:
    assert "http://www.zotero.org/styles/apa" in style_xml("no-such-style")
    assert 'xml:lang="en-US"' in locale_xml("xx-XX")


def test_the_editor_gets_references_without_their_bibtex() -> None:
    refs = [{"id": "a", "title": "A", "custom": {"bibtex": "@misc{a}"}}]
    setup = citation_setup("ieee", refs)
    assert setup["references"] == [{"id": "a", "title": "A"}]
    assert setup["key"] == "ieee" and setup["xml"].startswith("<?xml")
    assert refs[0]["custom"]  # the paper's own copy is untouched


def test_the_styles_offered_are_grouped_by_kind_with_footnote_ones_marked() -> None:
    offered = styles()
    assert len(offered) == 25 and list(offered)[0] == "apa"
    assert offered["multidisciplinary-digital-publishing-institute"].kind == "numeric"
    kinds = [s.kind for s in offered.values()]
    assert kinds == sorted(kinds, key=["author-date", "numeric", "note"].index)
    assert offered["modern-language-association"].kind == "author-date"  # CSL's "author"
    assert offered["nature"].superscript and not offered["ieee"].superscript
    assert not offered["oscola"].supported and offered["ieee"].supported
    assert style_name("nlm-citation-sequence") == "Vancouver"
    for key in offered:  # each file is there and is CSL
        assert "<style" in style_xml(key)


def test_the_paper_uses_its_own_style_else_the_template_suggestion() -> None:
    assert paper_style("", "ieee") == "ieee"
    assert paper_style("nature", "ieee") == "nature"
    assert paper_style("oscola", "ieee") == "ieee"  # footnote styles not yet
    assert paper_style("", "none") == "apa"
    docs = DocumentService(Document([Block("paragraph", [Span("Text.")])]))
    assert docs.citation_style == "ieee" and docs.template_style == "ieee"
    assert docs.set_citation_style("nature") and docs.document.citation_style == "nature"
    assert not docs.set_citation_style("nature")
    assert docs.set_citation_style("ieee") and docs.document.citation_style == ""  # follows


def test_the_wording_follows_the_papers_language() -> None:
    for code in ("en-US", "en-GB", "de-DE", "fr-FR", "nb-NO", "ja-JP"):
        assert f'xml:lang="{code}"' in locale_xml(code)
    setup = citation_setup("nature", [], language="nb-NO")
    assert setup["lang"] == "nb-NO" and setup["superscript"]
    assert 'xml:lang="nb-NO"' in setup["locale"]


def test_the_style_is_saved_with_the_paper(tmp_path: Path) -> None:
    doc = Document([Block("paragraph", [Span("Text.")])], citation_style="nature")
    write(doc, tmp_path / "s.sciribe")
    assert read(tmp_path / "s.sciribe").document.citation_style == "nature"
    write(Document([Block("paragraph", [Span("Text.")])]), tmp_path / "t.sciribe")
    assert read(tmp_path / "t.sciribe").document.citation_style == ""
