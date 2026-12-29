"""Pending changes in the LaTeX view (PLAN.md §2.4, step 10a): shown as ranges in
clean LaTeX, kept through edits, accepted and rejected there."""

from sciribe.core.document.model import Block, Change, Document, ListItem, Span
from sciribe.core.latex.tracked import extract, insert, strip
from sciribe.services.document import DocumentService


def ins(text, change_id, author="AI"):
    return Span(text, change=Change("insertion", change_id, author))


def dele(text, change_id, author="AI"):
    return Span(text, change=Change("deletion", change_id, author))


def paper():
    return Document(
        [
            Block("title", [Span("Soil "), ins("Moisture", "t1")]),
            Block(
                "keywords",
                keywords=["soil", "tillage", "drought"],
                keyword_changes=[
                    None,
                    Change("deletion", "k2", "Ada"),
                    Change("insertion", "k1", "AI"),
                ],
            ),
            Block(
                "paragraph",
                [
                    Span("We "),
                    dele("dont", "c1"),
                    ins("do not", "c1"),
                    Span(" expect "),
                    dele("a lot of ", "c2", "Ada"),
                    Span("change "),
                    Span("here", bold=True, change=Change("deletion", "c3", "AI")),
                    Span("."),
                ],
            ),
            Block("paragraph", [Span("Plain text.")]),
        ]
    )


def pending(docs):
    out = {}
    for block in docs.document.blocks:
        for spans in block.span_lists():
            for s in spans:
                if s.change:
                    out.setdefault((s.change.kind, s.change.change_id, s.change.author), "")
                    out[(s.change.kind, s.change.change_id, s.change.author)] += s.text
        for term, change in zip(block.keywords, block.keyword_changes, strict=False):
            if change:
                out[(change.kind, change.change_id, change.author)] = term
    return out


EXPECTED = {
    ("insertion", "t1", "AI"): "Moisture",
    ("deletion", "k2", "Ada"): "tillage",
    ("insertion", "k1", "AI"): "drought",
    ("deletion", "c1", "AI"): "dont",
    ("insertion", "c1", "AI"): "do not",
    ("deletion", "c2", "Ada"): "a lot of ",
    ("deletion", "c3", "AI"): "here",
}


def test_sentinels_round_trip():
    text = "a xb\n\nc dke"
    clean, ranges = extract(text)
    assert clean == strip(text) == "a b\n\nc de"
    assert insert(clean, ranges) == "a xb\n\nxc dke"


def test_the_view_shows_clean_latex_with_ranges():
    docs = DocumentService(paper())
    source = docs.latex_source()
    assert "" not in source and "" not in source
    assert "We do not expect change ." in source
    changes = docs.latex_changes()
    assert changes["text"] == source
    shown = {source[r["from"] : r["to"]] for r in changes["ranges"] if r["kind"] == "ins"}
    assert shown == {"Moisture", "do not", "drought"}
    deleted = {d["latex"] or d["chip"] for d in changes["deleted"].values()}
    assert deleted == {"dont", "a lot of ", "\\textbf{here}", "tillage"}
    assert changes["authors"]["c2"] == "Ada"


def test_unchanged_text_keeps_every_change():
    docs = DocumentService(paper())
    source = docs.latex_source()
    assert docs.update_from_latex(source, docs.latex_changes()).ok
    assert pending(docs) == EXPECTED


def test_an_edited_block_keeps_its_changes():
    docs = DocumentService(paper())
    source = docs.latex_source()
    changes = docs.latex_changes()
    # Type "really " before "do not" (outside the change) and " surely" inside it.
    at = source.index("do not")
    source2 = source[:at] + "really " + source[at : at + 6] + " surely" + source[at + 6 :]
    for r in changes["ranges"]:
        for k in ("from", "to", "at"):
            if k in r and r[k] >= at:
                r[k] += 7 + (7 if r[k] >= at + 6 and not (k == "to" and r[k] == at + 6) else 0)
        if r.get("kind") == "ins" and r["id"] == "c1":
            r["to"] = at + 7 + 6 + 7
    assert docs.update_from_latex(source2, changes).ok
    got = pending(docs)
    assert got[("insertion", "c1", "AI")] == "do not surely"
    assert got[("deletion", "c3", "AI")] == "here"
    para = docs.document.blocks[2]
    assert [s.bold for s in para.spans if s.change and s.change.change_id == "c3"] == [True]
    assert "".join(s.text for s in para.spans if not s.change).startswith("We really ")


