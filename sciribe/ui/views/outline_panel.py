"""The left-hand panel: the outline (PLAN.md §2.4, step 11). Like the preview panel on
the right it is minimized to a strip, shown at its normal width or expanded, with the
same buttons; the Word editor draws the outline itself into `body`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Literal

from nicegui import ui

from sciribe.core.text import tx
from sciribe.ui.safe import q
from sciribe.ui.theme import HtmlButton, Text, app_icon

OutlineState = Literal["minimized", "normal", "expanded"]
STATES: tuple[OutlineState, ...] = ("minimized", "normal", "expanded")

# Width of the panel in each state, in px.
WIDTHS: dict[OutlineState, int] = {"minimized": 36, "normal": 260, "expanded": 420}


class OutlinePanel:
    def __init__(self, on_state_change: Callable[[OutlineState], None]) -> None:
        self.state: OutlineState = "minimized"
        self.on_state_change = on_state_change
        with ui.element("div").classes("sc-outline-panel h-full") as self.root:
            with ui.column().classes("sc-panel left w-full h-full gap-0 no-wrap") as self.full:
                with ui.element("div").classes("sc-panel-tabs w-full"):
                    Text("span", tx("outline.outline")).classes("tab on")
                    ui.element("div").classes("grow")
                    # Only the sizes it can change to (the user, P2): normal shows
                    # expand then minimize; expanded shows normal then minimize.
                    self.state_buttons = {
                        state: self._state_button(icon, label, lambda s=state: self.set_state(s))
                        for icon, label, state in (
                            ("arrow_maximize", tx("outline.expand_outline"), "expanded"),
                            ("panel_left", tx("outline.normal_size"), "normal"),
                            ("panel_left_contract", tx("outline.minimize_outline"), "minimized"),
                        )
                    }
                self.body = ui.element("div").classes("sc-outline w-full")
            # Minimized: a strip at the window's left edge; clicking it opens the panel.
            with ui.element("div").classes("sc-strip left") as self.strip:
                with (
                    ui.element("button")
                    .classes("strip-tab")
                    .props(
                        f"type=button "
                        f'aria-label="{q(tx("outline.open_outline"))}" '
                        f'title="{q(tx("outline.open_outline"))}"'
                    )
                    .on("click", lambda: self.set_state("normal"))
                ):
                    ui.html(app_icon("panel_left_expand", 18), sanitize=False).style("display:flex")
                    Text("span", tx("outline.outline")).classes("vertical")
        self._show()

    def _state_button(self, icon: str, label: str, handler: Callable) -> HtmlButton:
        with HtmlButton("", handler, tooltip=label, classes="tb icon").props(
            f'aria-label="{q(label)}"'
        ) as button:
            ui.html(app_icon(icon, 18), sanitize=False).style("display:flex")
        return button

    def toggle(self) -> None:
        """The shortcut: open the panel, or minimize it."""
        self.set_state("normal" if self.state == "minimized" else "minimized")

    def set_state(self, state: OutlineState, *, quiet: bool = False) -> None:
        self.state = state if state in STATES else "minimized"
        self._show()
        if not quiet:
            self.on_state_change(self.state)

    def _show(self) -> None:
        minimized = self.state == "minimized"
        self.root.style(f"width:{WIDTHS[self.state]}px;flex:0 0 {WIDTHS[self.state]}px")
        self.full.visible = not minimized
        self.strip.visible = minimized
        for state, button in self.state_buttons.items():
            button.visible = state != self.state
