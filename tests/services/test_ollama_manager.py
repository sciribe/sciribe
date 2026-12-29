"""Finding, starting and stopping Ollama (PLAN.md §8.3), with a fake Ollama."""

import asyncio
import json
from pathlib import Path

import pytest

from sciribe.config.store import SettingsStore
from sciribe.core.ai.providers import OllamaProvider, ProviderUnavailable, Reply
from sciribe.core.events import EventBus
from sciribe.services import ollama_manager
from sciribe.services.ai import AIService
from sciribe.services.ollama_manager import OllamaManager
from sciribe.services.settings import SettingsService


class FakeOllama:
    """Installed or not, running or not; records what Sciribe does to it."""

    def __init__(self, *, installed: bool = True, running: bool = False) -> None:
        self.installed, self.running = installed, running
        self.launched: list[str] = []
        self.killed: list[int] = []

    def find(self) -> Path | None:
        return Path("/fake/ollama") if self.installed else None

    def launch(self, program: Path, host: str) -> int:
        self.launched.append(host)
        self.running = True
        return 4242

    def kill(self, pid: int) -> None:
        self.killed.append(pid)
        self.running = False

    async def probe(self, host: str) -> str:
        if not self.running:
            raise ProviderUnavailable("not running")
        return "0.99"


def setup(tmp_path, fake: FakeOllama, **ollama) -> tuple[OllamaManager, SettingsService]:
    settings = SettingsService(EventBus(), SettingsStore(tmp_path / "config", environ={}))
    for key, value in ollama.items():
        settings.set("ollama", (key,), value)
    manager = OllamaManager(
        settings,
        state_file=tmp_path / "session.json",
        find=fake.find,
        launch=fake.launch,
        kill=fake.kill,
        probe=fake.probe,
    )
    return manager, settings


@pytest.fixture(autouse=True)
def fast_start(monkeypatch) -> None:
    monkeypatch.setattr(ollama_manager, "START_WAIT_SECONDS", 1)


def test_starts_when_chosen_and_stops_what_it_started(tmp_path) -> None:
    fake = FakeOllama()
    manager, _ = setup(tmp_path, fake)
    asyncio.run(manager.on_launch())
    assert fake.launched == ["http://127.0.0.1:11434"] and "starting Ollama" in manager.notice
    status = asyncio.run(manager.status())
    assert status.state == "running" and status.ours
    assert json.loads((tmp_path / "session.json").read_text())["ollama"]["pid"] == 4242
    assert manager.stop_if_ours()
    assert fake.killed == [4242]
    assert "ollama" not in json.loads((tmp_path / "session.json").read_text())


def test_leaves_alone_an_ollama_that_was_already_running(tmp_path) -> None:
    fake = FakeOllama(running=True)
    manager, _ = setup(tmp_path, fake)
    asyncio.run(manager.on_launch())
    assert fake.launched == [] and not manager.notice
    assert not manager.stop_if_ours() and fake.killed == []


def test_always_leave_running(tmp_path) -> None:
    fake = FakeOllama()
    manager, _ = setup(tmp_path, fake, leave_running=True)
    asyncio.run(manager.on_launch())
    assert not manager.stop_if_ours() and fake.killed == [] and fake.running


def test_no_start_when_turned_off_another_provider_or_a_remote_host(tmp_path) -> None:
    for options in ({"auto_start": False}, {"host": "http://gpu-server.lab:11434"}):
        fake = FakeOllama()
        manager, _ = setup(tmp_path / str(len(options)), fake, **options)
        asyncio.run(manager.on_launch())
        assert fake.launched == []
    fake = FakeOllama()
    manager, settings = setup(tmp_path / "cloud", fake)
    settings.set("ai", ("provider",), "anthropic")
    asyncio.run(manager.on_launch())
    assert fake.launched == []


def test_a_record_left_by_a_crash(tmp_path) -> None:
    record = {"ollama": {"pid": 77, "host": "http://127.0.0.1:11434"}}
    (tmp_path / "session.json").write_text(json.dumps(record))
    fake = FakeOllama(running=True)  # still running: still ours
    manager, _ = setup(tmp_path, fake)
    asyncio.run(manager.on_launch())
    assert manager.stop_if_ours() and fake.killed == [77]

    (tmp_path / "session.json").write_text(json.dumps(record))
    fake = FakeOllama(running=False)  # gone: forgotten, and started afresh
    manager, _ = setup(tmp_path, fake)
    asyncio.run(manager.on_launch())
    assert fake.launched and manager.stop_if_ours() and fake.killed == [4242]


def test_installed_during_the_session_is_stopped_whoever_started_it(tmp_path, monkeypatch) -> None:
    fake = FakeOllama(installed=False)
    manager, _ = setup(tmp_path, fake)
    asyncio.run(manager.on_launch())
    assert asyncio.run(manager.status()).state == "missing"
    fake.installed = fake.running = True  # the user installed and opened it
    assert asyncio.run(manager.status()).ours
    stopped = []
    monkeypatch.setattr(
        OllamaManager, "_stop_installed", staticmethod(lambda: stopped.append(1) or True)
    )
    assert manager.stop_if_ours() and stopped == [1]


def test_an_action_starts_ollama_when_needed(tmp_path) -> None:
    fake = FakeOllama()

    class FakeProvider(OllamaProvider):
        calls = 0

        async def chat(self, system, user, *, temperature=0.4):
            self.calls += 1
            if not fake.running:
                raise ProviderUnavailable("Ollama is not running")
            return Reply("A longer sentence.")

    provider = FakeProvider()
    ai = AIService(provider)
    ai.ollama, _ = setup(tmp_path, fake)
    suggestion = asyncio.run(ai.elaborate("A sentence."))
    assert suggestion.revised == "A longer sentence."
    assert provider.calls == 2 and fake.launched  # started, then tried again

    fake.running = False
    ai.ollama, _ = setup(tmp_path / "off", FakeOllama(), auto_start=False)
    with pytest.raises(ProviderUnavailable):
        asyncio.run(ai.elaborate("A sentence."))
