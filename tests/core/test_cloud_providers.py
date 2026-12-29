"""The cloud adapters against fake servers (httpx MockTransport): what each sends,
and how its answers, streams, structured answers and errors are read."""

import asyncio
import json

import httpx
import pytest

from sciribe.core.ai.providers import (
    AnthropicProvider,
    BadAnswer,
    Chunk,
    GeminiProvider,
    KeyMissing,
    KeyRefused,
    MistralProvider,
    ModelMissing,
    OpenAIProvider,
    ProviderError,
    ProviderUnavailable,
    Usage,
    XAIProvider,
)

SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}


def make(cls, handler, **kw):
    return cls(api_key="k-1", model="m-1", transport=httpx.MockTransport(handler), **kw)


def sse(*events) -> httpx.Response:
    body = "".join(f"data: {json.dumps(e)}\n\n" for e in events)
    return httpx.Response(200, content=body, headers={"content-type": "text/event-stream"})


def run(coro):
    return asyncio.run(coro)


def collect(provider) -> list[Chunk]:
    async def go():
        return [c async for c in provider.stream("sys", "user")]

    return run(go())


# OpenAI, xAI, Mistral ---------------------------------------------------------


def openai_answer(content: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 9, "completion_tokens": 4},
        },
    )


@pytest.mark.parametrize(
    ("cls", "host"),
    [
        (OpenAIProvider, "api.openai.com"),
        (XAIProvider, "api.x.ai"),
        (MistralProvider, "api.mistral.ai"),
    ],
)
def test_openai_style_chat(cls, host) -> None:
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return openai_answer("Hi.")

    reply = run(make(cls, handler).chat("sys", "user", temperature=0.3))
    assert reply.text == "Hi." and reply.usage == Usage(9, 4)
    assert seen["url"] == f"https://{host}/v1/chat/completions"
    assert seen["auth"] == "Bearer k-1"
    body = seen["body"]
    assert body["model"] == "m-1"
    # OpenAI's reasoning models refuse a temperature, so it's sent only to GPT-4.
    assert body.get("temperature") == (None if cls is OpenAIProvider else 0.3)
    assert body["messages"] == [
        {"role": "system", "content": "sys"},
        {"role": "user", "content": "user"},
    ]


def test_openai_stream_asks_for_usage_and_reads_it() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["stream"] is True and body["stream_options"] == {"include_usage": True}
        events = [
            {"choices": [{"delta": {"role": "assistant"}}]},
            {"choices": [{"delta": {"content": "Hel"}}]},
            {"choices": [{"delta": {"content": "lo"}}]},
            {"choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 2}},
        ]
        body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
        return httpx.Response(200, content=body)

    assert collect(make(OpenAIProvider, handler)) == [
        Chunk("Hel"),
        Chunk("lo"),
        Chunk("", Usage(5, 2)),
    ]


def test_mistral_stream_does_not_send_stream_options() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "stream_options" not in json.loads(request.content)
        return sse(
            {
                "choices": [{"delta": {"content": "x"}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1},
            }
        )

    assert collect(make(MistralProvider, handler))[-1] == Chunk("", Usage(1, 1))


def test_openai_structured_sends_schema() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["response_format"]["type"] == "json_schema"
        assert body["response_format"]["json_schema"]["schema"] == SCHEMA
        return openai_answer('{"n": 2}')

    assert run(make(OpenAIProvider, handler).structured("s", "u", SCHEMA)).data == {"n": 2}
    with pytest.raises(BadAnswer):
        run(make(OpenAIProvider, lambda r: openai_answer("two")).structured("s", "u", SCHEMA))


def test_a_model_that_refuses_a_temperature_is_asked_again_without() -> None:
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append("temperature" in body)
        if "temperature" in body:
            return httpx.Response(
                400,
                json={
                    "error": {"message": "Unsupported value: 'temperature' does not support 0.4"}
                },
            )
        return openai_answer("ok")

    provider = make(XAIProvider, handler)
    assert run(provider.chat("s", "u")).text == "ok"
    assert run(provider.chat("s", "u")).text == "ok"
    assert sent == [True, False, False]  # remembered


def test_openai_models_leave_out_those_that_do_not_write() -> None:
    ids = ["gpt-x", "text-embedding-3-large", "tts-1", "whisper-1", "gpt-y", "dall-e-3"]

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json={"data": [{"id": i} for i in ids]})

    assert run(make(OpenAIProvider, handler).list_models()) == ["gpt-x", "gpt-y"]


@pytest.mark.parametrize(
    ("model", "effort", "temperature"),
    [("gpt-6.2-sol", "none", False), ("gpt-4.1", None, True)],
)
def test_openai_thinking_off_and_temperature_by_model(model, effort, temperature) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body.get("reasoning_effort") == effort
        assert ("temperature" in body) is temperature
        return openai_answer("ok")

    provider = make(OpenAIProvider, handler, thinking="off")
    provider.model = model
    assert run(provider.chat("s", "u")).text == "ok"


def test_openai_a_refused_effort_moves_to_the_next_and_is_remembered() -> None:
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        effort = json.loads(request.content).get("reasoning_effort")
        sent.append(effort)
        if effort in ("none", "minimal"):
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": f"Unsupported value: 'reasoning_effort' does not support "
                        f"'{effort}' with this model.",
                        "code": "unsupported_value",
                    }
                },
            )
        return openai_answer("ok")

    provider = make(OpenAIProvider, handler, thinking="off")
    provider.model = "gpt-6.1-sol"
    run(provider.chat("s", "u"))
    run(provider.chat("s", "u"))
    assert sent == ["none", "minimal", "low", "low"]
    assert "always thinks" in provider.thinking_note()


