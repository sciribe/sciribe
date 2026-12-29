"""Comments in the LaTeX view (PLAN.md §2.4, step 8a-2): found on the source by their
words, and put back on their words when the view is read in."""

from sciribe.core.document.model import Block, Comment, Document, Span
from sciribe.core.latex.comments import comment_text, plain_text
from sciribe.services.document import DocumentService


def paper() -> Document:
    return Document(
        [
            Block("keywords", keywords=["soil", "drought"], keyword_comments=[(), ("k",)]),
            Block(
                "paragraph",
                [
                    Span("The soil dries. The soil "),
                    Span("dries", bold=True, comments=("c1",)),
                    Span(" fast & "),
                    Span("hard", comments=("c2",)),
                    Span("."),
                ],
            ),
            Block(
                "paragraph",
                [
                    Span("Weak ties ", comments=("c3",)),
                    Span("spread", italic=True, comments=("c3",)),
                    Span(" news to 50%.", comments=("c3",)),
                ],
            ),
        ],
        comments=[
            Comment("k", "Ada", "2026-12-16T10:00:00Z", "Broader?"),
            Comment("c1", "Ada", "2026-12-16T10:00:00Z", "Why?"),
            Comment("c2", "Ada", "2026-12-16T10:00:00Z", "Vague."),
            Comment("c3", "AI", "2026-12-16T10:00:00Z", "Cite Granovetter."),
        ],
    )


def shown(docs: DocumentService) -> tuple[dict, dict[str, str]]:
    data = docs.latex_changes()
    text = data["text"]
    return data, {r["id"]: text[r["from"] : r["to"]] for r in data["commentRanges"]}


def spans_of(docs: DocumentService, n: int) -> list[tuple[str, tuple]]:
    block = [b for b in docs.document.blocks if b.type == "paragraph"][n]
    return [(s.text, s.comments) for s in block.spans]


def test_comments_are_found_on_the_source_through_formatting() -> None:
    data, places = shown(DocumentService(paper()))
    assert places == {
        "k": "drought",
        "c1": "dries",
        "c2": "hard",
        "c3": "Weak ties \\emph{spread} news to 50\\%.",
    }
    # The second "dries" (the bold one), not the first.
    c1 = next(r for r in data["commentRanges"] if r["id"] == "c1")
    assert data["text"][c1["from"] - 8 : c1["from"]] == "\\textbf{"
    assert [c["id"] for c in data["comments"]] == ["k", "c1", "c2", "c3"]


def test_a_rewritten_paragraph_keeps_its_comment_where_the_view_says() -> None:
    docs = DocumentService(paper())
    data, _ = shown(docs)
    text = data["text"]
    at = text.index("Weak ties ")
    edited = text[:at] + "Weak ties often " + text[at + len("Weak ties ") :]
    ranges = [{**r, "to": r["to"] + 6} if r["id"] == "c3" else r for r in data["commentRanges"]]
    result = docs.update_from_latex(edited, {**data, "text": edited, "commentRanges": ranges})
    assert result.ok
    assert spans_of(docs, 1) == [
        ("Weak ties often ", ("c3",)),
        ("spread", ("c3",)),
        (" news to 50%.", ("c3",)),
    ]


def test_replies_resolving_and_deleting_in_the_latex_view_reach_the_document() -> None:
    docs = DocumentService(paper())
    data, _ = shown(docs)
    comments = [c for c in data["comments"] if c["id"] != "c2"]
    comments[0] = {**comments[0], "resolved": True}
    assert docs.update_from_latex(data["text"], {**data, "comments": comments}).ok
    assert [c.id for c in docs.document.comments] == ["k", "c1", "c3"]
    assert docs.document.comments[0].resolved
    assert all("c2" not in s for _, s in spans_of(docs, 0))


