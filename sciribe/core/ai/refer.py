"""The parts of the paper a free-text request names (PLAN.md §8.5, Ask): "the methods
section", "section 3", "Sec. IV", "the abstract", "the intro", "der Methodenteil",
"Abschnitt 2.1", "関連研究の節", "第3節". Found by matching the paper's own headings,
without asking the model, so the user sees what was used. The words for parts come
from defaults/paper_words.yaml, for the paper's language and English."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from functools import cache
from importlib import resources

import yaml

from .context import PaperContext

MAX_PARTS = 3
_ARABIC = r"\d+(?:\.\d+)*"
_ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50}
_NUMBERING = re.compile(r"^\s*(?:\d+(?:\.\d+)*|[IVXL]+)[.)]?\s+|^\s*第?\d+(?:\.\d+)*\s*[節章]\s*")


@dataclass(frozen=True)
class Section:
    level: int
    heading: str
    text: str  # the section's own text and its subsections'
    role: str = ""  # introduction, related_work… (PLAN.md §2.4); "" for none


@dataclass(frozen=True)
class Words:
    part: tuple[str, ...]
    abstract: tuple[str, ...]
    short: dict[str, str]


@cache
def _all_words() -> dict:
    text = resources.files("sciribe.defaults").joinpath("paper_words.yaml").read_text("utf-8")
    return yaml.safe_load(text)["languages"]


def words_for(language: str) -> Words:
    """The paper's language's words and English's."""
    data = _all_words()
    langs = ["en"] + [language.split("-")[0].lower()]
    pick = [data[code] for code in dict.fromkeys(langs) if code in data]
    return Words(
        tuple(w for d in pick for w in d.get("part") or []),
        tuple(w for d in pick for w in d.get("abstract") or []),
        {k: v for d in pick for k, v in (d.get("short") or {}).items()},
    )


def role_words() -> dict[str, dict[str, list[str]]]:
    """The heading names that give a section its role, per language: the Word view
    detects the roles with them (PLAN.md §2.4, section roles)."""
    return {code: dict(d.get("roles") or {}) for code, d in _all_words().items()}


def whole_paper(context: PaperContext, sections: list[Section]) -> PaperContext:
    """The context for an action written from the whole paper (the opening fields'):
    the top-level sections, each with its subsections' text."""
    top = min((s.level for s in sections), default=1)
    body = [(s.heading, s.text) for s in sections if s.level == top and s.text.strip()]
    return replace(context, body=body, heading="", before="", after="")


def _latin(word: str) -> bool:
    return word.isascii() or all(ch.isalpha() and ord(ch) < 0x0250 for ch in word)


