"""Which models suit Sciribe's AI actions, and the best few to offer (PLAN.md §8.4).

Ratings come from our catalog (models_catalog.yaml); the checks from what the
provider says about each model (size, context, whether it writes text) and this
computer's memory. A model the catalog doesn't know is *Not rated*; its size only
orders it, and is never shown as a verdict.

Models Sciribe has tested (Phase 6 step 6e-2) get two marks instead of a rating: a
score bar for quality (●●● / ●●○ / ●○○, as in the Literature panel) and $ / $$ / $$$
for cost, or a speed for a model on this computer; one per provider is *Recommended*,
and is the model chosen by default.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from functools import cache
from pathlib import Path

from ruamel.yaml import YAML

from sciribe.core.text import tx

CATALOG_FILE = Path(__file__).with_name("models_catalog.yaml")
TIERS = ("good", "fair", "weak")
LABELS = {
    "good": tx("ranking.good"),
    "fair": tx("ranking.fair"),
    "weak": tx("ranking.weak"),
    None: tx("ranking.not_rated"),
}
TOP = 5  # the picker shows the best few; the rest under Show all
SPEEDS = {
    "fast": tx("ranking.fast"),
    "medium": tx("ranking.medium"),
    "slow": tx("ranking.slow"),
}  # on the test computer
SMALL_B = 3.0  # below this a model is small for citations
SHORT_CONTEXT = 8192  # tokens; less cuts long text
MEMORY_SHARE = 0.75  # a model larger than this share of the memory is too large


@dataclass(frozen=True)
class ModelInfo:
    name: str
    params_b: float | None = None  # billions of parameters
    size_bytes: int | None = None  # the download / memory size
    context: int | None = None  # tokens the model can read at once
    writes_text: bool = True  # False for embedding models
    installed: bool = True  # False: a tested Ollama model offered for download (6e-3)


@dataclass(frozen=True)
class Assessment:
    name: str
    tier: str | None = None  # good, fair, weak; None: not rated
    note: str = ""
    warnings: tuple[str, ...] = ()
    hidden: bool = False
    too_large: bool = False
    # Tested by Sciribe (step 6e-2): stars 1–3, cost 1–3 ($), or a local model's speed.
    stars: int | None = None
    cost: int | None = None
    speed: str | None = None
    score: float | None = None
    usd_per_1000: float | None = None
    seconds: float | None = None
    recommended: bool = False

    @property
    def verified(self) -> bool:
        return self.stars is not None

    @property
    def marks(self) -> str:
        """The two marks, e.g. *●●● · $* or *●○○ · Fast*; empty for an untested model."""
        if not self.verified:
            return ""
        bar = "●" * self.stars + "○" * (3 - self.stars)
        second = "$" * self.cost if self.cost else SPEEDS.get(self.speed or "", "")
        return f"{bar} · {second}" if second else bar

    expensive: bool = False  # an untested cloud model known to cost much (step 6e-3)
    download_gb: float | None = None  # not installed: downloaded when chosen (step 6e-3)

    @property
    def label(self) -> str:
        if self.verified:
            label = tx("ranking.recommended", marks=self.marks) if self.recommended else self.marks
            if self.download_gb:
                label += f" · download {self.download_gb:g} GB"
            return label
        parts = [tx("ranking.not_verified")]
        if self.tier:
            parts.append(LABELS[self.tier])
        if self.expensive:
            parts.append(tx("ranking.can_be_expensive"))
        return " · ".join(parts)

    @property
    def tier_class(self) -> str:
        """The colour of the label: *verified*, a tier, *large* or *none*."""
        if self.too_large:
            return "large"
        return "verified" if self.verified else "none"

    @property
    def summary(self) -> str:
        """The label with the note and warnings, e.g. *Weak: fine for Explain, …*."""
        if self.verified:
            parts = [tx("ranking.tested_score", score=f"{self.score:.2f}")]
            if self.usd_per_1000 is not None:
                parts.append(tx("ranking.usd_per_1000", usd=f"{self.usd_per_1000:g}"))
            if self.seconds is not None:
                parts.append(tx("ranking.seconds_an_answer", seconds=f"{self.seconds:g}"))
            if self.recommended:
                parts.append(tx("ranking.the_recommended_model"))
            return "; ".join([", ".join(parts), *self.warnings])
        if self.tier is None:
            text = tx("ranking.not_rated_test_it")
        else:
            tier = LABELS[self.tier]
            text = f"{tier}: {self.note[:1].lower()}{self.note[1:]}" if self.note else tier
        text = tx("ranking.not_verified_by_sciribe_results", text=text)
        return "; ".join([text, *self.warnings])


@dataclass
class Ranking:
    top: list[Assessment] = field(default_factory=list)  # the main list
    rest: list[Assessment] = field(default_factory=list)  # *Advanced (at your own risk)*
    hidden: list[Assessment] = field(default_factory=list)
    rated: str = ""  # the catalog's date, e.g. 2026-12
    tested: str = ""  # when Sciribe's model tests were run, e.g. 2026-12-21

    def note(self, local: bool) -> str:
        """What the marks mean, under the list."""
        if any(a.verified for a in self.shown):
            second = (
                tx("ranking.speed_on_the_test_computer") if local else tx("ranking.cost_per_task")
            )
            return tx("ranking.quality_sciribe_s_tests_of", second=second, tested=self.tested)
        return tx("ranking.ratings_as_of", rated=self.rated) if self.rated else ""

    @property
    def shown(self) -> list[Assessment]:
        return self.top + self.rest


@cache
def catalog() -> dict:
    return YAML(typ="safe").load(CATALOG_FILE.read_text("utf-8"))


def params_from_text(text: str) -> float | None:
    """Billions of parameters from "7.6B", "494M" or a tag such as "qwen3:8b", "e4b"."""
    match = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s*([bm])\b", text.lower())
    if not match:
        return None
    value = float(match.group(1))
    return value / 1000 if match.group(2) == "m" else value


def recommended_model(provider: str, memory_bytes: int | None = None) -> str | None:
    """The model chosen by default and marked *Recommended* for a provider; for Ollama
    the first that fits this computer's memory (the smallest when it is unknown)."""
    pick = catalog().get("recommended_model", {}).get(provider)
    if not isinstance(pick, list):
        return pick
    memory_gb = memory_bytes / 1024**3 if memory_bytes else None
    for entry in pick:
        if memory_gb and entry["memory_gb"] <= memory_gb:
            return entry["name"]
    return pick[-1]["name"] if pick else None


