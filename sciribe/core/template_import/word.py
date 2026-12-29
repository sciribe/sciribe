"""A Word template or paper read (step 7j): .docx or .dotx, both a zip of XML. The page
(size, margins, columns), the body's font, size, spacing and alignment and the headings'
alignment are read exactly from its section and styles; the text shows how captions,
headings and the opening's labels are written."""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from sciribe.core.text import tx

from .extracted import Extracted, FileProblem, words
from .text_facts import text_facts

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TWIPS_PER_MM = 1440 / 25.4
# A Word font's name and the one the template dialog offers.
WORD_FONTS = {
    "times new roman": "Times",
    "times": "Times",
    "palatino linotype": "Palatino",
    "palatino": "Palatino",
    "book antiqua": "Palatino",
    "arial": "Helvetica",
    "helvetica": "Helvetica",
    "latin modern roman": "Latin Modern",
    "cmu serif": "Latin Modern",
}
ALIGNS = {"both": "justify", "left": "left", "start": "left", "center": "center", "right": "right"}


def read_word(path: Path) -> Extracted:
    found = Extracted("word", path.name)
    try:
        with zipfile.ZipFile(path) as zf:
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                raise FileProblem(tx("template_import.not_a_word_document"))
            document = ET.fromstring(zf.read("word/document.xml"))
            styles = (
                ET.fromstring(zf.read("word/styles.xml")) if "word/styles.xml" in names else None
            )
            extra = [
                ET.fromstring(zf.read(n))
                for n in sorted(names)
                if re.fullmatch(r"word/(header|footer)\d*\.xml", n)
            ]
    except (zipfile.BadZipFile, ET.ParseError, KeyError) as exc:
        raise FileProblem(tx("template_import.the_word_file_is_damaged")) from exc
    values = found.values
    section = document.find(f".//{W}body/{W}sectPr")
    if section is None:
        sections = document.findall(f".//{W}sectPr")
        section = sections[-1] if sections else None
    if section is not None:
        size = section.find(f"{W}pgSz")
        if size is not None:
            width = _int(size.get(f"{W}w"))
            if width:
                values["paper"] = (
                    "A4"
                    if abs(width - 11906) < 200
                    else "Letter"
                    if abs(width - 12240) < 200
                    else None
                )
                if values["paper"] is None:
                    values.pop("paper")
        margins = section.find(f"{W}pgMar")
        if margins is not None:
            for side in ("top", "bottom", "left", "right"):
                twips = _int(margins.get(f"{W}{side}"))
                if twips:
                    values[f"margin_{side}"] = round(twips / TWIPS_PER_MM, 1)
        cols = section.find(f"{W}cols")
        if cols is not None:
            num = _int(cols.get(f"{W}num")) or 1
            values["columns"] = 2 if num >= 2 else 1
            space = _int(cols.get(f"{W}space"))
            if num >= 2 and space:
                values["column_gap"] = round(space / TWIPS_PER_MM, 1)
    # A two-column paper often starts with a one-column section (the title).
    if any(_int(c.get(f"{W}num")) >= 2 for c in document.iter(f"{W}cols")):
        values["columns"] = 2
    if styles is not None:
        _read_styles(styles, values)
    paragraphs = ["".join(t.text or "" for t in p.iter(f"{W}t")) for p in document.iter(f"{W}p")]
    text = "\n".join(paragraphs)
    shown, base, venue = text_facts(text)
    for key, value in shown.items():
        values.setdefault(key, value)
    found.base = base
    found.venue = venue
    head = "\n".join("".join(t.text or "" for t in x.iter(f"{W}t")) for x in extra)
    if not found.venue:
        _, _, found.venue = text_facts(head)
    found.text = words(head + "\n\n" + text)
    return found


def _int(value: str | None) -> int:
    try:
        return int(float(value or 0))
    except ValueError:
        return 0


def _read_styles(styles: ET.Element, values: dict) -> None:
    """The defaults and the Normal style: font, size, spacing, alignment; the headings'
    alignment."""
    defaults = styles.find(f"{W}docDefaults")
    font = size = None
    if defaults is not None:
        font, size = _run_props(defaults.find(f".//{W}rPr"))
    by_id = {s.get(f"{W}styleId"): s for s in styles.findall(f"{W}style")}
    normal = by_id.get("Normal")
    normal = (
        normal
        if normal is not None
        else next(
            (
                s
                for s in by_id.values()
                if s.get(f"{W}default") == "1" and s.get(f"{W}type") == "paragraph"
            ),
            None,
        )
    )
    if normal is not None:
        f, z = _run_props(normal.find(f"{W}rPr"))
        font, size = f or font, z or size
        ppr = normal.find(f"{W}pPr")
        if ppr is not None:
            jc = ppr.find(f"{W}jc")
            if jc is not None and ALIGNS.get(jc.get(f"{W}val", "")) in ("justify", "left"):
                values["body_align"] = ALIGNS[jc.get(f"{W}val")]
            spacing = ppr.find(f"{W}spacing")
            if spacing is not None and spacing.get(f"{W}lineRule", "auto") == "auto":
                line = _int(spacing.get(f"{W}line"))
                if line:
                    values["line_stretch"] = min(
                        (1.0, 1.15, 1.5, 2.0), key=lambda x: abs(x - line / 240)
                    )
    if font and font.lower() in WORD_FONTS:
        values["font"] = WORD_FONTS[font.lower()]
    if size:
        values["size_pt"] = round(size)
    for level in (1, 2, 3):
        style = by_id.get(f"Heading{level}")
        style = style if style is not None else by_id.get(f"heading{level}")
        jc = style.find(f"{W}pPr/{W}jc") if style is not None else None
        if jc is not None and ALIGNS.get(jc.get(f"{W}val", "")) in ("left", "center", "right"):
            values[f"align_h{level}"] = ALIGNS[jc.get(f"{W}val")]


def _run_props(rpr: ET.Element | None) -> tuple[str | None, float | None]:
    if rpr is None:
        return None, None
    fonts = rpr.find(f"{W}rFonts")
    font = fonts.get(f"{W}ascii") or fonts.get(f"{W}hAnsi") if fonts is not None else None
    sz = rpr.find(f"{W}sz")
    size = _int(sz.get(f"{W}val")) / 2 if sz is not None else None
    return font, size or None
