"""Look and feel from the mockup (mockup/Main.dc.html): colours, fonts, buttons, menus.

The fonts are served from the built components (dist/fonts), never from the web.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from contextvars import ContextVar
from functools import cache
from pathlib import Path
from typing import Any

from nicegui import app, ui
from nicegui.elements.mixins.text_element import TextElement

from sciribe.core.text import LANGUAGE, texts, tx
from sciribe.services.statistics import STATS
from sciribe.ui.components import DIST

STATIC_URL = "/sciribe-static"
ASSETS_URL = "/sciribe-assets"  # the logo and the paper fonts (sciribe/assets)
ASSETS = Path(__file__).parent.parent / "assets"

ACCENT = "#2453c4"
INK = "#1d2433"
MUTED = "#5b6475"

CSS = Path(__file__).with_name("theme.css")
ICON_DIR = Path(__file__).with_name("icons")


@cache
def app_icon(name: str, size: int = 16) -> str:
    """One of the app's icons (sciribe/ui/icons: Fluent UI System Icons, 20 px regular,
    PLAN.md §2.11) as inline SVG in the current text colour."""
    svg = (ICON_DIR / f"{name}.svg").read_text("utf-8").strip()
    return svg.replace(
        "<svg ", f'<svg width="{size}" height="{size}" aria-hidden="true" focusable="false" ', 1
    )


def setup_static_files() -> None:
    """Call once at start-up."""
    app.add_static_files(STATIC_URL, DIST)
    app.add_static_files(ASSETS_URL, ASSETS)
    app.config.vue_config_script += _quasar_icons_script()


# Quasar draws a few icons itself (the expansion arrow, a drop-down's arrow, message
# icons) from Google's Material icons; these are mapped to ours (PLAN.md §2.11).
QUASAR_ICONS = {
    "keyboard_arrow_down": "chevron_down",
    "arrow_drop_down": "chevron_down",
    "close": "dismiss",
    "cancel": "dismiss_circle",
    "check_circle": "checkmark_circle",
    "warning": "error_circle",
    "priority_high": "warning",
    "info": "info",
}


def _quasar_icons_script() -> str:
    """Set Quasar's iconMapFn to draw our icons, as SVG paths ("d|viewBox")."""
    paths = {}
    for quasar_name, ours in QUASAR_ICONS.items():
        svg = (ICON_DIR / f"{ours}.svg").read_text("utf-8")
        d = "&&".join(re.findall(r'<path d="([^"]+)"', svg))
        paths[quasar_name] = f"{d}|0 0 20 20"
    return (
        f"\nconst sciribeIcons = {json.dumps(paths)};"
        "\napp.config.globalProperties.$q.iconMapFn = (name) =>"
        " sciribeIcons[name] ? { icon: sciribeIcons[name] } : undefined;\n"
    )


# Names for screen readers that Quasar's parts don't give (found by an axe scan): the
# page's language, each dialog by its title, each setting's control by its row's title;
# Quasar's loading bar hidden from them.
A11Y_SCRIPT = """
<script>
(() => {
  document.documentElement.lang = "LANG";
  let n = 0, queued = false;
  const CONTROLS = '[role="switch"], input, textarea, select, [role="combobox"]';
  const named = (el) => el.hasAttribute("aria-label") || el.hasAttribute("aria-labelledby");
  const fix = () => {
    queued = false;
    for (const d of document.querySelectorAll('[role="dialog"]')) {
      if (named(d)) continue;
      const h = d.querySelector("h1, h2, h3, .sc-set-title, .sc-dialog-title");
      if (h && h.textContent.trim()) d.setAttribute("aria-label", h.textContent.trim());
    }
    for (const row of document.querySelectorAll(".sc-set-row")) {
      const title = row.querySelector(".sc-set-title");
      if (!title) continue;
      if (!title.id) title.id = "sc-set-title-" + ++n;
      const controls = row.querySelectorAll(CONTROLS);
      for (const c of controls) if (!named(c)) c.setAttribute("aria-labelledby", title.id);
    }
    document.getElementById("q-loading-bar")?.setAttribute("aria-hidden", "true");
  };
  new MutationObserver(() => {
    if (!queued) { queued = true; requestAnimationFrame(fix); }
  }).observe(document.documentElement, { childList: true, subtree: true });
})();
</script>
"""


def install() -> None:
    """Call once per page."""
    ui.add_head_html(f'<link rel="stylesheet" href="{STATIC_URL}/fonts/fonts.css">')
    ui.add_css(CSS)
    ui.add_head_html(f"<script>window.SCIRIBE_TEXT = {_editor_texts()};</script>")
    ui.add_head_html(A11Y_SCRIPT.replace("LANG", LANGUAGE))


def _editor_texts() -> str:
    """The texts the editor's JavaScript shows (src/text.js), as a script-safe JSON object."""
    shown = {
        k: v for k, v in texts().items() if k.startswith(("editor.", "common.", "keys.", "dates."))
    }
    return json.dumps(shown, ensure_ascii=False).replace("</", "<\\/")


class HtmlButton(TextElement):
    """A plain <button>, styled by our CSS rather than Quasar's."""

    def __init__(
        self,
        text: str,
        on_click: Callable[[], Any] | None = None,
        *,
        classes: str = "tb",
        tooltip: str | None = None,
        soon: str | None = None,
    ) -> None:
        super().__init__(tag="button", text=text)
        self.classes(classes)
        self._props["type"] = "button"
        if soon:
            # Not built yet: greyed out, with a note saying when it comes.
            self.classes("soon")
            self._props["aria-disabled"] = "true"
            self._props["title"] = soon
        else:
            if tooltip:
                self._props["title"] = tooltip
            if on_click:
                self.on("click", lambda: on_click())


