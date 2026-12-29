from sciribe.core.document.diff import word_diff


def _join(segments, keep):
    return "".join(text for op, text in segments if op in keep)


def test_diff_reconstructs_both_texts() -> None:
    a = "This paper studies how an editor can help."
    b = "This paper delves into how an editor can greatly help authors."
    segments = word_diff(a, b)
    assert _join(segments, {"equal", "delete"}) == a
    assert _join(segments, {"equal", "insert"}) == b


def test_unchanged_text_is_one_equal_segment() -> None:
    assert word_diff("same text", "same text") == [("equal", "same text")]


def test_deletion_comes_before_insertion() -> None:
    segments = word_diff("the big dog", "the large dog")
    assert segments == [
        ("equal", "the "),
        ("delete", "big"),
        ("insert", "large"),
        ("equal", " dog"),
    ]


def test_a_latex_piece_changes_as_a_whole() -> None:
    assert word_diff(r"see \cite{a} now", r"see \cite{a,b} now") == [
        ("equal", "see "),
        ("delete", r"\cite{a}"),
        ("insert", r"\cite{a,b}"),
        ("equal", " now"),
    ]
    # Dollars in plain text are not maths.
    assert word_diff("costs $5 and $10", "costs $6 and $10")[1] == ("delete", "5")


def test_a_paragraph_break_written_differently_is_kept() -> None:
    # The Word view's selection has one line break between paragraphs; models write a
    # blank line, perhaps with a space: no change there (it came out as a space before
    # the next paragraph's first word).
    segments = word_diff("One.\nTwo.", "One. \n\n Two [S1].")
    assert segments[0] == ("equal", "One.\nTwo")
    assert "".join(t for op, t in segments if op != "insert") == "One.\nTwo."


def test_a_citation_only_respaced_is_unchanged() -> None:
    original = "Ties matter \\cite{a,b}. They do."
    segments = word_diff(original, "Ties matter \\cite{a, b}. They do!")
    assert ("equal", "Ties matter \\cite{a,b}. They do") in segments
    assert "".join(t for op, t in segments if op != "insert") == original
