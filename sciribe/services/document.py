"""Holds the open document, keeps the Word and LaTeX views in step, and saves
and opens it as a .sciribe file (PLAN.md §2.1, §2.6, §6)."""

from __future__ import annotations

import dataclasses
import re
from pathlib import Path

from sciribe.config.folders import default_save_folder
from sciribe.core.actions.suggest_abstract import DEFAULT_WORDS as DEFAULT_ABSTRACT_WORDS
from sciribe.core.actions.suggest_keywords import DEFAULT_LIMIT as DEFAULT_KEYWORDS
from sciribe.core.citations import reference_form
from sciribe.core.citations.more_styles import keep
from sciribe.core.citations.references import Merged, merge_into, read_references, to_bibtex
from sciribe.core.citations.styles import paper_style, style_xml, styles
from sciribe.core.document.charts import Chart, ChartStyle, draw
from sciribe.core.document.diff import split_pieces
from sciribe.core.document.images import new_asset
from sciribe.core.document.model import (
    Asset,
    Block,
    Document,
    authors_from_json,
    authors_json,
    comment_first_word,
    comments_from_json,
    comments_json,
    field_block,
    insert_field,
    new_id,
    rejected_source,
    without_pending,
)
from sciribe.core.document.prosemirror import (
    blocks_from_json,
    comments_from_doc,
    document_to_json,
)
from sciribe.core.document.xref import figure_name_rewrite, rename_references
from sciribe.core.fileformat import sciribe_file
from sciribe.core.fileformat.sciribe_file import (
    content_key,
    document_title,
    suggested_filename,
    word_count,
)
from sciribe.core.language import Language, get_language
from sciribe.core.latex.comments import comment_text, commented_words, drop_comments, plain_text
from sciribe.core.latex.sync import LatexSync, SyncResult
from sciribe.core.latex.synctex import PageBreak, breaks_from_pages, lines_per_page, read_synctex
from sciribe.core.latex.templates import (
    TEMPLATES,
    Template,
    built_fields,
    custom_template,
    get_template,
    paper_template,
    template_for,
)
from sciribe.core.latex.tracked import strip
from sciribe.core.latex.writer import (
    BEGIN,
    BIBLIOGRAPHY_FILE,
    END,
    LatexSource,
    escape,
    tidy_maths,
    with_bibliography,
    with_block_packages,
    write_document,
)
from sciribe.core.text import tx
from sciribe.services.last_save import LastSave
from sciribe.services.settings import SettingsService
from sciribe.services.versions import Versions

# Text removed at once (PLAN.md §2.6): the file before it is kept before saving. Most
# of a longer text.
LOST_FROM = 200  # words removed at least
LOST_SHARE = 0.5  # and more than this share of the saved text


class SaveCheckFailed(OSError):
    """The saved file did not read back as the document."""