def _tested(provider: str, name: str) -> dict | None:
    tested = catalog().get("verified", {}).get(provider, {})
    return tested.get(name) or tested.get(name.removesuffix(":latest"))


def assess(provider: str, info: ModelInfo, memory_bytes: int | None = None) -> Assessment:
    name = info.name.lower()
    if not info.writes_text:
        return Assessment(info.name, hidden=True)
    params = info.params_b if info.params_b is not None else params_from_text(name)
    tier, note = None, ""
    expensive = any(fnmatchcase(name, p) for p in catalog().get("expensive", {}).get(provider, []))
    for rule in catalog().get(provider, []):
        if not fnmatchcase(name, rule["match"]):
            continue
        if params is not None and (
            params < rule.get("min_b", 0) or params > rule.get("max_b", float("inf"))
        ):
            continue
        if params is None and ("min_b" in rule or "max_b" in rule):
            continue
        if rule.get("hide"):
            return Assessment(info.name, hidden=True)
        tier, note = rule.get("tier"), rule.get("note", "")
        break
    warnings: list[str] = []
    if tier is None and params is not None and params < SMALL_B:
        warnings.append(tx("ranking.a_small_model_expect_weak"))
    if info.context and info.context < SHORT_CONTEXT:
        warnings.append(f"Reads only {info.context:,} tokens at once")
    too_large = bool(
        memory_bytes and info.size_bytes and info.size_bytes > memory_bytes * MEMORY_SHARE
    )
    if too_large:
        warnings.append(tx("ranking.too_large_for_this_computer"))
    tested = _tested(provider, name)
    if tested:
        return Assessment(
            info.name,
            tier,
            note,
            tuple(w for w in warnings if not w.startswith("A small model")),
            too_large=too_large,
            stars=tested["stars"],
            cost=tested.get("cost"),
            speed=tested.get("speed"),
            score=tested.get("score"),
            usd_per_1000=tested.get("usd_per_1000"),
            seconds=tested.get("seconds"),
            recommended=name.removesuffix(":latest") == recommended_model(provider, memory_bytes),
            download_gb=None if info.installed else round((info.size_bytes or 0) / 1024**3, 1),
        )
    if provider != "ollama":
        warnings.append(
            tx("ranking.can_be_expensive")
            if expensive
            else tx("ranking.price_unknown_see_the_provider")
        )
    return Assessment(
        info.name, tier, note, tuple(warnings), too_large=too_large, expensive=expensive
    )


