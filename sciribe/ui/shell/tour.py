"""The tour (PLAN.md §2.5.3): nine steps on the sample paper, each pointing at one part
of the window with one sentence. Offered once at the first start; Help → Take the tour
runs it again. The overlay dims the window and lights up the part a step is about."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from nicegui import ui

from sciribe.core.document.model import Document, new_document_id
from sciribe.core.fileformat import sciribe_file
from sciribe.core.text import tx
from sciribe.ui.theme import HtmlButton, Text, app_icon

if TYPE_CHECKING:
    from sciribe.ui.shell.main_window import MainWindow

SAMPLE = Path(__file__).parents[2] / "assets" / "sample" / "sample.sciribe"
# The sentence step 3 selects to show the AI toolbar (in tools/sample/main.tex).
SAMPLE_SENTENCE = "Sleep helps the brain make them stronger."
TOUR_HINT = "tour"  # the first-start offer, made once


def sample_paper() -> Document:
    """The tour's sample paper, as a new untitled paper: saved only if the user saves it."""
    document = sciribe_file.read(SAMPLE).document
    document.id = new_document_id()
    return document


@dataclass
class Step:
    text: Callable[[], str]
    target: Callable[[], str]  # a CSS selector; "" for none (the card in the middle)
    prepare: Callable[[], Awaitable[None] | None] = lambda: None
    keep_focus: bool = False  # the editor keeps the focus (the AI toolbar shows)


class Tour:
    def __init__(self, window: MainWindow) -> None:
        self.w = window
        self.at = -1
        self.steps = self._steps()
        ui.on("sciribe_tour", self._event)

    # ------------------------------------------------------------------ the steps
    def _steps(self) -> list[Step]:
        w = self.w

        def by_id(element: Any) -> Callable[[], str]:
            return lambda: f"#{element.html_id}"

        async def word_view() -> None:
            w.panel.show_tab("Preview")
            if w.view != "Word":
                await w._switch_view("Word")

        def preview() -> None:
            w.panel.show_tab("Preview")

        def references() -> None:
            w.panel.show_tab("References")

        return [
            Step(lambda: tx("tour.text"), by_id(w.word_box), word_view),
            Step(lambda: tx("tour.toolbar"), by_id(w.toolbar_box), word_view),
            Step(
                lambda: tx("tour.ai_toolbar"),
                lambda: ".sc-ai-toolbar",
                lambda: w.word.run_method("selectText", SAMPLE_SENTENCE),
                keep_focus=True,
            ),
            Step(lambda: tx("tour.tracked_change"), lambda: ".sc-change-buttons", word_view),
            Step(
                lambda: tx("tour.preview", name=w.docs.template.name),
                by_id(w.panel.full),
                preview,
            ),
            Step(lambda: tx("tour.template"), by_id(w.template_change), preview),
            Step(lambda: tx("tour.references"), by_id(w.panel.full), references),
            Step(lambda: tx("tour.word_or_latex"), by_id(w.view_switch), preview),
            Step(lambda: tx("tour.help"), by_id(w.help_button), preview),
        ]

    # ------------------------------------------------------------------ running
    async def start(self) -> None:
        """Open the sample paper, then show the first step. The sample opens here if
        this window holds an untouched new paper; else a new window opens with it and
        runs the tour there."""
        with self.w.root:  # run as a task: the window's elements are its context
            await self._start()

    async def _start(self) -> None:
        w = self.w
        await w._sync_editors()
        if not w.docs.is_untouched and not self._on_sample():
            session = w.windows.open(sample_paper())
            session.start_tour = True
            session.tour_from = w.session.id  # where to go back to when it ends
            return
        if not self._on_sample():
            await w._show_document(sample_paper())
            await w.files.replaced()
        await self.go(0)

    def _on_sample(self) -> bool:
        """This window shows the sample paper, unsaved (Take the tour again on it)."""
        doc = self.w.docs
        return doc.path is None and doc.title == sample_paper_title()

    async def go(self, index: int) -> None:
        with self.w.root:
            await self._go(index)

    async def _go(self, index: int) -> None:
        self.at = index
        step = self.steps[index]
        prepared = step.prepare()
        if prepared is not None:
            await prepared
        last = index == len(self.steps) - 1
        shown = {
            "target": step.target(),
            "text": step.text(),
            "count": tx("tour.step_of", n=index + 1, total=len(self.steps)),
            "back": tx("common.back") if index else "",
            "next": tx("common.done") if last else tx("common.next"),
            "skip": "" if last else tx("tour.skip"),
            "keepFocus": step.keep_focus,
            "above": step.keep_focus,
        }
        ui.run_javascript(f"window.sciribeTour?.show({json.dumps(shown)})")

    async def _event(self, e: Any) -> None:
        if self.at < 0:
            return
        action = e.args
        if action == "next" and self.at < len(self.steps) - 1:
            await self.go(self.at + 1)
        elif action == "back" and self.at > 0:
            await self.go(self.at - 1)
        elif action in ("next", "skip"):
            await self.stop()

    async def stop(self) -> None:
        """The tour ends (Done, Skip or Esc): the overlay goes and the sample paper
        closes. A window that opened for the tour closes, back to the window it was
        started from; else this window gets an empty new paper again. Then a card says
        where to find the tour and the user guide."""
        w = self.w
        self.at = -1
        ui.run_javascript("window.sciribeTour?.hide()")
        w.panel.show_tab("Preview")
        origin = w.windows.sessions.get(w.session.tour_from)
        # The sample's edits are dropped: no recovery copy is kept of it.
        w.files.discarded = True
        w.recovery.discard(w.docs.document.id)
        if w.session.tour_from:
            w.session.tour_from = ""
            if w.windows.host is None:  # a browser tab the tour opened
                ui.run_javascript("window.close()")
            w.windows.close(w.session.id)
            if origin is not None and origin.page is not None:
                if w.windows.host is not None:
                    w.windows.focus(origin)
                with origin.page.root:
                    origin.page.tour.ended()
                return
        else:
            await w._show_document(w.docs.new_document())
            await w.files.replaced()
            w.files.discarded = False
        self.ended()

    def ended(self) -> None:
        with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:440px"):
            ui.label(tx("tour.again"))
            with ui.row().classes("w-full justify-end gap-2 items-center"):

                def guide() -> None:
                    dialog.close()
                    self.w._guide()

                HtmlButton(tx("tour.open_the_user_guide"), guide, classes="btn")
                HtmlButton(tx("common.close"), dialog.close, classes="pri")
        dialog.on("hide", dialog.delete)
        dialog.open()