class DocumentService:
    def __init__(
        self, document: Document | None = None, settings: SettingsService | None = None
    ) -> None:
        self.settings = settings or SettingsService()
        self.document = document or self.new_document()
        self.latex = LatexSync()
        self.preview_last: LatexSource | None = None  # what the preview last compiled
        self.path: Path | None = None  # None until the first save
        self.created: str | None = None  # when the file was first saved
        self._saved_key: str | None = content_key(self.document)
        self.saved_words = word_count(self.document)  # in the file, or as opened
        self.last_save = LastSave()
        self.versions = Versions()

    # ------------------------------------------------------------ files
    def replace(self, document: Document, path: Path | None = None, *, edited: bool = False):
        """Show another document. `edited`: it has changes that are not in `path`
        (a recovered copy)."""
        self.document = document
        self.latex = LatexSync()
        self.preview_last: LatexSource | None = None  # what the preview last compiled
        self.path = path
        self.created = None
        self._saved_key = None if edited else content_key(document)
        self.saved_words = word_count(document)

    @property
    def is_edited(self) -> bool:
        """True if there are changes that are not saved."""
        return self._saved_key != content_key(self.document)

    def is_emptied(self) -> bool:
        """No words left of a document whose file has some: AutoSave skips it (the
        blank-file case, PLAN.md §2.6); Save still saves."""
        return bool(self.saved_words) and word_count(self.document) == 0

    def text_lost(self) -> int:
        """Words removed since the last save, if all or most of the text went
        (PLAN.md §2.6); else 0. Saving then keeps the file before it as well."""
        saved, now = self.saved_words, word_count(self.document)
        lost = saved - now
        if saved and now == 0:
            return saved
        return lost if lost >= LOST_FROM and lost > saved * LOST_SHARE else 0

    @property
    def is_untouched(self) -> bool:
        """A new document nobody has written in: Open may use its window."""
        return self.path is None and not self.is_edited and not self.title

    @property
    def name(self) -> str:
        """What the window shows: the file's name, or Untitled."""
        return self.path.stem if self.path else "Untitled"

    @property
    def title(self) -> str:
        return document_title(self.document)

    def suggested_path(self, last_folder: Path | None = None) -> Path:
        """Where the first save suggests: the title as the name, in the folder set
        in Settings, else the folder last saved to, else Documents/Sciribe."""
        configured = self.settings.get("app").saving.folder
        folder = Path(configured).expanduser() if configured else None
        folder = folder or last_folder or default_save_folder()
        return folder / suggested_filename(self.title)

    def save(self, path: Path | None = None) -> Path:
        """Save to `path` (Save As) or to the current file. Raises OSError."""
        target = path or self.path
        if target is None:
            raise ValueError(tx("document.no_file_to_save_to"))
        if target.suffix != sciribe_file.EXTENSION:
            target = target.with_name(target.name + sciribe_file.EXTENSION)
        key = content_key(self.document)
        unused = self.unused_charts()
        saved = (
            dataclasses.replace(
                self.document,
                assets={k: a for k, a in self.document.assets.items() if k not in unused},
            )
            if unused
            else self.document
        )
        if target == self.path and self.text_lost():  # a version from before (Versions)
            self.versions.keep_file(self.document.id, target, self.saved_words, "removal")
        kept = self.last_save.keep(self.document.id, target)
        manifest = sciribe_file.write(
            saved, target, created=self.created if target == self.path else None
        )
        self._check_saved(saved, target, kept)
        self.path, self.created, self._saved_key = target, manifest.created, key
        self.saved_words = word_count(self.document)
        if self.versions.due(self.document.id):  # every ten minutes while writing
            self.versions.keep_file(self.document.id, target, self.saved_words, "writing")
        return target

    def _check_saved(self, saved: Document, target: Path, kept: bool) -> None:
        """Read the file back; if it is not the document, put the file before it
        back and raise SaveCheckFailed."""
        try:
            same = content_key(sciribe_file.read(target).document) == content_key(saved)
        except sciribe_file.FileFormatError:
            same = False
        if same:
            return
        if kept:
            self.last_save.put_back(self.document.id, target)
            raise SaveCheckFailed(tx("document.the_saved_file_did_not"))
        raise SaveCheckFailed(tx("document.the_saved_file_did_not_2"))

    def open(self, path: Path) -> None:
        """Open a .sciribe file. Raises FileFormatError worded for the user."""
        loaded = sciribe_file.read(path)
        self.replace(loaded.document, path)
        self.created = loaded.manifest.created
        self.versions.keep_file(loaded.document.id, path, self.saved_words, "opened")

    def new_document(self) -> Document:
        """A new document with the settings for new documents (PLAN.md §2.10) and the
        template's opening fields."""
        new = self.settings.get("app").new_documents
        from sciribe.services.template_library import TemplateLibrary

        key = self.settings.new_document_template()
        custom = TemplateLibrary().get(key) if key not in TEMPLATES else None
        template = custom_template(custom) if custom else get_template(key)
        return Document(
            # The template's opening fields, empty (PLAN.md §2.2.2).
            blocks=[field_block(f.key, f.label_text) for f in built_fields(template) if f.in_new],
            template=template.key,
            template_custom=custom,
            language=self.settings.new_document_language(),
            spellcheck=new.spellcheck,
        )

    @property
    def language(self) -> Language:
        return get_language(self.document.language)

    @property
    def template(self) -> Template:
        """The paper's template: its template with the paper's own values (step 7a)."""
        return template_for(self.document)

    @property
    def base_template(self) -> Template:
        """The template as it comes, without the paper's changes."""
        return paper_template(self.document)

    @property
    def citation_style(self) -> str:
        """The style the paper's citations are drawn in: its own, else the one its
        template suggests (PLAN.md §3, step 6a)."""
        own = self.document.citation_style
        if own and own not in styles() and self.document.citation_style_csl:
            # A style added on another computer, brought by the paper: added here too.
            try:
                keep(own, self.document.citation_style_csl)
            except (ValueError, OSError):
                pass
        return paper_style(own, self.template.csl_style)

    @property
    def template_style(self) -> str:
        """The style the template suggests (APA 7 when it suggests none)."""
        return paper_style("", self.template.csl_style)

    def set_citation_style(self, key: str) -> bool:
        """The paper's style chosen; the template's is kept as "" (it follows the
        template). Whether it changed."""
        own = "" if key == self.template_style else key
        if own == self.document.citation_style:
            return False
        self.document.citation_style = own
        style = styles().get(own)
        self.document.citation_style_csl = style_xml(own) if style and style.added else ""
        return True

    @property
    def figure_name(self) -> str:
        """What figures are called in the paper (PLAN.md §12 Phase 5 step 2b)."""
        return self.document.figure_label(self.template.figure_name)

    def set_figure_name(self, name: str) -> str | None:
        """The paper's figure name chosen ("" or the template's follows the template);
        every reference written with the old name renamed. The old name, or None if
        nothing changed."""
        old = self.figure_name
        own = "" if name in ("", self.template.figure_name) else name
        if own == self.document.figure_name:
            return None
        self.document.figure_name = own
        rename_references(self.document, figure_name_rewrite(old, self.figure_name))
        return old

    @property
    def abstract_words(self) -> int:
        """The most words the abstract may have: the paper's own, else the template's,
        else DEFAULT_ABSTRACT_WORDS."""
        if self.document.abstract_words:
            return self.document.abstract_words
        field = next((f for f in self.template.opening_fields if f.key == "abstract"), None)
        return (field.max_words if field else None) or DEFAULT_ABSTRACT_WORDS

    @property
    def max_keywords(self) -> int:
        """The most keywords the paper may have: its own, else the template's, else
        DEFAULT_KEYWORDS."""
        if self.document.max_keywords:
            return self.document.max_keywords
        field = next((f for f in self.template.opening_fields if f.key == "keywords"), None)
        return (field.max_items if field else None) or DEFAULT_KEYWORDS

    def keyword_note(self) -> str:
        """Shown when typing goes past the limit: where the limit comes from."""
        field = next((f for f in self.template.opening_fields if f.key == "keywords"), None)
        name = field.name.lower() if field else "keywords"
        if not self.document.max_keywords and field and field.max_items:
            return tx(
                "document.allows_up_to",
                name=self.template.name,
                max_items=field.max_items,
                name_2=name,
            )
        return tx("document.up_to_for_this_paper", max_keywords=self.max_keywords, name=name)

    def update_from_word(self, doc_json: dict) -> None:
        self.document.blocks = blocks_from_json(doc_json)
        self.document.comments = comments_from_doc(doc_json)
        self._remember_references_heading()
        self._remember_figure_keys()

    def _remember_figure_keys(self) -> None:
        """Each image file remembers the key of the figure showing it, kept when the
        figure is removed (Phase 5 step 5b: deleting the file warns of references)."""
        for block in self.document.blocks:
            asset = self.document.assets.get(block.asset.split("/")[0]) if block.asset else None
            if asset and block.key:
                asset.key = block.key

    def related_work_section(self) -> Block | None:
        """The heading the paper marks as its literature review (the role, PLAN.md §2.4),
        if any: the template dialog shows and renames it (step 7a-2a)."""
        return next(
            (b for b in self.document.blocks if b.type == "heading" and b.role == "related_work"),
            None,
        )

    def _remember_references_heading(self) -> None:
        """The References section's heading as named now, for when it is added again
        after being removed (PLAN.md §3, step 2)."""
        for block in self.document.blocks:
            if block.type == "references":
                name = block.text.strip()
                default = self.template.references_heading
                self.document.references_heading = "" if name == default else name

    def word_json(self) -> dict:
        return document_to_json(self.document)

    def authors(self) -> tuple[dict, bool]:
        """The authors field's form data, and whether its LaTeX was written by hand."""
        block = next((b for b in self.document.blocks if b.type == "authors"), None)
        if block is None:
            return {"authors": [], "affiliations": []}, False
        return authors_json(block.authors, block.affiliations), bool(block.source.strip())

    def set_authors(self, data: dict) -> None:
        """The author form's result; the authors' LaTeX is written from it again (an
        authors field is added if the paper has none)."""
        block = next((b for b in self.document.blocks if b.type == "authors"), None)
        if block is None:
            block = field_block("authors")
            insert_field(self.document.blocks, block)
        block.authors, block.affiliations = authors_from_json(data)
        block.source = ""

    def latex_source(self) -> str:
        return self.latex.render(self.document).text

    def latex_preview(self, source: str) -> str:
        """What the preview compiles from the LaTeX view: its text, with the packages
        its blocks need when the preamble is Sciribe's (one the user hasn't changed)."""
        shared = self.template.statement_numbering == "shared"
        source = with_block_packages(source, shared) if self.document.preamble is None else source
        return self._with_references(tidy_maths(source))

    # ------------------------------------------------------------ references
    def with_references(self, source: str) -> str:
        """The source with its bibliography, as compiled (the exports too)."""
        return self._with_references(source)

    def _with_references(self, source: str) -> str:
        """The source with its bibliography, compiled from the paper's references
        (PLAN.md §3, step 1a), when it cites some of them; else an empty list."""
        keys = [r.get("id", "") for r in self.document.references]
        return with_bibliography(source, self.template, keys)

    def add_image(self, data: bytes, name: str) -> Asset:
        """A file the user inserted, kept in the paper; ImageRefused (worded for the
        user) when it can't be used. The same file inserted again is kept once."""
        for asset in self.document.assets.values():
            if asset.data == data:
                return asset
        asset = new_asset(data, name)
        self.document.assets[asset.id] = asset
        return asset

    def chart_style(self, chart: Chart | None = None) -> ChartStyle:
        """The template's font, size and column width, as charts follow them (step 6):
        their text a size below the paper's, as figure text usually is. A Gantt chart
        spans the page (when `wide`) and follows the paper's language."""
        t = self.template
        size = max(6, t.size_pt - 2)
        if chart is not None and chart.kind == "gantt":
            width = t.text_width_pt if chart.wide else t.column_width_pt
            return ChartStyle(t.font, size, width, self.document.language or "en-US")
        return ChartStyle(font=t.font, size_pt=size, width_pt=t.column_width_pt)

    def add_chart(
        self, chart: Chart, data: bytes | None = None, style: ChartStyle | None = None
    ) -> Asset:
        """A chart from the chart dialog (step 6): drawn as a PDF (`data`, when drawn
        already, in `style`, by default the paper's), kept in the paper with its data,
        settings and the style it was drawn in. The same chart drawn again is kept once."""
        style = style or self.chart_style(chart)
        if data is None:
            data = draw(chart, style, "pdf")
        for asset in self.document.assets.values():
            if asset.data == data and asset.chart == chart.to_json():
                return asset
        asset = Asset(id=new_id("a"), name="chart.pdf", data=data, mime="application/pdf")
        asset.chart = chart.to_json()
        asset.chart_style = style.to_json()
        self.document.assets[asset.id] = asset
        return asset

    def stale_charts(self) -> list[Asset]:
        """The charts the paper shows that were drawn in another style than the paper's
        now (step 6b-2: another template, or Sciribe's defaults changed). A chart saved
        before styles were kept was drawn in the paper's: that is recorded, not redrawn."""
        unused = self.unused_charts()
        stale = []
        for asset in self.document.assets.values():
            if asset.chart is None or asset.id in unused:
                continue
            style = self.chart_style(Chart.from_json(asset.chart)).to_json()
            if asset.chart_style is None:
                asset.chart_style = style
            elif asset.chart_style != style:
                stale.append(asset)
        return stale

    def use_redrawn(
        self, drawn: dict[str, bytes], style: ChartStyle | None = None
    ) -> dict[str, str]:
        """Charts drawn again (`drawn`: asset id -> PDF in `style`, by default each
        chart's own in the paper) kept as new files,
        and the paper's figures pointed to them; {old ref: new ref} for the editors.
        The old files stay for Undo until the paper is saved (unused_charts)."""
        refs: dict[str, str] = {}
        for asset_id, data in drawn.items():
            old = self.document.assets.get(asset_id)
            if old is None or old.chart is None:
                continue
            chart = Chart.from_json(old.chart)
            new = self.add_chart(chart, data, style or self.chart_style(chart))
            new.key = old.key
            refs[old.ref] = new.ref
        if not refs:
            return refs
        blocks = [*self.document.blocks, *(c for b in self.document.blocks for c in b.children)]
        for block in blocks:
            if block.asset in refs:
                block.asset = refs[block.asset]
            for old_ref, new_ref in refs.items():
                if block.source and f"assets/{old_ref}" in block.source:
                    block.source = block.source.replace(f"assets/{old_ref}", f"assets/{new_ref}")
        return refs

    def unused_charts(self) -> set[str]:
        """Charts no figure shows (step 6b-1): versions replaced by an edit, or removed.
        Kept while the paper is open, for Undo; left out when it is saved (a chart is
        edited again from its figure, so these aren't offered in the Assets tab)."""
        charts = {k for k, a in self.document.assets.items() if a.chart is not None}
        if not charts:
            return set()
        blocks = [*self.document.blocks, *(c for b in self.document.blocks for c in b.children)]
        used = {b.asset.split("/")[0] for b in blocks if b.asset}
        for b in blocks:
            if b.source:
                text = b.source + rejected_source(b.source, b.source_changes)
                used |= {k for k in charts if f"assets/{k}/" in text}
        return charts - used

    def delete_asset(self, asset_id: str) -> bool:
        """A file deleted for good in the Assets tab (step 5b); False if there is none."""
        return self.document.assets.pop(asset_id, None) is not None

    def compile_files(self) -> dict[str, str | bytes]:
        """The files compiled beside the paper's LaTeX: its references.bib and its
        images (assets/<id>/<name>), all of them: a figure typed in the LaTeX view, or
        written there another way, compiles before its text is read back (step 1b)."""
        files: dict[str, str | bytes] = {a.path: a.data for a in self.document.assets.values()}
        latex = (self.document.template_custom or {}).get("latex")
        if latex:
            # The class's own files, from a template made from a file (step 7h).
            from sciribe.core.template_import.measure import latex_files

            files.update(latex_files(latex))
        if not self.document.references:
            return files
        bib = to_bibtex(self.document.references)
        if self.template.bibliography_control:
            bib = f"{self.template.bibliography_control}\n{bib}"
        files[f"{BIBLIOGRAPHY_FILE}.bib"] = bib
        return files

    def add_references(self, text: str) -> tuple[Merged, list[str], list[dict]]:
        """References read from BibTeX, RIS or CSL-JSON added to the paper: what was
        merged, the problems reading it, and the changes (for Undo). One already there
        only has its empty fields filled in (step 5a)."""
        result = read_references(text)
        if not result.items:
            return Merged(self.document.references), result.problems, []
        merged, changes = self._merged(result.items)
        return merged, result.problems, changes

    def add_items(self, items: list[dict]) -> tuple[Merged, list[dict]]:
        """References found by DOI or search (step 1c), confirmed: what was merged,
        and the changes."""
        return self._merged(items)

    def _merged(self, items: list[dict]) -> tuple[Merged, list[dict]]:
        """`items` merged into the references, and the changes: each a reference
        before (None: added) and after, and its place, for the editor's Undo (step
        3b-2, ref_log.js)."""
        old = {r["id"]: r for r in self.document.references}
        merged = merge_into(self.document.references, items)
        self.document.references = merged.references
        changes = [
            {"before": old.get(r["id"]), "after": r, "index": i}
            for i, r in enumerate(self.document.references)
            if old.get(r["id"]) != r
        ]
        return merged, changes

    def remove_reference(self, key: str) -> tuple[dict, int] | None:
        """Remove a reference: it and where it was, for putting it back (Undo)."""
        for index, item in enumerate(self.document.references):
            if item["id"] == key:
                self.document.references = [r for r in self.document.references if r is not item]
                return item, index
        return None

    def swap_reference(self, old: dict | None, new: dict | None, index: int) -> bool:
        """One reference changed by the editor's Undo or Redo (ref_log.js): `old` taken
        out (None: none), `new` put in its place, or at `index` (None: none). Done
        twice, it changes nothing the second time. Whether anything changed."""
        refs = self.document.references
        out = list(refs)
        at = None
        for key in [r["id"] for r in (old, new) if r]:
            for i, r in enumerate(out):
                if r["id"] == key:
                    at = i if at is None else min(at, i)
                    del out[i]
                    break
        if new:
            out.insert(min(index if at is None else at, len(out)), new)
        if out == refs:
            return False
        self.document.references = out
        return True

    def edit_reference(self, key: str, values: dict[str, str]) -> tuple[dict, dict, int] | dict:
        """The form's values checked (step 3b): the reference (before, after, index)
        to apply, or what must be fixed, by field."""
        refs = self.document.references
        index = next((i for i, r in enumerate(refs) if r["id"] == key), None)
        if index is None:
            return {"key": tx("document.this_reference_is_no_longer")}
        new_key = values.get("key", "").strip()
        taken = new_key != key and any(r["id"] == new_key for r in refs)
        found = reference_form.problems(values, taken)
        if found:
            return found
        return refs[index], reference_form.edited(refs[index], values), index

    def with_paragraph(self, text: str) -> tuple[str, str] | None:
        """The paper's LaTeX, and the same with a paragraph of Word-view text (its inline
        pieces as they are) at the end of the body: for compiling an AI result before it
        is applied (step 10b-6). None when the body can't be found."""
        before = self.latex_source()
        end = before.rfind(END)
        if end < 0 or before.find(BEGIN) < 0:
            return None
        paragraph = "".join(p if piece else escape(p) for p, piece in split_pieces(text))
        return before, f"{before[:end]}\n{paragraph}\n\n{before[end:]}"

    def preview_source(self, show_pending: bool = True) -> str:
        """What the preview compiles from the Word view (PLAN.md §2.3): the paper as if
        its pending changes were accepted, each marked for the PDF viewer; or, with
        `show_pending` off, as if they were rejected, without marks."""
        self.latex.render(self.document)  # keeps the LaTeX view's memory up to date
        if show_pending:
            marks = bool(self.document.pending_changes())
            self.preview_last = write_document(self.document, self.latex.sources, marks=marks)
        else:
            self.preview_last = write_document(without_pending(self.document), self.latex.sources)
        return self._with_references(self.preview_last.text)

    def pending_authors(self) -> dict[str, str]:
        """Each pending change's author, for the preview's tooltips."""
        out: dict[str, str] = {}
        for block in self.document.blocks:
            for spans in block.span_lists():
                for span in spans:
                    if span.change:
                        out[span.change.change_id] = span.change.author
            for change in block.keyword_changes:
                if change:
                    out[change.change_id] = change.author
            for c in [
                *block.source_changes,
                *(c for i in block.children for c in i.source_changes),
            ]:
                out[c.change_id] = c.author
        return out

    def latex_changes(self) -> dict:
        """The pending changes in the LaTeX view's text (`latex_source`), as ranges, and
        the comments with where they are in it (step 8a-2)."""
        if self.latex.last is None:
            self.latex.render(self.document)
        out = self.latex.changes()
        out["comments"] = comments_json(self.document.comments)
        out["commentRanges"] = self.latex.comments(self.document)
        return out

    def update_from_latex(self, source: str, changes: dict | None = None) -> SyncResult:
        """Read the LaTeX view's text back, with its comments when it sent them (step
        8a-2): replies, resolving and deleting done there, and where each comment is
        now. A commented paragraph rewritten there loses its comment marks; each comment
        goes back on its words: where the view says they are, else where its old words
        still read; else on the paragraph's first word. A comment whose words were all
        deleted goes with them, as in the Word view (PLAN.md §2.4)."""
        before = {c: b.id for b in self.document.blocks for c in b.comment_ids()}
        words = {c: commented_words(b, c) for b in self.document.blocks for c in b.comment_ids()}
        result = self.latex.apply(self.document, source, changes)
        if not result.ok:
            return result
        # The References heading as renamed there too (step 7a-2a: the template dialog).
        self._remember_references_heading()
        removed: set[str] = set()
        shown = (changes or {}).get("comments")
        if isinstance(shown, list):
            kept = comments_from_json(shown)
            removed = {c.id for c in self.document.comments} - {c.id for c in kept}
            self.document.comments = kept
            for block in self.document.blocks:
                drop_comments(block, removed)
        places: dict[str, list[dict]] = {}
        for r in (changes or {}).get("commentRanges") or []:
            if (
                isinstance(r, dict)
                and isinstance(r.get("from"), int)
                and isinstance(r.get("to"), int)
            ):
                places.setdefault(str(r.get("id")), []).append(r)
        after = {c for b in self.document.blocks for c in b.comment_ids()}
        by_id = {b.id: b for b in self.document.blocks}
        for comment_id, block_id in before.items():
            if comment_id in after or comment_id in removed:
                continue
            at = places.get(comment_id)
            if at is not None:
                if self._comment_from_latex(comment_id, source, at, block_id):
                    continue
                if all(r["to"] <= r["from"] for r in at):
                    # Its words were deleted: the comment goes with them, unless they
                    # are pending deletion (Track changes on), as in the Word view.
                    block = by_id.get(block_id)
                    for w in words.get(comment_id, []) if block else []:
                        if comment_text(block, comment_id, w, struck=True):
                            break
                    continue
            block = by_id.get(block_id)
            if block is None:
                continue
            if any(comment_text(block, comment_id, w) for w in words.get(comment_id, [])):
                continue
            comment_first_word(block, comment_id)
        # Comments added in the LaTeX view (New comment, Find citations): on their words;
        # one on LaTeX commands only can't be placed, and goes.
        known = set(before) | after | removed
        data = {c.id for c in self.document.comments}
        for comment_id, at in places.items():
            if comment_id in known or comment_id not in data:
                continue
            if any(r["to"] > r["from"] for r in at) and self._comment_from_latex(
                comment_id, source, at, ""
            ):
                continue
            result.unplaced.append(comment_id)
        if result.unplaced:
            self.document.comments = [
                c for c in self.document.comments if c.id not in result.unplaced
            ]
        # The view's own LaTeX stays its own: a comment placed doesn't change it.
        by_id = {b.id: b for b in self.document.blocks}
        self.latex.sources = {
            i: (by_id[i].content_hash(), chunk)
            for i, (_, chunk) in self.latex.sources.items()
            if i in by_id
        }
        return result

    def _comment_from_latex(
        self, comment_id: str, text: str, at: list[dict], block_id: str
    ) -> bool:
        """A comment put on the words the LaTeX view says it is on, in the blocks read
        back. False when none could be found."""
        last = self.latex.last
        if last is None:
            return False
        chunks = [(i, strip(c)) for i, c in last.chunks]
        chunks.sort(key=lambda ic: ic[0] != block_id)  # its own block first
        by_id = {b.id: b for b in self.document.blocks}
        placed = False
        for r in at:
            for piece in re.split(r"\n[ \t]*\n", text[r["from"] : r["to"]]):
                if not piece.strip():
                    continue
                block = next((by_id.get(i) for i, c in chunks if piece in c and i in by_id), None)
                if block is not None and comment_text(block, comment_id, plain_text(piece)):
                    placed = True
        return placed

    def page_breaks(
        self, source: str | None, synctex: Path | None
    ) -> tuple[int, list[PageBreak]] | None:
        """(number of pages, page breaks) for the Word view, or None if the PDF was
        made from other text than the document's current LaTeX (it is out of date)."""
        last = next(
            (s for s in (self.preview_last, self.latex.last) if s and s.text == source), None
        )
        if not synctex or last is None:
            return None
        try:
            pages = lines_per_page(read_synctex(synctex))
        except OSError:
            return None
        return len(pages), breaks_from_pages(pages, last.chunk_lines())
