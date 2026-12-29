"""Literature review's writing (PLAN.md §12 step 9d): a short note per ticked paper (its
question, method, findings and limits, from its abstract, and from the parts of its full
text where they could be read, 9d-2), then the section's
text from the notes, one paragraph per theme, citing the papers by number, with one
closing paragraph on the gap the paper fills. Only the ticked papers can be cited."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from sciribe.core.citations.citing import (
    _CITE as _CITE_RE,
)
from sciribe.core.citations.citing import (
    ABSTRACT,
    Unusable,
    _json,
    _venue,
    _year,
    check_mark,
    check_request,
    cite_markers,
    cited_keys,
    parse_checks,
    sentences,
    who,
    with_citations,
    without_citations,
)
from sciribe.core.citations.literature import FOUND, plain
from sciribe.core.review.search import Card, Review
from sciribe.core.text import tx

NOTE_BATCH = 5  # papers per notes request
NOTE_FIELDS = ("question", "method", "findings", "limits")
SECTION_CHARS = 3000  # the section's text the model reads when extending
FROM_ABSTRACT = "abstract"
FROM_FULL_TEXT = "full text"
GAP = "gap"  # the closing paragraph's place in the plan
SECTION_WORDS = 1200  # the section's word budget when the template gives none (9e-1)
GAP_WORDS = 70  # the closing paragraph's part of it
MIN_PARAGRAPH_WORDS = 60  # a theme's paragraph gets at least this many
EXTEND_MIN_WORDS = 100  # extending adds at least one paragraph this long

Ask = Callable[[str, str], Awaitable[str]]  # (prompt name, user message) → answer


@dataclass
class Note:
    """What the model noted about a paper, in the paper's language."""

    question: str = ""
    method: str = ""
    findings: str = ""
    limits: str = ""
    source: str = FROM_ABSTRACT  # "abstract" (9d-1) or "full text" (9d-2)

    def lines(self) -> list[tuple[str, str]]:
        return [
            (label, text)
            for label, text in (
                ("Question", self.question),
                ("Method", self.method),
                ("Findings", self.findings),
                ("Limits", self.limits),
            )
            if text
        ]

    def text(self) -> str:
        return " ".join(f"{label}: {text}" for label, text in self.lines())


@dataclass
class Written:
    """The section's new text: paragraphs with `\\cite{key}` pieces, the papers cited
    (cards), the ticked ones the text didn't use, and the themes the model failed on."""

    paragraphs: list[str] = field(default_factory=list)
    cited: list[Card] = field(default_factory=list)
    unused: list[Card] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


# The notes ---------------------------------------------------------------------------


def notes_request(context: str, language: str, cards: list[Card]) -> str:
    """The paper, the language to write in, and the papers numbered with their abstracts
    and, where it was read, the parts of their full text (9d-2)."""
    lines = [context, "", f"Write the notes in this language: {language}.", "", "Papers:"]
    for n, card in enumerate(cards, 1):
        item = card.item
        year = _year(item)
        head = f"[{n}] {who(plain(item))}: {item.get('title', '')}"
        head += f" ({year})" if year else ""
        head += f", {_venue(item)}" if _venue(item) else ""
        lines.append(head)
        abstract = str((item.get(FOUND) or {}).get("abstract") or item.get("abstract") or "")
        lines.append("Abstract: " + (abstract[: ABSTRACT * 2] or "(none)"))
        if card.full:
            lines.append("From its full text:\n" + card.full)
        lines.append("")
    return "\n".join(lines).strip()


def _clean(value: object, limit: int = 400) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def parse_notes(answer: str, count: int) -> dict[int, Note]:
    """Paper number (1-based) → its note; numbers that aren't one of the papers are
    discarded. Unusable when no note can be read."""
    data = _json(answer, "papers")
    raw = data.get("papers")
    if not isinstance(raw, list):
        raise Unusable("no papers list")
    out: dict[int, Note] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            n = int(re.sub(r"\D", "", str(entry.get("paper"))) or "x")
        except ValueError:
            continue
        note = Note(**{f: _clean(entry.get(f)) for f in NOTE_FIELDS})
        if 1 <= n <= count and n not in out and note.lines():
            out[n] = note
    if not out:
        raise Unusable("no note")
    return out