def test_openai_goes_straight_to_an_effort_its_refusal_lists() -> None:
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        effort = json.loads(request.content).get("reasoning_effort")
        sent.append(effort)
        if effort != "low":
            return httpx.Response(
                400,
                json={
                    "error": {
                        "message": f"Unsupported value: 'reasoning_effort' does not support "
                        f"'{effort}' with this model. Supported values are: 'low', 'medium', "
                        "'high', and 'xhigh'."
                    }
                },
            )
        return openai_answer("ok")

    provider = make(OpenAIProvider, handler, thinking="off")
    provider.model = "gpt-6.2-sol"
    run(provider.chat("s", "u"))
    assert sent == ["none", "low"]


def test_openai_auto_sends_no_effort_and_mistral_never_does() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert "reasoning_effort" not in json.loads(request.content)
        return openai_answer("ok")

    run(make(OpenAIProvider, handler).chat("s", "u"))
    run(make(MistralProvider, handler, thinking="off").chat("s", "u"))


@pytest.mark.parametrize(
    ("model", "effort"),
    [
        ("grok-4.3", "none"),
        ("grok-4.6", "low"),
        ("grok-4.20-0309-reasoning", "low"),
        ("grok-4.20-0309-non-reasoning", None),
        ("grok-4.20-multi-agent-0309", None),
    ],
)
def test_grok_thinking_off_by_model(model, effort) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content).get("reasoning_effort") == effort
        return openai_answer("ok")

    provider = make(XAIProvider, handler, thinking="off")
    provider.model = model
    assert run(provider.chat("s", "u")).text == "ok"


def test_grok_stream_says_when_the_model_reasons() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return sse(
            {"choices": [{"delta": {"reasoning_content": "Hmm"}}]},
            {"choices": [{"delta": {"content": "Yes"}}]},
            {"choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 40}},
        )

    assert collect(make(XAIProvider, handler)) == [
        Chunk("", thinking=True),
        Chunk("Yes"),
        Chunk("", Usage(3, 40)),
    ]


def test_reasoning_tokens_counted_once_whether_or_not_included() -> None:
    details = {"completion_tokens_details": {"reasoning_tokens": 127}}
    # OpenAI: completion_tokens includes the reasoning; xAI: only the total does.
    openai = {"prompt_tokens": 20, "completion_tokens": 150, "total_tokens": 170, **details}
    xai = {"prompt_tokens": 20, "completion_tokens": 23, "total_tokens": 170, **details}
    assert OpenAIProvider._usage(openai) == Usage(20, 150)
    assert XAIProvider._usage(xai) == Usage(20, 150)


# Anthropic ---------------------------------------------------------------------


def test_anthropic_chat() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://api.anthropic.com/v1/messages"
        assert request.headers["x-api-key"] == "k-1"
        assert request.headers["anthropic-version"] == "2023-06-01"
        body = json.loads(request.content)
        assert body["system"] == "sys" and body["max_tokens"] > 0
        assert body["messages"] == [{"role": "user", "content": "user"}]
        return httpx.Response(
            200,
            json={
                "content": [{"type": "text", "text": "Hi"}, {"type": "text", "text": "!"}],
                "usage": {"input_tokens": 7, "output_tokens": 2},
            },
        )

    reply = run(make(AnthropicProvider, handler).chat("sys", "user"))
    assert reply.text == "Hi!" and reply.usage == Usage(7, 2)


def test_anthropic_stream() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["stream"] is True
        return sse(
            {
                "type": "message_start",
                "message": {"usage": {"input_tokens": 11, "output_tokens": 1}},
            },
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text"}},
            {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hel"}},
            {"type": "ping"},
            {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "lo"}},
            {"type": "message_delta", "usage": {"output_tokens": 3}},
            {"type": "message_stop"},
        )

    assert collect(make(AnthropicProvider, handler)) == [
        Chunk("Hel"),
        Chunk("lo"),
        Chunk("", Usage(11, 3)),
    ]


def test_anthropic_stream_error_event() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return sse(
            {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}
        )

    with pytest.raises(ProviderError, match="Overloaded"):
        collect(make(AnthropicProvider, handler))


def anthropic_answer(*content, usage=(3, 4)) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "content": list(content),
            "usage": {"input_tokens": usage[0], "output_tokens": usage[1]},
        },
    )


