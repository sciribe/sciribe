"""*Test this model* (PLAN.md §8.4): about 30 seconds that show what a model can do
for Sciribe's actions on this computer. Three short requests:

1. following instructions: rewrite a sentence and answer with that sentence only
   (what Explain, Elaborate and Refine need);
2. speed: about 80 words of prose, timed;
3. structured output: match sentences to sources as JSON following a schema (what
   placing citations needs).
"""

from __future__ import annotations

import re
import time
from dataclasses import asdict, dataclass, field

from sciribe.core.text import tx

from .hardware import gpu_text
from .providers.base import AIProvider, BadAnswer, Usage

REWRITE_SYSTEM = (
    "Rewrite the user's sentence in clear, formal English. Answer with the rewritten "
    "sentence only: no introduction, no quotation marks, no comments."
)
REWRITE_TEXT = (
    "the results was pretty good and we think the method kinda works for most of the cases."
)
CHATTER = re.compile(r"^(sure|certainly|here is|here's|rewritten|of course|okay)\b", re.I)

SPEED_SYSTEM = "You write clear academic prose."
SPEED_TEXT = "In about 80 words, explain what a literature review is for."

PLACE_SYSTEM = (
    "You match sentences of a paper to the sources that support them. Answer in the "
    "requested JSON form only."
)
PLACE_TEXT = """Sentences:
1. Transformer models now dominate machine translation.
2. We thank the reviewers for their comments.
3. Soil bacteria respond quickly to changes in moisture.

Sources:
1. "Microbial activity under drying and rewetting of soils" (2019)
2. "Attention is all you need" (2017)

For each sentence that one of the sources supports, give the sentence number and the
source number. Leave out sentences no source supports."""
PLACE_SCHEMA = {
    "type": "object",
    "properties": {
        "placements": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "sentence": {"type": "integer"},
                    "source": {"type": "integer"},
                },
                "required": ["sentence", "source"],
            },
        }
    },
    "required": ["placements"],
}
PLACE_ANSWER = {(1, 2), (3, 1)}


@dataclass
class ModelTestResult:
    follows: bool  # answered with the rewritten sentence only
    structured: str  # "right", "wrong" (valid JSON, wrong matches) or "invalid"
    words_per_second: float
    seconds: float
    date: str = ""  # when tested, YYYY-MM-DD
    gpu_share: float | None = None  # local models: the part on the graphics chip
    # The tokens the test used, for the usage meter; not kept with the result.
    usage: Usage = field(default_factory=Usage, compare=False, repr=False)

    @property
    def writing_ok(self) -> bool:
        return self.follows

    @property
    def citations_ok(self) -> bool:
        return self.structured == "right"

    @property
    def summary(self) -> str:
        """For example *✅ Explain · Elaborate · Refine  ⚠️ Find citations. About 22
        words a second.*"""
        writing = tx("ai.explain_elaborate_refine")
        citations = tx("ai.find_citations")
        good = [writing] if self.writing_ok else []
        weak = [] if self.writing_ok else [writing]
        (good if self.citations_ok else weak).append(citations)
        parts = []
        if good:
            parts.append("✅ " + " · ".join(good))
        if weak:
            parts.append("⚠️ " + " · ".join(weak))
        speed = f"About {self.words_per_second:.0f} words a second"
        if self.words_per_second < 5:
            speed += tx("ai.slow_on_this_computer")
        text = "  ".join(parts) + ". " + speed + "."
        where = gpu_text(self.gpu_share)
        return f"{text} {where}" if where else text

    def to_dict(self) -> dict:
        data = asdict(self)
        del data["usage"]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> ModelTestResult:
        return cls(**{k: data[k] for k in cls.__dataclass_fields__ if k in data})


def _follows(answer: str) -> bool:
    text = answer.strip()
    if not text or "\n\n" in text or CHATTER.match(text):
        return False
    if text[0] in "\"'“‘" and text[-1] in "\"'”’":
        return False
    return 0.5 * len(REWRITE_TEXT) <= len(text) <= 3 * len(REWRITE_TEXT)


def _placements(data: object) -> str:
    try:
        found = {(int(p["sentence"]), int(p["source"])) for p in data["placements"]}  # type: ignore[index]
    except (KeyError, TypeError, ValueError):
        return "invalid"
    return "right" if found == PLACE_ANSWER else "wrong"


async def run_model_test(provider: AIProvider) -> ModelTestResult:
    """Run the three requests on the provider's current model. Raises ProviderError if
    the model can't be reached at all."""
    started = time.perf_counter()
    rewrite = await provider.chat(REWRITE_SYSTEM, REWRITE_TEXT, temperature=0.2)
    follows = _follows(rewrite.text)
    usage = rewrite.usage

    t = time.perf_counter()
    prose = await provider.chat(SPEED_SYSTEM, SPEED_TEXT, temperature=0.4)
    elapsed = max(time.perf_counter() - t, 0.01)
    words_per_second = len(prose.text.split()) / elapsed
    usage = usage + prose.usage

    try:
        placed = await provider.structured(PLACE_SYSTEM, PLACE_TEXT, PLACE_SCHEMA)
        structured = _placements(placed.data)
        usage = usage + placed.usage
    except BadAnswer:
        structured = "invalid"
    return ModelTestResult(
        follows,
        structured,
        round(words_per_second, 1),
        round(time.perf_counter() - started, 1),
        usage=usage,
    )
