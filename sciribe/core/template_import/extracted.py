"""What a file gave (steps 7h–7l), and the template made from it: a template of the
user's own (TemplateLibrary's {key, name, category, base, values}) with what the file
brings besides values: a LaTeX class and its files, its own .bst, the values guessed."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sciribe.core.latex.templates import TEMPLATES, Template, clean_values, get_template
from sciribe.core.text import tx

# The files read, by kind; a paper (step 7l) is read the same way.
LATEX_SUFFIXES = (".zip", ".cls", ".tex")
WORD_SUFFIXES = (".docx", ".dotx")
PDF_SUFFIXES = (".pdf",)
TEMPLATE_SUFFIXES = (*LATEX_SUFFIXES, *WORD_SUFFIXES, *PDF_SUFFIXES)
PAPER_SUFFIXES = (".zip", ".tex", ".docx", ".pdf")
# Larger files are refused: a template is small (a publisher's zip with fonts is not).
MOST_BYTES = 40 * 1024 * 1024


class FileProblem(ValueError):
    """Why a file can't be read as a template, worded for the user."""


@dataclass
class Extracted:
    kind: str  # "latex", "word" or "pdf"
    source: str  # the file's name
    values: dict[str, Any] = field(default_factory=dict)
    # Values guessed (from a PDF's layout, or by the AI, step 7i): marked ✦ until the
    # user confirms them in the template dialog.
    guessed: set[str] = field(default_factory=set)
    base: str = ""  # the closest built-in template
    name: str = ""  # the template's own name, if the file gives one
    venue: str = ""  # the journal or conference, if found
    # The LaTeX class and what comes with it (step 7h): {"class", "options", "preamble",
    # "files" {name: text}, "binary" {name: base64}, "bst", "measured", "compiler"}.
    latex: dict[str, Any] | None = None
    # The citation style: a CSL key Sciribe has, and a .bst of the file's own.
    csl_style: str = ""
    # Text for the AI to read (the guidelines, the template's instructions), and what
    # was found or left out, shown before saving.
    text: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def base_template(self) -> Template:
        return get_template(self.base)


def extract(path: Path, *, paper: bool = False) -> Extracted:
    """Read a template (or, `paper`, a paper) from a file; raises FileProblem."""
    suffix = path.suffix.lower()
    allowed = PAPER_SUFFIXES if paper else TEMPLATE_SUFFIXES
    if suffix not in allowed:
        raise FileProblem(
            tx(
                "template_import.sciribe_reads_files_not",
                allowed=", ".join(allowed),
                this=suffix or "this",
            )
        )
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise FileProblem(tx("template_import.the_file_could_not_be")) from exc
    if size > MOST_BYTES:
        raise FileProblem(tx("template_import.the_file_is_larger_than"))
    if suffix in LATEX_SUFFIXES:
        from .latex import read_latex

        found = read_latex(path)
    elif suffix in WORD_SUFFIXES:
        from .word import read_word

        found = read_word(path)
    else:
        from .pdf import read_pdf

        found = read_pdf(path)
    if not found.base:
        found.base = closest_builtin(found)
    found.values = clean_values(found.base_template, found.values)
    found.guessed &= set(found.values)
    return found


def closest_builtin(found: Extracted) -> str:
    """The built-in a file's template is closest to: the one on the same class, else a
    General article in its paper and columns."""
    cls = (found.latex or {}).get("class", "")
    # LaTeX's own classes say nothing of the venue: Sciribe's look-alikes are made on
    # article too (Springer Nature-style), so they aren't matched by it.
    standard = cls in ("article", "report", "book", "extarticle", "scrartcl", "amsart")
    for t in TEMPLATES.values():
        if cls and not standard and t.class_name == cls and t.category != "General":
            return t.key
    paper = found.values.get("paper", "Letter")
    columns = found.values.get("columns", 1)
    name = "article-two-columns" if columns == 2 else "article-one-column"
    return f"{name}-{'a4' if paper == 'A4' else 'letter'}"


def template_name(found: Extracted) -> str:
    """The naming chain (PLAN.md §7.1): the template's own name, else the journal or
    conference found, else *Custom template*."""
    for name in (found.name, found.venue):
        name = " ".join((name or "").split())
        if name:
            return name[:80]
    return "Custom template"


def template_data(
    found: Extracted, name: str, category: str, values: dict[str, Any] | None = None
) -> dict[str, Any]:
    """The template to save (TemplateLibrary.save's fields and the extras): the values
    as the user left them in the review, those still guessed marked."""
    given = dict(values if values is not None else found.values)
    # The abstract's words and the keywords are the opening fields' limits.
    limits = {k: given.pop(k) for k in ("abstract_words", "max_keywords") if given.get(k)}
    chosen = clean_values(found.base_template, given)
    extra: dict[str, Any] = {
        "source": found.source,
        "guessed": sorted(k for k in found.guessed if k in chosen or k in limits),
    }
    if limits:
        extra["limits"] = limits
    if found.venue:
        extra["venue"] = found.venue
    if found.latex:
        extra["latex"] = found.latex
    if found.csl_style:
        extra["csl_style"] = found.csl_style
    return {"name": name, "category": category, "base": found.base, "values": chosen, **extra}


def words(text: str, most: int = 6000) -> str:
    """Text cut to about `most` characters, on a word."""
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + " …"
