"""An answer's Markdown as plain paragraphs, for putting it into the paper (Ask's
edit at the cursor). Bold, italics, headings' # and code marks go; list items become
paragraphs of their own; mathematics between $ … $ is kept as written."""

from __future__ import annotations

import re

_MATH = re.compile(r"\$\$.+?\$\$|\$[^$\n]+\$", re.DOTALL)
_EMPHASIS = (
    re.compile(r"\*\*(.+?)\*\*"),
    re.compile(r"__(.+?)__"),
    re.compile(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])"),
    re.compile(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])"),
    re.compile(r"`([^`]+)`"),
)


def _plain_line(line: str) -> str:
    keep: list[str] = []

    def hide(match: re.Match) -> str:
        keep.append(match.group(0))
        return f"\x00{len(keep) - 1}\x00"

    line = _MATH.sub(hide, line)
    line = re.sub(r"^\s{0,3}#{1,6}\s+", "", line)
    line = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", line)
    line = re.sub(r"^\s*>\s?", "", line)
    for pattern in _EMPHASIS:
        line = pattern.sub(r"\1", line)
    return re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], line).strip()


def paragraphs(markdown: str) -> list[str]:
    out: list[str] = []
    current: list[str] = []
    for raw in markdown.replace("\r\n", "\n").split("\n"):
        item = re.match(r"^\s*(?:[-*+]|\d+[.)])\s+|^\s{0,3}#{1,6}\s+", raw)
        if not raw.strip() or item:
            if current:
                out.append(" ".join(current))
                current = []
            if not raw.strip():
                continue
        text = _plain_line(raw)
        if text and not re.fullmatch(r"[-*_]{3,}", text):
            current.append(text)
        if item:  # a list item or heading is a paragraph of its own
            out.append(" ".join(current))
            current = []
    if current:
        out.append(" ".join(current))
    return [p for p in out if p]


_INLINE = re.compile(
    r"\*\*(?P<b>.+?)\*\*(?!\*)|__(?P<b2>.+?)__(?!_)|~~(?P<s>.+?)~~"
    r"|(?<![\w*])\*(?!\s)(?P<i>.+?)(?<!\s)\*(?![\w*])"
    r"|(?<![\w_])_(?!\s)(?P<i2>.+?)(?<!\s)_(?![\w_])|`(?P<c>[^`]+)`"
)
_MARK = {"b": "bold", "b2": "bold", "s": "strike", "i": "italic", "i2": "italic"}


def runs(text: str) -> list[dict]:
    """A line's Markdown as runs of text with their formatting, Sciribe's own
    (structures.yaml): **bold**, *italic*, ~~struck~~; code marks go, and mathematics
    ($ … $) is kept as written, for the Word view to make an inline piece of it."""
    keep: list[str] = []

    def hide(match: re.Match) -> str:
        keep.append(match.group(0))
        return f"\x00{len(keep) - 1}\x00"

    def show(part: str) -> str:
        return re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], part)

    def read(part: str, marks: dict) -> list[dict]:
        out: list[dict] = []
        at = 0
        for m in _INLINE.finditer(part):
            if m.start() > at:
                out.append({"text": show(part[at : m.start()]), **marks})
            name = m.lastgroup
            if name == "c":
                out.append({"text": show(m.group(name)), **marks})
            else:
                out += read(m.group(name), {**marks, _MARK[name]: True})
            at = m.end()
        if at < len(part):
            out.append({"text": show(part[at:]), **marks})
        return out

    merged: list[dict] = []
    for run in read(_MATH.sub(hide, text), {}):
        if merged and {**merged[-1], "text": ""} == {**run, "text": ""}:
            merged[-1]["text"] += run["text"]
        elif run["text"]:
            merged.append(run)
    return merged


def _equation(body: str) -> str:
    return f"\\begin{{equation}}\n{body}\n\\end{{equation}}"


