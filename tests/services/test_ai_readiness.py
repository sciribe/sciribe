"""Whether AI can be used now, and which page of the setup guide fixes it if not
(PLAN.md §8.2)."""

import asyncio

import httpx

from sciribe.config.store import SettingsStore
from sciribe.core.ai.providers import OllamaProvider
from sciribe.core.events import EventBus
from sciribe.services.ai import AIService
from sciribe.services.settings import SettingsService


def service(tmp_path, tags=None) -> AIService:
    def handler(request: httpx.Request) -> httpx.Response:
        if tags is None:
            raise httpx.ConnectError("refused")
        return httpx.Response(200, json={"models": [{"name": n} for n in tags]})

    settings = SettingsService(EventBus(), SettingsStore(tmp_path / "config", environ={}))
    ai = AIService(settings=settings)
    ai.provider = OllamaProvider(model="qwen2.5:7b", transport=httpx.MockTransport(handler))
    return ai


def ready(ai):
    return asyncio.run(ai.readiness())


def test_ollama_with_the_model_is_ready(tmp_path):
    assert ready(service(tmp_path, ["qwen2.5:7b", "qwen3:8b"])) is None
    assert ready(service(tmp_path, ["qwen2.5:7b:latest"])) is None


def test_no_model_or_another_model(tmp_path):
    problem = ready(service(tmp_path, []))
    assert problem.page == "local" and "no model" in problem.reason
    problem = ready(service(tmp_path, ["qwen3:8b"]))
    assert problem.page == "local" and "qwen2.5:7b is not installed" in problem.reason


def test_ollama_not_reachable(tmp_path):
    problem = ready(service(tmp_path, None))
    assert problem.page == "local" and "Ollama" in problem.reason


def test_cloud_without_a_key(tmp_path):
    ai = service(tmp_path, [])
    ai.settings.set("ai", ("provider",), "anthropic")
    problem = ready(ai)
    assert problem.page == "cloud" and "no API key for Anthropic" in problem.reason
    ai.secrets.set("anthropic", "sk-ant-test-123456")
    assert ready(ai) is None
