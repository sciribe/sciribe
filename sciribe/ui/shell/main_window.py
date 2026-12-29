"""The main window, laid out like mockup/Main.dc.html: title bar with menus,
toolbar, template label, Word or LaTeX view, right-hand panel and status bar.

Features that later phases bring are shown greyed out, with the phase named,
so the window already has its final shape.
"""

from __future__ import annotations

import asyncio
import copy
import dataclasses
import logging
import platform
import re
import sys
import time
from collections.abc import Callable
from contextlib import nullcontext
from datetime import date
from pathlib import Path
from typing import Any

from nicegui import background_tasks, ui

from sciribe import __version__
from sciribe.config.paths import app_dir
from sciribe.core import faq, guide
from sciribe.core.actions import ACTIONS, fix_latex
from sciribe.core.actions.ask import clean_edit, parse_reply
from sciribe.core.actions.suggest_abstract import DEFAULT_WORDS as DEFAULT_ABSTRACT_WORDS
from sciribe.core.actions.suggest_abstract import length_request
from sciribe.core.actions.suggest_keywords import DEFAULT_LIMIT as DEFAULT_KEYWORDS
from sciribe.core.actions.suggest_keywords import count_request
from sciribe.core.ai.blocks import describe as describe_blocks
from sciribe.core.ai.context import PaperContext, SelectionTooLong
from sciribe.core.ai.footnotes import has_markers, keep_markers, put_back_note
from sciribe.core.ai.model_ranking import Assessment, Ranking
from sciribe.core.ai.plain import blocks
from sciribe.core.ai.prompts import PromptError
from sciribe.core.ai.providers import ProviderError, ProviderUnavailable
from sciribe.core.ai.providers.base import Picture
from sciribe.core.ai.refer import (
    related_work_name,
    role_words,
    sections_from_editor,
    whole_paper,
    with_references,
    with_roles,
)
from sciribe.core.citations.citing import (
    Unusable,
    check_clause,
    cited_comment,
    comment_groups,
    find_citations,
    marker_sentences,
    sentence_at,
    sources_block,
    sources_from,
    venues,
    with_citations,
    without_citations,
)
from sciribe.core.citations.citing import notice as citing_notice
from sciribe.core.citations.literature import (
    ALLOWANCE,
    EXTRAS,
    FOUND,
    SEARCHED,
    NamedPaper,
    check_openalex_key,
    cited_details,
    confirm_named,
    find_on_topic,
    on_searches_back,
    openalex_key,
    plain,
    same_paper,
    set_openalex_key,
    used_up_text,
)
from sciribe.core.citations.literature import find as find_references
from sciribe.core.citations.lookup import by_doi
from sciribe.core.citations.references import is_entries
from sciribe.core.citations.styles import citation_setup, style_name, styles
from sciribe.core.citations.verify import Verified
from sciribe.core.citations.verify import fetch as fetch_record
from sciribe.core.citations.zotero import CONNECTED as ZOTERO_CONNECTED
from sciribe.core.citations.zotero import status as zotero_status
from sciribe.core.document.charts import Chart, draw
from sciribe.core.document.colours import palette_json
from sciribe.core.document.diff import PIECES as _PIECES
from sciribe.core.document.diff import has_latex_pieces, word_diff
from sciribe.core.document.fields import field_has_text as _field_has_text
from sciribe.core.document.fields import fields_follow
from sciribe.core.document.images import ImageRefused, image_note
from sciribe.core.document.model import (
    AUTHOR_DETAILS,
    FIGURE_NAMES,
    Block,
    Document,
    Span,
    new_id,
)
from sciribe.core.document.switching import SWITCHED, kept_fields, switch_changes
from sciribe.core.document.xref import figure_name_rewrite, name_rewrite, rename_references
from sciribe.core.language import LANGUAGES, get_language
from sciribe.core.latex.check import latex_problems, without_fence
from sciribe.core.latex.comments import plain_text
from sciribe.core.latex.problems import body_chunks
from sciribe.core.latex.style import latex_style
from sciribe.core.latex.synctex import Box, line_at, printed_lines, read_synctex, spot_of
from sciribe.core.latex.templates import (
    ALIGN_NAMES,
    BODY_ALIGNS,
    BUILT_FIELDS,
    COLOUR_RULES,
    COMING_MAGAZINE,
    COMING_SCIENTIFIC,
    DEFAULT_NEW_TEMPLATE,
    FIELD_LABELS,
    FIELD_ORDER_KEYS,
    FONTS,
    GENERAL_TEMPLATES,
    HEADING_ALIGNS,
    LABELLED_FIELDS,
    MARGIN_SIDES,
    NUMBERINGS,
    PAPERS,
    SECTION_NUMBERS,
    STATEMENT_NUMBERINGS,
    TEMPLATES,
    VALUE_NAMES,
    Template,
    built_fields,
    class_template,
    clean_values,
    custom_extras,
    custom_template,
    get_template,
    line_stretches,
    option_problem,
    pages_over,
    template_value,
    valid_value,
    with_values,
)
from sciribe.core.latex.writer import printed_cites, with_printed_citations
from sciribe.core.review.cache import cache_json, from_cache, sync_ticks
from sciribe.core.review.fulltext import key_of as full_key
from sciribe.core.review.fulltext import read_full_texts
from sciribe.core.review.judge import (
    context_text,
    judge_cited,
    judge_review,
    merge_found,
    preselect,
)
from sciribe.core.review.search import cited_cards, run_search
from sciribe.core.review.themes import max_themes, parse_themes, themes_request
from sciribe.core.review.write import (
    EXTEND_MIN_WORDS,
    check_citations,
    check_comment,
    plan,
    repair_citations,
    take_notes,
    write_text,
)
from sciribe.core.structures import not_available, unknown_keys, word_note
from sciribe.core.template_import import FileProblem, template_data
from sciribe.core.template_import import extract as extract_template
from sciribe.core.template_import.ai_read import apply_answer, parse_answer, read_request
from sciribe.core.template_import.extracted import template_name
from sciribe.core.template_import.measure import apply_measured, class_preamble, latexmk_path
from sciribe.core.template_import.measure import measure as measure_template
from sciribe.core.text import tx
from sciribe.services.ai import AIService
from sciribe.services.dictionary import PersonalDictionary
from sciribe.services.document import DocumentService
from sciribe.services.export import ExportService
from sciribe.services.hints import Hints
from sciribe.services.history import AIHistory
from sciribe.services.preview import PreviewState
from sciribe.services.recent import RecentFiles
from sciribe.services.recovery import Recovery
from sciribe.services.registration import Registration
from sciribe.services.settings import SettingsService
from sciribe.services.statistics import STATS, feature_key
from sciribe.services.support import SupportRecord
from sciribe.services.system import open_link, open_user_link
from sciribe.services.template_library import TemplateLibrary, builtin_name, name_problem
from sciribe.services.template_trial import form_text
from sciribe.services.template_trial import trial as try_template
from sciribe.services.view_state import ViewState
from sciribe.ui.components.elements import FindBar, Shortcuts, ToolbarFit, WordEditor
from sciribe.ui.dialogs import licence
from sciribe.ui.dialogs import register as register_dialog
from sciribe.ui.dialogs import support as support_dialog
from sciribe.ui.dialogs.ai_parts import confirm_download
from sciribe.ui.dialogs.ai_setup import HINT as AI_SETUP_HINT
from sciribe.ui.dialogs.ai_setup import AISetupGuide
from sciribe.ui.dialogs.authors import DETAIL_LABELS, _listed, _lower, edit_author
from sciribe.ui.dialogs.licence import linked_markdown, show_text
from sciribe.ui.dialogs.literature_review import ReviewDialog
from sciribe.ui.dialogs.more_styles import more_styles_dialog
from sciribe.ui.dialogs.palette import Palette
from sciribe.ui.dialogs.settings import SettingsDialog
from sciribe.ui.dialogs.usage import UsageDialog
from sciribe.ui.panels.ai_panel import AIPanel
from sciribe.ui.panels.history_panel import HistoryPanel
from sciribe.ui.panels.references_panel import REFERENCE_TYPES, ReferencesPanel, reference_summaries
from sciribe.ui.panels.review_panel import ReviewPanel
from sciribe.ui.safe import q
from sciribe.ui.shell import tour
from sciribe.ui.shell.export import ExportActions
from sciribe.ui.shell.files import FileActions
from sciribe.ui.shell.importer import ImportActions
from sciribe.ui.shell.keys import KeyLabels
from sciribe.ui.shell.windows import Session, Windows, window_title
from sciribe.ui.theme import (
    ASSETS,
    ASSETS_URL,
    HtmlButton,
    IconButton,
    Text,
    app_icon,
    menu_item,
    menu_note,
    menu_separator,
    submenu,
)
from sciribe.ui.views.outline_panel import OutlinePanel, OutlineState
from sciribe.ui.views.pdf_panel import (
    LIT,
    NO_PAPER,
    Action,
    PanelState,
    PdfPanel,
    ProblemLine,
)

# The values naming cross-references, and the command each is written with (step 7a-2b).
REF_NAMES = {"section_name": "ref", "table_ref_name": "ref", "equation_ref_name": "eqref"}

PLACEHOLDER = tx("window.start_writing_select_text_for")
# The opening fields (PLAN.md §2.2.2): grey text in an empty field, and the icon of
# its Insert item. Their names come from the template.
FIELD_PLACEHOLDERS = {
    "title": tx("window.title_of_the_paper"),
    "authors": "",
    "abstract": tx("window.a_short_summary_of_the"),
    "keywords": tx("window.type_a_term_press_enter"),
}


def field_props(
    template: Template, docs: DocumentService | None = None
) -> dict[str, dict[str, Any]]:
    """The Word view's facts about the template's fields, with the paper's limits
    (`docs`): the most words in the abstract and keywords in the keywords field, the
    paper's own, the template's or the defaults (the fields' tags count them)."""
    return {
        f.key: {
            "name": f.name,
            "labelText": f.label_text,
            "labelStyle": f.label,
            "labelFont": template.label_font,
            "labelHeadingAlign": template.heading_label_align,
            "titleAlign": template.title_align,
            **({"printed": list(template.author_details)} if f.key == "authors" else {}),
            "required": f.required,
            "requiredBy": template.required_by or template.name,
            "placeholder": FIELD_PLACEHOLDERS[f.key],
            "environment": template.keywords_environment if f.key == "keywords" else "",
            # acmart's \keywords{…}; \maketitle after the fields it follows (step 7c-2).
            "command": template.keywords_command if f.key == "keywords" else "",
            "beforeMaketitle": f.key in template.maketitle_after,
            "maketitle": template.maketitle_command,
            "openingBegin": template.opening_begin,
            "maxItems": f.max_items,
            "limitNote": (
                tx(
                    "window.allows_up_to",
                    name=template.name,
                    max_items=f.max_items,
                    lower=f.name.lower(),
                )
                if f.max_items
                else ""
            ),
            **({"maxWords": docs.abstract_words} if docs and f.key == "abstract" else {}),
            **(
                {"maxItems": docs.max_keywords, "limitNote": docs.keyword_note()}
                if docs and f.key == "keywords"
                else {}
            ),
        }
        for f in built_fields(template)
    }


# The paragraph style buttons (PLAN.md §2.2): key, icon, label. Title, abstract and
# keywords are fields of their own (§2.2.2), not styles.
PARAGRAPH_STYLES = [
    ("p", "text_paragraph", tx("command.format.normal")),
    ("h1", "text_header_1", tx("command.format.heading_1")),
    ("h2", "text_header_2", tx("command.format.heading_2")),
    ("h3", "text_header_3", tx("command.format.heading_3")),
]
# The paragraph styles' shortcuts (P2).
STYLE_ACTIONS = {
    "format.normal": "p",
    "format.heading_1": "h1",
    "format.heading_2": "h2",
    "format.heading_3": "h3",
}
# The files Insert → Image offers (Phase 5 step 1; SVG later).
IMAGE_TYPES = (tx("window.images_png_jpg_jpeg_pdf"),)
# The toolbar's insert buttons (PLAN.md §2.2): icon, label, the phase that brings it
# (None: there now, with its action).
INSERT_BUTTONS = [
    ("image", tx("command.insert.image"), None),
    ("table", tx("menu.insert.table"), None),
    ("math_formula", tx("menu.insert.equation"), None),
    ("citation", tx("command.insert.citation"), None),
    ("number_symbol_square", tx("command.insert.cross_reference"), None),
    ("text_footnote", tx("command.insert.footnote"), None),
]
MARK_ICONS = {
    "bold": ("text_bold", tx("command.format.bold")),
    "italic": ("text_italic", tx("command.format.italic")),
    "underline": ("text_underline", tx("command.format.underline")),
    "strike": ("text_strikethrough", tx("command.format.strike")),
    "subscript": ("text_subscript", tx("command.format.subscript")),
    "superscript": ("text_superscript", tx("command.format.superscript")),
}


TABLE_LINE_NAMES = {
    "grid": tx("window.a_grid_lines_around_every"),
    "booktabs": tx("window.three_rules_booktabs"),
    "rules": tx("window.three_rules"),
}
POSITION_NAMES = {"above": tx("window.above"), "below": tx("window.below")}


def _separator_text(name: str, number: str, separator: str) -> str:
    """A caption's label as the separator prints it: "Fig. 1.", "TABLE I, then a line"."""
    if separator == "\n":
        return tx("window.the_caption_on_the_next", name=name, number=number)
    return f"{name} {number}{separator.rstrip()}"


def closing(menu: ui.menu, handler: Callable[[], Any]) -> Callable[[], Any]:
    """A submenu's entry: the menu it opens from closes too."""

    def run() -> Any:
        menu.close()
        return handler()

    return run


def _group(name: str) -> ui.element:
    """Toolbar buttons that move into the "⋯" menu together on a narrow window."""
    return ui.element("div").classes(f"sc-tbg sc-tbg-{name}")


def _chevron() -> None:
    """The small arrow of a toolbar button that opens a menu."""
    ui.html(app_icon("chevron_down", 12), sanitize=False).classes("sc-tb-chevron")


# Shown when an AI action is asked for while another runs (one at a time).
# The selection's text when only blocks are selected (a chart, an equation: step 6a-1b).
BLOCKS_ONLY = tx("window.no_text_the_selection_is")
BLOCK_CITE_REFUSED = tx("window.find_citations_works_on_text")
BLOCKS_ONLY_EDIT = tx("window.ask_can_explain_a_figure")
AI_BUSY = tx("window.wait_for_the_ai_to")
LATEX_SYNC_DELAY = 1.0  # seconds after typing in the LaTeX view


# How many times the layout note shows for each template (PLAN.md §2.3, signal 2).
LAYOUT_NOTE_TIMES = 3


def _number(n: int) -> str:
    return f"{n:,}"


# The prompts of the citing actions: the claims, the papers judged, the papers the model
# knows (step 8c-2c increment 3).
CITING_PROMPTS = ("find_claims", "judge_papers", "name_papers")
WRITTEN_KEPT = 0.5  # of a written review's words still in its section, else Write is back
REVIEW_SYNC_DELAY = 3.0  # seconds after an edit before a written review looks again


CATEGORIES = ("General", "Scientific", "Magazine")  # the template menu's groups


class OpenAlexUsedUp(Exception):
    """OpenAlex's searches ran out during a citing run that the setting says to stop."""


