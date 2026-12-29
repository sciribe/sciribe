"""Word-level difference between an original text and an AI rewrite.

The result drives the tracked change in the Word view: unchanged words stay as
they are (keeping their formatting); only the removed words get a deletion mark
and only the added words an insertion.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Literal

Op = Literal["equal", "delete", "insert"]
Segment = tuple[Op, str]

# A LaTeX command with its [options] and {arguments}, or inline maths, is one token:
# a change inside \\cite{…} replaces the whole piece (step 10b-3).
_PIECE = (
    r"\\[A-Za-z]+\*?(?:\[[^\]]*\]|\{(?:[^{}]|\{[^{}]*\})*\})*"
    r"|\$[^$\s](?:[^$]*[^$\s])?\$|\\\(.+?\\\)"
)
# A footnote's marker in an AI action's text (⟦fn2⟧, step 7a-2) is one token too.
_TOKEN = re.compile(rf"⟦fn\d+⟧|{_PIECE}|\s+|\w+|[^\w\s]", re.UNICODE)


_PIECE_ONLY = re.compile(_PIECE)
PIECES = _PIECE_ONLY  # for finding the pieces in a text


def has_latex_pieces(text: str) -> bool:
    """Whether Word-view text holds an inline LaTeX piece (a command or $…$)."""
    return _PIECE_ONLY.search(text) is not None


def split_pieces(text: str) -> list[tuple[str, bool]]:
    """Word-view text cut into plain parts and inline LaTeX pieces: (text, is_piece)."""
    out: list[tuple[str, bool]] = []
    at = 0
    for m in _PIECE_ONLY.finditer(text):
        if m.start() > at:
            out.append((text[at : m.start()], False))
        out.append((m.group(0), True))
        at = m.end()
    if at < len(text):
        out.append((text[at:], False))
    return out


def tokenize(text: str) -> list[str]:
    return _TOKEN.findall(text)


def word_diff(original: str, revised: str) -> list[Segment]:
    """Segments that turn `original` into `revised`.

    Joining the "equal" and "delete" texts gives back `original`; joining the
    "equal" and "insert" texts gives `revised`, but for its paragraph breaks, which
    keep the original's whitespace there (`_key`).
    """
    a, b = tokenize(original), tokenize(revised)
    matcher = SequenceMatcher(a=[_key(t) for t in a], b=[_key(t) for t in b], autojunk=False)
    segments: list[Segment] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            _append(segments, "equal", "".join(a[i1:i2]))
        else:
            _append(segments, "delete", "".join(a[i1:i2]))
            _append(segments, "insert", "".join(b[j1:j2]))
    return _absorb_whitespace(segments)


_CITE = re.compile(r"\\[A-Za-z]*cite[A-Za-z]*\*?")


def _key(token: str) -> str:
    """A token as compared: any whitespace with a line break is the same break, so a
    model writing paragraphs apart with a blank line (the Word view's selection has one
    line break between them) or a space next to the break changes nothing there; the
    original's own break is kept. A citation is compared without its spaces
    (``\\cite{a, b}`` is ``\\cite{a,b}``): a model respacing one hasn't changed it,
    and the original stays (step 8c-3)."""
    if "\n" in token and token.isspace():
        return "\n"
    if _CITE.match(token):
        return re.sub(r"\s+", "", token)
    return token


def _append(segments: list[Segment], op: Op, text: str) -> None:
    if not text:
        return
    if segments and segments[-1][0] == op:
        segments[-1] = (op, segments[-1][1] + text)
    else:
        segments.append((op, text))


def _absorb_whitespace(segments: list[Segment]) -> list[Segment]:
    """Treat a lone space between two changes as part of the change.

    "the [-big-] [+large+] dog" reads better than marking around a kept space.
    """
    out: list[Segment] = []
    for i, (op, text) in enumerate(segments):
        between_changes = 0 < i < len(segments) - 1 and segments[i - 1][0] != "equal"
        if op == "equal" and text.isspace() and between_changes and segments[i + 1][0] != "equal":
            _append(out, "delete", text)
            _append(out, "insert", text)
        else:
            _append(out, op, text)
    return _merge_neighbours(out)


def _merge_neighbours(segments: list[Segment]) -> list[Segment]:
    """Put each run of changes in the order: all deletions, then all insertions."""
    out: list[Segment] = []
    run: dict[str, str] = {"delete": "", "insert": ""}
    for op, text in segments + [("equal", "")]:
        if op == "equal":
            _append(out, "delete", run["delete"])
            _append(out, "insert", run["insert"])
            run = {"delete": "", "insert": ""}
            _append(out, "equal", text)
        else:
            run[op] += text
    return out
