"""The citation actions' shared steps (PLAN.md §12 step 8; also step 9's): the claims
in a passage that need a source, a search for each, the AI's judgement of the
candidates, and the choice among those that fit.

The model only ever answers with numbers given to it (a sentence, a candidate), so it
can't put a citation where there is no sentence or cite a paper that wasn't found. An
answer not in the required form is asked again once; a claim whose answer still isn't
usable is skipped and counted, so a run can say the model was unreliable."""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date

import httpx

from sciribe.core.citations.literature import (
    FOUND,
    NamedPaper,
    first_family,
    has_abstract,
    note_allowance,
    openalex_key,
    openalex_params,
    plain,
    relevance,
    same_paper,
    title_key,
)
from sciribe.core.citations.lookup import USER_AGENT
from sciribe.core.text import tx

MAX_CLAIMS = 10  # about a page; more: select less
PER_CLAIM = 2  # citations per claim at most (agreed 2026-12-16)
SHOWN = 5  # candidates the model judges per claim
ABSTRACT = 700  # characters of each abstract the model reads
ENOUGH = 3  # candidates with an abstract below which the claim itself is searched too
AT_ONCE = 3  # claims searched at the same time (the sources limit how fast one may ask)
UNCERTAIN = 0.2  # a pick the search found this poor a match is marked Uncertain

Ask = Callable[[str, str], Awaitable[str]]  # (system, user) -> the model's answer


# Sentences ------------------------------------------------------------------------

_ABBREVIATIONS = {
    "al", "e.g", "i.e", "fig", "figs", "eq", "eqs", "vs", "cf", "dr", "prof", "no",
    "vol", "pp", "ch", "sec", "ref", "refs", "approx", "ca", "etc", "resp", "st", "mr", "ms",
}  # fmt: skip
_END = re.compile(r"[.!?][\"”’)\]]*\s+(?=[A-Z0-9\"“(\[])")


def by_paragraph(text: str) -> list[tuple[int, str]]:
    """The passage's sentences with the paragraph each is in (0-based); a sentence never
    runs from one paragraph into the next."""
    out = []
    for n, paragraph in enumerate(text.split("\n")):
        out += [(n, s) for s in sentences(paragraph)]
    return out


_CITE = re.compile(r"\\[a-zA-Z]*cite[a-zA-Z]*\*?(?:\[[^\]]*\])*\{[^}]*\}")


def cited_keys(sentence: str) -> list[str]:
    """The keys the sentence's citations cite, in order, each once (step 8c-3)."""
    keys = []
    for match in _CITE.finditer(sentence):
        inside = match.group(0).rsplit("{", 1)[1].rstrip("}")
        keys += [k.strip() for k in inside.split(",") if k.strip()]
    return list(dict.fromkeys(keys))


def without_citations(sentence: str) -> str:
    """The sentence as the model reads it: its citations taken out."""
    return re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s*" + _CITE.pattern, "", sentence)).strip()


def sentences(text: str) -> list[str]:
    """The text's sentences, in order (an abbreviation such as *et al.*, *e.g.* or
    *Fig.*, or an initial, doesn't end one)."""
    text = re.sub(r"\s+", " ", text).strip()
    out: list[str] = []
    start = 0
    for match in _END.finditer(text):
        before = text[start : match.start() + 1]
        # A word of its own (not the "s" of "1960s"): an abbreviation or an initial.
        word = re.search(r"(?<![A-Za-z0-9])([A-Za-z][A-Za-z.]*)\.$", before)
        if word and (word.group(1).lower() in _ABBREVIATIONS or len(word.group(1)) == 1):
            continue
        out.append(text[start : match.end()].strip())
        start = match.end()
    if text[start:].strip():
        out.append(text[start:].strip())
    return out


def sentence_at(paragraph: str, offset: int) -> tuple[str, str, str]:
    """Find citations at the cursor (step 8b): the paragraph's sentence that the cursor
    (`offset` in the paragraph) is in, with the sentences before and after it, for
    context. Just after a sentence's full stop is still in it. ("", "", "") when the
    paragraph has no text."""
    parts = sentences(paragraph)
    if not parts:
        return "", "", ""
    flat = re.sub(r"\s+", " ", paragraph).strip()
    at = len(re.sub(r"\s+", " ", paragraph[:offset]).lstrip())
    n = 0
    pos = 0
    for i, sentence in enumerate(parts):
        start = flat.find(sentence, pos)
        if start < 0:
            break
        if start <= at:
            n = i
        pos = start + len(sentence)
    before = parts[n - 1] if n else ""
    after = parts[n + 1] if n + 1 < len(parts) else ""
    return before, parts[n], after


# What the model is asked ------------------------------------------------------------

CLAIMS_SYSTEM = (
    "You read a passage from a scientific paper and find the claims that need a citation: "
    "statements of fact, earlier findings, methods or theories from other work. Not the "
    "authors' own aims, methods, results or opinions, and not common knowledge. "
    "The passage is given as numbered sentences. Answer only with JSON: "
    '{"claims": [{"sentence": <number>, "claim": "<the claim, in a few words>", '
    '"search": "<4 to 8 search words for finding a paper that supports it>", '
    '"kind": "foundational" | "current" | "general"}]}. The kind: "foundational" for an '
    "established finding, theory or method best cited to the work that founded it; "
    '"current" for a recent development or the present state of a field, best cited to '
    'recent work; "general" otherwise. '
    "A sentence marked [already cites a source] is listed whenever it states a claim (its "
    'citation is checked), with "cited_as": "support" when the cited work backs the claim, '
    '"contrast" when the sentence sets something against the cited work (Unlike Lee (2020), '
    "we find…). "
    f"At most {MAX_CLAIMS} claims, one per sentence. If none need a citation: "
    '{"claims": []}.'
)

JUDGE_SYSTEM = (
    "You judge which papers support a claim from a scientific paper, from each paper's "
    "title, venue, keywords and abstract. For each paper decide: does it support the "
    "claim, contradict it, or only relate to the topic? Answer only with JSON: "
    '{"papers": [{"paper": <number>, "stance": "supports" | "contradicts", '
    '"fit": <3 strong, 2 good, 1 weak>, "reason": "<one sentence: what in the paper '
    'supports or contradicts the claim>"}]}. List only papers that clearly support or '
    "contradict the claim (fit 2 or 3), the best first; leave out papers that only relate "
    'to the topic or support it weakly. Listing none is fine and common: {"papers": []}. '
    "A paper marked (already cited) is always listed: when it only relates to the topic or "
    'supports the claim weakly, with "stance": "related" and the reason it falls short.'
)


