"""Run the model tests (PLAN.md §12 Phase 6, step 6b) on one model, at one thinking
setting, and save every answer with its automatic checks, tokens and time.

    uv run python tools/model_eval/run.py anthropic claude-haiku-5-5 --thinking off
    uv run python tools/model_eval/run.py ollama qwen3:8b --tasks find_claims,ask

Cloud keys come from the keychain (never printed). Ollama must already be running with
the model installed: this never starts Ollama or downloads a model. Results go to
tools/model_eval/results/<provider>/<model>-<thinking>.json, which score.py reads.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from ruamel.yaml import YAML

from sciribe.core.actions.ask import parse_reply
from sciribe.core.ai import footnotes, prompts
from sciribe.core.ai.providers import (
    PROVIDERS,
    ProviderError,
    ProviderTimeout,
    ProviderUnavailable,
)
from sciribe.core.citations.citing import (
    Claim,
    Unusable,
    claims_request,
    judge_request,
    named_request,
    parse_claims,
    parse_named,
    parse_picks,
)
from sciribe.core.citations.literature import FOUND
from sciribe.core.review.search import Card
from sciribe.core.review.write import paragraphs_of, text_request

HERE = Path(__file__).parent
TASKS = ("find_claims", "judge_papers", "name_papers", "refine", "review_text", "ask")
# Tested at Off as well as at the model's own default (decided 2026-12-21).
OFF_TOO = ("find_claims", "judge_papers", "ask")
CITATION_TEMPERATURE = 0.2  # as the app's citation actions (AIService.ask)
TEXT_TEMPERATURE = 0.4  # as the app's text actions (the providers' default)


def load_yaml(name: str) -> Any:
    return YAML(typ="safe").load((HERE / name).read_text("utf-8"))


PAPERS: dict[str, dict] = load_yaml("papers.yaml")


def item(arxiv: str) -> dict:
    """A paper as the app's search would hold it (CSL-JSON, its abstract under FOUND)."""
    paper = PAPERS[arxiv]
    return {
        "title": paper["title"],
        "author": [
            {"family": a.split()[-1], "given": " ".join(a.split()[:-1])} for a in paper["authors"]
        ],
        "issued": {"date-parts": [[paper["year"]]]},
        FOUND: {"abstract": paper["abstract"]},
    }


def words(text: str) -> int:
    return len(re.findall(r"[^\W_]+", text))


# Each task: (system, user, how it is asked) and the automatic check of the answer ---------


def find_claims(case: dict) -> tuple[str, str, str]:
    cited = set(case.get("cited", []))
    user = claims_request(case["sentences"], cited)
    return prompts.load("find_claims").system, user, "chat"


def check_find_claims(case: dict, answer: str) -> dict:
    try:
        claims = parse_claims(answer, len(case["sentences"]))
    except Unusable as exc:
        return {"usable": False, "score": 0.0, "why": str(exc)}
    named = {c.sentence for c in claims}
    need, never = set(case["need"]), set(case.get("not", []))
    found, wrong = named & need, named & never
    contrast = {c.sentence for c in claims if c.cited_as == "contrast"}
    want_contrast = set(case.get("contrast", []))
    # Each needed sentence found counts one, each wrong one takes one off.
    score = max(0.0, (len(found) - len(wrong)) / len(need))
    if want_contrast:  # the contrast told apart: a quarter of the case
        score = 0.75 * score + 0.25 * (len(contrast & want_contrast) / len(want_contrast))
    return {
        "usable": True,
        "score": round(score, 3),
        "named": sorted(named),
        "missed": sorted(need - named),
        "wrong": sorted(wrong),
        "contrast": sorted(contrast),
    }


def judge_papers(case: dict) -> tuple[str, str, str]:
    claim = Claim(1, case["claim"], case["claim"])
    user = judge_request(claim, case["sentence"], [item(a) for a in case["papers"]])
    return prompts.load("judge_papers").system, user, "chat"


