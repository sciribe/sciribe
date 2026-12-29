import importlib.util
from pathlib import Path

import pytest

from sciribe.core.faq import matches, questions

ROOT = Path(__file__).resolve().parents[2]
# The website is kept out of the public repo (tools/mirror): its check is skipped there.
NO_SITE = pytest.mark.skipif(not (ROOT / "site").is_dir(), reason="no website in this copy")


def test_groups_questions_answers() -> None:
    text = "# A\n\n## One?\n\nYes.\n\n## Two?\n\nNo.\n\n# B\n\n## Three?\n\nMaybe.\n"
    found = questions(text)
    assert [(q.group, q.question, q.answer) for q in found] == [
        ("A", "One?", "Yes."),
        ("A", "Two?", "No."),
        ("B", "Three?", "Maybe."),
    ]


def test_search_needs_every_word() -> None:
    item = questions("# G\n\n## Where does my text go?\n\nTo the provider you chose.\n")[0]
    assert matches(item, "text provider") and matches(item, "")
    assert not matches(item, "text keychain")


def test_the_faq_file_reads() -> None:
    found = questions()
    assert found and all(q.question.endswith("?") and q.answer for q in found)


@NO_SITE
def test_the_website_page_is_built_from_the_faq_file() -> None:
    spec = importlib.util.spec_from_file_location("build_faq", ROOT / "tools/site/build_faq.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    page = (ROOT / "site/faq.html").read_text("utf-8")
    assert page == module.build(), "run: uv run python tools/site/build_faq.py"
