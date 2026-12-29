"""What an AI request sends besides the selection (PLAN.md §8.5): the paper's title and
abstract, its outline and the section around the selection, trimmed to a budget of at
most about 4,000 tokens. Trimmed in this order: the section text farthest from the
selection, then the paper's sections (the opening fields' actions, which are written
from the whole paper: each section keeps its beginning, in a fair share), then the
abstract, then the outline, then the parts a request names (Ask). The selection itself
is never cut."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

from sciribe.core.text import tx

CHARS_PER_TOKEN = 4  # a rough count, good enough for a budget
MAX_CONTEXT_TOKENS = 4000
SYSTEM_TOKENS = 400  # the instructions and the prompt's own words
MIN_REPLY_TOKENS = 1024


class SelectionTooLong(ValueError):
    """The selection alone doesn't fit the model's context window."""


def tokens(text: str) -> int:
    return (len(text) + CHARS_PER_TOKEN - 1) // CHARS_PER_TOKEN


@dataclass
class PaperContext:
    part: str = "body"  # "body" or "abstract": where the selection is
    title: str = ""
    abstract: str = ""
    outline: list[tuple[int, str]] = field(default_factory=list)  # (level, heading)
    heading: str = ""  # the section the selection is in
    before: str = ""  # the section's text before the selection
    after: str = ""  # … and after it
    # Parts the request names (Ask: "the methods section"), as (name, text).
    referenced: list[tuple[str, str]] = field(default_factory=list)
    # The whole paper's sections, as (heading, text): the opening fields' actions.
    body: list[tuple[str, str]] = field(default_factory=list)
    # The figures, tables, equations… in the selection, described (core/ai/blocks.py).
    blocks: str = ""
    # The paper's language code (Phase 8c): the AI is told to write in it; not rendered.
    language: str = ""

    @classmethod
    def from_editor(cls, data: dict | None, language: str = "") -> PaperContext:
        """From what the Word view gathered when the action started."""
        data = data or {}
        return cls(
            part=str(data.get("part") or "body"),
            title=str(data.get("title") or ""),
            abstract=str(data.get("abstract") or ""),
            outline=[
                (int(h.get("level", 1)), str(h.get("text", ""))) for h in data.get("outline", [])
            ],
            heading=str(data.get("heading") or ""),
            before=str(data.get("before") or ""),
            after=str(data.get("after") or ""),
            language=language,
        )

    def size(self) -> int:
        return tokens(self.render())

    def render(self) -> str:
        """The context as the prompt shows it (empty parts left out)."""
        parts = []
        if self.title.strip():
            parts.append(f"Title: {self.title.strip()}")
        if self.abstract.strip() and self.part != "abstract":
            parts.append(f"Abstract: {self.abstract.strip()}")
        if self.outline:
            lines = "\n".join(f"{'  ' * (lvl - 1)}- {text}" for lvl, text in self.outline if text)
            if lines:
                parts.append(f"Outline:\n{lines}")
        where = f'Section "{self.heading.strip()}"' if self.heading.strip() else "The text"
        if self.before.strip():
            parts.append(f"{where}, before the passage:\n{self.before.strip()}")
        if self.after.strip():
            parts.append(f"{where}, after the passage:\n{self.after.strip()}")
        for heading, text in self.body:
            if text.strip():
                name = f'Section "{heading.strip()}"' if heading.strip() else "Opening text"
                parts.append(f"{name}:\n{text.strip()}")
        for name, text in self.referenced:
            if text.strip():
                parts.append(f'"{name}", which the request refers to:\n{text.strip()}')
        if self.blocks.strip():
            parts.append(
                "The selection holds these blocks, shown in the paper as figures, tables, "
                "equations… (described here; only the selection's text can be changed). "
                "Answer about these; other blocks, marked [like this] in the text around "
                "the passage, are not selected:\n" + self.blocks.strip()
            )
        return "\n\n".join(parts)


def budget(selection: str, window: int | None) -> int:
    """Tokens left for the context: at most MAX_CONTEXT_TOKENS, less when the model's
    window (None: a cloud model, large enough) must also hold the selection, the
    instructions and the reply. Raises SelectionTooLong if the selection can't fit."""
    if window is None:
        return MAX_CONTEXT_TOKENS
    need = tokens(selection)
    reply = max(MIN_REPLY_TOKENS, 2 * need)  # an expanded passage can be twice as long
    left = window - SYSTEM_TOKENS - need - reply
    if left < 0:
        raise SelectionTooLong(tx("ai.the_selection_is_too_long"))
    return min(MAX_CONTEXT_TOKENS, left)