class IconButton(ui.element):
    """A toolbar button showing one of the app's icons (PLAN.md §2.11), with its label
    as tooltip and for screen readers."""

    def __init__(
        self,
        icon: str,
        label: str,
        on_click: Callable[[], Any] | None = None,
        *,
        soon: str | None = None,
    ) -> None:
        super().__init__("button")
        self.classes("tb icon")
        self._props["type"] = "button"
        self._props["aria-label"] = label
        self._props["title"] = f"{label} · {soon}" if soon else label
        if soon:
            self.classes("soon")
            self._props["aria-disabled"] = "true"
        elif on_click:
            self.on("click", lambda: on_click())
        with self:
            self.icon = ui.html(app_icon(icon, 20), sanitize=False).classes("sc-tb-icon")


# While the menu bar is built, the command palette collects its entries (palette.py):
# called with (item, label, on_click, soon) for each menu_item.
MENU_COLLECTOR: ContextVar[Callable[..., None] | None] = ContextVar("menu_collector", default=None)


def menu_item(
    label: str,
    on_click: Callable[[], Any] | None = None,
    *,
    soon: str | None = None,
    checked: bool | None = None,
    keys: str = "",
    icon: str | None = None,
):
    """A menu entry. Entries not built yet are greyed out, with the phase on the right.
    With `checked`, the entry has a check-mark column (✓ when True). `keys`: its
    shortcut, shown on the right (`item.keys_label`, to change it later). `icon`: the
    name of one of the app's icons; "" keeps the icon column empty, so that the labels
    of a menu with icons line up; None (choice lists) has no icon column."""

    def run() -> Any:
        STATS.count(getattr(item, "feature", ""))  # anonymous, opt-in (P5c)
        return on_click()  # type: ignore[misc]

    handler = run if on_click and not soon else None
    with ui.menu_item(on_click=handler) as item:
        with ui.row().classes("w-full items-center no-wrap gap-6"):
            if checked is not None:
                mark = app_icon("checkmark") if checked else ""
                ui.html(mark, sanitize=False).classes("sc-menu-check")
            with ui.row().classes("grow items-center no-wrap gap-0"):
                if icon is not None:
                    markup = app_icon(icon) if icon else ""
                    # item.icon_html: to change the icon later (a tick when on)
                    item.icon_html = ui.html(markup, sanitize=False).classes(  # type: ignore[attr-defined]
                        "sc-menu-icon"
                    )
                ui.label(label)
            item.keys_label = ui.label(keys).classes("sc-menu-keys")  # type: ignore[attr-defined]
            if soon:
                ui.label(soon).classes("text-xs text-gray-400")
    if soon:
        item.props("disable")
    collect = MENU_COLLECTOR.get()
    if collect is not None:
        collect(item, label, on_click, soon)
    return item


class Text(TextElement):
    """Inline text in any tag, e.g. Text("strong", "IEEE")."""

    def __init__(self, tag: str, text: str) -> None:
        super().__init__(tag=tag, text=text)


def menu_separator() -> None:
    ui.element("div").classes("sc-menu-sep")


def menu_note(text: str) -> None:
    ui.label(text).classes("sc-menu-note")


def submenu(label: str, icon: str) -> ui.menu:
    """A menu entry that opens a menu beside it (Format → Text colour and so on); its
    icon column lines up with the entries around it ("" leaves it empty). `menu.entry`
    is the entry that opens it."""
    item = ui.menu_item(auto_close=False)
    with item, ui.row().classes("w-full items-center no-wrap gap-6"):
        with ui.row().classes("grow items-center no-wrap gap-0"):
            ui.html(app_icon(icon) if icon else "", sanitize=False).classes("sc-menu-icon")
            ui.label(label)
        ui.html(app_icon("chevron_right", 16), sanitize=False)
    with item:
        menu = ui.menu().props('anchor="top end" self="top start"').classes("sc-menu")
    menu.entry = item  # type: ignore[attr-defined]  # to grey it out when empty
    menu.palette_label = label  # type: ignore[attr-defined]  # the palette's "Format › …"
    return menu


def copy_js() -> str:
    """A click handler that copies the button's data-copy text. It runs in the browser,
    in the click itself: the desktop window's web engine (WebKit) lets a page write to
    the clipboard only during the user's own action, so a copy sent from Python
    afterwards is refused without a word. The button says whether it worked."""
    done, failed = json.dumps(tx("common.copied")), json.dumps(tx("common.could_not_copy"))
    return """(e) => {
  const button = e.target.closest('button');
  const text = button.dataset.copy || '';
  const label = button.dataset.label || button.textContent;
  button.dataset.label = label;
  const say = (ok) => {
    button.textContent = ok ? DONE : FAILED;
    setTimeout(() => { button.textContent = label; }, 1500);
  };
  const area = document.createElement('textarea');
  area.value = text;
  area.setAttribute('readonly', '');
  area.style.cssText = 'position:fixed;top:0;left:0;opacity:0';
  document.body.appendChild(area);
  area.select();
  let ok = false;
  try { ok = document.execCommand('copy'); } catch (err) { ok = false; }
  area.remove();
  if (ok) return say(true);
  if (!navigator.clipboard) return say(false);
  navigator.clipboard.writeText(text).then(() => say(true), () => say(false));
}""".replace("DONE", done).replace("FAILED", failed)
