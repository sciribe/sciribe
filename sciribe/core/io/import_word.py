"""A Word paper imported (PLAN.md §7, Phase 11 step 11b), read with python-docx and
its XML: the styles (Title, Heading 1–3, Abstract, Keywords, Caption, List…, Quote),
formatting, links, footnotes, comments with their replies and resolved ones, tracked
changes kept as pending changes (the user, 2026-12-23), equations (omml_latex.py),
pictures with their captions, tables with merged cells; Zotero's and Mendeley's
citation fields read exactly (their references taken in), Word's cross-references
(REF fields to bookmarks) made \\ref to the captions' keys.

Without styles to go by, the opening part is read by its look (the largest line first,
"Abstract", "Keywords", "Index Terms") and kept for the AI (import_front.py); the
reference list after a "References" heading is read as text (import_refs)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace
from pathlib import Path

import docx
from lxml import etree

from sciribe.core.document.colours import HIGHLIGHTS, TEXT_COLOURS
from sciribe.core.document.images import ImageRefused, figure_key, new_asset
from sciribe.core.document.model import (
    Affiliation,
    Author,
    Block,
    Change,
    Comment,
    Document,
    ListItem,
    Reply,
    Span,
    merge_spans,
    new_id,
)
from sciribe.core.latex.templates import built_fields, paper_template
from sciribe.core.structures import theorems
from sciribe.core.template_import.extracted import Extracted
from sciribe.core.text import tx

from .import_base import Check, Imported, ImportProblem, PlainReference, apply_marker
from .omml_latex import M, convert

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
W15 = "http://schemas.microsoft.com/office/word/2012/wordml"


def w(tag: str) -> str:
    return f"{{{W}}}{tag}"


REFERENCES_HEADINGS = re.compile(
    r"^\s*(?:\d+\.?\s*|[IVX]+\.\s*)?(references|bibliography|literature cited|works cited|"
    r"literatur|références|referencias|referências|riferimenti)\s*[–—:.\-]*\s*$",
    re.I,
)
ABSTRACT_START = re.compile(r"^\s*(abstract|summary)\s*[—–:.\-]?\s*", re.I)
KEYWORDS_START = re.compile(r"^\s*(keywords|key words|index terms)\s*[—–:.\-]?\s*", re.I)
HEADING_NUMBER = re.compile(r"^\s*(?:\d+(?:\.\d+)*\.?|[IVXLC]+\.|[A-Z]\.|\d+\))\s+(?=\S)")
CAPTION_START = re.compile(r"^\s*(fig\.?|figure|table|tab\.?)\s*([\dIVXLC]+)\s*[.:—–-]?\s*", re.I)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


_BIBLIOGRAPHY = re.compile(r"ADDIN (?:ZOTERO_BIBL|Mendeley Bibliography|EN\.REFLIST)")


_STATEMENT_NAMES = {heading.lower(): env for env, heading in reversed(list(theorems().items()))} | {
    "proof": "proof"
}
_STATEMENT = re.compile(r"^\s*([A-Z][a-z]+)(?:\s+([\dA-Z][\d.]*))?\s*(?:\(([^)]*)\))?\s*\.\s*")


@dataclass
class Field:
    """A Word field being read: its code and, once separated, its result runs."""

    code: str = ""
    result: list[Span] | None = None
    bibliography: bool = False  # Zotero's or Mendeley's list: its text left out


def _colour(hex_value: str, palette: dict) -> str | None:
    """The palette's colour nearest a Word colour, when it is near."""
    try:
        r, g, b = (int(hex_value[i : i + 2], 16) for i in (0, 2, 4))
    except (ValueError, TypeError):
        return None
    best, distance = None, 1e9
    for name, (_, value) in palette.items():
        try:
            pr, pg, pb = (int(value[i : i + 2], 16) for i in (0, 2, 4))
        except (ValueError, TypeError):
            continue
        d = (r - pr) ** 2 + (g - pg) ** 2 + (b - pb) ** 2
        if d < distance:
            best, distance = name, d
    return best if distance < 60**2 * 3 else None


