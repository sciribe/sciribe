"""What an AI request sends (PLAN.md §8.5) and prompts as files (§10.2)."""

import pytest

from sciribe.core.ai import prompts
from sciribe.core.ai.context import (
    MAX_CONTEXT_TOKENS,
    PaperContext,
    SelectionTooLong,
    budget,
    tokens,
    trim,
)


def ctx(**kw) -> PaperContext:
    base = dict(
        title="Soil moisture and microbes",
        abstract="We study how soil bacteria respond to drying. " * 5,
        outline=[(1, "Introduction"), (1, "Methods"), (2, "Sampling"), (1, "Results")],
        heading="Methods",
        before="Before text. " * 10,
        after="After text. " * 10,
    )
    base.update(kw)
    return PaperContext(**base)


def test_render_names_each_part():
    text = ctx().render()
    assert text.startswith("Title: Soil moisture")
    assert "Abstract: We study" in text and "  - Sampling" in text
    assert 'Section "Methods", before the passage:' in text
    assert 'Section "Methods", after the passage:' in text
    # The abstract isn't repeated as context when the selection is in it.
    assert "Abstract:" not in ctx(part="abstract").render()


def test_from_editor():
    c = PaperContext.from_editor(
        {"part": "body", "title": "T", "outline": [{"level": 2, "text": "H"}], "before": "b"}
    )
    assert c.title == "T" and c.outline == [(2, "H")] and c.before == "b"
    assert PaperContext.from_editor(None) == PaperContext()


def test_budget_is_capped_and_fits_the_window():
    assert budget("short", None) == MAX_CONTEXT_TOKENS
    assert budget("short", 131072) == MAX_CONTEXT_TOKENS
    small = budget("x" * 4000, 4096)  # 1,000 tokens selected, 2,000 for the reply
    assert 0 < small < MAX_CONTEXT_TOKENS
    with pytest.raises(SelectionTooLong):
        budget("x" * 40000, 4096)


def test_trim_order_section_then_abstract_then_outline():
    big = ctx(
        before="far away words " * 2000 + "near the passage", after="next to it " + "later " * 2000
    )
    t = trim(big, 1000)
    assert t.size() <= 1000
    assert t.before.endswith("near the passage") and t.after.startswith("next to it")
    assert t.abstract == big.abstract and t.outline == big.outline  # untouched so far
    t = trim(big, 60)
    assert t.size() <= 60 and not t.before and not t.after
    assert t.title == big.title
    assert trim(big, 1).render() == ""


def test_nothing_to_trim():
    c = ctx()
    assert trim(c, 10_000) is c
    assert tokens("abcd") == 1


def test_a_user_prompt_takes_the_shipped_ones_place(tmp_path):
    shipped = prompts.load("elaborate", tmp_path)
    assert shipped.source == "shipped"
    (tmp_path / "elaborate.yaml").write_text("system: Be brief.\nuser: 'Shorten: {selection}'\n")
    mine = prompts.load("elaborate", tmp_path)
    assert mine.system == "Be brief." and mine.render(selection="x", context="") == "Shorten: x"


def test_a_broken_user_prompt_says_why(tmp_path):
    (tmp_path / "elaborate.yaml").write_text("system: Be brief.\nuser: no placeholder\n")
    with pytest.raises(prompts.PromptError, match="selection"):
        prompts.load("elaborate", tmp_path)
    with pytest.raises(prompts.PromptError):
        prompts.load("no_such_action")


def test_a_short_side_is_kept_whole_and_the_other_gets_the_rest():
    big = ctx(before="far " * 3000 + "near", after="Just one sentence after.")
    t = trim(big, 800)
    assert t.after == "Just one sentence after." and t.before.endswith("near")
    assert 700 <= t.size() <= 800  # the room is used, not wasted


def test_ask_s_markdown_keeps_lists_and_headings() -> None:
    from sciribe.core.ai.plain import blocks

    found = blocks("## Plan\n\n1. x\n2. **y**\n   - inner\n\n- a\n- b\n\nSome *text*\nmore.")
    assert [{k: v for k, v in b.items() if k != "runs"} for b in found] == [
        {"kind": "heading", "text": "Plan", "level": 2},
        {"kind": "ordered", "text": "x", "level": 0},
        {"kind": "ordered", "text": "y", "level": 0},
        {"kind": "bullet", "text": "inner", "level": 1},
        {"kind": "bullet", "text": "a", "level": 0},
        {"kind": "bullet", "text": "b", "level": 0},
        {"kind": "paragraph", "text": "Some text more."},
    ]
    # Bold and italics stay as formatting (step 10b-6).
    assert found[2]["runs"] == [{"text": "y", "bold": True}]
    assert found[-1]["runs"] == [
        {"text": "Some "},
        {"text": "text", "italic": True},
        {"text": " more."},
    ]


def test_ask_s_markdown_formatting_quotes_and_maths() -> None:
    from sciribe.core.ai.plain import blocks, runs

    assert runs("a **b *c*** ~~d~~ `e` $x*y*z$") == [
        {"text": "a "},
        {"text": "b ", "bold": True},
        {"text": "c", "bold": True, "italic": True},
        {"text": " "},
        {"text": "d", "strike": True},
        {"text": " e $x*y*z$"},
    ]
    found = blocks("> one\n> two\n>\n> three\n\n$$\nE = mc^2\n$$\n\n$$a+b$$")
    assert [(b["kind"], b["text"]) for b in found] == [
        ("quote", "one two"),
        ("quote", "three"),
        ("latex", "\\begin{equation}\nE = mc^2\n\\end{equation}"),
        ("latex", "\\begin{equation}\na+b\n\\end{equation}"),
    ]
