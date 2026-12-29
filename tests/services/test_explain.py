"""Explain (PLAN.md §2.4): streamed into the side panel, counted, the text unchanged."""

import asyncio
import json

import httpx

from sciribe.config.store import SettingsStore
from sciribe.core.actions import ACTIONS
from sciribe.core.ai import prompts
from sciribe.core.ai.context import PaperContext
from sciribe.core.ai.providers import OllamaProvider
from sciribe.core.events import EventBus
from sciribe.services.ai import AIService
from sciribe.services.settings import SettingsService
from sciribe.services.usage import Count, UsageLog


def test_explain_is_registered_for_the_side_panel():
    action = ACTIONS.get("explain")
    assert action.name == "Explain" and action.result == "side-panel"
    prompt = prompts.load("explain")
    assert "$ … $" in prompt.system and "{selection}" in prompt.user


def test_the_answer_streams_and_is_counted(tmp_path):
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        lines = [
            {"message": {"content": "Entropy "}, "done": False},
            {"message": {"content": "is $S = k \\\\ln W$."}, "done": False},
            {"message": {"content": ""}, "done": True, "prompt_eval_count": 90, "eval_count": 12},
        ]
        return httpx.Response(200, content="".join(json.dumps(x) + "\n" for x in lines))

    settings = SettingsService(EventBus(), SettingsStore(tmp_path / "config", environ={}))
    ai = AIService(settings=settings)
    ai.provider = OllamaProvider(model="qwen3:8b", transport=httpx.MockTransport(handler))
    ai.usage = UsageLog(tmp_path / "usage.json")
    seen = []
    context = PaperContext(title="Thermodynamics notes")
    answer = asyncio.run(ai.stream_action("explain", "S = k ln W", context, on_text=seen.append))
    assert seen == ["Entropy ", "Entropy is $S = k \\\\ln W$."]
    assert answer.text == "Entropy is $S = k \\\\ln W$." and answer.usage.output_tokens == 12
    assert sent["stream"] is True
    assert "Thermodynamics notes" in sent["messages"][1]["content"]
    month = ai.usage.month(ai.usage.months()[-1])
    assert month["ollama"]["qwen3:8b"]["explain"] == Count(1, 90, 12)


def test_the_prompt_keeps_explain_from_inventing_sources():
    system = prompts.load("explain").system
    assert "Do not name references" in system and "not sure" in system
    assert "In general" in system


def _service(tmp_path, model, models):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"models": models})

    settings = SettingsService(EventBus(), SettingsStore(tmp_path / "config", environ={}))
    ai = AIService(settings=settings)
    ai.provider = OllamaProvider(model=model, transport=httpx.MockTransport(handler))
    return ai


def test_a_small_local_model_gets_a_note(tmp_path):
    tags = [
        {"name": "qwen3:4b", "details": {"parameter_size": "4.0B"}},
        {"name": "qwen2.5:7b", "details": {"parameter_size": "7.6B"}},
        {"name": "mystery:latest", "details": {}},
    ]
    assert asyncio.run(_service(tmp_path, "qwen3:4b", tags).small_model())
    assert not asyncio.run(_service(tmp_path, "qwen2.5:7b", tags).small_model())
    assert not asyncio.run(_service(tmp_path, "mystery", tags).small_model())  # size unknown
    # Ollama not reachable: the size in the name decides.
    assert asyncio.run(_service(tmp_path, "llama3.2:3b", []).small_model())
