"""The exports (PLAN.md §7.2, Phase 10): PDF (10a), LaTeX .zip (10b) and Word (10c),
made from the paper as saved, apart from the preview, which goes on as it was."""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from sciribe.core.citations.references import to_bibtex
from sciribe.core.citations.styles import style_xml
from sciribe.core.document.model import Document
from sciribe.core.io.docx_export import DocxInputs, ZoteroFields, write_docx
from sciribe.core.io.export import (
    ExportNotes,
    block_comments,
    chunk_lines_in,
    cited_references,
    exported_document,
    figures_renamed,
    latex_zip,
    with_comment_lines,
)
from sciribe.core.io.pdf_export import Note, finish_pdf
from sciribe.core.io.pdf_pictures import Picture, cut, first_page
from sciribe.core.latex.compilers.base import CompileResult
from sciribe.core.latex.problems import Problem
from sciribe.core.latex.synctex import printed_lines, read_synctex, spot_of
from sciribe.core.latex.writer import (
    BIBLIOGRAPHY_FILE,
    LatexSource,
    cited_keys,
    printed_cites,
    write_document,
)
from sciribe.core.text import tx
from sciribe.services.document import DocumentService
from sciribe.services.preview import TIME_LIMIT, PreviewService


class ExportFailed(Exception):
    """An export that couldn't be made; the message is for the user."""


@dataclass
class ExportOptions:
    accept: bool = True  # pending changes as accepted (else as rejected)
    colours: bool = True  # text colours and highlights kept
    comments: bool = False  # the PDF's comments as PDF notes
    zotero: bool = False  # Word: citations as Zotero's fields


