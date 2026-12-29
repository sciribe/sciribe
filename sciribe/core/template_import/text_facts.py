"""What a template's or paper's text shows of its look (steps 7j–7l): how headings,
captions and the opening's labels are written, the closest built-in by the words a
publisher's template uses, and the journal or conference named."""

from __future__ import annotations

import re
from typing import Any

ROMAN = r"(?:X{0,3})(?:IX|IV|V?I{0,3})"
# Words a publisher's template or paper uses, and the built-in it is closest to.
FAMILIES = (
    (("IEEE Transactions", "IEEE Journal"), "ieee-journal"),
    (("Index Terms", "IEEE", "IEEEtran"), "ieee-conference"),
    (("CCS Concepts", "ACM Reference Format", "Association for Computing Machinery"), ""),
    (("Lecture Notes in Computer Science", "LNCS", "Springer Nature Switzerland"), "springer-lncs"),
    (("Elsevier", "Preprint submitted to"), "elsevier"),
    (("MDPI", "Basel, Switzerland"), "mdpi-style"),
    (("Springer Nature", "Springer"), "springer-nature-style"),
)
VENUE_PATTERNS = (
    r"(IEEE Transactions on [A-Z][A-Za-z ,&-]{3,80})",
    r"(Proceedings of the [A-Z][A-Za-z0-9 ,&'-]{3,120})",
    r"((?:International |European |Annual )?(?:Conference|Symposium|Workshop) on "
    r"[A-Z][A-Za-z ,&-]{3,100})",
    r"(Journal of [A-Z][A-Za-z ,&-]{3,80})",
    r"(Communications of the ACM)",
    r"(IEEE Computer)\b",
)


def text_facts(text: str) -> tuple[dict[str, Any], str, str]:
    """Values the text shows, the closest built-in ("" none) and the venue ("" none)."""
    values: dict[str, Any] = {}
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in lines[:400]:
        if re.match(rf"^{ROMAN}\.\s+[A-Z][A-Z ]{{3,}}$", line) and len(line) < 60:
            values.setdefault("section_numbers", "roman")
        elif re.match(r"^\d\.?\s+[A-Z][a-z]", line) and len(line) < 60:
            values.setdefault("section_numbers", "arabic")
        m = re.match(rf"^(TABLE|Table)\s+({ROMAN}|\d+)\s*([.:])?\s*(.*)$", line)
        if m and m.group(2):
            values.setdefault("table_name", m.group(1))
            values.setdefault(
                "table_numbers",
                "roman"
                if re.fullmatch(ROMAN, m.group(2)) and not m.group(2).isdigit()
                else "arabic",
            )
            if not m.group(4):
                values.setdefault("table_separator", "\n")
            elif m.group(3):
                values.setdefault("table_separator", m.group(3) + " ")
        m = re.match(r"^(Fig\.|Figure)\s*(\d+)\s*([.:])\s", line)
        if m:
            values.setdefault("figure_separator", m.group(3) + " ")
        m = re.match(r"^(Abstract|ABSTRACT)\s*([—–:.-])?\s*(.*)$", line)
        if m:
            if m.group(3) and m.group(2):
                values.setdefault("label_abstract", "run-in")
            elif not m.group(3):
                values.setdefault("label_abstract", "heading")
        m = re.match(r"^(Index Terms|Keywords|Key words|KEYWORDS)\s*([—–:.-])", line)
        if m:
            values.setdefault(
                "keywords_name", m.group(1).title() if m.group(1).isupper() else m.group(1)
            )
            values.setdefault("label_keywords", "run-in")
    base = ""
    for words, key in FAMILIES:
        if any(w in text for w in words):
            base = key or ("acm-journal" if "Journal" in text[:3000] else "acm-conference")
            break
    venue = ""
    for pattern in VENUE_PATTERNS:
        m = re.search(pattern, text)
        if m:
            venue = " ".join(m.group(1).split()).rstrip(" ,")
            break
    return values, base, venue
