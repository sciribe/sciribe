"""The right-hand panel: tabs (Preview, AI, References, Assets, History) and the PDF preview
in its four states (PLAN.md §2.3), styled like the mockup."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from nicegui import ui
from nicegui.elements.mixins.text_element import TextElement

from sciribe.core.latex.problems import warning_text
from sciribe.core.text import tx
from sciribe.services.preview import PreviewService, PreviewState
from sciribe.ui.components.elements import PdfViewer
from sciribe.ui.safe import q
from sciribe.ui.theme import HtmlButton, Text, app_icon

log = logging.getLogger(__name__)

# A checkbox's change event, sent with whether it is now checked.
CHECKED = "(e) => emit(e.target.checked)"

PanelState = Literal["normal", "minimized", "expanded", "popout"]

# Width of the panel as a percentage of the window, for each state.
WIDTHS: dict[PanelState, float] = {"normal": 36, "expanded": 74, "minimized": 3, "popout": 3}
LIMITS = (18, 80)  # how far the divider can be dragged, in % of the window's width

LIT = tx("preview.lit_review")


def _label(tab: str) -> str:
    """A tab's shown name; the English name is its id."""
    return tx(f"panel.{tab.lower().replace(' ', '_')}")


TABS = [
    (tx("preview.preview"), None),
    (tx("preview.ai"), None),
    (
        tx("preview.references"),
        None,
    ),  # the paper's references (PLAN.md §3; Manage references, step 3)
    (
        tx("preview.lit_review"),
        None,
    ),  # Literature review's cards (step 9b), only while one is going
    (tx("preview.assets"), None),  # the paper's numbered blocks (PLAN.md §12 Phase 5 step 5)
    (tx("preview.history"), None),  # the AI history (PLAN.md §2.4)
]


@dataclass
class Action:
    """A button on a problem line: its label, what it does, and why it is greyed."""

    label: str
    run: Callable[[], Any]
    off: str = ""  # the reason it is greyed; "" when it can be used
    primary: bool = False


@dataclass
class ProblemLine:
    """One sentence about what went wrong and its ways out (Phase 9 step 9a)."""

    text: str
    actions: list[Action] = field(default_factory=list)


NO_PAPER = tx("preview.nothing_to_export_yet_write")


def status_text(state: PreviewState) -> str:
    match state.status:
        case "waiting" | "compiling":
            return "updating…"
        case "empty":
            return tx("preview.nothing_to_show_yet")
        case "error":
            return tx("preview.could_not_update")
        case "ok":
            done = (
                f"updated in {state.last_seconds:.1f} s"
                if state.last_seconds
                else tx("preview.up_to_date")
            )
            left = len(state.problem.left_out) if state.problem else 0
            if left:
                done += tx("preview.block_left_out", left=left, n=left)
            return done
    return ""


