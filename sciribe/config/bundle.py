"""The installed app (PLAN.md Phase 12): the programs and data bundled with it, and how
programs are started so that none opens a console window on Windows."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

FROZEN = bool(getattr(sys, "frozen", False))  # running from the installed app
WINDOWS = sys.platform.startswith("win")


def bundle_dir() -> Path | None:
    """Where the installed app keeps its bundled files; None when run from source."""
    if not FROZEN:
        return None
    return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))


def bundled_program(name: str) -> str:
    """A program shipped with the app (bin/tectonic), or "" when there is none."""
    root = bundle_dir()
    if root is None:
        return ""
    file = f"{name}.exe" if WINDOWS else name
    # bin/ on macOS; beside the app's own DLLs on Windows (the C runtime they share)
    for path in (root / "bin" / file, root / file):
        if path.is_file():
            return str(path)
    return ""


def hidden() -> dict:
    """Keyword arguments for subprocess and asyncio's subprocess functions: on Windows
    a command-line program started by the app gets no console window of its own."""
    if WINDOWS:
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


_seeding = threading.Lock()


def tectonic_env() -> dict[str, str] | None:
    """The environment for Tectonic in the installed app: its cache in Sciribe's own
    folder, filled the first time from the cache bundled with the app (the TeX files
    every built-in template needs, so the preview works offline from the start). None
    when run from source: Tectonic's own cache. Blocking the first time (a copy)."""
    root = bundle_dir()
    seed = root / "tectonic-cache" if root else None
    if seed is None or not seed.is_dir():
        return None
    from sciribe.config.paths import state_dir

    target = state_dir() / "tectonic-cache"
    version = (seed / "VERSION").read_text("utf-8").strip() if (seed / "VERSION").is_file() else ""
    tag = "".join(c if c.isalnum() or c in ".-" else "-" for c in version) or "bundled"
    marker = target / f".seeded-{tag}"
    with _seeding:
        if not marker.exists():
            shutil.copytree(seed, target, dirs_exist_ok=True)
            marker.write_text("", "utf-8")
    return {**os.environ, "TECTONIC_CACHE_DIR": str(target)}
