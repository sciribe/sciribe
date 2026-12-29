"""Where Sciribe keeps its files (PLAN.md §10.1).

    macOS    ~/Library/Application Support/Sciribe/
    Windows  %APPDATA%\\Sciribe\\
    Linux    ~/.config/sciribe/

SCIRIBE_HOME replaces the folder, for development and tests.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import platformdirs


def app_dir() -> Path:
    if home := os.environ.get("SCIRIBE_HOME"):
        return Path(home)
    name = "sciribe" if sys.platform.startswith("linux") else "Sciribe"
    return Path(platformdirs.user_config_dir(name, appauthor=False, roaming=True))


def config_dir() -> Path:
    return app_dir() / "config"


def state_dir() -> Path:
    return app_dir() / "state"
