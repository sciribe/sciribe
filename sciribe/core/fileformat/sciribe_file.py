"""Reading and writing .sciribe files (PLAN.md §6.1).

A .sciribe file is a zip archive of readable JSON:

    manifest.json               format version, document ID, title, dates, document settings
    document.json               the blocks
    comments.json               the comments (only when there are any)
    history.json                the AI history (unless switched off for the paper)
    references.json             the references, as CSL-JSON (only when there are any)
    citation-style.csl          the paper's citation style, when it is an added one
    review.json                 the last literature review search (never exported;
                                dropped six months after it)
    checked.json                the citations that passed the citation check (marks)
    templates/latex/preamble.tex   only when the preamble was edited by hand
    assets/<id>/<name>          a file kept in the paper (an image), with
    assets/<id>/asset.json      its name and media type; a chart's data and settings

Files a later phase adds (metadata.json)
are written by that phase. Writing is safe: the archive goes to a temporary file
that then replaces the original, so a crash never leaves half a file.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sciribe import __version__
from sciribe.core.document.charts import Chart, ChartStyle
from sciribe.core.document.model import (
    FIGURE_NAMES,
    IMAGE_WIDTHS,
    TABLE_ALIGNS,
    TABLE_LINES,
    Asset,
    Block,
    Change,
    Document,
    ListItem,
    PageSettings,
    SourceChange,
    Span,
    authors_from_json,
    authors_json,
    change_from_json,
    change_json,
    comments_from_json,
    comments_json,
    fit_table,
)
from sciribe.core.language import supported
from sciribe.core.latex.templates import custom_extras
from sciribe.core.review.cache import fresh
from sciribe.core.text import tx

FORMAT = "sciribe"
FORMAT_VERSION = 1
EXTENSION = ".sciribe"
COMMENTS = "comments.json"
HISTORY = "history.json"
REFERENCES = "references.json"
CITATION_STYLE = "citation-style.csl"
REVIEW = "review.json"
CHECKED = "checked.json"
PREAMBLE = "templates/latex/preamble.tex"
MAX_NAME = 60  # characters in a suggested file name (PLAN.md §2.1)


class FileFormatError(Exception):
    """A file that cannot be opened, worded for the user."""


@dataclass
class Manifest:
    document_id: str
    title: str
    created: str  # ISO 8601, UTC
    modified: str
    app_version: str = __version__
    format_version: int = FORMAT_VERSION


@dataclass
class SciribeFile:
    document: Document
    manifest: Manifest


# Document <-> JSON ----------------------------------------------------------


def _span_json(span: Span) -> dict:
    out: dict[str, Any] = {"text": span.text}
    if span.bold:
        out["bold"] = True
    if span.italic:
        out["italic"] = True
    if span.color:
        out["color"] = span.color
    if span.highlight:
        out["highlight"] = span.highlight
    if span.underline:
        out["underline"] = True
    if span.strike:
        out["strike"] = True
    if span.link:
        out["link"] = span.link
    if span.script:
        out["script"] = span.script
    if span.label:
        out["label"] = True
    if span.latex:
        out["latex"] = True
    if span.change:
        out["change"] = {
            "kind": span.change.kind,
            "id": span.change.change_id,
            "author": span.change.author,
        }
    if span.comments:
        out["comments"] = list(span.comments)
    if span.note is not None:
        out["note"] = [_span_json(s) for s in span.note]
    return out


def _span(data: dict) -> Span:
    change = data.get("change")
    return Span(
        text=str(data["text"]),
        bold=bool(data.get("bold", False)),
        italic=bool(data.get("italic", False)),
        change=Change(change["kind"], change["id"], change.get("author", "")) if change else None,
        color=data.get("color"),
        highlight=data.get("highlight"),
        underline=bool(data.get("underline", False)),
        script=data.get("script") if data.get("script") in ("sub", "super") else None,
        label=bool(data.get("label", False)),
        comments=tuple(str(c) for c in data.get("comments") or []),
        latex=bool(data.get("latex", False)),
        strike=bool(data.get("strike", False)),
        link=str(data["link"]) if data.get("link") else None,
        note=tuple(_span(n) for n in data["note"]) if isinstance(data.get("note"), list) else None,
    )


def _block_json(block: Block) -> dict:
    out: dict[str, Any] = {"id": block.id, "type": block.type}
    if block.type == "heading":
        out["level"] = block.level
        if block.role:
            out["role"] = block.role
        if block.last_review:
            out["last_review"] = True
        if block.key:
            out["key"] = block.key  # its \label, once referred to (Phase 5 step 2a)
    if block.type in ("paragraph", "heading", "title", "keywords", "references"):
        out["text"] = [_span_json(s) for s in block.spans]
    if block.type == "list":
        out["items"] = [
            {"level": i.level, "ordered": i.ordered, "text": [_span_json(s) for s in i.spans]}
            for i in block.items
        ]
    if block.type == "statement":
        out["env"] = block.env
        if block.title:
            out["title"] = block.title
        if block.key:
            out["key"] = block.key
        # Its body: paragraphs, lists and equations (step 4b-1b).
        out["children"] = [_block_json(c) for c in block.children]
    if block.type in ("quote", "abstract"):
        out["paragraphs"] = [[_span_json(s) for s in p] for p in block.paragraphs]
    if block.type == "keywords":
        out["keywords"] = list(block.keywords)
        if any(block.keyword_changes):
            out["keyword_changes"] = [
                {"kind": c.kind, "id": c.change_id, "author": c.author} if c else None
                for c in block.keyword_changes
            ]
        if any(block.keyword_comments):
            out["keyword_comments"] = [list(c) for c in block.keyword_comments]
    if block.type == "authors":
        out.update(authors_json(block.authors, block.affiliations))
    if block.type == "latex" or (block.type == "authors" and block.source):
        out["source"] = block.source
    if block.source_changes:
        out["source_changes"] = [c.to_json() for c in block.source_changes]
    if block.type == "image":
        out["asset"] = block.asset
        out["text"] = [_span_json(s) for s in block.spans]  # the caption
        if block.width != 100:
            out["width"] = block.width
        if block.wide:
            out["wide"] = True
        if block.key:
            out["key"] = block.key
    if block.type == "table":
        out["text"] = [_span_json(s) for s in block.spans]  # the caption
        out["paragraphs"] = [[_span_json(s) for s in p] for p in block.paragraphs]  # cells
        out["columns"] = list(block.columns)
        out["lines"] = block.lines
        if block.cell_spans:
            out["cell_spans"] = [list(c) for c in block.cell_spans]
        if block.wide:
            out["wide"] = True
        if block.key:
            out["key"] = block.key
    if block.placement:
        out["placement"] = block.placement
    if block.change:
        out["change"] = change_json(block.change)
    if block.align:
        out["align"] = block.align
    return out


# What a statement's body holds (step 4b-1b).
STATEMENT_CHILDREN = {"paragraph", "list", "latex"}

BLOCK_TYPES = {
    "paragraph",
    "heading",
    "list",
    "quote",
    "latex",
    "pagebreak",
    "columnbreak",
    "title",
    "authors",
    "abstract",
    "keywords",
    "references",
    "image",
    "table",
    "statement",
}


def _block(data: dict) -> Block:
    block = _read_block(data)
    if block.type == "statement":
        # Its body (step 4b-1b); a file from before then has paragraphs only.
        if "children" in data:
            block.children = [
                _block(c) for c in data["children"] if c.get("type") in STATEMENT_CHILDREN
            ]
        else:
            block.children = [Block("paragraph", p) for p in block.paragraphs]
        block.paragraphs = []
        if not block.children or block.children[0].type != "paragraph":
            block.children.insert(0, Block("paragraph"))
    return fit_table(block) if block.type == "table" else block


def _read_block(data: dict) -> Block:
    kind = data["type"]
    if kind not in BLOCK_TYPES:
        raise FileFormatError(tx("file.it_has_a_kind_of", kind=kind))
    authors, affiliations = authors_from_json(data) if kind == "authors" else ([], [])
    return Block(
        type=kind,
        spans=[_span(s) for s in data.get("text", [])],
        level=int(data.get("level", 1)),
        role=str(data.get("role", "")) if kind == "heading" else "",
        last_review=bool(data.get("last_review")) if kind == "heading" else False,
        source=str(data.get("source", "")),
        source_changes=[SourceChange.from_json(c) for c in data.get("source_changes", [])],
        id=str(data["id"]),
        items=[
            ListItem(
                [_span(s) for s in i.get("text", [])],
                int(i.get("level", 0)),
                bool(i.get("ordered", False)),
            )
            for i in data.get("items", [])
        ],
        paragraphs=[[_span(s) for s in p] for p in data.get("paragraphs", [])],
        keywords=[str(k) for k in data.get("keywords", [])],
        keyword_changes=[
            Change(c["kind"], c["id"], c.get("author", "")) if c else None
            for c in data.get("keyword_changes", [])
        ],
        keyword_comments=[tuple(str(i) for i in c) for c in data.get("keyword_comments", [])],
        authors=authors,
        affiliations=affiliations,
        align=data.get("align"),
        asset=str(data.get("asset", "")),
        width=data.get("width") if data.get("width") in IMAGE_WIDTHS else 100,
        wide=data.get("wide") is True,
        key=str(data.get("key", "")),
        columns=[c if c in TABLE_ALIGNS else "l" for c in data.get("columns", [])],
        lines=data.get("lines") if data.get("lines") in TABLE_LINES else "booktabs",
        placement=_placement(data.get("placement")),
        cell_spans=_cell_spans(data.get("cell_spans")),
        change=change_from_json(data.get("change"))
        if data.get("type") in ("image", "table", "statement")
        else None,
        env=str(data.get("env", "")) if kind == "statement" else "",
        title=str(data.get("title", "")) if kind == "statement" else "",
    )


def _cell_spans(value: object) -> list[tuple[int, int]]:
    """Merged cells as saved; fit_table drops them if they don't fit the grid."""
    if not isinstance(value, list):
        return []
    out = []
    for item in value:
        if not (
            isinstance(item, list) and len(item) == 2 and all(isinstance(v, int) for v in item)
        ):
            return []
        out.append((item[0], item[1]))
    return out