def _tokens(text: str, words: Words) -> list[str]:
    return [words.short.get(t, t) for t in re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", text.lower())]


def _same(a: str, b: str) -> bool:
    """One word for the other: equal, or a plural or inflection of it (the shorter one
    is at least 5 letters and starts the longer)."""
    short, long = sorted((a, b), key=len)
    return a == b or (len(short) >= 5 and long.startswith(short) and len(long) - len(short) <= 3)


def _roman(text: str) -> int | None:
    total, last = 0, 0
    for ch in reversed(text):
        value = _ROMAN.get(ch)
        if value is None:
            return None
        total = total - value if value < last else total + value
        last = max(last, value)
    return total


def _numbers(sections: list[Section]) -> list[str]:
    """Each section's number as the paper counts it: 1, 2, 2.1…"""
    counters: list[int] = []
    numbers = []
    top = min((s.level for s in sections), default=1)
    for s in sections:
        depth = s.level - top + 1
        counters = counters[:depth] + [0] * max(0, depth - len(counters))
        counters[depth - 1] += 1
        numbers.append(".".join(str(c) for c in counters))
    return numbers


def _numbered(request: str, words: Words) -> list[str]:
    """The section numbers a request names: "section 3", "Sec. IV", "§2.1", "第3節"."""
    parts = "|".join(re.escape(w) for w in sorted(words.part, key=len, reverse=True))
    number = rf"({_ARABIC}|[IVXL]+)(?![\w.]|\.\d)"
    found = []
    patterns = [
        re.compile(rf"(?:(?<![^\W\d_])(?:{parts})\.?|§)\s*{number}", re.IGNORECASE),
        re.compile(rf"第?\s*({_ARABIC})\s*(?:{parts})"),  # Japanese: 第3節, 2章
    ]
    for pattern in patterns:
        for match in pattern.finditer(request):
            ref = match.group(1)
            if ref.isupper() or ref[0].isdigit():
                value = _roman(ref) if not ref[0].isdigit() else None
                found.append(str(value) if value else ref)
    return found


def _names(
    name: str,
    lowered: str,
    expanded: str,
    tokens: list[str],
    words: Words,
    *,
    named_only: bool = False,
) -> bool:
    """Whether the request names a part called `name` (a heading, or a role's name)."""
    if not name:
        return False
    if not named_only:
        # The whole name, as text: "related work", "関連研究".
        long_enough = len(name) >= (2 if not _latin(name) else 4)
        if long_enough and (name in lowered or name in expanded):
            return True
        if not _latin(name):
            return False
        # Every word of a name of several words, in any inflection: "den verwandten
        # Arbeiten" for "Verwandte Arbeiten".
        all_words = [w for w in _tokens(name, words) if len(w) >= 3]
        if len(all_words) >= 2 and all(any(_same(t, w) for t in tokens) for w in all_words):
            return True
    if not _latin(name):
        return False
    # Named as a part, whatever its length: "the section bbb", "the bbb section".
    exact = _tokens(name, words)
    n = len(exact)
    for k in range(len(tokens) - n + 1):
        if n and tokens[k : k + n] == exact:
            if any(t in words.part for t in tokens[max(0, k - 1) : k] + tokens[k + n : k + n + 1]):
                return True
    name_words = [w for w in _tokens(name, words) if len(w) >= 5]
    for k, token in enumerate(tokens):
        near = tokens[max(0, k - 1) : k + 2]
        named = any(t in words.part for t in near)
        # "the methods section" for "Materials and Methods"; "Methodenteil".
        compound = any(token.startswith(h) and token[len(h) :] in words.part for h in name_words)
        if compound or (named and any(_same(token, h) for h in name_words)):
            return True
    return False


# The shortest custom role in Latin letters; the outline asks for this much (and 2
# characters in other scripts, where words are shorter: 方法, matched as text).
MIN_CUSTOM_ROLE = 3


def _whole_words(name: str, tokens: list[str], words: Words) -> bool:
    """A custom role named as whole words, whatever is around them: "explain bbb".
    The user chose the name, so a short one is meant (the outline asks for at least
    MIN_CUSTOM_ROLE characters)."""
    exact = _tokens(name, words)
    if not exact or len(name) < MIN_CUSTOM_ROLE:
        return False
    return any(tokens[k : k + len(exact)] == exact for k in range(len(tokens) - len(exact) + 1))


ROLES = ("introduction", "related_work", "methods", "results", "discussion", "conclusion")
ROLE_LABELS = {
    "introduction": "Introduction",
    "related_work": "Literature review",
    "methods": "Methods",
    "results": "Results",
    "discussion": "Discussion",
    "conclusion": "Conclusion",
}


def _role_names(language: str) -> dict[str, tuple[list[str], list[str]]]:
    """Each role's names in the paper's language and English: (main, others); the main
    name is the first of each language's list ("methods", "Methoden")."""
    all_words = role_words()
    codes = dict.fromkeys(["en", language.split("-")[0].lower()])
    out: dict[str, tuple[list[str], list[str]]] = {}
    for role in ROLES:
        main: list[str] = []
        others: list[str] = []
        for code in codes:
            names = [n.lower() for n in all_words.get(code, {}).get(role) or []]
            main += names[:1]
            others += names[1:]
        out[role] = (main, others)
    return out


def related_work_name(language: str, template_name: str) -> str:
    """The name of a Related work section added to a paper: the template's for English,
    else the first name in the paper's language, as written there, its first letter
    capitalised ("Verwandte Arbeiten", "Travaux connexes")."""
    code = (language or "en").split("-")[0].lower()
    names = role_words().get(code, {}).get("related_work") or []
    if code == "en" or not names:
        return template_name
    return names[0][:1].upper() + names[0][1:]


def _apostrophes(text: str) -> str:
    return text.replace("\u2019", "'").replace("\u02bc", "'")


def heading_role(heading: str, language: str = "en") -> str:
    """The role a heading gives its section, as the Word view detects it: the first
    role, in ROLES' order, one of whose names the heading holds as whole words, each
    with a short ending allowed ("Related Works" is related work); ’ is read as '."""
    text = _apostrophes(_NUMBERING.sub("", heading or "").strip().lower())
    if not text:
        return ""
    for role, (main, others) in _role_names(language).items():
        for name in main + others:
            name = _apostrophes(name)
            if _latin(name):
                words = r"\s+".join(rf"{re.escape(w)}[^\W\d_]{{0,3}}" for w in name.split())
                if re.search(rf"(?<![^\W\d_]){words}(?![^\W\d_])", text):
                    return role
            elif name in text:
                return role
    return ""


def with_roles(
    sections: list[Section], chosen: list[tuple[str, str]], language: str = "en"
) -> list[Section]:
    """The sections with their roles: the one chosen in the outline (`chosen`: the
    paper's headings with their roles, in order, "none" for none), else the detected
    one. A heading is matched to the paper's by its text."""
    left = list(chosen)
    # One literature review per paper (step 9): once a heading is chosen for it, the
    # others whose names match it have no role.
    held = any(picked == "related_work" for _, picked in chosen)
    out = []
    for s in sections:
        role = None
        for k, (heading, picked) in enumerate(left):
            if heading.strip() == s.heading.strip():
                role = picked
                del left[k]
                break
        if not role:
            role = heading_role(s.heading, language)
            if held and role == "related_work":
                role = ""
        out.append(replace(s, role="" if role == "none" else role))
    return out


def find_parts(
    request: str,
    sections: list[Section],
    abstract: str = "",
    *,
    skip: str = "",
    language: str = "en",
) -> list[tuple[str, str]]:
    """(name, text) of each part the request names, in the paper's order; the section
    named `skip` (already sent as the selection's surroundings) is left out."""
    words = words_for(language)
    lowered = request.lower()
    tokens = _tokens(request, words)
    expanded = " ".join(tokens)  # with short forms written out: "intro" → "introduction"
    numbers = _numbers(sections)
    found = [i for ref in _numbered(request, words) for i, n in enumerate(numbers) if n == ref]
    roles = _role_names(language)
    by_role: set[int] = set()  # found by their role: named with it, so the AI links the two
    for i, s in enumerate(sections):
        if _names(_NUMBERING.sub("", s.heading).strip().lower(), lowered, expanded, tokens, words):
            found.append(i)
        elif s.role in roles:
            # A section's role (PLAN.md §2.4, by role too): its main name as the heading
            # is ("the methods section", "summarise the methods"); its other names only
            # named as a part ("the approach section"), being common words.
            main, others = roles[s.role]
            if any(_names(n, lowered, expanded, tokens, words) for n in main) or any(
                _names(n, lowered, expanded, tokens, words, named_only=True) for n in others
            ):
                found.append(i)
                by_role.add(i)
        elif s.role and (
            _names(s.role.lower(), lowered, expanded, tokens, words)
            or _whole_words(s.role.lower(), tokens, words)
        ):
            found.append(i)  # a custom role: as a heading is, or as whole words
            by_role.add(i)
    parts: list[tuple[str, str]] = []
    names_abstract = any(t in words.abstract for t in tokens) or any(
        w in request for w in words.abstract if not _latin(w)
    )
    if abstract.strip() and names_abstract:
        parts.append(("Abstract", abstract.strip()))
    for i in sorted(set(found)):
        s = sections[i]
        if s.heading.strip() and s.heading.strip() != skip.strip() and s.text.strip():
            name = s.heading.strip()
            if i in by_role:  # "Background (bbb)", "Our Setup (Methods)"
                name = f"{name} ({ROLE_LABELS.get(s.role, s.role)})"
            parts.append((name, s.text.strip()))
    return parts[:MAX_PARTS]


def sections_from_editor(data: list[dict] | None) -> list[Section]:
    """The sections the Word view sends with Ask: level, heading and text."""
    return [
        Section(
            int(d.get("level") or 1),
            str(d.get("heading") or ""),
            str(d.get("text") or ""),
            str(d.get("role") or ""),
        )
        for d in data or []
    ]


def with_references(
    context: PaperContext, request: str, sections: list[Section], language: str = "en"
) -> PaperContext:
    """The context with the parts the request names added. A named abstract moves
    there, so it is not sent twice and is trimmed last."""
    skip = context.heading if (context.before or context.after) else ""
    parts = find_parts(request, sections, context.abstract, skip=skip, language=language)
    if not parts:
        return context
    abstract = "" if any(name == "Abstract" for name, _ in parts) else context.abstract
    return replace(context, abstract=abstract, referenced=parts)