def claims_request(
    parts: list[str], cited: set[int] = frozenset(), context: tuple[str, str] = ("", "")
) -> str:
    """The passage as numbered sentences; those already citing a source say so. The
    sentences around it (Find citations at the cursor) are given for context only. One
    sentence alone was pointed at by the writer: its claim is wanted, whatever the
    model would think of it in a longer passage."""
    lines = []
    for n, sentence in enumerate(parts, 1):
        note = " [already cites a source]" if n in cited else ""
        lines.append(f"{n}. {sentence}{note}")
    out = "Passage:\n" + "\n".join(lines)
    before, after = (without_citations(c) for c in context)
    if before:
        out = f"Before the passage (context only, not to be cited): {before}\n\n{out}"
    if after:
        out += f"\n\nAfter the passage (context only, not to be cited): {after}"
    if len(parts) == 1:
        out += (
            "\n\nThe writer asked for a citation for this sentence: name its claim, "
            "even if it seems like common knowledge."
        )
    return out


# Words a search does better without (the search words when the model names no claim).
_COMMON = frozenset(
    "a about after also an and are as at be been before being between both but by can "
    "do during each for from had has have in into is it its many may more most much not "
    "of on or other over such than that the their them then there these they this those "
    "through to under up was were what when where which while who will with within".split()
)


def asked_claim(sentence: str) -> Claim:
    """A sentence the writer pointed at, when the model names no claim in it (a small
    model may judge it common knowledge): it is searched for all the same, by its own
    main words."""
    text = without_citations(sentence)
    words = [w for w in re.findall(r"[^\W_]+", text) if len(w) > 2 and w.lower() not in _COMMON]
    claim = text if len(text) <= 100 else text[:99].rsplit(" ", 1)[0] + "…"
    return Claim(1, claim, " ".join(words[:8]))


def _venue(item: dict) -> str:
    return str(item.get("container-title") or item.get("publisher") or "")


def judge_request(claim: Claim, sentence: str, candidates: list[dict]) -> str:
    """The claim and the candidates, numbered, each with what the model may judge by."""
    lines = [f"Claim: {claim.claim}", f"Sentence: {sentence}", "", "Papers:"]
    for n, item in enumerate(candidates, 1):
        about = item.get(FOUND) or {}
        year = _year(item)
        head = f"[{n}] {item.get('title', '')}"
        head += f" ({year})" if year else ""
        head += f", {_venue(item)}" if _venue(item) else ""
        head += " (already cited)" if about.get("already_cited") else ""
        lines.append(head)
        if about.get("keywords"):
            lines.append("Keywords: " + ", ".join(about["keywords"][:8]))
        abstract = str(about.get("abstract") or item.get("abstract") or "")
        lines.append("Abstract: " + (abstract[:ABSTRACT] or "(none)"))
        lines.append("")
    return "\n".join(lines).strip()


# What the model answers ---------------------------------------------------------------


@dataclass
class Claim:
    sentence: int  # 1-based, as the model was given it
    claim: str
    search: str
    # foundational, current or general (increment 4): what kind of paper suits it best
    kind: str = "general"
    # How a sentence already citing a source uses it (step 8c-3): "contrast" (Unlike
    # Lee (2020), we find…), else "" (support).
    cited_as: str = ""


KINDS = ("foundational", "current", "general")
MIN_FIT = 2  # weaker fits aren't suggested (nothing forced, decided 2026-12-18)
OLD = 10  # years: a paper this old or older is of the other kind than a recent one


@dataclass
class Pick:
    candidate: int  # 1-based
    stance: str  # supports, contradicts
    fit: int  # 1 weak … 3 strong
    reason: str


class Unusable(ValueError):
    """The model's answer isn't in the required form."""


def _json(answer: str, key: str = "") -> dict:
    """The JSON object in an answer. `key`: what a bare list stands for (small models
    often answer `[{...}]` instead of `{"papers": [{...}]}`; tested 2026-12-19)."""
    text = answer.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    first = text.find("[")
    if key and first >= 0 and (start < 0 or first < start):
        try:
            data = json.loads(text[first : text.rfind("]") + 1])
        except json.JSONDecodeError:
            data = None
        if isinstance(data, list):
            return {key: data}
    if start < 0 or end < start:
        raise Unusable("no JSON")
    try:
        data = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise Unusable("not JSON") from exc
    if not isinstance(data, dict):
        raise Unusable("not an object")
    return data


def parse_claims(answer: str, count: int) -> list[Claim]:
    """The claims named, each on a sentence that exists, once; numbers that aren't one
    of the sentences are discarded."""
    data = _json(answer, "claims")
    raw = data.get("claims")
    if not isinstance(raw, list):
        raise Unusable("no claims list")
    out: list[Claim] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            n = int(entry.get("sentence"))
        except (TypeError, ValueError):
            continue
        search = re.sub(r"\s+", " ", str(entry.get("search") or "")).strip()
        claim = re.sub(r"\s+", " ", str(entry.get("claim") or "")).strip()
        kind = str(entry.get("kind") or "").lower().strip()
        cited_as = (
            "contrast"
            if str(entry.get("cited_as") or "").lower().strip().startswith("contrast")
            else ""
        )
        if 1 <= n <= count and search and all(c.sentence != n for c in out):
            out.append(
                Claim(
                    n,
                    claim or search,
                    search[:200],
                    kind if kind in KINDS else "general",
                    cited_as,
                )
            )
    return out[:MAX_CLAIMS]


def _fit(value: object) -> int:
    """A fit as given: 3, "3", "3 (strong)", "strong" (weak when it can't be read)."""
    text = str(value or "").lower()
    digit = re.search(r"[123]", text)
    if digit:
        return int(digit.group())
    return 3 if "strong" in text else 2 if "good" in text else 1


