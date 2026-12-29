"""What Sciribe supports in a paper (PLAN.md §12, step 10b-6), from
defaults/structures.yaml: the forms the AI is asked to write in each view, the
theorem names and algorithm packages the LaTeX writer uses, and the checks that refuse
a reply adding what Sciribe can't show yet or citing keys the paper doesn't have."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from importlib import resources

import yaml

from sciribe.core.text import tx


@dataclass(frozen=True)
class Structure:
    name: str
    purpose: str
    word: str = ""
    latex: str = ""
    shown: str = "native"
    packages: tuple[str, ...] = ()
    available: bool = True
    refusal: str = ""
    find: dict[str, re.Pattern] | None = None


@cache
def _data() -> dict:
    text = resources.files("sciribe.defaults").joinpath("structures.yaml").read_text("utf-8")
    return yaml.safe_load(text)


@cache
def structures() -> tuple[Structure, ...]:
    out = []
    for name, entry in _data()["structures"].items():
        find = {
            view: re.compile(pattern, re.MULTILINE)
            for view, pattern in (entry.get("find") or {}).items()
        }
        out.append(
            Structure(
                name,
                entry["purpose"],
                entry.get("word", ""),
                entry.get("latex", ""),
                entry.get("shown", "native"),
                tuple(entry.get("packages") or ()),
                entry.get("available", True),
                entry.get("refusal", ""),
                find or None,
            )
        )
    return tuple(out)


def theorems() -> dict[str, str]:
    """Theorem-like environment names and their headings, the full names first."""
    return {**_data()["theorems"], **_data()["short_theorems"]}


def theorem_names() -> list[str]:
    """The full names, which the AI is asked to use."""
    return list(_data()["theorems"])


def algorithm_packages(style: str) -> list[str]:
    return list(_data()["algorithms"][style]["packages"])


def _algorithm_prompt(style: str) -> str:
    return " ".join(_data()["algorithms"][style]["prompt"].split())


def latex_note(algorithm_style: str) -> str:
    """The LaTeX view's note: each structure in the paper's forms, the algorithms in
    the paper's style, and what not to write."""
    theorems = ", ".join(theorem_names())
    forms = []
    for s in structures():
        if s.available and s.latex:
            how = s.latex.replace("{theorems}", theorems)
            how = how.replace("{algorithm}", _algorithm_prompt(algorithm_style))
            forms.append(f"{s.purpose}: {how}")
    return (
        "Write new LaTeX only in the forms Sciribe supports: "
        + "; ".join(forms)
        + ". Do not mix in commands from other packages. Give floats no placement "
        "option such as [H], [h] or [t]. Do not add packages or define commands. "
        + _not_yet()
        + " Cite and reference only keys the paper already has."
    )


def word_note() -> str:
    """The Word view's note, for new text: the Markdown Sciribe turns into its own
    headings, lists and formatting."""
    forms = [f"{s.purpose}: {s.word}" for s in structures() if s.available and s.word]
    return (
        "Write the new text with only this Markdown, which Sciribe turns into the "
        "paper's own formatting: " + "; ".join(forms) + ". No other Markdown. " + _not_yet()
    )


def _not_yet() -> str:
    missing = [s.purpose for s in structures() if not s.available]
    if not missing:
        return ""
    return f"Sciribe can't show {_listed(missing)} yet: do not add any."


def _listed(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " or " + items[-1]


def not_available(original: str, result: str, view: str) -> list[str]:
    """What a reply adds that Sciribe can't show yet ("images come with Phase 5"):
    more of it than the original text had. `view`: "word" or "latex"."""
    problems = []
    for s in structures():
        pattern = (s.find or {}).get(view)
        if pattern and len(pattern.findall(result)) > len(pattern.findall(original)):
            problems.append(s.refusal)
    return problems


_CITE = re.compile(
    r"\\(cite[a-zA-Z]*|ref|eqref|autoref|cref|Cref|pageref|nameref|vref|label)\*?\s*(?:\[[^\]]*\]\s*)*\{([^}]*)\}"
)


def _keys(text: str) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {"cite": set(), "ref": set(), "label": set()}
    for command, keys in _CITE.findall(text):
        kind = "label" if command == "label" else "cite" if command.startswith("cite") else "ref"
        found[kind].update(k.strip() for k in keys.split(",") if k.strip())
    return found


def unknown_keys(result: str, paper: str) -> list[str]:
    """Citation and reference keys in a reply that the paper doesn't have: an invented
    \\cite key cites nothing (until references come in Phase 4), and \\ref may only
    point to a label in the paper or in the reply."""
    mine, known = _keys(result), _keys(paper)
    problems = []
    cites = sorted(mine["cite"] - known["cite"])
    if cites:
        problems.append(tx("ai.unknown_citation_keys", cites=", ".join(cites)))
    refs = sorted(mine["ref"] - known["label"] - mine["label"])
    if refs:
        problems.append(tx("ai.unknown_reference_keys", refs=", ".join(refs)))
    return problems
