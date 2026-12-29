"""Downloading Ollama models and *Test this model* (PLAN.md §8.4)."""

import asyncio
import json
from dataclasses import dataclass

import httpx
import pytest

from sciribe.config.store import SettingsStore
from sciribe.core.ai.model_test import ModelTestResult, run_model_test
from sciribe.core.ai.providers import BadAnswer, ModelMissing, OllamaProvider, Reply
from sciribe.core.events import EventBus
from sciribe.services import models as models_module
from sciribe.services.ai import AIService
from sciribe.services.models import ModelTools
from sciribe.services.settings import SettingsService

GB = 1024**3


def ndjson(*lines) -> httpx.Response:
    return httpx.Response(200, content="".join(json.dumps(x) + "\n" for x in lines))


def test_pull_reports_progress_over_all_parts() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content) == {"model": "qwen3:8b"}
        return ndjson(
            {"status": "pulling manifest"},
            {"status": "pulling a", "digest": "a", "total": 100, "completed": 10},
            {"status": "pulling a", "digest": "a", "total": 100, "completed": 100},
            {"status": "pulling b", "digest": "b", "total": 20, "completed": 20},
            {"status": "verifying sha256 digest"},
            {"status": "success"},
        )

    provider = OllamaProvider(transport=httpx.MockTransport(handler))

    async def go():
        return [p async for p in provider.pull("qwen3:8b")]

    assert asyncio.run(go()) == [(10, 100), (100, 100), (120, 120)]


def test_pull_of_an_unknown_model() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return ndjson(
            {"status": "pulling manifest"},
            {"error": "pull model manifest: file does not exist"},
        )

    provider = OllamaProvider(transport=httpx.MockTransport(handler))

    async def go():
        return [p async for p in provider.pull("nope:1b")]

    with pytest.raises(ModelMissing, match="no model called nope:1b"):
        asyncio.run(go())


@dataclass
class FakeModel:
    """Answers the three test requests as told."""

    rewrite: str = "The results were good, and the method appears to work in most cases."
    placements: object = None
    bad_json: bool = False
    model: str = "fake"
    name = "Fake"
    local = True

    async def chat(self, system, user, *, temperature=0.4):
        if "rewrite" in system.lower() or "Rewrite" in system:
            return Reply(self.rewrite)
        return Reply("word " * 80)

    async def structured(self, system, user, schema, *, temperature=0.0):
        if self.bad_json:
            raise BadAnswer("not JSON")
        data = self.placements
        if data is None:
            data = {"placements": [{"sentence": 1, "source": 2}, {"sentence": 3, "source": 1}]}
        return Reply(json.dumps(data), data=data)


def test_a_good_model_passes() -> None:
    result = asyncio.run(run_model_test(FakeModel()))
    assert result.follows and result.structured == "right" and result.words_per_second > 0
    assert result.summary.startswith("✅ Explain · Elaborate · Refine · Find citations. About ")


@pytest.mark.parametrize(
    "rewrite",
    [
        "Sure! Here is the sentence: The results were good.",
        '"The results were good, and the method appears to work in most cases."',
        "The results were good.\n\nI made it more formal.",
        "",
    ],
)
def test_chatter_or_quotes_fail_following_instructions(rewrite) -> None:
    result = asyncio.run(run_model_test(FakeModel(rewrite=rewrite)))
    assert not result.follows
    assert "⚠️ Explain · Elaborate · Refine" in result.summary


def test_citations_wrong_or_not_json() -> None:
    wrong = {"placements": [{"sentence": 2, "source": 1}]}
    assert asyncio.run(run_model_test(FakeModel(placements=wrong))).structured == "wrong"
    assert asyncio.run(run_model_test(FakeModel(placements={"x": 1}))).structured == "invalid"
    result = asyncio.run(run_model_test(FakeModel(bad_json=True)))
    assert result.structured == "invalid" and "⚠️ Find citations" in result.summary


def test_slow_models_are_called_slow() -> None:
    result = ModelTestResult(True, "right", 3.2, 30.0)
    assert result.summary.endswith("About 3 words a second, slow on this computer.")


def tools(tmp_path) -> ModelTools:
    settings = SettingsService(EventBus(), SettingsStore(tmp_path / "config", environ={}))
    settings.set("ai", ("model",), "qwen2.5:7b")
    return ModelTools(AIService(settings=settings), tests_file=tmp_path / "model_tests.json")


def test_results_are_kept_per_provider_and_model(tmp_path, monkeypatch) -> None:
    t = tools(tmp_path)

    async def fake_test(provider):
        return ModelTestResult(True, "wrong", 20.0, 9.0)

    monkeypatch.setattr(models_module, "run_model_test", fake_test)
    assert t.result("qwen2.5:7b") is None
    result = asyncio.run(t.test())
    assert result.date and t.result("qwen2.5:7b") == result
    assert "ollama:qwen2.5:7b" in json.loads((tmp_path / "model_tests.json").read_text())
    assert t.result("other:1b") is None


def test_download_jobs_progress_and_cancel(tmp_path, monkeypatch) -> None:
    t = tools(tmp_path)

    async def pull(self, name):
        for done in (1, 5, 10):
            yield (done * GB, 10 * GB)
            await asyncio.sleep(0.01 if name != "slow:1b" else 10)

    monkeypatch.setattr(OllamaProvider, "pull", pull)

    async def go():
        job = t.download("qwen3:8b")
        assert t.download("qwen3:8b") is job  # one download per model
        await job.task
        slow = t.download("slow:1b")
        await asyncio.sleep(0.05)
        t.cancel("slow:1b")
        with pytest.raises(asyncio.CancelledError):
            await slow.task
        return job, slow

    job, slow = asyncio.run(go())
    assert job.finished and job.fraction == 1.0
    assert slow.error == "Cancelled." and slow.fraction == 0.1


def test_disk_space(tmp_path, monkeypatch) -> None:
    t = tools(tmp_path)
    monkeypatch.setattr(models_module, "free_disk_bytes", lambda: 4 * GB)
    assert "needs about 5.2 GB, and 4.0 GB is free" in t.disk_problem(5.2)
    assert t.disk_problem(2.0) == ""


def test_a_download_asked_to_be_used_becomes_the_model(tmp_path, monkeypatch) -> None:
    t = tools(tmp_path)  # the model setting is qwen2.5:7b

    async def pull(self, name):
        yield (GB, GB)

    monkeypatch.setattr(OllamaProvider, "pull", pull)

    async def go(name, use):
        await t.download(name, use=use).task

    asyncio.run(go("qwen3.5:9b", False))
    assert t.ai.settings.get("ai").model == "qwen2.5:7b"  # downloaded only
    asyncio.run(go("gemma4:12b", True))
    assert t.ai.settings.get("ai").model == "gemma4:12b"  # used, Settings open or not
