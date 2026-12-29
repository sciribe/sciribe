import pytest

from sciribe.core.citations.citing import Unusable
from sciribe.core.review.themes import parse_themes, themes_request


def test_themes_read_from_json_cleaned_and_without_repeats():
    answer = (
        '```json\n{"themes": ["1. Federated social platforms.", '
        '"federated social platforms", "Trust in P2P apps"]}\n```'
    )
    assert parse_themes(answer) == ["Federated social platforms", "Trust in P2P apps"]


def test_themes_from_a_bare_list_or_lines_at_most_eight():
    assert parse_themes('["a b", "c d"]') == ["a b", "c d"]
    lines = "\n".join(f"- theme {n}" for n in range(12))
    assert len(parse_themes(lines)) == 8


def test_no_themes_is_unusable():
    with pytest.raises(Unusable):
        parse_themes('{"themes": []}')


def test_the_request_holds_the_focus_and_the_section_only_when_extending():
    asked = themes_request(
        intro="We study X.",
        keywords=["a", "b"],
        focus="trust",
        heading="State of the Art",
        section="Old text.",
        mode="write",
    )
    assert "We study X." in asked and "a, b" in asked and "trust" in asked
    assert "State of the Art" in asked and "Old text." not in asked
    extend = themes_request(
        intro="We study X.",
        keywords=[],
        focus="",
        heading="Related Work",
        section="Old text.",
        mode="extend",
    )
    assert "Old text." in extend and "focus" not in extend


def test_as_many_themes_as_the_length_has_room_for():
    from sciribe.core.review.themes import max_themes

    assert max_themes(600) == 5  # IEEE Conference
    assert max_themes(1200) == 8  # the most
    assert max_themes(200) == 3  # never fewer than three
    asked = themes_request(
        intro="An intro.", keywords=[], focus="", heading="", section="", mode="write", most=5
    )
    assert asked.endswith("Propose between 3 and 5 themes.")
    many = '{"themes": ["one a", "two b", "three c", "four d", "five e", "six f"]}'
    assert len(parse_themes(many, 5)) == 5