def refused(message: str) -> httpx.Response:
    return httpx.Response(
        400, json={"type": "error", "error": {"type": "invalid_request_error", "message": message}}
    )


@pytest.mark.parametrize(
    ("model", "sends"),
    [
        ("claude-haiku-5-5", False),
        ("claude-opus-4-8", False),
        ("claude-sonnet-4-6", True),
        ("claude-sonnet-4-20250514", True),
        ("claude-3-5-haiku-latest", True),
    ],
)
def test_anthropic_temperature_only_for_models_that_take_it(model, sends) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert ("temperature" in json.loads(request.content)) is sends
        return anthropic_answer({"type": "text", "text": "ok"})

    provider = make(AnthropicProvider, handler)
    provider.model = model
    assert run(provider.chat("s", "u")).text == "ok"


def test_anthropic_structured_asks_for_json_output() -> None:
    nested = {
        "type": "object",
        "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {}}}},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        form = body["output_config"]["format"]
        assert form["type"] == "json_schema" and "tools" not in body
        schema = form["schema"]  # every object closed, as the JSON output form needs
        assert schema["additionalProperties"] is False
        assert schema["properties"]["items"]["items"]["additionalProperties"] is False
        return anthropic_answer({"type": "text", "text": '{"items": []}'})

    reply = run(make(AnthropicProvider, handler).structured("s", "u", nested))
    assert reply.data == {"items": []} and reply.usage == Usage(3, 4)
    assert "additionalProperties" not in nested  # the caller's schema untouched


def test_anthropic_structured_falls_back_to_a_forced_tool_for_older_models() -> None:
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append("tools" if "tools" in body else "json")
        if "output_config" in body:
            return refused("output_config.format: not supported on this model")
        assert body["tools"][0]["input_schema"] == SCHEMA
        assert body["tool_choice"] == {"type": "tool", "name": "answer"}
        return anthropic_answer({"type": "tool_use", "name": "answer", "input": {"n": 5}})

    provider = make(AnthropicProvider, handler)
    assert run(provider.structured("s", "u", SCHEMA)).data == {"n": 5}
    assert run(provider.structured("s", "u", SCHEMA)).data == {"n": 5}
    assert sent == ["json", "tools", "tools"]  # remembered


@pytest.mark.parametrize(
    ("model", "sent"),
    [
        ("claude-haiku-5-5", {"thinking": {"type": "disabled"}}),
        ("claude-sonnet-5-5", {"thinking": {"type": "between_tools"}}),
        ("claude-opus-5-5", {"output_config": {"effort": "low"}}),
        ("claude-fable-5-2", {"output_config": {"effort": "low"}}),
    ],
)
def test_anthropic_thinking_off_is_the_least_each_model_allows(model, sent) -> None:
    bodies = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return anthropic_answer({"type": "text", "text": "ok"})

    provider = make(AnthropicProvider, handler, thinking="off")
    provider.model = model
    run(provider.chat("s", "u"))
    for key, value in sent.items():
        assert bodies[0][key] == value
    assert not ({"thinking", "output_config"} - set(sent)) & set(bodies[0])


@pytest.mark.parametrize("thinking", ["auto", "on"])
def test_anthropic_thinking_auto_and_on_leave_it_to_the_model(thinking) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert "thinking" not in body and "output_config" not in body
        return anthropic_answer({"type": "text", "text": "ok"})

    provider = make(AnthropicProvider, handler, thinking=thinking)
    provider.model = "claude-sonnet-5-5"
    assert run(provider.chat("s", "u")).text == "ok"


def test_anthropic_a_refused_off_form_moves_to_the_next_and_is_remembered() -> None:
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        form = body.get("thinking", {}).get("type") or body.get("output_config", {}).get("effort")
        sent.append(form)
        if form in ("disabled", "between_tools"):
            return refused(f"thinking.type: '{form}' is not supported for this model")
        return anthropic_answer({"type": "text", "text": "ok"})

    provider = make(AnthropicProvider, handler, thinking="off")
    provider.model = "claude-new-1"
    assert run(provider.chat("s", "u")).text == "ok"
    assert run(provider.chat("s", "u")).text == "ok"
    assert sent == ["disabled", "between_tools", "low", "low"]


def test_anthropic_off_with_low_effort_joins_the_json_output_form() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        config = json.loads(request.content)["output_config"]
        assert config["effort"] == "low" and config["format"]["type"] == "json_schema"
        return anthropic_answer({"type": "text", "text": '{"n": 2}'})

    provider = make(AnthropicProvider, handler, thinking="off")
    provider.model = "claude-opus-5-5"
    assert run(provider.structured("s", "u", SCHEMA)).data == {"n": 2}


def test_anthropic_stream_says_when_the_model_thinks() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return sse(
            {"type": "message_start", "message": {"usage": {"input_tokens": 5}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking"}},
            {"type": "content_block_delta", "delta": {"type": "thinking_delta", "thinking": ""}},
            {"type": "content_block_start", "index": 1, "content_block": {"type": "text"}},
            {"type": "content_block_delta", "delta": {"type": "text_delta", "text": "Hi"}},
            {"type": "message_delta", "usage": {"output_tokens": 40}},
        )

    assert collect(make(AnthropicProvider, handler)) == [
        Chunk("", thinking=True),
        Chunk("Hi"),
        Chunk("", Usage(5, 40)),  # thinking counted with the answer
    ]


def test_anthropic_a_stream_still_refused_after_every_change_says_so() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return refused("thinking: not supported")

    provider = make(AnthropicProvider, handler, thinking="off")
    with pytest.raises(ProviderError, match="not supported"):
        collect(provider)


# Gemini ------------------------------------------------------------------------


def gemini_answer(*parts, usage=None) -> dict:
    return {
        "candidates": [{"content": {"role": "model", "parts": list(parts)}}],
        "usageMetadata": usage
        or {"promptTokenCount": 6, "candidatesTokenCount": 3, "thoughtsTokenCount": 2},
    }


def test_gemini_chat_skips_thoughts_and_counts_them() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == (
            "https://generativelanguage.googleapis.com/v1beta/models/m-1:generateContent"
        )
        assert request.headers["x-goog-api-key"] == "k-1"
        body = json.loads(request.content)
        assert body["systemInstruction"] == {"parts": [{"text": "sys"}]}
        assert body["contents"] == [{"role": "user", "parts": [{"text": "user"}]}]
        assert "generationConfig" not in body  # nothing asked for: the model's own
        return httpx.Response(
            200, json=gemini_answer({"text": "pondering", "thought": True}, {"text": "Hi"})
        )

    reply = run(make(GeminiProvider, handler).chat("sys", "user"))
    assert reply.text == "Hi" and reply.usage == Usage(6, 5)


def test_gemini_stream_and_blocked_answer() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith(":streamGenerateContent")
        assert request.url.params["alt"] == "sse"
        u = {"promptTokenCount": 4, "candidatesTokenCount": 1}
        return sse(
            gemini_answer({"text": "Hel"}, usage=u),
            gemini_answer({"text": "lo"}, usage={**u, "candidatesTokenCount": 2}),
        )

    assert collect(make(GeminiProvider, handler)) == [
        Chunk("Hel"),
        Chunk("lo"),
        Chunk("", Usage(4, 2)),
    ]
    blocked = httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})
    with pytest.raises(BadAnswer, match="SAFETY"):
        run(make(GeminiProvider, lambda r: blocked).chat("s", "u"))


def test_gemini_structured_and_models() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {
                            "name": "models/gemini-a",
                            "supportedGenerationMethods": ["generateContent"],
                        },
                        {"name": "models/embed-b", "supportedGenerationMethods": ["embedContent"]},
                    ]
                },
            )
        config = json.loads(request.content)["generationConfig"]
        assert config["responseMimeType"] == "application/json"
        assert config["responseJsonSchema"] == SCHEMA
        return httpx.Response(200, json=gemini_answer({"text": '{"n": 1}'}))

    provider = make(GeminiProvider, handler)
    assert run(provider.structured("s", "u", SCHEMA)).data == {"n": 1}
    assert run(provider.list_models()) == ["gemini-a"]


