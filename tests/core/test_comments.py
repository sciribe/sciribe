"""Comments (PLAN.md §2.4): their passages, the Word view's JSON, the file and the LaTeX view."""

import zipfile
from pathlib import Path

from sciribe.core.document.model import Block, Comment, Document, Reply, Span
from sciribe.core.document.prosemirror import blocks_from_json, comments_from_doc, document_to_json
from sciribe.core.fileformat.sciribe_file import content_key, read, write
from sciribe.services.document import DocumentService


def commented() -> Document:
    return Document(
        [
            Block("keywords", keywords=["soil", "drought"], keyword_comments=[(), ("c2",)]),
            Block(
                "paragraph", [Span("The soil "), Span("dries", comments=("c1",)), Span(" fast.")]
            ),
        ],
        comments=[
            Comment(
                "c1",
                "Ada",
                "2026-12-14T10:00:00Z",
                "Too vague.",
                replies=[
                    Reply("Bo", "2026-12-14T10:05:00Z", "Agreed.", id="r1"),
                ],
            ),
            Comment("c2", "AI", "2026-12-14T10:01:00Z", "A broader term?", resolved=True),
            Comment("gone", "Ada", "2026-12-14T10:02:00Z", "Its text was deleted."),
        ],
    )


def test_word_json_round_trip_keeps_passages_and_comments() -> None:
    document = commented()
    data = document_to_json(document)
    assert [c["id"] for c in data["attrs"]["comments"]] == ["c1", "c2"]  # not "gone"
    blocks = blocks_from_json(data)
    assert blocks[1].spans[1] == Span("dries", comments=("c1",))
    assert blocks[0].keyword_comments == [(), ("c2",)]
    comments = comments_from_doc(data)
    assert comments[0].replies[0].text == "Agreed." and comments[1].resolved


def test_overlapping_comments_are_read_from_marks() -> None:
    data = {
        "type": "doc",
        "content": [
            {
                "type": "paragraph",
                "content": [
                    {
                        "type": "text",
                        "text": "in ",
                        "marks": [{"type": "comment", "attrs": {"id": "a"}}],
                    },
                    {
                        "type": "text",
                        "text": "arid",
                        "marks": [
                            {"type": "comment", "attrs": {"id": "b"}},
                            {"type": "comment", "attrs": {"id": "a"}},
                        ],
                    },
                ],
            }
        ],
    }
    spans = blocks_from_json(data)[0].spans
    assert [(s.text, s.comments) for s in spans] == [("in ", ("a",)), ("arid", ("a", "b"))]


def test_comments_are_saved_without_those_whose_text_is_gone(tmp_path: Path) -> None:
    path = tmp_path / "c.sciribe"
    write(commented(), path)
    with zipfile.ZipFile(path) as zf:
        assert "comments.json" in zf.namelist()
    document = read(path).document
    assert [c.id for c in document.comments] == ["c1", "c2"]
    assert document.comments[0].replies[0].author == "Bo"
    assert document.blocks[1].spans[1].comments == ("c1",)
    assert document.blocks[0].keyword_comments == [(), ("c2",)]
    # No comments, no comments.json; a comment changes what is saved.
    write(Document([Block("paragraph", [Span("x")])]), path)
    with zipfile.ZipFile(path) as zf:
        assert "comments.json" not in zf.namelist()
    plain = commented()
    plain.comments[0].text = "Changed."
    assert content_key(plain) != content_key(commented())


def test_a_passage_rewritten_in_latex_keeps_its_comment_on_the_first_word() -> None:
    docs = DocumentService(commented())
    source = docs.latex_source()
    assert "dries" in source
    result = docs.update_from_latex(source.replace("The soil dries fast.", "Wet soil stays."))
    assert result.ok
    block = next(b for b in docs.document.blocks if b.type == "paragraph")
    assert [(s.text, s.comments) for s in block.spans if s.comments] == [("Wet", ("c1",))]
    assert [c.id for c in docs.document.anchored_comments()] == ["c1", "c2"]


def test_an_ask_comment_keeps_its_question(tmp_path: Path) -> None:
    document = commented()
    document.comments[1].question = "Is this a good term?"
    path = tmp_path / "q.sciribe"
    write(document, path)
    assert read(path).document.comments[1].question == "Is this a good term?"
    assert comments_from_doc(document_to_json(document))[1].question == "Is this a good term?"