class WordReader:
    def __init__(self, path: Path, document: Document) -> None:
        try:
            self.word = docx.Document(str(path))
        except Exception as exc:  # noqa: BLE001 - python-docx raises many kinds
            raise ImportProblem(tx("import.the_word_file_can_t")) from exc
        self.path = path
        self.doc = document
        self.imported = Imported(document, "word", path.name)
        self.part = self.word.part
        self.styles = {s.style_id: s for s in self.word.styles}
        self.footnotes = self._notes("footnotes")
        self.comments: dict[str, Comment] = {}
        self.comment_open: list[str] = []
        self._read_comments()
        self.bookmarks: dict[str, str] = {}  # bookmark → the label key of what it marks
        self.open_marks: dict[str, str] = {}  # bookmark id → name
        self.zotero_items: dict[str, dict] = {}
        self.ref_fields: list[tuple[Span, str]] = []  # \ref pieces, their bookmarks
        self.numbering = self._numbering()
        self.change_ids: dict[str, str] = {}
        self.taken_keys: set[str] = set()
        self.made_by: dict = {}
        self.in_bibliography = False
        self.bib_open = False  # a bibliography field running over paragraphs
        self.block_marks: dict[int, list[str]] = {}  # id(block) → its _Ref bookmarks
        self.list_of: dict[
            int, tuple[str, int, bool]
        ] = {}  # id(list block) → numId, level, ordered

    # ------------------------------------------------------------ parts
    def _notes(self, kind: str) -> dict[str, etree._Element]:
        for rel in self.part.rels.values():
            if rel.reltype.endswith("/" + kind):
                root = etree.fromstring(rel.target_part.blob)
                tag = "footnote" if kind == "footnotes" else "endnote"
                return {n.get(w("id")): n for n in root.iter(w(tag))}
        return {}

    def _read_comments(self) -> None:
        root = None
        extended: dict[str, tuple[str, bool]] = {}  # paraId → (parent paraId, done)
        for rel in self.part.rels.values():
            if rel.reltype.endswith("/comments"):
                root = etree.fromstring(rel.target_part.blob)
            elif rel.reltype.endswith("/commentsExtended"):
                ext = etree.fromstring(rel.target_part.blob)
                for e in ext.iter(f"{{{W15}}}commentEx"):
                    extended[e.get(f"{{{W15}}}paraId")] = (
                        e.get(f"{{{W15}}}paraIdParent") or "",
                        e.get(f"{{{W15}}}done") == "1",
                    )
        if root is None:
            return
        by_para: dict[str, Comment] = {}
        replies: list[tuple[str, str, Comment]] = []
        for c in root.iter(w("comment")):
            text = "\n".join(
                "".join(t.text or "" for t in p.iter(w("t"))) for p in c.iter(w("p"))
            ).strip()
            comment = Comment(
                new_id("c"),
                c.get(w("author")) or "Co-author",
                c.get(w("date")) or "",
                text,
            )
            paras = c.findall(w("p"))
            pid = paras[-1].get(f"{{{W14}}}paraId") if paras else None
            parent, done = extended.get(pid or "", ("", False))
            comment.resolved = done
            if parent:
                replies.append((c.get(w("id")), parent, comment))
            else:
                self.comments[c.get(w("id"))] = comment
            if pid:
                by_para[pid] = comment
        for wid, parent, comment in replies:
            top = by_para.get(parent)
            if top is not None:
                top.replies.append(Reply(comment.author, comment.time, comment.text))
            else:
                self.comments[wid] = comment

    def _numbering(self) -> dict[tuple[str, str], bool]:
        """(numId, level) → whether it is numbered (not bullets)."""
        out: dict[tuple[str, str], bool] = {}
        try:
            root = self.part.numbering_part.element
        except (NotImplementedError, KeyError, AttributeError):
            return out
        abstract: dict[str, dict[str, bool]] = {}
        for a in root.iter(w("abstractNum")):
            levels = {}
            for lvl in a.iter(w("lvl")):
                fmt = lvl.find(w("numFmt"))
                kind = fmt.get(w("val")) if fmt is not None else "decimal"
                levels[lvl.get(w("ilvl"))] = kind not in ("bullet", "none")
            abstract[a.get(w("abstractNumId"))] = levels
        for num in root.iter(w("num")):
            ref = num.find(w("abstractNumId"))
            if ref is None:
                continue
            for level, numbered in abstract.get(ref.get(w("val")), {}).items():
                out[(num.get(w("numId")), level)] = numbered
        return out

    def _style_name(self, p: etree._Element) -> str:
        ppr = p.find(w("pPr"))
        style = ppr.find(w("pStyle")) if ppr is not None else None
        sid = style.get(w("val")) if style is not None else ""
        s = self.styles.get(sid)
        names = []
        while s is not None and len(names) < 6:
            names.append((s.name or "").lower())
            s = s.base_style
        return names[0] if names else ""

    def _role(self, p: etree._Element) -> str:
        """What a paragraph is by its style (and its base styles)."""
        ppr = p.find(w("pPr"))
        style = ppr.find(w("pStyle")) if ppr is not None else None
        sid = style.get(w("val")) if style is not None else ""
        s = self.styles.get(sid)
        while s is not None:
            name = (s.name or "").lower()
            m = re.fullmatch(r"heading (\d)", name)
            if m:
                return f"heading{min(3, int(m.group(1)))}"
            for key in ("title", "subtitle", "abstract", "keywords", "caption", "bibliography",
                        "quote", "quotation", "intense quote", "author", "affiliation",
                        "list"):  # fmt: skip
                if name == key or (key == "list" and name.startswith("list")):
                    return key
            s = s.base_style
        return ""

    # ------------------------------------------------------------ runs
    def _change_id(self, el: etree._Element) -> str:
        wid = el.get(w("id")) or new_id("w")
        return self.change_ids.setdefault(wid, new_id("ch"))

    def spans(self, p: etree._Element) -> list[Span]:
        out: list[Span] = []
        fields: list[Field] = []
        self._walk(p, out, fields, None, None)
        return merge_spans([s for s in out if s.text or s.note is not None])

    def _walk(  # noqa: C901 - one case per element
        self,
        el: etree._Element,
        out: list[Span],
        fields: list[Field],
        change: Change | None,
        link: str | None,
    ) -> None:
        for child in el:
            if not isinstance(child.tag, str):
                continue
            tag = etree.QName(child)
            name = tag.localname
            if tag.namespace == M:
                if name in ("oMath", "oMathPara"):
                    latex = convert(child)
                    if latex:
                        out.append(Span(f"${latex}$", latex=True, change=change))
                        self.imported.found["equations in the text"] += 1
                continue
            if tag.namespace != W:
                continue
            if name in ("ins", "moveTo"):
                kind = Change("insertion", self._change_id(child), child.get(w("author")) or "")
                self._walk(child, out, fields, kind, link)
            elif name in ("del", "moveFrom"):
                kind = Change("deletion", self._change_id(child), child.get(w("author")) or "")
                self._walk(child, out, fields, kind, link)
            elif name == "hyperlink":
                rid = child.get(f"{{{R}}}id")
                target = None
                if rid and rid in self.part.rels:
                    target = self.part.rels[rid].target_ref
                self._walk(child, out, fields, change, target or link)
            elif name in ("smartTag", "sdt", "sdtContent", "customXml", "fldSimple"):
                if name == "fldSimple":
                    self._simple_field(child, out, change, link)
                else:
                    self._walk(child, out, fields, change, link)
            elif name == "r":
                self._run(child, out, fields, change, link)
            elif name == "commentRangeStart":
                cid = child.get(w("id"))
                if cid in self.comments:
                    self.comment_open.append(cid)
            elif name == "commentRangeEnd":
                cid = child.get(w("id"))
                if cid in self.comment_open:
                    self.comment_open.remove(cid)
            elif name == "bookmarkStart":
                self.open_marks[child.get(w("id"))] = child.get(w("name")) or ""

    def _ids(self) -> tuple[str, ...]:
        return tuple(self.comments[c].id for c in self.comment_open)

    def _format(self, rpr: etree._Element | None, change, link) -> Span:
        span = Span("", change=change, link=link, comments=self._ids())
        if rpr is None:
            return span

        def on(tag: str) -> bool:
            el = rpr.find(w(tag))
            return el is not None and el.get(w("val")) not in ("0", "false", "none")

        script = rpr.find(w("vertAlign"))
        sv = script.get(w("val")) if script is not None else ""
        color = rpr.find(w("color"))
        shade = rpr.find(w("highlight"))
        highlight = None
        if shade is not None:
            named = {"yellow": "FFFF00", "green": "00FF00", "cyan": "00FFFF",
                     "magenta": "FF00FF", "red": "FF0000", "lightGray": "D3D3D3"}  # fmt: skip
            highlight = _colour(named.get(shade.get(w("val")), ""), HIGHLIGHTS)
        text_colour = None
        if color is not None and color.get(w("val")) not in (None, "auto", "000000"):
            text_colour = None if link else _colour(color.get(w("val")), TEXT_COLOURS)
        return replace(
            span,
            bold=on("b"),
            italic=on("i"),
            underline=on("u") and not link,
            strike=on("strike") or on("dstrike"),
            script="super" if sv == "superscript" else "sub" if sv == "subscript" else None,
            color=text_colour,
            highlight=highlight,
        )

    def _run(self, r, out, fields: list[Field], change, link) -> None:
        rpr = r.find(w("rPr"))
        base = self._format(rpr, change, link)
        for child in r:
            name = etree.QName(child).localname if isinstance(child.tag, str) else ""
            if name == "fldChar":
                kind = child.get(w("fldCharType"))
                if kind == "begin":
                    fields.append(Field())
                elif kind == "separate" and fields:
                    fields[-1].result = []
                elif kind == "end" and fields:
                    done = fields.pop()
                    if done.bibliography:
                        self.bib_open = False
                    self._field_done(done, out, base)
                elif kind == "end" and self.bib_open:
                    self.bib_open = False  # begun in an earlier paragraph
                continue
            if name in ("instrText", "delInstrText"):
                if fields:
                    fields[-1].code += child.text or ""
                    if _BIBLIOGRAPHY.match(fields[-1].code.strip()):
                        fields[-1].bibliography = True
                        self.bib_open = self.in_bibliography = True
                continue
            if self.bib_open or any(f.bibliography for f in fields):
                continue  # the list as Word showed it: the entries come from the items
            target = out
            if fields:
                if fields[-1].result is None:
                    continue  # inside the field's code
                target = fields[-1].result
            if name in ("t", "delText"):
                target.append(base.with_text(child.text or ""))
            elif name == "tab":
                target.append(base.with_text("\t"))
            elif name in ("br", "cr"):
                if child.get(w("type")) == "page":
                    continue
                target.append(base.with_text("\n"))
            elif name == "noBreakHyphen":
                target.append(base.with_text("‑"))
            elif name == "sym":
                target.append(base.with_text(chr(int(child.get(w("char"), "20"), 16) & 0xFFFF)))
            elif name == "footnoteReference":
                note = self.footnotes.get(child.get(w("id")))
                if note is not None:
                    inner: list[Span] = []
                    for p in note.iter(w("p")):
                        if inner:
                            inner.append(Span(" "))
                        inner += self.spans(p)
                    inner = [s for s in inner if not s.script or s.text.strip()]
                    text = "".join(s.text for s in inner).strip()
                    if text:
                        target.append(Span("", note=tuple(_strip_lead(inner)), change=change))
                        self.imported.found["footnotes"] += 1
            elif name == "drawing" or name == "pict":
                self._picture(child)

    def _simple_field(self, el, out, change, link) -> None:
        result: list[Span] = []
        self._walk(el, result, [], change, link)
        self._field_done(Field(el.get(w("instr")) or "", result), out, Span("", change=change))

    def _field_done(self, f: Field, out: list[Span], base: Span) -> None:
        code = f.code.strip()
        result = f.result or []
        text = "".join(s.text for s in result)
        if code.startswith("ADDIN ZOTERO_ITEM") or code.startswith("ADDIN CSL_CITATION"):
            keys = self._citation_items(code)
            if keys:
                out.append(Span(f"\\cite{{{','.join(keys)}}}", latex=True, change=base.change))
                self.imported.found["citations"] += 1
                return
        if _BIBLIOGRAPHY.match(code):
            self.in_bibliography = True
            return
        m = re.match(r"(?:REF|PAGEREF)\s+(\S+)", code)
        if m and code.startswith("REF"):
            piece = Span("\\ref{?}", latex=True, change=base.change)
            self.ref_fields.append((piece, m.group(1)))
            out.append(piece)
            return
        m = re.match(r"SEQ\s+(\S+)", code)
        if m:
            out.append(base.with_text(text))
            return
        m = re.match(r'HYPERLINK\s+"([^"]+)"', code)
        if m:
            out += [replace(s, link=m.group(1)) for s in result]
            return
        out += result

    def _citation_items(self, code: str) -> list[str]:
        start = code.find("{")
        try:
            data = json.loads(code[start:]) if start >= 0 else {}
        except ValueError:
            try:
                data = json.loads(code[start : code.rfind("}") + 1])
            except ValueError:
                return []
        keys = []
        for item in data.get("citationItems") or []:
            item_data = dict(item.get("itemData") or {})
            if not item_data.get("title"):
                continue
            from sciribe.core.citations.references import make_key

            key = str(item_data.get("id") or "")
            known = next(
                (k for k, v in self.zotero_items.items() if v.get("title") == item_data["title"]),
                None,
            )
            if known:
                keys.append(known)
                continue
            if not re.fullmatch(r"[\w:.\-]+", key) or key.isdigit() or "/" in key:
                key = make_key(item_data, set(self.zotero_items))
            item_data["id"] = key
            self.zotero_items[key] = item_data
            keys.append(key)
        return keys

    def _picture(self, el: etree._Element) -> None:
        for blip in el.iter(f"{{{A}}}blip"):
            rid = blip.get(f"{{{R}}}embed")
            if not rid or rid not in self.part.rels:
                continue
            part = self.part.rels[rid].target_part
            name = str(part.partname).rsplit("/", 1)[-1]
            try:
                asset = new_asset(part.blob, name)
            except ImageRefused:
                self.imported.notes.append(tx("import.the_picture_can_t_be_2", name=name))
                continue
            self.doc.assets[asset.id] = asset
            self.pending_pictures.append(asset)

    # ------------------------------------------------------------ blocks
    def read(self) -> Imported:
        self.pending_pictures: list = []
        body = self.word.element.body
        blocks: list[Block] = []
        items: list[tuple[etree._Element, str]] = []
        for el in body.iterchildren():
            name = etree.QName(el).localname
            if name == "sdt":
                content = el.find(w("sdtContent"))
                for inner in content if content is not None else []:
                    items.append((inner, etree.QName(inner).localname))
            else:
                items.append((el, name))
        references: list[PlainReference] = []
        in_references = False
        for el, name in items:
            if name == "tbl":
                in_references = False
                blocks.append(self._table(el))
                continue
            if name != "p":
                continue
            self.in_bibliography = self.bib_open
            self.open_marks.clear()
            role = self._role(el)
            spans = self.spans(el)
            maths = _display_maths(el)
            text = "".join(s.text for s in spans if not s.latex).strip()
            if self.pending_pictures:
                for asset in self.pending_pictures:
                    block = Block("image", [], asset=f"{asset.id}/{asset.name}")
                    blocks.append(block)
                self.pending_pictures = []
                if not text:
                    continue
            if self.in_bibliography:
                in_references = True
                continue
            if role.startswith("heading") or (role == "" and REFERENCES_HEADINGS.match(text)
                                               and len(text) < 40):  # fmt: skip
                if REFERENCES_HEADINGS.match(text):
                    in_references = True
                    blocks.append(
                        Block("references", [Span(_without_number(text).rstrip(" –—:.-"))])
                    )
                    continue
                in_references = False
            if in_references and text and not role.startswith("heading"):
                references.append(_entry(text))
                continue
            if maths:
                blocks.append(self._equation(el, spans))
                continue
            block = self._block(el, role, spans, text)
            if block is not None and block.type == "paragraph":
                block = self._statement(block)
            if block is not None:
                marks = [m for m in self.open_marks.values() if m.startswith("_Ref")]
                if marks:
                    self.block_marks[id(block)] = marks
                if marks and block.type == "statement":
                    block.key = _free_key(
                        f"{block.env.rstrip('*')[:3]}:{self.imported.found['statements']}",
                        self.taken_keys,
                    )
                    self.taken_keys.add(block.key)
                    for mark in marks:
                        self.bookmarks[mark] = block.key
                blocks.append(block)
        self._list_headings(blocks)
        self._captions(blocks)
        for block in blocks:
            if block is not None and block.type == "paragraph":
                block.role = ""  # the style was only for the captions
        self._lists(blocks)
        self.doc.blocks = [b for b in blocks if b is not None]
        self._front()
        self._refs_to_keys()
        if self.zotero_items:
            self.doc.references = list(self.zotero_items.values())
            self.imported.found["references"] = len(self.doc.references)
            self.imported.found["references from Zotero or Mendeley"] = len(self.doc.references)
        if references and not self.zotero_items:
            self.imported.plain_references = references
            self.imported.numbered = any(r.label for r in references)
            self.imported.found["references"] = len(references)
        if (references or self.zotero_items) and not any(
            b.type == "references" for b in self.doc.blocks
        ):
            heading = paper_template(self.doc).references_heading
            self.doc.blocks.append(Block("references", [Span(heading)]))
        # The References section is the last block (PLAN.md §3, step 2).
        refs = [b for b in self.doc.blocks if b.type == "references"]
        if refs:
            self.doc.blocks = [b for b in self.doc.blocks if b.type != "references"] + refs[:1]
        used = {c for b in self.doc.blocks for c in b.comment_ids()}
        self.doc.comments = [c for c in self.comments.values() if c.id in used]
        self.imported.found["comments"] = len(self.doc.comments)
        changes = self.doc.pending_changes()
        if changes:
            self.imported.found["tracked changes"] = len(changes)
        return self.imported

    def _block(self, p, role: str, spans: list[Span], text: str) -> Block | None:
        if not text and not any(s.latex or s.note for s in spans):
            return None
        found = self.imported.found
        if role.startswith("heading"):
            level = int(role[-1])
            found["heading"] += 1
            return Block("heading", _strip_number(spans), level=level)
        if role in ("title",):
            found["title"] = 1
            return Block("title", spans)
        if role == "abstract":
            return Block("abstract", paragraphs=[spans])
        if role == "keywords":
            return self._keywords(spans)
        if role in ("quote", "quotation", "intense quote"):
            found["quote"] += 1
            return Block("quote", paragraphs=[spans])
        ppr = p.find(w("pPr"))
        numpr = ppr.find(w("numPr")) if ppr is not None else None
        if numpr is not None or role == "list":
            level, ordered = 0, False
            if numpr is not None:
                ilvl = numpr.find(w("ilvl"))
                num = numpr.find(w("numId"))
                level = int(ilvl.get(w("val"))) if ilvl is not None else 0
                key = (num.get(w("val")) if num is not None else "", str(level))
                ordered = self.numbering.get(key, False)
            block = Block("list", items=[ListItem(spans, level=min(level, 2), ordered=ordered)])
            if numpr is not None:
                self.list_of[id(block)] = (key[0], level, ordered)
            return block
        block = Block("paragraph", spans)
        block.role = role  # the style, read again for the opening part
        if role == "caption":
            block.role = "caption"
        found["paragraph"] += 1
        return block

    def _keywords(self, spans: list[Span]) -> Block:
        text = KEYWORDS_START.sub("", "".join(s.text for s in spans if not s.label))
        block = Block("keywords", [])
        block.keywords = [k.strip() for k in re.split(r"[,;·]", text) if k.strip()]
        self.imported.found["keywords"] = len(block.keywords)
        return block

    def _equation(self, p, spans: list[Span]) -> Block:
        maths = [convert(m) for m in p.iter(f"{{{M}}}oMath")]
        latex = " \\\\\n".join(m for m in maths if m)
        number = re.search(r"\(\s*([\dIVX.]+)\s*\)\s*$", "".join(s.text for s in spans))
        label = ""
        for name in self.open_marks.values():
            if name.startswith("_Ref"):
                label = f"eq:{len(self.bookmarks) + 1}"
                self.bookmarks[name] = label
        self.open_marks.clear()
        self.imported.found["equations"] += 1
        if number or label:
            inner = latex + (f"\\label{{{label}}}" if label else "")
            if "\\\\" in latex:
                source = "\\begin{align}\n" + inner + "\n\\end{align}"
            else:
                source = "\\begin{equation}\n" + inner + "\n\\end{equation}"
        else:
            source = "\\[\n" + latex + "\n\\]"
        return Block("latex", source=source)

    def _table(self, tbl) -> Block:
        rows = tbl.findall(w("tr"))
        grid: list[list[tuple[list[Span], int, str]]] = []
        for tr in rows:
            row = []
            for tc in tr.findall(w("tc")):
                tcpr = tc.find(w("tcPr"))
                across = 1
                merge = ""
                if tcpr is not None:
                    span = tcpr.find(w("gridSpan"))
                    across = int(span.get(w("val"))) if span is not None else 1
                    vm = tcpr.find(w("vMerge"))
                    if vm is not None:
                        merge = vm.get(w("val")) or "continue"
                spans: list[Span] = []
                for p in tc.findall(w("p")):
                    if spans:
                        spans.append(Span("\n"))
                    spans += self.spans(p)
                row.append((spans, across, merge))
            grid.append(row)
        columns = max((sum(c[1] for c in r) for r in grid), default=1)
        cells: list[list[Span]] = []
        cell_spans: list[tuple[int, int]] = []
        down: dict[int, int] = {}  # column → index of the cell that started a vertical merge
        merged = False
        for row in grid:
            col = 0
            for spans, across, merge in row:
                index = len(cells)
                cells.append(spans if merge != "continue" else [])
                if merge == "restart":
                    down[col] = index
                    cell_spans.append((across, 1))
                elif merge == "continue" and col in down:
                    a, d = cell_spans[down[col]]
                    cell_spans[down[col]] = (a, d + 1)
                    cell_spans.append((0, 0))
                    merged = True
                else:
                    cell_spans.append((across, 1))
                for _ in range(1, across):
                    cells.append([])
                    cell_spans.append((0, 0))
                    merged = True
                col += across
            while col < columns:
                cells.append([])
                cell_spans.append((1, 1))
                col += 1
        self.imported.found["tables"] += 1
        block = Block("table", [], columns=["l"] * columns, paragraphs=cells)
        if merged:
            block.cell_spans = cell_spans
        return block

    def _statement(self, block: Block) -> Block:
        """A paragraph opening with a bold "Theorem 2 (Name)." or an italic "Proof."
        made a statement, as Sciribe writes them (and most papers look)."""
        lead = ""
        for span in block.spans:
            if not (span.bold or span.italic) or span.latex:
                break
            lead += span.text
        m = _STATEMENT.match(lead)
        if not m or m.group(1).lower() not in _STATEMENT_NAMES:
            return block
        env = _STATEMENT_NAMES[m.group(1).lower()]
        if env != "proof" and not block.spans[0].bold:
            return block
        rest = _drop_chars(block.spans, m.end())
        if env == "proof" and rest and rest[-1].text.rstrip().endswith("∎"):
            rest[-1] = rest[-1].with_text(rest[-1].text.rstrip()[:-1].rstrip())
        for i, span in enumerate(rest):
            if env != "proof" and span.italic and not span.latex:
                rest[i] = replace(span, italic=False)  # the theorem style's italics
        numbered = bool(m.group(2)) or env == "proof"
        statement = Block("statement", [], env=env if numbered else env + "*")
        statement.title = (m.group(3) or "").strip()
        statement.children = [Block("paragraph", [s for s in rest if s.text or s.latex])]
        self.imported.found["statements"] += 1
        self.imported.found["paragraph"] -= 1
        return statement

    def _captions(self, blocks: list[Block]) -> None:
        """A caption paragraph next to a picture or a table made its caption."""
        for n, block in enumerate(blocks):
            if block is None or block.type != "paragraph":
                continue
            text = "".join(s.text for s in block.spans)
            m = CAPTION_START.match(text)
            if block.role != "caption" and not m:
                continue
            kind = "table" if m and m.group(1).lower().startswith("tab") else "image"
            target = None
            for k in (n - 1, n + 1) if kind == "image" else (n + 1, n - 1):
                if 0 <= k < len(blocks) and blocks[k] is not None and blocks[k].type == kind:
                    if not blocks[k].spans:
                        target = blocks[k]
                        break
            if target is None:
                continue
            target.spans = _strip_caption(block.spans)
            key = ""
            for name in self.block_marks.get(id(block), []):
                key = key or figure_key(text, self.taken_keys)
                if kind == "table":
                    key = key.replace("fig:", "tab:", 1)
                self.bookmarks[name] = key
            target.key = key or figure_key(
                "".join(s.text for s in target.spans), self.taken_keys
            ).replace("fig:", "tab:" if kind == "table" else "fig:")
            self.taken_keys.add(target.key)
            blocks[n] = None
        for k, block in enumerate(blocks):
            if block is not None and block.type == "image" and not block.key:
                block.key = figure_key(f"figure {k}", self.taken_keys)
                self.taken_keys.add(block.key)
        self.imported.found["figures"] = sum(
            1 for b in blocks if b is not None and b.type == "image"
        )

    def _list_headings(self, blocks: list[Block]) -> None:
        """Sections written as items of one numbered list ("1. Background", body
        paragraphs, "2. Methods", …): a short, unpunctuated, bold item followed by body
        text before its list goes on, when its list has two or more such items, read as a
        heading, with a check (detection offers, the author decides)."""
        shown = [b for b in blocks if b is not None]
        candidates: dict[str, list[tuple[Block, int]]] = {}
        for n, block in enumerate(shown):
            listed = self.list_of.get(id(block))
            if block.type != "list" or listed is None or not listed[2]:
                continue
            spans = block.items[0].spans
            text = "".join(s.text for s in spans if not s.latex).strip()
            words = text.split()
            real = [s for s in spans if s.text.strip() and not s.latex]
            if not (1 <= len(words) <= 10 and len(text) <= 90) or text[-1] in ".,;:?!":
                continue
            if not real or not all(s.bold for s in real):
                continue
            after = shown[n + 1] if n + 1 < len(shown) else None
            if after is None or self.list_of.get(id(after), ("",))[0] == listed[0]:
                continue  # the list goes on at once: an ordinary list
            candidates.setdefault(listed[0], []).append((block, listed[1]))
        for found in candidates.values():
            if len(found) < 2:
                continue
            for block, level in found:
                spans = [replace(s, bold=False) for s in block.items[0].spans]
                block.type, block.items = "heading", []
                block.spans, block.level = spans, min(level + 1, 3)
                self.imported.found["heading"] += 1
                self.imported.checks.append(
                    Check(
                        block.id,
                        tx("import.read_as_a_heading_in"),
                    )
                )

    def _lists(self, blocks: list[Block]) -> None:
        """Consecutive list paragraphs made one list."""
        out: list[Block] = []
        for block in blocks:
            if block is None:
                continue
            if block.type == "list" and out and out[-1].type == "list":
                out[-1].items += block.items
                continue
            out.append(block)
        blocks[:] = out
        self.imported.found["list"] = sum(1 for b in out if b.type == "list")

    def _refs_to_keys(self) -> None:
        for piece, mark in self.ref_fields:
            key = self.bookmarks.get(mark)
            if key:
                object.__setattr__(piece, "text", f"\\ref{{{key}}}")
        # \ref{?} whose bookmark wasn't found: the number as Word showed it.
        for block in self.doc.blocks:
            for spans in block.span_lists():
                spans[:] = [
                    s.with_text("??") if s.latex and s.text == "\\ref{?}" else s for s in spans
                ]

    # ------------------------------------------------------------ the opening part
    def _front(self) -> None:
        """The title, authors, abstract and keywords: by style when the file has them,
        else by look; the lines before the first heading kept for the AI."""
        blocks = self.doc.blocks
        end = _front_end(blocks)
        front = blocks[:end]
        rest = blocks[end:]
        template = paper_template(self.doc)
        fields = {f.key: f for f in built_fields(template)}
        title = next((b for b in front if b.type == "title"), None)
        sure = title is not None
        if title is None:
            candidates = [b for b in front if b.type == "paragraph" and b.spans]
            if candidates:
                title = candidates[0]
                title.type = "title"
                self.imported.found["title"] = 1
        out: list[Block] = []
        authors_lines: list[Block] = []
        abstract: Block | None = None
        keywords: Block | None = None
        others: list[Block] = []
        for b in front:
            text = "".join(s.text for s in b.spans) if b.spans else ""
            if b is title:
                continue
            if b.type == "abstract" or (b.type == "paragraph" and ABSTRACT_START.match(text)):
                spans = b.paragraphs[0] if b.type == "abstract" and b.paragraphs else b.spans
                abstract = self._abstract(spans, fields)
                continue
            if b.type == "keywords" or (b.type == "paragraph" and KEYWORDS_START.match(text)):
                keywords = b if b.type == "keywords" else self._keywords(b.spans)
                continue
            if b.type == "paragraph" and abstract is None and keywords is None:
                authors_lines.append(b)
                continue
            others.append(b)
        # An abstract or keywords styled as such further down (a file in another order).
        for b in list(rest):
            if b.type == "abstract" and abstract is None:
                abstract = self._abstract(b.paragraphs[0] if b.paragraphs else [], fields)
                rest.remove(b)
            elif b.type == "keywords" and keywords is None:
                keywords = b
                rest.remove(b)
        if title is not None:
            title.spans = [replace(s, bold=False) for s in title.spans]
            out.append(title)
        authors, unused = self._authors(authors_lines)
        if authors is not None:
            out.append(authors)
        if abstract is not None:
            out.append(abstract)
            self.imported.found["abstract"] = 1
        if keywords is not None:
            label = fields["keywords"].label_text if "keywords" in fields else ""
            keywords.spans = [Span(label, label=True)] if label else []
            out.append(keywords)
        # Lines the authors didn't take stay as text, in their place (nothing dropped).
        kept = {id(b) for b in unused} | {id(b) for b in others}
        out += [b for b in front if id(b) in kept]
        self.doc.blocks = out + rest
        lines = []
        for b in front:
            for spans in b.span_lists():
                line = "".join(s.text for s in spans if not s.latex).strip()
                if line:
                    lines.append(line)
        self.imported.front_lines = lines
        self.imported.front_ids = [b.id for b in out]
        self.imported.front_sure = sure and not authors_lines or self.made_by != {}

    def _abstract(self, spans: list[Span], fields) -> Block:
        label = fields["abstract"].label_text if "abstract" in fields else ""
        text = "".join(s.text for s in spans)
        m = ABSTRACT_START.match(text)
        if m:
            spans = _drop_chars(spans, m.end())
        spans = [s for s in spans if not s.label]
        return Block("abstract", paragraphs=[([Span(label, label=True)] if label else []) + spans])

    def _authors(self, lines: list[Block]) -> tuple[Block | None, list[Block]]:
        """The author lines read by their look: names, then affiliations and emails; with
        the lines not used (kept as text by the caller)."""
        if not lines:
            return None, []
        block = Block("authors")
        places: dict[str, Affiliation] = {}
        texts = []
        for b in lines:
            parts = [t.strip() for t in "".join(s.text for s in b.spans).split("\n") if t.strip()]
            # A card: the name, then its affiliation lines and e-mail (IEEE's columns).
            if len(parts) > 1 and _looks_like_names(parts[0]) and len(parts[0].split()) <= 5:
                author = Author(name=_strip_mark(parts[0]))
                ids = []
                place = []
                for part in parts[1:]:
                    found = EMAIL.search(part)
                    if found:
                        author.email = found.group(0)
                    else:
                        place.append(part)
                if place:
                    org = ", ".join(place)
                    if org not in places:
                        places[org] = Affiliation(organisation=org)
                    ids.append(places[org].id)
                author.affiliations = ids or None
                block.authors.append(author)
            elif (
                len(parts) == 1
                and not EMAIL.search(parts[0])
                and _looks_like_names(parts[0])
                and len(parts[0].split()) <= 5
            ):
                block.authors.append(Author(name=_strip_mark(parts[0])))
            else:
                texts.extend(parts)
        if block.authors and not texts and any(a.affiliations for a in block.authors):
            block.affiliations = list(places.values())
            self.imported.found["authors"] = len(block.authors)
            return block, []
        texts = [b_text for b in lines for b_text in
                 ["".join(s.text for s in b.spans).replace("\n", " ").strip()]]  # fmt: skip
        used: set[int] = set()
        emails = []
        for n, t in enumerate(texts):
            found = EMAIL.findall(t)
            if found:
                emails += found
                if len(t.split()) <= len(found) + 3:
                    used.add(n)  # a line of e-mails
        name_lines = [
            n for n, t in enumerate(texts)
            if not EMAIL.search(t) and _looks_like_names(t) and _names_line(t)
        ][:2]  # fmt: skip
        names = []
        for n in name_lines:
            used.add(n)
            for part in re.split(r",|\band\b|&|;", re.sub(r"[\d*†‡§¶]+", "", texts[n])):
                part = " ".join(part.split())
                if 2 <= len(part.split()) <= 5:
                    names.append(part)
        places = []
        if names:  # affiliations: short lines between the names and the body
            for n, t in enumerate(texts):
                if n not in used and not EMAIL.search(t) and len(t.split()) <= 15:
                    places.append(t)
                    used.add(n)
                if len(places) == 8:
                    break
        unused = [b for n, b in enumerate(lines) if n not in used]
        block = Block("authors")
        affiliations = [Affiliation(organisation=_strip_mark(p)) for p in places]
        block.affiliations = affiliations
        for n, name in enumerate(names):
            author = Author(name=name, affiliations=[a.id for a in affiliations] or None)
            if n < len(emails):
                author.email = emails[n]
            block.authors.append(author)
        if not block.authors:
            return None, list(lines)
        self.imported.found["authors"] = len(block.authors)
        return block, unused


