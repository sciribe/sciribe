"""Document languages (PLAN.md §2.10).

A document has one language. It drives spellcheck, the language AI help writes
in, citation wording (CSL locale) and LaTeX hyphenation. A new document takes
the default language, which comes from the computer's settings on first run.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str  # BCP 47 tag, also the CSL locale
    name: str  # shown in the status bar
    babel: str  # babel language for hyphenation
    spellcheck: bool = True  # whether a dictionary exists (PLAN.md §2.10)
    # Preamble lines for the script (xeCJK and its fonts) and the names LaTeX writes
    # ("Figure", "References"…) where babel has no such language.
    script: tuple[str, ...] = ()
    # How the AI is told the language (Phase 8c): in English, with the spelling.
    ai_name: str = ""

    @property
    def ai_note(self) -> str:
        """The instruction added to every AI writing request."""
        return (
            f"The paper is written in {self.ai_name}. Write your answer in {self.ai_name}, "
            "unless the passage itself is in another language or the request asks for another."
        )


# Japanese through xeCJK with the Harano Aji fonts Tectonic fetches; babel's "japanese"
# is for pLaTeX. Babel keeps English hyphenation for Latin words; the names are set after.
_JAPANESE = (
    "\\usepackage{xeCJK}",
    "\\setCJKmainfont{HaranoAjiMincho-Regular.otf}",
    "\\setCJKsansfont{HaranoAjiGothic-Regular.otf}",
    "\\AtBeginDocument{\\renewcommand{\\figurename}{図}\\renewcommand{\\tablename}{表}"
    "\\renewcommand{\\abstractname}{概要}\\renewcommand{\\refname}{参考文献}}",
)


LANGUAGES: dict[str, Language] = {
    lang.code: lang
    for lang in [
        Language("en-US", "English (US)", "american", ai_name="American English (US spelling)"),
        Language("en-GB", "English (UK)", "british", ai_name="British English (British spelling)"),
        Language("de-DE", "Deutsch", "ngerman", ai_name="German"),
        Language("fr-FR", "Français", "french", ai_name="French"),
        Language("nb-NO", "Norsk bokmål", "norsk", ai_name="Norwegian Bokmål"),
        Language(
            "ja-JP", "日本語", "english", spellcheck=False, script=_JAPANESE, ai_name="Japanese"
        ),
    ]
}

FALLBACK = "en-US"

# English-speaking regions that write British spelling.
_BRITISH_REGIONS = {"GB", "IE", "AU", "NZ", "ZA", "IN"}


# Languages Sciribe no longer offers, and the one a paper in them opens in.
RETIRED = {"nn-NO": "nb-NO"}  # Nynorsk: no dictionary we can ship (decided Phase 8b)


def supported(code: str | None) -> str:
    """The supported language code for `code`: retired ones map on, unknown → US English."""
    code = RETIRED.get(code or "", code or "")
    return code if code in LANGUAGES else FALLBACK


def get_language(code: str | None) -> Language:
    return LANGUAGES[supported(code)]


def match_locale(tags: list[str]) -> str:
    """Pick a supported language from the computer's preferred locales.

    `tags` are in order of preference, in forms such as "nb-NO", "en_GB.UTF-8"
    or "de". The first one we support wins; English (US) if none is supported.
    """
    for tag in tags:
        code = _match_one(tag)
        if code:
            return code
    return FALLBACK


def _match_one(tag: str) -> str | None:
    tag = tag.split(".")[0].split("@")[0].replace("_", "-").strip()
    if not tag or tag in ("C", "POSIX"):
        return None
    parts = tag.split("-")
    lang = parts[0].lower()
    # The region is the first two-letter part after the language ("zh-Hant-TW" -> TW).
    region = next((p.upper() for p in parts[1:] if len(p) == 2 and p.isalpha()), "")
    if lang == "en":
        return "en-GB" if region in _BRITISH_REGIONS else "en-US"
    if lang == "de":
        return "de-DE"
    if lang == "fr":
        return "fr-FR"
    if lang in ("nb", "no", "nn"):
        return "nb-NO"
    if lang == "ja":
        return "ja-JP"
    return None
