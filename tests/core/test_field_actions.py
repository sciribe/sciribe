"""The opening fields' actions (PLAN.md §2.4): Suggest title and Suggest abstract, and
the whole-paper context they send."""

from sciribe.core.actions import ACTIONS, suggest_abstract, suggest_title
from sciribe.core.ai import prompts
from sciribe.core.ai.context import PaperContext, trim
from sciribe.core.ai.refer import Section, role_words, whole_paper


def test_title_cleaned():
    clean = suggest_title.clean_result
    assert clean("Sure, here is a title:\n\n**Soil Moisture and Root Growth.**") == (
        "Soil Moisture and Root Growth"
    )
    assert clean('Title: "Drought Responses in Wheat"') == "Drought Responses in Wheat"
    assert clean("„Wurzelwachstum bei Trockenheit“\n\nThis title captures…") == (
        "Wurzelwachstum bei Trockenheit"
    )
    assert clean("A Study, et al..") == "A Study, et al.."


def test_abstract_cleaned_to_one_paragraph():
    clean = suggest_abstract.clean_result
    text = "Abstract\n\nWe study **soil**.\n\nResults show $R^2 = 0.9$."
    assert clean(text) == "We study soil. Results show $R^2 = 0.9$."
    assert clean("Abstract: We study soil.") == "We study soil."


def test_asking_again_names_the_earlier_suggestions():
    assert suggest_title.again([]) == ""
    request = suggest_title.again(["First", "Second"])
    assert "- First\n- Second" in request
    assert "different" in suggest_abstract.again(["Old abstract."])
    assert "Old abstract." in suggest_abstract.again(["Old abstract."])


def test_registered_with_their_prompts():
    for key in ("suggest_title", "suggest_abstract"):
        action = ACTIONS.get(key)
        assert action.result == "field" and action.again
        prompt = prompts.load(key)
        assert "{context}" in prompt.user and "{request}" in prompt.user


def test_abstract_prompt_has_no_selection():
    text = prompts.load("suggest_abstract").render(selection="", context="Title: X", request="")
    assert "Title: X" in text


def test_whole_paper_sends_the_top_level_sections():
    sections = [
        Section(1, "Introduction", "Intro text. Sub text.", "introduction"),
        Section(2, "Background", "Sub text.", ""),
        Section(1, "Methods", "Method text.", "methods"),
        Section(1, "Empty", "", ""),
    ]
    ctx = whole_paper(PaperContext(title="T", before="x", heading="Methods"), sections)
    assert ctx.body == [("Introduction", "Intro text. Sub text."), ("Methods", "Method text.")]
    assert not ctx.before and not ctx.heading
    assert 'Section "Methods":\nMethod text.' in ctx.render()
    # The text before the first heading, the introduction when no heading names one.
    opening = whole_paper(PaperContext(), [Section(1, "", "We start here.", "introduction")])
    assert "Opening text:\nWe start here." in opening.render()


def test_sections_trimmed_fairly():
    long = "word " * 4000  # about 5,000 tokens alone
    short = "brief text " * 20
    ctx = PaperContext(
        title="T", body=[("Introduction", long), ("Methods", short), ("Results", long)]
    )
    out = trim(ctx, 2000)
    assert out.size() <= 2000
    body = dict(out.body)
    assert body["Methods"] == short  # needs less than its share: kept whole
    assert body["Introduction"].startswith("word word")  # each keeps its beginning
    assert abs(len(body["Introduction"]) - len(body["Results"])) < 300  # an equal share


def test_role_words_per_language():
    words = role_words()
    assert "introduction" in words["en"]["introduction"]
    assert "einleitung" in words["de"]["introduction"]
    assert "はじめに" in words["ja"]["introduction"]
    for lang in words.values():
        assert set(lang) == {
            "introduction",
            "related_work",
            "methods",
            "results",
            "discussion",
            "conclusion",
            "review_candidate",  # Literature review's button only (step 9)
        }


def test_abstract_length():
    assert suggest_abstract.length_text(150) == "Up to 150 words"
    assert suggest_abstract.length_text(None) == "None stated. Sciribe uses up to 250 words"
    assert suggest_abstract.length_request(150) == "Length: at most 150 words."


def test_abstract_length_is_the_papers_or_the_templates_or_250(tmp_path):
    from sciribe.core.document.model import Document
    from sciribe.services.document import DocumentService

    docs = DocumentService.__new__(DocumentService)
    docs.document = Document()
    assert docs.abstract_words == 250  # IEEE Conference states none
    docs.document.abstract_words = 150
    assert docs.abstract_words == 150


def test_template_dialog_shows_the_abstract_length():
    from sciribe.core.latex.templates import get_template
    from sciribe.ui.dialogs.template_facts import opening_field_facts

    facts = dict(opening_field_facts(get_template("ieee-conference")))
    # IEEE leaves it to each conference.
    assert facts["Abstract length"] == "None stated. Sciribe uses up to 250 words"


def test_keywords_read_from_the_reply():
    from sciribe.core.actions import suggest_keywords

    reply = (
        "Here are some keywords:\n\n1. Soil moisture\n- **root growth**\n"
        "* drought, Drought; arid fields.\nKeywords: remote sensing"
    )
    assert suggest_keywords.terms(reply) == [
        "Soil moisture",
        "root growth",
        "drought",
        "arid fields",
        "remote sensing",
    ]
    assert suggest_keywords.terms("土壌水分、根の成長") == ["土壌水分", "根の成長"]


def test_how_many_keywords():
    from sciribe.core.actions import suggest_keywords

    assert suggest_keywords.count_request(None) == "Suggest 4 to 6 keywords."
    assert suggest_keywords.count_request(10) == "Suggest 4 to 6 keywords."
    assert suggest_keywords.count_request(2) == "Suggest at most 2 keywords."
    assert suggest_keywords.count_request(1) == "Suggest at most 1 keyword."
    assert "drought" in suggest_keywords.again(["drought"])


def test_keyword_limit_is_the_papers_or_the_templates_or_7():
    from sciribe.core.actions import suggest_keywords
    from sciribe.core.document.model import Document
    from sciribe.services.document import DocumentService

    assert suggest_keywords.limit_text(5) == "Up to 5"
    assert suggest_keywords.limit_text(None) == "None stated. Sciribe uses up to 7"
    docs = DocumentService.__new__(DocumentService)
    docs.document = Document()
    assert docs.max_keywords == 7  # IEEE Conference states none
    assert "Up to 7 index terms for this paper" in docs.keyword_note()
    docs.document.max_keywords = 5
    assert docs.max_keywords == 5
