"""A LaTeX template's layout measured by compiling (step 7h): the paper, the text's
width, the margins, the columns, the size and the font, exactly as its class sets them.
Tectonic first; latexmk, when installed, for a class Tectonic can't compile."""

from __future__ import annotations

import asyncio
import base64
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

from sciribe.core.latex.compilers.base import TIME_LIMIT, CompileResult

PT_PER_MM = 72.27 / 25.4
# \paperwidth of each paper Sciribe offers, in TeX points.
PAPER_WIDTHS = {"Letter": 614.295, "A4": 597.50787}
# A font's name as \fontname gives it (a file or a family), and the name users know.
FONT_NAMES = (
    (("termes", "ptm", "times", "nimbusrom", "stix"), "Times"),
    (("pagella", "ppl", "palatino", "palladio"), "Palatino"),
    (("heros", "phv", "helvet", "nimbussan", "arial"), "Helvetica"),
    (("lmr", "lmroman", "cmr", "latinmodern", "computer modern"), "Latin Modern"),
    (("libertine", "linlibertine", "linux libertine"), "Libertine"),
    (("charter", "bch", "xcharter"), "Charter"),
)
_PROBES = (
    ("pw", r"\the\paperwidth"),
    ("ph", r"\the\paperheight"),
    ("tw", r"\the\textwidth"),
    ("th", r"\the\textheight"),
    ("cs", r"\the\columnsep"),
    ("hoff", r"\the\hoffset"),
    ("odd", r"\the\oddsidemargin"),
    ("voff", r"\the\voffset"),
    ("top", r"\the\topmargin"),
    ("hh", r"\the\headheight"),
    ("hs", r"\the\headsep"),
    ("size", r"\f@size"),
    ("two", r"\if@twocolumn 1\else 0\fi"),
    ("abs", r"\ifcsname abstract\endcsname 1\else 0\fi"),
    ("kw", r"\ifcsname keywords\endcsname 1\else 0\fi"),
    ("font", r"\fontname\font"),
)
# Each value on a line of its own in the log, as "SCM key=value".
PROBE = (
    "\\makeatletter\n"
    + "".join(f"\\typeout{{SCM {k}={v}}}\n" for k, v in _PROBES)
    + "\\makeatother\n"
)


def class_preamble(latex: dict[str, Any]) -> str:
    """The class line with the sample's own options, and the template's preamble."""
    options = ",".join(latex.get("all_options") or latex.get("options") or [])
    line = (
        f"\\documentclass[{options}]{{{latex['class']}}}"
        if options
        else f"\\documentclass{{{latex['class']}}}"
    )
    preamble = latex.get("preamble") or ""
    if latex["class"].rsplit("/", 1)[-1].lower().startswith("frontiersin"):
        # Frontiers' header and title need what its sample defines; uploaded without one
        # they are empty here (the paper's come from Sciribe's authors).
        preamble = (
            "\\ifdefined\\XeTeXrevision\\usepackage[T1]{fontenc}\\fi\n"
            + "".join(
                f"\\providecommand{{\\{n}}}{{}}"
                for n in ("firstAuthorLast", "Authors", "Address", "corrAuthor", "corrEmail")
            )
            + "\n"
            + preamble
        )
    return line + "\n" + preamble


def probe_source(preamble: str) -> str:
    """A document with the template's preamble that prints its layout in the log."""
    return preamble.rstrip("\n") + "\n\\begin{document}\n" + PROBE + "x\n\\end{document}\n"


def latex_files(latex: dict[str, Any]) -> dict[str, str | bytes]:
    """The class's files, written beside the paper's LaTeX when it is compiled."""
    from sciribe.core.template_import.latex import without_missing_pictures

    # A picture the class names that the template hasn't is left out (also for
    # templates saved before this was done at the upload).
    texts, _ = without_missing_pictures(
        dict(latex.get("files") or {}), set(latex.get("binary") or {})
    )
    files: dict[str, str | bytes] = dict(texts)
    for name, text in list(files.items()):
        # BibTeX finds a style only beside the paper (Springer Nature's bst/ folder).
        base = name.rsplit("/", 1)[-1]
        if name.endswith(".bst") and "/" in name and base not in files:
            files[base] = text
    for name, data in (latex.get("binary") or {}).items():
        try:
            files[name] = base64.b64decode(data)
        except ValueError:
            continue
    return files


def title_two_columns(latex: dict[str, Any]) -> bool:
    """The class turns to two columns at its title (\\twocolumn[…] in its own file, as
    Elsevier's cas-dc does), which the probe, before the title, doesn't see."""
    text = (latex.get("files") or {}).get(f"{latex.get('class', '')}.cls", "")
    code = "\n".join(line.split("%", 1)[0] for line in text.splitlines())
    return bool(re.search(r"\\twocolumn\s*\[", code))


