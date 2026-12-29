"""Conversion between the document model and the Word view's ProseMirror JSON.

The JSON shape is set by the TipTap schema in ui/components/src/word_editor.js.
"""

from __future__ import annotations

from typing import Any

from .model import (
    IMAGE_WIDTHS,
    MAX_LIST_LEVEL,
    TABLE_LINES,
    Block,
    Change,
    Comment,
    Document,
    ListItem,
    SourceChange,
    Span,
    authors_from_json,
    authors_json,
    change_from_json,
    change_json,
    comments_from_json,
    comments_json,
    fit_table,
    is_field,
    merge_spans,
    new_id,
    normalize_items,
)

Json = dict[str, Any]

LIST_NODES = {"bulletList": False, "orderedList": True}  # node type -> ordered


def comments_from_doc(doc_json: Json) -> list[Comment]:
    """The comments, kept on the Word view's document node (PLAN.md §2.4)."""
    return comments_from_json((doc_json.get("attrs") or {}).get("comments"))


def blocks_from_json(doc_json: Json) -> list[Block]:
    blocks: list[Block] = []
    seen: set[str] = set()
    for node in doc_json.get("content", []) or []:
        attrs = node.get("attrs") or {}
        block_id = attrs.get("id")
        if not block_id or block_id in seen:
            block_id = new_id()
        seen.add(block_id)
        kind = node.get("type")
        if kind == "pageBreak":
            blocks.append(Block("pagebreak", id=block_id))
        elif kind == "columnBreak":
            blocks.append(Block("columnbreak", id=block_id))
        elif kind == "latexBlock":
            blocks.append(
                Block(
                    "latex",
                    source=attrs.get("source", ""),
                    source_changes=[SourceChange.from_json(c) for c in attrs.get("changes") or []],
                    id=block_id,
                )
            )
        elif kind == "statement":
            # Its body: paragraphs, lists and equations (step 4b-1b).
            children = blocks_from_json({"content": node.get("content") or []})
            if not children or children[0].type != "paragraph":
                children.insert(0, Block("paragraph"))
            blocks.append(
                Block(
                    "statement",
                    children=children,
                    env=str(attrs.get("env") or "theorem"),
                    title=str(attrs.get("title") or ""),
                    key=str(attrs.get("key") or ""),
                    change=change_from_json(attrs.get("change")),
                    id=block_id,
                )
            )
        elif kind in ("blockquote", "abstract"):
            paragraphs = [_spans(child) for child in node.get("content", []) or []]
            kind = "quote" if kind == "blockquote" else "abstract"
            blocks.append(Block(kind, paragraphs=paragraphs or [[]], id=block_id))
        elif kind == "title":
            blocks.append(Block("title", _spans(node), id=block_id))
        elif kind == "authors":
            authors, affiliations = authors_from_json(attrs.get("data"))
            source = str(attrs.get("source") or "")
            blocks.append(
                Block(
                    "authors",
                    authors=authors,
                    affiliations=affiliations,
                    source=source,
                    id=block_id,
                )
            )
        elif kind == "keywords":
            label, terms, changes, comments = _keywords(node)
            blocks.append(
                Block(
                    "keywords",
                    label,
                    keywords=terms,
                    keyword_changes=changes,
                    keyword_comments=comments,
                    id=block_id,
                )
            )
        elif kind in LIST_NODES:
            items = _list_items(node, 0)
            blocks.append(Block("list", items=items, id=block_id, align=_align(attrs)))
        elif kind == "heading":
            level = int(attrs.get("level", 1))
            spans = [s.with_text(s.text.replace("\n", " ")) for s in _spans(node)]
            role = str(attrs.get("role") or "")
            block = Block("heading", merge_spans(spans), level=level, id=block_id, role=role)
            block.key = str(attrs.get("key") or "")
            block.last_review = bool(attrs.get("lastReview"))
            blocks.append(block)
        elif kind == "figure":
            # An image with its caption (Phase 5 step 1); the file is in Document.assets.
            spans = [s.with_text(s.text.replace("\n", " ")) for s in _spans(node)]
            width = attrs.get("width")
            blocks.append(
                Block(
                    "image",
                    merge_spans(spans),
                    id=block_id,
                    asset=str(attrs.get("asset") or ""),
                    width=width if width in IMAGE_WIDTHS else 100,
                    wide=attrs.get("wide") is True,
                    key=str(attrs.get("key") or ""),
                    placement=str(attrs.get("placement") or ""),
                    change=change_from_json(attrs.get("change")),
                )
            )
        elif kind == "tableFigure":
            blocks.append(_table_block(node, block_id))
        elif kind == "references":
            # The References section: its heading's text (the list is drawn).
            spans = [s.with_text(s.text.replace("\n", " ")) for s in _spans(node)]
            blocks.append(Block("references", merge_spans(spans), id=block_id))
        else:
            # Anything else (only paragraphs in Phase 0) is read as a paragraph.
            blocks.append(Block("paragraph", _spans(node), id=block_id, align=_align(attrs)))
    return blocks


