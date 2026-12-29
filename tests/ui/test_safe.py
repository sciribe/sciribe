"""Text in props strings (Phase 12, a tester's Windows: the recent papers' paths in
File → Open Recent stopped the page with a SyntaxError)."""

import pytest
from nicegui.props import Props

from sciribe.ui.safe import q

TEXTS = [
    r"C:\Users\Barsha\Documents\paper.sciribe",  # \U: the tester's error
    r"C:\Papers\notes\x1 \N{x} \u12",
    'A "quoted" title',
    "two\nlines\tand a tab",
    r"\usepackage{x} \textbf{y}",
    "Ærlig talt · æøå · 中文",
]


@pytest.mark.parametrize("text", TEXTS)
def test_text_comes_back_as_it_was(text):
    props = Props.parse(f'disable title="{q(text)}" aria-label="Open {q(text)}"')
    assert props == {"disable": True, "title": text, "aria-label": f"Open {text}"}


def test_the_unescaped_path_is_what_broke():
    with pytest.raises(SyntaxError):
        Props.parse(f'title="{TEXTS[0]}"')