def parse_picks(answer: str, count: int) -> tuple[list[Pick], int]:
    """The papers judged, each one of the candidates, once; and how many entries were
    discarded (a number that isn't a candidate)."""
    data = _json(answer, "papers")
    raw = data.get("papers")
    if not isinstance(raw, list):
        raise Unusable("no papers list")
    out: list[Pick] = []
    discarded = 0
    for entry in raw:
        if not isinstance(entry, dict):
            discarded += 1
            continue
        try:
            n = int(re.sub(r"\D", "", str(entry.get("paper"))) or "x")
        except (TypeError, ValueError):
            discarded += 1
            continue
        fit = _fit(entry.get("fit"))
        stance = str(entry.get("stance") or "").lower().strip()
        # "support", "supporting", "Supports." taken as written in the form asked
        stance = "supports" if stance.startswith("support") else stance
        stance = "contradicts" if stance.startswith("contradict") else stance
        # Only relating to the topic (step 8c-3: asked for papers already cited).
        stance = "related" if stance.startswith(("relat", "unrelat", "weak")) else stance
        if not 1 <= n <= count or stance not in ("supports", "contradicts", "related"):
            discarded += 1
            continue
        if any(p.candidate == n for p in out):
            continue
        reason = re.sub(r"\s+", " ", str(entry.get("reason") or "")).strip()
        out.append(Pick(n, stance, max(1, min(3, fit)), reason[:400]))
    return out, discarded


NAMED_PER_CLAIM = 3  # papers the model may name for a claim


def named_request(claims: list[Claim]) -> str:
    """The claims, numbered, for the model to name papers it knows (increment 3)."""
    return "Claims:\n" + "\n".join(f"{n}. {c.claim}" for n, c in enumerate(claims, 1))


def parse_named(answer: str, count: int) -> dict[int, list[NamedPaper]]:
    """The papers named for each claim (by its number), at most NAMED_PER_CLAIM; one
    without a title is left out."""
    data = _json(answer, "claims")
    raw = data.get("claims")
    if not isinstance(raw, list):
        raise Unusable("no claims list")
    out: dict[int, list[NamedPaper]] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            n = int(entry.get("claim"))
        except (TypeError, ValueError):
            continue
        if not 1 <= n <= count:
            continue
        for paper in entry.get("papers") or []:
            if not isinstance(paper, dict):
                continue
            title = re.sub(r"\s+", " ", str(paper.get("title") or "")).strip()
            if not title or len(out.get(n, [])) >= NAMED_PER_CLAIM:
                continue
            try:
                year = int(str(paper.get("year") or "").strip()[:4])
            except ValueError:
                year = None
            doi = str(paper.get("doi") or "").strip()
            doi = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:\s*)", "", doi, flags=re.I)
            out.setdefault(n, []).append(
                NamedPaper(
                    title[:300],
                    str(paper.get("first_author") or "").strip()[:80],
                    year,
                    doi if doi.startswith("10.") else "",
                )
            )
    return out


# Choosing among those that fit ------------------------------------------------------


def _year(item: dict) -> int:
    parts = (item.get("issued") or {}).get("date-parts") or [[]]
    try:
        return int(parts[0][0]) if parts and parts[0] else 0
    except (TypeError, ValueError):
        return 0


@dataclass
class Venue:
    """A journal's or conference's standing, from OpenAlex."""

    name: str
    h_index: int = 0
    mean_citedness: float = 0.0  # two-year mean citations per paper


def score(
    pick: Pick,
    item: dict,
    venue: Venue | None = None,
    today: date | None = None,
    kind: str = "general",
) -> float:
    """Fit first (a whole point per level, so nothing else outweighs it); then, among
    papers that fit equally: the paper's own references and Zotero's, impact (citation
    percentile within its field and year), the venue's standing, a published version
    over a preprint, a paper the model named that the search found too, and freshness
    by the kind of claim (increment 4): none for a foundational one (impact counts
    more), more for a current one, a little otherwise. Together these stay under one
    level of fit (at most 0.95)."""
    about = item.get(FOUND) or {}
    total = float(pick.fit)
    if about.get("where") in ("own", "library"):
        total += 0.3
    percentile = about.get("percentile")
    if isinstance(percentile, int | float):
        total += (0.3 if kind == "foundational" else 0.25) * float(percentile)
    if venue and venue.h_index:
        total += 0.15 * min(1.0, math.log10(1 + venue.h_index) / 3.3)
    if not about.get("preprint"):
        total += 0.05
    if about.get("named") and about.get("searched"):
        total += 0.05  # found both ways (no other boost for the model's memory)
    year = _year(item)
    if year and kind != "foundational":
        age = (today or date.today()).year - year
        if kind == "current":
            total += 0.15 * max(0.0, 1 - age / 5)
        else:
            total += 0.1 * max(0.0, 1 - age / 20)
    return total


def _old(item: dict, today: date | None = None) -> bool:
    year = _year(item)
    return bool(year) and (today or date.today()).year - year >= OLD


def other_kind_second(chosen: list, taken: list) -> list:
    """The papers judged, best first, with the second suggestion (B, decided
    2026-12-18) of the other kind than the first (a recent paper beside a classic, or
    the reverse) when one fits as well as the best of the rest; never one that fits
    less, never one already suggested for an earlier claim."""
    free = [
        c
        for c in chosen
        if c[1].stance == "supports" and not any(same_paper(s.item, c[2]) for s, _ in taken)
    ]
    if len(free) < 3:
        return chosen
    first, rest = free[0], free[1:]
    best = max(c[1].fit for c in rest)
    other = next((c for c in rest if c[1].fit == best and _old(c[2]) != _old(first[2])), None)
    if other is None or other is rest[0]:
        return chosen
    order = [c for c in chosen if c is not other]
    order.insert(order.index(first) + 1, other)
    return order


def one_per_paper(candidates: list[dict]) -> list[dict]:
    """Reprints as one paper (increment 4): the same title by the same first author,
    the earliest kept (Krizhevsky 2012, not its 2017 reprint), with what the others
    know that it lacks (an abstract, keywords, citations)."""
    out: list[dict] = []
    for item in candidates:
        key = (title_key(item), first_family(item).lower())
        at = next(
            (
                k
                for k, kept in enumerate(out)
                if len(key[0]) >= 12
                and key[1]
                and (title_key(kept), first_family(kept).lower()) == key
            ),
            None,
        )
        if at is None:
            out.append(item)
            continue
        kept = out[at]
        early, late = (item, kept) if 0 < _year(item) < (_year(kept) or 10**4) else (kept, item)
        about = dict(late.get(FOUND) or {})
        about.update({k: v for k, v in (early.get(FOUND) or {}).items() if v not in (None, "", [])})
        if about.get("named") and not all((x.get(FOUND) or {}).get("named") for x in (early, late)):
            about["searched"] = True  # the model's and the search's: found both ways
        out[at] = dict(early, **{FOUND: about})
    return out


