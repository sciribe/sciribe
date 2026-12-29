"""The opening fields following the paper's template values (PLAN.md §7.1, Phase 7
step 7a-2d): switched on or off, their labels restyled or renamed."""

from __future__ import annotations

from sciribe.core.document.model import Block, Document, Span, field_block
from sciribe.core.latex.templates import (
    FIELD_ORDER_KEYS,
    LABELLED_FIELDS,
    OpeningField,
    Template,
    label_for,
    label_name,
)


def field_has_text(block: Block) -> bool:
    """Whether an opening field holds anything the user wrote (its label aside)."""
    if block.type == "authors":
        return bool(block.authors or (block.source or "").strip())
    if block.type == "keywords":
        return any(k.strip() for k in block.keywords)
    spans = [s for p in block.paragraphs for s in p] if block.type == "abstract" else block.spans
    return any(s.text.strip() for s in spans if not s.label)


def _field(template: Template, key: str) -> OpeningField | None:
    return next((f for f in template.opening_fields if f.key == key), None)


def _label_spans(block: Block) -> list[Span]:
    """The spans a field's label is in: the abstract's first paragraph, the keywords'."""
    if block.type == "abstract":
        if not block.paragraphs:
            block.paragraphs.append([])
        return block.paragraphs[0]
    return block.spans


def relabel(block: Block, old: OpeningField, new: OpeningField) -> None:
    """The field's label in the new style; a label retyped by the user keeps its name,
    one with the template's old name takes the new."""
    spans = _label_spans(block)
    typed = label_name("".join(s.text for s in spans if s.label))
    name = typed or new.name
    if typed == old.name:
        name = new.name
    text = label_for(name, new.label, new.separator)
    spans[:] = [s for s in spans if not s.label]
    if text:
        spans.insert(0, Span(text, label=True))


def fields_follow(document: Document, old: Template, new: Template) -> None:
    """The paper's opening fields after the template's changed: a field switched off
    removed, one switched on put back empty in its place, labels restyled."""
    blocks = document.blocks
    for key in FIELD_ORDER_KEYS:
        before, after = _field(old, key), _field(new, key)
        if before and not after:
            blocks[:] = [b for b in blocks if b.type != key]
        elif after and not before and not any(b.type == key for b in blocks):
            rank = FIELD_ORDER_KEYS.index(key)
            at = 0
            while (
                at < len(blocks)
                and blocks[at].type in FIELD_ORDER_KEYS
                and FIELD_ORDER_KEYS.index(blocks[at].type) < rank
            ):
                at += 1
            blocks.insert(at, field_block(key, after.label_text))
        elif before and after and key in LABELLED_FIELDS:
            if (before.label, before.name) != (after.label, after.name):
                for block in blocks:
                    if block.type == key:
                        relabel(block, before, after)