# A table cell's alignment in the Word view and its column's letter in LaTeX.
CELL_ALIGNS = {"left": "l", "center": "c", "right": "r"}


def _table_block(node: Json, block_id: str) -> Block:
    """A table (Phase 5 step 3): the caption node, then the table of rows of cells,
    each cell one paragraph, a merged cell with its colspan and rowspan (step 3c),
    placed on the grid as prosemirror-tables does; a column's alignment is its first
    cell's that is one column wide."""
    attrs = node.get("attrs") or {}
    caption: list[Span] = []
    placed: dict[tuple[int, int], tuple[list[Span], int, int, str]] = {}
    taken: set[tuple[int, int]] = set()
    height = width = 0
    for child in node.get("content", []) or []:
        if child.get("type") == "tableCaption":
            caption = [s.with_text(s.text.replace("\n", " ")) for s in _spans(child)]
        elif child.get("type") == "table":
            for r, row in enumerate(child.get("content", []) or []):
                height = r + 1
                c = 0
                for cell in row.get("content", []) or []:
                    while (r, c) in taken:
                        c += 1
                    cell_attrs = cell.get("attrs") or {}
                    across = max(1, int(cell_attrs.get("colspan") or 1))
                    down = max(1, int(cell_attrs.get("rowspan") or 1))
                    paras = cell.get("content", []) or []
                    spans = [s for para in paras for s in _spans(para)]
                    text = merge_spans([s.with_text(s.text.replace("\n", " ")) for s in spans])
                    align = CELL_ALIGNS.get(cell_attrs.get("align") or "", "l")
                    placed[(r, c)] = (text, across, down, align)
                    for rr in range(r, r + down):
                        for cc in range(c, c + across):
                            taken.add((rr, cc))
                    c += across
                    width = max(width, c)
    height = max([height] + [r + 1 for r, _ in taken])
    n = max(1, width)
    columns = []
    for c in range(n):
        found = next(
            (
                placed[(r, c)][3]
                for r in range(height)
                if (r, c) in placed and placed[(r, c)][1] == 1
            ),
            "l",
        )
        columns.append(found)
    paragraphs: list[list[Span]] = []
    cell_spans: list[tuple[int, int]] = []
    for r in range(height):
        for c in range(n):
            if (r, c) in placed:
                text, across, down, _ = placed[(r, c)]
                across, down = min(across, n - c), min(down, height - r)
                paragraphs.append(text)
                cell_spans.append((across, down))
            else:
                paragraphs.append([])
                cell_spans.append((0, 0) if (r, c) in taken else (1, 1))
    lines = attrs.get("lines")
    return fit_table(
        Block(
            "table",
            merge_spans(caption),
            id=block_id,
            paragraphs=paragraphs,
            columns=columns,
            lines=lines if lines in TABLE_LINES else "booktabs",
            wide=attrs.get("wide") is True,
            key=str(attrs.get("key") or ""),
            placement=str(attrs.get("placement") or ""),
            cell_spans=cell_spans if any(c != (1, 1) for c in cell_spans) else [],
            change=change_from_json(attrs.get("change")),
        )
    )


