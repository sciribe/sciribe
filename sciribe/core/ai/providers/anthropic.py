"""Anthropic (Claude), through its Messages API (PLAN.md §8.1). A structured answer is
asked for in Claude's JSON output form (`output_config.format`); models without it (older
ones) are made to answer through one tool whose input follows the schema.

Thinking Off (Phase 6 step 6a): the least each model allows. Current models differ: some
take `thinking: {type: "disabled"}`, Sonnet 5.5 only its near-off `between_tools`, and
Opus 5.5 and the Fable and Mythos models can't stop thinking, so they get the lowest
effort. A model's refusal moves it to the next form, remembered for the session."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Sequence
from typing import Any

from .base import IMAGE_MIMES, BadAnswer, Chunk, Picture, Reply, Usage, b64
from .http import CloudProvider

API_VERSION = "2023-06-01"
MAX_TOKENS = 16384  # the longest answer allowed; the API requires a limit

# Where a model's Off starts, by its name; any other starts at "disabled".
OFF_START = (
    ("opus-5-5", "low_effort"),
    ("fable", "low_effort"),
    ("mythos", "low_effort"),
    ("sonnet-5-5", "between_tools"),
)


# Models that still take a temperature: Claude 3 and Claude 4 up to 4.6. Later ones
# refuse it (checked live in Phase 6 step 6a), so it isn't sent to them at all.
TAKES_TEMPERATURE = re.compile(r"claude-3|-4-[0-6](?!\d)|-4-\d{8}|-4$")


def strict_schema(schema: Any) -> Any:
    """The schema as Claude's JSON output form takes it: every object closed
    (`additionalProperties: false`)."""
    if isinstance(schema, dict):
        out = {k: strict_schema(v) for k, v in schema.items()}
        if out.get("type") == "object":
            out["additionalProperties"] = False
        return out
    if isinstance(schema, list):
        return [strict_schema(v) for v in schema]
    return schema


class AnthropicProvider(CloudProvider):
    key = "anthropic"
    name = "Anthropic"
    base_url = "https://api.anthropic.com/v1"
    suggested_model = "claude-sonnet-5-5"
    sets_thinking = True

    # Thinking Off, from the least thinking: none at all, only between tool steps (none
    # here: Sciribe gives Claude no tools), the lowest effort.
    OFF_FORMS = ("disabled", "between_tools", "low_effort")

    def __post_init__(self) -> None:
        super().__post_init__()
        self._json_form: dict[str, bool] = {}  # model -> takes the JSON output form

    def _takes_temperature(self, model: str) -> bool:
        return bool(TAKES_TEMPERATURE.search(model))

    def _off_start(self, model: str) -> int:
        for part, form in OFF_START:
            if part in model:
                return self.OFF_FORMS.index(form)
        return 0

    def _headers(self) -> dict[str, str]:
        return {"x-api-key": self.api_key, "anthropic-version": API_VERSION}

    def thinking_note(self) -> str | None:
        if self.OFF_FORMS[self._off_start(self.model)] == "low_effort":
            return f"{self.model} always thinks: Off makes it think as little as it can."
        return None

    def _thinking(self, payload: dict[str, Any]) -> None:
        form = self.off_form()
        if form == "low_effort":
            payload.setdefault("output_config", {})["effort"] = "low"
        elif form:
            payload["thinking"] = {"type": form}

    def _adjust(self, status: int, body: str, payload: dict) -> bool:
        if super()._adjust(status, body, payload):  # a temperature or an Off form
            return True
        said = body.lower()
        if (
            status == 400
            and "format" in (payload.get("output_config") or {})
            and ("output_config" in said or "format" in said or "json" in said)
        ):
            self._json_form[self.model] = False  # an older model: answer through a tool
            return True
        return False

    async def sees(self, mime: str) -> bool:
        """Claude reads images and PDFs."""
        return mime in IMAGE_MIMES or mime == "application/pdf"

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
                {
                    "type": "document" if p.mime == "application/pdf" else "image",
                    "source": {"type": "base64", "media_type": p.mime, "data": b64(p.data)},
                }
                for p in pictures
            ] + [{"type": "text", "text": user}]

        def build(send_temperature: bool) -> dict[str, Any]:
            payload: dict[str, Any] = {
                "model": self.model,
                "max_tokens": MAX_TOKENS,
                "system": system,
                "messages": [{"role": "user", "content": content}],
                **extra,
            }
            if send_temperature:
                payload["temperature"] = temperature
            form = payload.pop("answer_form", None)
            if form:  # read at each attempt, so a refusal changes the next one
                payload.update(form())
            self._thinking(payload)  # after: the effort joins the answer form's output_config
            return payload

        return build

    @staticmethod
    def _usage(data: dict[str, Any] | None) -> Usage:
        data = data or {}
        return Usage(int(data.get("input_tokens") or 0), int(data.get("output_tokens") or 0))

    async def list_models(self) -> list[str]:
        data = await self._get("/models", {"limit": 1000})
        return sorted({m["id"] for m in data.get("data", []) if "id" in m})

    async def chat(self, system: str, user: str, *, temperature: float = 0.4) -> Reply:
        answer = await self._post("/messages", self._payload(system, user, temperature))
        text = "".join(
            b.get("text", "") for b in answer.get("content", []) if b.get("type") == "text"
        )
        return Reply(text, self._usage(answer.get("usage")))

    async def stream(
        self, system: str, user: str, *, temperature: float = 0.4, pictures: Sequence[Picture] = ()
    ) -> AsyncIterator[Chunk]:
        input_tokens = output_tokens = 0
        async for event in self._events(
            "/messages", self._payload(system, user, temperature, pictures, stream=True)
        ):
            kind = event.get("type")
            if kind == "message_start":
                usage = event.get("message", {}).get("usage", {})
                input_tokens = int(usage.get("input_tokens") or 0)
                output_tokens = int(usage.get("output_tokens") or 0)
            elif kind == "content_block_start":
                if event.get("content_block", {}).get("type") == "thinking":
                    yield Chunk("", thinking=True)
            elif kind == "content_block_delta":
                delta = event.get("delta", {})
                if delta.get("type") == "text_delta" and delta.get("text"):
                    yield Chunk(delta["text"])
            elif kind == "message_delta":
                output_tokens = int(event.get("usage", {}).get("output_tokens") or output_tokens)
        yield Chunk("", Usage(input_tokens, output_tokens))

    async def structured(
        self, system: str, user: str, schema: dict[str, Any], *, temperature: float = 0.0
    ) -> Reply:
        tool = {
            "name": "answer",
            "description": "Give the answer in this form.",
            "input_schema": schema,
        }

        def form() -> dict[str, Any]:
            if self._json_form.get(self.model, True):
                answer_form = {"type": "json_schema", "schema": strict_schema(schema)}
                return {"output_config": {"format": answer_form}}
            return {"tools": [tool], "tool_choice": {"type": "tool", "name": "answer"}}

        answer = await self._post(
            "/messages", self._payload(system, user, temperature, answer_form=form)
        )
        usage = self._usage(answer.get("usage"))
        for block in answer.get("content", []):
            if block.get("type") == "tool_use" and isinstance(block.get("input"), dict):
                data = block["input"]
                return Reply(json.dumps(data), usage, data)
        text = "".join(
            b.get("text", "") for b in answer.get("content", []) if b.get("type") == "text"
        )
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if isinstance(data, dict):
            return Reply(text, usage, data)
        raise BadAnswer(f"{self.model} did not answer in the form asked for.")
