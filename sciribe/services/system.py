"""The computer's own file manager (Finder, File Explorer or the Linux one) and web
browser."""

from __future__ import annotations

import os
import subprocess
import sys
import webbrowser
from pathlib import Path

from sciribe.core.text import tx

if sys.platform == "darwin":
    REVEAL_LABEL = tx("menu.file.reveal_mac")
elif sys.platform.startswith("win"):
    REVEAL_LABEL = tx("menu.file.reveal_windows")
else:
    REVEAL_LABEL = tx("menu.file.reveal_other")


def reveal(path: Path) -> None:
    """Open the folder holding `path` (or `path` itself, if it is a folder),
    with the file selected where the system allows it."""
    path = path.resolve()
    if sys.platform == "darwin":
        args = ["open", str(path)] if path.is_dir() else ["open", "-R", str(path)]
    elif sys.platform.startswith("win"):
        args = ["explorer", str(path)] if path.is_dir() else ["explorer", f"/select,{path}"]
    else:
        args = ["xdg-open", str(path if path.is_dir() else path.parent)]
    subprocess.Popen(args)  # noqa: S603 - fixed program, our own path


def open_link(url: str) -> None:
    """Open a web page in the user's browser (not inside Sciribe's window)."""
    if url.startswith("https://"):
        webbrowser.open(url)


def open_user_link(url: str) -> None:
    """A link in the paper (PLAN.md §2.9 Links): web pages and email addresses open in the
    user's browser or mail program; other kinds of address are not opened."""
    if url.lower().startswith(("https://", "http://", "mailto:")):
        webbrowser.open(url)


def total_memory() -> int | None:
    """This computer's memory in bytes, or None if it can't be read."""
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class Status(ctypes.Structure):
                _fields_ = [
                    ("length", ctypes.c_ulong),
                    ("load", ctypes.c_ulong),
                    ("total", ctypes.c_ulonglong),
                    ("free", ctypes.c_ulonglong),
                    ("rest", ctypes.c_ulonglong * 5),
                ]

            status = Status()
            status.length = ctypes.sizeof(Status)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
            return int(status.total)
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (AttributeError, OSError, ValueError):
        return None
