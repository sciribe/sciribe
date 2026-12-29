import pytest

from sciribe.core.language import FALLBACK, get_language, match_locale


@pytest.mark.parametrize(
    ("tags", "expected"),
    [
        (["nb-NO", "en-US"], "nb-NO"),
        (["no"], "nb-NO"),
        (["nn_NO.UTF-8"], "nb-NO"),
        (["en_GB.UTF-8"], "en-GB"),
        (["en-AU"], "en-GB"),
        (["en_US@rg=nozzzz"], "en-US"),
        (["en"], "en-US"),
        (["de-AT"], "de-DE"),
        (["fr-CA"], "fr-FR"),
        (["ja-JP"], "ja-JP"),
        (["zh-Hant-TW", "sv-SE", "de"], "de-DE"),  # first supported one wins
        (["C", "POSIX"], FALLBACK),
        ([], FALLBACK),
    ],
)
def test_match_locale(tags: list[str], expected: str) -> None:
    assert match_locale(tags) == expected


def test_unknown_code_falls_back() -> None:
    assert get_language("xx").code == FALLBACK
    assert not get_language("ja-JP").spellcheck


def test_nynorsk_papers_open_in_bokmal():
    from sciribe.core.language import LANGUAGES, get_language, supported

    assert "nn-NO" not in LANGUAGES
    assert supported("nn-NO") == "nb-NO"
    assert get_language("nn-NO").code == "nb-NO"
    assert supported("xx-XX") == "en-US"


def test_japanese_uses_xecjk():
    from sciribe.core.document.model import Document
    from sciribe.core.latex.writer import document_preamble

    preamble = document_preamble(Document(language="ja-JP"))
    assert "\\usepackage{xeCJK}" in preamble
    assert "japanese]{babel}" not in preamble
    assert "xeCJK" not in document_preamble(Document(language="de-DE"))
