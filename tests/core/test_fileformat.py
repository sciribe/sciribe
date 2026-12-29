import json
import zipfile
from pathlib import Path

import pytest

from sciribe.core.document.model import Block, Change, Document, ListItem, Span
from sciribe.core.document.sample import sample_document
from sciribe.core.fileformat.sciribe_file import (
    FileFormatError,
    content_key,
    document_title,
    read,
    suggested_filename,
    write,
)


def full_document() -> Document:
    change = Change("insertion", "c1", "AI")
    return Document(
        [
            Block("heading", [Span("Intro")], level=2, id="h"),
            Block(
                "paragraph",
                [
                    Span("plain "),
                    Span("bold", bold=True, color="blue"),
                    Span(" new\nline", change=change, highlight="yellow"),
                    Span(" under", underline=True),
                    Span(" struck", strike=True),
                    Span("2", script="sub"),
                    Span("n", script="super", italic=True),
                ],
                id="p",
                align="center",
            ),
            Block("list", items=[ListItem([Span("a")]), ListItem([Span("b")], 1, True)], id="l"),
            Block("quote", paragraphs=[[Span("quoted", italic=True)], [], [Span("two")]], id="q"),
            Block("latex", source="$x^2$", id="x"),
            Block("pagebreak", id="pb"),
            Block("paragraph", id="empty"),
        ],
        language="nb-NO",
        spellcheck=False,
        preamble="\\documentclass{article}",
    )


def test_round_trip_keeps_everything(tmp_path: Path) -> None:
    doc = full_document()
    path = tmp_path / "paper.sciribe"
    manifest = write(doc, path)
    loaded = read(path)
    assert loaded.document == doc
    assert content_key(loaded.document) == content_key(doc)
    assert loaded.manifest.document_id == doc.id == manifest.document_id
    assert loaded.manifest.title == "Intro"
    with zipfile.ZipFile(path) as zf:
        assert sorted(zf.namelist()) == [
            "document.json",
            "manifest.json",
            "templates/latex/preamble.tex",
        ]
        assert json.loads(zf.read("manifest.json"))["settings"]["language"] == "nb-NO"


def test_sample_paper_round_trip(tmp_path: Path) -> None:
    doc = sample_document()
    write(doc, tmp_path / "s.sciribe")
    assert read(tmp_path / "s.sciribe").document == doc


def test_created_date_is_kept_on_later_saves(tmp_path: Path) -> None:
    path = tmp_path / "p.sciribe"
    write(Document(), path, created="2026-01-01T00:00:00+00:00")
    assert read(path).manifest.created == "2026-01-01T00:00:00+00:00"


def test_files_that_cannot_be_opened(tmp_path: Path) -> None:
    (tmp_path / "text.sciribe").write_text("hello")
    with pytest.raises(FileFormatError, match="damaged or not"):
        read(tmp_path / "text.sciribe")
    with pytest.raises(FileFormatError, match="not found"):
        read(tmp_path / "missing.sciribe")
    newer = tmp_path / "newer.sciribe"
    write(Document(), newer)
    with zipfile.ZipFile(newer) as zf:
        manifest = json.loads(zf.read("manifest.json"))
        body = zf.read("document.json")
    manifest |= {"format_version": 99, "app_version": "9.0"}
    with zipfile.ZipFile(newer, "w") as zf:
        zf.writestr("manifest.json", json.dumps(manifest))
        zf.writestr("document.json", body)
    with pytest.raises(FileFormatError, match="Sciribe 9.0"):
        read(newer)


