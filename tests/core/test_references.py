from pathlib import Path

from sciribe.core.citations.references import (
    from_bibtex,
    make_key,
    merge,
    merge_into,
    read_references,
    to_bibtex,
)
from sciribe.core.document.model import Block, Document, Span
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.core.latex.templates import IEEE_CONFERENCE
from sciribe.core.latex.writer import cited_keys, references_to_latex, with_bibliography

BIB = r"""
@article{smith2021deep,
  author = {van der Berg, Jr., Jan and M{\"u}ller, Anna and {World Health Organization}},
  title = {Deep {Roots} in Dry Soil},
  journal = {Plant Science},
  year = 2021, month = mar, volume = 12, number = 3, pages = {1--10},
  doi = {10.1000/xyz}
}
@phdthesis{doe2019, author = {Doe, Jane}, title = {Water}, school = {UiS}, year = {2019}}
"""


def test_bibtex_is_read_as_csl_json() -> None:
    result = from_bibtex(BIB)
    assert result.problems == []
    deep, thesis = result.items
    assert deep["id"] == "smith2021deep" and deep["type"] == "article-journal"
    assert deep["author"] == [
        {"family": "Berg", "given": "Jan", "non-dropping-particle": "van der", "suffix": "Jr."},
        {"family": "Müller", "given": "Anna"},
        {"literal": "World Health Organization"},
    ]
    assert deep["title"] == "Deep Roots in Dry Soil"
    assert deep["container-title"] == "Plant Science"
    assert deep["issued"] == {"date-parts": [[2021, 3]]}
    assert (deep["volume"], deep["issue"], deep["page"], deep["DOI"]) == (
        "12",
        "3",
        "1-10",
        "10.1000/xyz",
    )
    assert thesis["type"] == "thesis" and thesis["publisher"] == "UiS"
    assert thesis["genre"] == "PhD thesis"


def test_unreadable_bibtex_says_so() -> None:
    assert from_bibtex("just some text").problems == ["Sciribe found no references in it."]
    assert (
        from_bibtex("@article{x, title={a}").problems[0].startswith("Sciribe can't read the BibTeX")
    )
    assert from_bibtex("  ").problems == []


def test_an_entry_read_from_bibtex_is_written_back_as_it_was() -> None:
    items = from_bibtex(BIB).items
    written = to_bibtex(items)
    assert r"M{\"u}ller" in written and "Deep {Roots} in Dry Soil" in written
    again = from_bibtex(written).items
    assert [i["id"] for i in again] == ["smith2021deep", "doe2019"]
    assert again[0]["author"] == items[0]["author"]


def test_a_reference_without_bibtex_is_written_from_its_fields() -> None:
    item = {
        "id": "lee2020cnns",
        "type": "paper-conference",
        "title": "On CNNs & iPhone Apps",
        "author": [{"family": "Lee", "given": "Kim"}, {"literal": "ACME Lab"}],
        "container-title": "Proc. X",
        "issued": {"date-parts": [[2020]]},
        "page": "5-9",
    }
    text = to_bibtex([item])
    assert text.startswith("@inproceedings{lee2020cnns,")
    assert "author = {Lee, Kim and {ACME Lab}}" in text
    assert "title = {On {CNNs} \\& {iPhone} Apps}" in text  # acronyms kept; & escaped
    assert "booktitle = {Proc. X}" in text and "pages = {5--9}" in text
    assert from_bibtex(text).items[0]["title"] == "On CNNs & iPhone Apps"


def test_keys_are_made_as_scholar_does() -> None:
    item = {
        "author": [{"family": "Müller", "given": "A"}],
        "issued": {"date-parts": [[2021]]},
        "title": "The Deep Roots",
    }
    assert make_key(item, set()) == "muller2021deep"
    assert make_key(item, {"muller2021deep"}) == "muller2021deepa"
    assert make_key(item, {"muller2021deep", "muller2021deepa"}) == "muller2021deepb"
    assert make_key({"title": "On water"}, set()) == "anonwater"


def test_merging_keeps_keys_and_only_fills_in_one_with_the_same_key() -> None:
    first = from_bibtex(BIB).items
    newer = {k: v for k, v in first[0].items() if k != "page"}
    newer.update(title="Deep Roots in Dry Soil, revised", volume="99", note="Reprint")
    refs, added, filled = merge(
        first, [newer, {"title": "Fresh", "issued": {"date-parts": [[2022]]}}]
    )
    assert (added, filled) == (1, 1)
    assert [r["id"] for r in refs] == ["smith2021deep", "doe2019", "anon2022fresh"]
    assert refs[0]["title"] == first[0]["title"]  # what is there is kept
    assert (refs[0]["volume"], refs[0]["note"]) == (
        first[0]["volume"],
        "Reprint",
    )  # only empty ones
    assert "custom" not in refs[0]  # filled in: its BibTeX is written again
    assert merge(refs, [newer])[1:] == (0, 0)  # nothing left to fill


