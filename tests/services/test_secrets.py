"""API keys in the keychain, and choosing the provider (PLAN.md §8.1)."""

from dataclasses import dataclass

import keyring
import pytest
from keyring.errors import KeyringError

from sciribe.config.store import SettingsStore
from sciribe.core.ai.providers import PROVIDERS, OllamaProvider
from sciribe.core.ai.providers.catalog import BY_KEY, CATALOG
from sciribe.core.events import EventBus
from sciribe.services.ai import AIService
from sciribe.services.secrets import Secrets, SecretsError
from sciribe.services.settings import SettingsService


def test_keys_are_kept_per_provider(memory_keyring) -> None:
    secrets = Secrets()
    assert secrets.get("openai") is None and not secrets.has("openai")
    secrets.set("openai", "  sk-test-1234567890abcd \n")
    secrets.set("anthropic", "sk-ant-zzzz")
    assert secrets.get("openai") == "sk-test-1234567890abcd"  # trimmed
    assert memory_keyring.items[("Sciribe", "openai-api-key")] == "sk-test-1234567890abcd"
    secrets.delete("openai")
    secrets.delete("openai")  # removing a missing key is fine
    assert not secrets.has("openai") and secrets.has("anthropic")


def test_an_empty_key_or_no_keychain_is_refused(monkeypatch) -> None:
    secrets = Secrets()
    with pytest.raises(SecretsError, match="empty"):
        secrets.set("openai", "   ")

    def broken(*args):
        raise KeyringError("no backend")

    monkeypatch.setattr(keyring, "set_password", broken)
    with pytest.raises(SecretsError, match="keychain"):
        secrets.set("openai", "sk-x")
    # A keychain that accepts but does not store (keyring's null backend).
    monkeypatch.setattr(keyring, "set_password", lambda *a: None)
    with pytest.raises(SecretsError, match="keychain"):
        secrets.set("openai", "sk-x")


def test_masked_shows_only_the_ends() -> None:
    assert Secrets.masked("sk-proj-abcdefghijklmnop") == "sk-p…mnop"
    assert Secrets.masked("short") == "••••••••"


def test_catalog_lists_the_v1_providers() -> None:
    assert [p.key for p in CATALOG] == ["ollama", "openai", "anthropic", "gemini", "mistral", "xai"]
    assert all(p.key_page.startswith("https://") for p in CATALOG if not p.local)
    assert BY_KEY["ollama"].local


@dataclass
class FakeCloud:
    model: str = "fake-large"
    timeout: float = 60.0
    api_key: str = ""
    name = "Fake"
    local = False


@pytest.fixture
def with_fake_openai(monkeypatch):
    monkeypatch.setitem(PROVIDERS._items, "openai", FakeCloud)


def service(tmp_path) -> tuple[AIService, SettingsService]:
    settings = SettingsService(EventBus(), SettingsStore(tmp_path, environ={}))
    return AIService(settings=settings), settings


def test_switching_provider_uses_its_model_and_key(tmp_path, with_fake_openai) -> None:
    ai, settings = service(tmp_path)
    assert isinstance(ai.provider, OllamaProvider)
    ai.secrets.set("openai", "sk-1")
    ai.choose_provider("openai")
    assert isinstance(ai.provider, FakeCloud)
    # The provider's recommended model (Phase 6 step 6e-2), kept as "recommended".
    assert settings.get("ai").model == "recommended" and ai.model == "gpt-6.2-sol"
    assert ai.provider.api_key == "sk-1"
    ai.secrets.set("openai", "sk-2")
    ai.key_changed("openai")
    assert ai.provider.api_key == "sk-2"
    ai.choose_provider("ollama")
    assert isinstance(ai.provider, OllamaProvider)
    assert ai.model in ("gemma4:12b", "qwen3.5:4b")  # by this computer's memory


def test_an_unknown_provider_falls_back_to_ollama(tmp_path) -> None:
    ai, settings = service(tmp_path)
    settings.set("ai", ("provider",), "nonsense")
    assert ai.provider_key == "ollama" and isinstance(ai.provider, OllamaProvider)


def test_every_catalog_provider_has_an_adapter(tmp_path) -> None:
    ai, settings = service(tmp_path)
    for info in CATALOG:
        assert info.key in PROVIDERS
        if not info.local:
            ai.secrets.set(info.key, "k-123")
        ai.choose_provider(info.key)
        if info.later:  # shown greyed, not offered yet: Ollama stays
            assert ai.provider_key == "ollama"
            continue
        assert ai.provider.local == info.local
        assert ai.provider.name and ai.model
        assert info.local or ai.provider.api_key == "k-123"