async def take_notes(
    cards: list[Card],
    context: str,
    language: str,
    ask: Ask,
    *,
    progress: Callable[[int, int], None] | None = None,
) -> int:
    """A note for each card, NOTE_BATCH at a time (`progress(done, total)`); asked again
    once when an answer can't be read. Returns how many stayed without a note."""
    # A paper with its full text read goes alone (local models' context); the others
    # NOTE_BATCH at a time.
    batches = [[c] for c in cards if c.full]
    rest = [c for c in cards if not c.full]
    batches += [rest[i : i + NOTE_BATCH] for i in range(0, len(rest), NOTE_BATCH)]
    total, missing, done = len(cards), 0, 0
    for batch in batches:
        if progress:
            progress(done, total)
        asked = notes_request(context, language, batch)
        notes = None
        for attempt in range(2):
            answer = await ask(
                "review_notes", asked if not attempt else asked + "\n\nAnswer only with the JSON."
            )
            try:
                notes = parse_notes(answer, len(batch))
                break
            except Unusable:
                continue
        for n, card in enumerate(batch, 1):
            if notes and n in notes:
                card.note = notes[n]
                card.note.source = FROM_FULL_TEXT if card.full else FROM_ABSTRACT
            else:
                missing += 1
        done += len(batch)
    return missing


# The text ----------------------------------------------------------------------------


def plan(review: Review, mode: str = "write", room: int = 0) -> list[tuple[str, list[Card]]]:
    """What each request writes: each theme with its ticked papers (in the themes'
    order; themes with none left out), the section's citations going with the first;
    the closing paragraph last, with every paper ticked. Extending (9e-1): only the
    new picks (papers the section cites already are left out) and no closing paragraph
    (the section has its own); when `room` (words) is too little for a paragraph per
    theme, one paragraph on all of them."""
    if mode == "extend":
        new = [c for c in review.ticked() if not c.cited_here and not c.in_text]
        if not new:
            return []
        themes = [t for t in review.themes if any(c.theme == t for c in new)]
        if room // EXTEND_MIN_WORDS < len(themes):
            return [("", new)]
        return [(t, [c for c in new if c.theme == t]) for t in themes]
    ticked = [c for c in review.ticked() if not c.cited_here]
    cited = [c for c in review.cited if c.ticked]
    out: list[tuple[str, list[Card]]] = []
    for theme in review.themes:
        mine = [c for c in ticked if c.theme == theme]
        if mine:
            out.append((theme, mine))
    if cited:
        if out:
            out[0] = (out[0][0], [*cited, *out[0][1]])
        else:
            out.append(("", cited))
    if out:
        out.append((GAP, [*cited, *ticked]))
    return out


def text_request(
    *,
    context: str,
    language: str,
    heading: str,
    mode: str,
    section: str,
    selection: str,
    theme: str,
    cards: list[Card],
    written: list[str],
    words: int = 0,
) -> str:
    """One request: the paper, what to write (a theme's paragraph, or the closing one),
    the papers as numbered sources with their notes, and what is written so far."""
    parts = [context, f"Write in this language: {language}."]
    parts.append(f"The literature review section is called “{heading}”." if heading else "")
    if mode == "extend" and section.strip():
        parts.append(
            "The section already has this text; add to it, covering what it does not, "
            "and don't repeat any of it:\n<<<\n" + section.strip()[:SECTION_CHARS] + "\n>>>"
        )
    if mode == "build" and selection.strip():
        parts.append(
            "The author's text to build on; keep its points and add the papers:\n<<<\n"
            + selection.strip()
            + "\n>>>"
        )
    if written:
        parts.append("Written so far for this section:\n<<<\n" + "\n\n".join(written) + "\n>>>")
    words = words or (GAP_WORDS if theme == GAP else 150)
    if theme == GAP:
        parts.append(
            f"Now write the closing paragraph, in at most {words} words: what this earlier "
            "work leaves open and how this paper addresses it. Cite no sources in it: the "
            "paragraphs before have cited them."
        )
    else:
        parts.append(
            f"Now write one paragraph of at most {words} words on this theme: {theme}."
            if theme
            else f"Now write one paragraph of at most {words} words on these papers."
        )
    if theme == GAP:  # cites nothing (decided 2026-12-28): no sources to stretch
        return "\n\n".join(p for p in parts if p)
    lines = ["Sources:"]
    for n, card in enumerate(cards, 1):
        item = card.item
        year = _year(item)
        lines.append(f"[S{n}] {who(plain(item))}" + (f" ({year})" if year else ""))
        lines.append(f"Title: {item.get('title', '')}")
        note = getattr(card, "note", None)
        if note:
            lines.append("Note: " + note.text())
        else:
            abstract = str((item.get(FOUND) or {}).get("abstract") or "")
            lines.append("Abstract: " + (abstract[:ABSTRACT] or "(none)"))
        lines.append("")
    parts.append("\n".join(lines).strip())
    return "\n\n".join(p for p in parts if p)