def read_probe(log: str) -> dict[str, Any] | None:
    """The layout from the probe's line in the log; None when it isn't there."""
    raw = dict(re.findall(r"^SCM (\w+)=(.*)$", log, re.M))
    if "pw" not in raw:
        return None

    def pt(key: str) -> float:
        return float(raw.get(key, "0pt").replace("pt", "") or 0)

    pw, ph, tw, th = pt("pw"), pt("ph"), pt("tw"), pt("th")
    left = 72.27 + pt("hoff") + pt("odd")
    top = 72.27 + pt("voff") + pt("top") + pt("hh") + pt("hs")
    paper = min(PAPER_WIDTHS, key=lambda p: abs(PAPER_WIDTHS[p] - pw))
    if abs(PAPER_WIDTHS[paper] - pw) > 3:
        paper = ""
    size = round(float(raw.get("size", "10") or 10))
    font_raw = raw.get("font", "").strip().strip('"[]').lower()
    font = next((name for keys, name in FONT_NAMES if any(k in font_raw for k in keys)), "")
    return {
        "paper": paper,
        "paper_mm": [round(pw / PT_PER_MM, 1), round(ph / PT_PER_MM, 1)],
        "size_pt": size,
        "columns": 2 if raw.get("two", "0").strip() == "1" else 1,
        "text_width_pt": round(tw, 2),
        "column_sep_pt": round(pt("cs"), 2),
        "margins": [
            round(top / PT_PER_MM, 1),
            round((ph - top - th) / PT_PER_MM, 1),
            round(left / PT_PER_MM, 1),
            round((pw - left - tw) / PT_PER_MM, 1),
        ],
        "font": font,
        "font_raw": font_raw[:80],
        "abstract": raw.get("abs", "1").strip() == "1",
        "keywords": raw.get("kw", "0").strip() == "1",
    }


def latexmk_path() -> str:
    return shutil.which("latexmk") or ""


async def measure(
    latex: dict[str, Any], preamble: str, tectonic: str = ""
) -> tuple[dict | None, str, CompileResult]:
    """Compile the probe with Tectonic, then with latexmk if Tectonic fails and latexmk
    is installed: the layout, the compiler that worked ("" none) and the last result."""
    from sciribe.core.latex.compilers import COMPILERS

    files = latex_files(latex)
    result: CompileResult | None = None
    # The sample's set-up commands only if the class needs them (OUP's \\journaltitle).
    setup = latex.get("setup") or ""
    tries = [(key, False) for key in ("tectonic", "latexmk")]
    if setup:
        tries = [t for key in ("tectonic", "latexmk") for t in ((key, False), (key, True))]
    for key, with_setup in tries:
        source = probe_source(preamble + (f"\n{setup}\n" if with_setup else ""))
        if key == "latexmk" and not latexmk_path():
            break
        with tempfile.TemporaryDirectory(prefix="sciribe-measure-") as folder:
            program = tectonic if key == "tectonic" else ""
            try:
                result = await asyncio.wait_for(
                    COMPILERS.get(key).compile(source, Path(folder), program=program, files=files),
                    TIME_LIMIT,
                )
            except Exception as exc:  # noqa: BLE001 - reported as the compile's problem
                from sciribe.core.latex.compilers.base import CompileError

                result = CompileResult(False, None, 0.0, [CompileError(str(exc))], "")
                continue
            layout = read_probe(result.log)
            if result.ok and layout:
                if with_setup:
                    layout["setup"] = True
                if layout["columns"] == 1 and title_two_columns(latex):
                    layout["columns"] = 2
                    layout["title_columns"] = True
                return layout, key, result
    assert result is not None
    return None, "", result


def apply_measured(found: Any, layout: dict[str, Any] | None, compiler: str) -> None:
    """What the measuring found, kept with the template (step 7h): its layout, the
    compiler that worked; a \\keywords the class doesn't define left to Sciribe; the
    closest General template by the measured paper and columns."""
    from .extracted import closest_builtin

    latex = found.latex
    latex["compiler"] = compiler or "tectonic"
    if not layout:
        return
    latex["measured"] = layout
    if latex.get("keywords") == ["command", "keywords"] and not layout.get("keywords"):
        latex.pop("keywords")
    if found.base.startswith(("article-", "document-", "preprint-", "report-")) or not found.base:
        found.values.setdefault("paper", layout.get("paper") or "Letter")
        found.values.setdefault("columns", layout.get("columns", 1))
        found.base = closest_builtin(found)
    from sciribe.core.latex.templates import clean_values

    # What the closest template has already isn't repeated as a value.
    found.values = clean_values(found.base_template, found.values)
