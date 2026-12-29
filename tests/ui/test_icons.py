"""Every icon the interface names exists in sciribe/ui/icons (PLAN.md §2.11)."""

import re
from pathlib import Path

from sciribe.ui.theme import ICON_DIR, app_icon

UI = Path(__file__).resolve().parents[2] / "sciribe" / "ui"


def test_named_icons_exist() -> None:
    names = set()
    for source in UI.rglob("*.py"):
        names |= set(re.findall(r'icon="([a-z0-9_]+)"', source.read_text("utf-8")))
    assert names, "no icons found"
    missing = sorted(n for n in names if not (ICON_DIR / f"{n}.svg").is_file())
    assert not missing


def test_icon_markup() -> None:
    svg = app_icon("save", 16)
    assert svg.startswith('<svg width="16" height="16" aria-hidden="true"')
    assert 'fill="currentColor"' in svg
