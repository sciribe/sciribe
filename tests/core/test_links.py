"""Links (PLAN.md §2.9 Links, Phase 5 step 8): a span's address, written as \\href{…}{…}
or \\url{…}, read back from LaTeX, kept in the file and the Word view's JSON, and
tracked as text."""

from sciribe.core.document.model import Block, Change, Document, Span
from sciribe.core.document.prosemirror import blocks_from_json, document_to_json
from sciribe.core.fileformat.sciribe_file import _span, _span_json
from sciribe.core.latex.parser import parse_chunk
from sciribe.core.latex.writer import document_preamble, inline, write_document
from sciribe.services.document import DocumentService

URL = "https://example.org/a_b?x=1&y=2"


def test_href_and_url_round_trip():
    block = parse_chunk(
        r"See \href{https://ex.org/p\%20q\#s}{the \textbf{site}} or \url{" + URL + "}."
    )
    assert [(s.text, s.bold, s.link) for s in block.spans] == [
        ("See ", False, None),
        ("the ", False, "https://ex.org/p%20q#s"),
        ("site", True, "https://ex.org/p%20q#s"),
        (" or ", False, None),
        (URL, False, URL),
        (".", False, None),
    ]
    assert inline(block.spans) == (
        r"See \href{https://ex.org/p\%20q\#s}{the \textbf{site}} or \url{" + URL + "}."
    )


def test_a_formatted_address_is_an_href():
    spans = [Span(URL, bold=True, link=URL)]
    assert (
        inline(spans)
        == rf"\href{{{URL}}}{{\textbf{{{URL.replace('_', r'\_').replace('&', r'\&')}}}}}"
    )


def test_two_links_side_by_side_stay_apart():
    spans = [Span("a", link="https://a.org"), Span("b", link="https://b.org")]
    assert inline(spans) == r"\href{https://a.org}{a}\href{https://b.org}{b}"


def test_file_and_word_view_round_trip():
    span = Span("site", italic=True, link="https://ex.org")
    assert _span(_span_json(span)) == span
    doc = Document([Block("paragraph", [Span("See "), span, Span(".")])])
    json = document_to_json(doc)
    node = json["content"][0]["content"][1]
    assert {"type": "link", "attrs": {"href": "https://ex.org"}} in node["marks"]
    assert blocks_from_json(json)[0].spans == doc.blocks[0].spans


def test_a_link_changes_the_block():
    a = Block("paragraph", [Span("site")])
    b = Block("paragraph", [Span("site", link="https://ex.org")])
    assert a.content_hash() != b.content_hash()


def test_hyperref_in_the_preamble():
    assert "\\usepackage{hyperref}\n\\hypersetup{hidelinks}" in document_preamble(Document([]))


def test_tracked_text_in_a_link_through_the_latex_view():
    ins = Change("insertion", "c1", "Ada")
    dele = Change("deletion", "c2", "Ada")
    link = "https://ex.org"
    doc = Document(
        [
            Block(
                "paragraph",
                [
                    Span("See "),
                    Span("the ", link=link),
                    Span("new ", link=link, change=ins),
                    Span("old ", link=link, change=dele),
                    Span("site", link=link),
                    Span("."),
                ],
            )
        ]
    )
    docs = DocumentService(doc)
    source = docs.latex_source()
    assert r"See \href{https://ex.org}{the new }\href{https://ex.org}{site}." in source
    changes = docs.latex_changes()
    assert docs.update_from_latex(source, changes).ok
    spans = docs.document.blocks[0].spans
    assert [(s.text, s.link, s.change and s.change.kind) for s in spans] == [
        ("See ", None, None),
        ("the ", link, None),
        ("new ", link, "insertion"),
        ("old ", link, "deletion"),
        ("site", link, None),
        (".", None, None),
    ]


def test_the_preview_marks_inserted_link_text_outside_the_link():
    ins = Change("insertion", "c1", "Ada")
    doc = Document(
        [
            Block(
                "paragraph",
                [
                    Span("the ", link="https://ex.org"),
                    Span("new", link="https://ex.org", change=ins),
                ],
            )
        ]
    )
    latex = write_document(doc, marks=True).text
    assert r"\href{https://ex.org}{the }\scins{c1}{new}" in latex


def test_only_web_and_mail_links_open(monkeypatch):
    from sciribe.services import system

    opened: list[str] = []
    monkeypatch.setattr(system.webbrowser, "open", opened.append)
    for url in (
        "https://a.org",
        "http://b.org",
        "mailto:a@b.org",
        "file:///etc/passwd",
        "javascript:x",
    ):
        system.open_user_link(url)
    assert opened == ["https://a.org", "http://b.org", "mailto:a@b.org"]