def _front_end(blocks: list[Block]) -> int:
    """Where the opening part ends: the first heading, the references, or the first body
    text (a list, table, figure or equation, or a long paragraph that isn't the abstract)
    — a file whose headings weren't found must not have its text read as authors."""
    for n, b in enumerate(blocks):
        if b.type in ("heading", "references", "list", "table", "image", "latex"):
            return n
        if b.type == "paragraph":
            text = "".join(s.text for s in b.spans)
            before = "".join(s.text for s in blocks[n - 1].spans).strip() if n else ""
            after_label = bool(ABSTRACT_START.match(before)) and len(before.split()) <= 2
            if len(text.split()) > 40 and not ABSTRACT_START.match(text) and not after_label:
                return n
    return len(blocks)


def _names_line(text: str) -> bool:
    """A line that can be authors' names: not a title-cased heading or title (no colon,
    not long)."""
    return ":" not in text and len(text.split()) <= 12


def _display_maths(p: etree._Element) -> bool:
    """A paragraph that is an equation: Word's display maths, or maths with only a
    tab and its number "(3)" beside it."""
    if p.find(f".//{{{M}}}oMathPara") is not None:
        return True
    if p.find(f"{{{M}}}oMath") is None:
        return False
    outside = "".join(
        t.text or ""
        for t in p.iter(w("t"))
        if not any(a.tag == f"{{{M}}}oMath" for a in t.iterancestors())
    )
    return not outside.strip("\t ()0123456789.")


