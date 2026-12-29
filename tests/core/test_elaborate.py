from sciribe.core.actions.elaborate import clean_result
from sciribe.core.ai import prompts


def test_clean_result_strips_chatter_and_keeps_outer_spaces() -> None:
    assert clean_result("Here is the expanded passage: New text.", " old ") == " New text. "
    assert clean_result('"Quoted."', "x") == "Quoted."


def test_prompt_contains_selection_and_context() -> None:
    prompt = prompts.load("elaborate")
    user = prompt.render(selection="my passage", context="Title: A paper")
    assert "my passage" in user and "Title: A paper" in user and "for context only" in user
    assert "Expand the passage" in prompt.system
    assert "Add no new claims" in prompt.system  # each would need a source
    assert "for context only" not in prompt.render(selection="my passage", context="")