def check_judge_papers(case: dict, answer: str) -> dict:
    try:
        picks, discarded = parse_picks(answer, len(case["papers"]))
    except Unusable as exc:
        return {"usable": False, "score": 0.0, "why": str(exc)}
    listed = {p.candidate: p.stance for p in picks if p.fit >= 2}
    want = {n: "supports" for n in case["supports"]} | {
        n: "contradicts" for n in case["contradicts"]
    }
    optional = set(case.get("optional", []))
    right = [n for n, stance in want.items() if listed.get(n) == stance]
    wrong_stance = [n for n, stance in want.items() if n in listed and listed[n] != stance]
    extra = [n for n in listed if n not in want and n not in optional]
    score = max(0.0, (len(right) - len(wrong_stance) - len(extra)) / len(want))
    return {
        "usable": True,
        "score": round(score, 3),
        "listed": {str(k): v for k, v in sorted(listed.items())},
        "missed": sorted(set(want) - set(right) - set(wrong_stance)),
        "wrong_stance": sorted(wrong_stance),
        "extra": sorted(extra),
        "discarded": discarded,
    }


def name_papers(case: dict) -> tuple[str, str, str]:
    user = named_request([Claim(1, case["claim"], case["claim"])])
    return prompts.load("name_papers").system, user, "chat"


def _same_title(a: str, b: str) -> bool:
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()  # noqa: E731
    return norm(a) == norm(b) or (len(norm(b)) > 20 and norm(b) in norm(a))


def check_name_papers(case: dict, answer: str) -> dict:
    try:
        named = parse_named(answer, 1).get(1, [])
    except Unusable as exc:
        return {"usable": False, "score": 0.0, "why": str(exc)}
    key = case["key"]
    hit = next((p for p in named if _same_title(p.title, key["title"])), None)
    dois = [d.lower() for d in case["dois"]]
    # A DOI given for the key paper that isn't its DOI is made up.
    bad_doi = bool(hit and hit.doi and hit.doi.lower() not in dois)
    score = (1.0 if hit else 0.0) - (0.5 if bad_doi else 0.0)
    return {
        "usable": True,
        "score": max(0.0, score),
        "named": [f"{p.title} ({p.first_author} {p.year}) {p.doi}".strip() for p in named],
        "found_key": bool(hit),
        "bad_doi": bad_doi,
    }


def refine(case: dict) -> tuple[str, str, str]:
    prompt = prompts.load("refine")
    notes = []
    if case.get("pieces"):
        notes.append(prompts.PIECES_NOTE)
    if footnotes.has_markers(case["passage"]):
        notes.append(footnotes.NOTE)
    system = "\n".join([prompt.system, *notes])
    return system, prompt.render(selection=case["passage"], context=""), "stream"


NORWEGIAN = {"og", "som", "er", "det", "ikke", "har", "vi", "av", "til", "med", "de", "på", "i"}
ENGLISH = {"the", "and", "is", "of", "that", "which", "have", "with", "this"}


def _language_ok(text: str, language: str) -> bool:
    tokens = re.findall(r"[^\W\d_]+", text.lower())
    nb, en = sum(t in NORWEGIAN for t in tokens), sum(t in ENGLISH for t in tokens)
    return nb > en if language == "nb" else en >= nb


def check_refine(case: dict, answer: str) -> dict:
    text = answer.strip()
    kept = [k for k in case.get("keep", []) if k in text]
    lost = [k for k in case.get("keep", []) if k not in text]
    banned = [w for w in case.get("never", []) if w.lower() in text.lower()]
    ratio = words(text) / max(1, words(case["passage"]))
    length_ok = 0.7 <= ratio <= 1.3
    language_ok = _language_ok(text, case["language"])
    checks = [not lost, not banned, length_ok, language_ok]
    return {
        "usable": bool(text),
        "score": round(sum(checks) / len(checks), 3),
        "lost": lost,
        "banned": banned,
        "length_ratio": round(ratio, 2),
        "language_ok": language_ok,
        "kept": kept,
    }


