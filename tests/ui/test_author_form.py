from sciribe.core.latex.templates import TEMPLATES
from sciribe.ui.dialogs.authors import details_note, prune


def test_the_note_names_what_the_template_prints_and_what_it_has_no_place_for():
    note = details_note(TEMPLATES["ieee-conference"])
    assert note.startswith("IEEE Conference prints the name and email, ORCID and affiliations.")
    assert (
        "no place for membership, corresponding author, equal contribution or funding note" in note
    )


def test_prune_drops_blank_and_unused_affiliations():
    data = {
        "authors": [
            {"name": "A", "affiliations": ["a1", "a2"]},
            {"name": "B", "affiliations": None},
        ],
        "affiliations": [
            {"id": "a1", "department": "", "organisation": "UiS", "city": "", "country": ""},
            {"id": "a2", "department": "", "organisation": "", "city": "", "country": ""},
            {"id": "a3", "department": "X", "organisation": "", "city": "", "country": ""},
        ],
    }
    out = prune(data)
    assert out["authors"][0]["affiliations"] == ["a1"]
    assert out["authors"][1]["affiliations"] is None
    assert [p["id"] for p in out["affiliations"]] == ["a1"]


def test_the_template_dialog_shows_the_opening_fields_from_the_definition():
    from sciribe.ui.dialogs.template_facts import opening_field_facts

    facts = dict(opening_field_facts(TEMPLATES["ieee-conference"]))
    assert facts["Fields, in order"] == "Title · Authors and affiliations · Abstract · Index Terms"
    assert "Index Terms starts with “Index Terms—”" in facts["Labels"]
    assert facts["Index Terms limit"] == "None stated. Sciribe uses up to 7"
    assert facts["Author details printed"] == "Name, email, ORCID and affiliations"
    assert facts["A new author starts with"] == "Name, email and affiliations"
    assert facts["Not printed"].endswith("(IEEEtran ignores \\thanks in conference mode)")
