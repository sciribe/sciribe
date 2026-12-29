"""Knowing when Sciribe is offline (PLAN.md §2.8)."""

import asyncio

import httpx

from sciribe.config.store import SettingsStore
from sciribe.core.events import EventBus
from sciribe.services.ai import AIService
from sciribe.services.connection import CHECK_URL, ConnectionMonitor
from sciribe.services.settings import SettingsService


def monitor(answer):
    seen = []

    def handler(request):
        seen.append(str(request.url))
        if answer is None:
            raise httpx.ConnectError("no network")
        return httpx.Response(answer)

    m = ConnectionMonitor(lambda: True, transport=httpx.MockTransport(handler))
    return m, seen


def test_the_outside_check():
    m, seen = monitor(204)
    assert asyncio.run(m.check()) and not m.offline
    assert seen == [CHECK_URL]
    m, _ = monitor(None)
    assert not asyncio.run(m.check()) and m.offline


def test_window_signal_and_listeners():
    m, _ = monitor(204)
    changes = []
    m.listeners.append(lambda: changes.append(m.offline))
    m.window_signal(False)
    assert m.offline and changes == [True]
    m.window_signal(False)  # no change, no call
    assert changes == [True]
    asyncio.run(m.check())  # an answer came: online whatever the window said
    assert not m.offline and changes == [True, False]


def test_check_now_and_a_failed_request_wake_the_check():
    """Both are called by the window (a settings change; a request that failed): they
    must exist and wake the checking loop."""
    m, _ = monitor(204)
    m.check_now()
    assert m._wake.is_set()
    m._wake.clear()
    m.request_failed()
    assert m._wake.is_set()


def service(tmp_path, provider="ollama"):
    settings = SettingsService(EventBus(), SettingsStore(tmp_path / "config", environ={}))
    settings.set("ai", ("provider",), provider)
    ai = AIService(settings=settings)
    ai.connection = ConnectionMonitor(ai.needs_internet)
    return ai


def test_what_is_greyed_offline(tmp_path):
    local = service(tmp_path / "a")
    assert local.needs_internet()  # Find citations searches the sources (step 8a)
    local.connection.window_signal(False)
    sources = "Needs the internet to search for sources. You are offline."
    # Elaborate works offline; the citation actions search the sources.
    assert local.offline_reasons() == {"find_citations": sources, "refine_cite": sources}

    cloud = service(tmp_path / "b", "anthropic")
    assert cloud.needs_internet()
    assert cloud.offline_reasons() == {}  # online
    cloud.connection.window_signal(False)
    why = "Needs the internet to reach Anthropic. You are offline."
    keys = [
        "elaborate",
        "explain",
        "refine",
        "ask",
        "suggest_title",
        "suggest_abstract",
        "suggest_keywords",
        "fix_latex",
    ]
    assert cloud.offline_reasons() == dict.fromkeys(keys, why) | {
        "find_citations": sources,
        "refine_cite": sources,
    }