def _looks_like_names(text: str) -> bool:
    words = re.findall(r"[A-Za-zÀ-ÿ'’.\-]+", text)
    if not words or len(text) > 200:
        return False
    if re.search(r"univ|institut|department|dept|college|school|lab|centre|center|"
                 r"street|road|\d{4,}", text, re.I):  # fmt: skip
        return False
    capitals = sum(1 for wd in words if wd[0].isupper())
    return capitals / len(words) > 0.6


def _strip_mark(text: str) -> str:
    return re.sub(r"^[\d*†‡§¶\s]+", "", text).strip()


def _free_key(key: str, taken: set[str]) -> str:
    n, out = 1, key
    while out in taken:
        n += 1
        out = f"{key}-{n}"
    return out


def _drop_chars(spans: list[Span], count: int) -> list[Span]:
    out: list[Span] = []
    for s in spans:
        if count <= 0 or s.latex:
            out.append(s)
            continue
        if len(s.text) <= count:
            count -= len(s.text)
            continue
        out.append(s.with_text(s.text[count:]))
        count = 0
    return out


def _strip_number(spans: list[Span]) -> list[Span]:
    text = "".join(s.text for s in spans)
    m = HEADING_NUMBER.match(text)
    return _drop_chars(spans, m.end()) if m else spans