def signals(item: dict, venue: Venue | None = None) -> str:
    """Why it was chosen besides the fit, in words: *top 1% cited in its field ·
    American Journal of Sociology · judged from the abstract*."""
    about = item.get(FOUND) or {}
    parts = []
    if about.get("where") == "own":
        parts.append(tx("citing.in_your_references"))
    elif about.get("where") == "library":
        parts.append(tx("citing.in_your", library=about.get("library") or "library"))
    percentile = about.get("percentile")
    if isinstance(percentile, int | float):
        if percentile >= 0.99:
            parts.append(tx("citing.top_1_cited_in_its"))
        elif percentile >= 0.9:
            parts.append(tx("citing.top_10_cited_in_its"))
    name = (venue.name if venue else "") or _venue(item)
    if name:
        parts.append(name)
    if about.get("preprint"):
        parts.append("preprint")
    if about.get("named"):
        parts.append(tx("citing.named_by_the_ai_its"))
    has_abstract = about.get("abstract") or item.get("abstract")
    parts.append(
        tx("citing.judged_from_the_abstract")
        if has_abstract
        else tx("citing.judged_from_the_title_only")
    )
    return " · ".join(parts)


async def venues(ids: list[str], transport: httpx.AsyncBaseTransport | None = None) -> dict:
    """The venues' standing from OpenAlex, in one request (none when it can't be asked)."""
    ids = list(dict.fromkeys(i for i in ids if re.fullmatch(r"S\d+", i)))[:50]
    if not ids or not openalex_key():
        return {}
    try:
        async with httpx.AsyncClient(
            headers={"User-Agent": USER_AGENT}, timeout=8.0, transport=transport
        ) as client:
            response = await client.get(
                "https://api.openalex.org/sources",
                params=openalex_params(
                    {
                        "filter": "openalex_id:" + "|".join(ids),
                        "per_page": 50,
                        "select": "id,display_name,summary_stats",
                    }
                ),
            )
            note_allowance(response)
        if response.status_code != 200:
            return {}
        out = {}
        for source in response.json().get("results") or []:
            stats = source.get("summary_stats") or {}
            key = str(source.get("id") or "").rsplit("/", 1)[-1]
            out[key] = Venue(
                str(source.get("display_name") or ""),
                int(stats.get("h_index") or 0),
                float(stats.get("2yr_mean_citedness") or 0.0),
            )
        return out
    except (httpx.HTTPError, ValueError, TypeError):
        return {}


# The citation check (decided 2026-12-28) ------------------------------------------------
# One check for every citation already written: Literature review's, Find citations' and
# Refine & cite's. A fair paraphrase, or a fair synthesis with other papers, supports;
# what is only on the paper's topic doesn't. A citation that passed is remembered by its
# sentence and key, and not judged again until the sentence changes.

CHECK_VERDICTS = ("supports", "doesnt", "contradicts")
CHECK_ABSTRACT = 2000  # characters of an abstract the check reads, when there is no note


def check_mark(sentence: str, key: str) -> str:
    """The sentence and the key it cites, as remembered once the citation passed: the
    citations, spacing, case and full stops don't matter."""
    text = re.sub(r"\[(?:S|C)\d+(?:\s*,\s*(?:S|C)\d+)*\]", "", without_citations(sentence))
    text = re.sub(r"[\s.]+", " ", text).strip().lower()
    return hashlib.sha1(f"{text}|{key}".encode()).hexdigest()[:16]


def check_request(context: str, rows: list[tuple[str, dict, str | None]]) -> str:
    """Each sentence (its citations taken out) with the paper it cites, numbered: the
    paper's reading note when Literature review wrote one, else its abstract. `rows`:
    (the sentence, the paper's reference, its note or None)."""
    lines = [context, "", "Citations to check:"] if context else ["Citations to check:"]
    for n, (sentence, item, note) in enumerate(rows, 1):
        lines.append(f"[{n}] Sentence: {without_citations(sentence)}")
        lines.append(f"Cites: {who(plain(item))}: {plain(item).get('title', '')}")
        if note:
            lines.append("Its note: " + note)
        else:
            about = item.get(FOUND) or {}
            abstract = str(about.get("abstract") or item.get("abstract") or "")
            lines.append("Its abstract: " + (abstract[:CHECK_ABSTRACT] or "(none)"))
        lines.append("")
    return "\n".join(lines).strip()


def parse_checks(answer: str, count: int) -> dict[int, tuple[str, str]]:
    """Citation number (1-based) → (supports / doesnt / contradicts, reason)."""
    data = _json(answer, "checks")
    raw = data.get("checks")
    if not isinstance(raw, list):
        raise Unusable("no checks list")
    out: dict[int, tuple[str, str]] = {}
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        try:
            n = int(re.sub(r"\D", "", str(entry.get("citation"))) or "x")
        except ValueError:
            continue
        verdict = str(entry.get("verdict") or "").lower().strip()
        verdict = "supports" if verdict.startswith("support") else verdict
        verdict = "contradicts" if verdict.startswith("contradict") else verdict
        verdict = "doesnt" if verdict.startswith(("doesn", "does not", "not", "no")) else verdict
        if 1 <= n <= count and verdict in CHECK_VERDICTS and n not in out:
            reason = re.sub(r"\s+", " ", str(entry.get("reason") or "")).strip()[:300]
            out[n] = (verdict, reason)
    if not out:
        raise Unusable("no check")
    return out


# One run ----------------------------------------------------------------------------


@dataclass
class Suggestion:
    """A paper for a claim."""

    item: dict  # the reference (with what the search found about it)
    stance: str  # supports, contradicts
    reason: str
    signals: str
    uncertain: bool = False
    # Later claims it fits too, or also contradicts (step 8b): it is shown once.
    also: list[str] = field(default_factory=list)


@dataclass
class Checked:
    """A citation already in the sentence (step 8c-3) and what was found about it."""

    key: str
    item: dict | None  # the paper's reference (None: the key isn't in the references)
    # supports, doesnt (only related, or weakly), contradicts, retracted, contrast (cited
    # as a contrast: left alone), nocheck (no abstract), missing (not in the references)
    verdict: str
    reason: str = ""


VERDICTS = ("supports", "doesnt", "contradicts", "retracted", "contrast", "nocheck", "missing")


