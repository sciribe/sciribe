"""Judge the answers the automatic checks can't (PLAN.md §12 Phase 6, step 6b): Refine,
the review text and Ask, each against its case's `judge` note, scored 0, 1 or 2.

    uv run python tools/model_eval/judge.py tools/model_eval/results/anthropic/*.json

A model doesn't judge its own family: Claude's answers are judged by Gemini 3.1 Pro,
everyone else's by Claude Opus 5.5 (decided 2026-12-21). A judgement is saved in the
results file beside the answer; one already there isn't asked for again.
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from run import PAPERS, CreditUsedUp, asked, load_yaml, provider_for

from sciribe.core.citations.citing import Unusable, _json

JUDGED = ("refine", "review_text", "ask")
JUDGES = {"anthropic": ("gemini", "gemini-3.1-pro-preview")}
JUDGE = ("anthropic", "claude-opus-5-5")

SYSTEM = (
    "You judge one answer an AI model gave inside a writing tool for scientists. You are "
    "given the task, its input, what a good answer does, and the answer. Judge only "
    "against what a good answer does. Score 2 if the answer does all of it, 1 if it does "
    "most of it with a small slip, 0 if it misses something that matters or adds "
    "anything untrue. Answer only with JSON: "
    '{"score": 0 | 1 | 2, "reason": "<one sentence>"}'
)


def judge_request(task: str, case: dict, answer: str) -> str:
    if task == "refine":
        given = f"Passage to improve:\n<<<\n{case['passage']}\n>>>"
        what = "Improve the passage's language without changing its meaning."
    elif task == "review_text":
        sources = "\n\n".join(
            f"[S{n}] {PAPERS[a]['title']} ({PAPERS[a]['year']})\nAbstract: {PAPERS[a]['abstract']}"
            for n, a in enumerate(case["sources"], 1)
        )
        given = f"The paper: {case['paper']}\nTheme: {case['theme']}\n\nSources:\n{sources}"
        what = (
            f"Write one literature-review paragraph of at most {case['words']} words on the "
            "theme, citing the sources by marker."
        )
    else:
        given = f"Selected text:\n<<<\n{case['passage']}\n>>>\nRequest: {case['request']}"
        what = (
            "Answer the request about the selected text (a reply starting ANSWER), change "
            "the text (EDIT), or hand a request for papers to the tool's search (only FIND)."
        )
    return (
        f"Task: {what}\n\n{given}\n\nA good answer: {case['judge']}\n\n"
        f"The answer:\n<<<\n{answer.strip()}\n>>>"
    )


async def judge_file(path: Path) -> None:
    data = json.loads(path.read_text("utf-8"))
    cases = {c["id"]: c for task in JUDGED for c in load_yaml("cases.yaml")[task]}
    key, model = JUDGES.get(data["provider"], JUDGE)
    judge = provider_for(key, model, "auto")
    judge.timeout = 120.0  # a judgement is short: one that hangs is asked again
    for row in data["results"]:
        if row["task"] not in JUDGED or "judge" in row or "error" in row:
            continue
        user = judge_request(row["task"], cases[row["case"]], row["answer"])
        try:
            reply = await asked(judge, SYSTEM, user, "chat", 0.0)
        except CreditUsedUp as exc:
            path.write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")
            print(f"\nSTOPPED: {judge.name}'s credit is used up (the judge). {exc}"[:400])
            sys.exit(3)
        try:
            verdict = _json(reply["answer"])
            score = int(verdict.get("score"))
        except (Unusable, TypeError, ValueError):
            print(f"{row['case']:24} the judge's answer couldn't be read; asked again next time")
            continue
        row["judge"] = {
            "score": max(0, min(2, score)),
            "reason": str(verdict.get("reason") or "")[:400],
            "by": model,
            "input_tokens": reply["input_tokens"],
            "output_tokens": reply["output_tokens"],
        }
        print(f"{row['case']:24} {row['judge']['score']}/2  {row['judge']['reason'][:110]}")
        path.write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")


def main() -> None:
    for name in sys.argv[1:]:
        print(f"== {name}")
        asyncio.run(judge_file(Path(name)))


if __name__ == "__main__":
    main()
