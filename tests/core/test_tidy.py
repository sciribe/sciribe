from sciribe.core.citations import tidy


def y(year: int) -> dict:
    return {"date-parts": [[year]]}


def test_duplicates_by_doi_title_or_a_near_title() -> None:
    refs = [
        {"id": "a", "title": "Deep Roots in Dry Soil", "DOI": "10.1/X", "issued": y(2021)},
        {"id": "b", "title": "Other", "DOI": "10.1/x"},
        {"id": "c", "title": "Leaves", "author": [{"family": "Lee"}], "issued": y(2020)},
        {"id": "d", "title": "Leafs", "author": [{"family": "Lee"}], "issued": y(2020)},
        {"id": "e", "title": "Roots and CNNs: a study", "author": [{"family": "Kim"}],
         "issued": y(2020)},
        {"id": "f", "title": "Roots and CNNs: a studdy", "author": [{"family": "Kim"}],
         "issued": y(2020)},
        {"id": "g", "title": "Roots and CNNs: a study", "author": [{"family": "Kim"}],
         "issued": y(2019)},
    ]  # fmt: skip
    assert tidy.duplicates(refs) == [("a", "b"), ("e", "f")]


def test_a_merge_keeps_one_key_and_fills_its_gaps() -> None:
    keep = {"id": "a", "title": "T", "custom": {"bibtex": "@misc{a}"}}
    other = {"id": "b", "title": "T2", "volume": "3"}
    assert tidy.merged(keep, other) == {"id": "a", "title": "T", "volume": "3"}


def test_missing_details_by_type() -> None:
    article = {"type": "article-journal", "title": "T", "author": [{"family": "A"}]}
    assert tidy.missing(article) == ["year", "journal", "DOI"]
    book = {
        "type": "book",
        "title": "T",
        "author": [{"family": "A"}],
        "issued": y(2001),
    }
    assert tidy.missing(book) == []


def test_names_in_capitals_are_written_normally() -> None:
    people = [{"family": "O'BRIEN-SMITH", "given": "MÜLLER J."}, {"family": "Lee", "given": "K"}]
    item = {"id": "z", "author": people, "custom": {"bibtex": "x"}}
    assert tidy.in_capitals(item)
    fixed = tidy.names_fixed(item)
    assert fixed["author"] == [
        {"family": "O'Brien-Smith", "given": "Müller J."},
        {"family": "Lee", "given": "K"},  # one capital alone is an initial
    ]
    assert "custom" not in fixed and not tidy.in_capitals(fixed)
    # Initials alone are not capitals: nothing to fix, so not listed.
    for given in ("J. R.", "J.R.", "JR", "K"):
        assert not tidy.in_capitals({"author": [{"family": "Tolkien", "given": given}]})
    assert tidy.names_fixed({"author": [{"family": "WU", "given": "JOHN R."}]})["author"] == [
        {"family": "Wu", "given": "John R."}
    ]