@dataclass
class ClaimResult:
    sentence: int  # 1-based
    text: str  # the sentence, as in the paper (with its citations)
    claim: str
    supports: list[Suggestion] = field(default_factory=list)  # at most PER_CLAIM
    contradicts: list[Suggestion] = field(default_factory=list)
    skipped: bool = False  # the model's answer wasn't usable
    # Papers it fits that an earlier claim has already (step 8b): (who, that claim).
    same: list[tuple[str, str]] = field(default_factory=list)
    paragraph: int = 0  # which of the passage's paragraphs it is in
    checked: list[Checked] = field(default_factory=list)  # its citations (step 8c-3)
    searched: bool = True  # papers were looked for (not for a contrast, step 8c-3)

    @property
    def cited_support(self) -> bool:
        """A citation already there supports it: nothing else is suggested."""
        return any(c.verdict == "supports" for c in self.checked)


@dataclass
class Run:
    claims: list[ClaimResult] = field(default_factory=list)
    unusable: int = 0  # answers not usable (after asking again)
    asked: int = 0  # answers asked for
    problem: str = ""  # said to the user instead of results
    passed: list[str] = field(default_factory=list)  # citations that passed (check_mark)

    @property
    def unreliable(self) -> bool:
        """Over a third of the model's answers couldn't be used."""
        return self.asked >= 3 and self.unusable * 3 > self.asked


async def _answer(ask: Ask, system: str, user: str, parse, run: Run):
    """The model's answer, parsed; asked again once when it isn't in the form required."""
    run.asked += 1
    for attempt in range(2):
        answer = await ask(system, user if not attempt else user + "\n\nAnswer only with the JSON.")
        try:
            return parse(answer)
        except Unusable:
            continue
    run.unusable += 1
    return None


async def find_citations(
    passage: str,
    ask: Ask,
    search: Callable[[str], Awaitable[list[dict]]],
    *,
    progress: Callable[[int, int], object] = lambda done, total: None,
    venue_stats: Callable[[list[str]], Awaitable[dict]] = venues,
    systems: tuple[str, ...] = (CLAIMS_SYSTEM, JUDGE_SYSTEM),
    context: tuple[str, str] = ("", ""),
    confirm: Callable[[list[NamedPaper]], Awaitable[list[dict | None]]] | None = None,
    cited_papers: Callable[[list[str]], Awaitable[dict[str, dict | None]]] | None = None,
    check_system: str = "",
    notes: dict[str, str] | None = None,
    passed: set[str] | frozenset[str] = frozenset(),
) -> Run:
    """The claims in the passage and, for each, the papers that support it (at most
    two) or contradict it. `search` returns the candidates (verified, none retracted),
    best first; `systems`: the two prompts (the user's copies when they have them);
    `context`: the sentences before and after a passage of one sentence (the cursor);
    `confirm`: looks up the papers the model names (with a third prompt in `systems`),
    returning each confirmed one as a candidate, or None (step 8c-2c increment 3).
    `cited_papers`: the paper's references for keys (None for a key it doesn't have),
    with what the sources know; given, the citations already in the passage are
    checked too (step 8c-3): every sentence citing a source gets a claim, a contrast
    isn't searched for. `check_system`: the citation check's prompt, which judges them
    (as Literature review's do; without it they are judged with the candidates);
    `notes`: Literature review's reading notes by key, read instead of the abstract;
    `passed`: the marks of citations that passed before, not judged again."""
    run = Run()
    pairs = by_paragraph(passage)
    parts = [s for _, s in pairs]
    if not parts:
        run.problem = tx("citing.select_some_text_first")
        return run
    cited = {n for n, s in enumerate(parts, 1) if _CITE.search(s)}
    read = [without_citations(s) for s in parts]
    claims = await _answer(
        ask,
        systems[0],
        claims_request(read, cited, context),
        lambda a: parse_claims(a, len(parts)),
        run,
    )
    if not claims and len(parts) == 1:
        claims = [asked_claim(parts[0])]  # the writer asked for this sentence
    if claims is None:
        run.problem = tx("citing.the_model_s_answer_couldn")
        return run
    if len(claims) > MAX_CLAIMS:
        claims = claims[:MAX_CLAIMS]
    papers = None
    if cited_papers is not None and cited:
        listed = {c.sentence for c in claims}
        # A sentence citing a source that the model gave no claim: its citation is
        # checked all the same, nothing searched.
        for n in sorted(cited - listed):
            claims.append(Claim(n, asked_claim(parts[n - 1]).claim, ""))
        claims.sort(key=lambda c: c.sentence)
        claims = [
            Claim(c.sentence, c.claim, "", c.kind, c.cited_as)
            if c.cited_as == "contrast" and c.sentence in cited
            else c
            for c in claims
        ]
        keys = list(dict.fromkeys(k for c in claims for k in cited_keys(parts[c.sentence - 1])))
        papers = asyncio.ensure_future(cited_papers(keys))
    searches = asyncio.Semaphore(AT_ONCE)

    async def candidates_for(claim: Claim) -> list[dict]:
        if not claim.search:
            return []
        async with searches:
            return await candidates(claim, search)

    async def named_for() -> dict[int, list[dict]]:
        """The papers the model knows for each claim, those confirmed."""
        # Only the claims searched for (not a citation's check alone, step 8c-3).
        at = [k for k, c in enumerate(claims) if c.search]
        if not at:
            return {}
        try:  # not counted with the run's answers: without it the run goes on as before
            asked_for = [claims[k] for k in at]
            wanted = parse_named(await ask(systems[2], named_request(asked_for)), len(at))
        except Unusable:
            return {}
        if not wanted:
            return {}
        flat = [(n, paper) for n, papers in wanted.items() for paper in papers]
        found = await confirm([paper for _, paper in flat])
        out: dict[int, list[dict]] = {}
        for (n, _), item in zip(flat, found, strict=True):
            if item:
                out.setdefault(at[n - 1] + 1, []).append(item)
        return out

    # Searched ahead, AT_ONCE at a time, while the model judges the claims before; the
    # papers it names asked for and looked up at the same time.
    found_for = [asyncio.ensure_future(candidates_for(c)) for c in claims]
    named = asyncio.ensure_future(named_for()) if confirm and len(systems) > 2 else None
    try:
        return await _judge_claims(
            run,
            claims,
            found_for,
            parts,
            pairs,
            read,
            ask,
            systems,
            progress,
            venue_stats,
            named,
            papers,
            Checking(check_system, notes or {}, passed),
        )
    finally:
        for task in [*found_for, *([named] if named else []), *([papers] if papers else [])]:
            task.cancel()