def _placement(value: object) -> str:
    """A float placement as LaTeX takes it (h, t, b, p, !, H); "" for anything else."""
    return value if isinstance(value, str) and re.fullmatch(r"[htbpH!]{1,6}", value) else ""


def document_json(document: Document) -> dict:
    return {"blocks": [_block_json(b) for b in document.blocks]}


def word_count(document: Document) -> int:
    """The document's words, all blocks: to notice text lost at once."""

    def walk(value) -> int:
        if isinstance(value, dict):
            return sum(
                len(v.split()) if k == "text" and isinstance(v, str) else walk(v)
                for k, v in value.items()
            )
        if isinstance(value, list):
            return sum(walk(v) for v in value)
        return 0

    return walk(document_json(document)["blocks"])


def content_key(document: Document) -> str:
    """What the reader sees, as one string: equal keys mean nothing new to save.

    Block ids and empty paragraphs at the end are left out: the Word view
    adds both on its own (a fresh id, a paragraph after a final list)."""
    blocks = document_json(document)["blocks"]
    while (
        blocks
        and blocks[-1]["type"] == "paragraph"
        and not any(s["text"].strip() for s in blocks[-1]["text"])
    ):
        blocks.pop()
    for block in blocks:
        block.pop("id")
    settings = [
        document.template,
        document.language,
        document.spellcheck,
        document.preamble,
        document.abstract_words,
        document.max_keywords,
        document.track_changes,
        document.references_heading,
        document.citation_style,
        document.figure_name,
        document.pages.to_json(),
        document.template_values,
        document.template_custom,
    ]
    comments = comments_json(document.anchored_comments())
    history = document.ai_history if document.save_history else []
    # A file deleted in the Assets tab is a change to save (Phase 5 step 5b).
    settings.append(sorted(document.assets))
    return json.dumps(
        [
            blocks,
            settings,
            comments,
            document.save_history,
            history,
            document.references,
            document.review,
            document.checked_citations,
        ],
        sort_keys=True,
    )


