from pathlib import Path

from sciribe.core.citations import reference_form
from sciribe.core.document.model import Block, Document, Span
from sciribe.core.document.prosemirror import blocks_from_json, document_to_json
from sciribe.core.fileformat.sciribe_file import read, write
from sciribe.core.latex.parser import parse_chunk
from sciribe.core.latex.templates import IEEE_CONFERENCE
from sciribe.core.latex.writer import references_to_latex
from sciribe.services.document import DocumentService


def test_the_section_is_written_and_read_back_with_its_heading() -> None:
    latex = references_to_latex(Block("references", [Span("Works & cited")]), IEEE_CONFERENCE)
    assert latex == (
        "\\renewcommand{\\refname}{Works \\& cited}\n"
        "\\bibliographystyle{IEEEtran}\n"
        "\\bibliography{references}"
    )
    block = parse_chunk(latex)
    assert (block.type, block.text) == ("references", "Works & cited")
    bare = parse_chunk("\\bibliographystyle{plain}\n\\bibliography{references}")
    assert (bare.type, bare.text) == ("references", "")
    assert parse_chunk("\\bibliography{mine}").type == "latex"  # the user's own .bib


def test_the_section_goes_between_the_views_and_into_the_file(tmp_path: Path) -> None:
    blocks = [Block("paragraph", [Span("Text.")]), Block("references", [Span("Literature")])]
    doc = Document(blocks, references_heading="Literature")
    back = blocks_from_json(document_to_json(doc))
    assert [(b.type, b.text) for b in back] == [
        ("paragraph", "Text."),
        ("references", "Literature"),
    ]
    write(doc, tmp_path / "p.sciribe")
    again = read(tmp_path / "p.sciribe").document
    assert again.references_heading == "Literature" and again.blocks[-1].type == "references"


def test_the_section_counts_only_at_the_end_in_the_latex_view() -> None:
    service = DocumentService()
    section = references_to_latex(Block("references", [Span("References")]), service.template)
    source = service.latex_source()
    end = source.rfind("\\end{document}")
    service.update_from_latex(f"{source[:end]}{section}\n\nAfter it.\n\n{source[end:]}")
    kinds = [b.type for b in service.document.blocks]
    assert "references" not in kinds and kinds[-2:] == ["latex", "paragraph"]
    source = service.latex_source()
    end = source.rfind("\\end{document}")
    service.update_from_latex(f"{source[:end]}Text.\n\n{section}\n\n{source[end:]}")
    assert service.document.blocks[-1].type == "references"


def test_a_renamed_heading_is_remembered() -> None:
    service = DocumentService()
    doc_json = document_to_json(service.document)
    doc_json["content"].append(
        {
            "type": "references",
            "attrs": {"id": "r1"},
            "content": [{"type": "text", "text": "Sources"}],
        }
    )
    service.update_from_word(doc_json)
    assert service.document.references_heading == "Sources"
    doc_json["content"][-1]["content"][0]["text"] = "References"  # the template's again
    service.update_from_word(doc_json)
    assert service.document.references_heading == ""


def test_a_removed_reference_goes_back_where_it_was() -> None:
    service = DocumentService()
    service.document.references = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
    removed = service.remove_reference("b")
    assert removed == ({"id": "b"}, 1)
    assert [r["id"] for r in service.document.references] == ["a", "c"]
    assert service.remove_reference("zzz") is None
    assert service.swap_reference(None, removed[0], removed[1])  # Undo
    assert not service.swap_reference(None, removed[0], removed[1])  # once only
    assert [r["id"] for r in service.document.references] == ["a", "b", "c"]
    assert service.swap_reference(removed[0], None, 1)  # Redo
    assert [r["id"] for r in service.document.references] == ["a", "c"]


