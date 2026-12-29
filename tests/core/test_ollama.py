"""The Ollama provider against a fake Ollama (httpx MockTransport)."""

import asyncio
import json

import httpx
import pytest

from sciribe.core.ai.providers import (
    BadAnswer,
    Chunk,
    ModelMissing,
    OllamaProvider,
    ProviderTimeout,
    ProviderUnavailable,
    Reply,
    Usage,
)
from sciribe.services.ai import AIService


def provider(handler) -> OllamaProvider:
    return OllamaProvider(model="m", transport=httpx.MockTransport(handler))


def answer(content: str, **extra) -> httpx.Response:
    body = {"message": {"content": content}, "done": True}
    return httpx.Response(200, json={**body, "prompt_eval_count": 12, "eval_count": 5, **extra})


def test_chat_sends_context_length_and_returns_usage() -> None:
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        return answer("Hello.")

    reply = asyncio.run(provider(handler).chat("sys", "user", temperature=0.2))
    assert reply == Reply("Hello.", Usage(12, 5))
    assert sent["stream"] is False
    assert sent["options"] == {"num_ctx": 8192, "temperature": 0.2}
    assert [m["role"] for m in sent["messages"]] == ["system", "user"]
    assert "format" not in sent


def test_stream_yields_pieces_and_usage_last() -> None:
    lines = [
        {"message": {"content": "Hel"}, "done": False},
        {"message": {"content": "lo."}, "done": False},
        {"message": {"content": ""}, "done": True, "prompt_eval_count": 3, "eval_count": 2},
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["stream"] is True
        return httpx.Response(200, content="\n".join(json.dumps(x) for x in lines) + "\n")

    async def collect() -> list[Chunk]:
        return [c async for c in provider(handler).stream("s", "u")]

    assert asyncio.run(collect()) == [Chunk("Hel"), Chunk("lo."), Chunk("", Usage(3, 2))]


def test_structured_sends_schema_and_parses() -> None:
    schema = {"type": "object", "properties": {"n": {"type": "integer"}}}

    def handler(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)
        assert sent["format"] == schema and sent["options"]["temperature"] == 0.0
        return answer('{"n": 3}')

    reply = asyncio.run(provider(handler).structured("s", "u", schema))
    assert reply.data == {"n": 3} and reply.usage == Usage(12, 5)


def test_structured_refuses_text_that_is_not_json() -> None:
    with pytest.raises(BadAnswer, match="did not answer in the form"):
        asyncio.run(provider(lambda r: answer("Sure! n is 3")).structured("s", "u", {}))


def test_missing_model_says_how_to_get_it() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404, json={"error": "model 'm' not found"})

    with pytest.raises(ModelMissing, match="ollama pull m"):
        asyncio.run(provider(handler).chat("s", "u"))
    with pytest.raises(ModelMissing):
        asyncio.run(anext(provider(handler).stream("s", "u")))


def test_not_running_and_timeout() -> None:
    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(ProviderUnavailable, match="not running"):
        asyncio.run(provider(refused).chat("s", "u"))
    with pytest.raises(ProviderUnavailable):
        asyncio.run(provider(refused).list_models())
    with pytest.raises(ProviderTimeout, match="longer than"):
        asyncio.run(provider(slow).chat("s", "u"))


