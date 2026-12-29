"""The model tests' report (PLAN.md §12 Phase 6, step 6b): each model and thinking
setting, its score per task (0 to 1) and in all, and the tokens and time it took.

    uv run python tools/model_eval/score.py

A judged answer (Refine, the review text, Ask) counts its automatic checks and the
judge's score equally; until it is judged, the checks alone.
"""

from __future__ import annotations

import json

from run import HERE, TASKS


def case_score(row: dict) -> float:
    auto = float(row["check"].get("score") or 0.0)
    if "judge" in row:
        return (auto + row["judge"]["score"] / 2) / 2
    return auto


def summary(data: dict) -> dict:
    rows = data["results"]
    tasks = {}
    for task in TASKS:
        mine = [case_score(r) for r in rows if r["task"] == task]
        if mine:
            tasks[task] = sum(mine) / len(mine)
    answered = [r for r in rows if "error" not in r]
    return {
        "model": data["model"],
        "provider": data["provider"],
        "thinking": data["thinking"],
        "tasks": tasks,
        "score": sum(tasks.values()) / len(tasks) if tasks else 0.0,
        "errors": len(rows) - len(answered),
        "judged": sum("judge" in r for r in rows),
        "input_tokens": sum(r.get("input_tokens", 0) for r in answered),
        "output_tokens": sum(r.get("output_tokens", 0) for r in answered),
        "seconds": sum(r.get("seconds", 0) for r in answered),
        "cases": len(rows),
    }


def main() -> None:
    files = sorted((HERE / "results").glob("*/*.json"))
    short = {"find_claims": "find", "judge_papers": "judge", "name_papers": "name",
             "refine": "refine", "review_text": "review", "ask": "ask"}  # fmt: skip
    head = ["model", "thinking", *short.values(), "all", "errors", "in tok", "out tok", "s/case"]
    print("| " + " | ".join(head) + " |")
    print("|" + "---|" * len(head))
    for path in files:
        s = summary(json.loads(path.read_text("utf-8")))
        cells = [s["model"], s["thinking"]]
        cells += [f"{s['tasks'][t]:.2f}" if t in s["tasks"] else "" for t in short]
        cells += [
            f"{s['score']:.2f}",
            str(s["errors"]),
            str(s["input_tokens"]),
            str(s["output_tokens"]),
            f"{s['seconds'] / max(1, s['cases'] - s['errors']):.1f}",
        ]
        print("| " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
