"""The command palette's matching (P3)."""

from sciribe.ui.dialogs.palette import Command, rank


def cmd(label: str, where: str) -> Command:
    return Command(label, where, item=None, run=lambda: None, soon=None)


COMMANDS = [
    cmd("Normal text", "Format"),
    cmd("Heading 1", "Format"),
    cmd("Insert citation", "Insert"),
    cmd("Blue", "Format › Text colour"),
    cmd("Track changes", "Review"),
    cmd("Show in PDF", "View"),
]


def test_every_word_must_match_name_or_menu():
    assert [c.label for c in rank(COMMANDS, "colour blue")] == ["Blue"]
    assert [c.label for c in rank(COMMANDS, "format")][:2] == ["Normal text", "Heading 1"]
    assert rank(COMMANDS, "nothing like it") == []


def test_names_starting_with_what_was_typed_come_first():
    assert rank(COMMANDS, "t")[0].label == "Track changes"
    assert rank(COMMANDS, "pdf")[0].label == "Show in PDF"


def test_empty_query_keeps_the_menu_order():
    assert rank(COMMANDS, "  ") == COMMANDS
