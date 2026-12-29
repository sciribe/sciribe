"""Fix with AI (PLAN.md Phase 9 step 9d): a LaTeX block that breaks the preview, mended
with TeX's message. Offered as a tracked change only when the paper then compiles; the
prompt is defaults/prompts/fix_latex.yaml."""

from __future__ import annotations

import re
from collections import Counter

from sciribe.core.latex.check import without_fence
from sciribe.core.text import tx

from .base import PromptAction

# The model's answer when only a package would fix the block.
NEEDS_PACKAGE = re.compile(r"^\s*NEEDS PACKAGE:\s*([A-Za-z0-9_\-]+)", re.M)


def clean_result(text: str, original: str) -> str:
    return without_fence(text.strip()).strip("\n")


def needed_package(answer: str) -> str:
    m = NEEDS_PACKAGE.search(answer)
    return m.group(1) if m else ""


def _numbers(text: str) -> list[str]:
    return sorted(re.findall(r"\d+(?:[.,]\d+)?", text))


def _words(text: str) -> list[str]:
    plain = re.sub(r"\\[A-Za-z]+", " ", text)
    return re.findall(r"[A-Za-z]{3,}", plain)


def fix_note(before: str, after: str) -> str:
    """What the fix changes besides the broken part, said on its notice (step 9d's
    guard): numbers changed, text removed."""
    notes = []
    old, new = _numbers(before), _numbers(after)
    gone_n, added_n = Counter(old) - Counter(new), Counter(new) - Counter(old)
    changed = max(sum(gone_n.values()), sum(added_n.values()))
    if changed:
        notes.append(f"{changed} number{'s' if changed > 1 else ''}")
    kept = list(_words(after))
    gone = 0
    for word in _words(before):
        if word in kept:
            kept.remove(word)
        else:
            gone += 1
    if gone:
        notes.append(f"{gone} word{'s' if gone > 1 else ''} removed")
    if not notes:
        return ""
    one = len(notes) == 1 and (notes[0].startswith("1 number") or notes[0].startswith("1 word"))
    return tx(
        "actions.it_also_changes_check", notes=" and ".join(notes), them="it" if one else "them"
    )


ACTION = PromptAction("fix_latex", "Fix with AI", clean_result)
