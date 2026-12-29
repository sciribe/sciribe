"""Sends JavaScript errors from the window to the Python log.

The desktop window has no visible developer console, so without this an error in
the editor or the PDF viewer would go unnoticed.
"""

from __future__ import annotations

import logging

from nicegui import ui

log = logging.getLogger("sciribe.js")

_SCRIPT = """
<script>
(() => {
  const send = (kind, message) => {
    try {
      window.emitEvent && emitEvent("sciribe_js_error", { kind, message: String(message) });
    } catch (_) {}
  };
  window.addEventListener("error", (e) => send("error", (e.error && e.error.stack) || e.message));
  window.addEventListener("unhandledrejection", (e) =>
    send("unhandled rejection", (e.reason && e.reason.stack) || e.reason));
})();
</script>
"""


def install() -> None:
    """Call once per page."""
    ui.add_head_html(_SCRIPT)
    ui.on("sciribe_js_error", _log)


def _log(e) -> None:
    message = e.args["message"]
    if "ResizeObserver loop" in message:  # a harmless browser notice
        return
    log.error("JavaScript %s: %s", e.args["kind"], message)