def test_cancelling_a_stream_stops_it() -> None:
    async def endless():
        while True:
            yield (json.dumps({"message": {"content": "x"}, "done": False}) + "\n").encode()
            await asyncio.sleep(0.01)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=endless())

    async def run() -> int:
        got = 0

        async def read() -> None:
            nonlocal got
            async for _ in provider(handler).stream("s", "u"):
                got += 1

        task = asyncio.create_task(read())
        await asyncio.sleep(0.1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        return got

    assert asyncio.run(run()) > 0


def test_actions_carry_usage() -> None:
    ai = AIService(provider(lambda r: answer("A longer sentence.")))
    suggestion = asyncio.run(ai.elaborate("A sentence."))
    assert suggestion.revised == "A longer sentence."
    assert suggestion.usage == Usage(12, 5)
    assert ai.provider.name == "Ollama" and ai.provider.local


def test_the_latex_view_tells_the_model_the_text_is_latex() -> None:
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content)["messages"][0]["content"])
        return answer("We do not \\emph{expect} it.")

    ai = AIService(provider(handler))
    asyncio.run(ai.run_action("refine", "We dont \\emph{expect} it."))
    asyncio.run(ai.run_action("refine", "We dont \\emph{expect} it.", latex=True))
    assert "LaTeX source" not in sent[0]
    assert "LaTeX source" in sent[1] and "\\cite" in sent[1]
    # The forms to write in (core/structures.py) go with it, in either view; the
    # caller gives them only where they apply.
    style = "Write new LaTeX only in the forms Sciribe supports."
    asyncio.run(ai.run_action("refine", "We dont.", latex=True, style=style))
    asyncio.run(ai.run_action("refine", "We dont.", style=style))
    asyncio.run(ai.run_action("refine", "We dont."))
    assert style in sent[2] and "LaTeX source" in sent[2]
    assert style in sent[3] and "LaTeX source" not in sent[3]
    assert style not in sent[4]


def test_thinking_is_sent_only_to_models_that_can_think() -> None:
    """Auto sends nothing; On / Off go only to models Ollama lists as thinking, and
    older Ollama (no capabilities) gets nothing (PLAN.md §8.4)."""
    tags = {
        "models": [
            {"name": "thinker:latest", "capabilities": ["completion", "thinking"]},
            {"name": "plain", "capabilities": ["completion"]},
            {"name": "old"},
        ]
    }
    sent: list[dict] = []
    asked = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            asked.append(1)
            return httpx.Response(200, json=tags)
        sent.append(json.loads(request.content))
        return answer('{"a": 1}')

    def think(model: str, thinking: str, call: str = "chat") -> object:
        p = provider(handler)
        p.model, p.thinking = model, thinking
        if call == "chat":
            asyncio.run(p.chat("sys", "user"))
        else:
            asyncio.run(p.structured("sys", "user", {"type": "object"}))
        return sent[-1].get("think", "none")

    assert think("thinker", "auto") == "none"
    assert think("thinker", "off") is False
    assert think("thinker", "on", "structured") is True
    assert think("plain", "off") == "none"
    assert think("old", "off") == "none"
    assert think("missing", "on") == "none"
    p = provider(handler)
    p.model, p.thinking = "thinker", "off"
    before = len(asked)
    asyncio.run(p.chat("sys", "user"))
    asyncio.run(p.chat("sys", "user"))
    assert len(asked) - before == 1  # asked once per model


def test_a_model_that_thinks_anyway_has_its_thinking_dropped() -> None:
    """Off, a model that always thinks writes its thinking into the answer: it is
    dropped, and from then on the model thinks the normal way (kept apart)."""
    tags = {"models": [{"name": "always", "capabilities": ["completion", "thinking"]}]}
    sent: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/tags":
            return httpx.Response(200, json=tags)
        sent.append(json.loads(request.content))
        if sent[-1].get("think") is False:
            if sent[-1]["stream"]:
                lines = [
                    {"message": {"content": "Hmm, let me "}, "done": False},
                    {"message": {"content": "see.\n</think>\n\nPar"}, "done": False},
                    {"message": {"content": "is"}, "done": True, "eval_count": 3},
                ]
                body = "\n".join(json.dumps(x) for x in lines)
                return httpx.Response(200, text=body)
            return answer("Hmm, the user asks.\n</think>\n\nParis")
        return answer("Paris")

    p = provider(handler)
    p.model, p.thinking = "always", "off"
    assert asyncio.run(p.chat("sys", "user")).text == "Paris"
    assert p.ignores_off()
    assert asyncio.run(p.chat("sys", "user")).text == "Paris"
    assert sent[-1]["think"] is True

    s = provider(handler)
    s.model, s.thinking = "always", "off"

    async def pieces() -> list[str]:
        return [c.text async for c in s.stream("sys", "user")]

    assert "".join(asyncio.run(pieces())) == "Paris"
    assert s.ignores_off()