def _natural(name: str) -> list:
    return [(0, int(p)) if p.isdigit() else (1, p) for p in re.split(r"(\d+)", name.lower())]


def _penalty(name: str) -> int:
    """Within a tier: a *-latest* name first, previews and dated snapshots last."""
    lowered = name.lower()
    if lowered.endswith("-latest"):
        return -1
    if any(w in lowered for w in ("preview", "-exp", "experimental")):
        return 2
    if re.search(r"-\d{8}$|-\d{4}-\d{2}-\d{2}$|-\d{4}$|-\d{3}$", lowered):
        return 1
    return 0


def rank(
    provider: str, infos: list[ModelInfo], memory_bytes: int | None = None, top: int = TOP
) -> Ranking:
    """The models in the order to offer them: the recommended one, then the tested ones
    (most stars first, then the cheapest or fastest, then the best score), then rated
    tiers, the newest name first within a tier; models too large for this computer last."""
    assessed = [assess(provider, i, memory_bytes) for i in infos]
    shown = [a for a in assessed if not a.hidden]
    shown.sort(key=lambda a: _natural(a.name), reverse=True)  # newest first
    order = {t: n for n, t in enumerate(TIERS)}
    speeds = list(SPEEDS)

    def place(a: Assessment) -> tuple:
        if a.verified:
            second = a.cost or (speeds.index(a.speed) + 1 if a.speed in speeds else 4)
            return (a.too_large, 0, not a.recommended, -(a.stars or 0), second, -(a.score or 0))
        return (a.too_large, 1, True, 0, order.get(a.tier, len(TIERS)), _penalty(a.name))

    shown.sort(key=place)
    fits = [a for a in shown if not a.too_large]
    # The main list: the tested models that fit (step 6e-3); the rest under *Advanced*.
    # None tested installed (or offered): the best few guesses, so the list isn't empty.
    first = [a for a in fits if a.verified] or fits[:top]
    return Ranking(
        top=first,
        rest=[a for a in shown if a not in first],
        hidden=[a for a in assessed if a.hidden],
        rated=str(catalog().get("rated", "")),
        tested=str(catalog().get("tested", "")),
    )


def with_downloads(infos: list[ModelInfo], memory_bytes: int | None) -> list[ModelInfo]:
    """The installed Ollama models and the tested ones that fit this computer but aren't
    installed, offered for download (step 6e-3)."""
    have = {i.name.removesuffix(":latest") for i in infos}
    memory_gb = memory_bytes / 1024**3 if memory_bytes else None
    extra = [
        ModelInfo(
            e["name"],
            params_from_text(e["name"]),
            int(e["size_gb"] * 1024**3),
            installed=False,
        )
        for e in catalog().get("recommended", [])
        if e["name"] not in have and not (memory_gb and e["memory_gb"] > memory_gb)
    ]
    return [*infos, *extra]
