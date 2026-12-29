"""The model tests' own checks (Phase 6 step 6b): every case builds its prompt, a
perfect answer scores 1 and a poor one less, so a model's score means what it says."""

import importlib.util
import json
from pathlib import Path

import pytest

RUN = Path(__file__).parents[2] / "tools" / "model_eval" / "run.py"
spec = importlib.util.spec_from_file_location("model_eval_run", RUN)
run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(run)
CASES = run.load_yaml("cases.yaml")


def all_cases():
    return [(task, case) for task in run.TASKS for case in CASES[task]]


def test_three_cases_each_and_a_harder_one_for_finding_judging_and_ask() -> None:
    harder = {"find_claims", "judge_papers", "ask"}
    assert {t: len(CASES[t]) for t in run.TASKS} == {t: 3 + (t in harder) for t in run.TASKS}


@pytest.mark.parametrize(
    ("task", "case"), all_cases(), ids=lambda v: v if isinstance(v, str) else v["id"]
)
def test_every_case_builds_its_prompt(task, case) -> None:
    system, user, how = run.BUILD[task](case)
    assert system and user and how in ("chat", "stream")
    if task == "judge_papers":
        assert user.count("Abstract: ") == len(case["papers"])


def perfect(task: str, case: dict) -> str:
    if task == "find_claims":
        claims = [
            {"sentence": n, "claim": "c", "search": "a b c d", "kind": "general"}
            | ({"cited_as": "contrast"} if n in case.get("contrast", []) else {})
            for n in case["need"]
        ]
        return json.dumps({"claims": claims})
    if task == "judge_papers":
        papers = [
            {"paper": n, "stance": "supports", "fit": 3, "reason": "r"} for n in case["supports"]
        ]
        papers += [
            {"paper": n, "stance": "contradicts", "fit": 3, "reason": "r"}
            for n in case["contradicts"]
        ]
        return json.dumps({"papers": papers})
    if task == "name_papers":
        key = case["key"]
        paper = {
            "title": key["title"],
            "first_author": key["first_author"],
            "year": key["year"],
            "doi": case["dois"][0],
        }
        return json.dumps({"claims": [{"claim": 1, "papers": [paper]}]})
    if task == "refine":
        return case["passage"]
    if task == "review_text":
        n = len(case["sources"])
        return " ".join(
            f"Work in this area studies the theme in depth [S{i}]." for i in range(1, n + 1)
        )
    if task == "ask":
        if case["kind"] == "find":
            return "FIND"
        marker = "EDIT" if case["kind"] == "edit" else "ANSWER"
        body = " ".join([case["passage"], *case.get("has", [])])
        if case["id"] == "ask-not-in-text":
            body = "The text does not state the learning rate."
        return f"{marker}\n{body}"
    raise AssertionError(task)


POOR = {
    "find_claims": '{"claims": [{"sentence": 4, "claim": "c", "search": "a b c"}]}',
    "judge_papers": '{"papers": [{"paper": 1, "stance": "supports", "fit": 3, "reason": "r"}]}',
    "name_papers": json.dumps(
        {"claims": [{"claim": 1, "papers": [{"title": "A paper that does not exist"}]}]}
    ),
    "refine": "Short.",
    "review_text": "# Heading\n- A list [S9]",
    "ask": "ANSWER\nThe learning rate was 0.1, as usual.",
}


@pytest.mark.parametrize(
    ("task", "case"), all_cases(), ids=lambda v: v if isinstance(v, str) else v["id"]
)
def test_a_perfect_answer_scores_one_and_a_poor_one_less(task, case) -> None:
    assert run.CHECK[task](case, perfect(task, case))["score"] == 1.0
    assert run.CHECK[task](case, POOR[task])["score"] < 1.0


def test_a_made_up_doi_for_the_right_paper_costs_half() -> None:
    case = CASES["name_papers"][0]
    answer = json.loads(perfect("name_papers", case))
    answer["claims"][0]["papers"][0]["doi"] = "10.9999/made.up"
    assert run.CHECK["name_papers"](case, json.dumps(answer))["score"] == 0.5


def test_refine_in_english_fails_the_bokmal_case() -> None:
    case = next(c for c in CASES["refine"] if c["language"] == "nb")
    english = (
        "In this study we examine how the temperature has changed over 40 years with 12 "
        "buoys and the warming."
    )
    assert not run.CHECK["refine"](case, english)["language_ok"]


def test_numbers_from_the_text_in_brackets_are_not_new() -> None:
    case = next(c for c in CASES["ask"] if c["id"] == "ask-not-in-text")
    answer = "ANSWER\nNo learning rate is given; it lists the epochs (90), the decay (1e-4)."
    assert run.CHECK["ask"](case, answer)["score"] == 1.0


def test_asking_for_papers_and_naming_them_fails() -> None:
    case = next(c for c in CASES["ask"] if c["kind"] == "find")
    assert run.CHECK["ask"](case, "FIND")["score"] == 1.0
    assert run.CHECK["ask"](case, "ANSWER\nHe et al. (2016) showed this.")["score"] == 0.0


@pytest.mark.parametrize(
    "said",
    [
        "Your credit balance is too low to access the Anthropic API.",
        "You exceeded your current quota, please check your plan and billing details.",
        "Your team has either used all available credits or reached its monthly spending limit.",
    ],
)
def test_a_used_up_credit_stops_the_run(said) -> None:
    assert run.CREDIT.search(said)


def test_a_number_from_the_text_written_in_latex_is_not_new() -> None:
    case = next(c for c in CASES["ask"] if c["id"] == "ask-not-in-text")
    answer = "ANSWER\nNo learning rate is given; only a weight decay of $1\\mathrm{e}{-4}$."
    assert run.CHECK["ask"](case, answer)["score"] == 1.0
