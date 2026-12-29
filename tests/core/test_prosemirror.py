from sciribe.core.document.model import Block, Change, Document, ListItem, Span
from sciribe.core.document.prosemirror import blocks_from_json, document_to_json


def test_round_trip_keeps_ids_marks_and_changes() -> None:
    change = Change("insertion", "c1", "AI")
    doc = Document(
        [
            Block("heading", [Span("Intro")], level=2, id="h"),
            Block(
                "paragraph",
                [
                    Span("a "),
                    Span("b", bold=True),
                    Span(" new", change=change),
                    Span("u", underline=True),
                    Span("s", strike=True),
                    Span("2", script="sub"),
                    Span("3", script="super"),
                ],
                id="p",
            ),
            Block("latex", source="$x$", id="l"),
        ]
    )
    blocks = blocks_from_json(document_to_json(doc))
    assert [b.id for b in blocks] == ["h", "p", "l"]
    assert blocks[0].level == 2
    assert blocks[1].spans == doc.blocks[1].spans
    assert blocks[2].source == "$x$"


def test_duplicate_or_missing_ids_get_new_ones() -> None:
    json = {
        "type": "doc",
        "content": [
            {"type": "paragraph", "attrs": {"id": "x"}},
            {"type": "paragraph", "attrs": {"id": "x"}},
            {"type": "paragraph"},
        ],
    }
    ids = [b.id for b in blocks_from_json(json)]
    assert ids[0] == "x" and len(set(ids)) == 3


def test_deleted_text_is_not_part_of_the_accepted_text() -> None:
    block = Block("paragraph", [Span("old", change=Change("deletion", "c", "AI")), Span("new")])
    assert block.text == "new"


def test_colour_and_highlight_marks_round_trip() -> None:
    spans = [Span("plain "), Span("marked", bold=True, color="blue", highlight="yellow")]
    doc = Document([Block("paragraph", spans, id="p")])
    json = document_to_json(doc)
    marks = json["content"][0]["content"][1]["marks"]
    assert {"type": "textColor", "attrs": {"color": "blue"}} in marks
    assert {"type": "highlight", "attrs": {"color": "yellow"}} in marks
    assert blocks_from_json(json)[0].spans == spans


def test_nested_list_round_trip() -> None:
    items = [
        ListItem([Span("a")], 0, True),
        ListItem([Span("b", italic=True)], 1, False),
        ListItem([Span("c")], 2, True),
        ListItem([Span("d")], 0, True),
    ]
    doc = Document([Block("list", items=items, id="L")])
    json = document_to_json(doc)
    assert json["content"][0]["type"] == "orderedList"
    (block,) = blocks_from_json(json)
    assert block.id == "L" and block.items == items


def test_list_level_jumps_are_normalized() -> None:
    items = [ListItem([Span("a")], 0), ListItem([Span("b")], 3)]
    (block,) = blocks_from_json(document_to_json(Document([Block("list", items=items)])))
    assert [i.level for i in block.items] == [0, 1]


def test_alignment_round_trip() -> None:
    doc = Document(
        [
            Block("paragraph", [Span("x")], id="p", align="center"),
            Block("list", items=[ListItem([Span("y")])], id="l", align="justify"),
            Block("paragraph", [Span("z")], id="q"),
        ]
    )
    json = document_to_json(doc)
    assert json["content"][0]["attrs"]["align"] == "center"
    assert "align" not in json["content"][2]["attrs"]
    assert [b.align for b in blocks_from_json(json)] == ["center", "justify", None]


def test_page_break_round_trip() -> None:
    doc = Document([Block("paragraph", [Span("a")], id="p"), Block("pagebreak", id="pb")])
    json = document_to_json(doc)
    assert json["content"][1] == {"type": "pageBreak", "attrs": {"id": "pb"}}
    assert [b.type for b in blocks_from_json(json)] == ["paragraph", "pagebreak"]


def test_line_breaks_are_hard_breaks() -> None:
    change = Change("insertion", "c1", "AI")
    doc = Document(
        [
            Block("paragraph", [Span("a\nb", bold=True), Span("\nc", change=change)], id="p"),
            Block("heading", [Span("t")], level=1, id="h"),
        ]
    )
    json = document_to_json(doc)
    bold = [{"type": "bold"}]
    assert json["content"][0]["content"][:3] == [
        {"type": "text", "text": "a", "marks": bold},
        {"type": "hardBreak", "marks": bold},
        {"type": "text", "text": "b", "marks": bold},
    ]
    assert blocks_from_json(json)[0].spans == doc.blocks[0].spans
    json["content"][1]["content"] = [
        {"type": "text", "text": "t"},
        {"type": "hardBreak"},
        {"type": "text", "text": "u"},
    ]
    assert blocks_from_json(json)[1].text == "t u"  # a heading is one line


