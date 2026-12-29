"""Downloading Ollama models and testing models (PLAN.md §8.4). Downloads run in the
background, so closing Settings doesn't stop them; test results are kept in
state/model_tests.json and shown with the model."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

from sciribe.config.paths import state_dir
from sciribe.core.ai.model_test import ModelTestResult, run_model_test
from sciribe.core.ai.providers import OllamaProvider, ProviderError
from sciribe.core.text import tx
from sciribe.services.ai import AIService

GB = 1024**3


@dataclass
class Download:
    name: str
    done: int = 0
    total: int = 0
    error: str = ""
    finished: bool = False
    listed: bool = False  # Settings has shown the new model in its list
    use: bool = False  # chosen as the model once downloaded (step 6e-3)
    task: asyncio.Task | None = field(default=None, repr=False)

    @property
    def fraction(self) -> float:
        return self.done / self.total if self.total else 0.0

    @property
    def running(self) -> bool:
        return not self.finished and not self.error


def models_folder() -> Path:
    """Where Ollama keeps its models (OLLAMA_MODELS, else ~/.ollama/models)."""
    return Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")


def free_disk_bytes() -> int | None:
    folder = models_folder()
    while not folder.exists() and folder != folder.parent:
        folder = folder.parent
    try:
        return shutil.disk_usage(folder).free
    except OSError:
        return None


class ModelTools:
    def __init__(self, ai: AIService, *, tests_file: Path | None = None) -> None:
        self.ai = ai
        self.file = tests_file or state_dir() / "model_tests.json"
        self.downloads: dict[str, Download] = {}

    # ------------------------------------------------------------ downloads
    def disk_problem(self, size_gb: float) -> str:
        """Why a download of about `size_gb` would not fit, or ""."""
        free = free_disk_bytes()
        if free is not None and free < size_gb * GB * 1.1:
            return tx("ollama.not_enough_disk", need=f"{size_gb:.1f}", free=f"{free / GB:.1f}")
        return ""

    def download(self, name: str, *, use: bool = False) -> Download:
        """Start downloading `name` into Ollama (or return the running download); `use`:
        make it the model when done, even if Settings was closed meanwhile."""
        name = name.strip()
        current = self.downloads.get(name)
        if current and current.running:
            current.use = current.use or use
            return current
        job = Download(name, use=use)
        job.task = asyncio.create_task(self._download(job))
        self.downloads[name] = job
        return job

    async def _download(self, job: Download) -> None:
        provider = self.ai.provider
        if not isinstance(provider, OllamaProvider):
            provider = OllamaProvider(host=self.ai.settings.get("ollama").host)
        try:
            if self.ai.ollama and not await self.ai.ollama.ensure_running():
                await provider.version()  # says why Ollama can't be reached
            async for done, total in provider.pull(job.name):
                job.done, job.total = done, total
            job.finished = True
            settings = getattr(self.ai, "settings", None)
            if job.use and settings and self.ai.provider_key == "ollama":
                if self.ai.model != job.name:
                    settings.set("ai", ("model",), job.name)
        except ProviderError as exc:
            job.error = str(exc)
        except asyncio.CancelledError:
            job.error = "Cancelled."
            raise

    def cancel(self, name: str) -> None:
        job = self.downloads.get(name)
        if job and job.task and not job.task.done():
            job.task.cancel()

    # ------------------------------------------------------------ tests
    def _key(self, model: str) -> str:
        return f"{self.ai.provider_key}:{model}"

    def _read(self) -> dict:
        try:
            data = json.loads(self.file.read_text("utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def result(self, model: str) -> ModelTestResult | None:
        data = self._read().get(self._key(model))
        try:
            return ModelTestResult.from_dict(data) if data else None
        except TypeError:
            return None

    async def test(self, model: str | None = None) -> ModelTestResult:
        """Test the chosen provider's `model` (the current one by default) and keep the
        result. Raises ProviderError if the model can't be reached."""
        model = model or self.ai.model
        provider = self.ai.provider
        if model != provider.model:
            provider = replace(provider, model=model)  # the same provider, another model
        result = await self.ai._with_ollama(lambda: run_model_test(provider))
        result.date = date.today().isoformat()
        if self.ai.usage:  # the usage meter counts tests too (PLAN.md §8.2)
            self.ai.usage.record(
                self.ai.provider_key, model, "model_test", result.usage, requests=3
            )
        if isinstance(provider, OllamaProvider):  # measured, not guessed (PLAN.md §8.2)
            try:
                result.gpu_share = await provider.gpu_share()
            except ProviderError:
                pass
        data = self._read()
        data[self._key(model)] = result.to_dict()
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps(data, indent=2), "utf-8")
        return result