def sample_paper_title() -> str:
    from sciribe.core.fileformat.sciribe_file import document_title

    return document_title(sciribe_file.read(SAMPLE).document)


def offer(on_take: Callable[[], Any]) -> None:
    """The first-start card: take the tour now, or not now. Asked once."""

    def take() -> None:
        dialog.close()
        on_take()

    with ui.dialog() as dialog, ui.card().classes("p-6 gap-3").style("max-width:440px"):
        with ui.row().classes("items-center gap-2 no-wrap"):
            ui.html(app_icon("map", 22), sanitize=False)
            Text("h2", tx("tour.take_a_short_tour")).style(
                "margin:0;font-size:18px;font-weight:600"
            )
        ui.label(tx("tour.offer"))
        ui.label(tx("tour.later")).classes("text-sm").style("color:var(--sc-muted)")
        with ui.row().classes("w-full justify-end gap-2 items-center"):
            HtmlButton(tx("tour.not_now"), dialog.close, classes="btn")
            HtmlButton(tx("menu.help.tour"), take, classes="pri")
    dialog.on("hide", dialog.delete)
    dialog.open()


# ---------------------------------------------------------------------- the overlay
CSS = """
.sc-tour-hole {
  position: fixed; z-index: 2900; pointer-events: none; border-radius: 10px;
  box-shadow: 0 0 0 9999px rgba(15, 23, 42, 0.55), 0 0 0 3px var(--sc-accent) inset;
  transition: top .2s, left .2s, width .2s, height .2s;
}
.sc-tour-card {
  position: fixed; z-index: 3100; width: 320px; max-width: calc(100vw - 24px);
  background: #fff; border-radius: 12px; padding: 16px 16px 12px;
  box-shadow: 0 16px 40px rgba(15, 23, 42, 0.28);
  font: 14px/1.45 Inter, system-ui, sans-serif; color: #1d2433;
}
.sc-tour-count { font-size: 12px; color: #667085; margin-bottom: 4px; }
.sc-tour-text { margin: 0 0 12px; }
.sc-tour-row { display: flex; align-items: center; gap: 8px; }
.sc-tour-row .grow { flex: 1; }
.sc-tour-card button {
  font: inherit; font-size: 13px; border-radius: 8px; padding: 5px 12px; cursor: pointer;
  border: 1px solid #d3d9e4; background: #fff; color: #1d2433;
}
.sc-tour-card button.pri {
  background: var(--sc-accent); border-color: var(--sc-accent); color: #fff;
}
.sc-tour-card button.link { border: 0; padding: 5px 4px; color: #475467; background: none; }
.sc-tour-card button:focus-visible { outline: 2px solid var(--sc-accent); outline-offset: 2px; }
"""