@pytest.mark.parametrize(
    ("model", "sends"),
    [("gemini-2.5-flash", True), ("gemini-3.5-flash", False), ("gemini-flash-latest", False)],
)
def test_gemini_temperature_only_for_gemini_1_and_2(model, sends) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        config = json.loads(request.content).get("generationConfig", {})
        assert ("temperature" in config) is sends
        return httpx.Response(200, json=gemini_answer({"text": "ok"}))

    provider = make(GeminiProvider, handler)
    provider.model = model
    assert run(provider.chat("s", "u")).text == "ok"


@pytest.mark.parametrize(
    ("model", "sent"),
    [
        ("gemini-2.5-flash", {"thinkingBudget": 0}),
        ("gemini-2.5-pro", {"thinkingBudget": 128}),
        ("gemini-3.5-flash", {"thinkingLevel": "minimal"}),
        ("gemini-pro-latest", {"thinkingLevel": "minimal"}),
    ],
)
def test_gemini_thinking_off_is_the_least_each_model_allows(model, sent) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        config = json.loads(request.content)["generationConfig"]
        assert config["thinkingConfig"] == sent
        return httpx.Response(200, json=gemini_answer({"text": "ok"}))

    provider = make(GeminiProvider, handler, thinking="off")
    provider.model = model
    assert run(provider.chat("s", "u")).text == "ok"