def _table_json(block: Block) -> Json:
    aligns = {v: k for k, v in CELL_ALIGNS.items()}
    n = max(1, len(block.columns))
    header = block.header_rows
    rows = []
    for r, row in enumerate(block.rows):
        cells = []
        for c, spans in enumerate(row):
            across, down = block.cell_span(r * n + c)
            if (across, down) == (0, 0):
                continue  # covered by a merged cell
            paragraph: Json = {"type": "paragraph"}
            content = [x for s in spans if s.text or s.note is not None for x in _span_json(s)]
            if content:
                paragraph["content"] = content
            cell_attrs: Json = {"align": aligns.get(block.columns[c], "left")}
            if across > 1:
                cell_attrs["colspan"] = across
            if down > 1:
                cell_attrs["rowspan"] = down
            cells.append(
                {
                    "type": "tableHeader" if r < header else "tableCell",
                    "attrs": cell_attrs,
                    "content": [paragraph],
                }
            )
        rows.append({"type": "tableRow", "content": cells})
    caption: Json = {"type": "tableCaption"}
    content = [x for s in block.spans if s.text or s.note is not None for x in _span_json(s)]
    if content:
        caption["content"] = content
    attrs = {"id": block.id, "key": block.key, "wide": block.wide, "lines": block.lines}
    if block.placement:
        attrs["placement"] = block.placement
    if block.change:
        attrs["change"] = change_json(block.change)
    return {
        "type": "tableFigure",
        "attrs": attrs,
        "content": [caption, {"type": "table", "content": rows}],
    }


ALIGNS = {"left", "center", "right", "justify"}


def _align(attrs: Json) -> str | None:
    value = attrs.get("align")
    return value if value in ALIGNS else None


def _list_items(list_node: Json, level: int) -> list[ListItem]:
    """Flatten a (nested) list into items with their nesting level."""
    ordered = LIST_NODES.get(list_node.get("type"), False)
    items: list[ListItem] = []
    for item in list_node.get("content", []) or []:
        spans: list[Span] = []
        nested: list[ListItem] = []
        for child in item.get("content", []) or []:
            if child.get("type") in LIST_NODES:
                nested += _list_items(child, level + 1)
            else:
                # An item holds one paragraph; any further ones join it with a space.
                if spans:
                    spans.append(Span(" "))
                spans += _spans(child)
        items.append(ListItem(merge_spans(spans), min(level, MAX_LIST_LEVEL), ordered))
        items += nested
    return items


def _spans(node: Json) -> list[Span]:
    spans: list[Span] = []
    for child in node.get("content", []) or []:
        # A line break (Shift+Enter) is "\n" in the span text, with its marks.
        kind = child.get("type")
        if kind == "footnote":
            # A footnote (step 7a): its own text inside, tracked as a whole.
            change = None
            for mark in child.get("marks", []) or []:
                if mark.get("type") in ("insertion", "deletion"):
                    attrs = mark.get("attrs") or {}
                    change = Change(
                        mark["type"], attrs.get("changeId") or "", attrs.get("author") or ""
                    )
            note = [s.with_text(s.text.replace("\n", " ")) for s in _spans(child)]
            spans.append(Span("", change=change, note=tuple(merge_spans(note))))
            continue
        if kind not in ("text", "hardBreak", "latexInline"):
            continue
        if kind == "latexInline":
            text = str((child.get("attrs") or {}).get("source", ""))
        else:
            text = "\n" if kind == "hardBreak" else child.get("text", "")
        bold = italic = underline = strike = False
        script = None
        label = False
        change = None
        color = highlight = link = None
        comments: list[str] = []
        for mark in child.get("marks", []) or []:
            name = mark.get("type")
            if name == "bold":
                bold = True
            elif name == "italic":
                italic = True
            elif name == "underline":
                underline = True
            elif name == "strike":
                strike = True
            elif name == "link":
                link = str((mark.get("attrs") or {}).get("href") or "") or None
            elif name == "fieldLabel":
                label = True
            elif name == "subscript":
                script = "sub"
            elif name == "superscript":
                script = "super"
            elif name == "textColor":
                color = (mark.get("attrs") or {}).get("color") or None
            elif name == "highlight":
                highlight = (mark.get("attrs") or {}).get("color") or None
            elif name in ("insertion", "deletion"):
                attrs = mark.get("attrs") or {}
                change = Change(name, attrs.get("changeId") or "", attrs.get("author") or "")
            elif name == "comment" and (mark.get("attrs") or {}).get("id"):
                comments.append(str(mark["attrs"]["id"]))
        spans.append(
            Span(
                text,
                bold,
                italic,
                change,
                color,
                highlight,
                underline,
                script,
                label,
                tuple(sorted(set(comments))),
                kind == "latexInline",
                strike,
                link=link,
            )
        )
    return merge_spans(spans)


