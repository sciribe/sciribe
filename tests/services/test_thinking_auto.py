"""Thinking Auto chosen per task (Phase 6 step 6e-1): Off for models on this computer,
and for cloud models except when they write text; Off and On as the user chose."""

import asyncio
import json

import httpx
import pytest

from sciribe.config.store import SettingsStore
from sciribe.core.ai.providers import OllamaProvider
from sciribe.core.ai.providers.anthropic import AnthropicProvider
from sciribe.core.events import EventBus
from sciribe.services.ai import AIService, thinking_for
from sciribe.services.settings import SettingsService


@pytest.mark.parametrize(
    ("setting", "local", "writes", "sent"),
    [
        ("auto", True, True, "off"),
        ("auto", True, False, "off"),
        ("auto", False, True, "auto"),  # the model's own default
        ("auto", False, False, "off"),
        ("on", True, False, "on"),
        ("on", False, False, "on"),
        ("off", False, True, "off"),
    ],
)
def test_auto_is_chosen_per_task(setting, local, writes, sent) -> None:
    assert thinking_for(setting, local, writes) == sent


def _service(tmp_path, thinking: str) -> AIService:
    settings = SettingsService(EventBus(), SettingsStore(tmp_path / "config", environ={}))
    settings.set("ai", ("thinking",), thinking)
    return AIService(settings=settings)


def _cloud(tmp_path, thinking: str, bodies: list) -> AIService:
    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        answer = {
            "content": [{"type": "text", "text": "A better sentence."}],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
        return httpx.Response(200, json=answer)

    ai = _service(tmp_path, thinking)
    ai.provider = AnthropicProvider(
        model="claude-haiku-5-5", api_key="k", transport=httpx.MockTransport(handler)
    )
    return ai


def test_a_cloud_model_on_auto_thinks_only_when_writing(tmp_path) -> None:
    bodies: list[dict] = []
    ai = _cloud(tmp_path, "auto", bodies)
    asyncio.run(ai.run_action("refine", "A sentence."))
    asyncio.run(ai.ask("find_citations", "s", "u"))  # a step of the citing actions
    asyncio.run(ai.ask("review_write", "s", "u"))  # the review's text
    asyncio.run(ai.ask("refine_cite", "s", "u"))  # Refine & cite's judging step
    thinking = [b.get("thinking") for b in bodies]
    off = {"type": "disabled"}
    assert thinking == [None, off, None, off]


@pytest.mark.parametrize(("setting", "sent"), [("on", None), ("off", {"type": "disabled"})])
def test_a_cloud_model_on_off_or_on_is_the_same_for_every_task(tmp_path, setting, sent) -> None:
    bodies: list[dict] = []
    ai = _cloud(tmp_path, setting, bodies)
    asyncio.run(ai.run_action("refine", "A sentence."))
    asyncio.run(ai.ask("find_citations", "s", "u"))
    assert [b.get("thinking") for b in bodies] == [sent, sent]


def test_a_local_model_on_auto_never_thinks(tmp_path) -> None:
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            models = [{"name": "qwen3.5:9b", "capabilities": ["completion", "thinking"]}]
            return httpx.Response(200, json={"models": models})
        sent.append(json.loads(request.content))
        reply = {"message": {"content": "A better sentence."}, "done": True}
        return httpx.Response(200, json=reply)

    ai = _service(tmp_path, "auto")
    ai.provider = OllamaProvider(model="qwen3.5:9b", transport=httpx.MockTransport(handler))
    asyncio.run(ai.run_action("refine", "A sentence."))
    asyncio.run(ai.ask("review_write", "s", "u"))
    assert [b.get("think") for b in sent] == [False, False]