def test_gemini_a_refused_off_form_moves_to_the_next_and_is_remembered() -> None:
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        config = json.loads(request.content)["generationConfig"]["thinkingConfig"]
        sent.append(config.get("thinkingLevel", config.get("thinkingBudget")))
        if config.get("thinkingLevel") == "minimal":
            return httpx.Response(
                400, json={"error": {"message": "Thinking level MINIMAL is not supported."}}
            )
        return httpx.Response(200, json=gemini_answer({"text": "ok"}))

    provider = make(GeminiProvider, handler, thinking="off")
    provider.model = "gemini-3.1-pro-preview"
    run(provider.chat("s", "u"))
    run(provider.chat("s", "u"))
    assert sent == ["minimal", "low", "low"]


def test_gemini_stream_asks_for_thoughts_and_says_when_the_model_thinks() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        config = json.loads(request.content)["generationConfig"]["thinkingConfig"]
        assert config == {"includeThoughts": True}
        u = {"promptTokenCount": 4, "candidatesTokenCount": 1, "thoughtsTokenCount": 30}
        return sse(
            gemini_answer({"text": "Weighing it…", "thought": True}, usage=u),
            gemini_answer({"text": "Yes"}, usage=u),
        )

    assert collect(make(GeminiProvider, handler)) == [
        Chunk("", thinking=True),
        Chunk("Yes"),
        Chunk("", Usage(4, 31)),  # the summary not shown, the thinking counted
    ]


def test_gemini_a_model_that_does_not_think_is_not_asked_for_thoughts_again() -> None:
    sent = []

    def handler(request: httpx.Request) -> httpx.Response:
        config = json.loads(request.content).get("generationConfig", {})
        sent.append("thinkingConfig" in config)
        if "thinkingConfig" in config:
            return httpx.Response(
                400, json={"error": {"message": "Thinking is not supported by this model."}}
            )
        return sse(gemini_answer({"text": "ok"}))

    provider = make(GeminiProvider, handler)
    collect(provider)
    collect(provider)
    assert sent == [True, False, False]


# Errors, the same for every cloud provider --------------------------------------


@pytest.mark.parametrize(
    "cls", [OpenAIProvider, AnthropicProvider, GeminiProvider, MistralProvider, XAIProvider]
)
def test_errors_are_worded_for_the_user(cls) -> None:
    def status(code: int, message: str):
        return lambda r: httpx.Response(code, json={"error": {"message": message}})

    with pytest.raises(KeyRefused, match="refused the API key .*Invalid key.*Settings"):
        run(make(cls, status(401, "Invalid key")).chat("s", "u"))
    with pytest.raises(KeyRefused):
        run(
            make(cls, status(400, "API key not valid. Please pass a valid API key.")).chat("s", "u")
        )
    with pytest.raises(ModelMissing, match="does not offer the model m-1"):
        run(make(cls, status(404, "no such model")).chat("s", "u"))
    with pytest.raises(ProviderError, match="credit is used up: quota"):
        run(make(cls, status(429, "quota")).chat("s", "u"))
    with pytest.raises(ProviderUnavailable, match="not answering"):
        run(make(cls, status(503, "down")).chat("s", "u"))

    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no network", request=request)

    with pytest.raises(ProviderUnavailable, match="internet"):
        run(make(cls, refused).list_models())
    with pytest.raises(KeyMissing, match="no API key"):
        run(cls(model="m").chat("s", "u"))
    with pytest.raises(KeyRefused):
        collect(make(cls, status(401, "bad")))
    assert cls.name and not cls.local and cls().model == cls.suggested_model
