"""The token usage meter (PLAN.md §8.2)."""

import asyncio
import json
from datetime import date

import httpx

from sciribe.config.store import SettingsStore
from sciribe.core.ai.model_test import ModelTestResult
from sciribe.core.ai.providers import OllamaProvider, Usage
from sciribe.core.events import EventBus
from sciribe.services import models as models_module
from sciribe.services.ai import AIService
from sciribe.services.models import ModelTools
from sciribe.services.settings import SettingsService
from sciribe.services.usage import Count, UsageLog


def test_counts_add_up_per_month_provider_model_and_action(tmp_path):
    log = UsageLog(tmp_path / "usage.json")
    dec = date(2026, 12, 14)
    log.record("anthropic", "claude-sonnet-5-5", "elaborate", Usage(100, 40), today=dec)
    log.record("anthropic", "claude-sonnet-5-5", "elaborate", Usage(50, 10), today=dec)
    log.record(
        "anthropic", "claude-sonnet-5-5", "model_test", Usage(300, 200), requests=3, today=dec
    )
    log.record("ollama", "qwen3:8b", "elaborate", Usage(80, 30), today=dec)
    month = log.month("2026-12")
    assert month["anthropic"]["claude-sonnet-5-5"]["elaborate"] == Count(2, 150, 50)
    assert month["anthropic"]["claude-sonnet-5-5"]["model_test"] == Count(3, 300, 200)
    assert month["ollama"]["qwen3:8b"]["elaborate"] == Count(1, 80, 30)
    assert log.month("2026-11") == {}


def test_twelve_months_are_kept(tmp_path):
    log = UsageLog(tmp_path / "usage.json")
    for m in range(1, 13):
        log.record("ollama", "m", "elaborate", Usage(1, 1), today=date(2026, m, 1))
    log.record("ollama", "m", "elaborate", Usage(1, 1), today=date(2027, 1, 1))
    assert log.months()[0] == "2026-02" and log.months()[-1] == "2027-01"
    assert len(log.months()) == 12


def test_a_damaged_file_starts_afresh(tmp_path):
    (tmp_path / "usage.json").write_text("not json")
    log = UsageLog(tmp_path / "usage.json")
    assert log.months() == []
    log.record("ollama", "m", "elaborate", Usage(2, 3))
    assert json.loads((tmp_path / "usage.json").read_text())["version"] == 1


def service(tmp_path):
    def handler(request):
        return httpx.Response(
            200,
            json={
                "message": {"content": "A longer, clearer sentence."},
                "prompt_eval_count": 120,
                "eval_count": 25,
            },
        )

    settings = SettingsService(EventBus(), SettingsStore(tmp_path / "config", environ={}))
    ai = AIService(settings=settings)
    ai.provider = OllamaProvider(model="qwen3:8b", transport=httpx.MockTransport(handler))
    ai.usage = UsageLog(tmp_path / "usage.json")
    return ai


def test_actions_are_counted(tmp_path):
    ai = service(tmp_path)
    asyncio.run(ai.elaborate("A sentence."))
    month = ai.usage.month(ai.usage.months()[-1])
    assert month["ollama"]["qwen3:8b"]["elaborate"] == Count(1, 120, 25)


def test_model_tests_are_counted(tmp_path, monkeypatch):
    ai = service(tmp_path)
    tools = ModelTools(ai, tests_file=tmp_path / "tests.json")

    async def fake_test(provider):
        return ModelTestResult(True, "right", 20, 9, usage=Usage(400, 150))

    monkeypatch.setattr(models_module, "run_model_test", fake_test)
    result = asyncio.run(tools.test())
    assert "usage" not in result.to_dict()
    month = ai.usage.month(ai.usage.months()[-1])
    assert month["ollama"]["qwen3:8b"]["model_test"] == Count(3, 400, 150)