class ExportService:
    def __init__(self, docs: DocumentService, preview: PreviewService) -> None:
        self.docs = docs
        self.preview = preview
        # The Word view's citations as drawn (its printCitations), for the Word file.
        self.print_citations: Callable[[list[str]], Awaitable[dict]] | None = None

    # ------------------------------------------------------------ shared
    def paper(self, options: ExportOptions) -> Document:
        return exported_document(self.docs.document, accept=options.accept, colours=options.colours)

    def written(self, paper: Document) -> LatexSource:
        """The paper's LaTeX as the LaTeX view shows it (its own LaTeX kept), clean."""
        self.docs.latex.render(self.docs.document)
        return write_document(paper, self.docs.latex.sources)

    async def _printed(self, source: str) -> str:
        """The citations written out when the paper's style isn't the template's
        (as the preview does)."""
        prepare: Callable[[str], Awaitable[str]] | None = self.preview.prepare
        if prepare is None:
            return source
        try:
            return await prepare(source)
        except Exception:  # noqa: BLE001 - as the preview: compiled as it is
            return source

    def _citations_written_out(self) -> bool:
        docs = self.docs
        own = docs.citation_style in ("", docs.template_style)
        return not (own and not docs.template.csl_in_pdf)

    def _build(self, name: str) -> Path:
        folder = self.preview.root / name
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        return folder

    async def _compile(
        self, source: str, build: Path, files: dict[str, str | bytes]
    ) -> tuple[CompileResult, Problem | None, str]:
        try:
            result, problem, text = await self.preview.export_build(source, build, files)
        except TimeoutError as exc:
            raise ExportFailed(tx("export.stopped_after", seconds=f"{TIME_LIMIT:.0f}")) from exc
        except Exception as exc:  # the compiler missing, worded for the user
            raise ExportFailed(str(exc)) from exc
        if not result.ok or result.pdf is None:
            raise ExportFailed(_failed(problem))
        return result, problem, text

    def _left_out_note(self, problem: Problem | None, notes: ExportNotes) -> None:
        if problem is not None and problem.kind == "block":
            n = len(problem.left_out)
            notes.add(tx("export.block_left_out_can_t", n_value=n, n=n))

    def authors(self) -> list[str]:
        block = next((b for b in self.docs.document.blocks if b.type == "authors"), None)
        return [a.name for a in block.authors if a.name.strip()] if block else []

    # ------------------------------------------------------------ PDF (10a)
    async def pdf(self, out: Path, options: ExportOptions) -> ExportNotes:
        notes = ExportNotes()
        paper = self.paper(options)
        written = self.written(paper)
        source = self.docs.with_references(written.text)
        printed = await self._printed(source)
        build = self._build("export-pdf")
        result, problem, _ = await self._compile(printed, build, self.docs.compile_files())
        self._left_out_note(problem, notes)
        pdf_notes = self._notes(paper, written, source, build) if options.comments else []
        assert result.pdf is not None
        finish_pdf(result.pdf, out, title=self.docs.title, authors=self.authors(), notes=pdf_notes)
        if options.comments and len(pdf_notes) < sum(
            len(found) for found in block_comments(paper).values()
        ):
            notes.add(tx("export.some_comments_are_on_text"))
        return notes

    def _notes(self, paper: Document, written: LatexSource, source: str, build: Path) -> list[Note]:
        """Each comment as a PDF note beside the block it is on."""
        synctex = build / "main.synctex.gz"
        if not synctex.exists():
            return []
        boxes = printed_lines(read_synctex(synctex))
        lines = {i: (first, last) for i, first, last in chunk_lines_in(source, written.chunks)}
        out: list[Note] = []
        for block_id, found in block_comments(paper).items():
            where = lines.get(block_id)
            spot = spot_of(boxes, *where) if where else None
            if spot is None:
                continue
            for i, (comment, words) in enumerate(found):
                text = comment.text
                if words:
                    text = f'On "{words}":\n{text}'
                for reply in comment.replies:
                    text += f"\n\n{reply.author}: {reply.text}"
                if comment.resolved:
                    text += "\n\n[resolved]"
                top = spot.top + i * 18  # several on one block: one under the other
                out.append(Note(spot.page, top, spot.left, comment.author, text))
        return out

    # ------------------------------------------------------------ LaTeX (10b)
    async def latex(self, out: Path, options: ExportOptions) -> ExportNotes:
        notes = ExportNotes()
        paper = self.paper(options)
        written = self.written(paper)
        source = self.docs.with_references(written.text)
        main = await self._printed(source)
        main = with_comment_lines(main, written.chunks, paper)
        every = self.docs.compile_files()
        main, figures = figures_renamed(main, every)
        bib_name = f"{BIBLIOGRAPHY_FILE}.bib"
        files: dict[str, str | bytes] = {
            name: data
            for name, data in every.items()
            if not name.startswith("assets/") and name != bib_name
        }
        files.update(figures)
        cited = cited_references(self.docs.document.references, cited_keys(main))
        if cited:
            bib = to_bibtex(cited)
            control = self.docs.template.bibliography_control
            files[bib_name] = f"{control}\n{bib}" if control else bib
        if self._citations_written_out() and cited_keys(source):
            notes.add(tx("export.citations_are_written_out_in"))
        build = self._build("export-latex")
        result, problem, text = await self._compile(main, build, files)
        self._left_out_note(problem, notes)
        bbl_file = build / "main.bbl"
        bbl = bbl_file.read_text("utf-8", "replace") if bbl_file.exists() and cited else None
        assert result.pdf is not None
        from sciribe.core.io.import_latex import sciribe_mark

        # Its first line says how Sciribe made it, for an import (Phase 11).
        text = sciribe_mark(self.docs.document) + "\n" + text
        data = latex_zip(text, files, pdf=result.pdf.read_bytes(), bbl=bbl)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return notes

    # ------------------------------------------------------------ Word (10c)
    async def docx(self, out: Path, options: ExportOptions) -> ExportNotes:
        """Word: written from the paper with its pending changes as Word's tracked
        changes; the paper compiled once (as accepted) for the numbers of labelled
        things and pictures of its LaTeX blocks."""
        paper = exported_document(self.docs.document, accept=True, colours=options.colours)
        written = self.written(paper)
        source = self.docs.with_references(written.text)
        from sciribe.core.io.import_base import sciribe_marker

        inputs = DocxInputs(figure_name=self.docs.figure_name)
        inputs.sciribe = json.dumps(
            sciribe_marker(self.docs.document), ensure_ascii=False, separators=(",", ":")
        )
        notes = ExportNotes()
        cites = [m.group() for m in printed_cites(source)]
        drawn = await self._drawn(cites)
        for cite, text in zip(cites, drawn.get("texts") or [], strict=False):
            if text is not None:
                inputs.citations.setdefault(cite.strip(), []).append(text)
        inputs.entries = list(drawn.get("entries") or [])
        if options.zotero and cites:
            inputs.zotero = self._zotero()
            notes.add(
                "the citations are Zotero fields: Zotero's Refresh in Word restyles them; "
                "their references are kept in the document, not linked to a Zotero library"
            )
        for asset in self.docs.document.assets.values():
            if asset.name.lower().endswith(".pdf"):
                try:
                    inputs.figures[asset.path] = first_page(asset.data)
                except Exception:  # noqa: BLE001 - said in the notice
                    notes.add(tx("export.the_pdf_figure_couldn_t", name=asset.name))
        printed = await self._printed(source)
        build = self._build("export-docx")
        try:
            result, problem, _ = await self._compile(printed, build, self.docs.compile_files())
        except ExportFailed:
            notes.add(tx("export.the_paper_s_latex_doesn"))
            result, problem = None, None
        if result is not None and result.pdf is not None:
            self._left_out_note(problem, notes)
            aux = build / "main.aux"
            if aux.exists():
                inputs.labels = aux_labels(aux.read_text("utf-8", "replace"))
            inputs.pictures = self._pictures(paper, written, source, build, result.pdf)
        data, written_notes = write_docx(paper, self.docs.template, inputs)
        for item in written_notes.items:
            notes.add(item)
        notes.add(tx("export.word_lays_out_the_pages"))
        import io

        import docx as python_docx

        python_docx.Document(io.BytesIO(data))  # read back once: it opens
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(data)
        return notes

    def _zotero(self) -> ZoteroFields:
        items = {str(r.get("id")): r for r in self.docs.document.references if r.get("id")}
        found = re.search(r"<id>\s*([^<]+?)\s*</id>", style_xml(self.docs.citation_style) or "")
        return ZoteroFields(items=items, style_id=found.group(1) if found else "")

    async def _drawn(self, cites: list[str]) -> dict:
        if not cites or self.print_citations is None:
            return {}
        try:
            return await self.print_citations(cites) or {}
        except Exception:  # noqa: BLE001 - the citations then show as [?]
            return {}

    def _pictures(
        self, paper: Document, written: LatexSource, source: str, build: Path, pdf: Path
    ) -> dict[str, Picture]:
        """Each LaTeX block as it prints, cut from the paper's PDF."""
        synctex = build / "main.synctex.gz"
        if not synctex.exists():
            return {}
        boxes = printed_lines(read_synctex(synctex))
        lines = {i: (first, last) for i, first, last in chunk_lines_in(source, written.chunks)}
        out: dict[str, Picture] = {}
        for block in paper.blocks:
            if block.type != "latex" or block.id not in lines:
                continue
            spot = spot_of(boxes, *lines[block.id])
            if spot is None:
                continue
            picture = cut(pdf, spot.page, spot.top, spot.bottom, spot.left, spot.right)
            if picture is not None:
                out[block.id] = picture
        return out