def test_a_comment_whose_words_were_deleted_goes_with_them() -> None:
    docs = DocumentService(paper())
    data, _ = shown(docs)
    text = data["text"]
    c2 = next(r for r in data["commentRanges"] if r["id"] == "c2")
    edited = text[: c2["from"]] + "very" + text[c2["to"] :]
    ranges = [{**r, "to": r["from"]} if r["id"] == "c2" else r for r in data["commentRanges"]]
    assert docs.update_from_latex(edited, {**data, "text": edited, "commentRanges": ranges}).ok
    assert "c2" not in {c for _, s in spans_of(docs, 0) for c in s}
    assert [c.id for c in docs.document.anchored_comments()] == ["k", "c1", "c3"]


def test_without_places_the_old_words_or_the_first_word_hold_the_comment() -> None:
    docs = DocumentService(paper())
    text = docs.latex_source()
    edited = text.replace("fast \\& ", "fast and ")
    assert docs.update_from_latex(edited).ok
    assert ("hard", ("c2",)) in spans_of(docs, 0)


def test_plain_text_and_comment_text() -> None:
    assert plain_text("Weak \\emph{ties} at 5\\%") == "Weak ties at 5%"
    block = Block("paragraph", [Span("A "), Span("b", bold=True), Span(" c  d.")])
    assert comment_text(block, "x", "b c d")
    assert [(s.text, s.comments) for s in block.spans] == [
        ("A ", ()),
        ("b", ("x",)),
        (" c  d", ("x",)),
        (".", ()),
    ]
    assert not comment_text(block, "y", "zz")


def test_words_deleted_with_track_changes_keep_their_comment() -> None:
    docs = DocumentService(paper())
    data, _ = shown(docs)
    text = data["text"]
    c2 = next(r for r in data["commentRanges"] if r["id"] == "c2")
    edited = text[: c2["from"]] + text[c2["to"] :]
    changes = {
        **data,
        "text": edited,
        "ranges": [*data["ranges"], {"kind": "del", "key": "d1", "at": c2["from"]}],
        "authors": {"t1": "Ada"},
        "deleted": {"d1": {"id": "t1", "latex": "hard", "chip": ""}},
        "commentRanges": [
            {**r, "to": r["from"]} if r["id"] == "c2" else r for r in data["commentRanges"]
        ],
    }
    assert docs.update_from_latex(edited, changes).ok
    block = [b for b in docs.document.blocks if b.type == "paragraph"][0]
    struck = [s for s in block.spans if s.change and s.change.kind == "deletion"]
    assert [(s.text, s.comments) for s in struck] == [("hard", ("c2",))]


def test_a_comment_added_in_the_latex_view_goes_on_its_words() -> None:
    docs = DocumentService(paper())
    data, _ = shown(docs)
    text = data["text"]
    at = text.index("news to")
    new = {"id": "n1", "author": "Bo", "time": "2026-12-17T09:00:00Z", "text": "Which news?"}
    changes = {
        **data,
        "comments": [*data["comments"], new],
        "commentRanges": [*data["commentRanges"], {"id": "n1", "from": at, "to": at + 4}],
    }
    result = docs.update_from_latex(text, changes)
    assert result.ok and result.unplaced == []
    assert ("news", ("c3", "n1")) in spans_of(docs, 1)
    assert docs.document.comments[-1].text == "Which news?"
    # The paragraph's LaTeX is still the view's own.
    assert docs.latex_source() == text


def test_a_comment_on_latex_commands_only_cannot_be_placed() -> None:
    docs = DocumentService(paper())
    data, _ = shown(docs)
    text = data["text"]
    at = text.index("\\textbf{")
    new = {"id": "n2", "author": "Bo", "time": "2026-12-17T09:00:00Z", "text": "?"}
    changes = {
        **data,
        "comments": [*data["comments"], new],
        "commentRanges": [*data["commentRanges"], {"id": "n2", "from": at, "to": at + 8}],
    }
    result = docs.update_from_latex(text, changes)
    assert result.unplaced == ["n2"]
    assert "n2" not in {c.id for c in docs.document.comments}
