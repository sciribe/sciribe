"""What went wrong in a compile, said simply (PLAN.md §7.2, Phase 9 steps 9a, 9c, 9f).

TeX's own messages are never shown to the user, only logged and kept for the Details
panel. A failed compile is sorted into a few kinds, each with one sentence and one way
out; a block whose LaTeX breaks the compile is left out so the rest of the PDF stays
live.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sciribe.core.latex.parser import BEGIN, END, _open_environments
from sciribe.core.text import tx

# The kinds of problem (9a). "block": blocks left out, the PDF shown without them.
KINDS = ("block", "preamble", "template", "change", "missing", "network", "timeout", "unknown")

# What stands in for a block left out: one line, so the source keeps its line numbers
# (the SyncTeX page breaks and the other blocks' lines stay right). Plain LaTeX any
# class has.
PLACEHOLDER = (
    r"\par\noindent\fbox{\parbox{\dimexpr\linewidth-2\fboxsep-2\fboxrule\relax}"
    r"{\small\itshape This block has a problem.}}\par"
)

# Tectonic fetching its packages without a connection (its first run downloads them).
_NETWORK = re.compile(
    r"(failed to (?:download|fetch|connect)|error sending request|"
    r"(?:could not|couldn't|failed to) resolve|dns error|network is unreachable|"
    r"timed out.*(?:http|request)|tcp connect error)",
    re.I,
)


@dataclass
class Chunk:
    """A block's lines in the compiled source, counted from 1."""

    first: int
    last: int
    text: str


@dataclass
class LeftOut:
    """A block left out of the preview, and what TeX said about it (for the log)."""

    first: int
    last: int
    text: str
    message: str


@dataclass
class Problem:
    kind: str
    detail: str = ""  # TeX's message or the program's, for the log and Details
    left_out: list[LeftOut] = field(default_factory=list)


def body_chunks(source: str) -> list[Chunk]:
    """The body's blocks with their lines: separated by blank lines, an environment
    holding blank lines kept whole (as the parser reads them)."""
    start = source.find(BEGIN)
    end = source.rfind(END)
    if start < 0 or end < start:
        return []
    lines = source.split("\n")
    begin_line = source[:start].count("\n") + 1
    end_line = source[:end].count("\n") + 1
    chunks: list[Chunk] = []
    pending: list[tuple[int, str]] = []

    def close() -> None:
        if pending and any(t.strip() for _, t in pending):
            text = "\n".join(t for _, t in pending)
            chunks.append(Chunk(pending[0][0], pending[-1][0], text))
        pending.clear()

    for number in range(begin_line + 1, end_line):
        text = lines[number - 1]
        if not text.strip():
            joined = "\n".join(t for _, t in pending)
            if pending and _open_environments(joined) > 0:
                pending.append((number, text))
                continue
            close()
            continue
        pending.append((number, text))
    close()
    # Trailing blank lines kept in an environment that never closed belong to nobody.
    for chunk in chunks:
        while chunk.last > chunk.first and not lines[chunk.last - 1].strip():
            chunk.last -= 1
    return chunks


def chunk_at(source: str, line: int) -> Chunk | None:
    return next((c for c in body_chunks(source) if c.first <= line <= c.last), None)


def in_preamble(source: str, line: int) -> bool:
    start = source.find(BEGIN)
    return start >= 0 and line <= source[:start].count("\n") + 1


def without(source: str, chunks: list[Chunk]) -> str:
    """The source with these blocks left out: the placeholder on each block's first line
    and its other lines emptied as comments, so every line keeps its number."""
    lines = source.split("\n")
    for chunk in chunks:
        lines[chunk.first - 1] = PLACEHOLDER
        for number in range(chunk.first + 1, chunk.last + 1):
            lines[number - 1] = "%"
    return "\n".join(lines)


def empty_body(source: str) -> str:
    """The source with nothing in its body but a blank box: does the preamble compile?"""
    start = source.find(BEGIN)
    end = source.rfind(END)
    if start < 0 or end < start:
        return source
    return source[: start + len(BEGIN)] + "\n\\mbox{}\n" + source[end:]


def guessed_line(log: str) -> int | None:
    """The line TeX was last on before its first error, when the error names none (a
    runaway argument): the last "input line N" it mentions before it."""
    head = log.split("\n! ", 1)[0]
    found = re.findall(r"input line (\d+)", head)
    return int(found[-1]) if found else None


def is_network(output: str) -> bool:
    return bool(_NETWORK.search(output))


def cited(source: str) -> list[str]:
    keys: list[str] = []
    for m in re.finditer(r"\\(?:[a-zA-Z]*cite[a-zA-Z]*)\*?(?:\[[^\]]*\]){0,2}\{([^}]*)\}", source):
        for key in m.group(1).split(","):
            key = key.strip()
            if key and key not in keys:
                keys.append(key)
    return keys


def warnings(source: str, bib: str) -> dict[str, list[str]]:
    """Quiet hints (9f): citations whose reference isn't in the paper, and
    cross-references whose target is gone. Read from the source, so a quick pass's
    not-yet-settled numbers aren't taken for problems."""
    body = source[source.find(BEGIN) :] if BEGIN in source else source
    body = re.sub(r"(?<!\\)%.*", "", body)
    have = set(re.findall(r"@\w+\s*\{\s*([^,\s]+)\s*,", bib))
    missing = [k for k in cited(body) if k not in have]
    labels = set(re.findall(r"\\label\{([^}]+)\}", source))
    refs: list[str] = []
    for m in re.finditer(r"\\(?:ref|eqref|autoref|cref|Cref|pageref)\{([^}]+)\}", body):
        for key in m.group(1).split(","):
            key = key.strip()
            if key and key not in labels and key not in refs:
                refs.append(key)
    out: dict[str, list[str]] = {}
    if missing:
        out["citations"] = missing
    if refs:
        out["references"] = refs
    return out


def warning_text(found: dict[str, list[str]]) -> str:
    parts = []
    if n := len(found.get("citations", [])):
        parts.append(tx("latex.citation_not_found", n_value=n, n=n))
    if n := len(found.get("references", [])):
        parts.append(tx("latex.cross_reference_without_a_target", n_value=n, n=n))
    return " · ".join(parts)
