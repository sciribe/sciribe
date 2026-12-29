"""What the cloud providers share (PLAN.md §8.1): the web requests, the key, and turning
their errors into the shared ones (base.py), worded for the user."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, ClassVar

import httpx

from sciribe.core.text import tx

from ..model_ranking import ModelInfo
from .base import (
    KeyMissing,
    KeyRefused,
    ModelMissing,
    ProviderError,
    ProviderTimeout,
    ProviderUnavailable,
    thinking_now,
)

# A request is sent at most this many times: each refusal of something the model can do
# without (temperature, a thinking setting, an answer form) changes it once.
ATTEMPTS = 4


@dataclass
class CloudProvider:
    model: str = ""
    timeout: float = 300.0
    # Thinking (PLAN.md §8.4, Phase 6 step 6a): "auto" and "on" leave it to the model
    # (its own default); "off" asks for the least thinking the model allows.
    thinking: str = "auto"
    api_key: str = field(default="", repr=False)
    # Tests pass a fake transport; None uses the network.
    transport: httpx.AsyncBaseTransport | None = field(default=None, repr=False)

    key: ClassVar[str] = ""  # in the provider catalog
    name: ClassVar[str] = ""  # the company, as the status bar names it
    base_url: ClassVar[str] = ""
    suggested_model: ClassVar[str] = ""  # until the model ranking (PLAN.md §8.4)
    local: ClassVar[bool] = False
    sets_thinking: ClassVar[bool] = False  # takes the Thinking setting (Phase 6 step 6a)
    # Thinking Off, the ways this provider can ask for it, from the least thinking to
    # the most; a model starts at `_off_start` and moves on when it refuses one.
    OFF_FORMS: ClassVar[tuple[str, ...]] = ()

    def __post_init__(self) -> None:
        self.model = self.model or self.suggested_model
        # Learned per model from its refusals (the setting changes the model while the
        # provider stays): whether it takes a temperature, and its Off form.
        self._temperature: dict[str, bool] = {}
        self._off: dict[str, int] = {}

    # Overridden where the model's name tells.
    def _takes_temperature(self, model: str) -> bool:
        return True

    def _off_start(self, model: str) -> int:
        return 0

    @property
    def _send_temperature(self) -> bool:
        return self._temperature.get(self.model, self._takes_temperature(self.model))

    @_send_temperature.setter
    def _send_temperature(self, value: bool) -> None:
        self._temperature[self.model] = value

    def off_form(self) -> str | None:
        """How Off is sent to this model; None when the thinking is left to the model
        (Auto or On, or every form refused)."""
        if thinking_now(self.thinking) != "off" or not self.OFF_FORMS:
            return None
        index = self._off.get(self.model, self._off_start(self.model))
        return self.OFF_FORMS[index] if index < len(self.OFF_FORMS) else None

    def _refuses_off(self, status: int, body: str) -> bool:
        """A refused Off form: the next one is tried, and remembered."""
        said = body.lower()
        if status == 400 and self.off_form() and ("thinking" in said or "effort" in said):
            self._off[self.model] = self._off.get(self.model, self._off_start(self.model)) + 1
            return True
        return False

    def thinking_note(self) -> str | None:
        """What the Thinking setting does for this model, when there is something to say."""
        return None

    async def sees(self, mime: str) -> bool:
        """Whether the model can be sent a picture of this type (step 6a-1b)."""
        return False

    # ------------------------------------------------------------ for subclasses
    def _headers(self) -> dict[str, str]:
        raise NotImplementedError

    @staticmethod
    def _message(body: str) -> str:
        """The provider's own explanation, from its error answer."""
        try:
            data = json.loads(body)
        except ValueError:
            return body.strip()[:200]
        if isinstance(data, list) and data:
            data = data[0]
        error = data.get("error", data) if isinstance(data, dict) else data
        if isinstance(error, dict):
            return str(error.get("message") or error.get("detail") or error)[:300]
        return str(error)[:300]

    async def model_infos(self) -> list[ModelInfo]:
        """The models with what the checks need; a cloud provider gives only names."""
        return [ModelInfo(name) for name in await self.list_models()]

    # ------------------------------------------------------------ shared
    def _client(self, timeout: float | None = None) -> httpx.AsyncClient:
        if not self.api_key:
            raise KeyMissing(tx("providers.no_key", name=self.name))
        return httpx.AsyncClient(
            base_url=self.base_url,
            headers=self._headers(),
            timeout=self.timeout if timeout is None else timeout,
            transport=self.transport,
        )

    def _error(self, status: int, body: str) -> ProviderError:
        said = self._message(body)
        # Google and xAI answer a wrong key with 400 Bad Request.
        if status in (401, 403) or (status == 400 and "api key" in said.lower()):
            return KeyRefused(
                f"{self.name} refused the API key ({said}). Check it in Settings → AI."
            )
        if status == 404:
            return ModelMissing(f"{self.name} does not offer the model {self.model} ({said}).")
        if status == 429:
            return ProviderError(
                f"{self.name} says there were too many requests or the credit is used up: {said}"
            )
        if status >= 500:
            return ProviderUnavailable(f"{self.name} is not answering right now ({said}).")
        return ProviderError(f"{self.name} refused the request: {said}")

    def _unreachable(self, exc: Exception) -> ProviderError:
        if isinstance(exc, httpx.TimeoutException):
            return ProviderTimeout(
                tx("providers.too_slow", model=self.model, seconds=f"{self.timeout:.0f}")
            )
        return ProviderUnavailable(tx("providers.unreachable", name=self.name))

    def _refuses_temperature(self, status: int, body: str, payload: dict) -> bool:
        if status == 400 and "temperature" in body.lower() and self._send_temperature:
            self._send_temperature = False
            return True
        return False

    def _adjust(self, status: int, body: str, payload: dict) -> bool:
        """After a refusal: True if the request was changed and is worth sending again
        (a temperature, a thinking setting or an answer form the model doesn't take;
        what was learned is remembered). Subclasses add their own cases."""
        return self._refuses_temperature(status, body, payload) or self._refuses_off(status, body)

    async def _get(self, path: str, params: dict | None = None) -> Any:
        try:
            async with self._client(30.0) as client:
                response = await client.get(path, params=params)
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise self._unreachable(exc) from exc
        if response.status_code >= 400:
            raise self._error(response.status_code, response.text)
        return response.json()

    async def _post(self, path: str, build) -> Any:
        """POST the payload `build(send_temperature)` makes; again, changed, while the
        model refuses something it can do without (`_adjust`)."""
        for _ in range(ATTEMPTS):
            payload = build(self._send_temperature)
            try:
                async with self._client() as client:
                    response = await client.post(path, json=payload)
            except (httpx.ConnectError, httpx.TimeoutException) as exc:
                raise self._unreachable(exc) from exc
            if response.status_code < 400:
                return response.json()
            if not self._adjust(response.status_code, response.text, payload):
                raise self._error(response.status_code, response.text)
        raise self._error(response.status_code, response.text)

    async def _events(self, path: str, build) -> AsyncIterator[dict]:
        """The JSON of each server-sent event of a streamed answer. Cancelling the task
        closes the connection, which stops the model."""
        status, body = 0, ""
        for _ in range(ATTEMPTS):
            payload = build(self._send_temperature)
            try:
                async with (
                    self._client() as client,
                    client.stream("POST", path, json=payload) as response,
                ):
                    if response.status_code >= 400:
                        status = response.status_code
                        body = (await response.aread()).decode("utf-8", "replace")
                        if self._adjust(status, body, payload):
                            continue
                        raise self._error(response.status_code, body)
                    async for line in response.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        data = line[5:].strip()
                        if data == "[DONE]":
                            return
                        if not data:
                            continue
                        event = json.loads(data)
                        error = event.get("error") if isinstance(event, dict) else None
                        if error:
                            said = error.get("message") if isinstance(error, dict) else error
                            raise ProviderError(f"{self.name} stopped the answer: {said}")
                        yield event
                    return
            except (httpx.ConnectError, httpx.TimeoutException) as exc:
                raise self._unreachable(exc) from exc
        raise self._error(status, body)  # still refused after every change
