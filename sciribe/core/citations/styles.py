"""The CSL styles and locales citations are drawn with in the editor (PLAN.md §3, steps
1b and 6a), from sciribe/defaults/csl: the styles offered (styles.yaml) and a locale for
each language a paper can be in. Styles and locales come from the Citation Style
Language project (CC BY-SA 3.0); more styles, searched and downloaded (step 6b-1), are
kept in the settings folder (more_styles.py) and offered under Added."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache
from importlib import resources

import yaml

from sciribe.core.citations.more_styles import NAME, styles_dir, title_of

FALLBACK = "apa"


def _read(name: str) -> str:
    return resources.files("sciribe.defaults").joinpath("csl", name).read_text("utf-8")


def _added(key: str) -> str:
    """An added style's CSL ("" when there is none)."""
    if not NAME.fullmatch(key):
        return ""
    try:
        return (styles_dir() / f"{key}.csl").read_text("utf-8")
    except (FileNotFoundError, OSError, UnicodeDecodeError):
        return ""


@cache
def style_xml(key: str) -> str:
    """A style's CSL by its file name (ieee, apa), bundled or added; APA 7 when there is
    no such file."""
    if key in _bundled():
        return _read(f"{key}.csl")
    return _added(key) or _read(f"{FALLBACK}.csl")


def forget() -> None:
    """The styles read again (one was added)."""
    style_xml.cache_clear()
    styles.cache_clear()


@dataclass(frozen=True)
class Style:
    key: str  # its file name
    name: str  # as the dropdown shows it
    kind: str  # "author-date", "numeric" or "note" (CSL's citation-format; MLA's "author"
    # counts as author-date)
    superscript: bool = False
    added: bool = False  # downloaded (More styles…), not bundled

    @property
    def supported(self) -> bool:
        """Note styles (each citation a footnote) come later (PLAN.md §3)."""
        return self.kind != "note"


KINDS = ("author-date", "numeric", "note")


@cache
def _bundled() -> dict[str, str]:
    return {str(k): str(v) for k, v in yaml.safe_load(_read("styles.yaml"))["styles"].items()}


def _style(key: str, name: str, xml: str, added: bool = False) -> Style:
    kind = re.search(r'citation-format="([a-z-]+)"', xml)
    kind = kind.group(1) if kind else "author-date"
    kind = "author-date" if kind in ("author", "label") else kind
    superscript = bool(re.search(r'vertical-align="sup"', xml.split("<citation", 1)[-1]))
    return Style(key, name, kind, superscript, added)


@cache
def styles() -> dict[str, Style]:
    """The styles offered: the bundled ones grouped by kind (author-date, numbered,
    footnote), each kind in the order styles.yaml gives; then the added ones, by name."""
    found = [_style(key, name, _read(f"{key}.csl")) for key, name in _bundled().items()]
    found.sort(key=lambda st: KINDS.index(st.kind) if st.kind in KINDS else len(KINDS))
    added = []
    folder = styles_dir()
    for path in sorted(folder.glob("*.csl")) if folder.is_dir() else []:
        key = path.stem
        if key in _bundled() or not (xml := _added(key)):
            continue
        added.append(_style(key, title_of(xml) or key, xml, added=True))
    added.sort(key=lambda st: st.name.lower())
    return {st.key: st for st in found + added}


def style_name(key: str) -> str:
    """A style's name as the dropdown shows it (its key when it is not one offered)."""
    style = styles().get(key)
    return style.name if style else key


def paper_style(chosen: str, template_style: str) -> str:
    """The style a paper is drawn in: its own choice, else its template's (PLAN.md §3:
    the template suggests it); APA 7 when neither is one offered."""
    for key in (chosen, template_style):
        if key in styles() and styles()[key].supported:
            return key
    return FALLBACK


@cache
def locale_xml(language: str = "en-US") -> str:
    """The CSL locale for the paper's language (its wording: "et al.", "and"…); US
    English for one without."""
    try:
        return _read(f"locales-{language}.xml")
    except (FileNotFoundError, OSError):
        return _read("locales-en-US.xml")


def with_etal(xml: str, most: int | None) -> str:
    """The style with the paper's et al. rule (Phase 7 step 7a-2a): lists of more than
    `most` names cut to the first and "et al.", in the references and the citations;
    the style as it is when the paper sets none."""
    if not most:
        return xml
    xml = re.sub(r'et-al-min="\d+"', f'et-al-min="{most + 1}"', xml)
    xml = re.sub(r'et-al-use-first="\d+"', 'et-al-use-first="1"', xml)
    xml = re.sub(r'\s*et-al-use-last="[^"]*"', "", xml)
    return re.sub(
        r"<bibliography(?![^>]*et-al-min)",
        f'<bibliography et-al-min="{most + 1}" et-al-use-first="1"',
        xml,
        count=1,
    )


def citation_setup(
    key: str,
    references: list[dict],
    name: str = "",
    heading: str = "",
    refname: str = "refname",
    bst: str = "plain",
    language: str = "en-US",
    etal_after: int | None = None,
) -> dict:
    """What the editor draws the chips and the References section from: the style, the
    locale, the references as CSL-JSON (without the BibTeX each keeps), the section's
    name and the heading it is added with (the last one used)."""
    return {
        "key": key,
        "name": name,
        "heading": heading or name,
        "refname": refname,  # the LaTeX macro naming the section
        "bst": bst,  # the BibTeX style it is written with
        "xml": with_etal(style_xml(key), etal_after),
        "locale": locale_xml(language),
        "lang": language,
        "superscript": bool(styles().get(key) and styles()[key].superscript),
        "references": [{k: v for k, v in r.items() if k != "custom"} for r in references],
    }