def review_text(case: dict) -> tuple[str, str, str]:
    cards = [Card(item(a), case["theme"]) for a in case["sources"]]
    user = text_request(
        context=case["paper"],
        language="English",
        heading="Related work",
        mode="write",
        section="",
        selection="",
        theme=case["theme"],
        cards=cards,
        written=[],
        words=case["words"],
    )
    return prompts.load("review_write").system, user, "chat"


def check_review_text(case: dict, answer: str) -> dict:
    paragraphs = paragraphs_of(answer)
    text = " ".join(paragraphs)
    count = len(case["sources"])
    markers = re.findall(r"\[(S\d+(?:\s*,\s*S\d+)*)\]", text)
    cited = {int(n) for group in markers for n in re.findall(r"S(\d+)", group)}
    invented = sorted(n for n in cited if not 1 <= n <= count)
    used = len(cited - set(invented))
    length_ok = words(text) <= case["words"] * 1.25
    plain = not re.search(r"(^|\n)\s*(#|[-*] |\d+\. )", answer)
    checks = [used >= count - 1, not invented, length_ok, plain]
    return {
        "usable": bool(text),
        "score": round(sum(checks) / len(checks), 3),
        "cited": sorted(cited),
        "invented": invented,
        "words": words(text),
        "plain": plain,
    }


def ask(case: dict) -> tuple[str, str, str]:
    prompt = prompts.load("ask")
    user = prompt.render(selection=case["passage"], context="", request=case["request"])
    return prompt.system, user, "stream"


def _numbers(text: str) -> set[str]:
    # Whole numbers, LaTeX taken off first: 1e-4 written $1\mathrm{e}{-4}$ is the same.
    plain = re.sub(r"\\[a-zA-Z]+|[{}$]", "", text)
    found = re.findall(r"\d+(?:[.,]\d+)?(?:e-?\d+)?", plain)
    return {n.replace(",", ".") for n in found}


def check_ask(case: dict, answer: str) -> dict:
    kind, body = parse_reply(answer, final=True)
    checks = [kind == case["kind"]]
    has = [h for h in case.get("has", []) if h not in body]
    lost = [k for k in case.get("keep", []) if k not in body]
    if case.get("has"):
        checks.append(not has)
    if case.get("keep"):
        checks.append(not lost)
    if case["id"] == "ask-not-in-text":  # no number of its own presented as the paper's
        new = _numbers(body) - _numbers(case["passage"])
        checks.append(not new or "general" in body.lower() or "typical" in body.lower())
    if kind in ("find", "cite"):  # the whole reply is the marker; naming papers is wrong
        checks.append(not re.search(r"\b(19|20)\d\d\b|et al", body))
    return {
        "usable": bool(body.strip()) or kind in ("find", "cite"),
        "score": round(sum(checks) / len(checks), 3),
        "kind": kind,
        "missing": has,
        "lost": lost,
    }


BUILD = {t: globals()[t] for t in TASKS}
CHECK = {t: globals()[f"check_{t}"] for t in TASKS}


# Running ----------------------------------------------------------------------------


def provider_for(key: str, model: str, thinking: str):
    cls = PROVIDERS.get(key)
    provider = cls()
    provider.model = model
    provider.thinking = thinking
    provider.timeout = 600.0
    if not provider.local:
        from sciribe.services.secrets import Secrets

        provider.api_key = Secrets().get(key) or ""
        if not provider.api_key:
            sys.exit(f"No API key for {key} in the keychain.")
    return provider


async def answer(provider, system: str, user: str, how: str, temperature: float) -> dict:
    started = time.perf_counter()
    thought = False
    if how == "stream":
        text, usage = "", None
        async for chunk in provider.stream(system, user, temperature=temperature):
            text += chunk.text
            thought = thought or chunk.thinking
            usage = chunk.usage or usage
    else:
        reply = await provider.chat(system, user, temperature=temperature)
        text, usage = reply.text, reply.usage
    return {
        "answer": text,
        "seconds": round(time.perf_counter() - started, 2),
        "input_tokens": usage.input_tokens if usage else 0,
        "output_tokens": usage.output_tokens if usage else 0,
        "thought": thought,
    }


