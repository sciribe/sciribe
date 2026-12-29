"""Ask (PLAN.md §2.4, §8.5): the reply's kind, the prompt, the parts a request names,
and an answer as paragraphs to insert."""

from sciribe.core.actions import ACTIONS
from sciribe.core.actions.ask import parse_reply
from sciribe.core.ai import prompts
from sciribe.core.ai.context import PaperContext, trim
from sciribe.core.ai.plain import paragraphs, plain_text
from sciribe.core.ai.refer import Section, find_parts, heading_role, with_references, with_roles


def test_ask_is_registered_and_works_offline_with_a_local_model():
    action = ACTIONS.get("ask")
    assert action.result == "ask" and not action.needs_sources


def test_the_reply_says_what_it_is():
    assert parse_reply("ANSWER\nIt holds.") == ("answer", "It holds.")
    assert parse_reply("EDIT\nNew text.") == ("edit", "New text.")
    assert parse_reply("**EDIT**: New text.") == ("edit", "New text.")
    assert parse_reply("Editing helps.") == ("answer", "Editing helps.")
    # While it arrives: not known until the marker can be told.
    assert parse_reply("ED") == (None, "")
    assert parse_reply("ED", final=True) == ("answer", "ED")
    # No marker: an answer, which leaves the text alone.
    assert parse_reply("The claim needs a source.") == ("answer", "The claim needs a source.")
    # Papers (step 8c-2c increment 5): handed to Find citations and Refine & cite.
    assert parse_reply("FIND") == ("find", "")
    assert parse_reply("**CITE**", final=True) == ("cite", "")
    assert parse_reply("Findings are clear.") == ("answer", "Findings are clear.")
    assert parse_reply("CI") == (None, "")
    assert "FIND" in prompts.load("ask").system and "CITE" in prompts.load("ask").system


def test_the_prompt_with_a_selection_and_at_the_cursor():
    prompt = prompts.load("ask")
    with_text = prompt.render(selection="Our method wins.", context="Title: T", request="Why?")
    assert "Our method wins." in with_text and "Why?" in with_text and "Selected text" in with_text
    at_cursor = prompt.render(selection="", context="Title: T", request="Write an intro")
    assert "Nothing is selected" in at_cursor and "Write an intro" in at_cursor
    assert "{request}" not in at_cursor and "ANSWER" in prompt.system and "EDIT" in prompt.system


SECTIONS = [
    Section(1, "Introduction", "Soil dries."),
    Section(1, "Materials and Methods", "We sampled 40 plots."),
    Section(2, "Sampling", "Plots were random."),
    Section(1, "Related Work", "Others measured."),
    Section(1, "Results", "Respiration fell."),
]


def names(request, **kw):
    return [n for n, _ in find_parts(request, SECTIONS, "We study soil.", **kw)]


def test_named_parts_are_found_by_their_headings():
    assert names("shorten the methods section") == ["Materials and Methods"]
    assert names("is this consistent with the related work?") == ["Related Work"]
    assert names("as in the intro") == ["Introduction"]
    assert names("does it match the abstract") == ["Abstract"]
    assert names("compare with section 2.1") == ["Sampling"]
    assert names("see Sec. IV") == ["Results"]
    assert names("make it shorter") == []
    # A section already sent around the selection isn't sent twice.
    assert names("use the results", skip="Results") == []


def test_named_parts_go_into_the_context_and_are_trimmed_last():
    base = PaperContext(title="Soil", abstract="We study soil.", heading="Results", before="x")
    ctx = with_references(base, "check against the abstract and the methods section", SECTIONS)
    assert [n for n, _ in ctx.referenced] == ["Abstract", "Materials and Methods"]
    assert ctx.abstract == ""  # sent once, as a named part
    assert '"Materials and Methods", which the request refers to' in ctx.render()
    long = PaperContext(title="T", outline=[(1, "A")], referenced=[("Methods", "word " * 3000)])
    small = trim(long, 500)
    assert small.size() <= 500 and small.referenced and not small.outline


def test_an_answer_as_paragraphs_to_insert():
    md = "## Why\nThe **claim** is *weak*, $a_i * b_i$.\n\n- one\n- two\n"
    assert paragraphs(md) == ["Why", "The claim is weak, $a_i * b_i$.", "one", "two"]