def test_an_edit_is_checked_then_swapped_in_place() -> None:
    service = DocumentService()
    service.document.references = [{"id": "a"}, {"id": "b", "title": "Old"}, {"id": "c"}]
    values = reference_form.form_values(service.document.references[1])
    assert reference_form.problems({**values, "key": "a"}, True)["key"].startswith("Another")
    assert "key" in service.edit_reference("b", {**values, "key": "a"})
    assert "key" in service.edit_reference("b", {**values, "key": "b c"})
    assert "year" in service.edit_reference("b", {**values, "year": "21"})
    before, after, index = service.edit_reference("b", {**values, "key": "b2", "title": "New"})
    assert (before["id"], after["id"], after["title"], index) == ("b", "b2", "New", 1)
    assert service.swap_reference(before, after, index)
    assert [r["id"] for r in service.document.references] == ["a", "b2", "c"]
    assert service.swap_reference(after, before, index)  # Undo
    assert service.document.references[1] == {"id": "b", "title": "Old"}


def test_the_form_round_trips_and_rewrites_the_bibtex() -> None:
    item = {
        "id": "smith2021deep",
        "type": "article-journal",
        "author": [
            {"family": "Berg", "given": "Jan", "non-dropping-particle": "van den"},
            {"literal": "World Health Organization"},
        ],
        "title": "Deep roots",
        "container-title": "Plant Science",
        "issued": {"date-parts": [[2021, 3]]},
        "page": "1-10",
        "publisher": "Elsevier",
        "custom": {"bibtex": "@article{smith2021deep, ...}"},
    }
    values = reference_form.form_values(item)
    assert values["authors"] == "van den Berg, Jan\nWorld Health Organization"
    same = reference_form.edited(item, values)
    assert same["author"] == item["author"]  # unchanged lines kept as they were
    assert same["issued"] == {"date-parts": [[2021, 3]]}  # the month kept with the year
    assert same["publisher"] == "Elsevier"  # not in the form: kept
    assert "custom" not in same  # BibTeX written from the reference again
    changed = reference_form.edited(
        item,
        {**values, "authors": "Lee, Ann\nBob Stone\nPlato", "year": "2022", "pages": "1--10",
         "doi": "https://doi.org/10.1/X", "volume": ""},
    )  # fmt: skip
    assert changed["author"] == [
        {"family": "Lee", "given": "Ann"},
        {"family": "Stone", "given": "Bob"},
        {"family": "Plato"},
    ]
    assert changed["issued"] == {"date-parts": [[2022]]}
    assert (changed["page"], changed["DOI"]) == ("1-10", "10.1/X")
    assert reference_form.container_label("article-journal") == "Journal"
    assert "dataset" in reference_form.type_options("dataset")


def test_added_references_come_with_their_changes_for_undo() -> None:
    service = DocumentService()
    service.document.references = [{"id": "a", "title": "Old"}, {"id": "c"}]
    merged, changes = service.add_items(
        [{"id": "a", "title": "Old", "note": "N"}, {"id": "b"}, {"id": "c"}]  # c: the same again
    )
    assert (merged.added, merged.filled) == (1, 1)
    assert changes == [
        {
            "before": {"id": "a", "title": "Old"},
            "after": {"id": "a", "title": "Old", "note": "N"},
            "index": 0,
        },
        {"before": None, "after": {"id": "b"}, "index": 2},
    ]
    for op in reversed(changes):  # Undo
        service.swap_reference(op["after"], op["before"], op["index"])
    assert service.document.references == [{"id": "a", "title": "Old"}, {"id": "c"}]
    merged, changes = service.add_items([{"id": "a", "title": "Old"}])
    assert (merged.added, merged.filled, changes) == (0, 0, [])  # nothing changed


def test_the_notice_says_what_was_added_and_filled_in() -> None:
    from sciribe.ui.panels.references_panel import added_text

    assert added_text(2, 0) == "Added 2 references."
    assert added_text(1, 2) == "Added 1 reference; filled in 2."
    assert added_text(0, 1) == "Filled in 1 reference."


def test_a_card_links_its_doi_else_pubmed_else_its_web_page() -> None:
    from sciribe.ui.panels.references_panel import link_of

    assert link_of({"DOI": "10.1/x", "PMID": "1"}) == ("10.1/x", "https://doi.org/10.1/x")
    assert link_of({"PMID": "31452104"}) == (
        "PubMed 31452104",
        "https://pubmed.ncbi.nlm.nih.gov/31452104/",
    )
    assert link_of({"URL": "https://example.org/a/b"}) == ("example.org", "https://example.org/a/b")
    assert link_of({"URL": "http://example.org"}) is None  # only https is opened