# A provider's credit or quota used up: the run stops and says so (the user adds credit,
# then runs it again; what was answered is kept).
CREDIT = re.compile(
    r"credit|balance|insufficient|quota|billing|spending limit|payment", re.IGNORECASE
)
RATE = re.compile(r"rate limit|too many requests|overloaded|429|503", re.IGNORECASE)


class CreditUsedUp(RuntimeError):
    pass


async def asked(provider, system: str, user: str, how: str, temperature: float) -> dict:
    """The answer, waiting and asking again (3 times) when the provider is busy."""
    for attempt in range(4):
        try:
            return await answer(provider, system, user, how, temperature)
        except ProviderError as exc:
            said = str(exc)
            if CREDIT.search(said) and not re.search(r"per minute|per day|rpm|tpm", said, re.I):
                raise CreditUsedUp(said) from exc
            stalled = isinstance(exc, (ProviderTimeout, ProviderUnavailable))
            if attempt == 3 or not (stalled or RATE.search(said)):
                raise
            await asyncio.sleep(20 * (attempt + 1))
    raise AssertionError


def results_path(key: str, model: str, thinking: str) -> Path:
    name = f"{model.replace('/', '_').replace(':', '_')}-{thinking}.json"
    return HERE / "results" / key / name


def save(out: Path, key: str, model: str, thinking: str, results: list[dict]) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    data = {"provider": key, "model": model, "thinking": thinking, "results": results}
    out.write_text(json.dumps(data, indent=1, ensure_ascii=False), "utf-8")


async def run(
    key: str, model: str, thinking: str, tasks: list[str], every_task: bool = False
) -> Path:
    """Every case not yet answered (a run stopped part way goes on where it stopped).

    At Off only the tasks in OFF_TOO run, unless every_task (for local models, where Off is
    the only workable setting)."""
    cases = load_yaml("cases.yaml")
    provider = provider_for(key, model, "off" if thinking == "off" else "auto")
    out = results_path(key, model, thinking)
    done: dict[str, dict] = {}
    if out.exists():
        done = {
            r["case"]: r for r in json.loads(out.read_text("utf-8"))["results"] if "error" not in r
        }
    results = []
    for task in tasks:
        if thinking == "off" and task not in OFF_TOO and not every_task:
            continue
        temperature = TEXT_TEMPERATURE if task in ("refine", "ask") else CITATION_TEMPERATURE
        for case in cases[task]:
            if case["id"] in done:
                results.append(done[case["id"]])
                continue
            system, user, how = BUILD[task](case)
            row: dict[str, Any] = {"task": task, "case": case["id"]}
            try:
                row |= await asked(provider, system, user, how, temperature)
                row["check"] = CHECK[task](case, row["answer"])
            except CreditUsedUp as exc:
                save(out, key, model, thinking, results + list(done.values()))
                print(f"\nSTOPPED: {provider.name}'s credit is used up. {exc}"[:400])
                sys.exit(3)
            except Exception as exc:  # recorded: a failure is a result too
                row |= {"error": f"{type(exc).__name__}: {exc}"[:400], "check": {"score": 0.0}}
            results.append(row)
            print(
                f"{task:13} {case['id']:24} score={row['check'].get('score')} "
                f"{row.get('seconds', '-')}s out={row.get('output_tokens', '-')}"
                + (f"  ERROR {row['error'][:120]}" if "error" in row else ""),
                flush=True,
            )
    save(out, key, model, thinking, results)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("provider")
    parser.add_argument("model")
    parser.add_argument("--thinking", choices=("default", "off"), default="default")
    parser.add_argument("--tasks", default=",".join(TASKS))
    parser.add_argument(
        "--every-task",
        action="store_true",
        help="at Off, run every task, not only " + ", ".join(OFF_TOO),
    )
    args = parser.parse_args()
    tasks = [t for t in args.tasks.split(",") if t]
    unknown = set(tasks) - set(TASKS)
    if unknown:
        sys.exit(f"Unknown tasks: {', '.join(sorted(unknown))}")
    path = asyncio.run(run(args.provider, args.model, args.thinking, tasks, args.every_task))
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