# Names ----------------------------------------------------------------------


_COMMAND = re.compile(r"\\[A-Za-z]+\*?(?:\[[^\]]*\]|\{[^}]*\})*")


def document_title(document: Document) -> str:
    """The document's title, for the window and the suggested file name: the title
    field, or without one the first line of text in the document."""
    for block in document.blocks:
        if block.type == "title" and block.text.strip():
            return " ".join(block.text.split())
    for block in document.blocks:
        if block.type in ("paragraph", "heading", "list", "quote", "statement"):
            line = block.text.strip().split("\n")[0]
            line = " ".join(_COMMAND.sub(" ", line).split())  # \cite{…} is not a name
            if line:
                return line
    return ""


_NOT_IN_NAMES = re.compile(r'[/\\:*?"<>|\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10))}
_RESERVED |= {f"LPT{i}" for i in range(1, 10)}


def suggested_filename(title: str) -> str:
    """A file name from the title: at most 60 characters, cut at a word
    boundary, without characters file names cannot hold; else "Untitled"."""
    name = " ".join(_NOT_IN_NAMES.sub(" ", title).split())
    if len(name) > MAX_NAME:
        cut = name[: MAX_NAME + 1]
        name = cut.rsplit(" ", 1)[0] if " " in cut else name[:MAX_NAME]
    name = name.strip(" .")  # Windows drops trailing dots and spaces
    if not name or name.upper() in _RESERVED:
        name = "Untitled"
    return name + EXTENSION


# Files ----------------------------------------------------------------------


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def write(document: Document, path: Path, *, created: str | None = None) -> Manifest:
    """Write `document` to `path` safely; returns the manifest written."""
    now = _now()
    manifest = Manifest(
        document_id=document.id,
        title=document_title(document),
        created=created or now,
        modified=now,
    )
    manifest_json = {
        "format": FORMAT,
        "format_version": manifest.format_version,
        "app_version": manifest.app_version,
        "document_id": manifest.document_id,
        "title": manifest.title,
        "created": manifest.created,
        "modified": manifest.modified,
        "settings": {
            "template": document.template,
            "language": document.language,
            "spellcheck": document.spellcheck,
            **({"abstract_words": document.abstract_words} if document.abstract_words else {}),
            **({"max_keywords": document.max_keywords} if document.max_keywords else {}),
            **({"track_changes": True} if document.track_changes else {}),
            **({} if document.save_history else {"save_history": False}),
            **(
                {"references_heading": document.references_heading}
                if document.references_heading
                else {}
            ),
            **({"citation_style": document.citation_style} if document.citation_style else {}),
            **({"figure_name": document.figure_name} if document.figure_name else {}),
            **({"pages": document.pages.to_json()} if document.pages.to_json() else {}),
            **({"template_values": document.template_values} if document.template_values else {}),
            **({"template_custom": document.template_custom} if document.template_custom else {}),
        },
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=".sciribe-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as raw, zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as zf:
            dump = {"ensure_ascii": False, "indent": 2}
            zf.writestr("manifest.json", json.dumps(manifest_json, **dump))
            zf.writestr("document.json", json.dumps(document_json(document), **dump))
            if document.preamble is not None:
                zf.writestr(PREAMBLE, document.preamble)
            # Only comments whose passage is still there (PLAN.md §2.4).
            comments = document.anchored_comments()
            if comments:
                zf.writestr(COMMENTS, json.dumps(comments_json(comments), **dump))
            if document.save_history and document.ai_history:
                zf.writestr(HISTORY, json.dumps(document.ai_history, **dump))
            if document.references:
                zf.writestr(REFERENCES, json.dumps(document.references, **dump))
            if document.citation_style and document.citation_style_csl:
                zf.writestr(CITATION_STYLE, document.citation_style_csl)
            if document.review:
                zf.writestr(REVIEW, json.dumps(document.review, **dump))
            if document.checked_citations:
                zf.writestr(CHECKED, json.dumps(document.checked_citations, **dump))
            for asset in document.assets.values():
                about = {"name": asset.name, "mime": asset.mime}
                if asset.key:
                    about["key"] = asset.key
                if asset.chart:
                    about["chart"] = asset.chart  # its data and settings (step 6)
                if asset.chart_style:
                    about["chart_style"] = asset.chart_style  # drawn in (step 6b-2)
                zf.writestr(f"assets/{asset.id}/asset.json", json.dumps(about, **dump))
                # Images are compressed already: stored as they are.
                zf.writestr(asset.path, asset.data, compress_type=zipfile.ZIP_STORED)
            raw.flush()
            os.fsync(raw.fileno())
        os.replace(temp, path)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise
    return manifest


def _words(value) -> int | None:
    """A positive whole number as saved (the abstract's most words, the most
    keywords); anything else is ignored."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None


def _template_values(settings: dict) -> dict:
    """The paper's own template values as saved (step 7a): names with plain values; the
    template checks them when it uses them."""
    return plain_values(settings.get("template_values"))


def plain_values(values: Any) -> dict:
    """Template values as JSON keeps them: plain values and lists of words (an author's
    details printed); anything else dropped."""
    if not isinstance(values, dict):
        return {}

    def plain(v: Any) -> bool:
        if isinstance(v, list):
            return all(isinstance(x, str) for x in v)
        return v is None or isinstance(v, (str, int, float))

    return {str(k): v for k, v in values.items() if plain(v)}


def _template_custom(settings: dict) -> dict | None:
    """The copy of a saved template the paper carries (step 7b-2b), or None."""
    data = settings.get("template_custom")
    if not isinstance(data, dict) or not isinstance(data.get("key"), str):
        return None
    return {
        "key": data["key"],
        "name": str(data.get("name") or "Custom template"),
        "category": str(data.get("category") or ""),
        "base": str(data.get("base") or ""),
        "values": plain_values(data.get("values")),
        # What a template made from a file brought (its class's files, steps 7h–7l).
        **custom_extras(data),
    }


_ASSET_ID = re.compile(r"^assets/([A-Za-z0-9_-]+)/asset\.json$")
_ASSET_NAME = re.compile(r"^[A-Za-z0-9_.-]+$")


def _read_assets(zf: zipfile.ZipFile, names: set[str]) -> dict[str, Asset]:
    """The files kept in the paper; one whose description or file is missing is left out."""
    assets: dict[str, Asset] = {}
    for entry in sorted(names):
        match = _ASSET_ID.match(entry)
        if not match:
            continue
        try:
            about = json.loads(zf.read(entry))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
        name = str(about.get("name", "")) if isinstance(about, dict) else ""
        asset_id = match.group(1)
        path = f"assets/{asset_id}/{name}"
        if not _ASSET_NAME.match(name) or name == "asset.json" or path not in names:
            continue
        mime, key = str(about.get("mime", "")), str(about.get("key", ""))
        chart = about.get("chart")
        chart = Chart.from_json(chart).to_json() if isinstance(chart, dict) else None
        style = ChartStyle.from_json(about.get("chart_style")) if chart else None
        assets[asset_id] = Asset(
            asset_id, name, zf.read(path), mime, key, chart, style.to_json() if style else None
        )
    return assets


def read(path: Path) -> SciribeFile:
    """Read a .sciribe file; raises FileFormatError worded for the user."""
    try:
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            if "manifest.json" not in names or "document.json" not in names:
                raise FileFormatError(tx("file.it_is_not_a_sciribe"))
            manifest = json.loads(zf.read("manifest.json"))
            body = json.loads(zf.read("document.json"))
            preamble = zf.read(PREAMBLE).decode("utf-8") if PREAMBLE in names else None
            comments = json.loads(zf.read(COMMENTS)) if COMMENTS in names else []
            history = json.loads(zf.read(HISTORY)) if HISTORY in names else []
            references = json.loads(zf.read(REFERENCES)) if REFERENCES in names else []
            style_csl = zf.read(CITATION_STYLE).decode("utf-8") if CITATION_STYLE in names else ""
            try:  # an optimisation only: a damaged one is dropped, the paper opens
                review = json.loads(zf.read(REVIEW)) if REVIEW in names else None
            except (json.JSONDecodeError, UnicodeDecodeError):
                review = None
            try:  # an optimisation too: a damaged one means checking again
                checked = json.loads(zf.read(CHECKED)) if CHECKED in names else []
            except (json.JSONDecodeError, UnicodeDecodeError):
                checked = []
            assets = _read_assets(zf, names)
    except FileNotFoundError as exc:
        raise FileFormatError(tx("file.the_file_was_not_found")) from exc
    except (zipfile.BadZipFile, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise FileFormatError(tx("file.it_is_damaged_or_not")) from exc
    if manifest.get("format") != FORMAT:
        raise FileFormatError(tx("file.it_is_not_a_sciribe"))
    version = manifest.get("format_version")
    if not isinstance(version, int) or version > FORMAT_VERSION:
        made = manifest.get("app_version", "a newer version")
        raise FileFormatError(tx("file.it_was_made_with_sciribe", made=made))
    settings = manifest.get("settings", {})
    try:
        document = Document(
            blocks=[_block(b) for b in body.get("blocks", [])],
            id=str(manifest["document_id"]),
            template=settings.get("template", "ieee-conference"),
            preamble=preamble,
            language=supported(settings.get("language")),
            spellcheck=bool(settings.get("spellcheck", True)),
            abstract_words=_words(settings.get("abstract_words")),
            max_keywords=_words(settings.get("max_keywords")),
            track_changes=settings.get("track_changes") is True,
            references_heading=str(settings.get("references_heading") or ""),
            citation_style=str(settings.get("citation_style") or ""),
            citation_style_csl=style_csl,
            figure_name=settings.get("figure_name")
            if settings.get("figure_name") in FIGURE_NAMES
            else "",
            pages=PageSettings.from_json(settings.get("pages")),
            template_values=_template_values(settings),
            template_custom=_template_custom(settings),
            comments=comments_from_json(comments),
            ai_history=[h for h in history if isinstance(h, dict)]
            if isinstance(history, list)
            else [],
            save_history=settings.get("save_history") is not False,
            references=[r for r in references if isinstance(r, dict) and r.get("id")]
            if isinstance(references, list)
            else [],
            review=review if fresh(review) else None,
            checked_citations=[c for c in checked if isinstance(c, str)]
            if isinstance(checked, list)
            else [],
            assets=assets,
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise FileFormatError(tx("file.it_is_damaged")) from exc
    return SciribeFile(
        document,
        Manifest(
            document_id=document.id,
            title=str(manifest.get("title", "")),
            created=str(manifest.get("created", "")),
            modified=str(manifest.get("modified", "")),
            app_version=str(manifest.get("app_version", "")),
            format_version=version,
        ),
    )
