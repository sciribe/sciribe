"""The desktop windows (PLAN.md §2.1): one process shows every Sciribe window,
so the app has one icon in the Dock or taskbar.

The app starts it as `python -m sciribe.ui.shell.window_host '<first window>'`.
Commands arrive on stdin and events leave on stdout, one JSON object a line:

    commands  {"cmd": "open", "id", "url", "title", "width", "height", "guarded"}
              {"cmd": "title", "id", "title"}     {"cmd": "focus", "id"}
              {"cmd": "close", "id"}               (closes without asking)
              {"cmd": "dialog", "id", "req", "kind": "save" | "open",
               "directory", "filename", "file_types"}
    events    {"event": "close_requested", "id"}   (a guarded window: the app decides)
              {"event": "closed", "id"}
              {"event": "reply", "req", "result"}

pywebview needs the process's main thread, which is why the windows are not in
the server's process. The process ends when its last window closes, or when the
server goes away.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from typing import Any

import webview

windows: dict[str, webview.Window] = {}
_guarded: set[str] = set()  # windows whose closing the app decides
_out = threading.Lock()


def send(**event: Any) -> None:
    with _out:
        try:
            sys.stdout.write(json.dumps(event) + "\n")
            sys.stdout.flush()
        except (OSError, ValueError):
            pass  # the server is gone


def open_window(
    id: str,
    url: str,
    title: str,
    width: int = 1440,
    height: int = 900,
    guarded: bool = True,
) -> None:
    window = webview.create_window(title, url, width=width, height=height, min_size=(720, 480))
    assert window is not None
    windows[id] = window
    if guarded:
        _guarded.add(id)

    def closing() -> bool:
        if id in _guarded:
            send(event="close_requested", id=id)
            return False  # stays open until the app answers with "close"
        return True

    def closed() -> None:
        windows.pop(id, None)
        _guarded.discard(id)
        send(event="closed", id=id)

    window.events.closing += closing
    window.events.closed += closed


def _dialog(window: webview.Window, cmd: dict[str, Any]) -> None:
    if cmd["kind"] == "export":
        _export_dialog(window, cmd)
        return
    kind = webview.FileDialog.SAVE if cmd["kind"] == "save" else webview.FileDialog.OPEN
    try:
        result = window.create_file_dialog(
            kind,
            directory=cmd.get("directory") or "",
            save_filename=cmd.get("filename") or "",
            file_types=tuple(cmd.get("file_types") or ()),
        )
    except Exception as exc:  # reported, so the app does not wait for ever
        print(f"file dialog failed: {exc}", file=sys.stderr)
        result = None
    if isinstance(result, (list, tuple)):
        result = result[0] if result else None
    send(event="reply", req=cmd["req"], result=result)


def export_file_types(formats: list[list[str]]) -> tuple[str, ...]:
    """The formats as the system dialog's file types, e.g. "Word (*.docx)". pywebview
    takes only letters, digits and spaces before the brackets, so "Word (.docx)"
    becomes "Word"."""
    return tuple(f"{label.split(' (')[0]} (*{ext})" for _, label, ext in formats)


def _export_dialog(window: webview.Window, cmd: dict[str, Any]) -> None:
    """Export (Phase 10): on macOS the save panel with Format and the format's box
    (mac_export_panel.py); elsewhere the system's dialog with the formats as its file
    types, PDF first."""
    result: Any = None
    try:
        if sys.platform == "darwin":
            from sciribe.ui.shell.mac_export_panel import export_panel

            result = export_panel(
                cmd.get("directory") or "",
                cmd.get("filename") or "",
                cmd["formats"],
                int(cmd.get("index") or 0),
                cmd.get("comments"),
                cmd.get("zotero"),
            )
        else:
            types = export_file_types(cmd["formats"])
            chosen = window.create_file_dialog(
                webview.FileDialog.SAVE,
                directory=cmd.get("directory") or "",
                save_filename=cmd.get("filename") or "",
                file_types=types,
            )
            if isinstance(chosen, (list, tuple)):
                chosen = chosen[0] if chosen else None
            result = {"path": chosen} if chosen else None
    except Exception as exc:  # reported, so the app does not wait for ever
        print(f"export dialog failed: {exc}", file=sys.stderr)
        result = {"error": str(exc)}
    send(event="reply", req=cmd["req"], result=result)


def handle(cmd: dict[str, Any]) -> None:
    name, wid = cmd.get("cmd"), cmd.get("id", "")
    if name == "open":
        open_window(
            wid,
            cmd["url"],
            cmd.get("title", "Sciribe"),
            cmd.get("width", 1440),
            cmd.get("height", 900),
            cmd.get("guarded", True),
        )
        return
    window = windows.get(wid)
    if window is None:
        if name == "dialog":
            send(event="reply", req=cmd["req"], result=None)
        return
    if name == "title":
        window.set_title(cmd["title"])
    elif name == "focus":
        window.restore()
        window.show()
    elif name == "close":
        _guarded.discard(wid)
        window.destroy()
    elif name == "dialog":  # blocks until the user answers, so not on the reading thread
        threading.Thread(target=_dialog, args=(window, cmd), daemon=True).start()


def read_commands() -> None:
    for line in sys.stdin:
        try:
            cmd = json.loads(line)
        except ValueError:
            continue
        try:
            handle(cmd)
        except Exception as exc:
            print(f"window command {cmd.get('cmd')} failed: {exc}", file=sys.stderr)
    # The server has gone: close every window.
    _guarded.clear()
    for window in list(windows.values()):
        window.destroy()


def main() -> None:
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # Windows' pipes default to its code page
    first = json.loads(sys.argv[1])
    open_window(**first)
    webview.start(read_commands)  # returns when the last window has closed
    sys.stdout.flush()
    os._exit(0)  # the reading thread may still wait on stdin


if __name__ == "__main__":
    main()
