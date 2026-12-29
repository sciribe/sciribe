"""What changing a paper's template changes (PLAN.md §12 Phase 7 step 7b-2): the list
shown before *Switch*, only what differs."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sciribe.core.document.fields import field_has_text
from sciribe.core.latex.templates import VALUE_NAMES, Template
from sciribe.core.text import tx

# The paper's own values, as the template dialog names them, for "Your changes dropped".
_NAMES = {
    **VALUE_NAMES,
    "page_limit": "page limit",
    "max_authors": "most authors",
    "section_numbers": "heading numbers",
    "align_h1": "Heading 1 alignment",
    "align_h2": "Heading 2 alignment",
    "align_h3": "Heading 3 alignment",
    "section_name": "sections in cross-references",
    "figure_separator": "figure caption separator",
    "figure_position": "figure caption position",
    "table_name": "table name",
    "table_numbers": "table numbering",
    "table_separator": "table caption separator",
    "table_caption_caps": "table caption capitals",
    "table_position": "table caption position",
    "table_lines": "lines of tables",
    "table_ref_name": "tables in cross-references",
    "equation_ref_name": "equations in cross-references",
    "statement_numbering": "theorem numbering",
    "keywords_name": "keywords' name",
    "author_details": "author details printed",
    "author_details_start": "author details a new author starts with",
    "extra_options": "class options",
    "margin_top": "top margin",
    "margin_bottom": "bottom margin",
    "margin_left": "left margin",
    "margin_right": "right margin",
    "line_stretch": "line spacing",
    "column_gap": "gap between columns",
}


def value_name(key: str) -> str:
    """A changed value's name, as a list of them says it ("line spacing")."""
    if key in _NAMES:
        return _NAMES[key]
    kind, _, field = key.partition("_")
    which = {"field": tx("switching.on_or_off"), "required": "required", "label": "label"}.get(kind)
    return f"{field} {which}" if which else key.replace("_", " ")


# What a switch changes in the paper, kept for its Undo.
SWITCHED = (
    "blocks",
    "template",
    "template_values",
    "template_custom",
    "figure_name",
    "citation_style",
    "citation_style_csl",
    "abstract_words",
    "max_keywords",
    "references_heading",
    "pages",
    "preamble",
)


def _has_text(document: Any, key: str) -> bool:
    return any(b.type == key and field_has_text(b) for b in document.blocks)


def kept_fields(old: Template, new: Template, document: Any) -> list[str]:
    """The fields a switch keeps on because they have text though the new template has
    them off (the user, 2026-12-22: switching never loses text)."""
    on = {f.key for f in new.opening_fields}
    available = {f.key for f in new.all_fields}
    return [
        f.key
        for f in old.opening_fields
        if f.key not in on and f.key in available and _has_text(document, f.key)
    ]


@dataclass(frozen=True)
class Change:
    text: str
    warn: bool = False  # amber: something with the user's text goes


def switch_changes(
    old: Template,
    new: Template,
    document: Any,
    style_names: tuple[str, str] = ("", ""),
) -> list[Change]:
    """What switching from `old` (with the paper's values) to `new` changes, in the
    order the dialog shows it. `style_names`: the citation style now and the new one's."""
    out: list[Change] = []

    def differs(label: str, a: Any, b: Any) -> None:
        if a != b:
            out.append(Change(f"{label}: {a} → {b}"))

    differs(tx("switching.class"), old.document_class, new.document_class)
    differs(tx("switching.paper"), old.paper, new.paper)
    differs(tx("switching.columns"), old.columns_text, new.columns_text)
    differs(tx("switching.font"), old.font_text, new.font_text)
    differs(tx("switching.citation_style"), *style_names)
    differs(tx("switching.figures"), document.figure_label(old.figure_name), new.figure_name)
    differs("Tables", old.table_name, new.table_name)
    differs(tx("switching.sections_in_cross_references"), old.section_name, new.section_name)
    differs("References heading", old.references_heading, new.references_heading)
    by_key = {f.key: f for f in new.opening_fields}
    kept = kept_fields(old, new, document)
    for f in old.opening_fields:
        if f.key in by_key:
            if f.name != by_key[f.key].name:
                out.append(Change(f"{f.name} named {by_key[f.key].name}"))
        elif f.key in kept:
            out.append(Change(tx("switching.kept_with_its_text_has", name=f.name, name_2=new.name)))
        elif _has_text(document, f.key):
            # Only a template that lacks the field altogether (one from a file).
            out.append(Change(tx("switching.removed_with_its_text", name=f.name), warn=True))
        else:
            out.append(Change(tx("switching.off_it_was_empty", name=f.name)))
    old_keys = {f.key for f in old.opening_fields}
    for f in new.opening_fields:
        if f.key not in old_keys:
            out.append(Change(f"{f.name} added, empty"))
    numbers = document.pages.numbers
    before = old.pages.numbers_on if numbers is None else numbers
    if bool(new.pages.numbers_on) != bool(before and old.pages.numbers):
        out.append(Change(f"Page numbers {'on' if new.pages.numbers_on else 'off'}"))
    values = sorted(getattr(document, "template_values", {}) or {})
    if values:
        names = ", ".join(value_name(k) for k in values)
        count = "1 changed value" if len(values) == 1 else f"{len(values)} changed values"
        out.append(Change(f"Your {count} dropped: {names}"))
    return out
