"""Citations written as text in a Word or PDF paper linked to their references (PLAN.md
§7, Phase 11 step 11c): "[3]", "[1–4, 7]", superscript numbers, "(Smith, 2020; Lee and
Kim, 2019)" and "Smith et al. (2020)" found by pattern and matched to the reference
list; each made a citation as a tracked change by *Import* (the text it replaces
pending deletion), so rejecting it brings the text back. What looks like a citation
but matches nothing is given to the AI, then left as text with a check."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, replace

from sciribe.core.document.model import Block, Change, Span, new_id
from sciribe.core.text import tx

from .import_base import AI_AUTHOR, IMPORT_AUTHOR, Check, Imported

_NUMBERS = re.compile(r"\[(\d{1,3}(?:\s*[-–—,]\s*\d{1,3})*)\]")
_SUPERSCRIPT = re.compile(r"^\s*(\d{1,3}(?:\s*[-–—,]\s*\d{1,3})*)\s*$")
_NAME = r"[A-Z][A-Za-z'’\-]+(?:\s(?:van|von|de|der|da|del|di|le|la)\s[A-Z][A-Za-z'’\-]+)?"
_AUTHORS = rf"{_NAME}(?:\s+et\s+al\.?|\s+(?:and|&)\s+{_NAME})?"
_YEAR = r"(?:19|20)\d{2}[a-z]?"
# (Smith, 2020; Lee and Kim, 2019a) or (Smith 2020, p. 5)
_PAREN = re.compile(rf"\((?:e\.g\.,?\s*|see\s+)?((?:{_AUTHORS},?\s+{_YEAR}(?:,\s*{_YEAR})*"
                    rf"(?:,\s*pp?\.\s*[\d–-]+)?(?:;\s*)?)+)\)")  # fmt: skip
# Smith et al. (2020)
_NARRATIVE = re.compile(rf"({_AUTHORS})\s+\(({_YEAR})\)")
_ONE = re.compile(rf"({_AUTHORS}),?\s+((?:{_YEAR})(?:,\s*{_YEAR})*)")
_LOOKS_CITED = re.compile(rf"\[\s*\d|\(\s*[A-Z][^()]{{0,80}}{_YEAR}[^()]*\)")


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


@dataclass
class Unmatched:
    block_id: str
    text: str  # the citation-like text, as in the paragraph


class Index:
    """The reference list as the paper's text refers to it: by number, by first
    author and year."""

    def __init__(self, imported: Imported) -> None:
        self.by_number: dict[int, str] = {}
        self.by_name: dict[tuple[str, str], list[str]] = {}
        refs = {str(r.get("id")): r for r in imported.document.references}
        for n, entry in enumerate(imported.plain_references, start=1):
            label = re.sub(r"[^\d]", "", entry.label or "")
            self.by_number[int(label) if label else n] = entry.key
        for key, item in refs.items():
            people = item.get("author") or item.get("editor") or []
            family = people[0].get("family") or "" if people else ""
            if people and not family:
                # "T. N. Kipf and M. Welling", "Smith, J.": the first name-like word.
                names = re.findall(r"[A-ZÀ-Þ][A-Za-zÀ-ÿ'’\-]{2,}", people[0].get("literal") or "")
                family = names[0] if names else ""
            parts = (item.get("issued") or {}).get("date-parts") or [[]]
            year = str(parts[0][0]) if parts and parts[0] else ""
            if family and year:
                self.by_name.setdefault((_fold(family.split()[-1]), year), []).append(key)
        # Entries kept as written: their first word and year.
        for entry in imported.plain_references:
            if entry.key in refs and (refs[entry.key].get("note") == "imported as written"):
                year = re.search(r"(?:19|20)\d{2}", entry.text)
                first = re.match(r"\s*([A-Z][A-Za-z'’\-]+)", entry.text)
                if year and first:
                    self.by_name.setdefault((_fold(first.group(1)), year.group()), []).append(
                        entry.key
                    )

    def numbers(self, text: str) -> list[str] | None:
        keys: list[str] = []
        for part in re.split(r"\s*,\s*", text):
            bounds = re.split(r"\s*[-–—]\s*", part)
            try:
                low, high = int(bounds[0]), int(bounds[-1])
            except ValueError:
                return None
            if high < low or high - low > 30:
                return None
            for n in range(low, high + 1):
                if n not in self.by_number:
                    return None
                keys.append(self.by_number[n])
        return keys or None

    def names(self, authors: str, years: str) -> list[str] | None:
        family = re.split(r"\s+(?:et\s+al|and|&)\b", authors.strip())[0].split()[-1]
        keys: list[str] = []
        for year in re.findall(_YEAR, years):
            found = self.by_name.get((_fold(family), year[:4]), [])
            if len(found) > 1 and year[4:]:  # 2020a, 2020b: the order they are listed in
                index = ord(year[4]) - ord("a")
                found = found[index : index + 1]
            if len(found) != 1:
                return None
            keys.append(found[0])
        return keys or None


def _cite(keys: list[str], narrative: bool = False) -> str:
    return f"\\{'citet' if narrative else 'cite'}{{{','.join(keys)}}}"


def _replaced(span: Span, start: int, end: int, latex: str, author: str) -> list[Span]:
    """The span with text[start:end] pending deletion and the citation pending insertion."""
    change_id = new_id("ch")
    parts = [
        span.with_text(span.text[:start]),
        replace(span, text=span.text[start:end], change=Change("deletion", change_id, author)),
        Span(
            latex, latex=True, change=Change("insertion", change_id, author), comments=span.comments
        ),  # fmt: skip
        span.with_text(span.text[end:]),
    ]
    return [p for p in parts if p.text]


def _text_blocks(blocks: list[Block]):
    for block in blocks:
        if block.type in ("paragraph", "list", "quote", "image", "table", "statement"):
            yield block
            yield from block.children


def link_citations(imported: Imported) -> list[Unmatched]:
    """The paper's citations written as text made citations; what looked like one but
    matched nothing."""
    index = Index(imported)
    if not index.by_number and not index.by_name:
        return []
    numbered = bool(imported.plain_references) and bool(index.by_number) and imported.numbered
    unmatched: list[Unmatched] = []
    linked = 0
    for block in _text_blocks(imported.document.blocks):
        for spans in block.span_lists():
            out: list[Span] = []
            for span in spans:
                if span.latex or span.change or span.note is not None or span.link:
                    out.append(span)
                    continue
                if numbered and span.script == "super":
                    m = _SUPERSCRIPT.match(span.text)
                    keys = index.numbers(m.group(1)) if m else None
                    if keys:
                        clean = replace(span, script=None)
                        out += _replaced(clean, 0, len(span.text), _cite(keys), IMPORT_AUTHOR)
                        linked += 1
                        continue
                pieces, n = _link_span(span, index, numbered, unmatched, block.id)
                out += pieces
                linked += n
            spans[:] = out
    imported.found["citations linked"] += linked
    return unmatched


def _link_span(
    span: Span, index: Index, numbered: bool, unmatched: list[Unmatched], block_id: str
) -> tuple[list[Span], int]:
    found: list[tuple[int, int, str]] = []
    text = span.text
    if numbered:
        for m in _NUMBERS.finditer(text):
            keys = index.numbers(m.group(1))
            if keys:
                found.append((m.start(), m.end(), _cite(keys)))
            else:
                unmatched.append(Unmatched(block_id, m.group()))
    else:
        for m in _PAREN.finditer(text):
            keys: list[str] = []
            for one in _ONE.finditer(m.group(1)):
                got = index.names(one.group(1), one.group(2))
                if got is None:
                    keys = []
                    break
                keys += got
            if keys:
                found.append((m.start(), m.end(), _cite(keys)))
            else:
                unmatched.append(Unmatched(block_id, m.group()))
        for m in _NARRATIVE.finditer(text):
            if any(a <= m.start() < b for a, b, _ in found):
                continue
            keys = index.names(m.group(1), m.group(2))
            if keys:
                found.append((m.start(), m.end(), _cite(keys, narrative=True)))
    if not found:
        return [span], 0
    out: list[Span] = []
    rest = span
    offset = 0
    for start, end, latex in sorted(found):
        pieces = _replaced(rest, start - offset, end - offset, latex, IMPORT_AUTHOR)
        tail = pieces[-1] if pieces and not pieces[-1].latex and not pieces[-1].change else None
        out += pieces[:-1] if tail is not None else pieces
        rest = tail if tail is not None else Span("")
        offset = end
    if rest.text:
        out.append(rest)
    return out, len(found)


# ------------------------------------------------------------------ the AI's part
def citation_request(imported: Imported, unmatched: list[Unmatched]) -> str:
    refs = imported.document.references
    if not refs or not unmatched:
        return ""
    lines = []
    for r in refs[:300]:
        people = r.get("author") or []
        first = (people[0].get("family") or people[0].get("literal") or "") if people else ""
        parts = (r.get("issued") or {}).get("date-parts") or [[]]
        year = parts[0][0] if parts and parts[0] else ""
        lines.append(f"{r.get('id')}: {first} {year}. {str(r.get('title') or '')[:90]}")
    seen: list[str] = []
    for u in unmatched[:80]:
        if u.text not in seen:
            seen.append(u.text)
    asks = "\n".join(f"{n + 1}. {t}" for n, t in enumerate(seen))
    return (
        "References (key: first author, year, title):\n" + "\n".join(lines)
        + "\n\nCitations as the paper wrote them:\n" + asks
    )  # fmt: skip


def apply_ai_citations(imported: Imported, unmatched: list[Unmatched], answer: list) -> None:
    """The AI's matches made citations (tracked changes by *AI*); the rest checks."""
    keys = {str(r.get("id")) for r in imported.document.references}
    seen: list[str] = []
    for u in unmatched[:80]:
        if u.text not in seen:
            seen.append(u.text)
    matched: dict[str, list[str]] = {}
    for item in answer:
        if not isinstance(item, dict):
            continue
        n = item.get("n")
        got = [k for k in item.get("keys") or [] if isinstance(k, str) and k in keys]
        if isinstance(n, int) and 0 < n <= len(seen) and got:
            matched[seen[n - 1]] = got
    by_id = {b.id: b for b in _text_blocks(imported.document.blocks)}
    left: set[tuple[str, str]] = set()
    for u in unmatched:
        block = by_id.get(u.block_id)
        if block is None:
            continue
        if u.text in matched and _put(block, u.text, matched[u.text]):
            imported.found["citations linked by the AI"] += 1
            continue
        left.add((u.block_id, u.text))
    for block_id, text in sorted(left):
        imported.checks.append(Check(block_id, tx("import.this_looks_like_a_citation"), text))


def _put(block: Block, text: str, keys: list[str]) -> bool:
    for spans in block.span_lists():
        for i, span in enumerate(spans):
            if span.latex or span.change:
                continue
            at = span.text.find(text)
            if at >= 0:
                spans[i : i + 1] = _replaced(span, at, at + len(text), _cite(keys), AI_AUTHOR)
                return True
    return False


def unmatched_checks(imported: Imported, unmatched: list[Unmatched]) -> None:
    """Without the AI: each citation-like text that matched nothing, a check."""
    for u in {(u.block_id, u.text) for u in unmatched}:
        imported.checks.append(Check(u[0], tx("import.this_looks_like_a_citation"), u[1]))


__all__ = ["link_citations", "citation_request", "apply_ai_citations", "unmatched_checks"]
_ = _LOOKS_CITED