SCRIPT = """
<script>
(() => {
  let hole = null, card = null, timer = null, current = null;
  const send = (action) => window.emitEvent && emitEvent("sciribe_tour", action);
  const button = (label, cls, action) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = cls; b.textContent = label;
    b.addEventListener("mousedown", (e) => { if (current?.keepFocus) e.preventDefault(); });
    b.addEventListener("click", () => send(action));
    return b;
  };
  const visible = (el) => {
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 ? r : null;
  };
  const place = () => {
    if (!current) return;
    // The first one shown (each view has its own AI toolbar).
    const all = current.target ? [...document.querySelectorAll(current.target)] : [];
    const el = all.find(visible) || null;
    let r = visible(el);
    if (r && (r.bottom < 0 || r.top > innerHeight)) {
      el.scrollIntoView({ block: "center" });
      r = visible(el);
    }
    const pad = 6;
    if (r) {
      const top = Math.max(4, r.top - pad), left = Math.max(4, r.left - pad);
      const bottom = Math.min(innerHeight - 4, r.bottom + pad);
      const right = Math.min(innerWidth - 4, r.right + pad);
      Object.assign(hole.style, { top: top + "px", left: left + "px",
        width: right - left + "px", height: bottom - top + "px" });
      const w = card.offsetWidth, h = card.offsetHeight, gap = 12;
      // Below the part, else above; above first when asked (the AI toolbar's step:
      // the selected text is below it).
      let y = current.above && top - gap - h >= 8 ? top - gap - h : bottom + gap;
      if (y + h > innerHeight - 8) y = top - gap - h;
      if (y < 8) y = Math.min(innerHeight - h - 8, Math.max(8, top + 16));
      let x = Math.min(Math.max(8, left), innerWidth - w - 8);
      if (y < bottom && y + h > top) {  // no room above or below: beside it
        x = right + gap + w < innerWidth ? right + gap : Math.max(8, left - gap - w);
      }
      card.style.top = y + "px"; card.style.left = x + "px";
    } else {
      Object.assign(hole.style, { top: "50%", left: "50%", width: "0px", height: "0px" });
      card.style.top = (innerHeight - card.offsetHeight) / 2 + "px";
      card.style.left = (innerWidth - card.offsetWidth) / 2 + "px";
    }
  };
  const keys = (e) => {
    if (!current) return;
    const action = { Escape: "skip", ArrowRight: "next", ArrowLeft: "back" }[e.key];
    if (!action || (action === "back" && !current.back)) return;
    e.preventDefault(); e.stopPropagation();
    send(action === "skip" && !current.skip ? "next" : action);
  };
  window.sciribeTour = {
    show(step) {
      if (!hole) {
        hole = Object.assign(document.createElement("div"), { className: "sc-tour-hole" });
        card = Object.assign(document.createElement("div"), { className: "sc-tour-card" });
        card.setAttribute("role", "dialog");
        document.body.append(hole, card);
        window.addEventListener("keydown", keys, true);
        window.addEventListener("resize", place);
        timer = setInterval(place, 250);
      }
      current = step;
      card.replaceChildren();
      card.append(Object.assign(document.createElement("div"),
        { className: "sc-tour-count", textContent: step.count }));
      card.append(Object.assign(document.createElement("p"),
        { className: "sc-tour-text", textContent: step.text }));
      const row = Object.assign(document.createElement("div"), { className: "sc-tour-row" });
      if (step.skip) row.append(button(step.skip, "link", "skip"));
      row.append(Object.assign(document.createElement("span"), { className: "grow" }));
      if (step.back) row.append(button(step.back, "", "back"));
      const next = button(step.next, "pri", "next");
      row.append(next);
      card.append(row);
      card.setAttribute("aria-label", step.count);
      if (!step.keepFocus) {
        document.activeElement?.blur?.();
        next.focus({ preventScroll: true });
      }
      place();
      setTimeout(place, 60);
    },
    hide() {
      current = null;
      clearInterval(timer);
      window.removeEventListener("keydown", keys, true);
      window.removeEventListener("resize", place);
      hole?.remove(); card?.remove();
      hole = card = timer = null;
    },
  };
})();
</script>
"""


def install() -> None:
    """Call once per page."""
    ui.add_css(CSS)
    ui.add_head_html(SCRIPT)