def test_quotation_round_trip() -> None:
    quote = Block("quote", paragraphs=[[Span("a "), Span("b", bold=True)], [], [Span("c")]], id="q")
    json = document_to_json(Document([quote]))
    node = json["content"][0]
    assert node["type"] == "blockquote" and node["attrs"]["id"] == "q"
    assert [p["type"] for p in node["content"]] == ["paragraph"] * 3
    (block,) = blocks_from_json(json)
    assert block.type == "quote" and block.id == "q"
    assert block.paragraphs == quote.paragraphs
    assert block.text == "a b\n\nc"


def test_empty_quotation_keeps_one_paragraph() -> None:
    json = document_to_json(Document([Block("quote", id="q")]))
    assert json["content"][0]["content"] == [{"type": "paragraph"}]
    (block,) = blocks_from_json(json)
    assert block.paragraphs == [[]]


def test_fields_round_trip_and_body_after_them() -> None:
    doc = Document(
        [
            Block("title", [Span("A title")], id="t"),
            Block("abstract", paragraphs=[[Span("Short.")], []], id="a"),
        ]
    )
    json = document_to_json(doc)
    assert [n["type"] for n in json["content"]] == ["title", "abstract", "paragraph"]
    blocks = blocks_from_json(json)
    assert blocks[0].type == "title" and blocks[0].spans == [Span("A title")]
    assert blocks[1].type == "abstract" and blocks[1].paragraphs == [[Span("Short.")], []]
    assert blocks[2].type == "paragraph"


def test_keywords_chips_and_typed_text() -> None:
    label = {"type": "text", "text": "Index Terms—", "marks": [{"type": "fieldLabel"}]}
    node = {
        "type": "keywords",
        "attrs": {"id": "k"},
        "content": [
            label,
            {"type": "keyword", "attrs": {"text": "LLM"}},
            {"type": "text", "text": "editing, review "},  # typed, not yet chips
        ],
    }
    (block,) = blocks_from_json({"type": "doc", "content": [node]})
    assert block.keywords == ["LLM", "editing", "review"]
    assert block.spans == [Span("Index Terms—", label=True)]
    out = document_to_json(Document([block]))["content"][0]
    assert [c["type"] for c in out["content"]] == ["text", "keyword", "keyword", "keyword"]


def test_authors_round_trip() -> None:
    from sciribe.core.document.model import Affiliation, Author

    block = Block(
        "authors",
        authors=[Author("Ada", email="a@x.org", affiliations=["a1"])],
        affiliations=[Affiliation("a1", organisation="UiS")],
        id="au",
    )
    node = document_to_json(Document([block]))["content"][0]
    assert node["type"] == "authors" and node["attrs"]["data"]["authors"][0]["name"] == "Ada"
    assert blocks_from_json({"type": "doc", "content": [node]}) == [block]


def test_latex_pieces_round_trip() -> None:
    spans = [
        Span("see "),
        Span(r"\cite{a}", latex=True),
        Span(r"$x$", latex=True, bold=True),
        Span(" end"),
    ]
    doc = Document([Block("paragraph", spans)])
    content = document_to_json(doc)["content"][0]["content"]
    assert content[1] == {"type": "latexInline", "attrs": {"source": r"\cite{a}"}}
    assert content[2]["marks"] == [{"type": "bold"}]
    assert blocks_from_json(document_to_json(doc))[0].spans == spans


def test_heading_role_round_trip() -> None:
    doc = Document(
        [
            Block("heading", [Span("Setup")], level=1, id="h", role="methods"),
            Block("heading", [Span("Other")], level=1, id="g"),
        ]
    )
    json = document_to_json(doc)
    assert json["content"][0]["attrs"]["role"] == "methods"
    assert [b.role for b in blocks_from_json(json)] == ["methods", ""]


def test_the_last_literature_review_heading_round_trip() -> None:
    block = Block("heading", [Span("Prior Systems")], level=1, id="h")
    block.last_review = True
    json = document_to_json(Document([block]))
    assert json["content"][0]["attrs"]["lastReview"] is True
    assert blocks_from_json(json)[0].last_review