async def candidates(claim: Claim, search: Callable[[str], Awaitable[list[dict]]]) -> list[dict]:
    """The papers the model judges for a claim (step 8c-2b): those with an abstract
    found for its search words, best first; when fewer than ENOUGH, the claim itself
    searched as well."""
    found = [c for c in await search(claim.search) if has_abstract(c)]
    if len(found) < ENOUGH and claim.claim.strip() and claim.claim != claim.search:
        for item in await search(claim.claim):
            if has_abstract(item) and not any(same_paper(item, f) for f in found):
                found.append(item)
    return found[:SHOWN]


async def _judge_claims(
    run: Run,
    claims: list[Claim],
    found_for: list[asyncio.Future],
    parts: list[str],
    pairs: list,
    read: list[str],
    ask: Ask,
    systems: tuple[str, str],
    progress: Callable[[int, int], object],
    venue_stats: Callable[[list[str]], Awaitable[dict]],
    named: asyncio.Future | None = None,
    papers: asyncio.Future | None = None,
    checking: Checking | None = None,
) -> Run:
    """Each claim's papers judged by the model, one claim after another: those found,
    with those the model named and a record confirmed (`named`); and the papers its
    sentence already cites (`papers`, step 8c-3), judged with them."""
    # Each paper suggested once (step 8b): where it first fits; a later claim it fits
    # too gets the next paper, and says the first one fits it as well.
    taken: list[tuple[Suggestion, ClaimResult]] = []
    against: list[tuple[Suggestion, ClaimResult]] = []  # the same for contradicting ones
    for done, claim in enumerate(claims):
        progress(done, len(claims))
        result = ClaimResult(claim.sentence, parts[claim.sentence - 1], claim.claim)
        result.paragraph = pairs[claim.sentence - 1][0]
        run.claims.append(result)
        candidates = list(await found_for[done])
        for item in (await named).get(done + 1, []) if named else []:
            at = next(
                (k for k, c in enumerate(candidates) if same_paper(plain(c), plain(item))), None
            )
            if at is None:
                candidates.append(item)  # judged from its title when it has no abstract
            else:  # found by the search too
                found = dict(candidates[at].get(FOUND) or {}, named=True, searched=True)
                candidates[at] = dict(candidates[at], **{FOUND: found})
        candidates = one_per_paper(candidates)
        result.searched = bool(claim.search)
        checking = checking or Checking()
        judged = await _check_cited(result, claim, parts, candidates, papers, checking)
        if checking.system and judged:
            await _check_citations(run, result, parts[claim.sentence - 1], judged, ask, checking)
            judged = []
        if not candidates and not judged:
            continue
        count = len(candidates) + len(judged)
        listed = candidates + [
            dict(item, **{FOUND: dict(item.get(FOUND) or {}, already_cited=True)})
            for _, item in judged
        ]
        found = await _answer(
            ask,
            systems[1],
            judge_request(claim, read[claim.sentence - 1], listed),
            lambda answer: parse_picks(answer, count),  # noqa: B023 (awaited at once)
            run,
        )
        if found is None:
            result.skipped = True
            for key, item in judged:
                result.checked.append(
                    Checked(key, item, "nocheck", tx("citing.the_model_s_answer_couldn_2"))
                )
            continue
        picks, discarded = found
        if discarded and not picks:
            run.unusable += 1
        for at, (key, item) in enumerate(judged, len(candidates) + 1):
            pick = next((p for p in picks if p.candidate == at), None)
            if pick and pick.stance in ("supports", "contradicts") and pick.fit >= MIN_FIT:
                result.checked.append(Checked(key, item, pick.stance, pick.reason))
            else:
                reason = (pick.reason if pick else "") or tx("citing.only_related_to_the_topic")
                result.checked.append(Checked(key, item, "doesnt", reason))
        picks = [
            p
            for p in picks
            if p.candidate <= len(candidates) and p.stance != "related" and p.fit >= MIN_FIT
        ]  # nothing forced
        if result.cited_support:  # cited already: nothing else shown (8c-3)
            picks = []
        stats = await venue_stats([(c.get(FOUND) or {}).get("venue_id", "") for c in candidates])
        chosen = []
        for pick in picks:
            item = candidates[pick.candidate - 1]
            venue = stats.get((item.get(FOUND) or {}).get("venue_id", ""))
            chosen.append((score(pick, item, venue, kind=claim.kind), pick, item, venue))
        chosen.sort(key=lambda c: -c[0])
        chosen = other_kind_second(chosen, taken)
        for _, pick, item, venue in chosen:
            suggestion = Suggestion(
                item,
                pick.stance,
                pick.reason,
                signals(item, venue),
                # A paper the AI named was checked against its record, not matched.
                uncertain=not (item.get(FOUND) or {}).get("named")
                and relevance(plain(item), claim.search) < UNCERTAIN,
            )
            if pick.stance == "supports":
                first = next(((s, r) for s, r in taken if same_paper(s.item, item)), None)
                if first:
                    # (Worded the same as the first claim: nothing to say.)
                    if claim.claim != first[1].claim and claim.claim not in first[0].also:
                        first[0].also.append(claim.claim)
                        result.same.append((who(plain(item)), first[1].claim))
                elif len(result.supports) < PER_CLAIM:
                    result.supports.append(suggestion)
                    taken.append((suggestion, result))
            elif pick.stance == "contradicts":
                first = next(((s, r) for s, r in against if same_paper(s.item, item)), None)
                if not first:
                    result.contradicts.append(suggestion)
                    against.append((suggestion, result))
                elif claim.claim != first[1].claim and claim.claim not in first[0].also:
                    first[0].also.append(claim.claim)
    progress(len(claims), len(claims))
    return run


async def _check_cited(
    result: ClaimResult,
    claim: Claim,
    parts: list[str],
    candidates: list[dict],
    papers: asyncio.Future | None,
    checking: Checking,
) -> list[tuple[str, dict]]:
    """The citations of the claim's sentence (step 8c-3): those that can't be judged
    said in `result.checked` (not in the references, cited as a contrast, retracted, no
    abstract), the others returned (key, reference) to be judged with the candidates.
    A candidate that is one of them is taken out of `candidates`, what it knows added."""
    if papers is None:
        return []
    keys = cited_keys(parts[claim.sentence - 1])
    if not keys:
        return []
    found = await papers
    out = []
    for key in keys:
        item = found.get(key)
        if item is None:
            result.checked.append(Checked(key, None, "missing"))
            continue
        at = next((k for k, c in enumerate(candidates) if same_paper(plain(c), plain(item))), None)
        if at is not None:
            other = candidates.pop(at).get(FOUND) or {}
            about = dict(item.get(FOUND) or {})
            for name, value in other.items():
                if value not in (None, "", []) and not about.get(name):
                    about[name] = value
            item = dict(item, **{FOUND: about})
        about = item.get(FOUND) or {}
        if claim.cited_as == "contrast":
            result.checked.append(Checked(key, item, "contrast"))
        elif about.get("retracted"):
            result.checked.append(Checked(key, item, "retracted"))
        elif check_mark(parts[claim.sentence - 1], key) in checking.passed:
            result.checked.append(
                Checked(key, item, "supports", tx("citing.it_passed_the_check_before"))
            )
        elif not has_abstract(item) and key not in checking.notes:
            result.checked.append(
                Checked(key, item, "nocheck", tx("citing.no_abstract_to_judge_it"))
            )
        else:
            out.append((key, item))
    return out


