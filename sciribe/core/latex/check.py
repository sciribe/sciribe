"""Checks an AI rewrite of selected LaTeX (PLAN.md §2.4, step 10b): the result is
refused when it breaks what the LaTeX needs to compile and to keep its references:
braces, environments, inline maths, and the keys of \\cite, \\ref and \\label."""

from __future__ import annotations

import re
from collections import Counter

from sciribe.core.text import tx

# Commands whose keys must all survive: a lost key loses a citation or a reference.
_KEYED = re.compile(
    r"\\(cite[a-zA-Z]*|ref|eqref|autoref|cref|Cref|pageref|label)"
    r"\*?\s*(?:\[[^\]]*\]\s*)*\{([^}]*)\}"
)
_ENV = re.compile(r"\\(begin|end)\s*\{([^}]*)\}")


def _code(text: str) -> str:
    """The text without % comments and escaped characters, which don't count."""
    text = re.sub(r"(?<!\\)%.*", "", text)
    return re.sub(r"\\[{}$%\\]", "", text)


def _braces_balanced(text: str) -> bool:
    depth = 0
    for ch in _code(text):
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def _environments(text: str) -> tuple[Counter, list[str]]:
    """How often each environment opens, and the ones that don't nest properly (an
    \\end without its \\begin, or a \\begin left open)."""
    stack: list[str] = []
    opened: Counter = Counter()
    wrong: list[str] = []
    for kind, name in _ENV.findall(_code(text)):
        if kind == "begin":
            stack.append(name)
            opened[name] += 1
        elif stack and stack[-1] == name:
            stack.pop()
        else:
            wrong.append(name)
    return opened, wrong + stack


def _keys(text: str) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for command, keys in _KEYED.findall(text):
        kind = "label" if command == "label" else "cite" if command.startswith("cite") else "ref"
        found.setdefault(kind, set()).update(k.strip() for k in keys.split(",") if k.strip())
    return found


def latex_problems(original: str, revised: str) -> list[str]:
    """What the rewrite broke; empty when it can be applied. Only what was right in
    the original is required of the result."""
    problems: list[str] = []
    if _braces_balanced(original) and not _braces_balanced(revised):
        problems.append(tx("latex.braces_that_don_t_match"))
    before, before_wrong = _environments(original)
    after, after_wrong = _environments(revised)
    # New environments are fine (Ask may insert a theorem) as long as they close;
    # the ones the text had must all still be there.
    if not before_wrong:
        if after_wrong:
            problems.append(
                tx("latex.environments_left_open", after_wrong=", ".join(sorted(set(after_wrong))))
            )
        removed = sorted((before - after).keys())
        if removed:
            problems.append(f"environments removed ({', '.join(removed)})")
    if _code(original).count("$") % 2 == 0 and _code(revised).count("$") % 2:
        problems.append(tx("latex.maths_left_open"))
    kept = _keys(revised)
    names = {"cite": "citations", "ref": "references", "label": "labels"}
    for kind, keys in _keys(original).items():
        lost = sorted(keys - kept.get(kind, set()))
        if lost:
            problems.append(f"{names[kind]} lost ({', '.join(lost)})")
    return problems


_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*\n(.*?)\n\s*```\s*$", re.DOTALL)


def without_fence(text: str) -> str:
    """A reply some models wrap in a ```latex block, without it."""
    m = _FENCE.match(text)
    return m.group(1) if m else text