def test_a_key_taken_by_another_paper_and_the_same_paper_twice_are_named() -> None:
    have = [{"id": "lee2020", "title": "Roots and CNNs", "DOI": "10.1/a"}]
    result = merge_into(
        have,
        [
            {"id": "lee2020", "title": "Leaves", "DOI": "10.1/b"},
            {"id": "lee20", "title": "Roots and CNNs", "DOI": "10.1/A"},
        ],
    )
    assert [r["id"] for r in result.references] == ["lee2020", "lee2020a", "lee20"]
    assert result.renamed == [("lee2020", "lee2020a")]
    assert result.duplicates == [("lee20", "lee2020")]


def test_references_are_saved_with_the_paper(tmp_path: Path) -> None:
    doc = Document([Block("paragraph", [Span("Text.")])], references=from_bibtex(BIB).items)
    write(doc, tmp_path / "r.sciribe")
    assert read(tmp_path / "r.sciribe").document.references == doc.references


def test_compiling_gives_numbers_without_a_list_until_the_section_is_added() -> None:
    source = "\\documentclass{x}\n\\begin{document}\n%s\n\\end{document}\n"
    cited = source % "Roots \\cite{a, b} and \\citep[p.~5]{c}; \\cite{a}."
    assert cited_keys(cited) == ["a", "b", "c"]
    out = with_bibliography(cited, IEEE_CONFERENCE)
    assert "\\begin{document}\n\\bstctlcite{IEEEexample:BSTcontrol}" in out
    assert out.endswith(
        "\\bibliographystyle{IEEEtran}\n{\\setbox0=\\vbox{\\bibliography{references}}}\n\n\\end{document}\n"
    )
    plain = source % "No citations."
    assert with_bibliography(plain, IEEE_CONFERENCE) == plain
    section = references_to_latex(Block("references", [Span("References")]), IEEE_CONFERENCE)
    listed = with_bibliography(source % f"\\cite{{a}}\n\n{section}", IEEE_CONFERENCE)
    assert "setbox" not in listed
    assert listed.count("\\bibliography{references}") == 1
    own = with_bibliography(source % "\\cite{a}\n\\bibliography{mine}", IEEE_CONFERENCE)
    assert "setbox" not in own  # the user's own list stays


def test_a_list_with_nothing_cited_from_the_references_is_written_empty() -> None:
    """BibTeX would write a list without items, which IEEEtran refuses."""
    source = "\\documentclass{x}\n\\begin{document}\n%s\n\\end{document}\n"
    section = references_to_latex(Block("references", [Span("References")]), IEEE_CONFERENCE)
    for body in ("Nothing cited.", "Only \\cite{nokey}."):
        for keys in ([], ["a"]):
            out = with_bibliography(source % f"{body}\n\n{section}", IEEE_CONFERENCE, keys)
            assert "\\bibliography{references}" not in out and "setbox" not in out
            assert "\\begin{thebibliography}{}\n\\item[]\n\\end{thebibliography}" in out
        assert with_bibliography(source % body, IEEE_CONFERENCE, ["a"]) == source % body
    cited = with_bibliography(source % f"\\cite{{a}}\n\n{section}", IEEE_CONFERENCE, ["a"])
    assert "\\bibliography{references}" in cited
    own = source % "Text.\n\\bibliography{mine}"
    assert with_bibliography(own, IEEE_CONFERENCE, ["a"]) == own  # the user's own stays


RIS = """TY  - JOUR
AU  - Smith, John
AU  - Müller, Anna
TI  - Deep roots in dry soil
T2  - Plant Science
PY  - 2021/03/15/
VL  - 12
IS  - 3
SP  - 1
EP  - 10
DO  - https://doi.org/10.1000/XYZ
ER  - 

TY  - CHAP
AU  - Doe, Jane
A2  - Editor, Ed
TI  - Water and
  society
BT  - Handbook of water
PY  - 2019
PB  - Sage
"""


def test_ris_is_read_as_csl_json() -> None:
    result = read_references(RIS)
    assert result.problems == []
    article, chapter = result.items
    assert article["type"] == "article-journal"
    assert article["author"] == [
        {"family": "Smith", "given": "John"},
        {"family": "Müller", "given": "Anna"},
    ]
    assert article["issued"] == {"date-parts": [[2021, 3]]}
    assert article["container-title"] == "Plant Science"
    assert article["page"] == "1-10"
    assert article["DOI"] == "10.1000/XYZ"
    assert chapter["type"] == "chapter"  # the last record needs no ER
    assert chapter["title"] == "Water and society"  # a continued line
    assert chapter["editor"] == [{"family": "Editor", "given": "Ed"}]
    assert chapter["container-title"] == "Handbook of water"


def test_csl_json_is_read_and_a_zotero_id_becomes_a_key() -> None:
    text = """[
      {"id": "http://zotero.org/users/1/items/AB", "type": "article-journal",
       "title": "Social ties", "author": [{"family": "Lee", "given": "K"}],
       "issued": {"date-parts": [["2020", "3"]]}},
      {"id": "granovetter1973", "type": "article-journal", "title": "Weak ties",
       "issued": {"raw": "1973-05"}}
    ]"""
    result = read_references(text)
    assert result.problems == []
    refs, added, _ = merge([], result.items)
    assert added == 2
    assert [r["id"] for r in refs] == ["lee2020social", "granovetter1973"]
    assert refs[0]["issued"] == {"date-parts": [[2020, 3]]}
    assert refs[1]["issued"] == {"date-parts": [[1973, 5]]}
    assert read_references('{"id": "a", "title": "One"}').items[0]["id"] == "a"


