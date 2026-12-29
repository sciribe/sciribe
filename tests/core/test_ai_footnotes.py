"""Footnotes in AI actions (PLAN.md §2.9, Phase 5 step 7a-2): markers kept once, where
they belong; dropped ones put back; the footnote described to the model."""

from sciribe.core.ai.blocks import describe
from sciribe.core.ai.footnotes import has_markers, keep_markers, put_back_note
from sciribe.core.document.diff import tokenize, word_diff


def test_markers_kept_as_written():
    text = "Cells change.⟦fn1⟧ They move."
    assert keep_markers(text, "Cells vary.⟦fn1⟧ They travel.") == (
        "Cells vary.⟦fn1⟧ They travel.",
        [],
    )


def test_a_dropped_marker_goes_back_after_its_sentence():
    text = "Cells change over time.⟦fn1⟧ They move.⟦fn2⟧ Fast."
    out, back = keep_markers(text, "Cells vary with time. They travel quickly. Fast.")
    assert out == "Cells vary with time.⟦fn1⟧ They travel quickly.⟦fn2⟧ Fast."
    assert back == [1, 2]
    assert put_back_note(back) == (
        "The AI left out footnotes 1 and 2. Sciribe put them back at the end of their sentences."
    )
    # Fewer sentences in the rewrite: the last one.
    assert keep_markers("A. B.⟦fn3⟧", "A and B.")[0] == "A and B.⟦fn3⟧"


def test_invented_and_repeated_markers_go():
    out, back = keep_markers("A⟦fn1⟧ b.", "A⟦fn1⟧ b⟦fn1⟧ c⟦fn7⟧.")
    assert (out, back) == ("A⟦fn1⟧ b c.", [])
    assert keep_markers("No notes.", "No⟦fn1⟧ notes.") == ("No notes.", [])
    assert has_markers("x⟦fn12⟧") and not has_markers("x[fn1]")


def test_a_marker_is_one_token_in_the_diff():
    assert "⟦fn2⟧" in tokenize("word⟦fn2⟧ next")
    segments = word_diff("Cells change⟦fn1⟧ fast.", "Cells vary⟦fn1⟧ fast.")
    assert ("equal", "⟦fn1⟧ fast.") in segments


def test_a_footnote_is_described():
    out = describe(
        [{"kind": "footnote", "label": "Footnote 2", "number": 2, "text": "See \\cite{a}."}], {}
    )
    assert out.text == "Footnote 2 (⟦fn2⟧ in the passage), its text:\nSee \\cite{a}."