def _keywords(
    node: Json,
) -> tuple[list[Span], list[str], list[Change | None], list[tuple[str, ...]]]:
    """The keywords field: its label, its terms (chips, and any text typed but not
    yet made a chip, split at commas), each term's pending change (a suggested
    chip, PLAN.md §2.4) and its comments."""
    terms: list[str] = []
    changes: list[Change | None] = []
    comments: list[tuple[str, ...]] = []
    label: list[Span] = []
    for child in node.get("content", []) or []:
        if child.get("type") == "keyword":
            text = str((child.get("attrs") or {}).get("text", "")).strip()
            if text:
                terms.append(text)
                changes.append(_chip_change(child))
                comments.append(_chip_comments(child))
            continue
        span = _spans({"content": [child]})
        if span and span[0].label:
            label += span
        elif span:
            typed = [t.strip() for t in span[0].text.split(",") if t.strip()]
            terms += typed
            changes += [None] * len(typed)
            comments += [span[0].comments] * len(typed)
    return (
        merge_spans(label),
        terms,
        changes if any(changes) else [],
        comments if any(comments) else [],
    )


def _chip_comments(node: Json) -> tuple[str, ...]:
    ids = {
        str((m.get("attrs") or {}).get("id"))
        for m in node.get("marks", []) or []
        if m.get("type") == "comment" and (m.get("attrs") or {}).get("id")
    }
    return tuple(sorted(ids))


def _chip_change(node: Json) -> Change | None:
    for mark in node.get("marks", []) or []:
        if mark.get("type") in ("insertion", "deletion"):
            attrs = mark.get("attrs") or {}
            return Change(mark["type"], attrs.get("changeId") or "", attrs.get("author") or "")
    return None


def document_to_json(document: Document) -> Json:
    content = [_block_json(b) for b in document.blocks]
    # The editor needs body text after the fields (PLAN.md §2.2.2).
    if all(is_field(b) for b in document.blocks):
        content.append({"type": "paragraph"})
    out: Json = {"type": "doc", "content": content}
    comments = document.anchored_comments()
    if comments:
        out["attrs"] = {"comments": comments_json(comments)}
    return out


def _block_json(block: Block) -> Json:
    if block.type == "pagebreak":
        return {"type": "pageBreak", "attrs": {"id": block.id}}
    if block.type == "columnbreak":
        return {"type": "columnBreak", "attrs": {"id": block.id}}
    if block.type == "latex":
        changes = [c.to_json() for c in block.source_changes]
        return {
            "type": "latexBlock",
            "attrs": {"id": block.id, "source": block.source, "changes": changes},
        }
    if block.type == "statement":
        attrs = {"id": block.id, "env": block.env, "title": block.title, "key": block.key}
        if block.change:
            attrs["change"] = change_json(block.change)
        content = [_block_json(c) for c in block.children or [Block("paragraph")]]
        return {"type": "statement", "attrs": attrs, "content": content}
    if block.type in ("quote", "abstract"):
        paragraphs = []
        for spans in block.paragraphs or [[]]:
            paragraph: Json = {"type": "paragraph"}
            content = [
                node for s in spans if s.text or s.note is not None for node in _span_json(s)
            ]
            if content:
                paragraph["content"] = content
            paragraphs.append(paragraph)
        kind = "blockquote" if block.type == "quote" else "abstract"
        return {"type": kind, "attrs": {"id": block.id}, "content": paragraphs}
    if block.type == "list":
        node, _ = _list_json(normalize_items(block.items) or [ListItem()], 0, 0)
        node["attrs"] = {"id": block.id}
        if block.align:
            node["attrs"]["align"] = block.align
        return node
    if block.type == "authors":
        data = authors_json(block.authors, block.affiliations)
        return {"type": "authors", "attrs": {"id": block.id, "data": data, "source": block.source}}
    if block.type == "keywords":
        content = [n for s in block.spans if s.text or s.note is not None for n in _span_json(s)]
        for i, term in enumerate(block.keywords):
            chip: Json = {"type": "keyword", "attrs": {"text": term}}
            change = block.keyword_change(i)
            marks: list[Json] = []
            if change:
                attrs = {"changeId": change.change_id, "author": change.author}
                marks.append({"type": change.kind, "attrs": attrs})
            marks += [{"type": "comment", "attrs": {"id": c}} for c in block.keyword_comment_ids(i)]
            if marks:
                chip["marks"] = marks
            content.append(chip)
        node = {"type": "keywords", "attrs": {"id": block.id}}
        if content:
            node["content"] = content
        return node
    if block.type == "table":
        return _table_json(block)
    if block.type == "image":
        attrs = {"id": block.id, "asset": block.asset, "width": block.width, "wide": block.wide}
        node = {"type": "figure", "attrs": {**attrs, "key": block.key}}
        if block.placement:
            node["attrs"]["placement"] = block.placement
        if block.change:
            node["attrs"]["change"] = change_json(block.change)
        content = [n for s in block.spans if s.text or s.note is not None for n in _span_json(s)]
        if content:
            node["content"] = content
        return node
    node: Json = {"type": block.type, "attrs": {"id": block.id}}
    if block.type == "heading":
        node["attrs"]["level"] = block.level
        if block.role:
            node["attrs"]["role"] = block.role
        if block.last_review:
            node["attrs"]["lastReview"] = True
        if block.key:
            node["attrs"]["key"] = block.key
    elif block.align:
        node["attrs"]["align"] = block.align
    content = [node for s in block.spans if s.text or s.note is not None for node in _span_json(s)]
    if content:
        node["content"] = content
    return node


