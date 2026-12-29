"""Ollama provider (PLAN.md §8): chat, streaming and structured (JSON) answers through
Ollama's /api/chat, with the context length set on every request (§8.4)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx

from sciribe.core.text import tx

from ..model_ranking import ModelInfo, params_from_text
from .base import (
    IMAGE_MIMES,
    BadAnswer,
    Chunk,
    ModelMissing,
    Picture,
    ProviderError,
    ProviderTimeout,
    ProviderUnavailable,
    Reply,
    Usage,
    b64,
    thinking_now,
)

DEFAULT_HOST = "http://127.0.0.1:11434"
THINK_END = "</think>"


class OllamaError(ProviderError):
    """Kept for older callers; Ollama raises the shared errors (base.py)."""


@dataclass
class OllamaProvider:
    model: str = "qwen2.5:7b"
    host: str = DEFAULT_HOST
    # Set on every request: Ollama's small default would cut long text (PLAN.md §8.4).
    num_ctx: int = 8192
    keep_alive: str = "30m"
    # Thinking (PLAN.md §8.4): "auto" leaves it to the model; "on" or "off" is sent
    # only to models Ollama says can think.
    thinking: str = "auto"
    timeout: float = 300.0
    # Tests pass a fake transport; None uses the network.
    transport: httpx.AsyncBaseTransport | None = field(default=None, repr=False)

    name = "Ollama"
    local = True

    def __post_init__(self) -> None:
        self._thinks: dict[str, bool | None] = {}
        self._sees: dict[str, bool] = {}  # by model: Ollama says it sees images
        # Whether a model that can think obeys Off: some always think, and with Off
        # Ollama leaves their thinking in the answer (ending in </think>).
        self._obeys_off: dict[str, bool] = {}

    def _client(self, host: str | None = None, timeout: float | None = None) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=host or self.host,
            timeout=self.timeout if timeout is None else timeout,
            transport=self.transport,
        )

    async def _get(self, path: str, host: str | None = None) -> dict:
        host = host or self.host
        try:
            async with self._client(host, 5.0) as client:
                response = await client.get(path)
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderUnavailable(tx("ollama.not_reachable", host=host)) from exc
        if response.status_code >= 400:
            raise ProviderError(tx("ollama.answered_error", host=host, status=response.status_code))
        return response.json()

    async def version(self, host: str | None = None) -> str:
        """Ollama's version at `host` (default: this provider's); checks the address."""
        return (await self._get("/api/version", host)).get("version", "?")

    async def list_models(self) -> list[str]:
        """Names of the installed models, sorted."""
        return sorted(m["name"] for m in (await self._get("/api/tags")).get("models", []))

    async def pull(self, name: str) -> AsyncIterator[tuple[int, int]]:
        """Download a model: (bytes done, bytes in all) as it goes, over every part.
        Cancelling the task stops the download (PLAN.md §8.4)."""
        parts: dict[str, tuple[int, int]] = {}
        timeout = httpx.Timeout(10.0, read=300.0)  # parts can pause while verifying
        try:
            async with (
                httpx.AsyncClient(
                    base_url=self.host, timeout=timeout, transport=self.transport
                ) as client,
                client.stream("POST", "/api/pull", json={"model": name}) as response,
            ):
                if response.status_code >= 400:
                    body = (await response.aread()).decode("utf-8", "replace")
                    raise ProviderError(
                        tx("ollama.could_not_download", name=name, error=body[:200])
                    )
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    part = json.loads(line)
                    if part.get("error"):
                        error = str(part["error"])
                        if "does not exist" in error or "not found" in error:
                            raise ModelMissing(tx("ollama.no_model", name=name))
                        raise ProviderError(tx("ollama.could_not_download", name=name, error=error))
                    if part.get("digest") and part.get("total"):
                        parts[part["digest"]] = (
                            int(part.get("completed") or 0),
                            int(part["total"]),
                        )
                        yield (sum(c for c, _ in parts.values()), sum(t for _, t in parts.values()))
                    if part.get("status") == "success":
                        return
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise self._unreachable(exc) from exc

    async def model_infos(self) -> list[ModelInfo]:
        """The installed models with what the checks need (PLAN.md §8.4)."""
        infos = []
        for m in (await self._get("/api/tags")).get("models", []):
            details = m.get("details") or {}
            families = " ".join(details.get("families") or [details.get("family") or ""])
            capabilities = m.get("capabilities")
            writes = (
                "completion" in capabilities
                if capabilities is not None
                else not any(w in families.lower() for w in ("bert", "embed"))
            )
            infos.append(
                ModelInfo(
                    m["name"],
                    params_from_text(details.get("parameter_size") or "")
                    or params_from_text(m["name"]),
                    m.get("size"),
                    details.get("context_length"),
                    writes,
                )
            )
        return infos

    async def sees(self, mime: str) -> bool:
        """Images for a model Ollama says can see them (vision); never PDFs."""
        if mime not in IMAGE_MIMES:
            return False
        if self.model not in self._sees:
            names = (self.model, f"{self.model}:latest")
            found = False
            try:
                for m in (await self._get("/api/tags")).get("models", []):
                    if m.get("name") in names or m.get("model") in names:
                        found = "vision" in (m.get("capabilities") or [])
            except ProviderError:
                return False
            self._sees[self.model] = found
        return self._sees[self.model]

    async def can_think(self, model: str | None = None) -> bool | None:
        """Whether Ollama says the model can think; None if it doesn't say (older
        Ollama) or the model isn't installed."""
        model = model or self.model
        if model not in self._thinks:
            names = (model, f"{model}:latest")
            found = None
            for m in (await self._get("/api/tags")).get("models", []):
                if m.get("name") in names or m.get("model") in names:
                    capabilities = m.get("capabilities")
                    found = None if capabilities is None else "thinking" in capabilities
            if found is None:
                return None  # asked again next time: it may be installed meanwhile
            self._thinks[model] = found
        return self._thinks[model]

    async def _think(self) -> bool | None:
        """The `think` value to send, or None to send none."""
        thinking = thinking_now(self.thinking)
        if thinking not in ("on", "off"):
            return None
        try:
            if not await self.can_think():
                return None
        except ProviderError:
            return None
        if thinking == "off" and self._obeys_off.get(self.model) is False:
            return True  # it thinks anyway: let Ollama keep the thinking apart
        return thinking == "on"

    def ignores_off(self, model: str | None = None) -> bool:
        """True once a model has thought although thinking was off."""
        return self._obeys_off.get(model or self.model) is False

    def _answer(self, text: str, think: bool | None) -> str:
        """The answer without thinking a model wrote into it although it was off."""
        if think is not False:
            return text
        head, mark, tail = text.rpartition(THINK_END)
        self._obeys_off[self.model] = not mark
        return tail.lstrip() if mark else text

    async def gpu_share(self, model: str | None = None) -> float | None:
        """How much of a loaded model runs on the graphics chip (0 to 1), from
        /api/ps; None if the model isn't loaded (PLAN.md §8.2)."""
        model = model or self.model
        for m in (await self._get("/api/ps")).get("models", []):
            if m.get("name") in (model, f"{model}:latest") or m.get("model") == model:
                size = m.get("size") or 0
                return min(1.0, (m.get("size_vram") or 0) / size) if size else None
        return None

    def _payload(
        self,
        system: str,
        user: str,
        temperature: float,
        *,
        stream: bool,
        schema: Any = None,
        think: bool | None = None,
        pictures: Sequence[Picture] = (),
    ) -> dict[str, Any]:
        message: dict[str, Any] = {"role": "user", "content": user}
        if pictures:
            message["images"] = [b64(p.data) for p in pictures]
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, message],
            "stream": stream,
            "keep_alive": self.keep_alive,
            "options": {"num_ctx": self.num_ctx, "temperature": temperature},
        }
        if schema is not None:
            payload["format"] = schema  # Ollama's structured output mode (PLAN.md §8.4)
        if think is not None:
            payload["think"] = think
        return payload

    def _check(self, response: httpx.Response, body: str) -> None:
        if response.status_code == 404:
            raise ModelMissing(
                f"The model {self.model} is not installed. Run: ollama pull {self.model}"
            )
        if response.status_code >= 400:
            raise ProviderError(
                tx("ollama.answered_error_text", status=response.status_code, text=body[:200])
            )

    def _unreachable(self, exc: Exception) -> ProviderError:
        if isinstance(exc, httpx.TimeoutException):
            return ProviderTimeout(
                tx("providers.too_slow", model=self.model, seconds=f"{self.timeout:.0f}")
            )
        return ProviderUnavailable(tx("ollama.not_running", host=self.host))

    @staticmethod
    def _usage(message: dict[str, Any]) -> Usage:
        return Usage(
            int(message.get("prompt_eval_count") or 0), int(message.get("eval_count") or 0)
        )

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            async with self._client() as client:
                response = await client.post("/api/chat", json=payload)
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise self._unreachable(exc) from exc
        self._check(response, response.text)
        return response.json()

    async def chat(self, system: str, user: str, *, temperature: float = 0.4) -> Reply:
        think = await self._think()
        answer = await self._post(
            self._payload(system, user, temperature, stream=False, think=think)
        )
        return Reply(self._answer(answer["message"]["content"], think), self._usage(answer))

    async def stream(
        self, system: str, user: str, *, temperature: float = 0.4, pictures: Sequence[Picture] = ()
    ) -> AsyncIterator[Chunk]:
        """Ollama streams one JSON object per line; the last (done) has the counts.
        Cancelling the task closes the connection, which stops the model."""
        think = await self._think()
        payload = self._payload(
            system, user, temperature, stream=True, think=think, pictures=pictures
        )
        # Off, the first time for this model: hold the text until it is clear whether
        # the model thinks anyway (then its thinking is dropped).
        held: str | None = "" if think is False and self.model not in self._obeys_off else None
        try:
            async with (
                self._client() as client,
                client.stream("POST", "/api/chat", json=payload) as response,
            ):
                if response.status_code >= 400:
                    self._check(response, (await response.aread()).decode("utf-8", "replace"))
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    part = json.loads(line)
                    if part.get("error"):
                        raise ProviderError(f"Ollama: {part['error']}")
                    if part.get("message", {}).get("thinking"):
                        yield Chunk("", thinking=True)
                    text = part.get("message", {}).get("content", "")
                    if held is not None:
                        held += text
                        if THINK_END in held or part.get("done"):
                            text, held = self._answer(held, False), None
                        else:
                            continue
                    if part.get("done"):
                        yield Chunk(text, self._usage(part))
                        return
                    if text:
                        yield Chunk(text)
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise self._unreachable(exc) from exc

    async def structured(
        self, system: str, user: str, schema: dict[str, Any], *, temperature: float = 0.0
    ) -> Reply:
        think = await self._think()
        payload = self._payload(system, user, temperature, stream=False, schema=schema, think=think)
        answer = await self._post(payload)
        text = self._answer(answer["message"]["content"], think)
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise BadAnswer(f"{self.model} did not answer in the form asked for.") from exc
        return Reply(text, self._usage(answer), data)
