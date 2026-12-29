from sciribe.ui.dialogs.literature_review import keywords_needed, modes_for, not_ready

INTRO = {"heading": "Introduction", "words": 150}


def test_five_keywords_or_the_papers_limit_when_lower():
    assert keywords_needed(7) == 5
    assert keywords_needed(3) == 3
    assert keywords_needed(0) == 5


def test_the_modes_follow_the_section_and_the_selection():
    assert modes_for({"target": {"words": 0}, "selection": ""}) == ["write"]
    assert modes_for({"target": {"words": 40}, "selection": ""}) == ["extend"]
    assert modes_for({"target": {"words": 40}, "selection": "some text"}) == ["extend", "build"]


def test_what_it_needs_before_it_goes_on():
    five = ["a", "b", "c", "d", "e"]
    short = {"words": 40}
    assert not_ready({"intro": short, "keywords": five}, 7) == "Write the introduction first."
    assert not_ready({"intro": INTRO, "keywords": None}, 7).startswith("Add the keywords field")
    assert not_ready({"intro": INTRO, "keywords": five[:3]}, 7) == "Add at least 5 keywords first."
    assert not_ready({"intro": INTRO, "keywords": five[:3]}, 3) == ""
    assert not_ready({"intro": INTRO, "keywords": five}, 7) == ""


def test_related_work_headings_with_endings_and_in_other_languages():
    from sciribe.core.ai.refer import heading_role

    assert heading_role("2 Related Works") == "related_work"
    assert heading_role("Background and Prior Works") == "related_work"
    assert heading_role("State-of-the-Art") == "related_work"
    assert heading_role("Relaterte arbeider", "nb-NO") == "related_work"
    assert heading_role("État de l’art", "fr-FR") == "related_work"
    assert heading_role("Verwandte Arbeiten", "de-DE") == "related_work"
    assert heading_role("関連研究", "ja-JP") == "related_work"
    assert heading_role("Theoretical Background") == "related_work"  # IS, social sciences
    assert heading_role("Theoretische Grundlagen", "de-DE") == "related_work"
    assert heading_role("Background") == ""  # a primer as often as a review: chosen
    assert heading_role("Research Model and Hypotheses") == ""
    assert heading_role("Workshop Results") == "results"  # "work" + "shop" is not work


def test_an_added_section_is_named_in_the_papers_language():
    from sciribe.core.ai.refer import related_work_name

    assert related_work_name("en-GB", "Related Work") == "Related Work"
    assert related_work_name("de-DE", "Related Work") == "Verwandte Arbeiten"
    assert related_work_name("fr-FR", "Related Work") == "Travaux connexes"
    assert related_work_name("ja-JP", "Related Work") == "関連研究"


def test_one_literature_review_holder_in_the_roles():
    from sciribe.core.ai.refer import Section, with_roles

    sections = [Section(level=1, heading=h, text="") for h in ("Related Work", "State of the Art")]
    roles = [s.role for s in with_roles(sections, [])]
    assert roles == ["related_work", "related_work"]  # detected, none chosen
    chosen = [("Related Work", ""), ("State of the Art", "related_work")]
    assert [s.role for s in with_roles(sections, chosen)] == ["", "related_work"]


def test_the_search_filters_default_and_need_a_source():
    from sciribe.ui.dialogs.literature_review import default_search, search_not_ready

    search = default_search()
    assert (search["years"], search["papers"], search["venues"]) == ("10", 20, "any")
    assert search["sources"] == ["openalex", "arxiv", "pubmed", "zotero"]
    assert search_not_ready(search) == ""
    assert search_not_ready({**search, "sources": []}) == "Tick at least one source."