@dataclass(frozen=True)
class Checking:
    """How the citations already written are checked (decided 2026-12-28)."""

    system: str = ""  # the citation check's prompt; "" judges them with the candidates
    notes: dict[str, str] = field(default_factory=dict)  # reading notes by key
    passed: set[str] | frozenset[str] = frozenset()  # marks of those that passed before


async def _check_citations(
    run: Run,
    result: ClaimResult,
    sentence: str,
    judged: list[tuple[str, dict]],
    ask: Ask,
    checking: Checking,
) -> None:
    """The sentence's citations judged by the citation check, as Literature review's
    are; those that pass are remembered (`run.passed`)."""
    rows = [(sentence, item, checking.notes.get(key)) for key, item in judged]
    checks = await _answer(
        ask,
        checking.system,
        check_request("", rows),
        lambda answer: parse_checks(answer, len(rows)),
        run,
    )
    for n, (key, item) in enumerate(judged, 1):
        if not checks or n not in checks:
            result.checked.append(
                Checked(key, item, "nocheck", tx("citing.the_model_s_answer_couldn_2"))
            )
            continue
        verdict, reason = checks[n]
        result.checked.append(Checked(key, item, verdict, reason))
        if verdict == "supports":
            run.passed.append(check_mark(sentence, key))


# The comments (one per paragraph, option B) ------------------------------------------


def who(item: dict) -> str:
    """*Granovetter 1973*, *Smith & Lee 2020*, *Vaswani et al. 2017*."""
    people = item.get("author") or item.get("editor") or []
    names = [str(p.get("family") or p.get("literal") or "") for p in people]
    names = [n for n in names if n]
    if len(names) > 2:
        lead = f"{names[0]} et al."
    else:
        lead = " & ".join(names)
    year = _year(item)
    return " ".join(p for p in (lead, str(year) if year else "") if p)


def _line(kind: str, result: ClaimResult, suggestion: Suggestion) -> dict:
    item = plain(suggestion.item)
    about = suggestion.item.get(FOUND) or {}
    key = str(item.get("id") or "") if about.get("where") == "own" else ""
    item.pop("id", None)
    return {
        "kind": kind,
        "claim": result.claim,
        "sentence": result.text,
        "who": who(item),
        "title": str(item.get("title") or ""),
        "reason": suggestion.reason,
        "signals": suggestion.signals,
        "uncertain": suggestion.uncertain,
        "state": "",
        "key": key,
        "item": item,
        "also": list(suggestion.also),
    }


_VERDICT_TEXT = {
    "supports": "Supports it.",
    "retracted": "Retracted.",
    "contrast": "Cited as a contrast; left as it is.",
    "missing": "Not in the references.",
}


def _checked_lines(result: ClaimResult) -> list[dict]:
    """The comment's lines for the citations already in the sentence (step 8c-3):
    shown before the papers suggested; nothing to decide on them yet."""
    out = []
    order = cited_keys(result.text)
    ranked = sorted(result.checked, key=lambda x: order.index(x.key) if x.key in order else 99)
    for check in ranked:
        item = plain(check.item) if check.item else {}
        out.append(
            {
                "kind": "cited",
                "verdict": check.verdict,
                "claim": result.claim,
                "sentence": result.text,
                "key": check.key,
                "who": who(item) or check.key,
                "title": str(item.get("title") or ""),
                "reason": check.reason or _VERDICT_TEXT.get(check.verdict, ""),
            }
        )
    return out


def comment_groups(run: Run) -> list[dict]:
    """The comments to add: per paragraph, the sentences they sit on, a plain text
    (what is said when the list can't be shown) and the lines: each claim's papers
    (Insert / Dismiss), the contradicting ones, and claims without a paper."""
    groups: dict[int, dict] = {}
    for result in run.claims:
        mine = _checked_lines(result)
        mine += [_line("cite", result, s) for s in result.supports]
        mine += [_line("contradicts", result, s) for s in result.contradicts]
        mine += [
            {
                "kind": "same",
                "claim": result.claim,
                "sentence": result.text,
                "reason": tx("citing.suggested_for_fits_this_too", name=name, first=first),
            }
            for name, first in result.same
        ]
        if not result.supports and not result.same and not result.cited_support:
            if result.searched or result.skipped:
                reason = (
                    tx("citing.the_model_s_answer_couldn_3")
                    if result.skipped
                    else tx("citing.no_supporting_paper_found")
                )
                mine.append(
                    {
                        "kind": "nomatch",
                        "claim": result.claim,
                        "sentence": result.text,
                        "reason": reason,
                    }
                )
        if not mine:
            continue
        group = groups.setdefault(result.paragraph, {"sentences": [], "lines": []})
        if result.text not in group["sentences"]:
            group["sentences"].append(result.text)
        group["lines"] += mine
    out = []
    for n in sorted(groups):
        group = groups[n]
        text = "; ".join(
            f"{line['who']}: {line['reason']}" if line.get("who") else line["reason"]
            for line in group["lines"]
        )
        out.append(
            {"sentences": group["sentences"], "text": "Citations: " + text, "lines": group["lines"]}
        )
    return out


def check_clause(run: Run) -> str:
    """What the check of the citations already there found wrong (step 8c-3), as a
    clause: *1 citation doesn't support its sentence; 1 cited paper was retracted*;
    "" when nothing."""
    checks = [c.verdict for r in run.claims for c in r.checked]
    bad = sum(1 for v in checks if v in ("doesnt", "contradicts"))
    gone = checks.count("retracted")
    said = []
    if bad:
        said.append(
            tx("citing.t_1_citation_doesn_t_support")
            if bad == 1
            else tx("citing.citations_don_t_support_their", bad=bad)
        )
    if gone:
        said.append(
            tx("citing.t_1_cited_paper_was_retracted")
            if gone == 1
            else tx("citing.cited_papers_were_retracted", gone=gone)
        )
    return "; ".join(said)