def test_a_failed_write_leaves_the_old_file(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "p.sciribe"
    write(Document([Block("paragraph", [Span("old")])]), path)
    monkeypatch.setattr("os.replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    with pytest.raises(OSError):
        write(Document([Block("paragraph", [Span("new")])]), path)
    assert read(path).document.blocks[0].text == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["p.sciribe"]  # no temporary file left


def test_title_and_file_name() -> None:
    doc = Document([Block("paragraph"), Block("paragraph", [Span("  Deep learning\nfor x")])])
    assert document_title(doc) == "Deep learning"
    assert document_title(Document()) == ""
    cited = Block("paragraph", [Span("Ties matter "), Span("\\cite[p.~5]{smith2021deep}")])
    assert document_title(Document([cited])) == "Ties matter"
    assert suggested_filename("") == "Untitled.sciribe"
    assert suggested_filename('A/B: "C"?') == "A B C.sciribe"
    long = "Large language models for scientific writing: a study of many things at once"
    name = suggested_filename(long)
    assert name == "Large language models for scientific writing a study of many.sciribe"
    assert len(name) - len(".sciribe") <= 60
    assert suggested_filename("x" * 80) == "x" * 60 + ".sciribe"
    assert suggested_filename("con") == "Untitled.sciribe"
    assert suggested_filename("Ends with dots...") == "Ends with dots.sciribe"


def test_content_key_ignores_what_the_word_view_adds() -> None:
    doc = Document([Block("paragraph", [Span("a")], id="p1")])
    key = content_key(doc)
    assert content_key(Document([Block("paragraph", [Span("a")], id="other")])) == key
    doc.blocks.append(Block("paragraph"))
    assert content_key(doc) == key
    doc.blocks.append(Block("paragraph", [Span("b")]))
    assert content_key(doc) != key
    assert content_key(Document(spellcheck=False)) != content_key(Document())


def test_fields_round_trip_and_title(tmp_path: Path) -> None:
    doc = Document(
        [
            Block("title", [Span("Field  title")]),
            Block("abstract", paragraphs=[[Span("Short.")]]),
            Block("paragraph", [Span("First line")]),
        ]
    )
    write(doc, tmp_path / "f.sciribe")
    assert read(tmp_path / "f.sciribe").document == doc
    assert document_title(doc) == "Field title"
    doc.blocks[0].spans = []
    assert document_title(doc) == "First line"  # an empty title: the first line


def test_authors_round_trip(tmp_path: Path) -> None:
    from sciribe.core.document.model import Affiliation, Author

    authors = Block(
        "authors",
        authors=[Author("Ada", email="", affiliations=["a1"], corresponding=True), Author("Bo")],
        affiliations=[Affiliation("a1", organisation="UiS", country="Norway")],
    )
    hand = Block("authors", source="\\author{X}")
    for block in (authors, hand):
        doc = Document([block])
        write(doc, tmp_path / "a.sciribe")
        assert read(tmp_path / "a.sciribe").document == doc


def test_abstract_length_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "a.sciribe"
    write(Document(abstract_words=150, max_keywords=5), path)
    assert read(path).document.abstract_words == 150
    assert read(path).document.max_keywords == 5
    write(Document(), path)
    assert read(path).document.abstract_words is None
    assert read(path).document.max_keywords is None
    # A different length is a change to save.
    assert content_key(Document(abstract_words=150)) != content_key(Document())


def test_suggested_keywords_round_trip(tmp_path: Path) -> None:
    from sciribe.core.document.prosemirror import blocks_from_json, document_to_json

    change = Change("insertion", "c1-1", "AI")
    block = Block("keywords", keywords=["soil", "drought"], keyword_changes=[None, change])
    path = tmp_path / "k.sciribe"
    write(Document(blocks=[block, Block("paragraph", [Span("x")])]), path)
    loaded = read(path).document
    assert loaded.blocks[0].keyword_changes == [None, change]
    assert loaded.pending_changes() == {"c1-1"}
    # Through the Word view and back.
    again = blocks_from_json(document_to_json(loaded))[0]
    assert again.keywords == ["soil", "drought"]
    assert again.keyword_changes == [None, change]


def test_track_changes_is_saved_with_the_paper(tmp_path: Path) -> None:
    path = tmp_path / "t.sciribe"
    write(Document(track_changes=True), path)
    assert read(path).document.track_changes is True
    write(Document(), path)
    assert read(path).document.track_changes is False
    assert content_key(Document(track_changes=True)) != content_key(Document())


def test_latex_pieces_are_saved(tmp_path: Path) -> None:
    spans = [Span("see "), Span(r"\cite{a}", latex=True), Span(" end")]
    doc = Document([Block("paragraph", spans)])
    write(doc, tmp_path / "p.sciribe")
    assert read(tmp_path / "p.sciribe").document.blocks[0].spans == spans


def test_a_heading_role_is_saved(tmp_path: Path) -> None:
    doc = Document([Block("heading", [Span("Setup")], level=1, id="h", role="methods")])
    write(doc, tmp_path / "r.sciribe")
    assert read(tmp_path / "r.sciribe").document.blocks[0].role == "methods"


def test_the_last_literature_review_heading_is_saved(tmp_path: Path) -> None:
    block = Block("heading", [Span("Prior Systems")], level=1, id="h")
    block.last_review = True
    write(Document([block]), tmp_path / "l.sciribe")
    assert read(tmp_path / "l.sciribe").document.blocks[0].last_review


@pytest.mark.filterwarnings("ignore:Duplicate name")
def test_checked_citations_round_trip(tmp_path: Path) -> None:
    doc = full_document()
    doc.checked_citations = ["a1b2c3d4e5f60718", "0123456789abcdef"]
    path = tmp_path / "paper.sciribe"
    write(doc, path)
    assert read(path).document.checked_citations == doc.checked_citations
    with zipfile.ZipFile(path, "a") as zf:
        zf.writestr("checked.json", "{damaged")  # a second entry: read as damaged
    assert read(path).document.checked_citations == []  # checked again, the paper opens