def test_accept_and_reject_in_the_view():
    docs = DocumentService(paper())
    source = docs.latex_source()
    changes = docs.latex_changes()
    # Accept c1 (both parts): drop its ranges. Reject t1: remove its text and range.
    t1 = next(r for r in changes["ranges"] if r.get("id") == "t1")
    source2 = source[: t1["from"]] + source[t1["to"] :]
    cut = t1["to"] - t1["from"]
    keep = []
    for r in changes["ranges"]:
        if r.get("id") in ("c1", "t1"):
            continue
        if r["kind"] == "del" and changes["deleted"][r["key"]]["id"] == "c1":
            continue
        r = dict(r)
        for k in ("from", "to", "at"):
            if k in r and r[k] > t1["from"]:
                r[k] -= cut
        keep.append(r)
    changes["ranges"] = keep
    assert docs.update_from_latex(source2, changes).ok
    got = pending(docs)
    assert ("insertion", "c1", "AI") not in got and ("deletion", "c1", "AI") not in got
    assert ("insertion", "t1", "AI") not in got
    assert docs.document.blocks[0].text.strip() == "Soil"
    assert "We do not expect" in docs.latex_source()
    assert got[("deletion", "c2", "Ada")] == "a lot of "


def test_reject_a_deletion_brings_the_text_back():
    docs = DocumentService(paper())
    source = docs.latex_source()
    changes = docs.latex_changes()
    r = next(
        r
        for r in changes["ranges"]
        if r["kind"] == "del" and changes["deleted"][r["key"]]["id"] == "c2"
    )
    text = changes["deleted"][r["key"]]["latex"]
    source2 = source[: r["at"]] + text + source[r["at"] :]
    rest = []
    for x in changes["ranges"]:
        if x is r:
            continue
        x = dict(x)
        for k in ("from", "to", "at"):
            if k in x and x[k] > r["at"]:
                x[k] += len(text)
        rest.append(x)
    changes["ranges"] = rest
    assert docs.update_from_latex(source2, changes).ok
    assert "expect a lot of change" in docs.latex_source()
    assert ("deletion", "c2", "Ada") not in pending(docs)


def test_a_blank_line_inside_an_insertion_splits_it():
    docs = DocumentService(
        Document([Block("paragraph", [Span("A "), ins("new words here", "e1")])])
    )
    source = docs.latex_source()
    changes = docs.latex_changes()
    at = source.index("new words") + 4
    source2 = source[:at] + "\n\n" + source[at:]
    changes["ranges"][0]["to"] += 2
    assert docs.update_from_latex(source2, changes).ok
    paras = [b for b in docs.document.blocks if b.type == "paragraph"]
    assert [s.text for s in paras[1].spans if s.change] == ["words here"]
    assert [s.text.strip() for s in paras[0].spans if s.change] == ["new"]


def test_without_the_view_s_changes_an_edited_block_accepts_them():
    docs = DocumentService(paper())
    source = docs.latex_source().replace("Plain text.", "Plain text, edited.")
    assert docs.update_from_latex(source).ok
    assert pending(docs) == EXPECTED  # only the edited block was read again
    # And the view shows its marks again afterwards.
    assert docs.latex_changes()["ranges"]


# ---------------------------------------------------------------- LaTeX blocks
from sciribe.core.document.model import SourceChange, rejected_source, without_pending  # noqa: E402
from sciribe.core.document.prosemirror import blocks_from_json, document_to_json  # noqa: E402

RAW = "We do not expect change {\\small \\cite{smith2020}} here."


def raw_paper():
    return Document(
        [
            Block(
                "latex",
                source=RAW,
                source_changes=[
                    SourceChange("deletion", "r1", "AI", 3, 3, "dont"),
                    SourceChange("insertion", "r1", "AI", 3, 9),
                ],
            ),
            Block("paragraph", [Span("After.")]),
        ]
    )


def test_a_latex_block_keeps_its_changes_through_the_latex_view():
    docs = DocumentService(raw_paper())
    source = docs.latex_source()
    assert RAW in source
    changes = docs.latex_changes()
    shown = [source[r["from"] : r["to"]] for r in changes["ranges"] if r["kind"] == "ins"]
    assert shown == ["do not"]
    assert [d["latex"] for d in changes["deleted"].values()] == ["dont"]
    # Typing at the end of the block moves nothing.
    at = source.index("here.") + 5
    assert docs.update_from_latex(source[:at] + " Indeed." + source[at:], changes).ok
    block = docs.document.blocks[0]
    assert block.type == "latex" and block.source.endswith("here. Indeed.")
    assert [(c.kind, c.start, c.end, c.text) for c in block.source_changes] == [
        ("deletion", 3, 3, "dont"),
        ("insertion", 3, 9, ""),
    ]
    assert docs.document.pending_changes() == {"r1"}


