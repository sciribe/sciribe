"""The AI provider interface (PLAN.md §8, §11.2): one answer, a streamed answer, or a
structured (JSON) answer, with the tokens used as the provider reports them.
Cancelling the task that awaits a request stops it. Every provider raises the same
errors, worded for the user."""

from __future__ import annotations

import base64
from collections.abc import AsyncIterator, Sequence
from contextvars import ContextVar
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from ..model_ranking import ModelInfo

# The Thinking setting for the request being made, when Sciribe chooses it per task
# (Phase 6 step 6e-1: Auto); None leaves the provider's own setting. A context variable,
# so requests running side by side each keep theirs.
REQUEST_THINKING: ContextVar[str | None] = ContextVar("request_thinking", default=None)


def thinking_now(setting: str) -> str:
    """The Thinking setting for this request: the one chosen for its task, else `setting`."""
    return REQUEST_THINKING.get() or setting


class ProviderError(RuntimeError):
    """Something the user needs to know about, worded for them."""


class ProviderUnavailable(ProviderError):
    """The provider can't be reached (not running, no internet, wrong address)."""


class ModelMissing(ProviderError):
    """The chosen model isn't installed or doesn't exist."""


class ProviderTimeout(ProviderError):
    """The answer took longer than the time limit in Settings."""


class KeyMissing(ProviderError):
    """A cloud provider is chosen but has no API key."""


class KeyRefused(ProviderError):
    """The provider did not accept the API key."""


class BadAnswer(ProviderError):
    """The answer isn't what was asked for (e.g. not valid JSON)."""


@dataclass(frozen=True)
class Usage:
    """Tokens used, exactly as the provider reports them (PLAN.md §8.2, usage meter)."""

    input_tokens: int = 0
    output_tokens: int = 0

    def __add__(self, other: Usage) -> Usage:
        return Usage(
            self.input_tokens + other.input_tokens, self.output_tokens + other.output_tokens
        )


@dataclass(frozen=True)
class Reply:
    text: str
    usage: Usage = Usage()
    data: Any = None  # a structured answer, parsed


@dataclass(frozen=True)
class Picture:
    """A picture sent with a request, for models that can see images (Phase 5 step
    6a-1b): an image, or a PDF for the models that read PDFs."""

    mime: str
    data: bytes
    name: str = ""


IMAGE_MIMES = ("image/png", "image/jpeg", "image/gif", "image/webp")


def b64(data: bytes) -> str:
    """A picture's bytes as the services take them."""
    return base64.b64encode(data).decode("ascii")


@dataclass(frozen=True)
class Chunk:
    """A piece of a streamed answer; the last one carries the usage."""

    text: str
    usage: Usage | None = None
    thinking: bool = False  # the model is thinking: nothing to show yet (Phase 6 step 6a)


class AIProvider(Protocol):
    name: str  # "Ollama", "OpenAI" …
    local: bool  # the text stays on this computer
    model: str

    async def model_infos(self) -> list[ModelInfo]:
        """The models with their size, context and whether they write text."""
        ...

    async def list_models(self) -> list[str]:
        """The models the user can choose, sorted."""
        ...

    async def chat(self, system: str, user: str, *, temperature: float = 0.4) -> Reply:
        """One answer to `user`, following the `system` instructions."""
        ...

    def stream(
        self, system: str, user: str, *, temperature: float = 0.4, pictures: Sequence[Picture] = ()
    ) -> AsyncIterator[Chunk]:
        """The answer as it is written; `pictures` sent along (only those `sees`)."""
        ...

    async def sees(self, mime: str) -> bool:
        """Whether the model can be sent a picture of this type."""
        ...

    async def structured(
        self, system: str, user: str, schema: dict[str, Any], *, temperature: float = 0.0
    ) -> Reply:
        """An answer that is JSON following `schema`, parsed into `data`; raises
        BadAnswer otherwise."""
        ...
