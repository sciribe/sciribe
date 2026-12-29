"""Block-level sync between the document and the LaTeX view (PLAN.md §6.3).

When the LaTeX source is edited, only the chunks that changed are read back.
Unchanged blocks are kept as they are, including their ids and pending tracked
changes, and the user's own LaTeX for each block is remembered so that it is
written back unchanged.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from sciribe.core.document.model import (
    FIELD_ORDER,
    Block,
    Document,
    SourceChange,
    insert_field,
    is_field,
)
from sciribe.core.text import tx

from .authors import read_authors
from .comments import comment_ranges
from .parser import HEADING_COMMANDS, parse_chunk, split_chunks, split_source
from .templates import Template, template_for
from .tracked import (
    DEL_CLOSE,
    DEL_OPEN,
    INS_CLOSE,
    INS_MID,
    INS_OPEN,
    Deleted,
    Resolver,
    extract,
    has_sentinels,
    insert,
    strip,
)
from .writer import BEGIN, LatexSource, document_preamble, write_document


@dataclass
class SyncResult:
    ok: bool
    message: str = ""
    changed_blocks: int = 0
    # Comments added in the LaTeX view that couldn't be placed (on commands only).
    unplaced: list[str] = field(default_factory=list)


@dataclass
class LatexSync:
    """Remembers what the LaTeX view last showed for each block."""

    # block id -> (content hash, the LaTeX for that block)
    sources: dict[str, tuple[str, str]] = field(default_factory=dict)
    last: LatexSource | None = None
    # The pending changes shown in the LaTeX view (tracked.py): authors by change id
    # and the deleted text behind each deletion mark, kept across renders.
    authors: dict[str, str] = field(default_factory=dict)
    deleted: dict[str, Deleted] = field(default_factory=dict)
    keyword_blocks: set[str] = field(default_factory=set)  # their runs are chips

    def render(self, document: Document) -> LatexSource:
        """The LaTeX to show in the LaTeX view (and to compile); its chunks carry the
        pending changes' sentinels, `text` is clean."""
        self.last = write_document(document, self.sources, tracked=True)
        self.authors.update(self.last.authors)
        self.deleted.update(self.last.deleted)
        self.keyword_blocks = {b.id for b in document.blocks if b.type == "keywords"}
        by_id = {b.id: b for b in document.blocks}
        self.sources = {
            block_id: (by_id[block_id].content_hash(), chunk)
            for block_id, chunk in self.last.chunks
            if block_id in by_id
        }
        return self.last

    def changes(self) -> dict:
        """The pending changes of the last render, for the LaTeX view: ranges in its
        text, with each change's author and each deletion's text."""
        assert self.last is not None
        text = self.last.text
        ranges: list[dict] = []
        at = len(f"{self.last.preamble}\n{BEGIN}\n\n")
        for block_id, chunk in self.last.chunks:
            clean, found = extract(chunk)
            for r in found:
                for k in ("from", "to", "at"):
                    if k in r:
                        r[k] += at
                if r["kind"] == "ins" and block_id in self.keyword_blocks:
                    r["chip"] = True  # rejecting it takes its separator too
            ranges += found
            at += len(clean) + 2
        keys = {r["key"] for r in ranges if r["kind"] == "del"}
        ids = {r["id"] for r in ranges if r["kind"] == "ins"} | {
            self.deleted[k].change_id for k in keys if k in self.deleted
        }
        return {
            "text": text,
            "ranges": ranges,
            "authors": {i: self.authors.get(i) or "AI" for i in ids},
            "deleted": {
                k: {"id": d.change_id, "latex": d.latex, "chip": d.chip}
                for k, d in self.deleted.items()
                if k in keys
            },
        }

    def comments(self, document: Document) -> list[dict]:
        """Where the comments are in the last render's text (comments.py):
        {"id", "from", "to"}; a comment may have several places."""
        assert self.last is not None
        by_id = {b.id: b for b in document.blocks}
        out: list[dict] = []
        at = len(f"{self.last.preamble}\n{BEGIN}\n\n")
        for block_id, chunk in self.last.chunks:
            clean = strip(chunk)
            block = by_id.get(block_id)
            if block is not None:
                out += comment_ranges(block, clean, at)
            at += len(clean) + 2
        return out

    def apply(self, document: Document, source: str, changes: dict | None = None) -> SyncResult:
        """Read an edited LaTeX source back into the document. `changes` holds the
        LaTeX view's pending changes as `changes()` gives them, mapped through the
        edits; without it, edited blocks read as if their changes were accepted.
        Headings are read by the paper's template's commands (report's chapters)."""
        template = template_for(document)
        token = HEADING_COMMANDS.set(template.heading_commands)
        try:
            return self._apply(document, source, changes, template)
        finally:
            HEADING_COMMANDS.reset(token)

    def _apply(
        self, document: Document, source: str, changes: dict | None, template: Template
    ) -> SyncResult:
        tracked = changes is not None
        if changes is not None:
            self.authors.update(changes.get("authors") or {})
            for key, d in (changes.get("deleted") or {}).items():
                self.deleted[key] = Deleted(d["id"], d.get("latex") or "", d.get("chip") or "")
            source = insert(source, list(changes.get("ranges") or []))
        parts = split_source(source)
        if parts is None:
            return SyncResult(False, tx("latex.needs_begin_and_end"))
        preamble, body = parts
        preamble = strip(preamble)
        if self.last is None:
            self.render(document)
        assert self.last is not None

        old = self.last.chunks
        new_chunks = split_chunks(body)
        by_id = {b.id: b for b in document.blocks}
        # Compared with their sentinels when the view sent its changes: accepting a
        # change there changes the block, not its text.
        before = [c if tracked else strip(c) for _, c in old]
        matcher = SequenceMatcher(a=before, b=new_chunks, autojunk=False)
        resolver = Resolver(self.authors, self.deleted)
        blocks: list[Block] = []
        chunks: list[str] = []  # each block's LaTeX, with its sentinels
        changed = 0
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                for (block_id, old_chunk), chunk in zip(old[i1:i2], new_chunks[j1:j2], strict=True):
                    block = by_id.get(block_id) or parse_chunk(chunk)
                    blocks.append(block)
                    chunks.append(old_chunk if block_id in by_id else chunk)
                continue
            # Edited chunks keep the id of the block they replace, where there is one.
            reused_ids = [block_id for block_id, _ in old[i1:i2]]
            for k, chunk in enumerate(new_chunks[j1:j2]):
                block_id = reused_ids[k] if k < len(reused_ids) else None
                block = _read_chunk(chunk, block_id, resolver)
                old_block = by_id.get(block_id) if block_id else None
                if (
                    block.type == "heading"
                    and old_block is not None
                    and old_block.type == "heading"
                ):
                    block.role = old_block.role  # the outline's choice isn't in the LaTeX
                    block.last_review = old_block.last_review
                blocks.append(block)
                chunks.append(chunk)
                changed += 1

        blocks = _place_fields(blocks, chunks)
        # Authors edited in the LaTeX view are read back into the form when the form
        # writes them the same way; otherwise they stay as written and keep the
        # form's last data, for "Use the form again" (PLAN.md §2.2.2).
        for block in blocks:
            old_block = by_id.get(block.id)
            if block.type == "authors" and block.source and old_block is not block:
                if old_block is not None and old_block.type == "authors":
                    block.authors, block.affiliations = old_block.authors, old_block.affiliations
                read = read_authors(block.source, block.authors, block.affiliations, template)
                if read is not None:
                    block.authors, block.affiliations = read
                    block.source = ""
        chunk_for = dict(zip((b.id for b in blocks), chunks, strict=True))
        # Empty fields write nothing, so the LaTeX can't show them; they stay.
        written = {block_id for block_id, _ in old}
        kept = [b for b in document.blocks if is_field(b) and b.id not in written]
        for field_ in kept:
            if not any(b.type == field_.type for b in blocks):
                insert_field(blocks, field_)
        document.blocks = blocks
        # The preamble is the user's only once they change it: packages Sciribe adds
        # for the blocks (writer.block_packages) don't make it theirs.
        if preamble.strip() != strip(self.last.preamble).strip():
            generated = document_preamble(document)
            document.preamble = None if preamble.strip() == generated.strip() else preamble

        shown = [b for b in blocks if b.id in chunk_for]
        self.sources = {b.id: (b.content_hash(), chunk_for[b.id]) for b in shown}
        self.last = LatexSource(preamble, [(b.id, chunk_for[b.id]) for b in shown])
        return SyncResult(True, changed_blocks=changed)