_NEWLABEL = "\\newlabel{"


def aux_labels(aux: str) -> dict[str, str]:
    """Each \\label's number as printed, from the compile's .aux file."""
    out: dict[str, str] = {}
    for line in aux.splitlines():
        if not line.startswith("\\newlabel{"):
            continue
        end = line.find("}", 10)
        key = line[10:end]
        rest = line[end + 1 :]
        if not rest.startswith("{{"):
            continue
        depth, i = 0, 2
        while i < len(rest):
            ch = rest[i]
            if ch == "{":
                depth += 1
            elif ch == "}":
                if depth == 0:
                    break
                depth -= 1
            i += 1
        number = rest[2:i]
        number = re.sub(r"\\[A-Za-z@]+\s*", "", number).replace("{", "").replace("}", "")
        if key and not key.endswith("@cref"):
            out.setdefault(key, number.strip())
    return out


def _failed(problem: Problem | None) -> str:
    kind = problem.kind if problem else "unknown"
    if kind == "missing" and problem:
        return problem.detail
    return {
        "network": tx("export.the_export_needs_the_internet"),
        "preamble": tx("export.the_paper_s_preamble_or"),
        "change": tx("export.the_paper_s_latex_doesn_2"),
        "block": tx("export.a_block_can_t_be"),
    }.get(kind, "The PDF couldn't be made. The preview's Details show the compile log.")