def paragraphs_of(answer: str) -> list[str]:
    """The answer's paragraphs: fences, headings and list marks taken off."""
    text = answer.strip()
    fenced = re.search(r"```(?:\w+)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    out = []
    for para in re.split(r"\n\s*\n", text):
        para = re.sub(r"\s*\n\s*", " ", para).strip()
        para = re.sub(r"^(#+\s+|[-*]\s+)", "", para)
        if para and not re.fullmatch(r"[#*_\s]+", para):
            out.append(para)
    return out


def _same(sentence: str) -> str:
    """A sentence as compared for repeats: no markers or citations, case or spacing."""
    text = re.sub(r"\[S\d+(?:\s*,\s*S\d+)*\]", "", without_citations(sentence))
    return re.sub(r"[\s.]+", " ", text).strip().lower()


def without_repeats(paragraph: str, section: str) -> str:
    """The paragraph without the sentences the section has already (decided
    2026-12-28: extending, a model may start by copying the section's text)."""
    there = {_same(s) for s in sentences(section)}
    kept = [s for s in sentences(paragraph) if _same(s) not in there]
    return " ".join(kept).strip()


def extend_room(words: int, existing: int) -> int:
    """Extending: what is left of the section's budget, at least one short paragraph."""
    return max(EXTEND_MIN_WORDS, words - existing)


def paragraph_words(words: int, paragraphs: int) -> int:
    """Each theme paragraph's most words: the section's budget (from the template) less
    the closing paragraph's, shared out, rounded to tens (9e-1)."""
    if paragraphs <= 0:
        return 0
    return max(MIN_PARAGRAPH_WORDS, int(round((words - GAP_WORDS) / paragraphs, -1)))


async def write_text(
    review: Review,
    *,
    context: str,
    language: str,
    heading: str,
    mode: str,
    section: str,
    selection: str,
    ask: Ask,
    key_of: Callable[[Card], str],
    progress: Callable[[int, int, str], None] | None = None,
    words: int = SECTION_WORDS,
    existing: int = 0,
) -> Written:
    """The paragraphs, one request per theme and one for the closing paragraph
    (`progress(done, total, theme)`); each paragraph's [S…] markers become citations of
    that request's papers only (`key_of` gives a card's reference key, adding it to the
    references); markers of other numbers go."""
    if mode == "extend":
        room = extend_room(words, existing)
        steps = plan(review, mode, room)
        per = max(MIN_PARAGRAPH_WORDS, int(round(room / max(1, len(steps)), -1)))
    else:
        steps = plan(review)
        per = paragraph_words(words, len(steps) - 1)
    out = Written()
    written: list[str] = []  # without citations, for the next requests
    used: list[Card] = []
    for done, (theme, cards) in enumerate(steps):
        if progress:
            progress(done, len(steps), theme)
        if theme == GAP:
            cards = []  # the closing paragraph cites nothing: any marker in it goes
        asked = text_request(
            context=context,
            language=language,
            heading=heading,
            mode=mode,
            section=section,
            selection=selection,
            theme=theme,
            cards=cards,
            written=written,
            words=GAP_WORDS if theme == GAP else per,
        )
        answer = await ask("review_write", asked)
        paragraphs = paragraphs_of(answer)
        if mode == "extend" and section.strip():  # the section's own sentences, echoed
            paragraphs = [p for p in (without_repeats(p, section) for p in paragraphs) if p]
        if not paragraphs:
            out.failed.append(theme)
            continue
        for para in paragraphs:
            numbers = [n for _, _, ns in cite_markers(para, len(cards)) for n in ns]
            keys = {}
            for n in dict.fromkeys(numbers):
                key = key_of(cards[n - 1])
                if key:
                    keys[n] = key
                    if all(c is not cards[n - 1] for c in used):
                        used.append(cards[n - 1])
            out.paragraphs.append(with_citations(para, len(cards), keys, False)[0])
            written.append(with_citations(para, len(cards), {}, False)[0])
    out.cited = used
    # The section's own citations are there already: only new picks can go unused.
    out.unused = [
        c
        for c in review.ticked()
        if not c.cited_here and not c.in_text and all(c is not u for u in used)
    ]
    return out


# The check ------------------------------------------------------------------------------

FLAGGED = ("doesnt", "contradicts")


def check_pairs(paragraph: str, cards: dict[str, Card]) -> list[tuple[str, str, Card]]:
    """Each cited sentence of the paragraph with each paper it cites: (the sentence as
    written, the key, the paper); keys not among the review's papers are skipped."""
    out = []
    for sentence in sentences(paragraph):
        for key in cited_keys(sentence):
            if key in cards:
                out.append((sentence, key, cards[key]))
    return out


def note_text(card: Card) -> str | None:
    """The card's reading note as the check reads it; None when there is none."""
    return card.note.text() if card.note is not None else None


async def check_citations(
    paragraphs: list[str],
    cards: dict[str, Card],
    context: str,
    ask: Ask,
    *,
    progress: Callable[[int, int], None] | None = None,
    passed: list[str] | None = None,
) -> tuple[list[dict], int]:
    """Each paragraph's citations checked against their papers' notes, one request per
    paragraph (`progress(done, total)`). The comment lines of those that don't support
    their sentence or contradict it (Remove / Dismiss, as step 8c-3's), and how many
    couldn't be checked. `passed` gets each supported citation's mark (check_mark), to
    be remembered with the paper."""
    lines: list[dict] = []
    unchecked = 0
    todo = [(p, check_pairs(p, cards)) for p in paragraphs]
    todo = [(p, pairs) for p, pairs in todo if pairs]
    for done, (_, pairs) in enumerate(todo):
        if progress:
            progress(done, len(todo))
        asked = check_request(context, [(s, c.item, note_text(c)) for s, _, c in pairs])
        checks = None
        for attempt in range(2):
            answer = await ask(
                "review_check", asked if not attempt else asked + "\n\nAnswer only with the JSON."
            )
            try:
                checks = parse_checks(answer, len(pairs))
                break
            except Unusable:
                continue
        for n, (sentence, key, card) in enumerate(pairs, 1):
            if not checks or n not in checks:
                unchecked += 1
                continue
            verdict, reason = checks[n]
            if verdict == "supports" and passed is not None:
                passed.append(check_mark(sentence, key))
            if verdict in FLAGGED:
                item = plain(card.item)
                lines.append(
                    {
                        "kind": "cited",
                        "verdict": verdict,
                        "claim": without_citations(sentence),
                        "sentence": sentence,
                        "key": key,
                        "who": who(item) or key,
                        "title": str(item.get("title") or ""),
                        "reason": reason,
                    }
                )
    return lines, unchecked


# The repair (decided 2026-12-28) ---------------------------------------------------------
# A citation the check flags is put right before the user sees it: the sentence reworded
# to what the paper's note says, or that citation taken out. The repaired paragraphs are
# checked again; only what is still doubtful gets the comment.

_LABEL = re.compile(r"\[(C\d+(?:\s*,\s*C\d+)*)\]")


def _labelled(sentence: str, label_of: dict[str, str]) -> str:
    """The sentence with each citation as [C1, C2], the labels the model keeps."""

    def one(match: re.Match) -> str:
        inside = match.group(0).rsplit("{", 1)[1].rstrip("}")
        keys = [k.strip() for k in inside.split(",") if k.strip()]
        return "[" + ", ".join(label_of[k] for k in keys if k in label_of) + "]"

    return _CITE_RE.sub(one, sentence)


def _unlabelled(text: str, key_of: dict[str, str], cite: str) -> str | None:
    """The model's sentence with its labels as citations again (`cite` the command, as
    the paragraph wrote it); None when it names a label it wasn't given."""
    unknown = False

    def one(match: re.Match) -> str:
        nonlocal unknown
        labels = [x.strip() for x in match.group(1).split(",")]
        if any(x not in key_of for x in labels):
            unknown = True
            return ""
        return "\\" + cite + "{" + ",".join(key_of[x] for x in labels) + "}"

    out = _LABEL.sub(one, text.strip())
    return None if unknown else out


def repair_request(context: str, items: list[tuple[str, list[tuple[str, Card, str]]]]) -> str:
    """Each flagged sentence (its citations as [C…] labels) with the citations found
    doubtful: the paper, why, and its note."""
    lines = [context, "", "Sentences to repair:"]
    for n, (sentence, problems) in enumerate(items, 1):
        lines.append(f"[{n}] Sentence: {sentence}")
        for label, card, reason in problems:
            item = card.item
            lines.append(f"{label} cites {who(plain(item))}: {item.get('title', '')}")
            lines.append(f"Why it doesn't fit: {reason or 'the note does not say this.'}")
            note = card.note
            if note is not None:
                lines.append("Its note: " + note.text())
            else:
                abstract = str((item.get(FOUND) or {}).get("abstract") or "")
                lines.append("Its abstract: " + (abstract[:ABSTRACT] or "(none)"))
        lines.append("")
    return "\n".join(lines).strip()


def parse_repairs(answer: str, count: int) -> dict[int, str]:
    """Sentence number (1-based) → the repaired sentence."""
    data = _json(answer, "repairs")
    raw = data.get("repairs")
    if not isinstance(raw, list):
        raise Unusable("no repairs list")
    out: dict[int, str] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            n = int(re.sub(r"\D", "", str(entry.get("sentence"))) or "x")
        except ValueError:
            continue
        text = str(entry.get("text") or "").strip()
        if 1 <= n <= count and text and n not in out:
            out[n] = text
    if not out:
        raise Unusable("no repair")
    return out


async def repair_citations(
    paragraphs: list[str],
    flagged: list[dict],
    cards: dict[str, Card],
    context: str,
    ask: Ask,
    *,
    progress: Callable[[int, int], None] | None = None,
    passed: list[str] | None = None,
) -> tuple[list[str], list[dict], int, int]:
    """The flagged citations put right, one request per paragraph that has any, then
    those paragraphs checked again (`progress(done, total)` over both). Returns the
    paragraphs, the comment lines still doubtful, how many sentences were repaired and
    how many citations couldn't be checked again."""
    paragraphs = list(paragraphs)
    by_para: dict[int, dict[str, list[dict]]] = {}
    for line in flagged:
        i = next((i for i, p in enumerate(paragraphs) if line["sentence"] in p), None)
        if i is not None:
            by_para.setdefault(i, {}).setdefault(line["sentence"], []).append(line)
    kept = [line for line in flagged if not any(line["sentence"] in paragraphs[i] for i in by_para)]
    total = 2 * len(by_para)
    repaired = 0
    for done, (i, sentences_) in enumerate(by_para.items()):
        if progress:
            progress(done, total)
        items: list[tuple[str, list[tuple[str, Card, str]]]] = []
        maps: list[tuple[str, dict[str, str], str]] = []
        for sentence, lines in sentences_.items():
            keys = cited_keys(sentence)
            label_of = {k: f"C{n}" for n, k in enumerate(keys, 1)}
            match = _CITE_RE.search(sentence)
            cite = match.group(0)[1:].split("{", 1)[0].split("[", 1)[0] if match else "cite"
            problems = [
                (label_of[x["key"]], cards[x["key"]], x.get("reason", ""))
                for x in lines
                if x["key"] in label_of and x["key"] in cards
            ]
            if problems:
                items.append((_labelled(sentence, label_of), problems))
                maps.append((sentence, {v: k for k, v in label_of.items()}, cite))
        if not items:
            continue
        asked = repair_request(context, items)
        fixes: dict[int, str] = {}
        for attempt in range(2):
            answer = await ask(
                "review_repair", asked if not attempt else asked + "\n\nAnswer only with the JSON."
            )
            try:
                fixes = parse_repairs(answer, len(items))
                break
            except Unusable:
                continue
        for n, (sentence, key_of, cite) in enumerate(maps, 1):
            new = _unlabelled(fixes.get(n, ""), key_of, cite) if n in fixes else None
            if new and new != sentence:
                paragraphs[i] = paragraphs[i].replace(sentence, new, 1)
                repaired += 1
    # The repaired paragraphs checked again; the others' lines stay as they were.
    redo = sorted(by_para)
    unchecked = 0
    if redo:
        offset = len(by_para)

        def again(d: int, t: int) -> None:
            if progress:
                progress(offset + d, total)

        lines, unchecked = await check_citations(
            [paragraphs[i] for i in redo], cards, context, ask, progress=again, passed=passed
        )
        kept += lines
    return paragraphs, kept, repaired, unchecked


def check_comment(lines: list[dict]) -> str:
    """The comment's text: what the check found."""
    n = len(lines)
    return tx(
        "review.literature_review_citation_may_not",
        n=n,
    )