class PdfPanel:
    """Lives in the right-hand side of the main window's splitter."""

    def __init__(
        self,
        preview: PreviewService,
        splitter: ui.splitter,
        *,
        template_name: str,
        strip_label: str,
        on_state_change: Callable[[PanelState], None],
        on_popout: Callable[[], None],
        on_pages: Callable[[int], None],
        pdf_url: Callable[[int], str],
        on_show_pending: Callable[[bool], Any],
        on_change_click: Callable[[str], Any],
    ) -> None:
        self.preview = preview
        self.pdf_url = pdf_url  # the address of a preview PDF, by version
        self.splitter = splitter
        self.state: PanelState = "normal"
        self.on_state_change = on_state_change
        self.on_popout = on_popout
        self.show_error_dot = False
        self.template_name = template_name
        self.strip_label = strip_label
        self.tab = "Preview"
        self.tabs: dict[str, HtmlButton] = {}
        self.popped = False  # the preview is in its own window while the panel shows AI
        # What a problem says and its ways out, from the window that knows the paper
        # (Phase 9 step 9a); None says it generically.
        self.explain: Callable[[PreviewState], list[ProblemLine]] | None = None
        self.export_pdf: Callable[[], Any] = lambda: None  # Export PDF (Phase 10)
        self.on_paper: Callable[[bool], Any] = lambda has: None  # File → Export follows
        self.on_tab: Callable[[str], Any] = lambda name: None  # a tab shown
        # Cmd/Ctrl+click on the preview (step 9e): (page, x, y) in PDF points.
        self.sync_click: Callable[[int, float, float], Any] = lambda page, x, y: None
        self.details_open = False
        self.details_size = "normal"  # normal, tall or folded
        self.warnings_open = False

        with ui.column().classes("sc-panel w-full h-full gap-0 no-wrap") as self.full:
            with ui.element("div").classes("sc-panel-tabs w-full"):
                # The sizes it can change to, before the tabs (the user, P2): normal
                # shows minimize and expand; expanded shows minimize, normal and its
                # own window. Minimized is the strip, with its own button.
                self.state_buttons = {
                    "minimized": self._state_button(
                        "panel_right_contract",
                        tx("preview.minimize_preview"),
                        lambda: self.set_state("minimized"),
                    ),
                    "normal": self._state_button(
                        "panel_right", tx("preview.normal_size"), lambda: self.set_state("normal")
                    ),
                    "expanded": self._state_button(
                        "arrow_maximize",
                        tx("preview.expand_preview"),
                        lambda: self.set_state("expanded"),
                    ),
                    "popout": self._state_button(
                        "open", tx("preview.open_in_its_own_window"), on_popout
                    ),
                }
                ui.element("span").classes("vsep")
                for name, soon in TABS:
                    if name == LIT:  # shown only while a review is going (2026-12-28)
                        self.tabs[name] = HtmlButton(
                            _label(name), lambda: self.show_tab(LIT), classes="tab"
                        ).props(f'title="{q(tx("preview.literature_review"))}"')
                        self.tabs[name].visible = False
                        continue
                    self.tabs[name] = HtmlButton(
                        _label(name),
                        None if soon else (lambda n=name: self.show_tab(n)),
                        classes="tab",
                        soon=soon,
                    )
                self.tabs["Preview"].classes("on")
                self.show_state_buttons()
            # The Preview tab's content; the AI tab's is beside it (PLAN.md §2.3, §2.4).
            with (
                ui.column()
                .classes("w-full grow gap-0 no-wrap")
                .style("min-height:0") as self.preview_area
            ):
                with (
                    ui.row()
                    .classes("w-full items-center justify-between px-4 pt-3 pb-1 text-xs no-wrap")
                    .style("color: var(--sc-muted)")
                ):
                    self.status = ui.label("")
                    ui.element("div").classes("grow")
                    # Export PDF (Phase 10): the same as File → Export… with PDF.
                    with HtmlButton(
                        "",
                        lambda: self.export_pdf(),
                        tooltip=tx("preview.export_pdf"),
                        classes="tb link",
                    ).classes("flex items-center mr-3 shrink-0") as self.export_button:
                        ui.html(app_icon("document_pdf", 16), sanitize=False).style("display:flex")
                    # Never squeezed: the status line wraps instead.
                    with ui.element("label").classes(
                        "flex items-center gap-1 cursor-pointer no-wrap whitespace-nowrap shrink-0"
                    ):
                        self.pending_box = ui.element("input").props('type="checkbox" checked')

                        def pending_changed(e: Any) -> None:
                            # Kept in the element's props, so a redraw doesn't undo the click.
                            self.pending_box._props["checked"] = bool(e.args)
                            on_show_pending(bool(e.args))

                        self.pending_box.on("change", pending_changed, js_handler=CHECKED)
                        Text("span", tx("preview.show_pending_changes"))
                # A one-time note about the template's layout (PLAN.md §2.3, signal 2).
                self.note_box = ui.element("div").classes("sc-layout-note")
                self.note_box.visible = False
                self.error_box = (
                    ui.column()
                    .classes("mx-4 my-1 gap-1 p-3 text-sm rounded-lg")
                    .style("background:#fbeceb;border:1px solid #e3b0ab;color:#7c1d14")
                )
                self.error_box.visible = False
                # Quiet hints (step 9f): one grey line, a click lists them.
                self.warnings_line = (
                    HtmlButton("", self._toggle_warnings, classes="tb link sc-warnings")
                    .classes("mx-4 text-xs text-left")
                    .style("color:var(--sc-muted)")
                )
                self.warnings_line.visible = False
                self.warnings_list = (
                    ui.column().classes("mx-4 mb-1 gap-0 text-xs").style("color:var(--sc-muted)")
                )
                self.warnings_list.visible = False
                self.empty_note = (
                    ui.label(tx("preview.start_writing_the_preview_appears"))
                    .classes("w-full text-center text-sm pt-10")
                    .style("color: var(--sc-muted)")
                )
                self.empty_note.visible = False
                self.viewer = PdfViewer(
                    on_render_error=self._render_failed,
                    on_rendered=on_pages,
                    on_change_click=on_change_click,
                    on_sync_click=lambda page, x, y: self.sync_click(page, x, y),
                )
                self.viewer.classes("w-full grow").style("min-height:0; background:#f7f8fa")
                # The compile log (step 9b): opened only from Details; taller, folded
                # to its bar, or closed.
                with (
                    ui.column()
                    .classes("w-full gap-0 no-wrap sc-details")
                    .style("border-top:1px solid var(--sc-line,#d9dce1);background:#fff")
                ) as self.details:
                    with ui.row().classes("w-full items-center px-3 py-1 gap-1 no-wrap text-xs"):
                        Text("strong", tx("preview.compile_log")).classes("grow")
                        self.details_tall = HtmlButton(
                            tx("preview.taller"),
                            lambda: self._size_details("tall"),
                            classes="tb link",
                        )
                        self.details_fold = HtmlButton(
                            tx("preview.fold"),
                            lambda: self._size_details("folded"),
                            classes="tb link",
                        )
                        HtmlButton(tx("common.close"), self._close_details, classes="tb link")
                    self.details_text = (
                        TextElement(tag="pre", text="")
                        .classes("w-full m-0 px-3 pb-2 text-xs")
                        .style(
                            "overflow:auto;white-space:pre-wrap;height:180px;"
                            "font-family:ui-monospace,Menlo,monospace"
                        )
                    )
                self.details.visible = False
            self.away_note = (
                ui.label(tx("preview.the_preview_is_open_in"))
                .classes("w-full text-center text-sm pt-10")
                .style("color: var(--sc-muted)")
            )
            self.away_note.visible = False
            self.ai_area = ui.column().classes("sc-ai-panel w-full grow gap-0 no-wrap")
            self.ai_area.visible = False
            self.history_area = ui.column().classes("sc-ai-panel w-full grow gap-0 no-wrap")
            self.history_area.visible = False
            self.references_area = ui.column().classes("sc-ai-panel w-full grow gap-0 no-wrap")
            self.references_area.visible = False
            self.review_area = ui.column().classes("sc-ai-panel w-full grow gap-0 no-wrap")
            self.review_area.visible = False
            # The Assets tab: its list is drawn in the browser, from the Word view's
            # document (step 5a).
            self.assets_area = (
                ui.column().classes("w-full grow gap-0 no-wrap").style("min-height:0")
            )
            with self.assets_area:
                ui.element("div").classes("sc-assets-host w-full")
            self.assets_area.visible = False

        # Minimized: a strip with the panel's tabs, read top to bottom. Clicking
        # one opens the panel on it (PLAN.md §2.3, decision log 2026-12-13).
        with ui.element("div").classes("sc-strip") as self.strip:
            with (
                ui.element("button")
                .classes("strip-tab")
                .props(
                    f"type=button "
                    f'aria-label="{q(tx("preview.open_preview"))}" '
                    f'title="{q(tx("preview.open_preview"))}"'
                )
                .on("click", lambda: self.set_state("normal"))
            ):
                ui.html(app_icon("panel_right_expand", 18), sanitize=False).style("display:flex")
                self.dot = (
                    ui.element("span")
                    .classes("rounded-full")
                    .style("width:9px;height:9px;background:#c0392b")
                )
                self.dot.visible = False
                self.strip_text = Text(
                    "span", tx("preview.strip", strip_label=strip_label)
                ).classes("vertical")
            # Each tab is an upright button with its label turned, so that all the
            # labels share one centre line with the Preview tab's.
            for name, soon in TABS[1:]:
                handler = None if soon else (lambda n=name: self.show_tab(n))
                with HtmlButton("", handler, classes="strip-tab", soon=soon).props(
                    f'aria-label="{q(_label(name))}"'
                ) as strip_button:
                    Text("span", _label(name)).classes("vertical")
                if name == LIT:
                    self.lit_strip = strip_button
                    strip_button.visible = False
        self.strip.visible = False

        self._unsubscribe = preview.subscribe(self.update)
        self.update(preview.state)

    def show_note(
        self,
        text: str,
        on_show_me: Callable[[], Any],
        on_got_it: Callable[[], Any],
        on_never: Callable[[], Any],
    ) -> None:
        """The layout note above the preview: [Show me] [Got it], and Don't show again."""

        def then(handler: Callable[[], Any]) -> Callable[[], Any]:
            def run() -> Any:
                self.hide_note()
                return handler()

            return run

        self.note_box.clear()
        with self.note_box:
            ui.label(text).classes("sc-layout-note-text")
            with ui.element("div").classes("sc-layout-note-bar"):
                HtmlButton(
                    tx("preview.don_t_show_again"), then(on_never), classes="tb link sc-note-never"
                )
                ui.element("span").classes("grow")
                HtmlButton(tx("preview.show_me"), then(on_show_me), classes="btn")
                HtmlButton(tx("preview.got_it"), then(on_got_it), classes="pri")
        self.note_box.visible = True

    def hide_note(self) -> None:
        self.note_box.visible = False

    def _state_button(self, icon: str, label: str, handler: Callable) -> HtmlButton:
        with HtmlButton("", handler, tooltip=label, classes="tb icon").props(
            f'aria-label="{q(label)}"'
        ) as button:
            ui.html(app_icon(icon, 18), sanitize=False).style("display:flex")
        return button

    SHOWN = {
        "normal": ("minimized", "expanded"),
        "expanded": ("minimized", "normal", "popout"),
    }

    def show_state_buttons(self) -> None:
        """Only the size buttons that change the panel's state."""
        shown = self.SHOWN.get(self.state, ())
        for state, button in self.state_buttons.items():
            button.visible = state in shown

    def show_tab(self, name: str) -> None:
        """Show a tab, opening the panel if it is minimized. With the preview in its own
        window the panel opens beside it for the AI tab; the preview stays there."""
        if self.state in ("minimized", "popout"):
            self.popped = self.popped or self.state == "popout"
            self.set_state("normal")
        self.tab = name
        for tab_name, button in self.tabs.items():
            button.classes(
                add="on" if tab_name == name else None, remove=None if tab_name == name else "on"
            )
        self.ai_area.visible = name == "AI"
        self.history_area.visible = name == "History"
        self.references_area.visible = name == "References"
        self.review_area.visible = name == LIT
        self.assets_area.visible = name == "Assets"
        if name == "Assets":
            ui.run_javascript("setTimeout(() => window.sciribeAssetsRefresh?.(), 0)")
        self.preview_area.visible = name == "Preview" and not self.popped
        self.away_note.visible = name == "Preview" and self.popped
        self.on_tab(name)

    def show_lit(self, shown: bool, open_it: bool = False) -> None:
        """The Lit review tab shown or hidden (decided 2026-12-28); hidden while open,
        the Preview tab takes its place."""
        self.tabs[LIT].visible = shown
        self.lit_strip.visible = shown
        if shown and open_it:
            self.show_tab(LIT)
        elif not shown and self.tab == LIT:
            self.show_tab("Preview")

    def preview_back(self) -> None:
        """The preview's own window closed: it shows here again."""
        self.popped = False
        self.show_tab(self.tab)

    def toggle(self) -> None:
        """The toolbar's Preview button: show or hide the panel."""
        self.set_state("normal" if self.state in ("minimized", "popout") else "minimized")

    def set_state(self, state: PanelState) -> None:
        previous = self.state
        self.state = state
        collapsed = state in ("minimized", "popout")
        # The divider can be dragged only while the panel is shown, within LIMITS; the
        # strip of a minimized panel has its own buttons.
        self.splitter.props["limits"] = [0, 100] if collapsed else list(LIMITS)
        self.splitter.props(
            add="disable" if collapsed else None, remove=None if collapsed else "disable"
        )
        self.splitter.value = WIDTHS[state]
        self.full.visible = not collapsed
        self.strip.visible = collapsed
        where = tx("preview.own_window") if state == "popout" else ""
        self.strip_text.text = tx("preview.strip_at", strip_label=self.strip_label, where=where)
        self.show_state_buttons()
        if not collapsed and previous != state:
            # Redraw at the new width once the splitter has moved.
            ui.timer(0.35, self.viewer.refresh, once=True)
        self.on_state_change(state)

    def _show_export(self, has_paper: bool) -> None:
        """No paper yet, nothing to export: Export PDF greyed (and File → Export)."""
        if has_paper:
            self.export_button.props(remove="disabled")
            self.export_button.props(f'title="{q(tx("preview.export_pdf"))}"')
        else:
            self.export_button.props(f'disabled title="{q(NO_PAPER)}"')
        self.on_paper(has_paper)

    def update(self, state: PreviewState) -> None:
        self.status.text = f"{self.template_name} · {status_text(state)}"
        if state.status == "ok" and state.pdf:
            self.viewer.show_pdf(self.pdf_url(state.version))
        if state.status == "empty":
            self.viewer.show_pdf("")
        self.empty_note.visible = state.status == "empty"
        self._show_export(state.status != "empty")
        self._show_problem(state)
        found = state.warnings if state.status == "ok" else {}
        self.warnings_line.visible = bool(found)
        if found:
            self.warnings_line.text = warning_text(found) + (" ▾" if self.warnings_open else " ▸")
            self.warnings_list.clear()
            with self.warnings_list:
                for key in found.get("citations", []):
                    ui.label(tx("preview.not_in_the_references", key=key))
                for key in found.get("references", []):
                    ui.label(tx("preview.no_figure_table_section_or", key=key))
        self.warnings_list.visible = bool(found) and self.warnings_open
        if self.details_open:
            self._fill_details(state)
        self.dot.visible = self.show_error_dot and state.status == "error"

    def _show_problem(self, state: PreviewState) -> None:
        """The problem lines (step 9a): what went wrong, its ways out, and Details."""
        self.error_box.clear()
        problem = state.problem
        shown = problem is not None and state.status in ("ok", "error")
        self.error_box.visible = shown
        if not shown:
            return
        lines = self.explain(state) if self.explain else []
        if not lines:
            lines = [ProblemLine(tx("preview.the_preview_couldn_t_be"))]
        with self.error_box:
            for line in lines:
                with ui.row().classes("w-full items-center gap-2"):
                    ui.label(line.text).classes("grow")
                    for action in line.actions:
                        button = HtmlButton(
                            action.label,
                            None if action.off else action.run,
                            classes="pri" if action.primary else "btn",
                        )
                        if action.off:
                            button.props(f'disabled title="{q(action.off)}"')
            with ui.row().classes("w-full items-center gap-2 text-xs"):
                if state.status == "error":
                    ui.label(tx("preview.the_last_good_preview_is")).classes("grow")
                else:
                    ui.element("span").classes("grow")
                if state.log:
                    HtmlButton(tx("preview.details"), self.open_details, classes="tb link")

    def _toggle_warnings(self) -> None:
        self.warnings_open = not self.warnings_open
        self.update(self.preview.state)

    def open_details(self) -> None:
        self.details_open = True
        self.details_size = "normal"
        self._fill_details(self.preview.state)

    def _fill_details(self, state: PreviewState) -> None:
        self.details.visible = True
        self.details_text.text = state.log or tx("preview.no_log")
        self._size_details(self.details_size)

    def _size_details(self, size: str) -> None:
        if size == self.details_size and size != "normal" and self.details.visible:
            size = "normal"  # a second click on Taller or Fold goes back
        self.details_size = size
        height = {"normal": "180px", "tall": "60vh", "folded": "0"}[size]
        self.details_text.style(f"height:{height}")
        self.details_text.visible = size != "folded"
        self.details_tall.text = tx("preview.normal") if size == "tall" else tx("preview.taller")
        self.details_fold.text = tx("common.open") if size == "folded" else tx("preview.fold")

    def _close_details(self) -> None:
        self.details_open = False
        self.details.visible = False

    def _render_failed(self, message: str) -> None:
        log.error("PDF preview could not be drawn: %s", message)
        self.error_box.clear()
        self.error_box.visible = True
        with self.error_box:
            ui.label(tx("preview.the_pdf_was_made_but", message=message))

    def close(self) -> None:
        self._unsubscribe()