# A chunk that is one pending insertion as a whole (Ask's new list or heading): its
# text, and the change it belongs to.
_WHOLE_INSERTION = re.compile(
    f"\\s*{INS_OPEN}([^{INS_MID}{INS_CLOSE}]*){INS_MID}(.*){INS_CLOSE}\\s*", re.S
)
_WHOLE_DELETION = re.compile(f"\\s*{DEL_OPEN}([^{DEL_CLOSE}]*){DEL_CLOSE}\\s*")
_SENTINELS = re.compile(f"[{INS_OPEN}{INS_MID}{INS_CLOSE}{DEL_OPEN}{DEL_CLOSE}]")


def _read_chunk(chunk: str, block_id: str | None, resolver: Resolver) -> Block:
    """A chunk of the LaTeX view read into a block, its pending changes resolved. A
    chunk inserted as a whole is read without its marks, so a new list or heading is
    one (not a LaTeX block); then all its text is the insertion."""
    whole = _WHOLE_INSERTION.fullmatch(chunk)
    if whole and not _SENTINELS.search(whole.group(2)):
        block = parse_chunk(whole.group(2), block_id)
        if block.type in ("image", "table", "statement"):
            block.change = resolver.change("insertion", whole.group(1))  # steps 3d, 4b-1
            return block
        if block.type != "latex":
            return resolver.inserted(block, whole.group(1))
    # A figure or table pending deletion as a whole (step 3d): its deletion mark alone.
    gone = _WHOLE_DELETION.fullmatch(chunk)
    info = resolver.deleted.get(gone.group(1)) if gone else None
    if info is not None and info.latex:
        block = parse_chunk(info.latex, block_id)
        if block.type in ("image", "table", "statement"):
            block.change = resolver.change("deletion", info.change_id)
            return block
        if block.type == "latex":
            # A LaTeX block (an equation) deleted as a whole (step 4a-1).
            author = resolver.change("deletion", info.change_id).author
            change = SourceChange("deletion", info.change_id, author, 0, 0, info.latex)
            return Block("latex", source="", id=block.id, source_changes=[change])
    block = parse_chunk(chunk, block_id)
    return resolver.block(block) if has_sentinels(chunk) else block


def _place_fields(blocks: list[Block], chunks: list[str]) -> list[Block]:
    """The title and abstract count as fields only at the top, in their order and
    once each (PLAN.md §2.2.2); anywhere else their LaTeX is kept as a LaTeX block."""
    out: list[Block] = []
    rank = -1  # the last field's place in FIELD_ORDER
    top = True
    last = len(blocks) - 1
    for n, (block, chunk) in enumerate(zip(blocks, chunks, strict=True)):
        # The References section counts only as the last block (PLAN.md §3, step 2).
        if block.type == "references" and n != last:
            block = Block("latex", source=strip(chunk), id=block.id)
        if is_field(block):
            place = FIELD_ORDER.index(block.type)
            if top and place > rank:
                rank = place
                out.append(block)
                continue
            block = Block("latex", source=strip(chunk), id=block.id)
        top = False
        out.append(block)
    return out