def test_the_format_is_found_from_the_text() -> None:
    assert read_references(BIB).items[0]["id"] == "smith2021deep"
    assert read_references("hello").problems == [
        "Sciribe found no references in it. Paste BibTeX, RIS, EndNote or CSL-JSON."
    ]
    assert read_references("[1,").problems[0].startswith("Sciribe can't read the CSL-JSON")
    assert read_references("  ").problems == []


def test_the_same_paper_again_is_updated_not_added() -> None:
    refs, added, _ = merge([], read_references(RIS).items)
    assert added == 2
    refs, added, filled = merge(refs, read_references(RIS).items)
    assert (added, filled, len(refs)) == (0, 0, 2)
    # by DOI, whatever the case, even when the title differs; only empty fields filled
    again, added, filled = merge(
        refs,
        [{"title": "Other", "DOI": "10.1000/XYZ", "issued": {"date-parts": [[2021]]}, "note": "n"}],
    )
    assert (added, filled) == (0, 1)
    assert again[0]["id"] == "smith2021deep" and again[0]["title"] != "Other"
    assert again[0]["note"] == "n"


MIXED = r"""%0 Journal Article
%T Blockchain challenges and opportunities: A survey
%A Zheng, Zibin
%A Dai, Hong-Ning
%J International journal of web and grid services
%V 14
%N 4
%P 352-375
%@ 1741-1106
%D 2018
%I Inderscience Publishers (IEL)
@article{nofer2017blockchain,
  title={Blockchain},
  author={Nofer, Michael and Gomber, Peter},
  journal={Business \& information systems engineering},
  year={2017}
}
"""


def test_endnote_and_bibtex_pasted_together_are_both_read() -> None:
    result = read_references(MIXED)
    assert result.problems == []
    refs, added, _ = merge([], result.items)
    assert added == 2
    by_key = {r["id"]: r for r in refs}
    assert set(by_key) == {"nofer2017blockchain", "zheng2018blockchain"}
    zheng = by_key["zheng2018blockchain"]
    assert zheng["type"] == "article-journal"
    assert zheng["author"][1] == {"family": "Dai", "given": "Hong-Ning"}
    assert zheng["container-title"] == "International journal of web and grid services"
    assert (zheng["volume"], zheng["issue"], zheng["page"]) == ("14", "4", "352-375")
    assert zheng["ISSN"] == "1741-1106"
    assert by_key["nofer2017blockchain"]["container-title"].startswith("Business & inf")


def test_endnote_records_are_split_at_each_type_line() -> None:
    text = "%0 Book\n%T One\n%A A, B\n%D 2001\n%0 Book Section\n%T Two\n%B Big book\n%D 2002"
    one, two = read_references(text).items
    assert (one["type"], one["title"]) == ("book", "One")
    assert (two["type"], two["container-title"]) == ("chapter", "Big book")


def test_broken_bibtex_names_its_line_and_the_rest_comes_in() -> None:
    text = (
        "@string{pl = {Plant Science}}\n@misc{a, title={A}, journal=pl}\n\n"
        "@article{b, title=}\n@misc{c, title={C}}"
    )
    result = read_references(text)
    assert result.problems == ["Sciribe can't read the BibTeX at line 4: @article{b, title=}"]
    assert [(i["id"], i.get("container-title")) for i in result.items] == [
        ("a", "Plant Science"),
        ("c", None),
    ]


def test_an_entry_goes_into_the_bib_exactly_as_pasted() -> None:
    entry = '@article{n,\n  journal={Business \\& Systems},\n  title = "50\\% {DNA}"\n}'
    item = read_references(f"Some text.\n{entry}\nMore.").items[0]
    assert item["container-title"] == "Business & Systems"
    assert to_bibtex([item]).strip() == entry  # not \\& (a line break, then a stray &)


def test_the_section_always_uses_the_papers_bibtex_style() -> None:
    """A \\bibliographystyle typed in the References section with another style is
    ignored when compiling: the style is chosen in the template bar (a paper's own .bst
    comes with Phase 7)."""
    source = (
        "\\documentclass{IEEEtran}\n\\begin{document}\nText \\cite{a}.\n"
        "\\bibliographystyle{plainnat}\n\\bibliography{references}\n\\end{document}\n"
    )
    out = with_bibliography(source, IEEE_CONFERENCE, ["a"])
    assert "\\bibliographystyle{IEEEtran}\n\\bibliography{references}" in out
    assert "plainnat" not in out
    other = source.replace("{references}", "{mine}")  # the user's own list: left alone
    assert "plainnat" in with_bibliography(other, IEEE_CONFERENCE, ["a"])