def _cut_start(text: str, chars: int) -> str:
    """Keep the last `chars` characters, from a word boundary."""
    if len(text) <= chars:
        return text
    kept = text[len(text) - chars :]
    space = kept.find(" ")
    return "… " + (kept[space + 1 :] if 0 <= space < 40 else kept)


def _cut_end(text: str, chars: int) -> str:
    """Keep the first `chars` characters, to a word boundary."""
    if len(text) <= chars:
        return text
    kept = text[:chars]
    space = kept.rfind(" ")
    return (kept[:space] if space > chars - 40 else kept) + " …"


def _share(ctx: PaperContext, limit: int) -> list[tuple[str, str]]:
    """The sections cut to fit: the room is shared equally; a section that needs less
    than its share leaves the rest to the others. A section with too little room for a
    useful part is left out, from the end."""
    rest = replace(ctx, body=[]).size()
    headers = sum(len(h) + 14 for h, _ in ctx.body)
    room = max(0, (limit - rest) * CHARS_PER_TOKEN - headers - 40)
    sizes = [len(t) for _, t in ctx.body]
    shares = [0] * len(sizes)
    left, open_ = room, sorted(range(len(sizes)), key=lambda i: sizes[i])
    while open_:
        share = left // len(open_)
        i = open_[0]
        if sizes[i] <= share:  # fits whole: the rest is shared by the others
            shares[i] = sizes[i]
            left -= sizes[i]
            open_.pop(0)
        else:
            for j in open_:
                shares[j] = share
            break
    body = [
        (h, t if shares[i] >= len(t) else _cut_end(t, shares[i]))
        for i, (h, t) in enumerate(ctx.body)
        if shares[i] >= min(len(t), 80)
    ]
    trimmed = replace(ctx, body=body)
    while trimmed.size() > limit and trimmed.body:  # the rough count's slack
        h, t = trimmed.body[-1]
        if len(t) > 280:
            trimmed.body[-1] = (h, _cut_end(t, len(t) - 200))
        else:
            trimmed.body.pop()
    return trimmed.body


def trim(context: PaperContext, limit: int) -> PaperContext:
    """The context within `limit` tokens."""
    if context.size() <= limit:
        return context
    ctx = replace(context, outline=list(context.outline))
    # 1. The section, farthest from the selection first: the room left is shared by the
    #    text before and after it; a side that needs less leaves the rest to the other.
    if ctx.before or ctx.after:
        rest = replace(ctx, before="", after="").size()
        room = max(0, (limit - rest) * CHARS_PER_TOKEN - 120)  # the two headers
        half = room // 2
        before_room = min(len(ctx.before), max(half, room - len(ctx.after)))
        after_room = min(len(ctx.after), room - before_room)
        # A side is kept whole if it fits, cut if a useful part fits, else left out.
        whole_b, whole_a = before_room >= len(ctx.before), after_room >= len(ctx.after)
        ctx.before = (
            ctx.before
            if whole_b
            else _cut_start(ctx.before, before_room)
            if before_room > 40
            else ""
        )
        ctx.after = (
            ctx.after if whole_a else _cut_end(ctx.after, after_room) if after_room > 40 else ""
        )
        while ctx.size() > limit and (ctx.before or ctx.after):  # the rough count's slack
            ctx.before = _cut_start(ctx.before, max(0, len(ctx.before) - 200))
            ctx.after = _cut_end(ctx.after, max(0, len(ctx.after) - 200))
            ctx.before = "" if len(ctx.before) <= 45 else ctx.before
            ctx.after = "" if len(ctx.after) <= 45 else ctx.after
    # 2. The paper's sections: each gets a fair share and keeps its beginning.
    if ctx.size() > limit and ctx.body:
        ctx.body = _share(ctx, limit)
    # 3. The abstract.
    if ctx.size() > limit and ctx.abstract:
        over = (ctx.size() - limit) * CHARS_PER_TOKEN
        keep = len(ctx.abstract) - over
        ctx.abstract = _cut_end(ctx.abstract, keep) if keep > 200 else ""
    # 4. The outline, from its end.
    while ctx.size() > limit and ctx.outline:
        ctx.outline.pop()
    # 5. The parts the request names, each cut from its end, the last first.
    ctx.referenced = list(ctx.referenced)
    while ctx.size() > limit and ctx.referenced:
        name, text = ctx.referenced[-1]
        over = (ctx.size() - limit) * CHARS_PER_TOKEN
        keep = len(text) - over - 20
        if keep > 200:
            ctx.referenced[-1] = (name, _cut_end(text, keep))
        else:
            ctx.referenced.pop()
    # The title is short; if even it doesn't fit, nothing is sent.
    if ctx.size() > limit:
        ctx = PaperContext(part=ctx.part, language=ctx.language)
    return ctx
