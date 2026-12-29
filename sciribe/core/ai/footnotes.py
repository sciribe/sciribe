"""Footnotes in an AI action's text (PLAN.md §2.9, Phase 5 step 7a-2). The Word view
sends each footnote in the selection as a marker, ⟦fn2⟧ for footnote 2, its text
described beside the passage. The model keeps each marker where it belongs and never
rewrites a footnote; a marker it drops is put back at the end of the sentence it was
in, one it invents or repeats is taken out."""

from __future__ import annotations

import re

from sciribe.core.text import tx

MARKER = re.compile(r"⟦fn(\d+)⟧")
NOTE = (
    "The passage contains footnote markers such as ⟦fn2⟧ (footnote 2; its text is "
    "given with the passage). Keep each marker exactly as it is, once, after the words "
    "it belongs to; do not write footnotes' text into the passage or add markers."
)
# A sentence's end: . ! ? (with closing quotes or brackets), then a space or the end.
_END = re.compile(r"[.!?][\"'”’)\]]*(?=⟦fn\d+⟧|\s|$)")


def has_markers(text: str) -> bool:
    return MARKER.search(text) is not None


def _sentence(text: str, at: int) -> int:
    """Which sentence (from 0) a marker at position `at` belongs to: the sentences ended
    before it, one ending right before it (its own: "time.⟦fn1⟧") not counted."""
    before = MARKER.sub("", text[:at])
    ends = [m.end() for m in _END.finditer(before)]
    return len(ends) - (1 if ends and ends[-1] == len(before) else 0)


def keep_markers(text: str, revised: str) -> tuple[str, list[int]]:
    """The model's text with the passage's footnote markers each once: unknown and
    repeated ones taken out, dropped ones put back at the end of the sentence they
    were in (the same sentence counted in the new wording). Also the numbers of the
    footnotes put back."""
    wanted = [(m.group(1), m.start()) for m in MARKER.finditer(text)]
    names = {n for n, _ in wanted}
    seen: set[str] = set()

    def keep(m: re.Match) -> str:
        n = m.group(1)
        if n in names and n not in seen:
            seen.add(n)
            return m.group(0)
        return ""

    out = MARKER.sub(keep, revised)
    back: list[int] = []
    for n, at in wanted:
        if n in seen:
            continue
        k = _sentence(text, at)
        ends = list(_END.finditer(out))
        if not ends:
            place = len(out.rstrip())
        else:
            place = ends[min(k, len(ends) - 1)].end()
            while (follows := MARKER.match(out, place)) is not None:  # after those there
                place = follows.end()
        out = out[:place] + f"⟦fn{n}⟧" + out[place:]
        back.append(int(n))
    return out, back


def put_back_note(numbers: list[int]) -> str:
    """What the result's notice says about footnotes put back; empty when none."""
    if not numbers:
        return ""
    if len(numbers) == 1:
        return tx("ai.the_ai_left_out_footnote", numbers=numbers[0])
    listed = ", ".join(str(n) for n in numbers[:-1]) + f" and {numbers[-1]}"
    return tx("ai.the_ai_left_out_footnotes", listed=listed)
