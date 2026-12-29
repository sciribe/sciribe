"""The picker's marks from the model tests (PLAN.md §12 Phase 6, step 6e-2): each tested
model's score at the settings Thinking *Auto* uses, its stars, and its cost per 1,000
tasks ($) or, for a model on this computer, its speed. Prints the `verified:` section of
sciribe/core/ai/models_catalog.yaml.

    uv run python tools/model_eval/marks.py

Auto (step 6e-1): cloud models Off for finding, judging, naming and Ask, their own
thinking for Refine and the review text; local models Off for everything. A task not
run at the setting Auto uses is taken from the other setting.
"""

from __future__ import annotations

import json
import statistics

from run import HERE
from score import case_score

STARS = ((0.94, 3), (0.85, 2), (0.0, 1))  # agreed with the user 2026-12-21
COST = ((1.5, 1), (5.0, 2), (float("inf"), 3))  # USD per 1,000 tasks
SPEED = ((5.0, "fast"), (10.0, "medium"), (float("inf"), "slow"))  # seconds an answer
WRITING = ("refine", "review_text")
# USD per million input / output tokens, as the providers listed them on 2026-12-21
# (Gemini 3.8 Flash at its price from 2027-01-01; Gemini 3.5 Flash unpriced: being retired).
PRICES = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
    "gemini-3.1-pro-preview": (2.0, 12.0),
    "gemini-3.8-flash": (1.50, 7.50),
    "gpt-6.2-sol": (2.0, 10.0),
    "gpt-5.4-mini": (0.75, 4.50),
    "grok-4.6": (2.0, 6.0),
    "grok-4.3": (1.25, 2.50),
}


def first(table, value):
    return next(mark for limit, mark in table if value >= limit or limit == float("inf"))


def band(table, value):
    """The mark of the first band whose upper limit is above the value."""
    return next(mark for limit, mark in table if value < limit)


def auto_rows(provider: str, model: str) -> list[dict]:
    """The model's answers at the settings Auto uses, one per case."""
    runs = {}
    for thinking in ("default", "off"):
        path = HERE / "results" / provider / f"{model.replace(':', '_')}-{thinking}.json"
        if path.exists():
            runs[thinking] = {r["case"]: r for r in json.loads(path.read_text("utf-8"))["results"]}
    cases = {c for rows in runs.values() for c in rows}
    chosen = []
    for case in sorted(cases):
        row = next(r[case] for r in runs.values() if case in r)
        wanted = "default" if provider != "ollama" and row["task"] in WRITING else "off"
        other = "off" if wanted == "default" else "default"
        chosen.append(runs.get(wanted, {}).get(case) or runs[other][case])
    return chosen


def marks(provider: str, model: str) -> dict:
    rows = auto_rows(provider, model)
    tasks: dict[str, list[float]] = {}
    for r in rows:
        tasks.setdefault(r["task"], []).append(case_score(r))
    score = statistics.mean(statistics.mean(v) for v in tasks.values())
    out: dict = {"score": round(score, 2), "stars": first(STARS, score)}
    answered = [r for r in rows if "error" not in r]
    if provider == "ollama":
        seconds = statistics.median(r["seconds"] for r in answered)
        out |= {"seconds": round(seconds, 1), "speed": band(SPEED, seconds)}
    elif model in PRICES:
        inp, outp = PRICES[model]
        usd = sum(r["input_tokens"] * inp + r["output_tokens"] * outp for r in answered)
        per_1000 = usd / 1e6 / len(answered) * 1000
        out |= {"usd_per_1000": round(per_1000, 2), "cost": band(COST, per_1000)}
    return out


def main() -> None:
    print("verified:")
    for folder in sorted((HERE / "results").iterdir()):
        models = sorted({p.stem.rsplit("-", 1)[0] for p in folder.glob("*.json")})
        print(f"  {folder.name}:")
        for name in models:
            data = json.loads(next(folder.glob(f"{name}-*.json")).read_text("utf-8"))
            m = marks(folder.name, data["model"])
            fields = ", ".join(f"{k}: {v}" for k, v in m.items())
            print(f'    "{data["model"]}": {{{fields}}}')


if __name__ == "__main__":
    main()
