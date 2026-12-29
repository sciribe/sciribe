"""The hardware check's verdict (PLAN.md §8.2)."""

import asyncio

import httpx
import pytest

from sciribe.core.ai.hardware import GB, Gpu, Hardware, gpu_text, verdict
from sciribe.core.ai.model_test import ModelTestResult
from sciribe.core.ai.providers import OllamaProvider


def hw(memory_gb, disk_gb=100, **kw):
    return Hardware(int(memory_gb * GB), int(disk_gb * GB), **kw)


def test_below_the_minimum_memory_recommends_cloud():
    v = verdict(hw(8))
    assert v.level == "below" and not v.local_ok
    assert "at least 16 GB" in v.text and "has 8 GB" in v.text and "cloud" in v.text


def test_too_little_disk():
    v = verdict(hw(32, disk_gb=6))
    assert v.level == "below" and "10 GB of free disk" in v.text and "6 GB free" in v.text


def test_medium_and_large():
    assert verdict(hw(16)).level == "medium"
    assert verdict(hw(15.8)).level == "medium"  # "16 GB" as the system reports it
    assert verdict(hw(18)).level == "medium"
    assert verdict(hw(32)).level == "large"
    assert verdict(hw(16, gpus=[Gpu("RTX 4090", 24 * GB)])).level == "large"
    assert verdict(hw(16, gpus=[Gpu("RTX 4060", 8 * GB)])).level == "medium"


def test_unknown_memory_is_not_refused():
    assert verdict(Hardware(None, None)).local_ok


def test_lines():
    mac = dict(hw(18, 120, chip="Apple M3 Pro", shared_memory=True).lines())
    assert mac["Memory"] == "18 GB (Apple M3 Pro, shared with the graphics)"
    assert mac["Free disk"].startswith("120 GB") and "Graphics" not in mac
    pc = dict(hw(32, gpu_checked=True).lines())
    assert pc["Graphics"] == "No NVIDIA GPU detected"
    nv = dict(hw(32, gpus=[Gpu("RTX 4090", 24 * GB)], gpu_checked=True).lines())
    assert nv["Graphics"] == "RTX 4090, 24 GB"


def test_gpu_text_in_the_test_result():
    assert gpu_text(None) == ""
    assert gpu_text(1.0) == "Runs fully on the graphics chip."
    assert "processor only" in gpu_text(0.0)
    assert gpu_text(0.4).startswith("Only 40%")
    result = ModelTestResult(True, "right", 20, 8, gpu_share=1.0)
    assert result.summary.endswith("About 20 words a second. Runs fully on the graphics chip.")
    assert ModelTestResult.from_dict(result.to_dict()).gpu_share == 1.0
    assert "graphics" not in ModelTestResult(True, "right", 20, 8).summary


def test_gpu_share_from_ollama_ps():
    def handler(request):
        assert request.url.path == "/api/ps"
        return httpx.Response(
            200,
            json={"models": [{"name": "qwen3:8b", "size": 6000, "size_vram": 2400}]},
        )

    provider = OllamaProvider(model="qwen3:8b", transport=httpx.MockTransport(handler))
    assert asyncio.run(provider.gpu_share()) == pytest.approx(0.4)
    assert asyncio.run(provider.gpu_share("other:1b")) is None