def test_named_parts_in_other_languages():
    de = [
        Section(1, "Einleitung", "Böden trocknen."),
        Section(1, "Methoden", "Wir beprobten 40 Flächen."),
        Section(2, "Probenahme", "Zufällig."),
        Section(1, "Verwandte Arbeiten", "Andere maßen."),
    ]

    def found(request, sections, language):
        return [n for n, _ in find_parts(request, sections, "Wir untersuchen.", language=language)]

    assert found("Passt das zum Methodenteil?", de, "de-DE") == ["Methoden"]
    assert found("kürze den Abschnitt Methoden", de, "de-DE") == ["Methoden"]
    assert found("wie in Abschnitt 2.1", de, "de-DE") == ["Probenahme"]
    assert found("vergleiche mit den verwandten Arbeiten", de, "de-DE") == ["Verwandte Arbeiten"]
    assert found("stimmt das mit der Zusammenfassung überein?", de, "de-DE") == ["Abstract"]
    assert found("wie in der Intro", de, "de-DE") == ["Einleitung"]
    fr = [Section(1, "Introduction", "x"), Section(1, "Méthodes", "y")]
    assert found("raccourcis la partie méthodes", fr, "fr-FR") == ["Méthodes"]
    assert found("cohérent avec le résumé ?", fr, "fr-FR") == ["Abstract"]
    nb = [Section(1, "Innledning", "x"), Section(1, "Metode", "y"), Section(1, "Resultater", "z")]
    assert found("se avsnitt 3", nb, "nb-NO") == ["Resultater"]
    assert found("samsvarer dette med sammendraget?", nb, "nb-NO") == ["Abstract"]
    ja = [Section(1, "はじめに", "x"), Section(1, "関連研究", "y"), Section(1, "手法", "z")]
    assert found("関連研究の節と一致していますか", ja, "ja-JP") == ["関連研究"]
    assert found("第3節を参考に", ja, "ja-JP") == ["手法"]
    assert found("要旨と合っていますか", ja, "ja-JP") == ["Abstract"]
    # English words work whatever the paper's language.
    assert found("see section 2", de, "de-DE") == ["Methoden"]


ROLE_SECTIONS = [
    Section(1, "Our Setup", "We sampled 40 plots."),
    Section(1, "Findings", "Respiration fell."),
    Section(1, "Study Area", "A boreal forest."),
    Section(1, "Modelling", "We modelled it."),
]


def role_names(request, chosen=(), language="en"):
    sections = with_roles(ROLE_SECTIONS, list(chosen), language)
    return [n for n, _ in find_parts(request, sections, language=language)]


def test_roles_are_detected_as_in_the_word_view():
    assert heading_role("3. Results and Discussion") == "results"
    assert heading_role("Experimental Setup") == "methods"
    assert heading_role("Our Setup") == ""
    assert heading_role("Methoden", "de") == "methods"


def test_named_parts_are_found_by_their_roles():
    chosen = [("Our Setup", "methods"), ("Study Area", "Field sites"), ("Findings", "")]
    # A chosen role, by its main name, with or without "section"; named with its role.
    assert role_names("shorten the methods section", chosen) == ["Our Setup (Methods)"]
    assert role_names("summarise the methods", chosen) == ["Our Setup (Methods)"]
    # A detected role: Findings is results.
    assert role_names("is this in line with the results?", chosen) == ["Findings (Results)"]
    # A custom role, matched as a heading is.
    assert role_names("describe the field sites better", chosen) == ["Study Area (Field sites)"]
    # A role's other names only when named as a part: "approach" is a common word.
    assert role_names("a better approach to this sentence", chosen) == []
    assert role_names("compare with the approach section", chosen) == ["Our Setup (Methods)"]
    # "No role" chosen: not found by the detected role.
    assert role_names("the results", [("Findings", "none")]) == []
    # The paper's language too.
    assert role_names("kürze den Methodenteil", chosen, "de") == ["Our Setup (Methods)"]
    # A short custom role, named as a section; on its own a short word is not enough.
    short = [("Study Area", "bbb")]
    assert role_names("explain me the section bbb", short) == ["Study Area (bbb)"]
    assert role_names("what is in the bbb section?", short) == ["Study Area (bbb)"]
    assert role_names("explain bbb to me", short) == ["Study Area (bbb)"]  # a whole word
    assert role_names("bbbx and abbb", short) == []  # not part of a word
    # A heading found by its own words keeps its plain name.
    assert role_names("the study area", short) == ["Study Area"]


def test_an_answer_copied_as_plain_text():
    answer = (
        "The claim is **plausible**; $R^2 = 0.9$ is high.\n\n"
        "- Check the *methods*.\n  - deeper\n\n1. one\n2. two\n\n## Next\n\n$$x = 1$$"
    )
    assert plain_text(answer) == (
        "The claim is plausible; R^2 = 0.9 is high.\n\n"
        "• Check the methods.\n  • deeper\n1. one\n2. two\n\nNext\n\nx = 1"
    )