def notice(run: Run) -> str:
    """What is said when the run ends."""
    if run.problem:
        return run.problem
    if not run.claims:
        return tx("citing.no_claims_needing_a_citation")
    counted = [r for r in run.claims if r.searched or r.cited_support]
    said = []
    if counted:
        found = sum(1 for r in counted if r.supports or r.same or r.cited_support)
        total = len(counted)
        said.append(tx("citing.papers_found_for_of_claim", found=found, total=total, n=total))
    if check_clause(run):
        said.append(check_clause(run))
    if not said:
        said.append(tx("citing.the_citations_already_there_were"))
    text = "; ".join(said) + "."
    if run.unreliable:
        text += tx("citing.this_model_s_answers_were")
    return text


# Refine & cite (step 8c-2) ------------------------------------------------------------
#
# The papers found for the claims, numbered S1, S2…, are given to the model with the
# passage; it rewrites the passage and cites them by number, [S1] or [S1, S2], which
# become citations. It can't invent a paper: a number that isn't one of them is dropped.


@dataclass
class Source:
    """A paper the model may cite: the first claim it supports, and the later ones."""

    n: int  # 1-based: S1, S2…
    suggestion: Suggestion
    claim: ClaimResult
    also: list[str] = field(default_factory=list)


def sources_from(run: Run) -> list[Source]:
    """The supporting papers of the run, each once (Find citations has already shown
    each paper once), numbered in the order of their claims."""
    out: list[Source] = []
    for result in run.claims:
        for suggestion in result.supports:
            out.append(Source(len(out) + 1, suggestion, result, list(suggestion.also)))
    return out


def sources_block(sources: list[Source]) -> str:
    """What the model reads about each source: who, title, the claims it supports,
    and its abstract (judged by it before)."""
    lines = []
    for s in sources:
        item = s.suggestion.item
        about = item.get(FOUND) or {}
        claims = [s.claim.claim, *s.also]
        lines.append(f"[S{s.n}] {who(plain(item))}: {item.get('title', '')}")
        lines.append("Supports: " + "; ".join(f"“{c}”" for c in claims))
        abstract = str(about.get("abstract") or item.get("abstract") or "")
        lines.append("Abstract: " + (abstract[:ABSTRACT] or "(none)"))
        lines.append("")
    return "\n".join(lines).strip()


_MARKER = re.compile(r"\s*\[\s*S\s*(\d+)((?:\s*[,;]\s*S?\s*\d+)*)\s*\]")


def cite_markers(text: str, count: int) -> list[tuple[int, int, list[int]]]:
    """The model's [S…] markers in `text`: (start, end, the source numbers), each a
    number that is one of the `count` sources, once; the space before a marker is part
    of it."""
    out = []
    for m in _MARKER.finditer(text):
        numbers = [int(m.group(1)), *(int(n) for n in re.findall(r"\d+", m.group(2)))]
        valid = list(dict.fromkeys(n for n in numbers if 1 <= n <= count))
        out.append((m.start(), m.end(), valid))
    return out


def with_citations(text: str, count: int, keys: dict[int, str], latex: bool) -> tuple[str, list]:
    """The model's text with its markers as citations: `\\cite{a,b}` after a space (the
    Word view, where it becomes a chip) or a `~` (LaTeX); a marker of no usable source
    goes. Also the citations put in: (their text, the source numbers), in order."""
    out, placed, at = [], [], 0
    for start, end, numbers in cite_markers(text, count):
        out.append(text[at:start])
        at = end
        cited = [n for n in numbers if keys.get(n)]
        if not cited:
            continue
        piece = ("~" if latex else " ") + "\\cite{" + ",".join(keys[n] for n in cited) + "}"
        out.append(piece)
        placed.append((piece, cited))
    out.append(text[at:])
    return "".join(out), placed


_SENTENCE_END = re.compile(r"(?<=[.!?])[\"”’)\]]*\s+|\n\s*\n")


def marker_sentences(text: str, count: int) -> dict[int, str]:
    """Where the model's markers put each source in its rewrite (step 8c-2d): source
    number → the words of the new wording from the start of the marker's sentence up to
    the marker, the markers taken out (the rewrite is put in without them); the first
    marker of a source counts. A sentence of fewer than four words before the marker
    takes the one before it too, so the words are found in only one place."""
    out: dict[int, str] = {}
    for start, _, numbers in cite_markers(text, count):
        before = with_citations(text[:start], count, {}, False)[0].rstrip()
        pieces = [p for p in _SENTENCE_END.split(before) if p.strip()]
        if not pieces:
            continue
        words = pieces[-1].strip()
        if len(words.split()) < 4 and len(pieces) > 1:
            words = before[before.rindex(pieces[-2]) :].strip()
        for n in numbers:
            out.setdefault(n, words)
    return out


def cited_comment(run: Run, sources: list[Source], at: dict[int, str]) -> dict:
    """Refine & cite's comment on the passage (step 8c-2d), the card Find citations
    gives: each claim with the papers the rewrite cited for it (`at`: source number →
    where in the new wording, marker_sentences), to Insert or Dismiss; contradicting
    papers; claims left without one. A line knows both sentences: Insert puts the
    citation in the new wording while it is there, else in the original sentence."""
    by_suggestion = {id(s.suggestion): s.n for s in sources}
    lines: list[dict] = []
    for result in run.claims:
        lines += _checked_lines(result)  # the citations already there (8c-3)
        cited = False
        for suggestion in result.supports:
            n = by_suggestion.get(id(suggestion))
            if n not in at:
                continue
            cited = True
            line = _line("cite", result, suggestion)
            line["revised"] = at[n]
            lines.append(line)
        lines += [_line("contradicts", result, s) for s in result.contradicts]
        if not cited and not result.cited_support and (result.searched or result.skipped):
            reason = (
                tx("citing.no_supporting_paper_found")
                if not result.supports
                else tx("citing.its_paper_wasn_t_cited")
            )
            lines.append(
                {
                    "kind": "nomatch",
                    "claim": result.claim,
                    "sentence": result.text,
                    "reason": reason,
                }
            )
    text = "; ".join(
        f"{line['who']}: {line['reason']}" if line.get("who") else line["reason"] for line in lines
    )
    return {"text": "Citations: " + text, "lines": lines}