def _list_json(items: list[ListItem], start: int, level: int) -> tuple[Json, int]:
    """Build the list node for items[start:] at `level`; return it and the next index."""
    ordered = items[start].ordered
    node: Json = {"type": "orderedList" if ordered else "bulletList", "content": []}
    i = start
    while i < len(items) and items[i].level >= level:
        item = items[i]
        if item.level > level:
            # Deeper items without a parent item at this level hang off the last item.
            nested, i = _list_json(items, i, level + 1)
            if not node["content"]:
                node["content"].append({"type": "listItem", "content": [{"type": "paragraph"}]})
            node["content"][-1]["content"].append(nested)
            continue
        if item.ordered != ordered and node["content"] and level > 0:
            break  # a sibling list of the other kind starts here (one block = one outer list)
        paragraph: Json = {"type": "paragraph"}
        content = [
            node for s in item.spans if s.text or s.note is not None for node in _span_json(s)
        ]
        if content:
            paragraph["content"] = content
        node["content"].append({"type": "listItem", "content": [paragraph]})
        i += 1
    return node, i


def _span_json(span: Span) -> list[Json]:
    """The text node(s) of a span: each "\n" in it is a hardBreak node."""
    marks: list[Json] = []
    if span.bold:
        marks.append({"type": "bold"})
    if span.italic:
        marks.append({"type": "italic"})
    if span.underline:
        marks.append({"type": "underline"})
    if span.strike:
        marks.append({"type": "strike"})
    if span.link:
        marks.append({"type": "link", "attrs": {"href": span.link}})
    if span.label:
        marks.append({"type": "fieldLabel"})
    if span.script:
        marks.append({"type": "subscript" if span.script == "sub" else "superscript"})
    if span.color:
        marks.append({"type": "textColor", "attrs": {"color": span.color}})
    if span.highlight:
        marks.append({"type": "highlight", "attrs": {"color": span.highlight}})
    if span.change:
        marks.append(
            {
                "type": span.change.kind,
                "attrs": {"changeId": span.change.change_id, "author": span.change.author},
            }
        )
    marks += [{"type": "comment", "attrs": {"id": c}} for c in span.comments]
    nodes: list[Json] = []
    if span.note is not None:
        node = {"type": "footnote"}
        inner = [n for s in span.note if s.text for n in _span_json(s)]
        if inner:
            node["content"] = inner
        tracked = [m for m in marks if m["type"] in ("insertion", "deletion")]
        if tracked:
            node["marks"] = tracked
        return [node]
    if span.latex:
        node: Json = {"type": "latexInline", "attrs": {"source": span.text}}
        if marks:
            node["marks"] = marks
        return [node]
    for i, part in enumerate(span.text.split("\n")):
        if i:
            nodes.append({"type": "hardBreak"})
        if part:
            nodes.append({"type": "text", "text": part})
    if marks:
        for node in nodes:
            node["marks"] = marks
    return nodes