def test_accepting_in_the_latex_view_clears_a_block_s_changes():
    docs = DocumentService(raw_paper())
    source = docs.latex_source()
    changes = docs.latex_changes()
    changes["ranges"] = []
    assert docs.update_from_latex(source, changes).ok
    assert docs.document.blocks[0].source_changes == []
    assert docs.document.blocks[0].source == RAW


def test_rejected_source_and_without_pending():
    block = raw_paper().blocks[0]
    assert rejected_source(block.source, block.source_changes) == RAW.replace("do not", "dont")
    assert without_pending(raw_paper()).blocks[0].source.startswith("We dont expect")
    assert not without_pending(raw_paper()).pending_changes()


def test_a_latex_block_s_changes_are_saved_and_reach_the_word_view(tmp_path):
    from sciribe.core.fileformat.sciribe_file import read, write

    path = tmp_path / "p.sciribe"
    write(raw_paper(), path)
    again = read(path).document.blocks[0]
    assert again.source_changes == raw_paper().blocks[0].source_changes
    back = blocks_from_json(document_to_json(raw_paper()))[0]
    assert back.source_changes == raw_paper().blocks[0].source_changes


def test_a_cite_block_from_before_is_read_as_a_paragraph_with_its_change():
    """A paragraph kept as a LaTeX block because of its \\cite (before step 10b-3) is
    text again once the LaTeX view is synced, its pending change kept."""
    paper = raw_paper()
    paper.blocks[0].source = "We do not expect change \\cite{smith2020} here."
    docs = DocumentService(paper)
    source = docs.latex_source()
    changes = docs.latex_changes()
    at = source.index("here.") + 5
    assert docs.update_from_latex(source[:at] + " Indeed." + source[at:], changes).ok
    block = docs.document.blocks[0]
    assert block.type == "paragraph"
    assert [(s.text, s.latex, s.change and s.change.kind) for s in block.spans] == [
        ("We ", False, None),
        ("dont", False, "deletion"),
        ("do not", False, "insertion"),
        (" expect change ", False, None),
        ("\\cite{smith2020}", True, None),
        (" here. Indeed.", False, None),
    ]


def test_a_list_or_heading_inserted_whole_is_one_not_a_latex_block():
    """Ask's new list in the LaTeX view is a list in the Word view, its items pending
    (step 10b-5), as a list made with the toolbar is."""
    docs = DocumentService(Document([Block("paragraph", [Span("Intro.")])]))
    source = docs.latex_source()
    changes = docs.latex_changes()
    new = "\\begin{enumerate}\n\\item x\n\\item y\n\\end{enumerate}\n\n\\section{New part}"
    at = source.index("Intro.") + 6
    edited = source[:at] + "\n\n" + new + source[at:]
    start = at + 2
    changes["ranges"] = [{"kind": "ins", "id": "c9", "from": start, "to": start + len(new)}]
    changes["authors"] = {"c9": "AI"}
    assert docs.update_from_latex(edited, changes).ok
    blocks = docs.document.blocks
    assert [b.type for b in blocks] == ["paragraph", "list", "heading"]
    assert [(s.text, s.change.change_id) for item in blocks[1].items for s in item.spans] == [
        ("x", "c9"),
        ("y", "c9"),
    ]
    assert blocks[1].items[0].ordered
    assert blocks[2].spans[0].change.kind == "insertion"


def test_a_block_inserted_whole_is_marked_whole_in_the_latex_view():
    """Shown again in the LaTeX view, Ask's list is one insertion, \\begin and \\item
    included, so rejecting it there leaves no empty list behind."""
    items = [ListItem([Span(t, change=Change("insertion", "c9", "AI"))], 0, True) for t in "xy"]
    docs = DocumentService(
        Document([Block("paragraph", [Span("Intro.")]), Block("list", items=items)])
    )
    source = docs.latex_source()
    changes = docs.latex_changes()
    shown = [source[r["from"] : r["to"]] for r in changes["ranges"] if r["kind"] == "ins"]
    assert shown == ["\\begin{enumerate}\n\\item x\n\\item y\n\\end{enumerate}"]
    # Rejected there: the inserted text goes, with the range.
    (r,) = changes["ranges"]
    rejected = source[: r["from"]] + source[r["to"] :]
    changes["ranges"] = []
    assert docs.update_from_latex(rejected, changes).ok
    assert [b.type for b in docs.document.blocks] == ["paragraph"]