def _strip_caption(spans: list[Span]) -> list[Span]:
    text = "".join(s.text for s in spans)
    m = CAPTION_START.match(text)
    return _drop_chars(spans, m.end()) if m else spans


def _strip_lead(spans: list[Span]) -> list[Span]:
    while spans and not spans[0].text.strip():
        spans = spans[1:]
    if spans:
        spans[0] = spans[0].with_text(spans[0].text.lstrip())
    return spans


def _without_number(text: str) -> str:
    return HEADING_NUMBER.sub("", text).strip()


_LABEL = re.compile(r"^\s*(\[\s*\d+\s*\]|\d{1,3}\.(?=\s)|\(\d{1,3}\))\s*")


def _entry(text: str) -> PlainReference:
    m = _LABEL.match(text)
    if m:
        return PlainReference(text[m.end() :].strip(), "", m.group(1).strip())
    return PlainReference(text.strip())


def made_by_sciribe(word) -> dict:
    """What Sciribe's own Word export says it was made with (Phase 10), else {}."""
    for rel in word.part.package.rels.values() if hasattr(word.part.package, "rels") else []:
        if rel.reltype.endswith("/custom-properties"):
            root = etree.fromstring(rel.target_part.blob)
            for prop in root:
                if prop.get("name") == "Sciribe":
                    try:
                        return json.loads("".join(prop.itertext()))
                    except ValueError:
                        return {}
    return {}


def read_word_paper(path: Path, document: Document) -> tuple[Imported, Extracted | None]:
    reader = WordReader(path, document)
    made_by = made_by_sciribe(reader.word)
    reader.made_by = made_by
    known = bool(made_by) and apply_marker(document, made_by)
    imported = reader.read()
    imported.from_sciribe = bool(made_by)
    if known:
        return imported, None
    try:
        from sciribe.core.template_import.word import read_word

        found = read_word(path)
    except Exception:  # noqa: BLE001 - the template is the default's then
        return imported, None
    from sciribe.core.latex.templates import clean_values
    from sciribe.core.template_import.extracted import closest_builtin

    if not found.base:
        found.base = closest_builtin(found)
    found.values = clean_values(found.base_template, found.values)
    document.template = found.base
    return imported, found
