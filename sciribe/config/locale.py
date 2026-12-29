"""Reads the computer's preferred languages, for the default document language."""

from __future__ import annotations

import os
import subprocess
import sys

from sciribe.config.bundle import hidden


def system_locales() -> list[str]:
    """The computer's preferred locales, most preferred first (may be empty)."""
    tags: list[str] = []
    if sys.platform == "darwin":
        tags += _macos_languages()
    elif sys.platform == "win32":
        tags += _windows_locale()
    for var in ("LC_ALL", "LC_MESSAGES", "LANG"):
        if os.environ.get(var):
            tags.append(os.environ[var])
            break
    # LANGUAGE is a colon-separated preference list on Linux.
    tags += [t for t in os.environ.get("LANGUAGE", "").split(":") if t]
    return tags


def _macos_languages() -> list[str]:
    tags: list[str] = []
    try:
        out = subprocess.run(
            ["defaults", "read", "-g", "AppleLanguages"],
            capture_output=True,
            text=True,
            timeout=2,
            **hidden(),
        ).stdout
        # The output is a plist array: ( "nb-NO", "en-US" )
        tags += [t.strip().strip('",') for t in out.strip("()\n ").split("\n") if t.strip()]
    except (OSError, subprocess.SubprocessError):
        pass
    return [t for t in tags if t]


def _windows_locale() -> list[str]:
    try:
        import ctypes

        buffer = ctypes.create_unicode_buffer(85)
        if ctypes.windll.kernel32.GetUserDefaultLocaleName(buffer, len(buffer)):  # type: ignore[attr-defined]
            return [buffer.value]
    except (OSError, AttributeError):
        pass
    return []