def blocks(markdown: str) -> list[dict]:
    """The answer's Markdown as the paper's blocks, for Ask's new text in the Word view
    (steps 10b-5, 10b-6): paragraphs, bulleted and numbered list items with their level
    (two spaces of indent a level), headings with theirs, quotations, and displayed
    maths ($$ … $$) as an equation; each with its text and its runs (`runs`)."""
    out: list[dict] = []
    current: list[str] = []
    quote: list[str] = []
    maths: list[str] | None = None

    def item(kind: str, text: str, **more) -> None:
        text = text.strip()
        if text:
            parts = runs(text)
            plain = "".join(r["text"] for r in parts)
            out.append({"kind": kind, "text": plain, "runs": parts, **more})

    def flush() -> None:
        if current:
            item("paragraph", " ".join(current))
            current.clear()
        if quote:
            item("quote", " ".join(quote))
            quote.clear()

    for raw in markdown.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if maths is not None:  # inside $$ … $$
            if line.endswith("$$"):
                maths.append(line[:-2])
                body = "\n".join(m for m in maths if m.strip()).strip()
                if body:
                    out.append({"kind": "latex", "text": _equation(body)})
                maths = None
            else:
                maths.append(line)
            continue
        if line.startswith("$$") and not (len(line) > 4 and line.endswith("$$")):
            flush()
            maths = [line[2:]]
            continue
        if line.startswith("$$") and line.endswith("$$"):
            flush()
            body = line[2:-2].strip()
            if body:
                out.append({"kind": "latex", "text": _equation(body)})
            continue
        if not line:
            flush()
            continue
        if re.match(r"^\s{0,3}>", raw):
            if current:
                flush()
            text = re.sub(r"^\s{0,3}>\s?", "", raw)
            if not text.strip():  # "> " alone: the quotation's next paragraph
                if quote:
                    item("quote", " ".join(quote))
                    quote.clear()
                continue
            quote.append(text.strip())
            continue
        if quote:
            flush()
        bullet = re.match(r"^(\s*)([-*+]|\d+[.)])\s+", raw)
        heading = re.match(r"^\s{0,3}(#{1,6})\s+", raw)
        if bullet:
            flush()
            kind = "ordered" if bullet.group(2)[0].isdigit() else "bullet"
            level = min(len(bullet.group(1).expandtabs(4)) // 2, 3)
            item(kind, raw[bullet.end() :], level=level)
        elif heading:
            flush()
            item("heading", raw[heading.end() :], level=min(len(heading.group(1)), 3))
        elif not re.fullmatch(r"[-*_]{3,}", line):
            current.append(line)
    if maths:
        current.append("$$" + " ".join(maths))  # never closed: kept as text
    flush()
    return out


def plain_text(markdown: str) -> str:
    """The answer as plain text, for Copy on an answer card: no Markdown marks;
    maths as written without its $ signs; list items with a bullet or their number,
    indented by level; a blank line between paragraphs, none between list items."""
    lines: list[str] = []
    numbers: dict[int, int] = {}
    last = ""
    for block in blocks(markdown):
        kind = block["kind"]
        if kind == "latex":  # displayed maths: its body
            text = re.sub(r"^\\begin\{equation\}\n|\n\\end\{equation\}$", "", block["text"])
        else:
            text = _MATH.sub(lambda m: m.group(0).strip("$").strip(), block["text"])
        if kind in ("bullet", "ordered"):
            level = block.get("level", 0)
            numbers = {k: v for k, v in numbers.items() if k <= level}
            # A numbered item counts on from the list's last item at its level.
            numbers[level] = numbers.get(level, 0) + 1 if kind == "ordered" else 0
            mark = f"{numbers[level]}." if kind == "ordered" else "•"
            if lines and last not in ("bullet", "ordered"):
                lines.append("")
            lines.append(f"{'  ' * level}{mark} {text}")
        else:
            numbers = {}
            if lines:
                lines.append("")
            lines.append(text)
        last = kind
    return "\n".join(lines)
