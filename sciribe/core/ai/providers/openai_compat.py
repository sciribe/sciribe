"""OpenAI, xAI and Mistral (PLAN.md §8.1): one adapter for the OpenAI-style chat
completions API they share."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Sequence
from typing import Any, ClassVar

from sciribe.core.text import tx

from .base import IMAGE_MIMES, BadAnswer, Chunk, Picture, Reply, Usage, b64
from .http import CloudProvider

# Models a list may hold that do not write text (OpenAI lists them all together).
NOT_TEXT = (
    "embed",
    "tts",
    "whisper",
    "dall-e",
    "image",
    "moderation",
    "audio",
    "realtime",
    "transcribe",
    "search",
    "babbage",
    "davinci",
    "sora",
    "ocr",
    "imagine",
    "video",
)

# Models that see images (step 6a-1b), by name: the services do not say.
SEES_IMAGES = re.compile(
    r"gpt-4o|gpt-4\.1|gpt-5|\bo[134]\b|o[34]-|vision|pixtral|-vl\b|vl-|mistral-(medium|small)-"
)


class OpenAICompatible(CloudProvider):
    # Whether the API reports the tokens used in a stream only when asked.
    ask_stream_usage: ClassVar[bool] = True

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}"}

    async def sees(self, mime: str) -> bool:
        """Images for the models known to see them, by name (the services don't say)."""
        return mime in IMAGE_MIMES and bool(SEES_IMAGES.search(self.model.lower()))

    def _payload(
        self,
        system: str,
        user: str,
        temperature: float,
        pictures: Sequence[Picture] = (),
        **extra: Any,
    ):
        content: Any = user
        if pictures:
            content = [
                {"type": "image_url", "image_url": {"url": f"data:{p.mime};base64,{b64(p.data)}"}}
                for p in pictures
            ] + [{"type": "text", "text": user}]

        def build(send_temperature: bool) -> dict[str, Any]:
            payload: dict[str, Any] = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": content},
                ],
                **extra,
            }
            if send_temperature:
                payload["temperature"] = temperature
            if form := self.off_form():
                payload["reasoning_effort"] = form
            return payload

        return build

    @staticmethod
    def _usage(data: dict[str, Any] | None) -> Usage:
        # Reasoning is billed as output. OpenAI counts it in completion_tokens; xAI doesn't
        # (its total says so), so it is added there.
        data = data or {}
        given, out = int(data.get("prompt_tokens") or 0), int(data.get("completion_tokens") or 0)
        reasoning = int((data.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
        if reasoning and int(data.get("total_tokens") or 0) >= given + out + reasoning:
            out += reasoning
        return Usage(given, out)

    @staticmethod
    def _text(answer: dict[str, Any]) -> str:
        choices = answer.get("choices") or []
        if not choices:
            raise BadAnswer(tx("providers.empty_answer"))
        content = choices[0].get("message", {}).get("content")
        if isinstance(content, list):  # Mistral can answer in parts
            content = "".join(p.get("text", "") for p in content if isinstance(p, dict))
        return content or ""

    async def list_models(self) -> list[str]:
        data = await self._get("/models")
        names = {m["id"] for m in data.get("data", []) if "id" in m}
        return sorted(n for n in names if not any(word in n.lower() for word in NOT_TEXT))

    async def chat(self, system: str, user: str, *, temperature: float = 0.4) -> Reply:
        answer = await self._post("/chat/completions", self._payload(system, user, temperature))
        return Reply(self._text(answer), self._usage(answer.get("usage")))

    async def stream(
        self, system: str, user: str, *, temperature: float = 0.4, pictures: Sequence[Picture] = ()
    ) -> AsyncIterator[Chunk]:
        extra: dict[str, Any] = {"stream": True}
        if self.ask_stream_usage:
            extra["stream_options"] = {"include_usage": True}
        usage = Usage()
        async for event in self._events(
            "/chat/completions", self._payload(system, user, temperature, pictures, **extra)
        ):
            if event.get("usage"):
                usage = self._usage(event["usage"])
            for choice in event.get("choices") or []:
                if (choice.get("delta") or {}).get("reasoning_content"):
                    yield Chunk("", thinking=True)  # Grok says when it reasons
                text = (choice.get("delta") or {}).get("content")
                if isinstance(text, str) and text:
                    yield Chunk(text)
        yield Chunk("", usage)

    async def structured(
        self, system: str, user: str, schema: dict[str, Any], *, temperature: float = 0.0
    ) -> Reply:
        response_format = {
            "type": "json_schema",
            "json_schema": {"name": "answer", "schema": schema},
        }
        answer = await self._post(
            "/chat/completions",
            self._payload(system, user, temperature, response_format=response_format),
        )
        text = self._text(answer)
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise BadAnswer(f"{self.model} did not answer in the form asked for.") from exc
        return Reply(text, self._usage(answer.get("usage")), data)


class OpenAIProvider(OpenAICompatible):
    """Thinking Off (Phase 6 step 6a) is the least reasoning effort the model takes:
    *none*, else *minimal*, else *low* (some models refuse the first two; a refusal is
    remembered). GPT-4 models don't reason and take no effort, but a temperature, which
    the reasoning models refuse. Chat completions say nothing while the model reasons,
    so there's no *thinking…* for OpenAI."""

    key = "openai"
    name = "OpenAI"
    base_url = "https://api.openai.com/v1"
    suggested_model = "gpt-6.2-sol"
    sets_thinking = True
    OFF_FORMS = ("none", "minimal", "low")

    @staticmethod
    def _reasons(model: str) -> bool:
        return not model.startswith(("gpt-4", "chatgpt-4"))

    def _takes_temperature(self, model: str) -> bool:
        return not self._reasons(model)

    def _off_start(self, model: str) -> int:
        return 0 if self._reasons(model) else len(self.OFF_FORMS)

    def _refuses_off(self, status: int, body: str) -> bool:
        # OpenAI's refusal lists the efforts the model takes: go straight to the least.
        said = body.partition("Supported values are")[2]
        takes = set(re.findall(r"'(\w+)'", said))
        if status == 400 and self.off_form() and takes & set(self.OFF_FORMS):
            self._off[self.model] = min(
                self.OFF_FORMS.index(f) for f in takes & set(self.OFF_FORMS)
            )
            return True
        return super()._refuses_off(status, body)

    def thinking_note(self) -> str | None:
        if not self._reasons(self.model):
            return f"{self.model} doesn't think: this has no effect."
        if self._off.get(self.model, 0) > 0:
            return f"{self.model} always thinks: Off makes it think as little as it can."
        return None


class XAIProvider(OpenAICompatible):
    """Thinking Off (Phase 6 step 6a): grok-4.3 switches reasoning off (*none*); 4.5 and
    later can't, so *low*; the *non-reasoning* models don't reason, and the multi-agent
    one takes the effort as its number of agents, so neither is sent one. Streamed
    answers carry the reasoning, which says *thinking…* (it isn't shown)."""

    key = "xai"
    name = "xAI"
    base_url = "https://api.x.ai/v1"
    suggested_model = "grok-4.6"
    sets_thinking = True
    OFF_FORMS = ("none", "low")

    @staticmethod
    def _reasons(model: str) -> bool:
        return "non-reasoning" not in model and "multi-agent" not in model

    def _off_start(self, model: str) -> int:
        if not self._reasons(model):
            return len(self.OFF_FORMS)
        version = re.search(r"grok-(\d+)\.(\d+)", model)
        if version and (int(version[1]), int(version[2])) >= (4, 5):
            return self.OFF_FORMS.index("low")
        return 0

    def thinking_note(self) -> str | None:
        if "non-reasoning" in self.model:
            return f"{self.model} doesn't think: this has no effect."
        if "multi-agent" in self.model:
            return None
        if self._off.get(self.model, self._off_start(self.model)) > 0:
            return f"{self.model} always thinks: Off makes it think as little as it can."
        return None


class MistralProvider(OpenAICompatible):
    key = "mistral"
    name = "Mistral"
    base_url = "https://api.mistral.ai/v1"
    suggested_model = "mistral-large-latest"
    ask_stream_usage = False  # Mistral reports it in the last piece anyway
