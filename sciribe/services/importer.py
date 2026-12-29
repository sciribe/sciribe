"""Import (PLAN.md §7, Phase 11): a LaTeX, Word or PDF paper made a new Sciribe paper.

The readers first (core/io/import_*.py), then what they couldn't decide: the reference
list's entries looked up and, with a model, read by the AI; the opening part read by
the AI when the reader wasn't sure; citations in the text matched to their entries.
The template comes from the file as *From an existing paper* reads it (steps 7h–7l);
one matching none of Sciribe's built-ins is kept in the paper only (the user,
2026-12-23). What stays unsure becomes comments by *Import*.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from sciribe.core.document.model import Document
from sciribe.core.fileformat.sciribe_file import plain_values
from sciribe.core.io.import_base import Imported, ImportProblem, add_checks
from sciribe.core.latex.templates import TEMPLATES, custom_extras
from sciribe.core.template_import.extracted import Extracted, template_data, template_name
from sciribe.core.text import tx

Say = Callable[[str], None]
Ask = Callable[[str, str], Awaitable[str]]  # prompt key, user message → the answer

WORD_SUFFIXES = (".docx",)
PDF_SUFFIXES = (".pdf",)
# PDF import is off for now (the user, 2026-12-23: unstable; a later version). Its reader
# stays (core/io/import_pdf.py); PDFs still give templates (From a file).
PDF_IMPORT = False
NO_PDF = tx("import.sciribe_imports_word_docx_and")

FILE_TYPES = (
    tx("import.a_paper_tex_zip_tar"),
    tx("import.latex_tex_zip_tar_gz"),
    "Word (*.docx)",
)


@dataclass
class ImportOptions:
    tectonic: str = ""  # the Tectonic set in Settings, else the bundled one
    ai: Ask | None = None  # None: no model set up (or the user skipped it)
    skip_ai: Callable[[], bool] = lambda: False
    # The first error the model gave (used-up credit, no connection): the AI isn't
    # asked again in this import, and the report says why.
    ai_error: str = ""


def kind_of(path: Path) -> str:
    """ "word", "pdf" or "latex", by the file's first bytes, then its name."""
    try:
        with path.open("rb") as f:
            head = f.read(8)
    except OSError as exc:
        raise ImportProblem(tx("import.the_file_could_not_be", exc=exc.strerror or exc)) from exc
    lower = path.name.lower()
    if head.startswith(b"%PDF") or lower.endswith(".pdf"):
        if not PDF_IMPORT:
            raise ImportProblem(NO_PDF)
        return "pdf"
    if head.startswith(b"PK") and lower.endswith(WORD_SUFFIXES):
        return "word"
    if lower.endswith((".doc", ".odt", ".rtf")):
        raise ImportProblem(tx("import.sciribe_imports_word_docx_and_2"))
    return "latex"


class ImportService:
    def __init__(self, new_document: Callable[[], Document]) -> None:
        self.new_document = new_document

    async def read(self, path: Path, options: ImportOptions, say: Say) -> Imported:
        kind = kind_of(path)
        document = self.new_document()
        say(tx("import.reading_file", name=path.name))
        if kind == "latex":
            from sciribe.core.io.import_latex import read_latex_paper

            imported, found = await asyncio.to_thread(read_latex_paper, path, document)
            if not imported.from_sciribe and found.latex:
                say(tx("import.reading_the_paper_s_template"))
                await self._latex_template(imported, found, options.tectonic)
        elif kind == "word":
            from sciribe.core.io.import_word import read_word_paper

            imported, found = await asyncio.to_thread(read_word_paper, path, document)
            self._template(imported, found)
        else:
            from sciribe.core.io.import_pdf import read_pdf_paper

            imported, found = await asyncio.to_thread(read_pdf_paper, path, document)
            self._template(imported, found)
        if not imported.from_sciribe:
            relabel(imported.document)
        from sciribe.services.import_refs import finish

        await finish(imported, options, say)
        imported.found["checks"] = add_checks(imported)
        return imported

    # ------------------------------------------------------------ the template
    async def _latex_template(self, imported: Imported, found: Extracted, tectonic: str) -> None:
        """The paper's class with its preamble as a template kept in the paper,
        measured and tried with a sample as *From an existing paper* does; the closest
        built-in when its class can't be compiled."""
        from sciribe.core.template_import.measure import apply_measured, class_preamble
        from sciribe.core.template_import.measure import measure as measure_template
        from sciribe.services.template_trial import trial

        assert found.latex is not None
        layout, compiler, result = await measure_template(
            found.latex, class_preamble(found.latex), tectonic
        )
        apply_measured(found, layout, compiler)
        if layout is None:
            first = result.errors[0].message if result.errors else tx("import.it_didn_t_compile")
            imported.notes.append(
                tx(
                    "import.the_paper_s_class_didn",
                    class_value=found.latex["class"],
                    first=first,
                    name=TEMPLATES[found.base].name,
                )
            )
            return
        data = template_data(found, _name(found, imported), "Scientific")
        data["key"] = _paper_key()
        data["latex"] = dict(found.latex)
        form, error = await trial(data, tectonic)
        if form is None:
            imported.notes.append(
                tx(
                    "import.the_paper_s_class_didn_2",
                    rstrip=error.rstrip("."),
                    name=TEMPLATES[found.base].name,
                )
            )
            return
        if form:
            data["latex"]["form"] = form
        self._keep(imported, data)

    def _template(self, imported: Imported, found: Extracted | None) -> None:
        """A Word or PDF paper's template: the closest built-in with the values the file
        gave (its fonts, margins, columns), kept in the paper."""
        if found is None:
            return
        data = template_data(found, _name(found, imported), "Scientific")
        data["key"] = _paper_key()
        self._keep(imported, data)

    @staticmethod
    def _keep(imported: Imported, data: dict) -> None:
        doc = imported.document
        record = {
            "key": data["key"],
            "name": data["name"],
            "category": data["category"],
            "base": data["base"],
            "values": plain_values(dict(data.get("values") or {})),
            **custom_extras(data),
        }
        doc.template = record["key"]
        doc.template_custom = record
        imported.template_name = record["name"]


def _name(found: Extracted, imported: Imported) -> str:
    """The template's name: its own, the venue's, else the file's (From paper.docx)."""
    name = template_name(found)
    return f"From {imported.source}" if name == "Custom template" else name


def _paper_key() -> str:
    """A template kept in one paper only: the key the library would give it, so *Save
    as one of your templates* keeps it."""
    return f"user-{uuid.uuid4().hex[:10]}"


def relabel(document) -> None:
    """The abstract's and keywords' labels as the paper's template (measured after the
    reader ran) prints them: "Abstract—", "Abstract" or none."""
    from sciribe.core.document.model import Span
    from sciribe.core.latex.templates import built_fields, paper_template

    fields = {f.key: f for f in built_fields(paper_template(document))}
    for block in document.blocks:
        if block.type not in ("abstract", "keywords") or block.type not in fields:
            continue
        label = fields[block.type].label_text
        if block.type == "abstract":
            if not block.paragraphs:
                continue
            rest = [s for s in block.paragraphs[0] if not s.label]
            block.paragraphs[0] = ([Span(label, label=True)] if label else []) + rest
        else:
            rest = [s for s in block.spans if not s.label]
            block.spans = ([Span(label, label=True)] if label else []) + rest