class MainWindow:
    def __init__(
        self,
        session: Session,
        windows: Windows,
        ai: AIService,
        settings: SettingsService,
        recent: RecentFiles,
        recovery: Recovery,
        view_state: ViewState,
        hints: Hints | None = None,
        support: SupportRecord | None = None,
    ) -> None:
        self.session = session
        self.windows = windows
        self.view_state = view_state
        self.hints = hints or Hints()
        self.support = support or SupportRecord()
        self.registration = Registration()
        self._asking_name = False  # the name for a paper that tracks changes, being asked
        self.dictionary = PersonalDictionary()  # spellcheck's Add to dictionary
        self.docs = session.docs
        self.preview = session.preview
        # The PDF's citations in the paper's style when it isn't the template's (§3, 6a-2)
        self.preview.prepare = self._print_citations
        self.preview.key = lambda: self.docs.citation_style
        self.settings = settings
        self.library = TemplateLibrary()  # the user's own templates (step 7b-2b)
        self.recovery = recovery
        self.keys = KeyLabels(settings)
        self.files = FileActions(
            session,
            windows,
            settings,
            recent,
            recovery,
            show_document=self._show_document,
            sync_editors=self._sync_editors,
        )
        self.ai = ai
        self.closing = False  # "Save changes?" is being asked before the window closes
        self.view = "Word"
        self._fixing = False  # Fix with AI running (Phase 9 step 9d)
        self.recent = recent
        self.exporter = ExportActions(self, ExportService(self.docs, self.preview))
        self.importer = ImportActions(self)
        self.exporter.service.print_citations = lambda cites: self.word.call(
            "printCitations", cites, timeout=10
        )
        self._boxes: tuple[Any, list[Box]] = (None, [])  # the preview's printed lines (9e)
        self.show_pending = True  # the preview's Show pending changes (PLAN.md §2.3)
        # Review → Show comments / Show resolved comments, for this window.
        self.comments_shown = True
        self.resolved_shown = False
        # The AI tab's answer cards by their passage's id, for Add as comment.
        self.answer_cards: dict[str, Any] = {}
        self.latex_dirty = False
        self.setting_latex = False
        self.latex_timer: ui.timer | None = None
        self.ai_task: asyncio.Task | None = None
        self.history = AIHistory()  # this window's AI actions (PLAN.md §2.4)
        self.ai_problem = None  # why AI can't be used now (AIService.readiness)
        self.stats: dict[str, Any] = {}
        self.pages: int | None = None
        self._build()
        self._edit_items()
        self.tour = tour.Tour(self)

    # ------------------------------------------------------------------ layout
    def _build(self) -> None:
        with ui.column().classes("w-full gap-0 no-wrap").style("height:100vh") as self.root:
            self._build_titlebar()
            self._build_toolbar()
            with (
                ui.splitter(reverse=True, value=36, limits=(18, 80))
                .classes("w-full")
                .style("flex:1; min-height:0") as self.splitter
            ):
                # A grip on the divider shows that it can be dragged (PLAN.md §2.3).
                with self.splitter.separator:
                    ui.element("div").classes("sc-split-grip").props(
                        f'title="{q(tx("window.drag_to_resize_the_preview"))}"'
                    )
                with self.splitter.before:
                    # The outline panel (PLAN.md §2.4, step 11) at the left of the editor.
                    with ui.element("div").classes("w-full h-full flex no-wrap"):
                        self.outline = OutlinePanel(self._outline_state_changed)
                        with ui.element("div").classes("h-full").style("flex:1;min-width:0"):
                            self._build_editors()
                with self.splitter.after:
                    template = self.docs.template
                    self.panel = PdfPanel(
                        self.preview,
                        self.splitter,
                        template_name=template.name,
                        strip_label=tx(
                            "window.col", short_name=template.short_name, columns=template.columns
                        ),
                        on_state_change=self._panel_state_changed,
                        on_popout=self._popout,
                        on_pages=self._pages_changed,
                        pdf_url=lambda version: f"/preview/{self.session.id}/{version}.pdf",
                        on_show_pending=self._show_pending,
                        on_change_click=self.show_change,
                    )
                    self.panel.explain = self._explain_problem
                    self.panel.sync_click = self.sync_click
                    self.panel.export_pdf = lambda: background_tasks.create(
                        self.exporter.export("pdf")
                    )
                    self.panel.on_paper = self._show_export_item
                    self.ai_panel = AIPanel(self.panel.ai_area)
                    self.history_panel = HistoryPanel(
                        self.panel.history_area,
                        self.history,
                        on_show=self._history_show,
                        on_reject=self._history_reject,
                        on_save_changed=self._history_save,
                    )
                    self.history.on_change = self._history_changed
                    self.review_panel = ReviewPanel(
                        self.panel.review_area,
                        on_cancel=self._close_lit,
                        on_write=self._review_write,
                        on_again=lambda: self._open_review(again=True),
                        on_also=lambda: self._open_review(again=True, also=True),
                        on_change=self._review_keep,
                        on_search=lambda: self._open_review(),
                        on_step=self._review_step,
                    )
                    self.panel.on_tab = self._tab_shown
                    self.review_task: asyncio.Task | None = None
                    self.review_step = ""  # the step in the status bar while it runs
                    self.review_ctx: dict = {}  # the search's choices and paper data (9d)
                    self.review_change = ""  # the review's text waiting, its change id
                    self.review_sync_timer: ui.timer | None = None  # a written review's check
                    self.full_texts: dict = {}  # full texts read this session (9d-2)
                    self._load_history()
                    self._load_review()
                    # The user's free OpenAlex key, from the keychain (step 8c-2c).
                    set_openalex_key(self.ai.secrets.get("openalex") or "")
                    on_searches_back(self._searches_back)
                    self.references_panel = ReferencesPanel(
                        self.panel.references_area,
                        references=lambda: self.docs.document.references,
                        add=self.docs.add_references,
                        add_items=self.docs.add_items,
                        is_entries=is_entries,
                        look_up=lambda text: find_references(text, self._extras()),
                        look_topic=lambda text, extras=None: find_on_topic(
                            text, self._extras() if extras is None else extras
                        ),
                        offline=lambda: bool(self.ai.connection and self.ai.connection.offline),
                        remove=self.docs.remove_reference,
                        remove_citations=lambda key, item, index: self.word.call(
                            "removeReference", key, item, index
                        ),
                        go_to=lambda key: self.word.run_method("goToCitation", key),
                        on_removed=self._reference_removed,
                        edit=self.docs.edit_reference,
                        apply_edit=lambda before, after, index: self.word.call(
                            "editReference", before, after, index
                        ),
                        swap=self.docs.swap_reference,
                        change_references=lambda ops, renames: self.word.call(
                            "changeReferences", ops, renames
                        ),
                        log_added=self._references_added,
                        pick_file=self._pick_references,
                        on_changed=self._references_changed,
                        plugin_on=lambda key: bool(
                            getattr(self.settings.get("app").plugins, key, False)
                        ),
                        open_plugins=lambda key="": self._open_settings("plugins", key),
                        shown=lambda: (
                            self.panel.references_area.visible and self.panel.state != "minimized"
                        ),
                        literature=lambda: self.settings.get("app").literature,
                        open_sources=lambda key="": self._open_settings("references", key),
                        openalex_ready=lambda: bool(openalex_key()),
                        stop_used_up=self._stop_used_up,
                        verified=Verified(app_dir() / "verified.json"),
                        fetch_record=lambda key: fetch_record(
                            key, open_library="openlibrary" in self._extras()
                        ),
                        notify_bad=lambda text, keys: self.word.run_method(
                            "toast", text, "Show", "show_reference:" + ",".join(keys)
                        ),
                        by_doi=by_doi,
                    )
                    self.references_panel.render()
            self._build_statusbar()
            # A refused AI result in the LaTeX view, with ↻ (step 10b).
            self.refusal = ui.element("div").classes("sc-refusal")
            self.refusal.visible = False

        self._unsubscribe = self.preview.subscribe(self._preview_changed)
        if self.registration.pending:  # asked to join from here: has the owner said yes?
            background_tasks.create(self.registration.check())
        self._unsubscribe_settings = self.settings.bus.subscribe(
            "settings.changed", self._settings_changed
        )
        self.shortcuts = Shortcuts(self.keys.bindings("window"), on_action=self._shortcut)
        self._client = ui.context.client  # for notes from background tasks
        ui.context.client.on_connect(self._connected)
        ui.context.client.on_disconnect(self._closed)
        self.session.page = self
        self.files.labels.append(self._show_name)
        self.files.start()
        self._preview_word(immediately=True)

    async def _connected(self) -> None:
        # The LaTeX view gets the Word view's right-click menu (Cut, Copy, Paste).
        self.word.run_method("attachLatexMenu", self.latex.id)
        self.word.run_method("attachOutline", self.outline.body.html_id)
        self._send_references()
        self.outline.set_state(self._remembered_outline(), quiet=True)
        self.word.run_method("outlineShown")
        panel = self.settings.get("editor").preview.panel
        if panel != "normal":
            self.panel.set_state(panel)
        await self._switch_view(self._starting_view())
        self._send_review()
        self._send_comments_shown()
        if self.docs.path is None and self.docs.is_untouched:
            self._explain_template()  # a new paper: its template was just applied
        report = getattr(self.session, "import_report", None)
        if report is not None:  # imported into this new window: its summary (Phase 11)
            self.session.import_report = None
            self.importer.report(report)
        background_tasks.create(self._charts_up_to_date())
        # The licence terms first (once, and when they change); then the rest of the start.
        first_start = not licence.accepted()
        licence.ask_first(lambda: self._started(first_start))

    def _started(self, first_start: bool = False) -> None:
        busy = first_start  # other windows at this start: Support Sciribe waits
        if not self.recovery.offered:  # copies left by a crash, offered once per start
            self.recovery.offered = True
            busy = self.files.offer_recovery(self._restore) or busy
        # The first start: AI is set up first, then the tour is offered (once).
        offer = None
        if first_start and self.hints.due(tour.TOUR_HINT, 1):
            self.hints.shown(tour.TOUR_HINT)
            offer = lambda: tour.offer(self._take_tour)  # noqa: E731
            busy = True
        if self.hints.due(AI_SETUP_HINT, 1):
            self._open_ai_setup(first=True, then=offer)
            busy = True
        elif offer:
            offer()
        if self.session.start_tour:  # opened by Take the tour with the sample paper
            self.session.start_tour = False
            background_tasks.create(self.tour.go(0))
            busy = True
        if not busy and self.support.due():  # the first window of a start only
            support_dialog.show(self.support, asked=True)
        self.support.asked_this_start = True
        background_tasks.create(self._check_ai())
        self._watch_connection()
        self._follow_statistics()
        ui.timer(3600, lambda: background_tasks.create(STATS.send_due()))
        background_tasks.create(STATS.send_due())  # at most once a day
        if self.ai.ollama and self.ai.ollama.notice:
            ui.notify(self.ai.ollama.notice)
            self.ai.ollama.notice = ""
        if self.settings.errors:
            problems = "\n".join(f"• {e}" for e in self.settings.errors)
            ui.notify(
                tx("window.some_settings_could_not_be", problems=problems),
                type="warning",
                multi_line=True,
                close_button=tx("common.ok"),
                timeout=0,
            )

    # -------------------------------------------------------------- settings
    async def _shortcut(self, action: str) -> None:
        """A window shortcut was pressed (PLAN.md §2.5; the keys are in keybindings.yaml)."""
        STATS.count(feature_key("shortcut", action))  # anonymous, opt-in (P5c)
        if action == "file.new":
            self._new_document()
        elif action == "file.open":
            await self.files.open()
        elif action == "file.save":
            await self.files.save()
        elif action == "file.save_as":
            await self.files.save_as()
        elif action == "file.close":
            await self.request_close()
        elif action == "file.export":
            await self.exporter.export()
        elif action == "app.settings":
            self._open_settings()
        elif action == "edit.find":
            self.find.open()
        elif action == "edit.replace":
            self.find.open(replace=True)
        elif action == "edit.find_next":
            self.find.next()
        elif action == "edit.find_previous":
            self.find.previous()
        elif action == "view.switch":
            await self._switch_view("LaTeX" if self.view == "Word" else "Word")
        elif action == "view.outline":
            self.outline.toggle()
        elif action == "view.show_in_pdf":
            await self._show_in_pdf()
        elif action == "help.palette":
            self._open_palette()
        elif action == "review.track_changes":
            await self._toggle_tracking()
        elif action == "insert.image":
            await self._insert_image()
        elif action == "insert.cross_reference":
            self._insert_cross_reference()
        elif action in STYLE_ACTIONS:
            await self._set_style(STYLE_ACTIONS[action], toggle=False)
        elif action == "format.bullet_list":
            await self._toggle_list("bullet")
        elif action == "format.numbered_list":
            await self._toggle_list("ordered")

    # ------------------------------------------------------------------ outline
    def _remembered_outline(self) -> OutlineState:
        return self.view_state.get(self.docs.document.id).get("outline") or "minimized"

    def _outline_state_changed(self, state: OutlineState) -> None:
        """The outline panel (PLAN.md §2.4, step 11) minimized, opened or expanded:
        remembered for the paper, as its view is."""
        self.view_state.update(self.docs.document.id, outline=state)
        if state != "minimized":
            self.word.run_method("outlineShown")

    def _open_palette(self) -> None:
        with self.root:  # not inside the Help menu
            self.palette.open()

    def _open_settings(self, section: str = "general", focus: str = "") -> None:
        # In the window's root, not where the click came from: the model menu, which
        # holds "Set up models", is rebuilt when the model changes, and would take the
        # dialog with it.
        with self.root:
            SettingsDialog(self.settings, self.ai, section, focus)

    def _open_ai_setup(
        self,
        page: str = "choose",
        reason: str = "",
        first: bool = False,
        then: Callable[[], Any] | None = None,
    ) -> None:
        if AISetupGuide.open_now:
            return

        def closed() -> None:
            background_tasks.create(self._check_ai())
            if then:
                then()

        with self.root:  # as Settings: not inside a menu that may be rebuilt
            AISetupGuide(
                self.settings,
                self.ai,
                self.hints,
                page=page,
                reason=reason,
                first=first,
                on_close=closed,
            )

    def _show_usage(self) -> None:
        if self.ai.usage:
            with self.root:
                UsageDialog(self.ai.usage)

    # -------------------------------------------------------------- offline
    def _watch_connection(self) -> None:
        """The window's own online/offline signal goes to the app's connection monitor,
        which tells every window when the state changes (PLAN.md §2.8)."""
        self._show_openalex()  # not a connection matter, but sent with it at the start
        monitor = self.ai.connection
        if monitor is None:
            return
        ui.on("sc_online", lambda e: monitor.window_signal(bool(e.args)))
        ui.run_javascript(
            "const tell = () => emitEvent('sc_online', navigator.onLine);"
            "window.addEventListener('online', tell); window.addEventListener('offline', tell);"
            "if (!navigator.onLine) tell();"
        )
        monitor.listeners.append(self._show_offline)
        self._show_offline()

    # The actions that need the user's free OpenAlex key (step 8c-2c): clickable, opening
    # its setup, as the AI actions open theirs.
    NEEDS_OPENALEX = {"find_citations": "Find citations", "refine_cite": "Refine & cite"}

    def _openalex_missing(self) -> bool:
        """No key, or OpenAlex switched off in Settings: the citing actions open its row."""
        return not openalex_key() or not self.settings.get("app").literature.openalex

    def _named_candidate(self, item: dict | None) -> dict | None:
        """A paper the AI named and a record confirmed, as a candidate: the paper's own
        reference when it has it; none retracted or without an ID (as the search's)."""
        if item is None:
            return None
        own = next((r for r in self.docs.document.references if same_paper(r, plain(item))), None)
        if own:
            item = dict(own, **{FOUND: dict(item.get(FOUND) or {}, where="own")})
        kept = self.references_panel.citable([item])
        return kept[0] if kept else None

    def _stop_used_up(self) -> bool:
        """The setting: work needing OpenAlex refused once its searches are used up."""
        return bool(self.settings.get("app").literature.stop_when_used_up)

    def _searches_back(self) -> None:
        """OpenAlex answered with searches available: the setting goes back on (decided
        2026-12-19), however it was turned off while they were used up."""
        if not self._stop_used_up():
            self.settings.set("app", ("literature", "stop_when_used_up"), True)

    def _refuse_used_up(self, name: str) -> None:
        """Refused: said, and Settings opens on the OpenAlex row with the setting."""
        ui.notify(f"{name}: {used_up_text()}", type="warning", multi_line=True)
        self._open_settings("references", "openalex")

    def _ran_out(self) -> Callable[[], bool]:
        """For one run: whether OpenAlex refused a search since it started (and the
        setting says to stop then)."""
        start = ALLOWANCE.refused
        return lambda: self._stop_used_up() and ALLOWANCE.refused > start

    def _show_openalex(self) -> None:
        notes = {}
        if self._openalex_missing():
            why = (
                tx("window.needs_a_free_openalex_key")
                if not openalex_key()
                else tx("window.needs_openalex_switched_off_in")
            )
            notes = {key: f"{name}: {why}" for key, name in self.NEEDS_OPENALEX.items()}
        self.word.run_method("setAiNotes", notes)

    def _show_offline(self) -> None:
        """Grey what can't run offline, with the reason; the status bar says Offline."""
        monitor = self.ai.connection
        self.offline_label.visible = bool(monitor and monitor.offline)
        self.word.run_method("setAiOffline", self.ai.offline_reasons())
        if getattr(self, "style_menu", None) is not None:
            self._show_citation_style()  # More styles… needs the internet
        if getattr(self, "references_panel", None) is not None:
            self.references_panel.verify_soon(again=True)  # back online: check what wasn't

    async def _change_model(self) -> None:
        """AI → Change model (and the model menu's *Set up models*): the setup guide's
        first page (cloud or this computer) while AI isn't set up, otherwise Settings → AI."""
        problem = await self._check_ai()
        if problem:  # not set up: start from the choice, cloud or this computer
            self._open_ai_setup("choose")
        else:
            self._open_settings("ai")

    async def _check_ai(self):
        """Whether AI can be used now; the toolbar, the AI menu and the status bar say
        so (PLAN.md §8.2)."""
        problem = await self.ai.readiness()
        if problem != self.ai_problem:
            self.ai_problem = problem
            self._show_model()
        if problem is None:  # the model menu's list ready before it is first opened
            await self._fill_model_menu()
        return problem

    async def _ai_ready(self) -> bool:
        """Before an AI action: if AI isn't ready, the guide opens where it fixes it."""
        problem = await self._check_ai()
        if problem:
            self._open_ai_setup(problem.page, problem.reason)
        return problem is None

    def _extras(self) -> set[str]:
        """The literature sources searched besides Crossref (Settings, step 7a)."""
        chosen = self.settings.get("app").literature
        return {key for key in EXTRAS if getattr(chosen, key, True)}

    def _settings_changed(self, file: str, path: tuple) -> None:
        if file in ("ai", "ollama"):
            self._show_model()
            background_tasks.create(self._check_ai())
            if self.ai.connection:
                self.ai.connection.check_now()  # what needs the internet may have changed
                self._show_offline()
        if file == "app":
            self._show_language()
            if path[:1] == ("plugins",):
                self.references_panel.plugins_changed()
            if path[:1] == ("literature",):
                if path == ("literature", "key"):  # the OpenAlex key saved or removed
                    set_openalex_key(self.ai.secrets.get("openalex") or "")
                self._show_openalex()  # the key, or OpenAlex switched on or off
                self.references_panel.sources_changed()
        if (file, path) == ("app", ("review", "your_name")) and not self._your_name():
            self._tracking_off(tx("window.track_changes_needs_your_name"))
        if file in ("app", "ai"):
            self._send_review()
        if (file, path) == ("app", ("saving", "autosave")):
            self.files.set_autosave(self.settings.get("app").saving.autosave)
        if (file, path) == ("app", ("privacy", "statistics")):
            self._follow_statistics()
        if file == "keybindings":
            self.keys.refresh()
            self.shortcuts.set_bindings(self.keys.bindings("window"))
            self.word.run_method("setShortcuts", self._editor_keys())

    def _show_model(self) -> None:
        """The model and where it runs, from the provider (PLAN.md §8.1)."""
        model, provider = self.ai.model, self.ai.provider
        name, local = provider.name, provider.local
        icon = "lock_closed" if local else "cloud"
        where = (
            tx("window.on_this_computer", name=name)
            if local
            else tx("window.in_the_cloud", name=name)
        )
        self.ai_button_icon.content = app_icon(icon, 20)
        self.ai_button_label.text = model
        self.ai_button.props(f'title="{q(tx("toolbar.ai_model_title", model=model, where=where))}"')
        self.ai_menu_model.text = tx(
            "menu.ai.model_local" if local else "menu.ai.model_cloud", model=model, provider=name
        )
        kept = getattr(self, "_menu_ranking", None)
        self._show_model_menu(kept[1] if kept and kept[0] == self.ai.provider_key else None)
        self.ai_status_icon.content = app_icon(icon, 14)
        # The icon says local or cloud; the provider is named only where the text goes.
        self.ai_status_text.text = tx(
            "status.model_local" if local else "status.model_cloud", model=model, provider=name
        )
        full = tx(
            "status.model_tip_local" if local else "status.model_tip_cloud",
            model=model,
            provider=name,
        )
        if self.ai_problem:  # not set up: say so rather than name a model that can't run
            why = self.ai_problem.reason.replace('"', "'")
            self.ai_button_icon.content = app_icon("warning", 20)
            self.ai_button_label.text = tx("window.set_up_ai")
            self.ai_button.props(f'title="{q(tx("toolbar.ai_not_set_up_title", why=why))}"')
            self.ai_menu_model.text = tx("menu.ai.no_model")
            self.ai_status_icon.content = app_icon("warning", 14)
            self.ai_status_text.text = full = tx("status.ai_not_set_up", why=why)
        self.ai_model_line.props(f'title="{q(full)}"')

    def _build_titlebar(self) -> None:
        self.palette = Palette()  # collects the menus' commands as they are built (P3)
        with ui.element("div").classes("sc-titlebar w-full"):
            # The app's icon goes here (a later increment); the file name is in the title bar.
            with HtmlButton(tx("menu.file.title")), self.palette.group(tx("menu.file.title")):
                with ui.menu().classes("sc-menu") as file_menu:
                    self.keys.menu_item(
                        tx("command.file.new"), "file.new", self._new_document, icon="document_add"
                    )
                    self.keys.menu_item(
                        tx("command.file.open"), "file.open", self.files.open, icon="folder_open"
                    )
                    self.files.build_recent(file_menu)
                    if self.windows.native:  # a browser tab is closed by the browser
                        # No shortcut by default (the user, P2); one can be set in Settings.
                        self.keys.menu_item(
                            tx("command.file.close"),
                            "file.close",
                            self.request_close,
                            icon="dismiss",
                        )
                    menu_separator()
                    self.files.build_menu_items(self.keys)
                    menu_separator()
                    menu_item(
                        tx("menu.file.import"),
                        lambda: self.importer.run(),
                        icon="arrow_import",
                    )
                    self.export_item = self.keys.menu_item(
                        tx("menu.file.export"),
                        "file.export",
                        lambda: self.exporter.export(),
                        icon="arrow_export_ltr",
                    )
                    menu_separator()
                    menu_item(tx("menu.file.template"), self._template_dialog, icon="document_edit")
                    self.keys.menu_item(
                        tx("command.app.settings"),
                        "app.settings",
                        self._open_settings,
                        icon="settings",
                    )
            with HtmlButton(tx("menu.edit.title")), self.palette.group(tx("menu.edit.title")):
                with ui.menu().classes("sc-menu").props("no-refocus"):
                    # Both views: the editor that is shown undoes its own changes.
                    self.keys.menu_item(
                        tx("command.edit.undo"),
                        "edit.undo",
                        lambda: self.word.run_method("undo"),
                        icon="arrow_undo",
                    )
                    self.keys.menu_item(
                        tx("command.edit.redo"),
                        "edit.redo",
                        lambda: self.word.run_method("redo"),
                        icon="arrow_redo",
                    )
                    menu_separator()
                    # These work in both views; _edit_items connects them to the editors.
                    self.edit_items = {
                        command: self.keys.menu_item(label, action, icon=icon)
                        for command, label, action, icon in [
                            ("cut", tx("command.edit.cut"), "edit.cut", "cut"),
                            ("copy", tx("command.edit.copy"), "edit.copy", "copy"),
                            ("paste", tx("command.edit.paste"), "edit.paste", "clipboard_paste"),
                            ("pastePlain", tx("command.edit.paste_plain"), "edit.paste_plain", ""),
                            (
                                "selectAll",
                                tx("command.edit.select_all"),
                                "edit.select_all",
                                "select_all_on",
                            ),
                        ]
                    }
                    menu_separator()
                    for label, action, handler, icon in [
                        (tx("command.edit.find"), "edit.find", lambda: self.find.open(), "search"),
                        (
                            tx("command.edit.replace"),
                            "edit.replace",
                            lambda: self.find.open(replace=True),
                            "text_replace",
                        ),
                        # Find next and Find previous: their keys and the find bar's arrows.
                    ]:
                        self.keys.menu_item(label, action, handler, icon=icon)
            with HtmlButton(tx("menu.insert.title")), self.palette.group(tx("menu.insert.title")):
                self._insert_menu()
            with HtmlButton(tx("menu.format.title")), self.palette.group(tx("menu.format.title")):
                self._format_menu()
            with HtmlButton(tx("menu.view.title")), self.palette.group(tx("menu.view.title")):
                self._view_menu()
            # No Layout menu: the template, page numbers, header and footer are all in
            # the template dialog, opened from the template bar (PLAN.md §2.9).
            with (
                HtmlButton(tx("menu.references.title")),
                self.palette.group(tx("menu.references.title")),
            ):
                # The reference list as a whole; citing at the cursor is in Insert.
                # The citation style also in the template bar.
                with ui.menu().classes("sc-menu") as refs_menu:
                    menu_item(
                        tx("menu.references.manage"),
                        lambda: self.panel.show_tab("References"),
                        icon="library",
                    )
                    menu_item(tx("menu.references.add"), self._add_reference, icon="book_add")
                    menu_item(
                        tx("menu.references.import"), self._import_references, icon="arrow_import"
                    )
                    menu_item(tx("menu.references.tidy"), self._tidy_references, icon="wrench")
                    menu_separator()
                    self._citation_style_submenu(refs_menu)
            with HtmlButton(tx("menu.review.title")), self.palette.group(tx("menu.review.title")):
                with ui.menu().classes("sc-menu"):
                    # What waits for a decision in the text, whoever made it (PLAN.md §2.4).
                    # Track changes is also a toolbar button; both show whether it is on (a
                    # tick here in place of the icon).
                    self.track_menu_item = self.keys.menu_item(
                        tx("command.review.track_changes"),
                        "review.track_changes",
                        self._toggle_tracking,
                        icon="document_edit",
                    )
                    menu_separator()
                    # Changes are shown and resolved in both views (step 10a).
                    self.review_items = [
                        self.keys.menu_item(
                            tx("command.review.previous_change"),
                            "review.previous_change",
                            lambda: self._go_to_change(-1),
                            icon="chevron_up",
                        ),
                        self.keys.menu_item(
                            tx("command.review.next_change"),
                            "review.next_change",
                            lambda: self._go_to_change(1),
                            icon="chevron_down",
                        ),
                        self.keys.menu_item(
                            tx("command.review.accept_change"),
                            "review.accept_change",
                            lambda: self._decide_at_cursor(True),
                            icon="checkmark",
                        ),
                        self.keys.menu_item(
                            tx("command.review.reject_change"),
                            "review.reject_change",
                            lambda: self._decide_at_cursor(False),
                            icon="dismiss",
                        ),
                        menu_item(
                            tx("menu.review.accept_all"),
                            lambda: self._resolve_all(True),
                            icon="document_checkmark",
                        ),
                        menu_item(
                            tx("menu.review.reject_all"),
                            lambda: self._resolve_all(False),
                            icon="document_dismiss",
                        ),
                    ]
                    menu_separator()
                    # Comments (PLAN.md §2.4): cards beside the text, in both views.
                    self.keys.menu_item(
                        tx("command.review.new_comment"),
                        "review.new_comment",
                        self._new_comment,
                        icon="comment",
                    )
                    self.show_comments_item = menu_item(
                        tx("menu.review.show_comments"), self._toggle_comments, icon=""
                    )
                    self.show_resolved_item = menu_item(
                        tx("menu.review.show_resolved"), self._toggle_resolved, icon=""
                    )
            with HtmlButton(tx("menu.ai.title")), self.palette.group(tx("menu.ai.title")):
                self._ai_menu()  # the toolbar's AI button only switches the model
            with (
                HtmlButton(tx("menu.help.title")) as self.help_button,
                self.palette.group(tx("menu.help.title")),
            ):
                with ui.menu().classes("sc-menu"):
                    menu_item(tx("menu.help.tour"), self._take_tour, icon="map")
                    menu_item(tx("menu.help.guide"), lambda: self._guide(), icon="book_open")
                    self.keys.menu_item(
                        tx("command.help.palette"),
                        "help.palette",
                        self._open_palette,
                        icon="key_command",
                    )
                    menu_item(tx("menu.help.faq"), self._faq, icon="question_circle")
                    menu_item(
                        tx("menu.help.shortcuts"),
                        lambda: self._open_settings("shortcuts"),
                        icon="keyboard",
                    )
                    menu_separator()
                    menu_item(tx("menu.help.licence"), licence.show, icon="certificate")
                    menu_item(tx("menu.help.about"), self._about, icon="info")
                    menu_item(
                        tx("menu.help.support"),
                        lambda: support_dialog.show(self.support),
                        icon="heart",
                    )
                    menu_item(tx("menu.help.register"), self._register, icon="")
            # Settings at the right end (Plugins is one of its pages).
            ui.element("div").classes("grow")
            IconButton("settings", tx("command.app.settings"), self._open_settings).props(
                f'title="{q(self.keys.tip(tx("command.app.settings"), "app.settings"))}"'
            )

    def _insert_menu(self) -> None:
        """Everything that adds something at the cursor, in both views (PLAN.md §2.5)."""
        # The opening fields are not here: a removed field is put back with the "+"
        # button left in its place in the Word view (PLAN.md §2.2.2).
        with ui.menu().classes("sc-menu").props("no-refocus"):
            for group in [
                [
                    ("table", "table"),
                    ("chart", "data_bar_vertical"),
                ],
                [
                    ("equation", "math_formula"),
                    ("algorithm", "flowchart"),
                    ("statement", "theorem_proof"),
                ],
            ]:
                if group[0][0] == "table":
                    self.keys.menu_item(
                        tx("command.insert.image"), "insert.image", self._insert_image, icon="image"
                    )
                actions = {
                    "table": self._insert_table,
                    "equation": self._insert_equation,
                    "statement": self._insert_statement,
                    "algorithm": self._insert_algorithm,
                    "chart": self._insert_chart,
                }
                for key, icon in group:
                    menu_item(tx(f"menu.insert.{key}"), actions[key], icon=icon)
                menu_separator()
            self.keys.menu_item(
                tx("command.insert.citation"),
                "insert.citation",
                self._insert_citation,
                icon="citation",
            )
            # Quotation is in Format (it formats paragraphs).
            self.keys.menu_item(
                tx("command.insert.cross_reference"),
                "insert.cross_reference",
                self._insert_cross_reference,
                icon="number_symbol_square",
            )
            self.keys.menu_item(
                tx("command.insert.footnote"),
                "insert.footnote",
                self._insert_footnote,
                icon="text_footnote",
            )
            self.keys.menu_item(
                tx("command.insert.link"), "insert.link", self._insert_link, icon="link"
            )
            menu_separator()
            self.keys.menu_item(
                tx("command.insert.page_break"),
                "insert.page_break",
                self._insert_page_break,
                icon="document_page_break",
            )
            # Two-column templates only (Phase 5 step 7c); the template's columns say why.
            columns = self.docs.template.columns
            self.keys.menu_item(
                tx("command.insert.column_break"),
                "insert.column_break",
                self._insert_column_break if columns > 1 else None,
                soon=None
                if columns > 1
                else tx("menu.insert.one_column", template=self.docs.template.name),
                icon="text_arrow_down_right_column",
            )

    def _format_menu(self) -> None:
        """Everything the toolbar's formatting buttons do (the menu bar is the complete
        list, PLAN.md §2.5), in both views."""
        with ui.menu().classes("sc-menu").props("no-refocus") as top:
            for key, icon, label in PARAGRAPH_STYLES:
                action = next(a for a, v in STYLE_ACTIONS.items() if v == key)
                self.keys.menu_item(
                    label, action, lambda k=key: self._set_style(k, toggle=False), icon=icon
                )
            menu_separator()
            for mark, (icon, label) in MARK_ICONS.items():
                self.keys.menu_item(
                    label, f"format.{mark}", lambda m=mark: self._toggle_mark(m), icon=icon
                )
            menu_separator()
            for kind, label, none_label, icon in (
                ("text", tx("menu.format.text_colour"), tx("menu.format.automatic"), "text_color"),
                (
                    "highlight",
                    tx("menu.format.highlight"),
                    tx("menu.format.no_highlight"),
                    "highlight",
                ),
            ):
                with submenu(label, icon):
                    for colour in palette_json()[kind]:
                        menu_item(
                            colour["label"],
                            closing(top, lambda k=kind, n=colour["name"]: self._menu_colour(k, n)),
                            icon=None,
                        )
                    menu_separator()
                    menu_item(
                        none_label,
                        closing(top, lambda k=kind: self._menu_colour(k, None)),
                        icon=None,
                    )
            menu_separator()
            self.keys.menu_item(
                tx("command.format.bullet_list"),
                "format.bullet_list",
                lambda: self._toggle_list("bullet"),
                icon="text_bullet_list_ltr",
            )
            self.keys.menu_item(
                tx("command.format.numbered_list"),
                "format.numbered_list",
                lambda: self._toggle_list("ordered"),
                icon="text_number_list_ltr",
            )
            self.keys.menu_item(
                tx("command.format.quotation"),
                "format.quotation",
                self._insert_quotation,
                icon="text_quote",
            )
            with submenu(tx("menu.format.alignment"), "text_align_justify"):
                for key, name in ALIGN_NAMES.items():
                    menu_item(
                        name,
                        closing(top, lambda k=key: self._set_align(k)),
                        icon=f"text_align_{key}",
                    )
                menu_separator()
                menu_item(
                    tx("menu.format.follow_template"),
                    closing(top, lambda: self._set_align(None)),
                    icon="",
                )

    async def _menu_colour(self, kind: str, name: str | None) -> None:
        """Format → Text colour or Highlight: as the toolbar's palette, which then applies
        the same colour."""
        self.last_colour[kind] = name
        self._show_colour(kind)
        if self.view != "Word":
            self.word.run_method("latexColour", kind, name)
            return
        await self.word.call("setColour", kind, name)

    def _view_menu(self) -> None:
        """The views and panels (PLAN.md §2.5)."""
        with ui.menu().classes("sc-menu").props("no-refocus"):
            self.keys.menu_item(
                tx("command.view.switch"),
                "view.switch",
                lambda: self._switch_view("LaTeX" if self.view == "Word" else "Word"),
                icon="",
            )
            self.keys.menu_item(
                tx("menu.view.outline"),
                "view.outline",
                lambda: self.outline.toggle(),
                icon="panel_left",
            )
            menu_separator()
            menu_item(
                tx("menu.view.preview_panel"), lambda: self.panel.toggle(), icon="panel_right"
            )
            if self.windows.native:
                menu_item(tx("menu.view.popout"), self._popout, icon="open")
            self.keys.menu_item(
                tx("command.view.show_in_pdf"), "view.show_in_pdf", self._show_in_pdf, icon=""
            )
            menu_separator()
            for tab in ("Preview", "AI", "References", "Assets", "History"):
                menu_item(
                    tx(f"panel.{tab.lower()}"), lambda tab=tab: self.panel.show_tab(tab), icon=""
                )

    def _citation_style_submenu(self, top: ui.menu) -> None:
        """References → Citation style: the same choice as the template bar's dropdown."""
        menu = submenu(tx("menu.references.citation_style"), "")
        menu.palette_skip = True  # choices, not commands (the palette, P3)
        menu.on("before-show", lambda: self._fill_style_submenu(menu, top))
        self._fill_style_submenu(menu, top)

    def _fill_style_submenu(self, menu: ui.menu, top: ui.menu) -> None:
        menu.clear()
        with menu:
            self._style_items(lambda key: closing(top, lambda: self._pick_style(key))())

    def _add_reference(self) -> None:
        """References → Add reference: the References tab's Add box."""
        self.panel.show_tab("References")
        self.references_panel.add_dialog()

    def _tidy_references(self) -> None:
        self.panel.show_tab("References")
        self.references_panel.tidy()

    def _ai_menu(self) -> None:
        # The AI actions, greyed while one runs (_ai_busy).
        self.ai_items: list[ui.menu_item] = []
        with ui.menu().classes("sc-menu").props("no-refocus"):
            with ui.element("div").classes("sc-menu-note").style("font-weight:400;font-size:12px"):
                Text("span", tx("menu.ai.active_model"))
                self.ai_menu_model = Text("strong", "").style("color:var(--sc-ink)")
            menu_item(tx("menu.ai.change_model"), self._change_model, icon="bot")
            menu_separator()
            # The same actions as the toolbar over a selection (the menu bar is the
            # complete list, PLAN.md §2.5), grouped the same way; in both views (steps
            # 10b, 10d).
            for group in (
                ["explain", "find_citations"],
                ["elaborate", "refine", "refine_cite"],
            ):
                for key in group:
                    self.ai_items.append(
                        menu_item(
                            tx(f"menu.ai.{key}"), lambda k=key: self._run_menu_action(k), icon=""
                        )
                    )
                menu_separator()
            self.ai_items.append(
                self.keys.menu_item(tx("command.ai.ask"), "ai.ask", self._open_ask, icon="")
            )
            self.review_item = menu_item(tx("menu.ai.review"), lambda: self._open_review(), icon="")
            self.ai_items.append(self.review_item)
            menu_separator()
            # The opening fields' actions (PLAN.md §2.4), also in each field's tag; in
            # both views (step 10d).
            for field in ("title", "abstract", "keywords"):
                self.ai_items.append(
                    menu_item(
                        tx(f"menu.ai.suggest_{field}"),
                        lambda f=field: self._field_suggest(f),
                        icon="",
                    )
                )
            menu_separator()
            # The assistant itself; its changes in the text are reviewed in Review.
            # Only Change model has an icon: the rest are the AI's actions (the user, P2).
            menu_item(tx("menu.ai.history"), lambda: self.panel.show_tab("History"), icon="")
            menu_item(tx("menu.ai.usage"), self._show_usage, icon="")

    async def _fill_model_menu(self) -> None:
        """The toolbar's model menu: the chosen provider's best models, rated
        (PLAN.md §8.4)."""
        key = self.ai.provider_key
        try:
            ranking = await self.ai.ranked_models()
        except ProviderError as exc:
            self._show_model_menu(None, str(exc))
            return
        self._menu_ranking = (key, ranking)  # kept: the menu is redrawn with it
        self._show_model_menu(ranking)

    def _show_model_menu(
        self, ranking: Ranking | None, error: str | None = None, *, all_models: bool = False
    ) -> None:
        current = self.ai.model
        locked = self.settings.env_var("ai", ("model",))
        entries = [] if ranking is None else list(ranking.top)
        if current not in [a.name for a in entries]:
            known = [a for a in (ranking.shown if ranking else []) if a.name == current]
            entries.append(known[0] if known else Assessment(current))
        self.model_menu.clear()
        with self.model_menu:
            provider = self.ai.provider
            menu_note(
                tx("window.models_on_this_computer", name=provider.name).upper()
                if provider.local
                else tx("window.models_from_cloud", name=provider.name).upper()
            )
            listed = {a.name for a in entries}
            advanced = [a for a in ranking.rest if a.name not in listed] if all_models else []
            for a in entries + advanced:
                if advanced and a is advanced[0]:
                    menu_note(tx("window.advanced_at_your_own_risk"))
                item = menu_item(
                    a.name,
                    lambda a=a: self._choose_model(a.name, a.download_gb),
                    checked=a.name == current,
                    keys=tx("window.too_large") if a.too_large else a.label,
                ).classes(f"sc-tier sc-tier-{a.tier_class}")
                tested = self.ai.models.result(a.name) if self.ai.models else None
                item._props["title"] = (
                    tx("window.tested", summary=a.summary, date=tested.date, result=tested.summary)
                    if tested
                    else a.summary
                )
                if locked and a.name != current:
                    item.props("disable")
            if ranking and ranking.rest and not all_models:
                ui.menu_item(
                    tx("window.advanced_not_verified", rest=len(ranking.rest)),
                    lambda r=ranking: self._show_model_menu(r, all_models=True),
                    auto_close=False,
                ).classes("sc-menu-more")
            if error:
                menu_note(error)
            elif locked:
                menu_note(tx("window.set_by", locked=locked))
            elif ranking and (note := ranking.note(provider.local)):
                menu_note(note)
            menu_separator()
            menu_item(tx("window.set_up_models"), self._change_model, icon="settings")

    async def _choose_model(self, name: str, download_gb: float | None = None) -> None:
        if name == self.ai.model:
            return
        if download_gb and self.ai.models:  # a tested model not installed (step 6e-3)
            problem = self.ai.models.disk_problem(download_gb)
            if problem:
                ui.notify(problem, type="warning")
            elif await confirm_download(name, download_gb):
                self.ai.models.download(name, use=True)
                ui.notify(tx("window.downloading_it_is_used_when", name=name))
            return
        try:
            self.settings.set("ai", ("model",), name)
        except ValueError as exc:
            ui.notify(tx("window.not_changed", exc=exc), type="warning")

    def _edit_items(self) -> None:
        """Edit → Cut, Copy, Paste and Select all run in the browser, in the click
        itself: the web engine lets only a user's action use the clipboard. Pressing
        them doesn't take the focus, so the editor keeps its selection."""
        controls = list(self.edit_items.items())
        for command, item in controls:
            item.on("mousedown", js_handler="(e) => e.preventDefault()")
            item.on("click", js_handler=f"() => getElement({self.word.id}).edit('{command}')")

    def _build_toolbar(self) -> None:
        """The toolbar (PLAN.md §2.2): the most-used commands; the menu bar has them all."""
        with ui.element("div").classes("sc-toolbar w-full") as self.toolbar_box:
            # No Save, Cut, Copy or Paste here (the user, P2): AutoSave and the File and
            # Edit menus, the right-click menu and the keys have them.
            # Undo and Redo work in both views, on the editor that is shown.
            label = tx("command.edit.undo")
            undo = IconButton("arrow_undo", label, lambda: self.word.run_method("undo"))
            self.keys.tooltip(undo, label, "edit.undo")
            label = tx("command.edit.redo")
            redo = IconButton("arrow_redo", label, lambda: self.word.run_method("redo"))
            self.keys.tooltip(redo, label, "edit.redo")
            ui.element("span").classes("vsep")
            # Controls that act on the Word view; greyed out in the LaTeX view.
            self.word_tools = ui.element("div").classes("sc-word-tools")
            with self.word_tools:
                self._build_word_tools()
            # The most common inserts; the full list is in the Insert menu. On a narrow
            # window they move into "⋯" (ToolbarFit, step 3).
            with _group("inserts"):
                ui.element("span").classes("vsep")
                for icon, label, phase in INSERT_BUTTONS:
                    if icon == "image":
                        IconButton(icon, label, self._insert_image)
                    elif icon == "number_symbol_square":
                        IconButton(icon, label, self._insert_cross_reference)
                    elif icon == "table":
                        IconButton(icon, label, self._insert_table)
                    elif icon == "math_formula":
                        IconButton(icon, label, self._insert_equation)
                    elif icon == "text_footnote":
                        button = IconButton(icon, label, self._insert_footnote)
                        self.keys.tooltip(button, label, "insert.footnote")
                    elif phase is None:
                        button = IconButton(icon, label, self._insert_citation)
                        self.keys.tooltip(button, label, "insert.citation")

            ui.element("span").classes("vsep")
            find = IconButton("search", tx("command.edit.find"), lambda: self.find.open())
            self.keys.tooltip(find, tx("command.edit.find"), "edit.find")
            ui.element("span").classes("vsep")
            track = tx("command.review.track_changes")
            with HtmlButton("", self._toggle_tracking).props(
                f'aria-label="{q(track)}"'
            ) as self.track_button:
                ui.html(app_icon("document_edit", 20), sanitize=False).classes("sc-tb-icon")
                self.track_label = Text("span", track).classes("sc-tb-label")
            with (
                IconButton("more_horizontal", tx("toolbar.more"))
                .classes("sc-tb-more")
                .props('aria-haspopup="menu"')
            ):
                self._more_menu()
            ui.element("div").classes("grow")
            # A quick switch between models; the AI menu holds the AI's actions.
            with HtmlButton("", classes="tb sc-ai-model").props(
                f'title="{q(tx("toolbar.ai_model"))}" aria-haspopup="menu"'
            ) as self.ai_button:
                self.ai_button_icon = ui.html("", sanitize=False).classes("sc-tb-icon")
                self.ai_button_label = Text("span", "").classes("sc-tb-label")
                _chevron()
                self.model_menu = (
                    ui.menu()
                    .classes("sc-menu")
                    .props("no-refocus")
                    .on("before-show", self._fill_model_menu)
                )
            # Word or LaTeX: one sliding switch, Word on the left (the user, P2). The
            # labels switch too; the knob sits on the side shown. No Preview button:
            # the panel has its own size buttons.
            with (
                ui.element("div")
                .classes("sc-viewswitch")
                .props(
                    f'role="group" aria-label="{q(tx("toolbar.word_or_latex"))}"'
                ) as self.view_switch
            ):
                self.word_switch = HtmlButton(
                    tx("toolbar.word"), lambda: self._switch_view("Word"), classes="sc-vs-label on"
                )
                with HtmlButton(
                    "",
                    lambda: self._switch_view("LaTeX" if self.view == "Word" else "Word"),
                    classes="sc-vs-track",
                ).props('role="switch" aria-checked="false"') as self.view_track:
                    ui.element("span").classes("sc-vs-knob")
                self.latex_switch = HtmlButton(
                    tx("toolbar.latex"), lambda: self._switch_view("LaTeX"), classes="sc-vs-label"
                )
                self.keys.tooltip(self.view_track, tx("command.view.switch"), "view.switch")
                self.keys.tooltip(self.word_switch, tx("toolbar.word"), "view.switch")
                self.keys.tooltip(self.latex_switch, tx("toolbar.latex"), "view.switch")
            ToolbarFit()

    def _build_word_tools(self) -> None:
        self.style_buttons: dict[str, IconButton] = {}
        for key, icon, label in PARAGRAPH_STYLES:
            self.style_buttons[key] = IconButton(icon, label, lambda k=key: self._set_style(k))
        self.style_value: str | None = None
        self._show_style("p")
        ui.element("span").classes("vsep")
        self.mark_buttons: dict[str, IconButton] = {}
        for mark, (icon, label) in MARK_ICONS.items():
            # Subscript and superscript are the last to move into "⋯" (ToolbarFit, step 5).
            with _group("script") if mark in ("subscript", "superscript") else nullcontext():
                button = IconButton(icon, label, lambda m=mark: self._toggle_mark(m))
            self.keys.tooltip(button, label, f"format.{mark}")
            self.mark_buttons[mark] = button
        ui.element("span").classes("vsep")
        self.last_colour = {"text": "red", "highlight": "yellow"}
        self.colour_icons: dict[str, ui.html] = {}
        self.colour_buttons: dict[str, HtmlButton] = {}
        self._colour_button("text")
        self._colour_button("highlight")
        with _group("paragraph"):  # step 4
            ui.element("span").classes("vsep")
            self._paragraph_buttons()

    def _paragraph_buttons(self) -> None:
        self.bullets_button = IconButton(
            "text_bullet_list_ltr",
            tx("command.format.bullet_list"),
            lambda: self._toggle_list("bullet"),
        )
        self.numbers_button = IconButton(
            "text_number_list_ltr",
            tx("command.format.numbered_list"),
            lambda: self._toggle_list("ordered"),
        )
        quotation = tx("command.format.quotation")
        self.quote_button = IconButton("text_quote", quotation, self._insert_quotation)
        self.keys.tooltip(self.quote_button, quotation, "format.quotation")
        self._align_button()

    def _more_menu(self) -> None:
        """The "⋯" menu: the toolbar groups that no longer fit, in toolbar order. Each
        section shows only while its group is hidden (theme.css, sc-tb-fit-N)."""
        with ui.menu().classes("sc-menu sc-more-menu").props("no-refocus"):
            with ui.element("div").classes("sc-more sc-more-script"):
                for mark in ("subscript", "superscript"):
                    icon, label = MARK_ICONS[mark]
                    self.keys.menu_item(
                        label, f"format.{mark}", lambda m=mark: self._toggle_mark(m), icon=icon
                    )
            with ui.element("div").classes("sc-more sc-more-paragraph"):
                menu_separator()
                for icon, label, handler in [
                    (
                        "text_bullet_list_ltr",
                        tx("command.format.bullet_list"),
                        lambda: self._toggle_list("bullet"),
                    ),
                    (
                        "text_number_list_ltr",
                        tx("command.format.numbered_list"),
                        lambda: self._toggle_list("ordered"),
                    ),
                ]:
                    menu_item(label, handler, icon=icon)
                self.keys.menu_item(
                    tx("command.format.quotation"),
                    "format.quotation",
                    self._insert_quotation,
                    icon="text_quote",
                )
                for key, name in ALIGN_NAMES.items():
                    menu_item(
                        tx("toolbar.align_item", name=name),
                        lambda k=key: self._set_align(k),
                        icon=f"text_align_{key}",
                    )
            with ui.element("div").classes("sc-more sc-more-inserts"):
                menu_separator()
                # Each its own action (the toolbar's buttons, folded away).
                actions = {
                    "image": self._insert_image,
                    "table": self._insert_table,
                    "math_formula": self._insert_equation,
                    "number_symbol_square": self._insert_cross_reference,
                    "text_footnote": self._insert_footnote,
                }
                for icon, label, phase in INSERT_BUTTONS:
                    if phase is not None:
                        menu_item(label, soon=phase, icon=icon)
                    elif icon in actions:
                        menu_item(label, actions[icon], icon=icon)
                    else:
                        self.keys.menu_item(
                            label, "insert.citation", self._insert_citation, icon=icon
                        )

    def _build_editors(self) -> None:
        template = self.docs.template
        with ui.column().classes("w-full h-full gap-0 no-wrap relative"):
            # The template bar (PLAN.md §2.3 signal 1, §2.2.2): the template and what
            # it sets, the citation style, and where the final layout is shown.
            with ui.element("div").classes("sc-template-label w-full"):
                Text("span", tx("window.template")).classes("bar-label")
                self._bar_name = Text("strong", template.name).classes("template-name")
                self._bar_facts = Text("span", "").classes("facts")
                self._show_template_bar()
                self.template_change = HtmlButton(
                    tx("common.change"), self._template_dialog, classes="tb link"
                ).props(f'title="{q(tx("window.template_settings"))}"')
                ui.element("span").classes("vsep")
                with ui.element("div").classes("flex items-center gap-2"):
                    Text("span", tx("window.citation_style")).classes("bar-label")
                    # Always shown (PLAN.md §3, step 6a): the template suggests it, the paper
                    # may use another; a changed style is marked.
                    with HtmlButton("", classes="sc-dropdown").props(
                        f'title="{q(tx("window.citation_style"))}" aria-haspopup="menu"'
                    ) as self.style_button:
                        self.style_text = Text("span", "").classes("sc-dropdown-text")
                        ui.html(app_icon("chevron_down", 16), sanitize=False).classes(
                            "sc-dropdown-chevron"
                        )
                        self.style_menu = ui.menu().classes("sc-menu")
                    self._show_citation_style()
            with (
                ui.element("div")
                .classes("w-full grow overflow-auto")
                .style("background:#e9ecf1;padding:0 24px") as self.word_box
            ):
                self.word = WordEditor(
                    self.docs.word_json(),
                    placeholder=PLACEHOLDER,
                    fields=field_props(template, self.docs),
                    role_words=role_words(),
                    palette=palette_json(),
                    language=self.docs.language.code,
                    spellcheck=self.docs.document.spellcheck,
                    personal_words=self.dictionary.words(),
                    font=template.web_font,
                    alignment={
                        "body": template.body_align,
                        "line": str(template.line_stretch),
                        **{f"h{level}": a for level, a in template.heading_align.items()},
                    },
                    figure_style=self._figure_style(),
                    shortcuts=self._editor_keys(),
                    on_change=self._word_changed,
                    on_stats=self._stats_changed,
                    on_action=self._selection_action,
                    on_ask=self._ask,
                    on_field_action=self._field_action,
                    on_passages=self._passages_changed,
                    on_decided=self.history.decide,
                    on_latex_changes=self._latex_review,
                    on_cite_uses=lambda uses: self.references_panel.set_uses(uses),
                    on_reference_history=self._reference_history,
                    on_open_link=open_user_link,
                ).classes("w-full")
            with (
                ui.element("div")
                .classes("w-full grow overflow-hidden")
                .style("background:#e9ecf1;padding:0 24px;min-height:0") as self.latex_box
            ):
                # Edits in the LaTeX view can't be tracked yet (PLAN.md §2.4, step 10).
                with ui.element("div").classes("sc-latex-card").style("height:calc(100% - 88px)"):
                    self.latex = ui.codemirror(
                        "", language="LaTeX", line_wrapping=True, on_change=self._latex_changed
                    ).classes("w-full h-full")
            self.latex_box.visible = False
            # Find and replace, over the top right of whichever editor is shown.
            self.find = FindBar(self.word, self.latex)

    def _build_statusbar(self) -> None:
        with ui.element("div").classes("sc-statusbar w-full"):
            self.files.build_save_status(self.keys)
            self.files.build_autosave_switch()
            tip = q(tx("status.language_tip"))
            with HtmlButton("", classes="tb").props(f'title="{tip}"') as self.language_button:
                self.language_menu = ui.menu().classes("sc-menu")
            self._show_language()
            self.words_label = Text("span", "")
            self.chars_label = Text("span", "")
            self.pages_label = Text("span", "").props(f'title="{q(tx("status.pages_tip"))}"')
            self.changes_label = Text("span", "").style("color:#1e6b3f")
            ui.element("div").classes("grow")
            # While an AI action runs (why the AI actions are greyed): a spinner and
            # what the model is doing, in the accent colour, with Cancel.
            with ui.element("span").classes("sc-ai-working") as self.ai_status_box:
                ui.element("span").classes("sc-ai-spinner").props('aria-hidden="true"')
                self.ai_status = Text("span", "").classes("sc-ai-text")
                self.cancel_button = HtmlButton(
                    tx("status.cancel"), self._cancel_ai, classes="tb"
                ).style("min-height:22px;padding:0 8px;color:#a3281d")
            self.ai_status_box.visible = False
            # While offline (PLAN.md §2.8), next to where AI requests go.
            self.offline_label = Text("span", tx("status.offline")).classes("sc-offline")
            self.offline_label.props(f'title="{q(tx("status.offline_tip"))}"')
            self.offline_label.visible = False
            # The model in use; hidden while the AI works (the running text names it).
            with ui.element("span").classes("sc-ai-model-line") as self.ai_model_line:
                self.ai_status_icon = ui.html("", sanitize=False).style("display:flex")
                self.ai_status_text = Text("span", "").classes("sc-ai-text")
        self._show_model()
        self._show_stats()

    # ------------------------------------------------------------------- views
    async def _switch_view(self, view: str) -> None:
        if view == self.view:
            return
        if view == "LaTeX":
            # Typing not yet sent (it goes after a short pause) is read in first, or the
            # LaTeX view would show the text without it, and its sync would drop it.
            try:
                pending = await self.word.call("flushChanges")
            except TimeoutError:
                pending = None
            if isinstance(pending, dict) and pending.get("doc"):
                if pending.get("decided"):
                    self.history.decide(pending["decided"])
                self._word_changed(pending["doc"], 0)
            source = self.docs.latex_source()
            self.setting_latex = True
            self.latex.value = source
            self.setting_latex = False
            self.latex_dirty = False
            self._send_latex_changes()
            self.word.run_method("foldPreamble")  # the preamble starts folded (§2.3)
            self.word_box.visible = False
            self.latex_box.visible = True
            self.panel.show_error_dot = True
            self.preview.request(self.docs.latex_preview(source))
        else:
            if not await self._sync_latex():
                return
            self.latex_box.visible = False
            self.word_box.visible = True
            self.panel.show_error_dot = False
            self._preview_word()
            self._apply_page_breaks(self.preview.state)
        self.view = view
        self.view_state.update(self.docs.document.id, view=view.lower())
        self.word_switch.classes(
            add="on" if view == "Word" else None, remove="on" if view != "Word" else None
        )
        self.latex_switch.classes(
            add="on" if view == "LaTeX" else None, remove="on" if view != "LaTeX" else None
        )
        self.view_track.classes(
            add="latex" if view == "LaTeX" else None, remove="latex" if view != "LaTeX" else None
        )
        self.view_track.props(f'aria-checked="{"true" if view == "LaTeX" else "false"}"')
        self.align_state = "unset"  # the Align menu differs between the views
        self._show_tool_state()
        self.find.view_changed()
        # The Assets tab follows the view shown (Phase 5 step 5c).
        ui.run_javascript("setTimeout(() => window.sciribeAssetsRefresh?.(), 50)")

    def _send_latex_changes(self) -> None:
        """The LaTeX view's pending changes, for the text just put there (step 10a)."""
        self.word.run_method("setLatexChanges", self.docs.latex_changes())

    def _latex_review(self) -> None:
        """A change accepted (or its decision undone) in the LaTeX view: the text is
        the same, the document isn't."""
        if self.view != "LaTeX":
            return
        self.latex_dirty = True
        if self.latex_timer:
            self.latex_timer.cancel()
        self.latex_timer = ui.timer(LATEX_SYNC_DELAY, self._sync_latex, once=True)

    async def _sync_latex(self) -> bool:
        """Read the LaTeX view back into the document and refresh the Word view."""
        if not self.latex_dirty:
            return True
        # The text and its pending changes, as the LaTeX view holds them now.
        try:
            shown = await self.word.call("latexChanges")
        except TimeoutError:
            shown = None
        if not shown or not isinstance(shown.get("text"), str):
            logging.getLogger(__name__).warning("The LaTeX view's changes could not be read")
            ui.notify(tx("window.the_latex_view_could_not"), type="warning")
            return False
        result = self.docs.update_from_latex(shown["text"], shown)
        if not result.ok:
            ui.notify(result.message, type="warning")
            return False
        self.latex_dirty = False
        if result.unplaced:
            self.word.run_method("dropLatexComments", result.unplaced)
            ui.notify(tx("window.a_comment_goes_on_text"))
        self._history_follow()
        await self.word.call("setContent", self.docs.word_json())  # also refreshes the counts
        self._apply_page_breaks(self.preview.state)
        self.files.changed()
        return True

    async def _sync_editors(self) -> bool:
        """Before saving: read in edits not yet sent (typing is sent after a short pause)."""
        if self.view == "LaTeX":
            return await self._sync_latex()
        try:
            doc_json = await self.word.call("getJSON")
        except TimeoutError:
            return True  # keep what the last change sent
        if doc_json:
            self.docs.update_from_word(doc_json)
        return True

    def _word_changed(self, doc_json: dict, _changes: int) -> None:
        self.docs.update_from_word(doc_json)
        self._review_soon()
        self.support.edited()
        self._history_follow()
        if self.view == "Word":  # in the LaTeX view (a role set in the outline) it previews
            self._preview_word()
        self.files.changed()

    def _latex_changed(self, e) -> None:
        if self.setting_latex or self.view != "LaTeX":
            return
        self.latex_dirty = True
        self.support.edited()
        self.preview.request(self.docs.latex_preview(e.value))
        # Keep the document (and so the counts) up to date while typing LaTeX.
        if self.latex_timer:
            self.latex_timer.cancel()
        self.latex_timer = ui.timer(LATEX_SYNC_DELAY, self._sync_latex, once=True)

    async def _insert_quotation(self) -> None:
        """Insert → Quotation and the Quotation button: the paragraphs at the cursor
        become a quotation (or stop being one); in the LaTeX view, a quote environment."""
        if self.view == "Word":
            await self.word.call("toggleQuotation")
            return
        self.word.run_method("latexCommand", "format.quotation")

    def _insert_citation(self) -> None:
        """Insert → Citation, the toolbar's button and ⌘⇧C (PLAN.md §3, step 1d): the
        search box at the cursor, in the view that is shown."""
        self.word.run_method("pickCitation")

    def _insert_cross_reference(self) -> None:
        """Insert → Cross-reference and the toolbar's button (Phase 5 step 2a): a box at
        the cursor listing the figures and sections, in the view that is shown."""
        self.word.run_method("pickCrossRef")

    def _insert_footnote(self) -> None:
        """Insert → Footnote, the toolbar's button and ⇧⌘F (Phase 5 step 7a): a footnote
        after the cursor, its text typed in the box at its number (in the LaTeX view,
        \\footnote{} with the cursor inside)."""
        self.word.run_method("insertFootnote")

    def _insert_link(self) -> None:
        """Insert → Link and ⌘K (Phase 5 step 8): the box for the address and the text at
        the cursor (in the LaTeX view, \\href{}{…} with the cursor in the address)."""
        self.word.run_method("insertLink")

    async def _insert_image(self) -> None:
        """Insert → Image… and the toolbar's button (Phase 5 step 1): a PNG, JPG or PDF chosen,
        kept in the paper, shown at the cursor with a caption to type under it; in the
        LaTeX view its figure written at the cursor (step 1b)."""
        path = await self.files.ask_file(tx("window.insert_image"), IMAGE_TYPES)
        if path is None:
            return
        try:
            data = path.read_bytes()
        except OSError:
            ui.notify(tx("window.could_not_be_read", name=path.name), type="warning")
            return
        try:
            asset = self.docs.add_image(data, path.name)
        except ImageRefused as exc:
            ui.notify(str(exc), type="warning")
            return
        self.word.run_method("insertImages", [asset.ref])
        note = image_note(asset)
        if note:
            ui.notify(note, type="info")

    def _insert_table(self) -> None:
        """Insert → Table and the toolbar's button (Phase 5 step 3a): the size picked in
        a grid at the cursor, the table drawn with the template's lines."""
        self.word.run_method("pickTable")

    def _insert_equation(self) -> None:
        """Insert → Equation and the toolbar's button (Phase 5 step 4a-1): a numbered
        equation at the cursor, its LaTeX typed in the box under it (in the LaTeX view,
        an equation environment)."""
        self.word.run_method("insertEquation")

    def _insert_chart(self) -> None:
        """Insert → Chart from data (Phase 5 step 6a-1): the chart dialog; the chart goes
        in as a figure at the cursor, in the view shown."""
        self.word.run_method("insertChart")

    def _insert_algorithm(self) -> None:
        """Insert → Algorithm (pseudocode) (Phase 5 step 4c-1): a numbered algorithm at
        the cursor, its caption and steps typed in the box under it (in the LaTeX view,
        an algorithm environment)."""
        self.word.run_method("insertAlgorithm")

    def _insert_statement(self) -> None:
        """Insert → Theorem/proof (Phase 5 step 4b-1): a theorem at the cursor, its kind
        and name chosen in its bar (in the LaTeX view, a theorem environment)."""
        self.word.run_method("insertStatement")

    def _add_reference(self) -> None:
        """Insert citation's *Add reference…*: the References tab, its Add box open."""
        self.panel.show_tab("References")
        self.references_panel.add_dialog()

    async def _insert_page_break(self) -> None:
        if self.view == "Word":
            await self.word.call("insertPageBreak")
            return
        # The LaTeX view: \clearpage at the cursor, as ⌘↵ does there (word_editor.js).
        self.word.run_method("latexCommand", "insert.page_break")

    async def _insert_column_break(self) -> None:
        """Insert → Column break and ⇧⌘↵ (Phase 5 step 7c): the text goes on at the top of
        the next column; in the LaTeX view, \\newpage at the cursor."""
        if self.view == "Word":
            await self.word.call("insertColumnBreak")
            return
        self.word.run_method("latexCommand", "insert.column_break")

    def _show_style(self, value: str) -> None:
        """The style button at the cursor looks pressed."""
        if value == self.style_value:
            return
        self.style_value = value
        for key, button in self.style_buttons.items():
            if key == value:
                button.classes(add="on").props('aria-pressed="true"')
            else:
                button.classes(remove="on").props('aria-pressed="false"')

    async def _toggle_list(self, kind: str) -> None:
        """Bulleted or numbered list; in the LaTeX view itemize or enumerate."""
        if self.view == "LaTeX":
            self.word.run_method("latexList", kind)
        else:
            await self.word.call("toggleList", kind)

    async def _toggle_mark(self, mark: str) -> None:
        """B, I, U, x₂, x²; in the LaTeX view they wrap the selection in the command."""
        if self.view == "LaTeX":
            self.word.run_method("latexMark", mark)
        else:
            await self.word.call("toggleMark", mark)

    async def _set_style(self, value: str, toggle: bool = True) -> None:
        """`toggle`: the toolbar's buttons; pressing the current heading's again makes
        it normal text (the shortcuts and the Format menu always set the style)."""
        if self.view == "LaTeX":
            # The paragraph at the cursor becomes \section{…} and so on (or text).
            self.word.run_method("latexHeading", 0 if value == "p" else int(value[1]))
            return
        # Pressing the current heading's button again makes it normal text.
        if toggle and value == self.style_value and value != "p":
            value = "p"
        if value == "p":
            changed = await self.word.call("setBlockType", "paragraph", 1)
        elif value in ("h1", "h2", "h3"):
            changed = await self.word.call("setBlockType", "heading", int(value[1]))
        else:
            return
        if changed is False and self.style_value in BUILT_FIELDS:
            names = [f.name for f in built_fields(self.docs.template)]
            listed = (
                ", ".join(names[:-1]) + tx("window.and", names=names[-1])
                if len(names) > 1
                else names[0]
            )
            ui.notify(tx("window.keep_the_template_s_style", listed=listed))

    async def _show_document(
        self, document: Document, path: Path | None = None, edited: bool = False
    ) -> None:
        """Put a document in this window (Open, the tour's sample, a recovered copy)."""
        self.docs.replace(document, path, edited=edited)
        self.panel.hide_note()  # a note on the last paper's template
        if self.view == "LaTeX":
            self.latex_dirty = False
            await self._switch_view("Word")
        # The references first: the References section stays only while the paper
        # cites one of them, so the editor must know them when the paper arrives.
        self._send_references()
        self._show_citation_style()
        await self.word.call("setContent", self.docs.word_json(), True)
        self._load_history()
        self._load_review()
        self.references_panel.render()
        self.references_panel.verify_soon(again=True)
        await self.word.call("setLanguage", self.docs.language.code, document.spellcheck)
        await self._send_template()  # its own template values (step 7a)
        await self._send_limits()
        self._send_review()
        self._show_language()
        self._preview_word(immediately=True)
        await self._switch_view(self._starting_view())
        self.outline.set_state(self._remembered_outline(), quiet=True)
        self.word.run_method("outlineShown")
        await self._charts_up_to_date()

    async def _charts_up_to_date(self) -> None:
        """Charts drawn in another style than the paper's now (step 6b-2: another
        template, or Sciribe's defaults) drawn again in its font, size and column width;
        the figures in both views pointed to the new files. Not an Undo step, no question."""
        stale = self.docs.stale_charts()
        if not stale:
            return
        charts = [(a.id, Chart.from_json(a.chart)) for a in stale]
        jobs = [(i, c, self.docs.chart_style(c)) for i, c in charts]
        drawn = await asyncio.to_thread(lambda: {i: draw(c, s, "pdf") for i, c, s in jobs})
        refs = self.docs.use_redrawn(drawn)
        if refs:
            await self.word.call("replaceAssets", refs)

    def _explain_template(self) -> None:
        """Signal 2 (PLAN.md §2.3): when a template is applied, a note beside the preview
        says the layout is shown there, not in the one-column Word view. Shown the first
        few times for each template, until "Don't show again"; the preview opens for it.
        Phase 8 calls this when a template is switched or imported too."""
        t = self.docs.template
        key = f"template-layout:{t.key}"
        if self.panel.state == "popout" or not self.hints.due(key, LAYOUT_NOTE_TIMES):
            return
        if t.columns > 1:
            text = tx("window.your_paper_will_be_laid", name=t.name, columns_text=t.columns_text)
        else:
            text = tx(
                "window.your_paper_will_be_laid_2", name=t.name, font=t.font, size_pt=t.size_pt
            )
        if self.panel.state == "minimized":
            self.panel.set_state("normal")
        self.hints.shown(key)
        self.panel.show_note(
            text,
            on_show_me=lambda: self.panel.set_state("expanded"),
            on_got_it=lambda: None,
            on_never=lambda: self.hints.stop(key),
        )

    def _starting_view(self) -> str:
        """A saved document opens in the view it was left in; others as Settings say."""
        if self.docs.path is not None:
            remembered = self.view_state.get(self.docs.document.id).get("view")
            return "LaTeX" if remembered == "latex" else "Word"
        return "LaTeX" if self.settings.get("app").new_documents.view == "latex" else "Word"

    async def _put_here_or_open(
        self, document: Document, path: Path | None = None, edited: bool = False
    ) -> None:
        """Show a document in this window if it is untouched, else in a new window."""
        await self._sync_editors()
        if self.docs.is_untouched:
            await self._show_document(document, path, edited=edited)
            await self.files.replaced()
            if edited:
                self.files.changed()
        else:
            self.windows.open(document, path, edited=edited)

    def _take_tour(self) -> None:
        """Help → Take the tour, and the first-start card (PLAN.md §2.5.3)."""
        background_tasks.create(self.tour.start())

    def _new_document(self) -> None:
        self.windows.open(self.docs.new_document())

    async def _restore(self, document: Document, original: Path | None) -> None:
        await self._put_here_or_open(document, original, edited=True)

    def _show_name(self) -> None:
        """The title bar (the browser tab's title in the browser): "Sciribe: name"."""
        title = window_title(self.docs.name, edited=self.docs.is_edited)
        self.windows.set_title(self.session.id, title)
        with self.root:
            ui.page_title(title)

    async def request_close(self) -> None:
        """The window's close button, ⌘W or quitting: save or ask, then close."""
        if self.closing:
            return
        self.closing = True
        try:
            with self.root:
                if await self.files.ok_to_close():
                    self.windows.close(self.session.id)
        finally:
            self.closing = False

    # ------------------------------------------------------------------ stats
    def _stats_changed(self, stats: dict[str, Any]) -> None:
        self.stats = stats
        self._show_tool_state()
        self._show_stats()

    def _show_tool_state(self) -> None:
        """The toolbar shows what is on at the cursor; in the LaTeX view, nothing."""
        stats = self.stats if self.view == "Word" else {}
        block = stats.get("block")
        if block in ("p", "h1", "h2", "h3", *BUILT_FIELDS):
            self._show_style(block)  # in a field, no style button looks pressed
        elif block in ("ul", "ol", "quote"):
            self._show_style("p")
        elif self.view == "LaTeX":
            self._show_style("")
        self._show_align(stats.get("align"))
        marks = stats.get("marks") or []
        for mark, button in self.mark_buttons.items():
            if mark in marks:
                button.classes(add="on")
            else:
                button.classes(remove="on")
        for button, kind in (
            (self.bullets_button, "ul"),
            (self.numbers_button, "ol"),
            (self.quote_button, "quote"),
        ):
            if block == kind:
                button.classes(add="on")
            else:
                button.classes(remove="on")

    def _pages_changed(self, pages: int) -> None:
        self.pages = pages
        self._show_stats()

    def _show_stats(self) -> None:
        s = self.stats
        words, chars, bare = s.get("words", 0), s.get("chars", 0), s.get("charsNoSpaces", 0)
        sel = s.get("selection")
        if sel:
            self.words_label.text = tx(
                "status.words_selected", selected=_number(sel["words"]), count=_number(words)
            )
            self.chars_label.text = tx(
                "status.characters_selected",
                selected=_number(sel["chars"]),
                count=_number(chars),
                selected_bare=_number(sel["charsNoSpaces"]),
                bare=_number(bare),
            )
        else:
            self.words_label.text = tx("status.words", n=words, count=_number(words))
            self.chars_label.text = tx(
                "status.characters", count=_number(chars), bare=_number(bare)
            )
        # An empty document has no pages; before the first preview the count is unknown.
        if self.preview.state.status == "empty":
            self.pages_label.text = tx("status.pages", n=0, count=0)
            self.pages_label.props(f'title="{q(tx("status.pages_tip"))}"')
        elif self.pages is None:
            self.pages_label.text = tx("status.pages_unknown")
            self.pages_label.props(f'title="{q(tx("status.pages_tip_unknown"))}"')
        else:
            self.pages_label.text = tx("status.pages", n=self.pages, count=self.pages)
            self.pages_label.props(f'title="{q(tx("status.pages_tip"))}"')
            over = pages_over(self.pages, self.docs.template.page_limit)
            if over:
                # The template's page limit (step 7f), as the preview's red borders.
                limit = self.docs.template.page_limit
                self.pages_label.text += tx("status.pages_over", over=over, limit=limit)
                self.pages_label.props(f'title="{q(tx("status.pages_tip_limit", limit=limit))}"')
            self.pages_label.classes(**{"add" if over else "remove": "sc-over-limit"})
        n = s.get("changes", 0)
        c = s.get("comments", 0)
        parts = [tx("status.pending_changes", n=n, count=n)] if n else []
        parts += [tx("status.comments", n=c, count=c)] if c else []
        self.changes_label.text = " · ".join(parts)

    # --------------------------------------------------------------------- AI
    async def _field_action(self, action: dict) -> None:
        """The authors field (PLAN.md §2.2.2): an author card or "+ Add author" opens
        the form; authors written by hand in LaTeX are shown there, or replaced by
        the form's authors once the user agrees."""
        if action.get("kind") == "suggest":
            await self._field_suggest(str(action.get("field")))
            return
        if action.get("kind") == "review":  # the button on a Related work heading
            await self._open_review(str(action.get("id") or ""))
            return
        if action.get("latex"):
            await self._latex_field_action(action)
            return
        kind = action.get("kind")
        data = action.get("data") or {}
        if kind == "author":
            result = await edit_author(self.docs.template, data, int(action.get("index", -1)))
            if result is not None:
                await self.word.call("setAuthors", result, False)
            self.word.run_method("focus")  # so that Undo works at once
        elif kind == "latex":
            await self._switch_view("LaTeX")
        elif kind == "form":
            if await self._confirm_use_form():
                await self.word.call("setAuthors", data, True)
            self.word.run_method("focus")

    async def _latex_field_action(self, action: dict) -> None:
        """The authors' buttons in the LaTeX view: the LaTeX is read in first, the form
        changes the document, and the authors' LaTeX is written again from it."""
        if not await self._sync_latex():
            return
        data, by_hand = self.docs.authors()
        if action.get("kind") == "form":
            if by_hand and not await self._confirm_use_form():
                return
        else:
            index = int(action.get("index", -1))
            result = await edit_author(self.docs.template, data, index)
            if result is None:
                return
            data = result
        self.docs.set_authors(data)
        await self._rewrite_latex()

    async def _rewrite_latex(self) -> None:
        """Show the document's LaTeX again after a change made outside the LaTeX view;
        only what differs is replaced, so the cursor and Undo stay."""
        source = self.docs.latex_source()
        self.setting_latex = True
        self.latex.value = source
        self.setting_latex = False
        self.latex_dirty = False
        await self.word.call("setContent", self.docs.word_json())
        if self.view == "LaTeX":
            self._send_latex_changes()
        self._preview(source)
        self.files.changed()

    async def _confirm_use_form(self) -> bool:
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:480px"):
            Text("h2", tx("window.use_the_form_again")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            ui.label(tx("window.the_authors_you_wrote_in"))
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: dialog.submit(False), classes="btn")
                HtmlButton(tx("window.use_the_form"), lambda: dialog.submit(True), classes="pri")
        dialog.on("hide", dialog.delete)
        return bool(await dialog)

    async def _selection_action(self, action: str) -> None:
        if action in ACTIONS:
            await self._run_action(action)
        elif action == "add_reference":
            self._add_reference()
        elif action == "undo":
            self.word.run_method("undo")
        elif action.startswith("open_doi:"):
            doi = action.split(":", 1)[1].strip()
            if doi.startswith("10.") and "/" in doi:  # a DOI only, never another address
                open_link("https://doi.org/" + doi)
        elif action.startswith("cite_insert:"):
            _, comment_id, index = action.split(":", 2)
            if index.isdigit():
                await self._cite_insert(comment_id, int(index))
            elif index == "all":
                await self._cite_insert_all(comment_id)
        elif action.startswith("cite_remove:"):
            _, comment_id, index = action.split(":", 2)
            if index.isdigit():
                await self._cite_remove(comment_id, int(index))
        elif action.startswith("cite_replace:"):
            _, comment_id, index, to = action.split(":", 3)
            if index.isdigit() and to.isdigit():
                await self._cite_replace(comment_id, int(index), int(to))
        elif action.startswith("show_reference:"):
            # A citation clicked, in either view, or an entry in the References section:
            # its papers in the References tab (step 4). A [?] one has none to show.
            known = {r["id"] for r in self.docs.document.references}
            keys = [k for k in action.split(":", 1)[1].split(",") if k in known]
            if keys:
                self.panel.show_tab("References")
                self.references_panel.highlight(keys)
        elif action == "comment_name":  # New comment from the page, before a name is set
            await self._new_comment()
        elif action.startswith("comment_refused:"):
            ui.notify(action.split(":", 1)[1])
        elif action.startswith("open_latex:"):
            # A block's id, or for an inline piece "id:index:source".
            parts = action.split(":", 3)
            if len(parts) == 4:
                await self._open_in_latex(parts[1], parts[3], int(parts[2]))
            else:
                await self._open_in_latex(parts[1])
        elif action == "show_in_pdf":
            await self._show_in_pdf()
        elif action.startswith("spell_add:"):
            self.dictionary.add(action.split(":", 1)[1])  # Add to dictionary (spell.js)
        elif action == "paste_blocked":
            ui.notify(tx("window.paste_with_v_ctrl_v"))

    async def _open_in_latex(self, block_id: str, piece: str = "", index: int = 0) -> None:
        """A LaTeX block or inline piece double-clicked in the Word view: the LaTeX view,
        at the block's lines, or with the piece selected."""
        await self._switch_view("LaTeX")
        last = self.docs.latex.last
        if self.view != "LaTeX" or last is None:
            return
        for found, first, end in last.chunk_lines():
            if found == block_id:
                self.word.run_method("revealLatexLines", first, end, piece or None, index)
                return

    async def _run_action(self, key: str, again: tuple | None = None, request: str = "") -> None:
        """Any AI action on the selection (PLAN.md §2.4): the same checks, busy state,
        Cancel, errors, usage and AI history for all; the result goes where the action
        says (a tracked change, so far). In the LaTeX view the model is told the text is
        LaTeX, and a result that breaks it is refused (step 10b). `again`: the marked
        text of a refused result, tried once more (Refine & cite's: with the papers it
        found, so no searches are spent again)."""
        if self.ai_task and not self.ai_task.done():
            ui.notify(AI_BUSY)
            return
        if not await self._ai_ready():
            return
        why = self.ai.offline_reasons().get(key)
        if why:
            ui.notify(why)
            return
        if key in self.NEEDS_OPENALEX and not again and self._openalex_missing():
            self._open_settings("references", "openalex")  # its free key, with the guide
            return
        if key in self.NEEDS_OPENALEX and not again and self._stop_used_up():
            # What is left today, from OpenAlex's free one-paper answer (decided 2026-12-19).
            await check_openalex_key(openalex_key())
            if ALLOWANCE.used_up():
                self._refuse_used_up(ACTIONS.get(key).name)
                return
        action = ACTIONS.get(key)
        if action.result == "side-panel":
            await self._answer_action(key)
            return
        if action.result == "margin-comment":
            await self._find_citations(key)
            return
        if action.result == "cited-change":
            await self._refine_cite(key, request, again)
            return
        latex = self.view == "LaTeX"
        if again:
            pending_id = again[0]
            selection = {"text": again[1], "context": again[2]}
        else:
            pending_id = new_id("p")
            selection = await self.word.call("beginPending", pending_id)
        if not selection:
            ui.notify(tx("window.select_some_text_first"))
            return
        if selection.get("refused"):
            ui.notify(selection["refused"])
            return
        text = selection["text"]
        context = PaperContext.from_editor(selection.get("context"), self.docs.document.language)
        entry = self.history.start(
            key, action.name, self.ai.provider.name, self.ai.model, text, author=self._your_name()
        )
        pieces = not latex and has_latex_pieces(text)
        self.ai_task = asyncio.create_task(
            self.ai.run_action(
                key, text, context, latex=latex, pieces=pieces, style=self._style(latex, False)
            )
        )
        self._ai_busy(True, tx("window.is_working", name=action.name, model=self.ai.model))
        try:
            suggestion = await self.ai_task
        except asyncio.CancelledError:
            await self.word.call("cancelPending", pending_id)
            self._ai_busy(False, "")
            self.history.finish(entry, "cancelled")
            ui.notify(tx("window.cancelled", name=action.name))
            return
        except OpenAlexUsedUp:
            await self.word.call("cancelPending", pending_id)
            self._ai_busy(False, "")
            self.history.finish(entry, "refused", message=used_up_text())
            self._refuse_used_up(action.name)
            return
        except (ProviderError, PromptError, SelectionTooLong) as exc:
            await self.word.call("cancelPending", pending_id)
            self._ai_busy(False, "")
            self.history.finish(entry, "failed", message=str(exc))
            ui.notify(str(exc), type="negative", multi_line=True)
            if isinstance(exc, ProviderUnavailable) and self.ai.connection:
                self.ai.connection.check_now()  # perhaps offline: check now
            return
        segments = [list(s) for s in suggestion.segments]
        revised = without_fence(suggestion.revised) if latex else suggestion.revised
        revised, put_back = keep_markers(text, revised) if not latex else (revised, [])
        if latex or pieces or has_markers(text):
            segments = [list(s) for s in word_diff(text, revised)]
        headline, problems = await self._result_problems(
            pending_id, text, revised, latex=latex, insert=False
        )
        if problems:
            self._ai_busy(False, "")
            details = {"usage": suggestion.usage, "seconds": suggestion.seconds}
            self.history.finish(entry, "refused", message=", ".join(problems), **details)
            _log_refusal(action.name, problems, text, revised)
            again_args = (pending_id, text, selection.get("context") or {})
            self._refused(
                action.name,
                problems,
                on_retry=lambda: self._run_action(key, again_args),
                on_close=lambda: self.word.run_method("cancelPending", pending_id),
                headline=headline,
            )
            return
        if all(op == "equal" for op, _ in segments):  # the text needs no change
            await self.word.call("cancelPending", pending_id)
            self._ai_busy(False, "")
            details = {"usage": suggestion.usage, "seconds": suggestion.seconds}
            self.history.finish(entry, "unchanged", **details)
            ui.notify(tx("window.no_changes_suggested", name=action.name))
            return
        change_id = new_id("c")
        applied = await self.word.call("applyPending", pending_id, segments, change_id, "AI")
        self._ai_busy(False, "")
        details = {"usage": suggestion.usage, "seconds": suggestion.seconds}
        if applied:
            await self._latex_applied()
            note = put_back_note(put_back)
            self.history.finish(entry, "applied", change_ids=[change_id], message=note, **details)
            ui.notify(
                f"{action.name} took {suggestion.seconds:.1f} s. Review the tracked change."
                + (f" {note}" if note else ""),
                multi_line=bool(note),
            )
        else:
            self.history.finish(entry, "lost", **details)
            ui.notify(tx("window.the_selected_text_was_deleted"))

    async def _find_citations(self, key: str) -> None:
        """Find citations (PLAN.md §12 step 8a): the claims in the selection that need a
        source, papers for each (the paper's references, Zotero, the online sources;
        none retracted or unverifiable), judged by the AI; one comment per paragraph
        with Insert / Dismiss. The text stays as it is. In the LaTeX view (step 8a-2b) the
        AI reads the selection's text without its commands."""
        action = ACTIONS.get(key)
        latex = self.view == "LaTeX"
        selection = await self.word.call("readSelection")
        context = ("", "")
        passage = new_id("x")
        if not selection:
            # No selection (step 8b): the sentence at the cursor, those around it for
            # context; the comment then goes in its paragraph.
            selection = await self.word.call("readCursorParagraph")
            if not selection:
                ui.notify(tx("window.select_some_text_or_place"))
                return
            if selection.get("refused"):
                ui.notify(selection["refused"])
                return
            paragraph, offset = selection["text"], int(selection.get("offset") or 0)
            if latex:
                paragraph, offset = plain_text(paragraph), len(plain_text(paragraph[:offset]))
            before, text, after = sentence_at(paragraph, offset)
            if not text:
                ui.notify(tx("window.select_some_text_or_place"))
                return
            context = (before, after)
            await self.word.call(
                "rememberPassage", passage, {"from": selection["from"], "to": selection["to"]}
            )
        else:
            if selection.get("refused"):
                ui.notify(selection["refused"])
                return
            if selection.get("blockOnly"):
                ui.notify(BLOCK_CITE_REFUSED)
                return
            text = selection["text"]
            if latex:
                paragraphs = re.split(r"\n[ \t]*\n", text)
                text = "\n".join(p for p in (plain_text(p) for p in paragraphs) if p)
            await self.word.call("rememberPassage", passage)
        entry = self.history.start(
            key, action.name, self.ai.provider.name, self.ai.model, text, author=self._your_name()
        )

        async def ask(system: str, user: str) -> str:
            return await self.ai.ask(key, system, user)

        ran_out = self._ran_out()

        async def search(words: str) -> list[dict]:
            found = await self.references_panel._find(words, topic=True)
            if ran_out():  # used up midway: the whole run discarded
                raise OpenAlexUsedUp
            return self.references_panel.citable(found.items)

        async def venue_stats(ids: list[str]) -> dict:
            stats = await venues(ids)
            if ran_out():
                raise OpenAlexUsedUp
            return stats

        async def confirm(papers: list[NamedPaper]) -> list[dict | None]:
            found = await confirm_named(papers)
            if ran_out():
                raise OpenAlexUsedUp
            return [self._named_candidate(item) for item in found]

        cited_papers = self._cited_papers(ran_out)

        def progress(done: int, total: int) -> None:
            self._ai_busy(
                True, tx("window.of", name=action.name, done=min(done + 1, total), total=total)
            )

        try:
            systems = tuple(self.ai.system_prompt(k) for k in CITING_PROMPTS)
            checking = self._checking()
        except PromptError as exc:
            self.word.run_method("forgetPassage", passage)
            self.history.finish(entry, "failed", message=str(exc))
            ui.notify(str(exc), type="negative", multi_line=True)
            return
        self.ai_task = asyncio.create_task(
            find_citations(
                text,
                ask,
                search,
                progress=progress,
                systems=systems,
                context=context,
                venue_stats=venue_stats,
                confirm=confirm,
                cited_papers=cited_papers,
                **checking,
            )
        )
        self._ai_busy(True, tx("window.is_reading", name=action.name, model=self.ai.model))
        try:
            run = await self.ai_task
        except asyncio.CancelledError:
            self.word.run_method("forgetPassage", passage)
            self._ai_busy(False, "")
            self.history.finish(entry, "cancelled")
            ui.notify(tx("window.cancelled", name=action.name))
            return
        except OpenAlexUsedUp:
            self.word.run_method("forgetPassage", passage)
            self._ai_busy(False, "")
            self.history.finish(entry, "refused", message=used_up_text())
            self._refuse_used_up(action.name)
            return
        except ProviderError as exc:
            self.word.run_method("forgetPassage", passage)
            self._ai_busy(False, "")
            self.history.finish(entry, "failed", message=str(exc))
            ui.notify(str(exc), type="negative", multi_line=True)
            if isinstance(exc, ProviderUnavailable) and self.ai.connection:
                self.ai.connection.check_now()
            return
        self._ai_busy(False, "")
        self._remember_checked(run.passed)
        groups = comment_groups(run)
        ids = await self.word.call("addCitationComments", passage, groups) if groups else []
        self.word.run_method("forgetPassage", passage)
        said = citing_notice(run)
        if groups and not ids:
            said = tx("window.the_text_changed_meanwhile_so")
        self.history.finish(
            entry,
            "shown" if ids else ("failed" if run.problem else "unchanged"),
            message=said,
            comment_id=ids[0] if ids else "",
        )
        ui.notify(said, multi_line=True)

    def _checking(self) -> dict:
        """For the citing runs: the citation check Literature review uses (decided
        2026-12-28), its reading notes for the paper's references, and the citations
        that passed before. Raises PromptError."""
        notes: dict[str, str] = {}
        review = self.review_panel.review
        for card in review.cards() if review else []:
            if card.note is None:
                continue
            ref = next(
                (r for r in self.docs.document.references if same_paper(r, plain(card.item))),
                None,
            )
            if ref:
                notes[ref["id"]] = card.note.text()
        return {
            "check_system": self.ai.system_prompt("review_check"),
            "notes": notes,
            "passed": set(self.docs.document.checked_citations),
        }

    def _remember_checked(self, marks: list[str]) -> None:
        """Citations that passed the check, kept with the paper so they aren't judged
        again until their sentence changes."""
        known = self.docs.document.checked_citations
        new = [m for m in dict.fromkeys(marks) if m not in known]
        if new:
            self.docs.document.checked_citations = known + new
            self.files.changed()

    def _cited_papers(self, ran_out: Callable[[], bool]):
        """For the citing runs (step 8c-3): the citations already in the passage, the
        paper's references for their keys with their abstracts and whether retracted
        (None for a key it doesn't have); OpenAlex used up meanwhile stops the run."""

        async def cited_papers(keys: list[str]) -> dict[str, dict | None]:
            refs = {r["id"]: r for r in self.docs.document.references}
            have = [plain(refs[k]) | {"id": k} for k in keys if k in refs]
            found = await cited_details(have) if have else []
            if ran_out():
                raise OpenAlexUsedUp
            out: dict[str, dict | None] = {k: None for k in keys}
            out.update({item["id"]: item for item in found})
            return out

        return cited_papers

    async def _refine_cite(self, key: str, request: str = "", again: tuple | None = None) -> None:
        """Refine & cite (PLAN.md §12 step 8c-2): the claims of the selection and their
        papers, found as Find citations finds them; then the passage improved as Refine
        does, citing those papers by number. The rewrite is one tracked change without
        citations; the papers it cited go in a comment on the passage, the card Find
        citations gives (Insert / Dismiss), Insert putting each where the rewrite cited
        it, or in the original sentence once the rewrite is rejected (step 8c-2d).
        `again`: a refused result tried once more, as Refine's is: the marked text, its
        context, and the papers found and checked then (only the model asked again)."""
        action = ACTIONS.get(key)
        latex = self.view == "LaTeX"
        if again:
            pending_id = again[0]
            selection = {"text": again[1], "context": again[2]}
        else:
            pending_id = new_id("p")
            selection = await self.word.call("beginPending", pending_id)
        if not selection:
            ui.notify(tx("window.select_some_text_first"))
            return
        if selection.get("refused"):
            ui.notify(selection["refused"])
            return
        text = selection["text"]
        context = PaperContext.from_editor(selection.get("context"), self.docs.document.language)
        read = text
        if latex:  # the claims are read from the text without its commands
            paragraphs = re.split(r"\n[ \t]*\n", text)
            read = "\n".join(p for p in (plain_text(p) for p in paragraphs) if p)
        entry = self.history.start(
            key, action.name, self.ai.provider.name, self.ai.model, text, author=self._your_name()
        )
        pieces = not latex and has_latex_pieces(text)

        async def ask(system: str, user: str) -> str:
            return await self.ai.ask(key, system, user)

        ran_out = self._ran_out()

        async def search(words: str) -> list[dict]:
            found = await self.references_panel._find(words, topic=True)
            if ran_out():  # used up midway: the whole run discarded
                raise OpenAlexUsedUp
            return self.references_panel.citable(found.items)

        async def venue_stats(ids: list[str]) -> dict:
            stats = await venues(ids)
            if ran_out():
                raise OpenAlexUsedUp
            return stats

        async def confirm(papers: list[NamedPaper]) -> list[dict | None]:
            found = await confirm_named(papers)
            if ran_out():
                raise OpenAlexUsedUp
            return [self._named_candidate(item) for item in found]

        def progress(done: int, total: int) -> None:
            self._ai_busy(
                True, tx("window.of", name=action.name, done=min(done + 1, total), total=total)
            )

        async def write(sources: list) -> Any:
            self._ai_busy(True, tx("window.is_writing", name=action.name, model=self.ai.model))
            return await self.ai.run_action(
                key,
                text,
                context,
                latex=latex,
                pieces=pieces,
                # Asked through Ask (increment 5): the writer's own words go with it.
                style=self._style(latex, False)
                + (f"\nThe writer's request: {request.strip()}" if request.strip() else ""),
                sources=sources_block(sources),
            )

        async def work():
            if again:  # the papers found before; only the model asked again
                return again[3], again[4], await write(again[4])
            systems = tuple(self.ai.system_prompt(k) for k in CITING_PROMPTS)
            run = await find_citations(
                read,
                ask,
                search,
                progress=progress,
                systems=systems,
                venue_stats=venue_stats,
                confirm=confirm,
                cited_papers=self._cited_papers(ran_out),  # checked too (8c-3)
                **self._checking(),
            )
            self._remember_checked(run.passed)
            sources = sources_from(run)
            if not sources:
                return run, sources, None
            return run, sources, await write(sources)

        started = time.perf_counter()
        self.ai_task = asyncio.create_task(work())
        self._ai_busy(True, tx("window.is_reading", name=action.name, model=self.ai.model))
        try:
            run, sources, suggestion = await self.ai_task
        except asyncio.CancelledError:
            await self.word.call("cancelPending", pending_id)
            self._ai_busy(False, "")
            self.history.finish(entry, "cancelled")
            ui.notify(tx("window.cancelled", name=action.name))
            return
        except OpenAlexUsedUp:  # used up midway: the whole run discarded
            await self.word.call("cancelPending", pending_id)
            self._ai_busy(False, "")
            self.history.finish(entry, "refused", message=used_up_text())
            self._refuse_used_up(action.name)
            return
        except (ProviderError, PromptError, SelectionTooLong) as exc:
            await self.word.call("cancelPending", pending_id)
            self._ai_busy(False, "")
            self.history.finish(entry, "failed", message=str(exc))
            ui.notify(str(exc), type="negative", multi_line=True)
            if isinstance(exc, ProviderUnavailable) and self.ai.connection:
                self.ai.connection.check_now()
            return
        if suggestion is None and check_clause(run) and not run.problem:
            # No paper to cite, but the citations already there were checked (8c-3):
            # their lines shown on the passage, the text as it is.
            comment = {"id": new_id("c"), **cited_comment(run, sources, {})}
            applied = await self.word.call(
                "applyPending", pending_id, [["equal", text]], new_id("c"), "AI", comment
            )
            self._ai_busy(False, "")
            said = tx("window.no_papers_were_found_to", run=check_clause(run))
            self.history.finish(
                entry, "shown", message=said, comment_id=comment["id"] if applied else ""
            )
            ui.notify(said, multi_line=True)
            return
        if suggestion is None:  # no paper to cite: nothing is changed
            await self.word.call("cancelPending", pending_id)
            self._ai_busy(False, "")
            said = citing_notice(run) if run.problem or not run.claims else ""
            said = said or tx("window.no_papers_were_found_for")
            self.history.finish(entry, "failed" if run.problem else "unchanged", message=said)
            ui.notify(said, multi_line=True)
            return
        revised = without_fence(suggestion.revised) if latex else suggestion.revised
        details = {"usage": suggestion.usage, "seconds": suggestion.seconds}
        # Step 8c-2d: the rewrite goes in without its citations, one tracked change; the
        # papers it cited go in the comment, as Find citations gives them, each line
        # knowing where the marker put it in the new wording (Insert puts it there) and
        # its original sentence (if the rewrite is rejected). References are added only
        # on Insert.
        final = with_citations(revised, len(sources), {}, latex)[0]
        if not latex:  # footnotes each once, where they belong (step 7a-2)
            final = keep_markers(text, final)[0]
        at = marker_sentences(revised, len(sources))
        if latex:  # the lines' words are found as the Word view's text is
            at = {n: plain_text(words) for n, words in at.items()}
        segments = [list(x) for x in word_diff(text, final)]
        headline, problems = await self._result_problems(
            pending_id, text, final, latex=latex, insert=False
        )
        if problems:
            # As Refine's (step 10b): the note says why, with ↻ Try again; the text
            # stays marked meanwhile.
            self._ai_busy(False, "")
            self.history.finish(entry, "refused", message=", ".join(problems), **details)
            _log_refusal(action.name, problems, text, final)
            again_args = (pending_id, text, selection.get("context") or {}, run, sources)
            self._refused(
                action.name,
                problems,
                on_retry=lambda: self._run_action(key, again_args, request),
                on_close=lambda: self.word.run_method("cancelPending", pending_id),
                headline=headline,
            )
            return
        change_id = new_id("c")
        comment = {"id": new_id("c"), **cited_comment(run, sources, at)}
        papers = sum(1 for line in comment["lines"] if line["kind"] == "cite")
        changed = any(op != "equal" for op, _ in segments)
        # (The wording kept as it was: only the comment, on the passage.)
        applied = await self.word.call(
            "applyPending", pending_id, segments, change_id, "AI", comment
        )
        self._ai_busy(False, "")
        if not applied:
            self.history.finish(entry, "lost", **details)
            ui.notify(tx("window.the_selected_text_was_deleted"))
            return
        await self._latex_applied()
        self.history.finish(
            entry,
            "applied" if changed else "shown",
            change_ids=[change_id] if changed else [],
            comment_id=comment["id"],
            **details,
        )
        found = (
            tx("window.paper_to_cite", papers=papers, n=papers)
            if papers
            else tx("window.no_papers")
        )
        checks = check_clause(run)  # the citations already there (8c-3)
        found += f"; {checks}" if checks else ""
        review = (
            tx("window.review_the_tracked_change_and") if changed else tx("window.see_the_comment")
        )
        seconds = f"{time.perf_counter() - started:.0f}"
        ui.notify(
            tx("window.took_with", name=action.name, seconds=seconds, found=found, review=review)
        )

    def _reference_for(self, line: dict) -> tuple[str, list[dict]]:
        """A suggested paper's key in the paper's references: the one there, or the
        paper added (its log ops returned, to go in the citation's Undo step)."""
        refs = self.docs.document.references
        key = line.get("key") or ""
        if any(r["id"] == key for r in refs):
            return key, []
        item = dict(line.get("item") or {})
        if not item.get("title"):
            return "", []
        merged, changes = self.docs.add_items([item])
        key = next(
            (r["id"] for r in merged.references if same_paper(r, item)),
            changes[-1]["after"]["id"] if changes else "",
        )
        if changes:
            self._send_references()
            self.references_panel.render()
            self._references_changed()
        return key, changes

    async def _cite_insert(self, comment_id: str, index: int) -> None:
        """Insert on a Find citations line: the paper added to the references (or the
        one already there), then cited at the end of its sentence; one Undo takes back
        both (step 8c-1)."""
        line = await self.word.call("citationLine", comment_id, index)
        if not isinstance(line, dict) or line.get("kind") != "cite":
            return
        key, logged = self._reference_for(line)  # the reference added, logged with it
        if not key:
            return
        if not await self.word.call("citeAt", comment_id, index, key, logged or None):
            if logged:  # added all the same: its own step for Undo
                self.word.run_method("logReferences", logged)
            ui.notify(tx("window.that_sentence_has_changed_cite", key=key))

    async def _cite_remove(self, comment_id: str, index: int) -> None:
        """Remove on a citation already there that doesn't support its sentence (step
        8c-3): its key taken out of that sentence's citation; the reference removed too
        when nothing else cites it, in the same Undo step."""
        line = await self.word.call("citationLine", comment_id, index)
        if not isinstance(line, dict) or line.get("kind") != "cited":
            return
        key = str(line.get("key") or "")
        refs = self.docs.document.references
        at = next((i for i, r in enumerate(refs) if r["id"] == key), None)
        ops = [{"before": refs[at], "after": None, "index": at}] if at is not None else None
        done = await self.word.call("uncite", comment_id, index, ops)
        if not isinstance(done, dict):
            ui.notify(tx("window.that_sentence_has_changed_remove", key=key))
            return
        if done.get("reference") and at is not None:
            if self.docs.swap_reference(refs[at], None, at):
                self.references_panel.render()
                self._references_changed()

    async def _cite_replace(self, comment_id: str, index: int, to: int) -> None:
        """Replace with X on a citation already there that doesn't support its sentence
        (step 8c-3 increment 2): in that sentence's citation its key becomes the
        suggested paper's (added to the references if needed); the old reference
        removed when nothing else cites it; one Undo step for all."""
        line = await self.word.call("citationLine", comment_id, index)
        target = await self.word.call("citationLine", comment_id, to)
        if not isinstance(line, dict) or line.get("kind") != "cited":
            return
        if not isinstance(target, dict) or target.get("kind") != "cite" or target.get("state"):
            return
        old = str(line.get("key") or "")
        key, logged = self._reference_for(target)
        if not key:
            return
        refs = self.docs.document.references
        at = next((i for i, r in enumerate(refs) if r["id"] == old), None)
        drop = [{"before": refs[at], "after": None, "index": at}] if at is not None else None
        done = await self.word.call("recite", comment_id, index, to, key, logged or None, drop)
        if not isinstance(done, dict):
            if logged:  # added all the same: its own step for Undo
                self.word.run_method("logReferences", logged)
            ui.notify(tx("window.that_sentence_has_changed_replace", old=old, key=key))
            return
        if done.get("reference") and at is not None:
            if self.docs.swap_reference(refs[at], None, at):
                self.references_panel.render()
                self._references_changed()

    async def _cite_insert_all(self, comment_id: str) -> None:
        """Insert all (step 8b): every paper of the comment still open, in order."""
        for index in range(50):
            line = await self.word.call("citationLine", comment_id, index)
            if not isinstance(line, dict):
                break
            if line.get("kind") == "cite" and not line.get("state"):
                await self._cite_insert(comment_id, index)

    async def _answer_action(self, key: str) -> None:
        """An action whose answer goes to the side panel's AI tab (Explain): streamed,
        and the text stays as it is, so the user can go on writing meanwhile."""
        action = ACTIONS.get(key)
        selection = await self.word.call("readSelection")
        if not selection:
            ui.notify(tx("window.select_some_text_first"))
            return
        if selection.get("refused"):
            ui.notify(selection["refused"])
            return
        text = selection["text"]
        context = PaperContext.from_editor(selection.get("context"), self.docs.document.language)
        latex = self.view == "LaTeX"
        # Its figures, tables, equations… described, images for a model that sees them.
        pictures = await self._describe_blocks(context, selection.get("blocks"), text, latex)
        # The passage, kept for Add as comment while the card is open (PLAN.md §2.4);
        # comments are added in the Word view.
        passage = new_id("x")
        if not latex:
            await self.word.call("rememberPassage", passage)
        entry = self.history.start(
            key, action.name, self.ai.provider.name, self.ai.model, text, author=self._your_name()
        )
        self.panel.show_tab("AI")
        card = self.ai_panel.new_answer(
            action.name,
            text,
            self.ai.model,
            self._cancel_ai,
            on_close=lambda: self._answer_closed(passage),
        )
        self.answer_cards[passage] = card
        entry.passage = passage
        self.history.open_answers.add(passage)
        self.ai_task = asyncio.create_task(
            self.ai.stream_action(
                key,
                text if text.strip() else BLOCKS_ONLY,
                context,
                on_text=card.set_text,
                on_thinking=self._ai_thinking,
                latex=latex,
                pieces=not latex and has_latex_pieces(text),
                style=self._style(latex, False),
                pictures=pictures,
            )
        )
        self._ai_busy(
            True, tx("window.is_writing", name=action.name, model=self.ai.model), hide_toolbar=False
        )
        try:
            answer = await self.ai_task
        except asyncio.CancelledError:
            self._ai_busy(False, "")
            self.history.finish(entry, "cancelled")
            card.ended(tx("window.stopped"))
            return
        except (ProviderError, PromptError, SelectionTooLong) as exc:
            self._ai_busy(False, "")
            self.history.finish(entry, "failed", message=str(exc))
            card.ended(str(exc))
            if isinstance(exc, ProviderUnavailable) and self.ai.connection:
                self.ai.connection.check_now()
            return
        self._ai_busy(False, "")
        card.done(
            answer.text,
            answer.seconds,
            small_model=await self.ai.small_model(),
            on_comment=lambda: self._add_as_comment(passage, answer.text),
        )
        if latex:
            card.comment_state("latex")
        self.history.finish(entry, "shown", usage=answer.usage, seconds=answer.seconds)

    async def _field_suggest(self, field: str) -> None:
        """An opening field's action (PLAN.md §2.4): Suggest title, abstract or keywords,
        written from the whole paper, one suggestion as a tracked change in the field.
        Asked again (↻) while it is unresolved, the earlier suggestions go with the
        request and the new one takes the old one's place. In the LaTeX view (step 10d)
        the same, on the document as the LaTeX view has it: the Word view's editor,
        hidden, does the work, and the LaTeX view is written again with the change."""
        if self.ai_task and not self.ai_task.done():
            ui.notify(AI_BUSY)
            return
        latex = self.view == "LaTeX"
        if latex and not await self._sync_latex():
            return
        data = await self.word.call("fieldSuggestData", field)
        if not data or data.get("refused"):
            ui.notify((data or {}).get("refused") or tx("window.this_field_has_no_ai"))
            return
        key = data["key"]
        action = ACTIONS.get(key)
        if not await self._ai_ready():
            return
        why = self.ai.offline_reasons().get(key)
        if why:
            ui.notify(why)
            return
        current = str(data.get("current") or "")
        context = whole_paper(
            PaperContext.from_editor(data.get("context"), self.docs.document.language),
            sections_from_editor(data.get("sections")),
        )
        request = action.again(list(data.get("previous") or [])) if action.again else ""
        if key == "suggest_keywords":  # how many: within the template's limit
            request = "\n\n".join(filter(None, [count_request(data.get("room")), request]))
        if key == "suggest_abstract":  # the length the paper or its template asks for
            request = "\n\n".join(filter(None, [length_request(self.docs.abstract_words), request]))
        entry = self.history.start(
            key,
            action.name,
            self.ai.provider.name,
            self.ai.model,
            current,
            author=self._your_name(),
        )
        self.ai_task = asyncio.create_task(
            self.ai.stream_action(
                key, current, context, request=request, on_thinking=self._ai_thinking
            )
        )
        self._ai_busy(True, tx("window.is_writing", name=action.name, model=self.ai.model))
        try:
            answer = await self.ai_task
        except asyncio.CancelledError:
            self._ai_busy(False, "")
            self.history.finish(entry, "cancelled")
            ui.notify(tx("window.cancelled", name=action.name))
            return
        except (ProviderError, PromptError, SelectionTooLong) as exc:
            self._ai_busy(False, "")
            self.history.finish(entry, "failed", message=str(exc))
            ui.notify(str(exc), type="negative", multi_line=True)
            if isinstance(exc, ProviderUnavailable) and self.ai.connection:
                self.ai.connection.check_now()
            return
        self._ai_busy(False, "")
        details = {"usage": answer.usage, "seconds": answer.seconds}
        change_id = new_id("c")
        result: str | list[str] = answer.text
        if key == "suggest_keywords":
            result = answer.text.splitlines()
        # What was typed in the LaTeX view meanwhile is read in first, so it stays.
        if latex and (self.view != "LaTeX" or not await self._sync_latex()):
            self.history.finish(entry, "lost", **details)
            ui.notify(tx("window.the_latex_view_could_not_2"))
            return
        done = await self.word.call("applyFieldSuggestion", field, result, change_id, "AI")
        if done is True and latex:
            doc_json = await self.word.call("getJSON")
            if doc_json:
                self.docs.update_from_word(doc_json)
            await self._rewrite_latex()
        if done is True:
            self.history.finish(entry, "applied", change_ids=[change_id], **details)
            review = (
                tx("window.each_suggested_chip")
                if key == "suggest_keywords"
                else tx("window.the_tracked_change")
            )
            seconds = f"{answer.seconds:.1f}"
            ui.notify(tx("window.took_review", name=action.name, seconds=seconds, review=review))
        else:
            self.history.finish(entry, "lost", **details)
            ui.notify((done or {}).get("refused") or tx("window.the_field_changed_while_the"))

    async def _open_review(
        self, heading_id: str = "", again: bool = False, also: bool = False
    ) -> None:
        """Literature review (PLAN.md §2.4, step 9a-1): its dialog, for the Related work
        section at the cursor (the heading's button: that one), else the paper's first;
        without one it offers to add it. In the LaTeX view, from the AI menu, for the
        section around its cursor and its selected text, the paper read in first."""
        if self._reviewing():
            ui.notify(self.REVIEW_BUSY)
            return
        if self.ai_task and not self.ai_task.done():
            ui.notify(AI_BUSY)
            return
        latex = self.view == "LaTeX"
        place = None
        if latex:
            place = await self.word.call("latexReviewPlace")
            if not await self._sync_latex():
                return
        place = place or {}
        name = related_work_name(self.docs.language.code, self.docs.template.related_work_heading)

        async def load() -> dict | None:
            return await self.word.call(
                "reviewData", heading_id, place.get("heading") or "", place.get("selection")
            )

        async def add_section() -> dict | None:
            nonlocal heading_id
            if latex and not await self._sync_latex():
                return None
            heading_id = await self.word.call("addReviewSection", name)
            if latex:  # written in the Word view's document, shown again here
                doc_json = await self.word.call("getJSON")
                if doc_json:
                    self.docs.update_from_word(doc_json)
                await self._rewrite_latex()
                place.clear()
            return await load()

        async def set_section(id_: str) -> bool:
            # Continue: the section becomes the paper's literature review (its role).
            if not await self.word.call("setReviewSection", id_):
                return False
            if latex:  # the role is kept in the paper, not in the LaTeX
                doc_json = await self.word.call("getJSON")
                if doc_json:
                    self.docs.update_from_word(doc_json)
            return True

        async def suggest_keywords() -> None:
            await self._field_suggest("keywords")

        async def propose_themes(choices: dict) -> list[str] | None:
            # Step 9a-3: the themes from the introduction, the keywords, the Focus and
            # the section; the dialog shows them to edit. None: it failed, said here.
            if self.ai_task and not self.ai_task.done():
                ui.notify(AI_BUSY)
                return None
            if not await self._ai_ready():
                return None
            fresh = await load() or {}
            target = fresh.get("target") or {}
            asked = themes_request(
                intro=(fresh.get("intro") or {}).get("text") or "",
                keywords=list(fresh.get("keywords") or []),
                focus=choices["focus"],
                heading=target.get("heading") or "",
                section=target.get("text") or "",
                mode=choices["mode"],
                most=most,
            )
            try:
                system = self.ai.system_prompt("review_themes")
            except PromptError as exc:
                ui.notify(str(exc), type="negative", multi_line=True)
                return None
            self.ai_task = asyncio.create_task(self.ai.ask("review_themes", system, asked))
            self._ai_busy(
                True, tx("window.literature_review_is_proposing_themes", model=self.ai.model)
            )
            try:
                answer = await self.ai_task
            except asyncio.CancelledError:
                raise
            except (ProviderError, PromptError) as exc:
                ui.notify(str(exc), type="negative", multi_line=True)
                if isinstance(exc, ProviderUnavailable) and self.ai.connection:
                    self.ai.connection.check_now()
                return None
            finally:
                self._ai_busy(False, "")
            try:
                return parse_themes(answer, most)
            except Unusable:
                ui.notify(tx("window.gave_no_themes_add_your", model=self.ai.model))
                return []

        def go_on(choices: dict, themes: list[str]) -> None:
            # Step 9b: the search, its cards in the Literature review tab.
            self._start_review(choices, themes, heading_id, also=also and review is not None)

        data = await load()
        if not data:
            return
        most = max_themes(self.docs.template.review_words)  # room in the section's length
        review, ctx = self.review_panel.review, self.review_ctx
        if review is not None and not again and (data.get("target") or {}).get("set"):
            # 9e-1: once there is a review, the tab, its ticks read from the text.
            self._open_lit()
            await self._review_sync(data)
            return
        ReviewDialog(
            data,
            previous={"choices": ctx.get("choices") or {}, "themes": list(review.themes)}
            if review is not None and ctx
            else None,
            also=also and review is not None,
            most_themes=most,
            budget=self.docs.template.review_words,
            limit=self.docs.max_keywords,
            section_name=name,
            load=load,
            add_section=add_section,
            set_section=set_section,
            suggest_keywords=suggest_keywords,
            propose_themes=propose_themes,
            on_search=go_on,
        )

    # ------------------------------------------------------------------ literature review
    def _start_review(
        self, choices: dict, themes: list[str], heading_id: str, also: bool = False
    ) -> None:
        """Search (PLAN.md §12 step 9b): the Literature review tab opens with its progress;
        each theme searched with the dialog's filters; the cards ranked by data."""
        if self.review_task and not self.review_task.done():
            ui.notify(tx("window.a_literature_review_search_is"))
            return
        logging.getLogger(__name__).info(
            "Literature review: %s, %s themes, %s years, about %s papers, venues %s, "
            "sources %s, focus %s",
            choices["mode"],
            len(themes),
            choices["years"],
            choices["papers"],
            choices["venues"],
            ",".join(choices["sources"]),
            "given" if choices["focus"] else "none",
        )
        self.review_task = asyncio.create_task(
            self._review_search_here(choices, themes, heading_id, also)
        )

    async def _review_search_here(
        self, choices: dict, themes: list[str], heading_id: str, also: bool = False
    ) -> None:
        # A task of its own: its notices need the page's context.
        with self.panel.review_area:
            self._review_busy(True)
            try:
                await self._review_search(choices, themes, heading_id, also)
            finally:
                self._review_busy(False)

    REVIEW_BUSY = "A literature review is running; wait for it or cancel it in the Lit review tab."

    def _open_lit(self) -> None:
        """The Lit review tab shown and opened: a search starts, or AI → Literature
        review brings back the last one (decided 2026-12-28)."""
        review = self.review_panel.review
        if review is not None and review.dismissed:
            review.dismissed = False
            self._review_keep()
        self.panel.show_lit(True, open_it=True)

    def _close_lit(self) -> None:
        """The Lit review tab's Cancel: what runs cancelled, the tab hidden, and kept
        hidden with the paper until AI → Literature review (decided 2026-12-28)."""
        if self._reviewing():
            self._cancel_review()
        review = self.review_panel.review
        if review is not None:
            review.dismissed = True
            self._review_keep()
        self.panel.show_lit(False)

    def _reviewing(self) -> bool:
        return bool(self.review_task and not self.review_task.done())

    def _register(self, asked: bool = False) -> None:
        """Help → Register, or once after the first export (P5)."""
        register_dialog.show(
            self.registration,
            self._your_name,
            self._set_statistics,
            lambda: self.settings.get("app").privacy.statistics,
            asked=asked,
        )

    def _set_statistics(self, on: bool) -> None:
        """Ticked or unticked in the registration form: Settings → Privacy's switch."""
        self.settings.set("app", ("privacy", "statistics"), on)

    def _follow_statistics(self) -> None:
        """Anonymous statistics follow the setting; off deletes what was counted."""
        on = self.settings.get("app").privacy.statistics
        if STATS.on and not on:
            STATS.forget()
        STATS.on = on

    def _show_export_item(self, has_paper: bool) -> None:
        """File → Export greyed while there is no paper, as the preview's Export PDF."""
        item = getattr(self, "export_item", None)
        if item is None:
            return
        if has_paper:
            item.props(remove="disable title")
        else:
            item.props(f'disable title="{q(NO_PAPER)}"')

    def _review_step(self, step: str) -> None:
        """The Lit review tab's step, also in the status bar with its Cancel, from the
        search to the last paragraph (decided 2026-12-29)."""
        self.review_step = tx("window.literature_review_step", step=step)
        self._show_ai_status(self.review_step)

    def _review_busy(self, busy: bool) -> None:
        """While a review searches, judges or writes, its buttons are greyed: the
        heading's (and Reset role) and AI → Literature review…."""
        if not busy:
            self.review_step = ""
            if not (self.ai_task and not self.ai_task.done()):
                self._show_ai_status("")
        self.word.run_method("setReviewBusy", self.REVIEW_BUSY if busy else "")
        item = getattr(self, "review_item", None)
        if item is None:
            return
        if busy:
            item.props(f'disable title="{q(self.REVIEW_BUSY)}"')
        elif not (self.ai_task and not self.ai_task.done()):
            item.props(remove="disable title")

    async def _review_search(
        self, choices: dict, themes: list[str], heading_id: str, also: bool = False
    ) -> None:
        sources = set(choices["sources"])
        extras = {k for k in sources if k in SEARCHED} & self._extras()
        if "openalex" in extras:
            if self._openalex_missing():
                self._open_settings("references", "openalex")  # its free key, with the guide
                return
            if self._stop_used_up():
                await check_openalex_key(openalex_key())
                if ALLOWANCE.used_up():
                    self._refuse_used_up(tx("window.literature_review_2"))
                    return
        data = await self.word.call("reviewData", heading_id, "", None) or {}
        target = data.get("target") or {}
        section = target.get("heading") or "Literature review"
        refs = {str(r.get("id")): r for r in self.docs.document.references}
        cited = [refs[k] for k in target.get("citedKeys") or [] if k in refs]
        ran_out = self._ran_out()

        async def search(theme: str) -> list[dict]:
            found = await self.references_panel._find(
                theme, topic=True, extras=extras, library="zotero" in sources
            )
            if ran_out():
                raise OpenAlexUsedUp
            return self.references_panel.citable(found.items)

        async def venue_stats(ids: list[str]) -> dict:
            return await venues(ids) if "openalex" in extras else {}

        def progress(done: int, total: int, theme: str) -> None:
            self.review_panel.searching(section, done, total, theme)

        previous = self.review_panel.review
        current = previous if also else None
        if current is not None:
            # 9e-2: only new or changed themes searched (all when none is).
            themes = [t for t in themes if t not in current.themes] or themes
            for card in current.cards():
                card.fresh = False
        self._open_lit()
        progress(0, len(themes), themes[0])
        try:
            review = await run_search(
                themes,
                search,
                years=choices["years"],
                papers=int(choices["papers"]),
                venues=choices["venues"],
                cited=cited,
                venue_stats=venue_stats,
                progress=progress,
            )
            # The papers the section cites rated too (once): each matched to a theme.
            if current is None:
                to_rate, all_themes = review.cited, review.themes
            else:
                to_rate = [c for c in current.cited if c.relevance is None]
                all_themes = current.themes + [t for t in review.themes if t not in current.themes]
            unjudged = await self._judge_review(
                review, data, choices, section, cited=to_rate, themes=all_themes
            )
        except asyncio.CancelledError:
            self._review_restore(previous)  # said by Cancel
            return
        except OpenAlexUsedUp:
            self._review_restore(previous)
            self._refuse_used_up(tx("window.literature_review_2"))
            return
        if current is not None:
            added = merge_found(current, review, int(choices["papers"]), unjudged)
            fresh = sum(1 for c in current.cards() if c.fresh and c.ticked)
            ui.notify(
                tx(
                    "window.also_search_new_paper",
                    added=added,
                    n=added,
                )
                + (tx("window.ticked", fresh=fresh) if fresh else ".")
            )
            review = current
        else:
            preselect(review, int(choices["papers"]), unjudged)
        self.review_ctx = {
            "choices": choices,
            "data": data,
            "section": section,
            "searched": date.today().isoformat(),
        }
        sync_ticks(review, cited, target.get("citedElsewhere") or {}, list(refs.values()))
        self.review_panel.show(section, review)
        self._review_keep()

    def _tab_shown(self, name: str) -> None:
        if name == LIT and self.review_panel.review is None and not self._reviewing():
            with self.panel.review_area:
                ui.timer(0.05, self._review_cited, once=True)

    async def _review_cited(self) -> None:
        """No search yet: the papers the Related work section already cites (an imported
        or hand-written section), from the paper's references; Search… opens the dialog."""
        if self.review_panel.review is not None or self._reviewing():
            return
        data = await self.word.call("reviewData", "", "", None) or {}
        if self.review_panel.review is not None or self._reviewing():
            return  # a search began meanwhile
        target = data.get("target") or {}
        refs = {str(r.get("id")): r for r in self.docs.document.references}
        cited = [refs[k] for k in target.get("citedKeys") or [] if k in refs]
        if not target.get("id") or not cited:  # the section found (detected or set)
            self.review_panel.show_empty()
            return
        section = target.get("heading") or "Literature review"
        self.review_panel.show_cited(section, cited_cards(cited))

    def _review_restore(self, previous) -> None:
        """A search cancelled or refused: the review before it shown again, if any."""
        if previous is not None and self.review_ctx:
            self.review_panel.show(self.review_ctx["section"], previous)
        else:
            self.review_panel.show_empty()

    def _load_review(self) -> None:
        """The review kept with the paper (step 9e-1), shown in the Lit review tab; its
        ticks read from the section's text once the paper is in the editor."""
        self.review_change = ""
        got = from_cache(self.docs.document.review) if self.docs.document.review else None
        if got is None:
            self.review_ctx = {}
            self.review_panel.show_empty()
            self.panel.show_lit(False)
            return
        review, choices, section, searched = got
        if choices.get("mode") == "build":
            choices["mode"] = "extend"  # the selection built on is gone
        self.review_ctx = {"choices": choices, "data": {}, "section": section, "searched": searched}
        self.review_panel.show(section, review)
        # A search waiting to be written shows the tab; written or dismissed, hidden.
        self.panel.show_lit(review.written == "" and not review.dismissed)
        if review.written == "pending" and review.written_change:  # still waiting
            self.review_change = review.written_change
            self._watch_review_change()
        with self.panel.review_area:
            ui.timer(1.0, self._review_sync, once=True)

    async def _review_sync(self, data: dict | None = None) -> None:
        """The ticks from the section's citations (the text is the review's memory)."""
        review = self.review_panel.review
        if review is None or self._reviewing():
            return
        if data is None:
            data = await self.word.call("reviewData", "", "", None) or {}
        target = data.get("target") or {}
        if not target.get("set"):
            return  # no section holds the role: nothing to read the ticks from
        references = list(self.docs.document.references)
        refs = {str(r.get("id")): r for r in references}
        cited = [refs[k] for k in target.get("citedKeys") or [] if k in refs]
        if review.written == "done" and self._written_gone(review, target):
            # Most of the written text deleted: Write is back (decided 2026-12-28).
            review.written, review.written_text = "", ""
            # What is left is added to, not repeated; an empty section written afresh.
            left = str(target.get("allText") or "").strip()
            self.review_ctx.setdefault("choices", {})["mode"] = "extend" if left else "write"
            if not review.dismissed:
                self.panel.show_lit(True)
        sync_ticks(review, cited, target.get("citedElsewhere") or {}, references)
        self.review_ctx["data"] = data
        self.review_ctx["section"] = target.get("heading") or self.review_ctx["section"]
        self.review_panel.section = self.review_ctx["section"]
        self.review_panel.render()
        self._review_keep()

    @staticmethod
    def _written_gone(review, target: dict) -> bool:
        """Under half of the written text is still in the section (an empty section when
        what was written isn't known: a review written before this was kept)."""
        text = str(target.get("allText") or target.get("text") or "")
        if not review.written_text:
            return not text.strip()
        return review.written_kept(text) < WRITTEN_KEPT

    def _review_soon(self) -> None:
        """The section changed: a written review checks it again after a pause."""
        panel = getattr(self, "review_panel", None)
        review = panel.review if panel else None
        if review is None or review.written != "done":
            return
        if self.review_sync_timer:
            self.review_sync_timer.cancel()
        with self.panel.review_area:
            self.review_sync_timer = ui.timer(REVIEW_SYNC_DELAY, self._review_sync, once=True)

    def _review_keep(self) -> None:
        """The review kept with the paper (step 9e-1): saved with it from now on."""
        review, ctx = self.review_panel.review, self.review_ctx
        if review is None or not ctx:
            return
        searched = ctx.get("searched") or date.today().isoformat()
        kept = cache_json(review, ctx["choices"], ctx["section"], searched)
        if kept != self.docs.document.review:
            self.docs.document.review = kept
            self.files.changed()

    async def _judge_review(
        self,
        review,
        data: dict,
        choices: dict,
        section: str,
        cited: list | None = None,
        themes: list[str] | None = None,
    ) -> int:
        """Step 9c: the model rates the papers found, a few at a time, with the search's
        progress, then the papers the section cites (`cited`, each matched to one of
        `themes`); another AI action running is waited for. Returns how many found papers
        stayed unjudged (all of them when the model can't be reached)."""
        cited = cited or []
        found = sum(len(v) for v in review.by_theme.values())
        count = found + len(cited)
        if not count:
            return 0
        self.review_panel.judging(section, 0, count)
        while self.ai_task and not self.ai_task.done():
            await asyncio.sleep(0.5)
        try:
            problem = await self._check_ai()
            system = None if problem else self.ai.system_prompt("review_judge")
        except PromptError as exc:
            ui.notify(str(exc), type="negative", multi_line=True)
            system = None
        if system is None:
            return found
        failed: list[Exception] = []

        async def ask(user: str) -> str:
            if failed:
                return ""  # the model can't be reached: the rest stays unjudged
            self.ai_task = asyncio.create_task(self.ai.ask("review_judge", system, user))
            try:
                return await self.ai_task
            except (ProviderError, PromptError) as exc:
                failed.append(exc)
                ui.notify(str(exc), type="negative", multi_line=True)
                if isinstance(exc, ProviderUnavailable) and self.ai.connection:
                    self.ai.connection.check_now()
                return ""

        intro = data.get("intro") or {}
        context = context_text(
            intro=intro.get("text") or "",
            keywords=list(data.get("keywords") or []),
            focus=choices.get("focus") or "",
            heading=section,
        )
        self._ai_busy(
            True,
            tx("window.literature_review_is_judging_papers", model=self.ai.model),
            hide_toolbar=False,
        )
        try:
            unjudged = (
                await judge_review(
                    review,
                    context,
                    ask,
                    progress=lambda done, total: self.review_panel.judging(section, done, count),
                )
                if found
                else 0
            )
            if cited and not failed:
                await judge_cited(
                    cited,
                    list(themes or review.themes),
                    context,
                    ask,
                    progress=lambda done: self.review_panel.judging(section, found + done, count),
                )
            return unjudged
        finally:
            self._ai_busy(False, "")

    def _cancel_review(self) -> None:
        if self.review_task and not self.review_task.done():
            self.review_task.cancel()
            ui.notify(tx("window.literature_review_cancelled"))

    def _review_write(self, cards: list) -> None:
        """Write from N selected (step 9d): the notes, then the text, as a long job of
        the tab with its progress and Cancel."""
        if self.review_task and not self.review_task.done():
            ui.notify(tx("window.the_literature_review_is_busy"))
            return
        # The progress view at once, with Cancel (2026-12-27): no Write to press again.
        self.review_panel.working(tx("window.getting_ready"), 0, 1, "")
        self.review_task = asyncio.create_task(self._review_writing_here())

    async def _review_writing_here(self) -> None:
        # A task of its own: its notices and timer need the page's context.
        with self.panel.review_area:
            self._review_busy(True)
            try:
                await self._review_writing()
            finally:
                self._review_busy(False)
                # Stopped before writing, cancelled, failed or written: the cards again
                # (read-only once written).
                self.review_panel.render()

    async def _review_writing(self) -> None:
        """A note per ticked paper (from its abstract, 9d-1), then the section's text from
        the notes, a paragraph per theme and a closing one, as one tracked change by the
        AI with its citations; the papers cited added to the references (one Undo step
        of their own). Unused picks are said and not added."""
        review = self.review_panel.review
        ctx = self.review_ctx
        if review is None or not ctx or not review.ticked():
            return
        if self.review_change and await self.word.call("changesPending", [self.review_change]):
            ui.notify(tx("window.accept_or_reject_the_literature"))
            return
        while self.ai_task and not self.ai_task.done():
            await asyncio.sleep(0.5)
        if not await self._ai_ready():
            return
        latex = self.view == "LaTeX"
        if latex and not await self._sync_latex():
            return
        if not ctx.get("data"):  # reopened: the paper read now
            ctx["data"] = await self.word.call("reviewData", "", "", None) or {}
        choices, data, section = ctx["choices"], ctx["data"], ctx["section"]
        mode = choices.get("mode") or "write"
        if mode == "extend" and not plan(review, mode, EXTEND_MIN_WORDS):
            ui.notify(tx("window.to_extend_the_section_tick"))
            return
        selected = str(data.get("selection") or "")
        pending_id = new_id("p")
        place = await self.word.call("beginReviewText", pending_id, mode, selected)
        if not isinstance(place, dict) or place.get("refused"):
            ui.notify((place or {}).get("refused") or tx("window.the_section_can_t_be"))
            return
        context = context_text(
            intro=(data.get("intro") or {}).get("text") or "",
            keywords=list(data.get("keywords") or []),
            focus=choices.get("focus") or "",
            heading=section,
        )
        language = self.docs.language.ai_name
        ticked = review.ticked()
        entry = self.history.start(
            "review_write",
            "Literature review",
            self.ai.provider.name,
            self.ai.model,
            place.get("text") or "",
            author=self._your_name(),
        )
        failed: list[Exception] = []

        async def ask(prompt: str, user: str) -> str:
            if failed:
                return ""
            system = self.ai.system_prompt(prompt)
            self.ai_task = asyncio.create_task(self.ai.ask(prompt, system, user))
            try:
                return await self.ai_task
            except (ProviderError, PromptError) as exc:
                failed.append(exc)
                ui.notify(str(exc), type="negative", multi_line=True)
                if isinstance(exc, ProviderUnavailable) and self.ai.connection:
                    self.ai.connection.check_now()
                return ""

        # Keys stand in until the text is final: only the papers it cites are added.
        tokens: dict[str, Any] = {}

        def key_of(card) -> str:
            token = f"sciribereview{len(tokens) + 1}x"
            for t, c in tokens.items():
                if c is card:
                    return t
            tokens[token] = card
            return token

        self._ai_busy(
            True, tx("window.literature_review_is_writing", model=self.ai.model), hide_toolbar=False
        )
        started = time.perf_counter()
        try:
            need = [c for c in ticked if c.note is None]
            # 9d-2: the parts of each full text free to read (the author's Zotero copy
            # first when Zotero is connected), kept for the session.
            use_zotero = "zotero" in (choices.get("sources") or []) and (
                await zotero_status() == ZOTERO_CONNECTED
            )
            await read_full_texts(
                [c.item for c in need],
                self.full_texts,
                use_zotero=use_zotero,
                progress=lambda d, t: self.review_panel.working(
                    tx("window.reading_full_texts_of", d=min(t, d + 1), t=t),
                    d,
                    t,
                    tx("window.open_access_papers_and_your"),
                ),
            )
            for card in need:
                card.full = self.full_texts.get(full_key(card.item), ("", ""))[0]
            missing = await take_notes(
                need,
                context,
                language,
                ask,
                progress=lambda d, t: self.review_panel.working(
                    tx("window.noting_of_papers", d=min(t, d + 1), t=t),
                    d,
                    t,
                    tx("window.reading_each_paper_s_abstract"),
                ),
            )
            written = await write_text(
                review,
                context=context,
                language=language,
                heading=section,
                mode=mode,
                section=str(place.get("section") or ""),
                selection=selected,
                ask=ask,
                key_of=key_of,
                words=self.docs.template.review_words,
                existing=len(str(place.get("section") or "").split()),
                progress=lambda d, t, theme: self.review_panel.working(
                    tx("window.writing_of_paragraphs", d=min(t, d + 1), t=t),
                    d,
                    t,
                    tx("window.the_closing_paragraph")
                    if theme == "gap"
                    else f"“{theme}”"
                    if theme
                    else "",
                ),
            )
        except asyncio.CancelledError:
            await self.word.call("reviewCancel", pending_id)
            self.history.finish(entry, "cancelled")
            self.review_panel.render()
            return
        finally:
            self._ai_busy(False, "")
        if not written.paragraphs:
            await self.word.call("reviewCancel", pending_id)
            said = tx("window.the_ai_wrote_nothing_usable")
            self.history.finish(entry, "failed", message=said)
            self.review_panel.render()
            if not failed:
                ui.notify(tx("window.literature_review", said=said))
            return
        # The papers cited become references (the section's own are already there).
        logged: list[dict] = []
        real: dict[str, str] = {}
        for token, card in tokens.items():
            if card.cited_here:
                real[token] = str(card.item.get("id") or "")
                continue
            if all(card is not c for c in written.cited):
                continue
            key, changes = self._reference_for({"item": card.item})
            real[token] = key
            logged += changes
        paragraphs = []
        for para in written.paragraphs:
            for token, key in real.items():
                para = para.replace(token, key)
            paragraphs.append(re.sub(r"\\cite\{[^}]*sciribereview\d+x[^}]*\}", "", para))
        # Each cited sentence checked against its paper's note; doubtful ones get a
        # comment on the new text (Remove / Dismiss).
        by_key = {key: tokens[token] for token, key in real.items() if key}
        self._ai_busy(
            True,
            tx("window.literature_review_is_checking_citations", model=self.ai.model),
            hide_toolbar=False,
        )
        passed: list[str] = []  # remembered with the paper (decided 2026-12-28)
        try:
            flagged, unchecked = await check_citations(
                paragraphs,
                by_key,
                context,
                ask,
                passed=passed,
                progress=lambda d, t: self.review_panel.working(
                    tx("window.checking_of_paragraphs", d=min(t, d + 1), t=t),
                    d,
                    t,
                    tx("window.does_each_paper_support_the"),
                ),
            )
            repaired = 0
            if flagged:  # put right before the user sees them (decided 2026-12-28)
                paragraphs, flagged, repaired, again = await repair_citations(
                    paragraphs,
                    flagged,
                    by_key,
                    context,
                    ask,
                    passed=passed,
                    progress=lambda d, t: self.review_panel.working(
                        tx("window.fixing_citations_of", d=min(t, d + 1), t=t),
                        d,
                        t,
                        tx("window.rewording_what_a_paper_doesn"),
                    ),
                )
                unchecked += again
        except asyncio.CancelledError:
            await self.word.call("reviewCancel", pending_id)
            self.history.finish(entry, "cancelled")
            self.review_panel.render()
            return
        finally:
            self._ai_busy(False, "")
        self._remember_checked(passed)
        comment = (
            {"id": new_id("c"), "text": check_comment(flagged), "lines": flagged}
            if flagged
            else None
        )
        change_id = new_id("c")
        applied = await self.word.call(
            "reviewInsert", pending_id, paragraphs, change_id, "AI", place.get("mode"), comment
        )
        if logged:
            self.word.run_method("logReferences", logged)
        if not applied:
            self.history.finish(entry, "lost")
            self.review_panel.render()
            ui.notify(tx("window.the_section_changed_while_the"))
            return
        if latex:  # written in the Word view's document, shown again here
            doc_json = await self.word.call("getJSON")
            if doc_json:
                self.docs.update_from_word(doc_json)
            await self._rewrite_latex()
        if comment:  # opened beside the text, as the other AI actions' comments are
            self.word.run_method("openComment", comment["id"])
        self.review_change = change_id
        review.written, review.written_change = "pending", change_id
        review.written_text = "\n".join(without_citations(p) for p in paragraphs)
        self.history.finish(
            entry,
            "applied",
            change_ids=[change_id],
            comment_id=comment["id"] if comment else "",
        )
        self.review_panel.render()
        self._review_keep()  # the notes and the written state kept with the paper
        self.panel.show_lit(False)  # written: the tab's work is done (decided 2026-12-28)
        self._watch_review_change()
        cited = len(written.cited)
        said = tx(
            "window.review_wrote",
            paragraphs=tx("window.paragraphs", n=len(paragraphs)),
            papers=tx("window.papers", n=cited),
            seconds=f"{time.perf_counter() - started:.0f}",
        )
        if repaired:
            said += tx("window.sentence_reworded_to_fit_sources", repaired=repaired, n=repaired)
        if flagged:
            n = len(flagged)
            said += tx("window.citation_may_not_fit_see", n_value=n, n=n)
        if written.unused:
            n = len(written.unused)
            said += tx("window.picked_paper_weren_t_cited", n_value=n, n=n)
        if written.failed or missing or unchecked:
            said += tx("window.the_ai_couldn_t_do")
        ui.notify(said, multi_line=True)

    def _watch_review_change(self) -> None:
        """While the review's text waits, the cards are read-only; checked every two
        seconds until it is accepted (they stay so, until a new search) or rejected or
        gone (Write comes back), decided 2026-12-27."""

        async def check() -> None:
            if not self.review_change:
                timer.cancel()
                return
            if not await self.word.call("changesPending", [self.review_change]):
                change, self.review_change = self.review_change, ""
                timer.cancel()
                review = self.review_panel.review
                if review is not None and review.written_change == change:
                    accepted = self._decision(change) == "accepted"
                    review.written = "done" if accepted else ""
                    review.written_change = ""
                    self.review_panel.render()
                    self._review_keep()
                    if not accepted and not review.dismissed:  # rejected: Write again
                        self.panel.show_lit(True)
                await self._review_sync()  # accepted: its papers are in the text now

        with self.panel.review_area:
            timer = ui.timer(2.0, check)

    def _decision(self, change_id: str) -> str:
        """How a tracked change was decided ("accepted", "rejected"), as the AI history
        heard it; "" when it isn't known (undone, or decided before this session)."""
        for entry in self.history.entries:
            if change_id in entry.decisions:
                return entry.decisions[change_id]
        return ""

    async def _run_menu_action(self, key: str) -> None:
        """An AI action from the AI menu: on the Word view's selection."""
        await self._run_action(key)

    def _open_ask(self) -> None:
        """AI → Ask… (⌘J in the Word view): the box above the selection or the cursor."""
        self.word.run_method("openAsk")

    async def _ask(self, data: dict) -> None:
        """Ask (PLAN.md §2.4): the model says whether the request is a question, answered
        in the AI tab like Explain, or an edit, a tracked change in the selected text (at
        the cursor without a selection: inserted text). The parts of the paper the
        request names are sent as context too (PLAN.md §8.5)."""
        if data.get("refused"):
            ui.notify(data["refused"])
            return
        pending_id = data["id"]

        async def drop(message: str = "") -> None:
            await self.word.call("cancelPending", pending_id)
            if message:
                ui.notify(message)

        if self.ai_task and not self.ai_task.done():
            await drop(AI_BUSY)
            return
        if not await self._ai_ready():
            await drop()
            return
        why = self.ai.offline_reasons().get("ask")
        if why:
            await drop(why)
            return
        request, text = data["request"], data.get("text") or ""
        latex = self.view == "LaTeX"
        # The sections with their roles, so a request can name one by its role
        # (PLAN.md §2.4): chosen in the outline (kept in the paper), else detected.
        language = self.docs.language.code
        chosen = [(b.text, b.role) for b in self.docs.document.blocks if b.type == "heading"]
        sections = with_roles(sections_from_editor(data.get("sections")), chosen, language)
        context = with_references(
            PaperContext.from_editor(data.get("context"), self.docs.document.language),
            request,
            sections,
            language=language,
        )
        pictures = await self._describe_blocks(context, data.get("blocks"), text, latex)
        # Only blocks selected (a chart, an equation): asked about, not at the cursor,
        # and not rewritten.
        blocks_only = bool(data.get("blockOnly")) or (not text.strip() and bool(context.blocks))
        note = ", ".join(name for name, _ in context.referenced)
        model = self.ai.model
        entry = self.history.start(
            "ask",
            "Ask",
            self.ai.provider.name,
            model,
            text,
            author=self._your_name(),
            request=request,
        )
        card = None

        def show_card():
            nonlocal card
            if card is None:
                self.panel.show_tab("AI")
                card = self.ai_panel.new_answer(
                    tx("window.ask"),
                    request,
                    model,
                    self._cancel_ai,
                    note=tx("window.context", note=note) if note else "",
                    on_close=lambda: self._answer_closed(pending_id),
                )
                self.answer_cards[pending_id] = card
                entry.passage = pending_id
                self.history.open_answers.add(pending_id)
                self.history.changed()
                # The text stays as it is; its passage is kept for Add as comment.
                self.word.run_method("answerShown", pending_id)
            return card

        def on_text(raw: str) -> None:
            kind, body = parse_reply(raw)
            if kind == "answer":
                show_card().set_text(body)
            elif kind == "edit":
                self.ai_status.text = tx("window.ask_is_writing_the_change", model=model)
                self.ai_status.props(f'title="{q(self.ai_status.text)}"')
            elif kind in ("find", "cite"):
                self.ai_status.text = tx("window.ask_looking_for_papers")
                self.ai_status.props(f'title="{q(self.ai_status.text)}"')

        self.ai_task = asyncio.create_task(
            self.ai.stream_action(
                "ask",
                BLOCKS_ONLY if blocks_only else text,
                context,
                on_text=on_text,
                on_thinking=self._ai_thinking,
                request=request,
                latex=latex,
                pieces=not latex and has_latex_pieces(text),
                style=self._style(latex, not text),
                pictures=pictures,
            )
        )
        self._ai_busy(True, tx("window.ask_is_working", model=model), hide_toolbar=False)
        try:
            answer = await self.ai_task
        except asyncio.CancelledError:
            self._ai_busy(False, "")
            self.history.finish(entry, "cancelled")
            if card:
                card.ended(tx("window.stopped"))
            await drop("" if card else tx("window.ask_cancelled"))
            return
        except (ProviderError, PromptError, SelectionTooLong) as exc:
            self._ai_busy(False, "")
            self.history.finish(entry, "failed", message=str(exc))
            if card:
                card.ended(str(exc))
            await drop("" if card else str(exc))
            if isinstance(exc, ProviderUnavailable) and self.ai.connection:
                self.ai.connection.check_now()
            return
        self._ai_busy(False, "")
        details = {"usage": answer.usage, "seconds": answer.seconds}
        kind, body = parse_reply(answer.text, final=True)
        if blocks_only and kind != "answer":
            # A figure, table or equation alone has no text to change or cite.
            self.history.finish(entry, "unchanged", message=BLOCKS_ONLY_EDIT, **details)
            if card:
                card.ended(BLOCKS_ONLY_EDIT)
            await drop("" if card else BLOCKS_ONLY_EDIT)
            return
        if kind in ("find", "cite"):
            # A request about papers (step 8c-2c increment 5): Find citations or Refine &
            # cite on the same text, their search, judging and checks; at the cursor,
            # Find citations on its sentence.
            key = "refine_cite" if kind == "cite" and text else "find_citations"
            name = ACTIONS.get(key).name
            self.history.finish(
                entry, "unchanged", message=tx("window.handed_to", name=name), **details
            )
            if card:
                card.ended(tx("window.handed_to", name=name))
            if not await self.word.call("selectPending", pending_id):
                await drop(tx("window.the_text_changed_meanwhile_try"))
                return
            await self._run_action(key, request=request if key == "refine_cite" else "")
            return
        if kind == "answer":
            done = show_card()
            # Add as comment needs a passage: Ask at the cursor has none.
            on_comment = (
                (lambda: self._add_as_comment(pending_id, body.strip(), request)) if text else None
            )
            done.done(
                body.strip(),
                answer.seconds,
                small_model=await self.ai.small_model(),
                on_comment=on_comment,
            )
            if latex and on_comment:
                done.comment_state("latex")
            self.history.finish(entry, "shown", **details)
            return
        revised = clean_edit(body, text)
        if latex:
            revised = without_fence(revised)
        headline, problems = await self._result_problems(
            pending_id, text, revised if text else revised.strip(), latex=latex, insert=not text
        )
        if problems:
            self.history.finish(entry, "refused", message=", ".join(problems), **details)
            _log_refusal("Ask", problems, text, revised)
            self._refused(
                tx("window.ask"),
                problems,
                on_retry=lambda: self._ask(data),
                on_close=drop,
                headline=headline,
            )
            return
        change_id = new_id("c")
        if text:
            if not latex:  # footnotes each once, where they belong (step 7a-2)
                revised = keep_markers(text, revised)[0]
            segments = [list(s) for s in word_diff(text, revised)]
            if all(op == "equal" for op, _ in segments):
                await drop(tx("window.ask_no_changes_suggested"))
                self.history.finish(entry, "unchanged", **details)
                return
            applied = await self.word.call("applyPending", pending_id, segments, change_id, "AI")
        else:
            new = [revised.strip()] if latex else blocks(revised)
            applied = await self.word.call("insertPending", pending_id, new, change_id, "AI", "at")
        if applied:
            await self._latex_applied()
            self.history.finish(entry, "applied", change_ids=[change_id], **details)
            ui.notify(tx("window.ask_took", seconds=f"{answer.seconds:.1f}"))
        else:
            self.history.finish(entry, "lost", **details)
            await drop(
                tx("window.the_selected_text_was_deleted")
                if text
                else tx("window.the_place_for_the_text")
            )

    async def _describe_blocks(
        self, context: PaperContext, blocks: object, text: str, latex: bool
    ) -> list[Picture]:
        """The selection's figures, tables, equations… described in `context` for the
        model (Phase 5 step 6a-1b): from the Word view's list, or the figures the LaTeX
        view's text includes; the pictures a model that sees images is sent."""
        seen = await self.ai.pictures_seen()
        described = describe_blocks(
            blocks if isinstance(blocks, list) else [],
            self.docs.document.assets,
            latex=text if latex else "",
            seen=seen,
        )
        context.blocks = described.text
        return described.pictures or []

    def _style(self, latex: bool, new_text: bool) -> str:
        """The forms the model is to write in (defaults/structures.yaml): the paper's
        LaTeX in the LaTeX view; in the Word view, the Markdown Sciribe reads into its
        own blocks, for new text (Ask at the cursor). Edits of Word-view text stay
        plain text, as they are applied word by word."""
        if latex:
            return latex_style(self.docs.document)
        return word_note() if new_text else ""

    async def _result_problems(
        self, pending_id: str, text: str, result: str, *, latex: bool, insert: bool
    ) -> tuple[str, list[str]]:
        """Why an AI result can't be applied, and the refusal's headline; no problems
        when it can (PLAN.md §2.4, steps 10b, 10b-4, 10b-6). In order: something Sciribe
        can't show yet, or a citation or reference key the paper doesn't have; LaTeX
        commands broken or lost; a paper that compiled and wouldn't with the result."""
        missing = not_available(text, result, "latex" if latex else "word")
        if missing:
            return tx("window.the_ai_added_what_sciribe"), missing
        # Known: the keys cited in the paper, and its references (Refine & cite's).
        known = "".join(f"\\cite{{{r['id']}}}" for r in self.docs.document.references)
        keys = unknown_keys(result, self.docs.latex_source() + "\n" + text + "\n" + known)
        if keys:
            return tx("window.the_ai_used_keys_the"), keys
        if latex or has_latex_pieces(text):
            problems = latex_problems(text, result)
            if problems:
                return tx("window.the_ai_changed_the_latex"), problems
        if latex or set(_PIECES.findall(result)) - set(_PIECES.findall(text)):
            problems = await self._compile_problems(pending_id, result, latex=latex, insert=insert)
            if problems:
                return tx("window.the_ai_s_latex_doesn"), problems
        return "", []

    async def _compile_problems(
        self, pending_id: str, result: str, *, latex: bool, insert: bool
    ) -> list[str]:
        """An AI result compiled before it is applied (PLAN.md §2.4, steps 10b-4,
        10b-6): the compiler's first error when the paper compiles without it and not
        with it; nothing when it compiles, or when the paper didn't compile anyway. In
        the LaTeX view the result is compiled in its place; in the Word view, where
        only its inline pieces can break the paper, as a paragraph at the end."""
        if latex:
            texts = await self.word.call("latexWith", pending_id, result, insert)
            pair = (texts["before"], texts["after"]) if texts else None
        else:
            pair = self.docs.with_paragraph(result)
        if not pair:
            return []
        self.ai_status.text = tx("window.checking_that_the_latex_compiles")
        self.ai_status.props(f'title="{q(self.ai_status.text)}"')
        errors = await self.preview.breaks(
            self.docs.latex_preview(pair[0]), self.docs.latex_preview(pair[1])
        )
        # Without its line: it points into text that was not applied.
        return [e.message.removeprefix("LaTeX Error: ").rstrip(".") for e in errors[:1]]

    async def _latex_applied(self) -> None:
        """An AI result put in the LaTeX view: read into the document at once, so the
        AI history sees its change as pending."""
        if self.view == "LaTeX":
            self.latex_dirty = True
            await self._sync_latex()

    def _refused(
        self,
        name: str,
        problems: list[str],
        on_retry: Callable[[], Any],
        on_close: Callable[[], Any],
        headline: str = tx("window.the_ai_changed_the_latex"),
    ) -> None:
        """A result that would break the LaTeX is not applied (PLAN.md §2.4, step 10b):
        a note says why, with ↻ to try again; the text stays marked meanwhile."""
        box = self.refusal
        box.clear()
        closed = False

        def close(retry: bool = False) -> Any:
            nonlocal closed
            if closed:
                return None
            closed = True
            box.visible = False
            return on_retry() if retry else on_close()

        with box:
            with ui.element("div").classes("sc-refusal-text"):
                Text("strong", f"{name}: {headline}")
                Text("span", tx("window.nothing_was_applied", problems="; ".join(problems)))
            HtmlButton(tx("window.try_again"), lambda: close(True), classes="sc-refusal-retry")
            HtmlButton("✕", lambda: close(False), classes="sc-refusal-close").props(
                f'aria-label="{q(tx("common.close"))}" title="{q(tx("common.close"))}"'
            )
        box.visible = True
        ui.timer(20, lambda: close(False), once=True)

    def _cancel_ai(self) -> None:
        """The status bar's Cancel. During a literature review the whole review stops,
        also between the model's calls (reading full texts)."""
        if self._reviewing():
            self._cancel_review()
        elif self.ai_task and not self.ai_task.done():
            self.ai_task.cancel()

    def _ai_thinking(self, thinking: bool) -> None:
        """The status says the model is thinking until its answer starts (Phase 6 6a)."""
        said = self.ai_status.text
        if thinking:
            for doing in ("is writing…", "is working…"):
                if doing in said:
                    self._ai_was = doing  # put back when the answer starts
                    self.ai_status.text = said.replace(doing, "is thinking…")
        else:
            self.ai_status.text = said.replace("is thinking…", getattr(self, "_ai_was", ""))
        self.ai_status.props(f'title="{q(self.ai_status.text)}"')

    def _show_ai_status(self, text: str) -> None:
        """The status bar's AI line with Cancel; empty: the model's name again."""
        self.ai_status.text = text
        self.ai_status.props(f'title="{q(text)}"')  # cut with … when long; whole here
        self.ai_status_box.visible = bool(text)
        self.ai_model_line.visible = not text

    def _ai_busy(self, busy: bool, text: str, *, hide_toolbar: bool = True) -> None:
        # A literature review keeps its step there until it ends (_review_busy).
        step = getattr(self, "review_step", "")
        self._show_ai_status(step or (text if busy else ""))
        # One AI action at a time: the menu's others greyed, saying why.
        for item in getattr(self, "ai_items", []):
            if busy:
                item.props(f'disable title="{q(AI_BUSY)}"')
            elif item is getattr(self, "review_item", None) and self._reviewing():
                continue  # greyed until the review is done (_review_busy)
            else:
                item.props(remove="disable title")
        # The selection toolbar hidden unless the action keeps it; the field tags greyed.
        self.word.run_method("setAiBusy", busy and hide_toolbar, AI_BUSY if busy else "")

    # ---------------------------------------------------------- track changes
    def _send_review(self) -> None:
        """Track changes and Apply AI edits directly, to the Word view, and the
        toolbar button and LaTeX note showing whether tracking is on (PLAN.md §2.4)."""
        on = self.docs.document.track_changes
        name = self.settings.get("app").review.your_name
        self.word.run_method("setTracking", on, name)
        self.word.run_method("setYourName", name)
        self.word.run_method("setAiDirect", self.settings.get("ai").apply_edits_directly)
        self.track_label.text = (
            tx("toolbar.track_changes_on") if on else tx("command.review.track_changes")
        )
        keys = self.keys.text("review.track_changes")
        keys = f" ({keys})" if keys else ""
        if on:
            title = tx("toolbar.tracked_title", name=name, keys=keys)
            self.track_button.classes(add="on").props(f'aria-pressed="true" title="{q(title)}"')
        else:
            title = tx("toolbar.track_title", keys=keys)
            self.track_button.classes(remove="on").props(f'aria-pressed="false" title="{q(title)}"')
        self.track_menu_item.icon_html.content = app_icon("checkmark" if on else "document_edit")
        if on and not name and not self._asking_name:
            # A paper that tracks changes, and no name here (a co-author's paper): asked
            # before any edit; Cancel turns tracking off for this paper.
            self._asking_name = True
            with self.root:  # not inside the menu that opened the paper
                ui.timer(0.1, self._name_for_tracking, once=True)

    async def _name_for_tracking(self) -> None:
        try:
            name = await self._ask_your_name(
                tx("window.this_paper_tracks_changes"),
                tx("window.co_authors_see_it_or_off"),
                tx("window.track_my_changes"),
            )
        finally:
            self._asking_name = False
        if name:
            self.settings.set("app", ("review", "your_name"), name)
            return
        self._tracking_off(tx("window.track_changes_is_off"))

    def _tracking_off(self, message: str) -> None:
        """Track changes off for this paper (saved with it), with a message."""
        if not self.docs.document.track_changes:
            return
        self.docs.document.track_changes = False
        self._send_review()
        self.files.changed()
        ui.notify(message)

    async def _toggle_tracking(self) -> None:
        """Track changes on or off for this paper; saved with it. The first time, the
        user's name for their changes is asked for (PLAN.md §2.4)."""
        document = self.docs.document
        if not document.track_changes and not self.settings.get("app").review.your_name:
            name = await self._ask_your_name()
            if not name:
                return
            self.settings.set("app", ("review", "your_name"), name)
        document.track_changes = not document.track_changes
        self._send_review()
        self.files.changed()
        ui.notify(
            tx("window.track_changes_is_on")
            if document.track_changes
            else tx("window.track_changes_is_off")
        )

    async def _ask_your_name(
        self,
        title: str = tx("window.your_name_for_tracked_changes"),
        why: str = tx("window.co_authors_see_it_on"),
        ok: str = tx("window.turn_on_tracking"),
    ) -> str:
        """The name written into the user's tracked changes and comments: asked for,
        never taken from the computer. Kept on this computer; changed in Settings →
        General."""
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("width:440px"):
            Text("h2", title).style("margin:0;font-size:18px;font-weight:600")
            ui.label(tx("window.it_is_kept_on_this", why=why)).style("color:var(--sc-muted)")
            given = self.registration.details().get("name", "")
            box = (
                ui.input(placeholder=tx("window.your_full_name"), value=given)
                .props("dense outlined autofocus")
                .classes("w-full")
            )
            if given:  # where the name came from; the user confirms it
                ui.label(tx("window.from_your_registration")).classes("text-xs").style(
                    "color:var(--sc-muted);margin-top:-8px"
                )
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: dialog.submit(""), classes="btn")
                HtmlButton(
                    ok,
                    lambda: box.value.strip() and dialog.submit(box.value.strip()),
                    classes="pri",
                )
            box.on("keydown.enter", lambda: box.value.strip() and dialog.submit(box.value.strip()))
        dialog.on("hide", dialog.delete)
        return str(await dialog or "")

    # ------------------------------------------------------------- AI history
    def _your_name(self) -> str:
        return self.settings.get("app").review.your_name

    # ------------------------------------------------------------ references
    async def _pick_references(self) -> Path | None:
        """A references file, or a paper's PDF, the user picks (PLAN.md §3, steps 1a-2
        and 3c)."""
        return await self.files.ask_file(tx("window.open_references"), REFERENCE_TYPES)

    def _send_references(self) -> None:
        """The references to the editor, for completing \\cite keys and drawing the
        citation chips in the template's style (PLAN.md §3, step 1b)."""
        references = self.docs.document.references
        template = self.docs.template
        setup = citation_setup(
            self.docs.citation_style,
            references,
            template.references_heading,
            self.docs.document.references_heading,
            template.refname_macro,
            template.bibliography_style,
            self.docs.document.language,
            # The paper's own et al. rule, if it set one (step 7a-2a).
            template.etal_after if "etal_after" in self.docs.document.template_values else None,
        )
        self.word.run_method("setReferences", reference_summaries(references), setup)

    def _references_added(self, changes: list[dict], text: str) -> None:
        """Added in the References tab: one step in the editor's Undo, and the notice
        with Undo (step 3b-2)."""
        self.word.run_method("logReferences", changes)
        self.word.run_method("toast", text, "Undo", "undo")

    def _reference_removed(self, citations: int) -> None:
        """Removed in the References tab: a notice whose Undo is the editor's Undo,
        which brings back the reference with its citations (ref_log.js)."""
        text = (
            tx("window.reference_and_its_citations_removed")
            if citations
            else tx("window.reference_removed")
        )
        self.word.run_method("toast", text, "Undo", "undo")

    def _reference_history(self, change: dict) -> None:
        """The editor's Undo or Redo of a change to the references (removed, edited),
        or a citation of a removed reference back: the references follow
        (ref_log.js)."""
        changed = False
        for op in reversed(change.get("undo") or []):
            changed |= self.docs.swap_reference(op.get("after"), op.get("before"), int(op["index"]))
        for op in change.get("redo") or []:
            changed |= self.docs.swap_reference(op.get("before"), op.get("after"), int(op["index"]))
        if changed:
            self.references_panel.render()
            self._references_changed()

    def _references_changed(self) -> None:
        """References added or removed: saved, sent to the editor, and the preview
        compiled with them."""
        self._send_references()
        self.files.changed()
        self._preview(self.latex.value or "")

    def _load_history(self) -> None:
        """The history saved with the paper shown (PLAN.md §2.4)."""
        self.history.load(self.docs.document.ai_history)
        self.history_panel.set_saved(self.docs.document.save_history)
        self._history_follow()

    def _history_follow(self) -> None:
        """The rows' status follows the paper: its pending changes and comments."""
        document = self.docs.document
        comments = {c.id for c in document.anchored_comments()}
        self.history.refresh(document.pending_changes(), comments)

    def _history_changed(self) -> None:
        if not hasattr(self, "history_panel"):
            return
        document = self.docs.document
        rows = self.history.to_json()
        if rows != document.ai_history:
            document.ai_history = rows
            self.files.changed()
        self.history_panel.render()

    def _history_save(self, on: bool) -> None:
        self.docs.document.save_history = on
        self.history_panel.save._props["checked"] = on  # a redraw keeps the click
        self.files.changed()
        ui.notify(tx("window.the_ai_history_is_saved") if on else tx("window.the_ai_history_is_no"))

    async def _history_show(self, entry) -> None:
        """Show: a change selected, a comment's card made active, an answer's card in
        view (else its passage selected). Changes are shown in either view."""
        found = False
        if self.view == "LaTeX" and entry.outcome != "applied":
            ui.notify(tx("window.switch_to_the_word_view"))
            return
        if entry.outcome == "applied":
            found = await self.word.call("showChanges", entry.change_ids)
        elif entry.comment_id and entry.comment_id in self.history.comments:
            found = await self.word.call("showComment", entry.comment_id)
        elif entry.passage in self.answer_cards:
            card = self.answer_cards[entry.passage]
            self.panel.show_tab("AI")
            ui.run_javascript(
                f"getHtmlElement({card.box.id})?.scrollIntoView({{block: 'nearest'}})"
            )
            await self.word.call("selectPassage", entry.passage)
            found = True
        if not found:
            ui.notify(tx("window.it_is_no_longer_in"))

    async def _history_reject(self, entry) -> None:
        pending = [c for c in entry.change_ids if c in self.history.pending]
        if not pending or not await self.word.call("rejectChanges", pending):
            ui.notify(tx("window.its_changes_have_already_been"))

    # -------------------------------------------------------------- comments
    def _passages_changed(self, states: dict[str, str]) -> None:
        """Add as comment follows its comment and passage: enabled again when the
        comment is deleted, greyed while the text is gone (PLAN.md §2.4)."""
        for passage, state in states.items():
            card = self.answer_cards.get(passage)
            if card is not None:
                card.comment_state(state)

    def _answer_closed(self, passage: str) -> None:
        self.answer_cards.pop(passage, None)
        self.word.run_method("forgetPassage", passage)
        self.history.open_answers.discard(passage)
        self.history.changed()

    async def _add_as_comment(self, passage: str, text: str, question: str = "") -> bool:
        """Add as comment (PLAN.md §2.4): an AI tab answer becomes the AI's comment on
        the passage it is about (an Ask answer with its question). False when that
        passage is gone."""
        if self.view == "LaTeX":
            ui.notify(tx("window.switch_to_the_word_view_2"))
            return False
        comment_id = await self.word.call("addAIComment", passage, text, question)
        if comment_id:
            for entry in self.history.entries:
                if entry.passage == passage:
                    entry.comment_id = str(comment_id)
            self.history.changed()
            return True
        ui.notify(tx("window.the_text_this_answer_is"))
        return False

    async def _new_comment(self) -> None:
        """Review → New comment (PLAN.md §2.4): a card opens beside the selection, or
        the word at the cursor. The user's name is asked for first if not set."""
        why = await self.word.call("newComment")
        if why == "name":
            name = await self._ask_your_name(
                tx("window.your_name_for_comments"),
                tx("window.co_authors_see_it_on_2"),
                tx("window.continue"),
            )
            if not name:
                return
            self.settings.set("app", ("review", "your_name"), name)
            self._send_review()
            why = await self.word.call("newComment")
        if why:
            ui.notify(why)

    def _send_comments_shown(self) -> None:
        self.word.run_method("setCommentsShown", self.comments_shown, self.resolved_shown)
        self.show_comments_item.keys_label.set_text(tx("window.on") if self.comments_shown else "")
        self.show_resolved_item.keys_label.set_text(tx("window.on") if self.resolved_shown else "")

    def _toggle_comments(self) -> None:
        self.comments_shown = not self.comments_shown
        self._send_comments_shown()

    def _toggle_resolved(self) -> None:
        self.resolved_shown = not self.resolved_shown
        self.comments_shown = self.comments_shown or self.resolved_shown
        self._send_comments_shown()

    async def _go_to_change(self, direction: int) -> None:
        if not await self.word.call("goToChange", direction):
            ui.notify(tx("window.there_are_no_tracked_changes"))

    async def _decide_at_cursor(self, accept: bool) -> None:
        """Review → Accept change / Reject change: the one the cursor is in (P2), then
        the next one selected (decided 2026-12-28)."""
        if not await self.word.call("decideAtCursor", accept):
            ui.notify(tx("window.the_cursor_isn_t_in"))

    async def _resolve_all(self, accept: bool) -> None:
        await self.word.call("resolveAll", accept, None)  # every author's changes

    # -------------------------------------------------------------- dialogs
    async def _import_references(self) -> None:
        """References → Import references…: the References tab and its file button's
        choice (.bib, .ris, .enw, .json, or a paper as a PDF)."""
        self.panel.show_tab("References")
        await self.references_panel.open_file()

    def _faq(self) -> None:
        """Help → FAQ (PLAN.md §2.5.3): the questions of text/<language>/FAQ.md in
        groups, a search box, and live answers with this paper's own values."""
        items = faq.questions()
        with (
            self.root,
            ui.dialog() as dialog,
            ui.card().classes("p-6 gap-3").style("width:680px;max-width:92vw"),
        ):
            Text("h2", tx("window.frequently_asked_questions")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            search = (
                ui.input(placeholder=tx("window.search_the_questions"))
                .props("dense outlined clearable autofocus")
                .classes("w-full")
            )
            with ui.scroll_area().classes("w-full").style("height:min(60vh,520px)"):
                body = ui.column().classes("w-full gap-1")

            def show() -> None:
                body.clear()
                shown = [i for i in items if faq.matches(i, search.value or "")]
                with body:
                    if not shown:
                        ui.label(tx("window.no_question_matches")).style("color:var(--sc-muted)")
                    group = None
                    for item in shown:
                        if item.group != group:
                            group = item.group
                            Text("div", group).classes("sc-set-group")
                        with ui.expansion(item.question).classes("sc-faq w-full"):
                            linked_markdown(
                                item.answer,
                                on_guide=lambda slug, task: (
                                    dialog.close(),
                                    self._guide(slug, task),
                                ),
                            )

            search.on_value_change(lambda: show())
            show()
            with ui.row().classes("w-full items-center gap-1 text-sm"):
                ui.label(tx("window.didn_t_find_your_question")).style("color:var(--sc-muted)")
                HtmlButton(
                    "hello@sciribe.org",
                    lambda: open_user_link("mailto:hello@sciribe.org"),
                    classes="tb link",
                ).style("padding:0;min-height:0")
                ui.element("div").classes("grow")
                HtmlButton(tx("common.close"), dialog.close, classes="pri")
        dialog.on("hide", dialog.delete)
        dialog.open()

    def _guide(self, slug: str = "", task: str = "") -> None:
        """Help → User guide: the chapters on the left with a search, a chapter on the right;
        a guide link opens another chapter or task (PLAN.md §2.5.3)."""
        chapters = guide.chapters()
        if not chapters:
            return
        state = {"slug": slug}
        # A grid with plain scrolling boxes: WebKit doesn't size Quasar's scroll areas
        # in a flex column, so the text was cut off with no scrollbar.
        with (
            self.root,
            ui.dialog() as dialog,
            ui.card().classes("sc-ug-card p-0 gap-0"),
            ui.element("div").classes("sc-ug-win"),
        ):
            with ui.element("div").classes("sc-ug-nav"):
                Text("h2", tx("menu.help.guide")).style("margin:0;font-size:18px;font-weight:600")
                search = (
                    ui.input(placeholder=tx("window.search_the_guide"))
                    .props("dense outlined clearable")
                    .classes("w-full")
                )
                with ui.element("div").classes("sc-ug-list"):
                    nav = ui.column().classes("w-full gap-0")
            with ui.element("div").classes("sc-ug-page") as box:
                page = ui.column().classes("sc-ug w-full gap-1")
            with ui.element("div").classes("sc-ug-foot"):
                HtmlButton(tx("common.close"), dialog.close, classes="pri")

            def show_nav() -> None:
                nav.clear()
                words = search.value or ""
                with nav:
                    if not words.strip():
                        for number, chapter in enumerate(chapters, 1):
                            link = HtmlButton(
                                f"{number}. {chapter.title}",
                                lambda c=chapter: open_chapter(c.slug),
                                classes="tb sc-ug-link",
                            )
                            if chapter.slug == state["slug"]:
                                link.classes("on")
                        return
                    found = False
                    for chapter in chapters:
                        hits = [t for t in chapter.tasks if guide.matches(chapter, t, words)]
                        if not hits:
                            continue
                        found = True
                        Text("div", chapter.title).classes("sc-set-group")
                        for t in hits:
                            HtmlButton(
                                t.title,
                                lambda c=chapter, t=t: open_chapter(c.slug, t.anchor),
                                classes="tb sc-ug-link",
                            )
                    if not found:
                        ui.label(tx("window.no_task_matches")).style("color:var(--sc-muted)")

            def open_chapter(slug: str, task: str = "") -> None:
                chapter = next((c for c in chapters if c.slug == slug), chapters[0])
                state["slug"] = chapter.slug
                page.clear()
                target = None
                with page:
                    Text("h1", chapter.title)
                    if chapter.intro:
                        linked_markdown(chapter.intro, on_guide=open_chapter)
                    for t in chapter.tasks:
                        heading = Text("h3", t.title)
                        if t.anchor == task:
                            target = heading
                        linked_markdown(t.body, on_guide=open_chapter)
                show_nav()
                if target is not None:
                    ui.run_javascript(
                        f"setTimeout(() => document.getElementById('{target.html_id}')"
                        "?.scrollIntoView({block: 'start'}), 50)"
                    )
                else:
                    ui.run_javascript(f"document.getElementById('{box.html_id}').scrollTop = 0")

            search.on_value_change(lambda: show_nav())
            open_chapter(slug, task)
        dialog.on("hide", dialog.delete)
        dialog.open()

    # --------------------------------------------------------- citation style
    def _template_style_name(self) -> str:
        """The template's citation style as the dropdown names it: a .bst the template
        brought, *plainnat (from the template)*, its PDF made with it and the Word view
        drawn in the nearest style Sciribe has (step 7h, the old 6b-2)."""
        bst = self.docs.template.own_bst
        if bst:
            return tx("window.from_the_template", bst=bst)
        return style_name(self.docs.template_style)

    def _style_items(self, pick) -> None:
        """The styles offered, as one of our menus (the template bar's dropdown and the
        template dialog's): the template's first, then by kind; footnote styles listed
        as not yet supported (PLAN.md §3, step 6a)."""
        current, suggested = self.docs.citation_style, self.docs.template_style
        menu_item(
            tx("window.template_2", template_style_name=self._template_style_name()),
            lambda: pick(suggested),
            checked=current == suggested,
        )
        heads = {
            "author-date": tx("window.author_date"),
            "numeric": tx("window.numbered"),
            "note": tx("window.footnotes"),
        }
        kind = None
        for style in styles().values():
            if style.key == suggested:
                continue
            group = "added" if style.added else style.kind
            if group != kind:
                kind = group
                menu_separator()
                menu_note(tx("window.added") if style.added else heads.get(kind, kind.upper()))
            if style.supported:
                menu_item(style.name, lambda k=style.key: pick(k), checked=current == style.key)
            else:
                menu_item(style.name, soon=tx("window.not_yet"), checked=False)
        menu_separator()
        offline = bool(self.ai.connection and self.ai.connection.offline)
        menu_item(
            tx("window.more_styles"),
            lambda: more_styles_dialog(pick, failed=self._style_download_failed),
            soon=tx("window.needs_internet") if offline else None,
            checked=False,
        )

    def _style_download_failed(self) -> None:
        if self.ai.connection:
            self.ai.connection.check_now()  # perhaps offline: check now

    def _show_citation_style(self) -> None:
        """The template bar's dropdown: the paper's style, marked when it is not the
        one the template suggests."""
        current, suggested = self.docs.citation_style, self.docs.template_style
        own = current == suggested and self.docs.template.own_bst
        self.style_text.set_text(self._template_style_name() if own else style_name(current))
        changed = current != suggested
        self.style_button.classes(add="sc-changed" if changed else None)
        if not changed:
            self.style_button.classes(remove="sc-changed")
        tip = tx("window.template_suggests", suggested=style_name(suggested)) + (
            tx("window.changed") if changed else ""
        )
        if own:
            tip = tx("window.the_pdf_uses_bst_from", own=own, suggested=style_name(suggested))
        self.style_button.props(f'title="{q(tip)}"')
        self.style_menu.clear()
        with self.style_menu:
            self._style_items(self._pick_style)

    def _pick_style(self, key: str) -> None:
        """A style chosen for the paper (or the template's again): the chips and the
        References section redrawn in it at once, in both views."""
        self.style_menu.close()
        if not self.docs.set_citation_style(key):
            return
        self.files.changed()
        self._send_references()
        self._show_citation_style()
        self._preview(self.latex.value if self.view == "LaTeX" else "")
        self._show_template_bar()
        if self._style_row_redraw:
            self._style_row_redraw()

    _style_row_redraw = None  # the template dialog's citation style row, while open
    _name_row_redraw = None  # and its figure name row
    _pages_row_redraw = None  # and its page numbers row (step 7b)

    async def _pick_figure_name(self, name: str) -> None:
        """What the paper calls figures (PLAN.md §12 Phase 5 step 2b): captions and
        references written with the old name follow, in both views and the PDF."""
        if self.view == "LaTeX" and not await self._sync_latex():
            return
        if self.docs.set_figure_name(name) is None:
            return
        self.files.changed()
        # The Word view renames its own references (the same as set_figure_name did).
        await self.word.call("setFigureStyle", {"name": self.docs.figure_name})
        if self.view == "LaTeX":
            if self.docs.document.preamble is not None:
                ui.notify(
                    tx("window.the_preamble_was_edited_by"),
                    multi_line=True,
                )
            self._refresh_latex()
        else:
            self._preview_word()
        self._show_template_bar()
        if self._name_row_redraw:
            self._name_row_redraw()

    # ------------------------------------------------------------ the template dialog
    def _template_changed(self) -> bool:
        """Whether the paper changed anything its template sets (step 7a)."""
        doc, base = self.docs.document, self.docs.base_template
        pages = doc.pages
        return bool(
            doc.template_values
            or self.docs.citation_style != self.docs.template_style
            or self.docs.figure_name != base.figure_name
            or doc.abstract_words
            or doc.max_keywords
            or (pages.numbers is not None and pages.numbers != base.pages.numbers_on)
        )

    async def _template_dialog(self) -> None:
        """The template and every value it sets (PLAN.md §7.1, Phase 7 step 7a): the
        values most often changed first, the rest in groups under *More options*. A value
        the paper changed is highlighted, with ↺ to put the template's back."""
        opened: set[str] = set()  # the groups open, kept when the dialog is redrawn
        if self.view == "LaTeX":
            # What was changed there (a heading renamed, a role) shown in the dialog.
            await self._sync_latex()
        with (
            ui.dialog() as dialog,
            ui.card()
            .classes("p-6 gap-3 sc-template-dialog")
            .style("width:640px;max-width:92vw;max-height:88vh;overflow:auto"),
        ):
            body = ui.column().classes("w-full gap-3")

        def redraw() -> None:
            body.clear()
            with body:
                self._template_dialog_body(dialog, opened, redraw)

        self._style_row_redraw = redraw
        self._name_row_redraw = redraw
        self._pages_row_redraw = redraw
        self._template_redraw = redraw
        redraw()

        def closed() -> None:
            self._style_row_redraw = None
            self._name_row_redraw = None
            self._pages_row_redraw = None
            self._template_redraw = None
            dialog.delete()

        dialog.on("hide", closed)
        dialog.open()

    _template_redraw = None  # the template dialog, while open

    def _use_for_new_papers(self, on: bool) -> None:
        """The paper's template for new papers; unticked, the default again (General,
        Document, A4; the user, 2026-12-22)."""
        key = self.docs.document.template if on else DEFAULT_NEW_TEMPLATE
        self.settings.set("app", ("new_documents", "template"), key)

    def _template_menu(self, dialog) -> None:
        """*Change template*: the three categories, each with its templates; a General
        one in Letter or A4 (step 7b-2). Templates still to come are greyed."""
        current = self.docs.document.template
        soon = tx("window.coming_in_phase_7")

        def pick(key: str):
            return lambda: background_tasks.create(self._choose_template(key, dialog))

        def submenu(label: str, check: bool = True):
            """`check`: an empty check-mark column, so that the label lines up with the
            templates beside it (step 7d-1)."""
            item = ui.menu_item(auto_close=False)
            with item, ui.row().classes("w-full items-center no-wrap gap-6"):
                if check:
                    ui.html("", sanitize=False).classes("sc-menu-check")
                ui.label(label).classes("grow")
                ui.html(app_icon("chevron_right", 16), sanitize=False)
            with item:
                return ui.menu().props('anchor="top end" self="top start"').classes("sc-menu")

        saved = self.library.all()

        def yours(category: str) -> None:
            """The user's own templates in a category, after the built-ins."""
            mine = [d for d in saved if d.get("category") == category]
            if mine:
                menu_separator()
                for d in mine:
                    menu_item(
                        tx("window.yours", name=d["name"]),
                        pick(d["key"]),
                        checked=d["key"] == current,
                    )

        with ui.menu().classes("sc-menu"):
            with submenu(tx("window.general"), check=False):
                names: dict[str, list] = {}
                for t in GENERAL_TEMPLATES:
                    names.setdefault(t.name, []).append(t)
                for name, variants in names.items():
                    with submenu(name):
                        for t in variants:
                            menu_item(t.paper, pick(t.key), checked=t.key == current)
                yours("General")
            with submenu(tx("window.scientific"), check=False):
                families: dict[str, list] = {}
                for t in TEMPLATES.values():
                    if t.category == "Scientific":
                        families.setdefault(t.family or t.name, []).append(t)
                for family, variants in families.items():
                    if len(variants) == 1 and not variants[0].family:
                        t = variants[0]
                        menu_item(t.name, pick(t.key), checked=current == t.key)
                        continue
                    with submenu(family):
                        for t in variants:
                            menu_item(t.variant, pick(t.key), checked=current == t.key)
                for name in COMING_SCIENTIFIC:
                    menu_item(name, soon=soon, checked=False)
                yours("Scientific")
            with submenu(tx("window.magazine"), check=False):
                for t in TEMPLATES.values():
                    if t.category == "Magazine":  # step 7e, listed by name
                        menu_item(t.name, pick(t.key), checked=current == t.key)
                for name in COMING_MAGAZINE:
                    menu_item(name, soon=soon, checked=False)
                yours("Magazine")
            menu_separator()
            menu_item(
                tx("window.from_a_template"),
                lambda: background_tasks.create(self._from_file(paper=False)),
            )
            menu_item(
                tx("window.from_an_existing_paper"),
                lambda: background_tasks.create(self._from_file(paper=True)),
            )
            if saved:
                menu_separator()
                menu_item(
                    tx("window.your_templates"),
                    lambda: background_tasks.create(self._manage_templates()),
                )

    async def _from_file(self, *, paper: bool) -> None:
        """A template made from a file (PLAN.md §7.1, steps 7h–7l): a LaTeX, Word or PDF
        template, or a paper's (its template only). What the file gives exactly is read
        without AI; a LaTeX class is compiled to measure its layout; the AI reads the
        rules the text states (step 7i). Reviewed, then saved as the user's own and the
        paper switched to it."""
        title = tx("window.template_from_a_paper") if paper else tx("window.template_from_a_file")
        kinds = tx("window.a_paper_tex_zip_docx") if paper else tx("window.a_template_zip_cls_tex")
        with self._client:  # from the menu's background task
            path = await self.files.ask_file(title, (kinds,))
        if path is None:
            return
        with self._client:
            busy = ui.notification(tx("window.reading", name=path.name), spinner=True, timeout=None)
        try:
            found = await asyncio.to_thread(extract_template, path, paper=paper)
        except FileProblem as exc:
            busy.dismiss()
            with self._client:
                ui.notify(
                    tx("window.can_t_be_used", name=path.name, exc=exc),
                    type="warning",
                    multi_line=True,
                )
            return
        problem = ""
        if found.latex:
            busy.message = tx("window.compiling_the_template_to_measure")
            tectonic = self.settings.get("export").tectonic or ""
            layout, compiler, result = await measure_template(
                found.latex, class_preamble(found.latex), tectonic
            )
            apply_measured(found, layout, compiler)
            if layout is None:
                first = (
                    result.errors[0].message if result.errors else tx("window.it_didn_t_compile")
                )
                problem = tx("window.the_template_didn_t_compile", first=first)
                if not latexmk_path():
                    problem += tx("window.latexmk_for_classes_tectonic_can")
            else:
                if compiler == "latexmk":
                    found.notes.append(tx("window.tectonic_couldn_t_compile_it"))
                problem = await self._try_template(found, tectonic, busy)
        busy.dismiss()
        filled = await self._read_template_with_ai(found, paper=paper)
        await self._review_from_file(found, filled, problem, paper=paper)

    async def _try_template(self, found, tectonic: str, busy) -> str:
        """A sample paper compiled with the template, in the usual form or the first
        simpler one that works (PLAN.md §12.1.171): kept with it. The problem, if none
        compiles."""
        busy.message = tx("window.trying_the_template_with_a")
        data = template_data(found, "Sample", "Scientific") | {"key": "user-trial"}
        data["latex"] = dict(found.latex)
        form, error = await try_template(data, tectonic)
        if form is None:
            problem = tx("window.a_sample_paper_didn_t", rstrip=error.rstrip("."))
            # Sciribe's own template of the same publisher, if there is one (MDPI-style).
            name = f"{found.latex.get('class', '')} {found.source}".lower()
            own = next(
                (
                    t
                    for t in TEMPLATES.values()
                    if t.family and t.family.lower() in name and not t.custom
                ),
                None,
            )
            if own is not None:
                problem += tx("window.sciribe_s_own_may_suit", name=own.name)
            return problem
        if form:
            found.latex["form"] = form
            found.notes.append(tx("window.written_with_as_the_class", form=form_text(form)))
        return ""

    async def _read_template_with_ai(self, found, paper: bool = False) -> list[str]:
        """The AI reads the file's text (step 7i), if the user wants: every upload of a
        template or a paper asks (*highly recommended*) until the user says Yes, which is
        remembered; Settings ▸ AI turns it off, and then nothing is asked (the user,
        2026-12-22). Without a model set up, the AI setup opens and the next upload asks
        again. What it filled in, for the review."""
        app = self.settings.get("app").templates
        if not app.ai_read or not found.text.strip():
            return []
        if not app.ai_agreed:
            yes = await self._confirm(
                tx("window.use_ai_to_read_the", template="paper" if paper else "template"),
                tx("window.highly_recommended_the_ai_reads", model=self.ai.model)
                + (
                    tx("window.on_this_computer_2")
                    if self.ai.provider.local
                    else tx("window.in_the_cloud_2")
                )
                + tx("window.yes_is_remembered_settings_ai"),
                tx("common.yes"),
            )
            if not yes:
                # Asked once more, right after No (the user, 2026-12-22).
                yes = await self._confirm(
                    tx("window.read_it_without_ai"),
                    tx("window.without_ai_only_what_the"),
                    tx("window.use_ai"),
                    no=tx("window.without_ai"),
                )
            if not yes:
                return []  # asked again at the next upload
            if not await self._ai_ready():
                return []  # the setup opened; the next upload asks again
            self.settings.set("app", ("templates", "ai_agreed"), True)
        elif not await self._ai_ready():
            return []
        names = {k: st.name for k, st in styles().items() if st.supported}
        try:
            system = self.ai.system_prompt("read_template")
        except PromptError as exc:
            with self._client:
                ui.notify(str(exc), type="negative", multi_line=True)
            return []
        with self._client:
            busy = ui.notification(
                tx("window.is_reading_the_template", model=self.ai.model),
                spinner=True,
                timeout=None,
            )
        try:
            answer = await self.ai.ask("read_template", system, read_request(found, names))
        except (ProviderError, PromptError) as exc:
            with self._client:
                ui.notify(
                    tx("window.the_ai_couldn_t_read", exc=exc), type="warning", multi_line=True
                )
            return []
        finally:
            busy.dismiss()
        return apply_answer(found, parse_answer(answer), names)

    async def _review_from_file(
        self, found, filled: list[str], problem: str, *, paper: bool
    ) -> None:
        """What the file gave, before it is saved: the name (the naming chain), the
        category, the closest built-in, the values (✦ guessed), and the class."""
        name = template_name(found)
        if self.library.by_name(name) or builtin_name(name):
            name = f"{name} ({found.source})"[:80]
        base = found.base_template
        with (
            self._client,
            ui.dialog() as ask,
            ui.card().classes("p-6 gap-3 sc-from-file").style("width:560px;max-width:92vw"),
        ):
            Text("h2", tx("window.a_template_from") + found.source).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            if problem:
                Text("div", problem).classes("sc-fact-warn")
            box = (
                ui.input(tx("window.name"), value=name)
                .props("dense outlined autofocus")
                .classes("w-full")
            )
            category = (
                ui.select(
                    _categories(),
                    value="Scientific"
                    if base.category == "General" and found.venue
                    else base.category,
                )
                .props("dense outlined label=Category")
                .classes("w-full")
            )
            facts: list[tuple[str, str]] = []
            if found.latex:
                facts.append(
                    (
                        tx("window.class"),
                        found.latex["class"]
                        + (tx("window.its_files_kept") if found.latex.get("files") else ""),
                    )
                )
                m = found.latex.get("measured") or {}
                if m:
                    facts.append(
                        (
                            tx("window.measured"),
                            tx(
                                "window.measured_layout",
                                paper=m.get("paper") or tx("window.paper_mm", mm=m.get("paper_mm")),
                                n=m.get("columns"),
                                size_pt=m.get("size_pt"),
                                font=m.get("font") or tx("window.the_class_font"),
                            ),
                        )
                    )
                if found.latex.get("bst"):
                    facts.append(
                        (
                            tx("window.citation_style"),
                            tx("window.from_the_template", bst=found.latex["bst"]),
                        )
                    )
            facts.append((tx("window.made_from"), base.choice_name + tx("window.its_other_values")))
            if found.venue:
                facts.append((tx("window.journal_or_conference"), found.venue))
            for key, value in sorted(found.values.items()):
                shown = tx("window.on_a_line_of_its") if value == "\n" else str(value)
                if key.startswith("margin_") or key == "column_gap":
                    shown = f"{value:g} mm"
                elif key == "size_pt":
                    shown = f"{value} pt"
                mark = " ✦" if key in found.guessed else ""
                facts.append(
                    (VALUE_NAMES.get(key, key.replace("_", " ")).capitalize() + mark, shown)
                )
            with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
                for label, value in facts:
                    Text("dt", label)
                    Text("dd", value)
            if found.guessed:
                Text(
                    "div",
                    tx("window.guessed")
                    + (
                        tx("window.by_the_ai")
                        if filled and found.kind != "pdf"
                        else tx("window.from_the_file")
                    )
                    + tx("window.confirm_or_change_them_in"),
                ).classes("sc-fact-note")
            for note in found.notes:
                Text("div", note).classes("sc-fact-note")
            why = Text("div", "").classes("sc-fact-warn")

            def save() -> None:
                trouble = name_problem(self.library, box.value or "")
                if trouble:
                    why.set_text(trouble)
                    return
                ask.submit((" ".join(box.value.split()), category.value))

            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: ask.submit(None), classes="btn")
                HtmlButton(tx("window.save_and_switch"), save, classes="pri")
        ask.on("hide", ask.delete)
        answer = await ask
        if not answer:
            return
        chosen_name, chosen_category = answer
        data = template_data(found, chosen_name, chosen_category)
        saved = self.library.save(
            data["name"], data["category"], data["base"], data["values"], extras=data
        )
        with self._client:
            ui.notify(
                tx(
                    "window.saved_as_under",
                    name=saved["name"],
                    category=_category(saved["category"]),
                )
            )
        await self._choose_template(saved["key"], None)

    def _confirm_guessed(self, keys: list[str] | None = None) -> None:
        """Values marked ✦ confirmed (step 7i): `keys`, or all; in the paper's copy of
        its template and in the user's library."""
        doc = self.docs.document
        data = doc.template_custom
        if not data or not data.get("guessed"):
            return
        left = [k for k in data["guessed"] if keys is not None and k not in keys]
        doc.template_custom = {**data, "guessed": left}
        mine = self.library.get(data["key"])
        if mine is not None:
            self.library.save(
                mine["name"],
                mine["category"],
                mine["base"],
                mine.get("values") or {},
                mine["key"],
                {**mine, "guessed": left},
            )
        self.files.changed()
        if self._template_redraw:
            self._template_redraw()

    async def _manage_templates(self) -> None:
        """The user's own templates renamed, moved to another category or deleted (step
        7g). Each change is saved at once; papers on a template keep their copy, the open
        paper's copy following a rename or a move."""
        with (
            self._client,
            ui.dialog() as dialog,
            ui.card().classes("p-6 gap-3 sc-your-templates").style("width:600px;max-width:92vw"),
        ):
            body = ui.column().classes("w-full gap-2")

        def follow(data: dict | None, key: str) -> None:
            """The open paper's copy of a renamed or moved template."""
            doc = self.docs.document
            if data and doc.template == key and doc.template_custom:
                doc.template_custom = {
                    **doc.template_custom,
                    **{k: data[k] for k in ("name", "category")},
                }
                self.files.changed()
                self._show_template_bar()
                if self._template_redraw:
                    self._template_redraw()

        def draw() -> None:
            body.clear()
            with body:
                Text("h2", tx("window.your_templates")).style(
                    "margin:0;font-size:18px;font-weight:600"
                )
                saved = self.library.all()
                if not saved:
                    Text("div", tx("window.you_have_no_templates_of")).classes("sc-fact-note")
                Text(
                    "div",
                    tx("window.renamed_moved_or_deleted_here"),
                ).classes("sc-fact-note")
                for data in saved:
                    key = data["key"]
                    with ui.row().classes("w-full items-start no-wrap gap-2 sc-your-template"):
                        box = (
                            ui.input(tx("window.name"), value=data["name"])
                            .props("dense outlined")
                            .classes("grow")
                        )
                        place = (
                            ui.select(_categories(), value=data["category"])
                            .props("dense outlined label=Category")
                            .style("width:150px")
                        )
                        problem = Text("div", "").classes("sc-fact-warn sc-your-problem")

                        def rename(_=None, key=key, box=box, problem=problem) -> None:
                            current = self.library.get(key)
                            typed = " ".join((box.value or "").split())
                            if not current or typed == current["name"]:
                                problem.set_text("")
                                return
                            why = name_problem(self.library, typed, key)
                            problem.set_text(why)
                            if not why:
                                follow(self.library.update(key, name=typed), key)
                                ui.notify(tx("window.renamed", typed=typed))

                        def move(e, key=key) -> None:
                            follow(self.library.update(key, category=e.value), key)
                            ui.notify(tx("window.moved_to", value=e.value))

                        async def delete(key=key) -> None:
                            current = self.library.get(key)
                            if not current or not await self._confirm(
                                tx("window.delete", name=current["name"]),
                                tx("window.it_goes_from_the_template"),
                                tx("common.delete"),
                            ):
                                return
                            self.library.delete(key)
                            draw()

                        box.on("blur", rename)
                        box.on("keydown.enter", rename)
                        place.on_value_change(move)
                        HtmlButton(
                            tx("common.delete"),
                            lambda delete=delete: background_tasks.create(delete()),
                            classes="btn",
                        )
                    problem.move(body)  # under its row
                with ui.row().classes("w-full justify-end"):
                    HtmlButton(tx("common.done"), dialog.close, classes="pri")

        draw()
        dialog.on("hide", dialog.delete)
        dialog.open()

    async def _save_template_dialog(self, *, switching: bool) -> bool:
        """*Save your changes as a template?* (step 7b-2b, as the user designed it): a
        name and *Overwrite*. A built-in can't be overwritten: a new name is needed. A
        template of the user's own is overwritten when ticked (the default); unticked,
        a name already taken asks *Replace?*, No coming back here. False: cancelled."""
        doc, current = self.docs.document, self.docs.base_template
        mine = current.custom
        name = current.name if mine else ""
        overwrite = mine
        while True:
            with (
                self._client,
                ui.dialog() as ask,
                ui.card().classes("p-6 gap-3").style("width:480px;max-width:92vw"),
            ):
                Text("h2", tx("window.save_your_changes_as_a")).style(
                    "margin:0;font-size:18px;font-weight:600"
                )
                what = tx("window.with_this_paper_s_changes", name=current.name)
                Text(
                    "div",
                    tx(
                        "window.under_for_other_papers",
                        what=what,
                        category=_category(current.category),
                    )
                    + (tx("window.the_paper_then_switches") if switching else ""),
                ).classes("sc-fact-note")
                box = (
                    ui.input(tx("window.name"), value=name)
                    .props("dense outlined autofocus")
                    .classes("w-full")
                )
                tick = ui.checkbox(
                    tx("window.overwrite", name=current.name), value=overwrite
                ).props("dense")
                if not mine:
                    tick.disable()
                    Text("div", tx("window.is_built_in_save_under", name=current.name)).classes(
                        "sc-fact-note"
                    )
                problem = Text("div", "").classes("sc-fact-warn")

                def save(box=box, problem=problem, tick=tick, ask=ask) -> None:
                    typed = " ".join((box.value or "").split())
                    taken = builtin_name(typed)
                    if not typed:
                        problem.set_text(tx("window.type_a_name"))
                    elif taken:
                        problem.set_text(tx("window.is_a_built_in_template", taken=taken))
                    else:
                        ask.submit(("save", typed, bool(tick.value)))

                box.on("keydown.enter", lambda save=save: save())
                with ui.row().classes("w-full justify-end gap-2"):
                    HtmlButton(tx("common.cancel"), lambda: ask.submit(("cancel",)), classes="btn")
                    if switching:
                        HtmlButton(
                            tx("window.don_t_save"), lambda: ask.submit(("skip",)), classes="btn"
                        )
                    HtmlButton(tx("common.save"), save, classes="pri")
            ask.on("hide", ask.delete)
            answer = await ask
            if not answer or answer[0] == "cancel":
                return False
            if answer[0] == "skip":
                return True
            _, name, overwrite = answer
            key = current.key if overwrite and mine else None
            other = self.library.by_name(name)
            if other and other["key"] != key:
                if not await self._confirm(
                    tx("window.replace", name=other["name"]),
                    tx("window.a_template_of_yours_has"),
                    tx("common.replace"),
                ):
                    continue  # back to the save dialog
                key = other["key"]
            # The template's own values (a saved one's) with the paper's on top, as
            # they differ from the built-in it is made from.
            own = (doc.template_custom or {}).get("values", {}) if mine else {}
            values = clean_values(class_template(doc), {**own, **doc.template_values})
            base = current.class_key or current.key
            # A template made from a file keeps what it brought (its class, step 7h).
            extras = custom_extras(doc.template_custom) if mine and doc.template_custom else None
            saved = self.library.save(name, current.category, base, values, key, extras)
            if not switching:
                # Saving alone: the paper is now on the saved template, unchanged.
                doc.template, doc.template_custom, doc.template_values = saved["key"], saved, {}
                self.files.changed()
            elif doc.template_custom and doc.template_custom.get("key") == saved["key"]:
                # Saved over the paper's own template: its changes are the template's now.
                doc.template_custom, doc.template_values = saved, {}
                self.files.changed()
            with self._client:
                ui.notify(
                    tx(
                        "window.saved_as_under",
                        name=saved["name"],
                        category=_category(saved["category"]),
                    )
                )
            return True

    async def _save_as_template(self) -> None:
        """The dialog's *Save as template*: the paper's changes saved, the paper on it."""
        if not await self._sync_editors() or not await self._save_template_dialog(switching=False):
            return
        await self._template_reloaded()
        if self._template_redraw:
            self._template_redraw()

    async def _confirm(self, title: str, text: str, yes: str, no: str = "No") -> bool:
        """Yes or No, in a small dialog."""
        with (
            self._client,
            ui.dialog() as ask,
            ui.card().classes("p-6 gap-3").style("width:440px;max-width:92vw"),
        ):
            Text("h2", title).style("margin:0;font-size:18px;font-weight:600")
            Text("div", text).classes("sc-fact-note")
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(no, lambda: ask.submit(False), classes="btn")
                HtmlButton(yes, lambda: ask.submit(True), classes="pri")
        ask.on("hide", ask.delete)
        return bool(await ask)

    async def _choose_template(self, key: str, dialog) -> None:
        """A template chosen in the menu: what will change shown first; *Switch* applies
        it in one step, with Undo (step 7b-2)."""
        doc = self.docs.document
        if key == doc.template:
            return
        if not await self._sync_editors():
            return
        # The paper's changes saved as a template first, if the user wants (7b-2b).
        if doc.template_values and not await self._save_template_dialog(switching=True):
            return
        if self._template_redraw:
            self._template_redraw()  # a template saved over: the dialog's name follows
        custom = self.library.get(key)
        old = self.docs.template
        new = custom_template(custom) if custom else get_template(key)
        names = (style_name(self.docs.citation_style), style_name(new.csl_style))
        changes = switch_changes(old, new, doc, names)
        with (
            self._client,
            ui.dialog() as ask,
            ui.card().classes("p-6 gap-3").style("width:520px;max-width:92vw"),
        ):
            Text("h2", tx("window.switch_to", choice_name=new.choice_name)).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            Text(
                "div",
                tx("window.what_will_change") if changes else tx("window.nothing_else_changes"),
            ).classes("sc-fact-note")
            for change in changes:
                Text("div", "• " + change.text).classes(
                    "sc-fact-warn" if change.warn else "sc-fact-note"
                )
            keep = None
            if doc.preamble is not None:
                keep = ui.checkbox(
                    tx("window.keep_my_preamble_edited_by"),
                    value=False,
                ).props("dense")
            with ui.row().classes("w-full justify-end gap-2"):
                HtmlButton(tx("common.cancel"), lambda: ask.submit(False), classes="btn")
                HtmlButton(tx("window.switch"), lambda: ask.submit(True), classes="pri")
        ask.on("hide", ask.delete)
        if not await ask:
            return
        before = {k: copy.deepcopy(getattr(doc, k)) for k in SWITCHED}
        self._switch_template(old, new, keep_preamble=bool(keep and keep.value))
        await self._template_reloaded()
        if self._template_redraw:
            self._template_redraw()
        after = copy.deepcopy(doc.blocks)

        async def undo() -> None:
            if not await self._sync_editors():
                return
            if doc.blocks != after:
                with self._client:
                    ui.notify(tx("window.the_paper_changed_since_so"))
                return
            for k, value in before.items():
                setattr(doc, k, value)
            self.files.changed()
            await self._template_reloaded()
            if self._template_redraw:
                self._template_redraw()

        self._undo_bar(tx("window.switched_to", choice_name=new.choice_name), undo)

    def _switch_template(self, old: Template, new: Template, *, keep_preamble: bool) -> None:
        """The paper on another template: its own values dropped, names, labels, fields
        and cross-references following the new one (as *Reset all* does)."""
        doc = self.docs.document
        old_figure = self.docs.figure_name
        for key, command in REF_NAMES.items():
            rename_references(doc, name_rewrite(getattr(old, key), getattr(new, key), command))
        # A field with text stays on though the new template has it off.
        kept = {f"field_{k}": True for k in kept_fields(old, new, doc)}
        doc.template, doc.template_values = new.key, kept
        doc.template_custom = self.library.get(new.key) if new.custom else None
        self._set_table_lines(new.table_lines)
        fields_follow(doc, old, self.docs.template)
        doc.figure_name = ""
        rename_references(doc, figure_name_rewrite(old_figure, new.figure_name))
        doc.citation_style = doc.citation_style_csl = ""
        doc.abstract_words = doc.max_keywords = None
        heading = doc.references_heading or old.references_heading
        doc.references_heading = ""
        if heading != new.references_heading:
            for block in doc.blocks:
                if block.type == "references":
                    block.spans = [Span(new.references_heading)]
        doc.pages = dataclasses.replace(doc.pages, numbers=None, position="")
        if not keep_preamble:
            doc.preamble = None
        self.files.changed()

    async def _template_reloaded(self) -> None:
        """Both views, the template bar and the PDF after the paper's template changed."""
        # The LaTeX view's own text for blocks the template writes (the opening's fields,
        # headings, References) is written afresh in the new template's commands.
        written = {"title", "authors", "abstract", "keywords", "heading", "references"}
        types = {b.id: b.type for b in self.docs.document.blocks}
        self.docs.latex.sources = {
            i: kept for i, kept in self.docs.latex.sources.items() if types.get(i) not in written
        }
        await self.word.call("setFields", field_props(self.docs.template, self.docs))
        await self._send_limits()
        await self.word.call("setContent", self.docs.word_json())
        await self.word.call("setFigureStyle", {"name": self.docs.figure_name})
        self._send_references()
        self._show_citation_style()
        self._show_template_bar()
        await self._template_applied()
        # The layout note names the template the paper has now.
        self.panel.hide_note()
        self._explain_template()
        if self.view == "LaTeX":
            self._refresh_latex()

    def _undo_bar(self, text: str, undo) -> None:
        """A notice with Undo at the foot of the window, gone after 10 seconds."""
        with self._client, ui.element("div").classes("sc-toast") as bar:
            Text("span", text)

            def clicked() -> None:
                bar.delete()
                background_tasks.create(undo())

            HtmlButton(tx("window.undo"), clicked, classes="")
        with self._client:
            ui.timer(10, lambda: bar.is_deleted or bar.delete(), once=True)

    def _template_dialog_body(self, dialog, opened: set[str], redraw) -> None:
        t, base, doc = self.docs.template, self.docs.base_template, self.docs.document
        edited = self._template_changed()
        # The template: its name, category and where it comes from.
        with ui.row().classes("w-full items-baseline justify-between no-wrap"):
            Text("h2", t.name + (" (edited)" if edited else "")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
            Text(
                "span",
                _category(t.category)
                + " · "
                + (tx("window.yours_2") if t.custom else tx("window.built_in")),
            ).classes("sc-fact-note")
        if base.note:
            # What the template is, from its definition (step 7d-2).
            Text("div", base.note).classes("sc-fact-note")
        if base.guessed:
            # Values guessed from the file (step 7i): marked ✦ until confirmed or changed.
            with ui.row().classes("w-full items-center no-wrap gap-2 sc-guessed-note"):
                names = [VALUE_NAMES.get(k, k.replace("_", " ")) for k in base.guessed]
                Text(
                    "div",
                    tx(
                        "window.guessed_from_check_them_changing",
                        file=base.source_file or "the file",
                        names=", ".join(names),
                    ),
                ).classes("sc-fact-note grow")
                HtmlButton(
                    tx("window.confirm_all"), lambda: self._confirm_guessed(None), classes="btn"
                )
        with ui.row().classes("w-full gap-2 items-center"):
            with HtmlButton(tx("window.change_template"), classes="btn").props(
                'aria-haspopup="menu"'
            ):
                self._template_menu(dialog)
            # Only with changes to save (step 7b-2b): the paper is then on the saved one.
            HtmlButton(
                tx("window.save_as_template"),
                lambda: background_tasks.create(self._save_as_template()),
                classes="btn",
                soon=None if doc.template_values else tx("window.no_changes_to_save"),
            )
            # The template new papers start with (was in Settings; the user, 2026-12-22).
            ui.checkbox(
                tx("window.use_for_new_papers"),
                value=self.settings.new_document_template() == doc.template,
                on_change=lambda e: self._use_for_new_papers(e.value),
            ).props("dense").classes("sc-fact-note")
        if base.required_by and base.required:
            # One note for every value the journal requires (the user, 2026-12-22), amber
            # once one is changed; the changed rows are highlighted below. Which values,
            # and whose, come from the template definition.
            changed = [k for k in base.required if self._value_changed(k)]
            if changed:
                Text(
                    "div",
                    tx("window.highlighted_values_differ_from_what", required_by=base.required_by),
                ).classes("sc-fact-note sc-fact-warn")
            else:
                names = [VALUE_NAMES.get(k, k) for k in base.required]
                listed = (
                    ", ".join(names[:-1]) + tx("window.and", names=names[-1])
                    if len(names) > 1
                    else names[0]
                )
                verb = "are" if len(names) > 1 else "is"
                Text(
                    "div",
                    tx(
                        "window.required_by",
                        upper=listed[:1].upper(),
                        listed=listed[1:],
                        verb=verb,
                        required_by=base.required_by,
                    ),
                ).classes("sc-fact-note")

        def section(title: str) -> None:
            Text("h3", title).classes("sc-template-section")

        def row(label: str, key: str, shown: str, items: list[tuple[str, Any]], value: Any) -> None:
            """A value chosen from a list; the template's marked, a change highlighted."""
            suggested = template_value(base, key)
            changed = value != suggested
            dt = Text("dt", label)
            if key in base.guessed:
                with dt:
                    Text("span", " ✦").classes("sc-guessed").props(
                        f'title="{q(tx("window.guessed_from_the_file_confirm"))}"'
                    )
            with ui.element("dd") as dd, ui.row().classes("items-center no-wrap gap-2"):
                with HtmlButton("", classes="sc-dropdown").props(
                    f'aria-label="{q(label)}" aria-haspopup="menu"'
                ):
                    Text("span", shown).classes("sc-dropdown-text")
                    ui.html(app_icon("chevron_down", 16), sanitize=False).classes(
                        "sc-dropdown-chevron"
                    )
                    with ui.menu().classes("sc-menu") as menu:
                        for text, v in items:
                            menu_item(
                                text + (" (template)" if v == suggested else ""),
                                lambda v=v: (
                                    menu.close(),
                                    background_tasks.create(self._set_template_value(key, v)),
                                ),
                                checked=v == value,
                            )
                if changed:
                    self._reset_button(
                        lambda: background_tasks.create(self._set_template_value(key, suggested))
                    )
            if changed:
                dt.classes("sc-fact-changed")
                dd.classes("sc-fact-changed")

        def number_row(label: str, own: int | None, suggested: int | None, unit: str, save) -> None:
            """A limit: empty uses the template's, shown greyed in the box."""
            changed = own is not None and own != suggested
            dt = Text("dt", label)
            with ui.element("dd") as dd, ui.row().classes("items-center no-wrap gap-2"):
                box = (
                    ui.number(value=own, min=1, max=5000, format="%d")
                    .props(f'dense outlined placeholder="{q(suggested or "None")}"')
                    .props(f'aria-label="{q(label)}"')
                    .style("width:84px")
                )
                ui.label(unit).classes("sc-fact-note")

                def changed_box() -> None:
                    most = int(box.value) if box.value and box.value > 0 else None
                    background_tasks.create(save(most))

                box.on("blur", changed_box)
                box.on("keydown.enter", changed_box)
                if changed:
                    self._reset_button(lambda: background_tasks.create(save(None)))
            if changed:
                dt.classes("sc-fact-changed")
                dd.classes("sc-fact-changed")

        def text_row(label: str, own: str, suggested: str, save, empty: str = "") -> None:
            """A name the template gives (a heading): empty or the template's again resets;
            with `empty` (what no name means), an empty box is kept empty."""
            changed = own != suggested
            dt = Text("dt", label)
            with ui.element("dd") as dd, ui.row().classes("items-center no-wrap gap-2"):
                box = (
                    ui.input(value=own)
                    .props(f'dense outlined placeholder="{q(suggested or empty)}"')
                    .props(f'aria-label="{q(label)}"')
                    .style("width:220px")
                )

                def changed_box() -> None:
                    text = (box.value or "").strip()
                    background_tasks.create(save(text if text or empty else suggested))

                box.on("blur", changed_box)
                box.on("keydown.enter", lambda: box.run_method("blur"))  # saved once
                if changed:
                    self._reset_button(lambda: background_tasks.create(save(suggested)))
            if changed:
                dt.classes("sc-fact-changed")
                dd.classes("sc-fact-changed")

        # The template's own paper and font are among the choices (acmart's page, its
        # Libertine), as well as Sciribe's.
        papers = list(dict.fromkeys((*PAPERS, base.paper)))
        fonts = list(dict.fromkeys((*FONTS, base.font)))
        section(tx("window.page"))
        with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
            row(tx("window.paper_size"), "paper", t.paper, [(p, p) for p in papers], t.paper)
            row(
                tx("window.columns"),
                "columns",
                t.columns_text,
                [(tx("window.t_1_column"), 1), (tx("window.t_2_columns"), 2)],
                t.columns,
            )
        section(tx("window.text"))
        with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
            row(tx("window.font"), "font", t.font, [(f, f) for f in fonts], t.font)
            row(
                tx("window.size"),
                "size_pt",
                f"{t.size_pt} pt",
                [(f"{s} pt", s) for s in t.sizes],
                t.size_pt,
            )
            row(
                tx("window.body_alignment"),
                "body_align",
                ALIGN_NAMES[t.body_align],
                [(ALIGN_NAMES[a], a) for a in BODY_ALIGNS],
                t.body_align,
            )
        section(tx("window.citations"))
        with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
            current, suggested = self.docs.citation_style, self.docs.template_style
            changed = current != suggested
            dt = Text("dt", tx("window.citation_style"))
            with ui.element("dd") as dd, ui.row().classes("items-center no-wrap gap-2"):
                with HtmlButton("", classes="sc-dropdown").props(
                    f'title="{q(tx("window.citation_style"))}" aria-haspopup="menu"'
                ):
                    own = current == suggested and self.docs.template.own_bst
                    Text(
                        "span", self._template_style_name() if own else style_name(current)
                    ).classes("sc-dropdown-text")
                    ui.html(app_icon("chevron_down", 16), sanitize=False).classes(
                        "sc-dropdown-chevron"
                    )
                    with ui.menu().classes("sc-menu") as menu:
                        self._style_items(lambda k: (menu.close(), self._pick_style(k)))
                if changed:
                    self._reset_button(lambda: self._pick_style(suggested))
            if changed:
                dt.classes("sc-fact-changed")
                dd.classes("sc-fact-changed")
            note = tx("window.the_same_as_in_the")
            Text("dd", note).classes("sc-fact-note").style("grid-column:2;margin-top:-4px")
        section(tx("window.limits"))
        keys = {f.key: f for f in base.opening_fields}
        with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
            number_row(
                tx("window.pages"),
                doc.template_values.get("page_limit"),
                base.page_limit,
                "pages",
                lambda v: self._set_template_value("page_limit", v),
            )
            if "abstract" in keys:
                number_row(
                    tx("window.abstract"),
                    doc.abstract_words,
                    keys["abstract"].max_words or DEFAULT_ABSTRACT_WORDS,
                    "words",
                    lambda v: self._set_limit("abstract_words", v),
                )
            if "keywords" in keys:
                number_row(
                    keys["keywords"].name,
                    doc.max_keywords,
                    keys["keywords"].max_items or DEFAULT_KEYWORDS,
                    "terms",
                    lambda v: self._set_limit("max_keywords", v),
                )
            if "authors" in keys:
                number_row(
                    tx("window.authors"),
                    doc.template_values.get("max_authors"),
                    base.max_authors,
                    "authors",
                    lambda v: self._set_template_value("max_authors", v),
                )
        Text("div", tx("window.from_the_call_for_papers")).classes("sc-fact-note")

        section(tx("window.more_options"))
        rows = {"choice": row, "number": number_row, "text": text_row, "dialog": dialog}
        for title, draw_group in self._template_groups(t, rows):
            with ui.expansion(title, value=title in opened).classes(
                "w-full sc-template-group"
            ) as group:
                group.on_value_change(
                    lambda e, title=title: opened.add(title) if e.value else opened.discard(title)
                )
                draw_group()

        Text(
            "div",
            tx("window.in_the_word_view_you", font=t.font, size_pt=t.size_pt),
        ).classes("sc-fact-note")
        with ui.row().classes("w-full justify-between items-center"):
            reset = HtmlButton(tx("window.reset_all"), self._reset_template, classes="btn").props(
                f'title="{q(tx("window.back_to_everything_the_template"))}"'
            )
            reset.set_visibility(edited)
            ui.element("span")
            HtmlButton(tx("common.close"), dialog.close, classes="pri")

    def _value_changed(self, key: str) -> bool:
        """Whether the paper changed one of its template's values."""
        if key == "citation_style":
            return self.docs.citation_style != self.docs.template_style
        return key in self.docs.document.template_values

    def _reset_button(self, on_click) -> None:
        tip = q(tx("window.back_to_the_template_s"))
        HtmlButton("↺", on_click, classes="tb sc-reset").props(f'aria-label="{tip}" title="{tip}"')

    def _template_groups(self, t: Template, rows: dict[str, Any]) -> list[tuple[str, Any]]:
        """*More options* (PLAN.md §7.1): each group and what draws it; the groups not
        made editable yet show their facts (step 7a-2, in parts)."""
        base = self.docs.base_template
        values = self.docs.document.template_values
        row, number_row, text_row = rows["choice"], rows["number"], rows["text"]

        def facts_list(rows: list[tuple[str, str]]) -> None:
            with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
                for label, value in rows:
                    Text("dt", label)
                    Text("dd", value)

        def dropdown(label: str, shown: str, items, value, suggested, pick) -> None:
            """One choice in a row of several (the opening fields)."""
            with HtmlButton("", classes="sc-dropdown").props(
                f'aria-label="{q(label)}" aria-haspopup="menu"'
            ):
                Text("span", shown).classes("sc-dropdown-text")
                ui.html(app_icon("chevron_down", 16), sanitize=False).classes("sc-dropdown-chevron")
                with ui.menu().classes("sc-menu") as menu:
                    for text, v in items:
                        menu_item(
                            text + (" (template)" if v == suggested else ""),
                            lambda v=v: (menu.close(), background_tasks.create(pick(v))),
                            checked=v == value,
                        )

        def fields() -> None:
            """Each field on or off, required or optional, its label's style (7a-2d)."""
            with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
                for f in base.all_fields:
                    key = f.key
                    keys = [f"field_{key}", f"required_{key}"]
                    if key in LABELLED_FIELDS:
                        keys.append(f"label_{key}")
                    on = template_value(t, f"field_{key}")
                    changed = any(k in values for k in keys)
                    dt = Text("dt", template_value(t, "keywords_name") or f.name)
                    if key != "keywords":
                        dt.set_text(f.name)
                    with ui.element("dd") as dd, ui.row().classes("items-center no-wrap gap-2"):
                        dropdown(
                            tx("window.shown", name=f.name),
                            tx("window.on") if on else tx("window.off"),
                            [(tx("window.on"), True), (tx("window.off"), False)],
                            on,
                            template_value(base, f"field_{key}"),
                            lambda v, k=key: self._set_values({f"field_{k}": v}),
                        )
                        if on:
                            required = template_value(t, f"required_{key}")
                            dropdown(
                                tx("window.required_2", name=f.name),
                                tx("window.required") if required else tx("window.optional"),
                                [(tx("window.required"), True), (tx("window.optional"), False)],
                                required,
                                f.required,
                                lambda v, k=key: self._set_values({f"required_{k}": v}),
                            )
                        if on and key in LABELLED_FIELDS:
                            style = template_value(t, f"label_{key}")
                            dropdown(
                                tx("window.label_3", name=f.name),
                                tx("window.label", style=FIELD_LABELS[style]),
                                [
                                    (tx("window.label_2", text=text), v)
                                    for v, text in FIELD_LABELS.items()
                                ],
                                style,
                                f.label,
                                lambda v, k=key: self._set_values({f"label_{k}": v}),
                            )
                        if changed:
                            self._reset_button(
                                lambda keys=keys: background_tasks.create(
                                    self._set_values({k: template_value(base, k) for k in keys})
                                )
                            )
                    if changed:
                        dt.classes("sc-fact-changed")
                        dd.classes("sc-fact-changed")
                if template_value(t, "field_keywords"):
                    text_row(
                        tx("window.keywords_name"),
                        template_value(t, "keywords_name"),
                        template_value(base, "keywords_name"),
                        lambda v: self._set_values({"keywords_name": v}),
                    )
                Text("dt", tx("window.order"))
                Text("dd", tx("window.title_authors_abstract_keywords_as"))
            Text(
                "div",
                tx("window.off_removes_the_field_from"),
            ).classes("sc-fact-note")

        def authors() -> None:
            """The details printed, and those a new author's form starts with (7a-2d-2):
            only those the class can print are offered."""
            can = base.author_details

            def boxes(label: str, key: str, offered: tuple[str, ...]) -> None:
                chosen = tuple(template_value(t, key))
                changed = key in values
                dt = Text("dt", label)
                with ui.element("dd") as dd, ui.row().classes("items-center gap-3"):
                    for detail in offered:

                        def toggle(e, detail=detail) -> None:
                            now = set(chosen) | {detail} if e.value else set(chosen) - {detail}
                            picked = tuple(k for k in can if k in now)
                            background_tasks.create(self._set_values({key: picked}))

                        ui.checkbox(DETAIL_LABELS[detail], value=detail in chosen).props(
                            "dense"
                        ).on_value_change(toggle)
                    if changed:
                        suggested = template_value(base, key)
                        self._reset_button(
                            lambda: background_tasks.create(self._set_values({key: suggested}))
                        )
                if changed:
                    dt.classes("sc-fact-changed")
                    dd.classes("sc-fact-changed")

            with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
                boxes(tx("window.details_printed"), "author_details", can)
                if t.author_details:
                    boxes(
                        tx("window.a_new_author_starts_with"),
                        "author_details_start",
                        t.author_details,
                    )
            missing = [_lower(DETAIL_LABELS[k]) for k in AUTHOR_DETAILS if k not in can]
            note = tx("window.the_name_is_always_printed")
            if missing:
                why = f" ({base.author_details_reason})" if base.author_details_reason else ""
                note += tx(
                    "window.has_no_place_for", name=base.name, missing=_listed(missing), why=why
                )
            Text("div", note).classes("sc-fact-note")

        def headings() -> None:
            with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
                row(
                    tx("window.numbering"),
                    "section_numbers",
                    SECTION_NUMBERS[t.section_numbers],
                    [(text, key) for key, text in SECTION_NUMBERS.items()],
                    t.section_numbers,
                )
                for level in (1, 2, 3):
                    align = t.heading_align.get(level, "left")
                    row(
                        tx("window.level_alignment", level=level),
                        f"align_h{level}",
                        ALIGN_NAMES[align],
                        [(ALIGN_NAMES[a], a) for a in HEADING_ALIGNS],
                        align,
                    )
                text_row(
                    tx("window.in_cross_references"),
                    t.section_name,
                    base.section_name,
                    lambda v: self._set_ref_name("section_name", v),
                )
            Text("div", tx("window.as_in_see_section_iii")).classes("sc-fact-note")

        def captions() -> None:
            figure, table = self.docs.figure_name, t.table_name
            table_number = "I" if t.table_numbers == "roman" else "1"
            separators = [": ", ". ", " – "]
            with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
                Text("dt", tx("window.figures")).classes("sc-fact-head")

                current, suggested = figure, base.figure_name
                changed = current != suggested
                dt = Text("dt", tx("window.name"))
                with ui.element("dd") as dd, ui.row().classes("items-center no-wrap gap-2"):
                    with HtmlButton("", classes="sc-dropdown").props(
                        f'aria-label="{q(tx("window.figure_name"))}" aria-haspopup="menu"'
                    ):
                        Text("span", f"{current} 1").classes("sc-dropdown-text")
                        ui.html(app_icon("chevron_down", 16), sanitize=False).classes(
                            "sc-dropdown-chevron"
                        )
                        with ui.menu().classes("sc-menu") as menu:
                            for name in sorted(FIGURE_NAMES, key=lambda n: n != suggested):
                                menu_item(
                                    f"{name} 1" + (" (template)" if name == suggested else ""),
                                    lambda n=name: (
                                        menu.close(),
                                        background_tasks.create(self._pick_figure_name(n)),
                                    ),
                                    checked=current == name,
                                )
                    if changed:
                        self._reset_button(
                            lambda: background_tasks.create(self._pick_figure_name(suggested))
                        )
                if changed:
                    dt.classes("sc-fact-changed")
                    dd.classes("sc-fact-changed")
                row(
                    tx("window.separator"),
                    "figure_separator",
                    _separator_text(figure, "1", t.figure_separator),
                    [(_separator_text(figure, "1", sep), sep) for sep in separators],
                    t.figure_separator,
                )
                row(
                    tx("window.position"),
                    "figure_position",
                    POSITION_NAMES[t.figure_position],
                    [(text, key) for key, text in POSITION_NAMES.items()],
                    t.figure_position,
                )
                Text("dt", tx("window.tables")).classes("sc-fact-head")

                text_row(
                    tx("window.name"),
                    table,
                    base.table_name,
                    lambda v: self._set_template_value("table_name", v),
                )
                row(
                    tx("window.numbering"),
                    "table_numbers",
                    NUMBERINGS[t.table_numbers],
                    [(text, key) for key, text in NUMBERINGS.items()],
                    t.table_numbers,
                )
                row(
                    tx("window.separator"),
                    "table_separator",
                    _separator_text(table, table_number, t.table_separator),
                    [
                        (_separator_text(table, table_number, sep), sep)
                        for sep in [*separators, "\n"]
                    ],
                    t.table_separator,
                )
                row(
                    tx("window.small_capitals"),
                    "table_caption_caps",
                    tx("window.on") if t.table_caption_caps else tx("window.off"),
                    [(tx("window.on"), True), (tx("window.off"), False)],
                    t.table_caption_caps,
                )
                row(
                    tx("window.position"),
                    "table_position",
                    POSITION_NAMES[t.table_position],
                    [(text, key) for key, text in POSITION_NAMES.items()],
                    t.table_position,
                )
                row(
                    tx("window.lines_of_tables"),
                    "table_lines",
                    TABLE_LINE_NAMES[t.table_lines],
                    [(text, key) for key, text in TABLE_LINE_NAMES.items()],
                    t.table_lines,
                )
                Text("dt", tx("window.in_cross_references")).classes("sc-fact-head")

                text_row(
                    tx("window.tables"),
                    t.table_ref_name,
                    base.table_ref_name,
                    lambda v: self._set_ref_name("table_ref_name", v),
                )
                text_row(
                    tx("window.equations"),
                    t.equation_ref_name,
                    base.equation_ref_name,
                    lambda v: self._set_ref_name("equation_ref_name", v),
                    empty=tx("window.t_1_alone"),
                )
                Text("dt", tx("window.theorems_lemmas_and_other_statements")).classes(
                    "sc-fact-head"
                )

                row(
                    tx("window.numbering"),
                    "statement_numbering",
                    STATEMENT_NUMBERINGS[t.statement_numbering],
                    [(text, key) for key, text in STATEMENT_NUMBERINGS.items()],
                    t.statement_numbering,
                )
            Text(
                "div",
                tx("window.lines_of_tables_every_table"),
            ).classes("sc-fact-note")

        def pages() -> None:
            self._pages_group(t)

        def references() -> None:
            with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
                text_row(
                    tx("window.heading"),
                    self.docs.document.references_heading or base.references_heading,
                    base.references_heading,
                    self._set_references_heading,
                )
                number_row(
                    tx("window.et_al_after"),
                    values.get("etal_after"),
                    base.etal_after,
                    "authors",
                    lambda v: self._set_template_value("etal_after", v),
                )
            Text(
                "div",
                tx("window.more_authors_than_this_are")
                + ("template's." if base.etal_after else tx("window.citation_style_s")),
            ).classes("sc-fact-note")

        def margins() -> None:
            def mm_row(label: str, key: str, low: float, high: float) -> None:
                """A length in mm; empty or the template's again resets."""
                own, suggested = template_value(t, key), template_value(base_sized, key)
                changed = key in values
                dt = Text("dt", label)
                with ui.element("dd") as dd, ui.row().classes("items-center no-wrap gap-2"):
                    box = (
                        ui.number(value=own, min=low, max=high, step=0.5, format="%.1f")
                        .props(f'dense outlined placeholder="{q(suggested)}"')
                        .props(f'aria-label="{q(label)}"')
                        .style("width:84px")
                    )
                    ui.label("mm").classes("sc-fact-note")

                    def changed_box() -> None:
                        v = box.value
                        if v is None or not low <= v <= high:
                            v = suggested
                        background_tasks.create(self._set_template_value(key, round(v, 1)))

                    box.on("blur", changed_box)
                    box.on("keydown.enter", lambda: box.run_method("blur"))
                    if changed:
                        self._reset_button(
                            lambda: background_tasks.create(
                                self._set_template_value(key, suggested)
                            )
                        )
                if changed:
                    dt.classes("sc-fact-changed")
                    dd.classes("sc-fact-changed")

            # The class's margins at the paper's own paper and size.
            base_sized = dataclasses.replace(base, paper=t.paper, size_pt=t.size_pt)
            with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
                if base_sized.class_margins is None:
                    Text("dt", tx("window.margins"))
                    Text("dd", tx("window.as_sets_them", class_name=t.class_name))
                else:
                    for side in MARGIN_SIDES:
                        mm_row(side.capitalize(), f"margin_{side}", 5, 80)
                row(
                    tx("window.line_spacing"),
                    "line_stretch",
                    line_stretches(base)[t.line_stretch],
                    [(text, v) for v, text in line_stretches(base).items()],
                    t.line_stretch,
                )
                if t.columns > 1:
                    mm_row(tx("window.gap_between_columns"), "column_gap", 2, 30)
            Text(
                "div",
                tx("window.the_word_view_is_one"),
            ).classes("sc-fact-note")

        def colour() -> None:
            with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
                row(
                    tx("window.coloured_text"),
                    "colour_rule",
                    COLOUR_RULES[t.colour_rule],
                    list((name, rule) for rule, name in COLOUR_RULES.items()),
                    t.colour_rule,
                )
            note = base.colour_policy.summary
            if t.colour_rule != base.colour_rule:
                rule = COLOUR_RULES[base.colour_rule].lower()
                note = tx("window.the_template_s_rule", rule=rule, source=base.colour_policy.source)
            Text("div", note).classes("sc-fact-note")

        def ai() -> None:
            with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
                number_row(
                    tx("window.literature_review_2"),
                    values.get("review_words"),
                    base.review_words,
                    "words",
                    lambda v: self._set_template_value("review_words", v),
                )
                section = self.docs.related_work_section()
                text_row(
                    tx("window.related_work_heading"),
                    section.text.strip() if section else t.related_work_heading,
                    base.related_work_heading,
                    self._set_related_work_heading,
                )
            Text(
                "div",
                tx("window.about_how_long_literature_review")
                if section
                else tx("window.about_how_long_literature_review_2"),
            ).classes("sc-fact-note")

        def latex() -> None:
            """The class and its options, the preamble, the class files and the compiler
            (step 7a-2e; files and latexmk with LaTeX uploads, 7h)."""
            own = self.docs.document.preamble is not None
            with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
                Text("dt", tx("window.class"))
                Text(
                    "dd",
                    f"{t.class_name} ({', '.join(t.class_options) or tx('window.no_options')})",
                )
                text_row(
                    tx("window.class_options"),
                    t.extra_options,
                    base.extra_options,
                    self._set_extra_options,
                    empty=tx("window.none"),
                )
                Text("dt", tx("window.preamble"))
                with ui.element("dd"):
                    Text(
                        "div",
                        tx("window.edited_by_hand_the_pdf")
                        if own
                        else tx("window.written_by_sciribe_from_these"),
                    )
                    with ui.row().classes("gap-2").style("margin-top:6px"):
                        HtmlButton(
                            tx("window.edit_in_the_latex_view"),
                            lambda: background_tasks.create(self._edit_preamble(rows["dialog"])),
                            classes="btn",
                        )
                        if own:
                            HtmlButton(
                                tx("window.back_to_sciribe_s"),
                                lambda: background_tasks.create(self._preamble_back()),
                                classes="btn",
                            )
                Text("dt", tx("window.class_files"))
                Text("dd", tx("window.those_a_tex_installation_has"))
                Text("dt", tx("window.compiler"))
                Text("dd", tx("window.tectonic"))
            Text(
                "div",
                tx("window.class_options_go_after_those"),
            ).classes("sc-fact-note")

        return [
            (tx("window.opening_fields"), fields),
            (tx("window.authors"), authors),
            (tx("window.headings"), headings),
            (tx("window.captions_and_numbering"), captions),
            (tx("window.pages"), pages),
            (tx("window.references"), references),
            (tx("window.margins_and_spacing"), margins),
            (tx("window.colour"), colour),
            ("AI", ai),
            (tx("window.latex_advanced"), latex),
        ]

    def _pages_group(self, t: Template) -> None:
        """Page numbers, the first-page footer and the running header, as the template
        allows (PLAN.md §2.9, Phase 5 step 7b); the PDF shows them."""
        rules, pages = t.pages, self.docs.document.pages
        with ui.element("dl").classes("sc-facts w-full").style("margin:0"):
            on = rules.numbers_on if pages.numbers is None else pages.numbers
            changed = on != rules.numbers_on
            dt = Text("dt", tx("window.page_numbers"))
            with ui.element("dd") as dd:
                if not rules.numbers:
                    Text("div", rules.numbers_hint).classes("sc-fact-note")
                else:
                    names = [name for name, _ in rules.numbers]
                    place = pages.position if pages.position in names else names[0]
                    choices = [(tx("window.off"), False, "")] + [
                        (tx("window.on_2", n_value=n), True, n) for n in names
                    ]
                    shown = tx("window.on_3", place=place) if on else tx("window.off")
                    with ui.row().classes("items-center no-wrap gap-2"):
                        with HtmlButton("", classes="sc-dropdown").props(
                            f'aria-label="{q(tx("window.page_numbers"))}" aria-haspopup="menu"'
                        ):
                            Text("span", shown).classes("sc-dropdown-text")
                            ui.html(app_icon("chevron_down", 16), sanitize=False).classes(
                                "sc-dropdown-chevron"
                            )
                            with ui.menu().classes("sc-menu") as menu:
                                for label, value, position in choices:
                                    default = value == rules.numbers_on and (
                                        not value or position == names[0]
                                    )
                                    menu_item(
                                        label + (" (template)" if default else ""),
                                        lambda v=value, pos=position: (
                                            menu.close(),
                                            background_tasks.create(
                                                self._set_pages(numbers=v, position=pos)
                                            ),
                                        ),
                                        checked=label == shown,
                                    )
                        if changed:
                            self._reset_button(
                                lambda: background_tasks.create(
                                    self._set_pages(numbers=None, position="")
                                )
                            )
                    Text("div", rules.numbers_hint).classes("sc-fact-note")
            if changed:
                dt.classes("sc-fact-changed")
                dd.classes("sc-fact-changed")
            self._page_text_row(
                tx("window.first_page_footer"),
                "footer",
                rules.footer,
                rules.footer_hint,
                rules.footer_example,
            )
            self._page_text_row(
                tx("window.running_header"), "header", rules.header, rules.header_hint, ""
            )
            if self.docs.document.preamble is not None:
                ui.label(tx("window.the_preamble_was_edited_by_2")).style(
                    "grid-column:2;color:var(--sc-muted);font-size:13px"
                )

    async def _set_template_value(self, key: str, value: Any) -> None:
        """One of the template's values changed for this paper (step 7a); the template's
        own value again removes the change."""
        await self._set_values({key: value})

    async def _set_values(self, changes: dict[str, Any]) -> None:
        """Template values changed together (a field's ↺ resets its three)."""
        base = self.docs.base_template
        guessed = [k for k in changes if k in base.guessed]
        if guessed:
            self._confirm_guessed(guessed)  # a guessed value changed is confirmed (7i)
        values = dict(self.docs.document.template_values)
        values.update(changes)
        new = clean_values(base, values)
        if new == self.docs.document.template_values:
            return
        key, value = next(iter(changes.items()))
        fields = ("field_", "label_", "required_", "keywords_name", "author_details")
        if any(k.startswith(fields) for k in changes):
            await self._set_field_values(new)
            return
        if key == "table_lines":
            # Every table in the paper takes the lines (the user, 2026-12-22).
            if not await self.files.sync_editors():
                return
            self.docs.document.template_values = new
            self._set_table_lines(value)
            await self.word.call("setContent", self.docs.word_json())
            self.files.changed()
            await self._template_applied()
            return
        if self.view == "LaTeX" and not await self._sync_latex():
            return
        self.docs.document.template_values = new
        self.files.changed()
        await self._template_applied()

    async def _set_field_values(self, new: dict[str, Any]) -> None:
        """The opening fields switched on or off, their labels restyled or renamed (step
        7a-2d): the paper follows, asking first before a field with text goes."""
        old_t = self.docs.template
        new_t = with_values(self.docs.base_template, new)
        doc = self.docs.document
        going = [
            k
            for k in FIELD_ORDER_KEYS
            if template_value(old_t, f"field_{k}") and not template_value(new_t, f"field_{k}")
        ]
        if not await self.files.sync_editors():
            return
        written = [k for k in going if any(_field_has_text(b) for b in doc.blocks if b.type == k)]
        if written and not await self._confirm_remove_fields(old_t, written):
            if self._template_redraw:
                self._template_redraw()
            return
        doc.template_values = new
        fields_follow(doc, old_t, new_t)
        await self.word.call("setFields", field_props(new_t, self.docs))
        await self.word.call("setContent", self.docs.word_json())
        self.files.changed()
        await self._template_applied()

    async def _confirm_remove_fields(self, t: Template, keys: list[str]) -> bool:
        names = [f.name for f in t.opening_fields if f.key in keys]
        listed = " and ".join(n.lower() for n in names)
        with self._client:  # asked from a background task
            with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:480px"):
                Text("h2", tx("window.remove_the", listed=listed)).style(
                    "margin:0;font-size:18px;font-weight:600"
                )
                ui.label(tx("window.switching_it_off_removes_the", listed=listed))
                with ui.row().classes("w-full justify-end gap-2"):
                    HtmlButton(tx("common.cancel"), lambda: dialog.submit(False), classes="btn")
                    HtmlButton(tx("common.remove"), lambda: dialog.submit(True), classes="pri")
            dialog.on("hide", dialog.delete)
            return bool(await dialog)

    async def _set_extra_options(self, options: str) -> None:
        """The paper's own class options (step 7a-2e), refused with the reason when the
        class line couldn't take them."""
        options = ",".join(o.strip() for o in options.split(",") if o.strip())
        problem = option_problem(self.docs.base_template, options)
        if problem:
            with self._client:
                ui.notify(problem, multi_line=True)
            if self._template_redraw:
                self._template_redraw()
            return
        await self._set_values({"extra_options": options})

    async def _edit_preamble(self, dialog) -> None:
        """The LaTeX view at the preamble (step 7a-2e)."""
        with self._client:  # a background task
            dialog.close()
            await self._switch_view("LaTeX")
            if self.view == "LaTeX":
                self.word.run_method("revealLatexLines", 1, 1, "\\documentclass", 0)

    async def _preamble_back(self) -> None:
        """The preamble edited by hand dropped: Sciribe writes it from the values again."""
        with self._client:
            with ui.dialog() as ask, ui.card().classes("p-6 gap-3").style("max-width:480px"):
                Text("h2", tx("window.use_sciribe_s_preamble")).style(
                    "margin:0;font-size:18px;font-weight:600"
                )
                ui.label(tx("window.your_edits_to_the_preamble"))
                with ui.row().classes("w-full justify-end gap-2"):
                    HtmlButton(tx("common.cancel"), lambda: ask.submit(False), classes="btn")
                    HtmlButton(tx("window.use_sciribe_s"), lambda: ask.submit(True), classes="pri")
            ask.on("hide", ask.delete)
            if not await ask:
                return
        if not await self.files.sync_editors():
            return
        self.docs.document.preamble = None
        self.files.changed()
        await self._template_applied()

    def _set_table_lines(self, lines: str) -> None:
        """The tables in the paper drawn with these lines (step 7a-2b-2)."""
        for block in self.docs.document.blocks:
            if block.type == "table":
                block.lines = lines

    async def _set_references_heading(self, name: str) -> None:
        """The References section's heading (step 7a-2a): the section in the paper is
        renamed, both views and the PDF follow; the template's name again resets it."""
        base = self.docs.base_template.references_heading
        own = "" if name == base else name
        if own == self.docs.document.references_heading:
            return
        if not await self.files.sync_editors():
            return
        self.docs.document.references_heading = own
        for block in self.docs.document.blocks:
            if block.type == "references":
                block.spans = [Span(name)]
        await self.word.call("setContent", self.docs.word_json())
        self._send_references()
        self.files.changed()
        await self._template_applied()

    async def _set_ref_name(self, key: str, name: str) -> None:
        """What cross-references call a section, table or equation (step 7a-2b): every
        reference in the paper renamed, in both views and the PDF."""
        old = getattr(self.docs.template, key)
        if name == old:
            return
        if not valid_value(self.docs.base_template, key, name):
            with self._client:
                ui.notify(
                    tx("window.use_one_word_starting_with"),
                    multi_line=True,
                )
            if self._template_redraw:
                self._template_redraw()
            return
        if not await self.files.sync_editors():
            return
        values = dict(self.docs.document.template_values)
        values[key] = name
        self.docs.document.template_values = clean_values(self.docs.base_template, values)
        rename_references(self.docs.document, name_rewrite(old, name, REF_NAMES[key]))
        await self.word.call("setContent", self.docs.word_json())
        self.files.changed()
        await self._template_applied()

    async def _set_related_work_heading(self, name: str) -> None:
        """The literature review's heading (step 7a-2a): the section marked with the role
        in the paper renamed, both views and the PDF following; without one, the name
        Literature review gives a section it adds."""
        section = self.docs.related_work_section()
        if section is None:
            await self._set_template_value("related_work_heading", name)
            return
        if name == section.text.strip():
            return
        if not await self.files.sync_editors():
            return
        section = self.docs.related_work_section()
        if section is None:
            return
        section.spans = [Span(name)]
        await self.word.call("setContent", self.docs.word_json())
        self.files.changed()
        await self._template_applied()

    async def _reset_template(self) -> None:
        """*Reset all*: everything the template sets back to the template's. The
        footer's and header's text stay: they are the paper's, not the template's."""
        if not await self._sync_editors():  # the Word view is reloaded below
            return
        doc, base = self.docs.document, self.docs.base_template
        # Cross-references named by the paper's values renamed back (step 7a-2b).
        for key, command in REF_NAMES.items():
            old, new = getattr(self.docs.template, key), getattr(base, key)
            rename_references(doc, name_rewrite(old, new, command))
        if "table_lines" in doc.template_values:
            self._set_table_lines(base.table_lines)
        old_t = self.docs.template
        doc.template_values = {}
        fields_follow(doc, old_t, base)  # fields back on, their labels as the template's
        await self.word.call("setFields", field_props(base, self.docs))
        doc.abstract_words = doc.max_keywords = None
        if doc.references_heading:
            await self._set_references_heading(base.references_heading)
        doc.pages = dataclasses.replace(doc.pages, numbers=None, position="")
        self.files.changed()
        await self._send_limits()
        await self.word.call("setContent", self.docs.word_json())
        if self.docs.citation_style != self.docs.template_style:
            self._pick_style(self.docs.template_style)
        if self.docs.figure_name != base.figure_name:
            await self._pick_figure_name(base.figure_name)
        await self._template_applied()

    async def _template_applied(self) -> None:
        """The paper's template values changed: the template bar, the Word view's font,
        alignment and columns, the charts (drawn at the font, size and column width) and
        the PDF follow."""
        await self._send_template()
        self._send_references()  # the et al. rule (step 7a-2a)
        await self._charts_up_to_date()
        if self.docs.document.preamble is not None:
            with self._client:
                ui.notify(
                    tx("window.this_paper_s_preamble_was"),
                    multi_line=True,
                )
        if self.view == "LaTeX":
            self._refresh_latex()
        else:
            self._preview_word()
        if self._template_redraw:
            self._template_redraw()

    async def _send_template(self) -> None:
        """The paper's template values to the template bar and the Word view: its font,
        alignment, captions and cross-references (step 7a; also when a paper is opened)."""
        t = self.docs.template
        self._show_template_bar()
        await self.word.call("setFont", t.web_font)
        await self.word.call(
            "setTemplateAlignment",
            {
                "body": t.body_align,
                "line": str(t.line_stretch),
                **{f"h{lv}": a for lv, a in t.heading_align.items()},
            },
        )
        await self.word.call("setFigureStyle", self._figure_style())

    def _figure_style(self) -> dict[str, Any]:
        """How the template numbers and names captions and cross-references, for the
        Word view (Phase 5 steps 2–4; the paper's own values, Phase 7 step 7a-2)."""
        t = self.docs.template
        return {
            "name": self.docs.figure_name,
            "separator": t.figure_separator,
            "columns": t.columns,
            "sectionName": t.section_name,
            "sectionNumbers": t.section_numbers,
            "tableName": t.table_name,
            "tableNumbers": t.table_numbers,
            "tableSeparator": t.table_separator,
            "tableCaps": t.table_caption_caps,
            "tableLines": t.table_lines,
            "tableRefName": t.table_ref_name,
            "equationRefName": t.equation_ref_name,
            "statementNumbering": t.statement_numbering,
            "position": t.figure_position,
            "tablePosition": t.table_position,
        }

    def _show_template_bar(self) -> None:
        t = self.docs.template
        panel = getattr(self, "panel", None)
        if panel is not None:
            panel.viewer.set_limit(t.page_limit)  # the preview's borders (step 7f)
            if panel.template_name != t.name:
                # The preview's status line names the template the paper is on now.
                panel.template_name = t.name
                panel.update(self.preview.state)
        if getattr(self, "pages_label", None) is not None:
            self._show_stats()
        edited = self._template_changed()
        self._bar_name.set_text(t.name + (" (edited)" if edited else ""))
        self._bar_facts.set_text(
            f"{t.font_text.replace(' · ', ' ')} · {t.columns_text} · {t.paper}"
        )

    def _page_text_row(self, label: str, setting: str, latex: str, hint: str, example: str) -> None:
        """The first-page footer or the running header (step 7b): a box when the template
        has one, else the template's reason."""
        Text("dt", label)
        with ui.element("dd"):
            if not latex:
                Text("div", hint).classes("sc-fact-note")
                return
            box = (
                ui.input(value=getattr(self.docs.document.pages, setting))
                .props(f'dense outlined clearable placeholder="{q(example or "None")}"')
                .props(f'aria-label="{q(label)}"')
                .style("width:100%")
            )
            Text("div", hint).classes("sc-fact-note")

            def changed() -> None:
                text = (box.value or "").strip()
                background_tasks.create(self._set_pages(**{setting: text}))

            box.on("blur", changed)
            box.on("keydown.enter", changed)
            box.on("clear", changed)

    async def _set_pages(self, **changes: Any) -> None:
        """A page setting changed (step 7b): saved with the paper, the PDF made again."""
        pages = self.docs.document.pages
        new = dataclasses.replace(pages, **changes)
        if new == pages:
            return
        if self.view == "LaTeX" and not await self._sync_latex():
            return
        self.docs.document.pages = new
        self.files.changed()
        if self.view == "LaTeX":
            self._refresh_latex()
        else:
            self._preview_word()
        self._show_template_bar()
        if self._pages_row_redraw:
            self._pages_row_redraw()

    def _limit_row(self, label: str, own: int | None, used: int, unit: str, setting: str) -> None:
        """A limit this paper sets for itself (PLAN.md §2.4): the abstract's most words,
        the most keywords. Conferences using the same template differ; empty uses the
        template's, or the default, shown in the empty box."""
        Text("dt", label)
        with ui.element("dd"), ui.row().classes("items-center no-wrap gap-2"):
            ui.label(tx("window.up_to"))
            box = (
                ui.number(value=own, min=1, max=2000, format="%d")
                .props(f'dense outlined placeholder="{q(used)}"')
                .style("width:84px")
            )
            ui.label(unit)

            def changed() -> None:
                most = int(box.value) if box.value and box.value > 0 else None
                background_tasks.create(self._set_limit(setting, most))

            box.on("blur", changed)
            box.on("keydown.enter", changed)

    async def _set_limit(self, setting: str, most: int | None) -> None:
        if most == getattr(self.docs.document, setting):
            return
        setattr(self.docs.document, setting, most)
        await self._send_limits()
        self.files.changed()
        self._show_template_bar()
        if self._template_redraw:
            self._template_redraw()

    async def _send_limits(self) -> None:
        """The paper's limits to the Word view: its fields' tags count against them,
        and typing keywords stops at the most."""
        await self.word.call("setAbstractWords", self.docs.abstract_words)
        await self.word.call("setKeywordLimit", self.docs.max_keywords, self.docs.keyword_note())

    # ------------------------------------------------------------- alignment
    def _template_alignment_text(self) -> str:
        t = self.docs.template
        done = {"left": "left-aligned", "center": "centred", "right": "right-aligned"}
        done["justify"] = "justified"
        levels = sorted(t.heading_align.items())
        if len({a for _, a in levels}) == 1:
            headings = tx("window.headings_2", levels=done[levels[0][1]])
        else:
            headings = ", ".join(f"level {level} headings {done[a]}" for level, a in levels)
        return tx("window.body_text", body_align=done[t.body_align], headings=headings)

    def _align_button(self) -> None:
        """Align ▾ (PLAN.md §2.2): paragraphs and lists; headings follow the template."""
        self.align_state: str | None = "unset"
        aria = q(tx("toolbar.alignment"))
        with HtmlButton("", classes="tb").props(f'aria-label="{aria}"') as self.align_button:
            self.align_icon = ui.html(app_icon("text_align_justify", 20), sanitize=False).classes(
                "sc-tb-icon"
            )
            _chevron()
            self.align_menu = ui.menu().classes("sc-menu").props("no-refocus")
        self._show_align(None)

    def _show_align(self, align: str | None) -> None:
        if align == self.align_state:
            return
        self.align_state = align
        template = self.docs.template.body_align
        effective = template if align in (None, "heading") else align
        self.align_icon.content = app_icon(f"text_align_{effective}", 20)
        if self.view == "LaTeX":
            tip = tx("toolbar.align_tip_latex")
        elif align == "heading":
            tip = tx("toolbar.align_tip_heading")
        elif align:
            tip = tx("toolbar.align_tip_yours", name=ALIGN_NAMES[align])
        else:
            tip = tx("toolbar.align_tip_template", name=ALIGN_NAMES[template])
        self.align_button.props(f'title="{q(tip)}"')
        self.align_menu.clear()
        with self.align_menu:
            with (
                ui.element("div")
                .classes("sc-align-row")
                .props(f'role="group" aria-label="{q(tx("toolbar.align_group"))}"')
            ):
                for key, name in ALIGN_NAMES.items():
                    button = IconButton(f"text_align_{key}", name, lambda k=key: self._set_align(k))
                    if align == key:
                        button.classes("on")
            menu_separator()
            menu_item(
                tx("toolbar.align_follow", name=ALIGN_NAMES[template]),
                lambda: self._set_align(None),
                checked=align is None and self.view == "Word",
            )
            menu_separator()
            menu_note(tx("toolbar.align_note"))

    async def _set_align(self, value: str | None) -> None:
        self.align_menu.close()
        if self.view != "Word":
            # \scleft{…} and so on around the paragraphs at the cursor (PLAN.md §2.5).
            self.word.run_method("latexAlign", value)
            return
        result = await self.word.call("setAlign", value)
        if result and not result.get("changed") and result.get("headings"):
            ui.notify(tx("window.headings_quotations_and_the_opening"))

    # ------------------------------------------------------- colour, language
    def _colour_button(self, kind: str) -> None:
        """Text colour or highlight, a split button as in Word (PLAN.md §2.2.1): the icon
        applies the last colour chosen, shown in its colour bar; the arrow opens the
        fixed palette."""
        palette = palette_json()[kind]
        label, none_label = (
            (tx("menu.format.text_colour"), tx("menu.format.automatic"))
            if kind == "text"
            else (tx("menu.format.highlight"), tx("menu.format.no_highlight"))
        )
        icon = "text_color" if kind == "text" else "highlight"
        with ui.element("div").classes("sc-split").props(f'role="group" aria-label="{q(label)}"'):
            with HtmlButton(
                "", lambda: self._apply_colour(kind), classes="tb icon sc-split-main"
            ) as main:
                with ui.element("span").classes("sc-colour-icon"):
                    ui.html(app_icon(icon, 20), sanitize=False).classes("sc-tb-icon")
                    self.colour_icons[kind] = ui.html(
                        app_icon(f"{icon}_accent", 20), sanitize=False
                    ).classes("sc-tb-icon sc-colour-accent")
            self.colour_buttons[kind] = main
            with HtmlButton("", classes="tb sc-split-arrow").props(
                f'aria-label="{q(tx("toolbar.colour_options", label=label))}" aria-haspopup="menu" '
                f'title="{q(tx("toolbar.colour_choose", label=label))}"'
            ):
                _chevron()
                with ui.menu().classes("sc-menu") as menu:
                    menu_note(label.upper())
                    with ui.element("div").classes("sc-swatches"):
                        for colour in palette:
                            swatch = HtmlButton(
                                "A" if kind == "text" else "",
                                lambda name=colour["name"]: self._set_colour(menu, kind, name),
                                classes="sc-swatch",
                                tooltip=colour["label"],
                            ).props(f'aria-label="{q(colour["label"])}"')
                            if kind == "text":
                                swatch.style(f"color:{colour['hex']}")
                            else:
                                swatch.style(f"background:{colour['hex']}")
                    menu_item(none_label, lambda: self._set_colour(menu, kind, None))
        self._show_colour(kind)

    def _show_colour(self, kind: str) -> None:
        """The colour bar and tooltip of a colour button show the colour it applies."""
        palette = {c["name"]: c for c in palette_json()[kind]}
        name = self.last_colour[kind]
        if kind == "text":
            label = tx("menu.format.text_colour")
            hex_, what = (
                (palette[name]["hex"], palette[name]["label"])
                if name
                else ("currentColor", tx("menu.format.automatic"))
            )
        else:
            label = tx("menu.format.highlight")
            hex_, what = (
                (palette[name]["hex"], palette[name]["label"])
                if name
                else ("transparent", tx("menu.format.no_highlight"))
            )
        self.colour_icons[kind].style(f"color:{hex_}")
        tip = q(tx("toolbar.colour_tip", label=label, colour=what))
        self.colour_buttons[kind].props(f'title="{tip}" aria-label="{tip}"')

    async def _apply_colour(self, kind: str) -> None:
        if self.view == "Word":
            await self.word.call("setColour", kind, self.last_colour[kind])
        else:
            self.word.run_method("latexColour", kind, self.last_colour[kind])

    async def _set_colour(self, menu: ui.menu, kind: str, name: str | None) -> None:
        menu.close()
        self.last_colour[kind] = name
        self._show_colour(kind)
        if self.view != "Word":
            self.word.run_method("latexColour", kind, name)
            return
        await self.word.call("setColour", kind, name)

    def _show_language(self) -> None:
        document = self.docs.document
        language = self.docs.language
        text = language.name
        if not document.spellcheck:
            text += tx("status.no_spellcheck_suffix")
        self.language_button.text = text
        self.language_menu.clear()
        with self.language_menu:
            menu_note(tx("status.language_heading"))
            for code, lang in LANGUAGES.items():
                name = (
                    lang.name
                    if lang.spellcheck
                    else tx("status.language_no_dictionary", language=lang.name)
                )
                menu_item(
                    name,
                    lambda c=code: self._set_language(c),
                    checked=code == language.code,
                )
            menu_separator()
            menu_item(
                tx("status.no_spellcheck"), self._toggle_spellcheck, checked=not document.spellcheck
            )
            menu_separator()
            default = get_language(self.settings.new_document_language()).name
            system = self.settings.get("app").new_documents.language == "system"
            menu_note(
                tx(
                    "status.default_language_system" if system else "status.default_language",
                    language=default,
                )
            )
            menu_item(tx("status.change_default"), lambda: self._open_settings("general"))

    async def _set_language(self, code: str) -> None:
        self.language_menu.close()
        if self.view == "LaTeX" and not await self._sync_latex():
            return
        self.docs.document.language = code
        await self.word.call("setLanguage", code, self.docs.document.spellcheck)
        self._send_references()  # the citations' wording follows the language
        self._show_language()
        self.files.changed()
        if self.docs.document.preamble is not None:
            ui.notify(tx("status.hand_preamble"), multi_line=True)
        self._refresh_latex()

    async def _toggle_spellcheck(self) -> None:
        self.language_menu.close()
        document = self.docs.document
        document.spellcheck = not document.spellcheck
        await self.word.call("setLanguage", document.language, document.spellcheck)
        self._show_language()
        self.files.changed()

    def _refresh_latex(self) -> None:
        """Show the regenerated LaTeX (for example after a language change)."""
        source = self.docs.latex_source()
        if self.view == "LaTeX":
            self.setting_latex = True
            self.latex.value = source
            self.setting_latex = False
            self.latex_dirty = False
            self._send_latex_changes()
        self._preview(source)

    # ------------------------------------------------- the preview's source
    def _preview(self, latex: str) -> None:
        """Compile the LaTeX view's text there; from the Word view, the paper with its
        pending changes marked, or without them (PLAN.md §2.3)."""
        if self.view == "LaTeX":
            self.preview.request(self.docs.latex_preview(latex))
        else:
            self._preview_word()

    async def _print_citations(self, source: str) -> str:
        """What the preview compiles: in the template's style, the source as it is
        (BibTeX writes the citations); in another, each citation and the list as the
        Word view draws them (PLAN.md §3, step 6a-2)."""
        own_style = self.docs.citation_style in ("", self.docs.template_style)
        if own_style and not self.docs.template.csl_in_pdf:
            return source
        cites = [m.group() for m in printed_cites(source)]
        printed = await self.word.call("printCitations", cites, timeout=10)
        return with_printed_citations(source, printed or {})

    # ------------------------------------------------- what went wrong (Phase 9)
    def _explain_problem(self, state: PreviewState) -> list[ProblemLine]:
        """What a compile problem says, and its ways out (Phase 9 step 9a)."""
        problem = state.problem
        if problem is None:
            return []
        undo = Action(tx("window.undo_the_last_change"), lambda: self.word.run_method("undo"))
        template = self.docs.template.name
        match problem.kind:
            case "block":
                return [self._left_out_line(state, left) for left in problem.left_out]
            case "preamble" if self.docs.document.preamble is not None:
                return [
                    ProblemLine(
                        tx("window.the_paper_s_preamble_stops"),
                        [
                            Action(
                                tx("window.use_the_template_s_preamble"),
                                lambda: background_tasks.create(self._preamble_back()),
                            ),
                            undo,
                        ],
                    )
                ]
            case "preamble":
                return [
                    ProblemLine(
                        tx("window.the_template_can_t_print", template=template),
                        [
                            Action(
                                tx("window.change_template"),
                                lambda: background_tasks.create(self._template_dialog()),
                            ),
                            undo,
                        ],
                    )
                ]
            case "change":
                return [ProblemLine(tx("window.a_recent_change_stops_the"), [undo])]
            case "timeout":
                return [
                    ProblemLine(
                        tx("window.the_preview_stopped_after_90"),
                        [undo],
                    )
                ]
            case "missing":
                actions = []
                if "latexmk" in problem.detail:
                    actions.append(
                        Action(
                            tx("window.change_template"),
                            lambda: background_tasks.create(self._template_dialog()),
                        )
                    )
                return [ProblemLine(problem.detail, actions)]
            case "network":
                return [
                    ProblemLine(
                        tx("window.the_preview_needs_the_internet"),
                        [Action(tx("common.retry"), lambda: self._preview(self._current_latex()))],
                    )
                ]
        return [ProblemLine(tx("window.the_preview_couldn_t_be"), [undo])]

    def _current_latex(self) -> str:
        return self.latex.value if self.view == "LaTeX" else self.docs.latex_source()

    def _left_out_line(self, state: PreviewState, left) -> ProblemLine:
        """A block left out of the preview (step 9c): which, after which heading, and
        Show; Fix with AI for LaTeX the user wrote (9d)."""
        source = state.source or ""
        heading = _heading_before(source, left.first)
        where = tx("window.after", heading=heading) if heading else tx("window.near_the_start")
        block = self._left_out_block(state, left) if self.view == "Word" else None
        own = self.view == "LaTeX" or (block is not None and _users_latex(block))
        kind = _block_name(left.text, block)
        show = Action(
            tx("window.show"), lambda: background_tasks.create(self._show_left_out(state, left))
        )
        if not own:
            logging.getLogger(__name__).warning(
                "Sciribe wrote LaTeX that doesn't compile (%s): %s\n%s",
                left.message,
                kind,
                left.text[:2000],
            )
            return ProblemLine(tx("window.sciribe_can_t_print_the", kind=kind, where=where), [show])
        fix = Action(
            tx("window.fix_with_ai"),
            lambda: background_tasks.create(self._fix_with_ai(state, left)),
            off=tx("window.fixing") if self._fixing else "",
        )
        return ProblemLine(tx("window.the_can_t_be_printed", kind=kind, where=where), [show, fix])

    async def _fix_with_ai(self, state: PreviewState, left) -> None:
        """Fix with AI (Phase 9 step 9d): the block's LaTeX and TeX's message sent to the
        model; the fix offered as a tracked change in the LaTeX view only if the paper
        then compiles; one try. Guards in PLAN.md Phase 9 steps."""
        with self._client:  # a background task
            await self._fix_block(state, left)

    async def _fix_block(self, state: PreviewState, left) -> None:
        if self._fixing or not await self._ai_ready():
            return
        was_latex = self.view == "LaTeX"
        if not was_latex:
            await self._switch_view("LaTeX")
            if self.view != "LaTeX":
                return
        text = self.latex.value
        at = text.find(left.text)
        if at >= 0:
            first = text[:at].count("\n") + 1
        elif was_latex:
            first = left.first
        else:
            ui.notify(tx("window.the_block_has_changed_since"))
            return
        last = first + left.text.count("\n")
        for _ in range(30):  # the LaTeX view on screen after the switch
            if await self.word.call("latexIsShown"):
                break
            await asyncio.sleep(0.1)
        self.word.run_method("revealLatexLines", first, last, None, 0)
        await asyncio.sleep(0.4)
        pending_id = new_id("p")
        selection = await self.word.call("beginPending", pending_id, True)
        block = (selection or {}).get("text", "")
        if not block.strip() or block.strip() != left.text.strip():
            if selection:
                await self.word.call("cancelPending", pending_id)
            ui.notify(tx("window.the_block_has_changed_since"))
            return
        action = ACTIONS.get("fix_latex")
        entry = self.history.start(
            "fix_latex",
            action.name,
            self.ai.provider.name,
            self.ai.model,
            block,
            author=self._your_name(),
        )
        self._fixing = True
        self.panel.update(self.preview.state)
        self._ai_busy(True, tx("window.fix_with_ai_is_working", model=self.ai.model))

        async def give_up(message: str, outcome: str = "refused", **details) -> None:
            await self.word.call("cancelPending", pending_id)
            self.history.finish(entry, outcome, message=message, **details)
            ui.notify(message, multi_line=True)

        try:
            self.ai_task = asyncio.create_task(
                self.ai.run_action("fix_latex", block, None, latex=True, request=left.message)
            )
            suggestion = await self.ai_task
            details = {"usage": suggestion.usage, "seconds": suggestion.seconds}
            package = fix_latex.needed_package(suggestion.revised)
            revised = suggestion.revised
            if package:
                await give_up(
                    tx("window.the_ai_says_this_block", package=package),
                    **details,
                )
                return
            if not revised.strip() or revised.strip() == block.strip():
                await give_up(tx("window.the_ai_couldn_t_fix"), **details)
                return
            fixed = self.latex.value.replace(block, revised, 1)
            if not await self.preview.compiles(self.docs.latex_preview(fixed)):
                await give_up(
                    tx("window.the_ai_couldn_t_fix_2"),
                    **details,
                )
                return
            change_id = new_id("c")
            segments = [list(s) for s in word_diff(block, revised)]
            applied = await self.word.call("applyPending", pending_id, segments, change_id, "AI")
            if not applied:
                self.history.finish(entry, "lost", **details)
                ui.notify(tx("window.the_block_changed_while_the"))
                return
            await self._latex_applied()
            note = fix_latex.fix_note(block, revised)
            self.history.finish(entry, "applied", change_ids=[change_id], message=note, **details)
            ui.notify(
                tx("window.fixed_with_ai_review_the") + (f" {note}" if note else ""),
                multi_line=bool(note),
            )
        except asyncio.CancelledError:
            await give_up(tx("window.fix_with_ai_cancelled"), "cancelled")
        except (ProviderError, PromptError, SelectionTooLong) as exc:
            await give_up(str(exc), "failed")
        finally:
            self._fixing = False
            self._ai_busy(False, "")
            self.panel.update(self.preview.state)

    def _left_out_block(self, state: PreviewState, left) -> Block | None:
        """The Word view's block a left-out chunk came from, when the PDF was made from
        the paper as it is."""
        last = self.docs.preview_last
        if last is None or state.source is None or not state.source.startswith(last.text[:200]):
            return None
        by_id = {b.id: b for b in self.docs.document.blocks}
        for b in self.docs.document.blocks:
            for child in b.children:
                by_id.setdefault(child.id, child)
        for block_id, first, end in last.chunk_lines():
            if first <= left.first <= end:
                return by_id.get(block_id)
        return None

    async def _show_left_out(self, state: PreviewState, left) -> None:
        """Show: the left-out block selected, in the view it was written in."""
        with self._client:
            self._show_block_now(state, left)

    def _show_block_now(self, state: PreviewState, left) -> None:
        if self.view == "LaTeX":
            self.word.run_method("revealLatexLines", left.first, left.last, None, 0)
            return
        block = self._left_out_block(state, left)
        if block is not None:
            self.word.run_method("showBlock", block.id)

    def _editor_keys(self) -> dict[str, str]:
        """The editors' shortcuts, with Show in PDF's for their right-click menu to
        show (the window itself handles that key)."""
        window = self.keys.bindings("window")
        shown = {k: window[k] for k in ("view.show_in_pdf",) if k in window}
        return {**self.keys.bindings("editor"), **shown}

    # ------------------------------------------- jumping between PDF and text (9e)
    def _printed(self) -> list[Box]:
        """The preview's printed lines, read from its SyncTeX once per PDF."""
        path = self.preview.state.synctex
        if path is None:
            return []
        if self._boxes[0] != path:
            try:
                self._boxes = (path, printed_lines(read_synctex(path)))
            except OSError:
                return []
        return self._boxes[1]

    def _word_chunks(self) -> list[tuple[str, int, int]] | None:
        """The Word view's blocks and their lines in the preview's LaTeX, when the PDF
        was made from the Word view."""
        last = self.docs.preview_last
        source = self.preview.state.source
        if last is None or source is None or not source.startswith(last.text[:200]):
            return None
        return last.chunk_lines()

    async def sync_click(self, page: int, x: float, y: float) -> None:
        """Cmd/Ctrl+click in the preview: that place in the text, selected."""
        with self._client:
            line = line_at(self._printed(), page, x, y)
            source = self.preview.state.source
            if line is None or source is None:
                ui.notify(tx("window.no_text_of_the_paper"))
                return
            # A paragraph's printed lines carry the blank line after it: its own lines
            # first, then the block just before.
            if self.view == "LaTeX":
                chunks = [(c.first, c.last) for c in body_chunks(source)]
                found = next((c for c in chunks if c[0] <= line <= c[1]), None) or next(
                    (c for c in chunks if c[1] + 1 == line), None
                )
                first, last = found or (line, line)
                self.word.run_method("revealLatexLines", first, last, None, 0)
                return
            chunks = self._word_chunks() or []
            found = next((c for c in chunks if c[1] <= line <= c[2]), None) or next(
                (c for c in chunks if c[2] + 1 == line), None
            )
            if found is None:
                ui.notify(tx("window.that_place_is_in_the"))
                return
            self.word.run_method("showBlock", found[0])

    async def _show_in_pdf(self) -> None:
        """Show in PDF (right-click, or its shortcut): the cursor's place in the
        preview, scrolled to and flashed."""
        state = self.preview.state
        if state.pdf is None or state.source is None:
            ui.notify(tx("window.there_is_no_preview_yet"))
            return
        try:
            place = await self.word.call("cursorPlace")
        except TimeoutError:
            return
        if not isinstance(place, dict):
            return
        lines: tuple[int, int] | None = None
        if self.view == "LaTeX" and isinstance(place.get("line"), int):
            line = place["line"]
            chunk = next((c for c in body_chunks(state.source) if c.first <= line <= c.last), None)
            lines = (chunk.first, chunk.last) if chunk else (line, line)
        elif self.view == "Word":
            chunks = {i: (first, last) for i, first, last in self._word_chunks() or []}
            lines = next((chunks[i] for i in place.get("ids") or [] if i in chunks), None)
        spot = spot_of(self._printed(), *lines) if lines else None
        if spot is None:
            ui.notify(tx("window.this_place_isn_t_printed"))
            return
        where = (spot.page, spot.top, spot.bottom, spot.left, spot.right)
        if self.panel.state == "popout" and self.session.popout_viewer is not None:
            self.session.popout_viewer.show_spot(*where)
            return
        if self.panel.state == "minimized" or self.panel.tab != "Preview":
            self.panel.show_tab("Preview")
            await asyncio.sleep(0.3)  # the panel opened: its pages laid out first
        self.panel.viewer.show_spot(*where)

    def _preview_word(self, *, immediately: bool = False) -> None:
        source = self.docs.preview_source(self.show_pending)
        self.panel.viewer.set_changes(self.docs.pending_authors() if self.show_pending else {})
        self.preview.request(source, immediately=immediately)

    def _show_pending(self, on: bool) -> None:
        self.show_pending = on
        if self.view == "Word":
            self._preview_word(immediately=True)

    async def show_change(self, change_id: str) -> None:
        """A pending change clicked in the preview: select it in the Word view."""
        if self.view != "Word":
            await self._switch_view("Word")
            if self.view != "Word":
                return
        self.word.run_method("showChanges", [change_id])

    # ---------------------------------------------------------- page breaks
    def _preview_changed(self, state: PreviewState) -> None:
        self._show_stats()
        self._apply_page_breaks(state)

    def _apply_page_breaks(self, state: PreviewState) -> None:
        """Show where the PDF's pages start in the Word view (PLAN.md §2.3)."""
        if self.view != "Word":
            return
        if state.status == "empty":
            self.word.run_method("setPageBreaks", [], 0)
            return
        if state.status != "ok":
            return
        layout = self.docs.page_breaks(state.source, state.synctex)
        if layout is None:
            return  # the PDF is older than the text; keep the breaks the editor has
        pages, breaks = layout
        self.word.run_method(
            "setPageBreaks",
            [{"page": b.page, "blockId": b.block_id, "fraction": b.fraction} for b in breaks],
            pages,
        )

    async def _about(self) -> None:
        """Help → About: what Sciribe is, its version, who makes it, the licence and the
        third-party notices."""
        with (
            self.root,
            ui.dialog() as dialog,
            ui.card().classes("p-6 gap-3").style("max-width:560px"),
        ):
            with ui.row().classes("items-center gap-3 no-wrap"):
                ui.image(f"{ASSETS_URL}/logo.svg").style("width:52px;height:52px")
                with ui.column().classes("gap-0"):
                    Text("h2", tx("window.sciribe_the_scientific_scribe")).style(
                        "margin:0;font-size:18px;font-weight:600"
                    )
                    ui.label(
                        tx("window.version_line", version=__version__, system=_system_name())
                    ).classes("text-sm").style("color:var(--sc-muted)")
            with ui.column().classes("gap-0"):
                Text("strong", tx("window.a_responsible_ai_editor"))
                ui.label(tx("window.your_voice_steadied_by_ai"))
            ui.label(tx("window.write_scientific_papers_with_an"))
            ui.label(tx("window.licence_line")).classes("text-sm")
            with (
                ui.column()
                .classes("gap-1 p-3 rounded-lg w-full")
                .style("background:#eef7f1;border:1px solid #9cc7ad")
            ):
                Text("strong", tx("window.no_tracking"))
                ui.label(tx("window.no_usage_data_unless_you"))
                ui.label(tx("window.what_leaves_your_computer_ai"))
            with ui.row().classes("w-full items-center gap-2"):
                HtmlButton(
                    tx("window.third_party_notices"),
                    lambda: show_text(_third_party_notices()),
                    classes="btn",
                )
                ui.element("div").classes("grow")
                HtmlButton(tx("common.close"), dialog.close, classes="pri")
            with (
                ui.row()
                .classes("w-full items-center gap-2 text-xs")
                .style("color:var(--sc-muted);border-top:1px solid var(--sc-line);padding-top:8px")
            ):
                link = "font-size:12px;padding:0;min-height:0"
                ui.label(tx("window.made_by"))
                ui.label("|")
                HtmlButton(
                    "sciribe.org", lambda: open_link("https://sciribe.org"), classes="tb link"
                ).style(link)
                ui.label("|")
                HtmlButton(
                    "hello@sciribe.org",
                    lambda: open_user_link("mailto:hello@sciribe.org"),
                    classes="tb link",
                ).style(link)
        dialog.on("hide", dialog.delete)
        dialog.open()

    # -------------------------------------------------------------- panel
    def _panel_state_changed(self, state: PanelState) -> None:
        # Compiling continues while minimized, so page breaks stay current (PLAN.md §2.3).
        return

    def _popout(self) -> None:
        self.panel.set_state("popout")
        self.windows.popout(self.session)

    def popout_closed(self) -> None:
        """The preview's own window closed. Reported by the window process, outside this
        page's context, so it is entered first (set_state starts a redraw timer)."""
        with self._client:
            if self.panel.state == "popout":
                self.panel.set_state("normal")
            self.panel.preview_back()

    def _closed(self) -> None:
        if self.session.page is self:
            self.session.page = None
        self.files.closed()
        self._unsubscribe()
        self._unsubscribe_settings()
        if self.ai.connection and self._show_offline in self.ai.connection.listeners:
            self.ai.connection.listeners.remove(self._show_offline)
        self.panel.close()


def _log_refusal(name: str, problems: list[str], text: str, result: str) -> None:
    """A refused AI result, kept in Sciribe's log on this computer so a bad reply can
    be looked at (it is not applied, so it is nowhere else)."""
    logging.getLogger(__name__).warning(
        "%s refused (%s)\n--- selection:\n%s\n--- AI result:\n%s",
        name,
        "; ".join(problems),
        text,
        result,
    )


_KINDS = {
    "equation": "equation",
    "equation*": "equation",
    "align": "equation",
    "align*": "equation",
    "gather": "equation",
    "multline": "equation",
    "table": "table",
    "table*": "table",
    "figure": "figure",
    "figure*": "figure",
    "algorithm": "algorithm",
    "itemize": "list",
    "enumerate": "list",
}


def _block_name(text: str, block: Block | None) -> str:
    """What a left-out block is called: equation, table, algorithm, theorem…"""
    m = re.search(r"\\begin\{([^}]+)\}", text)
    env = m.group(1) if m else ""
    if env in _KINDS:
        return _KINDS[env]
    if block is not None:
        match block.type:
            case "statement":
                return "theorem"
            case "heading":
                return "heading"
            case "list":
                return "list"
            case "table":
                return "table"
            case "image":
                return "figure"
            case "latex":
                return tx("window.latex_block")
            case "paragraph" | "quote":
                return "paragraph"
            case kind:
                return str(kind)
    if env:
        return tx("window.latex_block")
    return "paragraph"


def _heading_before(source: str, line: int) -> str:
    """The last heading before this line, as plain text."""
    head = "\n".join(source.split("\n")[: max(line - 1, 0)])
    found = re.findall(r"\\(?:sub)*section\*?(?:\[[^\]]*\])?\{([^}]*)\}", head)
    if not found:
        return ""
    text = re.sub(r"\\[A-Za-z]+\s*", "", found[-1]).replace("{", "").replace("}", "")
    return text.strip()[:40]


def _users_latex(block: Block) -> bool:
    """LaTeX the user wrote: a LaTeX block (equation, algorithm, hand-written LaTeX), or
    text with inline LaTeX pieces typed in it."""
    if block.type == "latex":
        return True
    return any(s.latex for spans in block.span_lists() for s in spans)


def _category(name: str) -> str:
    """A template category's shown name; the English name is what is stored."""
    return tx(f"window.{name.lower()}") if name in CATEGORIES else name


def _categories() -> dict[str, str]:
    return {name: _category(name) for name in CATEGORIES}


def _system_name() -> str:
    """This computer's system, for About and the version info: "macOS 15.1, Apple
    Silicon", "Windows 11", or the Linux distribution's name."""
    if sys.platform == "darwin":
        chip = "Apple Silicon" if platform.machine() == "arm64" else "Intel"
        return f"macOS {platform.mac_ver()[0]}, {chip}"
    if sys.platform.startswith("win"):
        return f"Windows {platform.release()}"
    try:
        return platform.freedesktop_os_release().get("PRETTY_NAME", "Linux")
    except OSError:
        return "Linux"


def _third_party_notices() -> str:
    """THIRD_PARTY_NOTICES.md: bundled into the app's assets, or at the repository's top
    when run from source."""
    for path in (
        ASSETS / "THIRD_PARTY_NOTICES.md",
        ASSETS.parent.parent / "THIRD_PARTY_NOTICES.md",
    ):
        if path.is_file():
            return path.read_text("utf-8")
    return ""
