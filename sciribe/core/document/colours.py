"""The fixed text colour and highlight palettes (PLAN.md §2.2.1).

Names are stored in the document; the hex values are used by the Word view,
the LaTeX output and later the .docx export. Highlights avoid the green and
red of pending tracked changes.
"""

from __future__ import annotations

from sciribe.core.text import tx

# name -> (label, hex)
TEXT_COLOURS: dict[str, tuple[str, str]] = {
    "blue": (tx("colour.text.blue"), "1F5FBF"),
    "red": (tx("colour.text.red"), "C0262D"),
    "green": (tx("colour.text.green"), "1E7B34"),
    "orange": (tx("colour.text.orange"), "C45A00"),
    "purple": (tx("colour.text.purple"), "7B3FA0"),
    "grey": (tx("colour.text.grey"), "6B7280"),
}

HIGHLIGHTS: dict[str, tuple[str, str]] = {
    "yellow": (tx("colour.highlight.yellow"), "FFF2A8"),
    "blue": (tx("colour.highlight.blue"), "CFE6FF"),
    "pink": (tx("colour.highlight.pink"), "FFD6E8"),
    "grey": (tx("colour.highlight.grey"), "E3E5E8"),
}


def latex_colour_name(kind: str, name: str) -> str:
    """The xcolor name used in the LaTeX, e.g. scTextBlue or scHlYellow."""
    prefix = "scText" if kind == "text" else "scHl"
    return prefix + name.capitalize()


def palette_json() -> dict:
    """The palettes as the Word view needs them."""

    def entries(palette: dict[str, tuple[str, str]]) -> list[dict]:
        return [{"name": n, "label": label, "hex": "#" + h} for n, (label, h) in palette.items()]

    return {"text": entries(TEXT_COLOURS), "highlight": entries(HIGHLIGHTS)}
