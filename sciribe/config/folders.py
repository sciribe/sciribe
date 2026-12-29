"""The user's own folders."""

from __future__ import annotations

from pathlib import Path

import platformdirs


def documents_dir() -> Path:
    """The user's Documents folder (localized names are handled by the system)."""
    return Path(platformdirs.user_documents_dir())


def default_save_folder() -> Path:
    """Where a document is first saved: Sciribe in Documents (PLAN.md §2.1)."""
    return documents_dir() / "Sciribe"
