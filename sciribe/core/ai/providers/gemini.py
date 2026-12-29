"""Google Gemini, through the Gemini API (PLAN.md §8.1).

Thinking Off (Phase 6 step 6a): the least each model allows. Gemini 2.5 Flash and
Flash-Lite switch it off (a thinking budget of 0); 2.5 Pro takes 128 tokens at least;
Gemini 3 and later take a thinking level, *minimal* (near off) on Flash, *low* on Pro.
A model's refusal moves it to the next form, remembered for the session. Streamed
answers ask for the thought summaries, only to say *thinking…* (they aren't shown)."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Sequence
from typing import Any

from sciribe.core.text import tx

from .base import IMAGE_MIMES, BadAnswer, Chunk, Picture, Reply, Usage, b64
from .http import CloudProvider

# Models that take a temperature: Gemini 1 and 2. Google asks that Gemini 3 and later be
# left at their own (lower ones can make them repeat themselves).
TAKES_TEMPERATURE = re.compile(r"gemini-[12]\.")


class GeminiProvider(CloudProvider):
    key = "gemini"
    name = "Google"
    base_url = "https://generativelanguage.googleapis.com/v1beta"
    suggested_model = "gemini-flash-latest"  # Google moves this name to each new Flash
    sets_thinking = True
    # Thinking Off, from the least thinking (see the module's note).
    OFF_FORMS = ("budget_0", "minimal", "low", "budget_128")

    def __post_init__(self) -> None:
        super().__post_init__()
        self._thoughts: dict[str, bool] = {}  # model -> takes includeThoughts

    def _takes_temperature(self, model: str) -> bool:
        return bool(TAKES_TEMPERATURE.search(model))

    def _off_start(self, model: str) -> int:
        if "gemini-2.5-pro" in model:
            return self.OFF_FORMS.index("budget_128")
        if re.search(r"gemini-[12]\.", model):
            return 0
        return self.OFF_FORMS.index("minimal")

    def thinking_note(self) -> str | None:
        if self.OFF_FORMS[self._off_start(self.model)] != "budget_0":
            return f"{self.model} always thinks: Off makes it think as little as it can."
        return None

    def _thinking(self, generation: dict[str, Any], stream: bool) -> None:
        config: dict[str, Any] = {}
        form = self.off_form()
        if form and form.startswith("budget_"):
            config["thinkingBudget"] = int(form.removeprefix("budget_"))
        elif form:
            config["thinkingLevel"] = form
        if stream and self._thoughts.get(self.model, True):
            config["includeThoughts"] = True
        if config:
            generation["thinkingConfig"] = config

    def _adjust(self, status: int, body: str, payload: dict) -> bool:
        config = (payload.get("generationConfig") or {}).get("thinkingConfig") or {}
        if status == 400 and config.get("includeThoughts") and "thinking" in body.lower():
            # A model that doesn't think: no summaries to ask for (nor Off to send).
            self._thoughts[self.model] = False
            if not self.off_form():
                return True
        return super()._adjust(status, body, payload)

    def _headers(self) -> dict[str, str]:
        return {"x-goog-api-key": self.api_key}

    def _path(self, method: str) -> str:
        return f"/models/{self.model.removeprefix('models/')}:{method}"

    async def sees(self, mime: str) -> bool:
        """Gemini reads images and PDFs."""
        return mime in IMAGE_MIMES or mime == "application/pdf"

    def _payload(
        self,
        system: str,
        user: str,
        temperature: float,
        pictures: Sequence[Picture] = (),
        stream: bool = False,
        **config: Any,
    ):
        parts: list[dict[str, Any]] = [
            {"inlineData": {"mimeType": p.mime, "data": b64(p.data)}} for p in pictures
        ]
        parts.append({"text": user})

        def build(send_temperature: bool) -> dict[str, Any]:
            generation = dict(config)
            if send_temperature:
                generation["temperature"] = temperature
            self._thinking(generation, stream)
            payload: dict[str, Any] = {
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": parts}],
            }
            if generation:
                payload["generationConfig"] = generation
            return payload

        return build

    @staticmethod
    def _usage(data: dict[str, Any] | None) -> Usage:
        # Thinking is billed as output, so it counts with the answer.
        data = data or {}
        out = int(data.get("candidatesTokenCount") or 0) + int(data.get("thoughtsTokenCount") or 0)
        return Usage(int(data.get("promptTokenCount") or 0), out)

    def _text(self, answer: dict[str, Any], *, partial: bool = False) -> str:
        candidates = answer.get("candidates") or []
        if not candidates:
            if partial:
                return ""
            reason = (answer.get("promptFeedback") or {}).get("blockReason")
            raise BadAnswer(
                tx("providers.gemini_no_answer_reason", reason=reason)
                if reason
                else tx("providers.gemini_no_answer")
            )
        parts = (candidates[0].get("content") or {}).get("parts") or []
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))

    async def list_models(self) -> list[str]:
        data = await self._get("/models", {"pageSize": 1000})
        return sorted(
            m["name"].removeprefix("models/")
            for m in data.get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])
        )

    async def chat(self, system: str, user: str, *, temperature: float = 0.4) -> Reply:
        answer = await self._post(
            self._path("generateContent"), self._payload(system, user, temperature)
        )
        return Reply(self._text(answer), self._usage(answer.get("usageMetadata")))

    async def stream(
        self, system: str, user: str, *, temperature: float = 0.4, pictures: Sequence[Picture] = ()
    ) -> AsyncIterator[Chunk]:
        usage = Usage()
        async for event in self._events(
            self._path("streamGenerateContent") + "?alt=sse",
            self._payload(system, user, temperature, pictures, stream=True),
        ):
            if event.get("usageMetadata"):
                usage = self._usage(event["usageMetadata"])  # a running total
            parts = ((event.get("candidates") or [{}])[0].get("content") or {}).get("parts")
            if any(p.get("thought") for p in parts or []):
                yield Chunk("", thinking=True)
            text = self._text(event, partial=True)
            if text:
                yield Chunk(text)
        yield Chunk("", usage)

    async def structured(
        self, system: str, user: str, schema: dict[str, Any], *, temperature: float = 0.0
    ) -> Reply:
        answer = await self._post(
            self._path("generateContent"),
            self._payload(
                system,
                user,
                temperature,
                responseMimeType="application/json",
                responseJsonSchema=schema,
            ),
        )
        text = self._text(answer)
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise BadAnswer(f"{self.model} did not answer in the form asked for.") from exc
        return Reply(text, self._usage(answer.get("usageMetadata")), data)
