"""A template made from a LaTeX file, tried with a sample paper (PLAN.md §12.1.171).

Sciribe writes a paper's opening (title, authors, abstract, keywords) in forms its
built-in templates know; a publisher's class may take them in a form of its own. The
sample paper is compiled with the class in the usual form, then simpler ones, and the
first that compiles is kept with the template (latex["form"]). None compiling is told
at the upload, not later as an error in the preview.
"""

from __future__ import annotations

import asyncio
import re
import tempfile
from pathlib import Path
from typing import Any

from sciribe.core.document.model import Affiliation, Author, Block, Document, Span
from sciribe.core.latex.compilers.base import TIME_LIMIT
from sciribe.core.latex.parser import parse_chunk, split_chunks
from sciribe.core.text import tx

# The forms tried, in order: as the template is (an empty form), then the abstract and
# keywords before \maketitle, Sciribe's own keywords, an \author for each name,
# Elsevier's authors, names only.
FORMS: tuple[dict[str, str], ...] = (
    {},
    {"opening": "before"},
    {"keywords": "own"},
    {"opening": "before", "keywords": "own"},
    {"authors": "separate"},
    {"authors": "separate", "opening": "before"},
    {"authors": "separate", "opening": "before", "keywords": "own"},
    {"authors": "separate", "opening": "before", "maketitle": "none"},
    {"authors": "elsevier"},
    {"authors": "elsevier", "opening": "before"},
    {"authors": "names", "opening": "before", "keywords": "own"},
)
REFERENCE = {
    "id": "sample2020",
    "type": "article-journal",
    "title": "A sample reference",
    "author": [{"family": "Sample", "given": "Ada"}],
    "issued": {"date-parts": [[2020]]},
    "container-title": "Journal of Samples",
    "volume": "1",
    "page": "1-10",
}


# The body after the opening, as the LaTeX view reads it.
BODY = r"""\section{Introduction}

Text with a citation \cite{sample2020}, \emph{emphasis} and $x^2$.

\begin{itemize}
\item One
\item Two
\end{itemize}

\begin{equation}
E = mc^2
\end{equation}

\begin{table}[t]
\centering
\caption{A table}
\begin{tabular}{ll}
\toprule
A & B \\
\midrule
1 & 2 \\
\bottomrule
\end{tabular}
\end{table}
"""


def sample_paper(data: dict[str, Any]) -> Document:
    """A short paper with each part a template writes: the opening, a heading, a
    citation, a list, an equation and a table."""
    places = [
        Affiliation("a1", "Department of Testing", "University of Samples", "Oslo", "Norway"),
        Affiliation("a2", "", "Institute of Examples", "Bergen", "Norway"),
    ]
    authors = [
        Author("Ada Sample", email="ada@example.org", affiliations=["a1"]),
        Author("Bo Example", email="bo@example.org", affiliations=["a1", "a2"]),
    ]
    blocks = [
        Block("title", [Span("A sample paper")]),
        Block("authors", authors=authors, affiliations=places),
        Block("abstract", paragraphs=[[Span("The abstract of the sample paper.")]]),
        Block("keywords", keywords=["testing", "samples"]),
        *(parse_chunk(chunk) for chunk in split_chunks(BODY)),
    ]
    return Document(
        template=str(data.get("key") or "user-trial"),
        template_custom=data,
        blocks=blocks,
        references=[REFERENCE],
    )


async def trial(
    data: dict[str, Any], tectonic: str = "", log: list[tuple[dict, str]] | None = None
) -> tuple[dict[str, str] | None, str]:
    """The first form the sample paper compiles in ({} as it is), and the first error
    when none does ("" when one did). `data` is the template as the library keeps it."""
    from sciribe.core.latex.compilers import COMPILERS
    from sciribe.services.document import DocumentService

    first = ""
    latex = data["latex"]
    for form in FORMS:
        latex["form"] = dict(form)
        try:
            service = DocumentService(sample_paper(data))
            source = service.preview_source()
            files = service.compile_files()
        except Exception as exc:  # noqa: BLE001 - a form Sciribe can't write is skipped
            first = first or str(exc)
            continue
        compiler = COMPILERS.get(service.template.compiler)
        with tempfile.TemporaryDirectory(prefix="sciribe-trial-") as folder:
            program = tectonic if service.template.compiler == "tectonic" else ""
            try:
                result = await asyncio.wait_for(
                    compiler.compile(source, Path(folder), program=program, files=files),
                    TIME_LIMIT,
                )
            except TimeoutError:
                first = first or f"it didn't finish within {TIME_LIMIT:.0f} s"
                continue
            except Exception as exc:  # noqa: BLE001 - told as the trial's problem
                first = first or str(exc)
                continue
            missing = _not_shown(result.pdf, latex) if result.ok and not result.errors else ""
        if result.ok and not result.errors and not missing:
            if not form:
                latex.pop("form", None)
            return form, ""
        error = missing or (
            result.errors[0].message if result.errors else tx("template_trial.it_didn_t_compile")
        )
        if log is not None:
            log.append((form, error))
        first = first or error
    latex.pop("form", None)
    return None, first


# What the sample paper's PDF must show: its title, an author and its abstract.
SHOWN = ("A sample paper", "Ada Sample", "abstract of the sample paper")


def _not_shown(pdf: Path | None, latex: dict[str, Any]) -> str:
    """What the PDF lacks, or the template's own sample text it prints instead (its
    placeholder title, from the class's set-up): "" when it shows the paper's."""
    from pypdf import PdfReader

    if pdf is None or not pdf.exists():
        return tx("template_trial.it_made_no_pdf")
    try:
        reader = PdfReader(str(pdf))
        text = " ".join((page.extract_text() or "") for page in reader.pages[:2])
    except Exception:  # noqa: BLE001 - a PDF that can't be read isn't judged
        return ""
    plain = " ".join(text.split()).lower()
    for want, part in zip(SHOWN, ("title", "authors", "abstract"), strict=True):
        if want.lower() not in plain:
            return tx("template_trial.the_pdf_doesn_t_show", part=part)
    theirs = " ".join((latex.get("sample_title") or "").split()).lower()
    if len(theirs) > 3 and re.search(r"(?<!\w)" + re.escape(theirs) + r"(?!\w)", plain):
        return tx("template_trial.the_pdf_shows_the_template")
    return ""


def form_text(form: dict[str, str]) -> str:
    """What the review says of a form other than the template's usual one."""
    parts = []
    if form.get("opening") == "before":
        parts.append(tx("template_trial.the_abstract_and_keywords_before"))
    if form.get("maketitle") == "none":
        parts.append("no \\maketitle (the class prints the title itself)")
    if form.get("keywords") == "own":
        parts.append("Sciribe's keywords")
    if form.get("authors") == "separate":
        parts.append("an \\author for each name")
    if form.get("authors") == "elsevier":
        parts.append(tx("template_trial.the_authors_as_elsevier_s"))
    if form.get("authors") == "names":
        parts.append(tx("template_trial.the_authors_names_only_the"))
    return "; ".join(parts)
