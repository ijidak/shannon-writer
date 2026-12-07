"""The Writer interface helpers, FakeWriter, build_writer and the OpenRouter model list."""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from models_helpers import FAKE_KEY, Recorder, json_response
from shannon_writer.models import (
    PROVIDERS,
    AnthropicWriter,
    AuthenticationError,
    CerebrasWriter,
    FakeReply,
    FakeWriter,
    FakeWriterExhausted,
    GeminiWriter,
    InvalidJSONError,
    Message,
    NetworkError,
    OpenRouterWriter,
    RateLimitError,
    RetryPolicy,
    build_writer,
    canonical_provider,
    list_openrouter_models,
    parse_json_reply,
)

SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}


# ----- JSON parsing -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ('{"n": 1}', {"n": 1}),
        ('  \n{"n": 1}\n ', {"n": 1}),
        ('```json\n{"n": 2}\n```', {"n": 2}),
        ('```\n[1, 2]\n```', [1, 2]),
        ("3", 3),
    ],
)
def test_parse_json_reply_accepts(text, value):
    assert parse_json_reply(text) == value


@pytest.mark.parametrize("text", ["", "   ", "Here you go: {", "{'n': 1}", "```json\nnope\n```"])
def test_parse_json_reply_rejects(text):
    with pytest.raises(InvalidJSONError) as info:
        parse_json_reply(text, provider="x")
    assert info.value.raw_text == text


def test_message_role_is_checked():
    with pytest.raises(ValueError):
        Message("system", "no")  # the system prompt is a separate argument


# ----- FakeWriter ---------------------------------------------------------------------------------


def test_fake_writer_replays_script_and_records_calls():
    writer = FakeWriter(["First.", {"n": 5}, FakeReply("Third.", 100, 200, "length")])
    first = writer.write("sys", "hello", temperature=0.2, max_tokens=9)
    assert first.text == "First."
    assert first.input_tokens == 2 and first.output_tokens == 1  # word counts
    assert writer.write_json("sys", "rate", SCHEMA) == {"n": 5}
    third = writer.write("sys", [Message("user", "a"), Message("assistant", "b")])
    assert (third.text, third.input_tokens, third.output_tokens) == ("Third.", 100, 200)
    assert third.finish_reason == "length"
    assert len(writer.calls) == 3
    call = writer.calls[0]
    assert call.system == "sys" and call.last_user_message == "hello"
    assert call.temperature == 0.2 and call.max_tokens == 9 and call.stream is False
    assert writer.calls[1].json_schema == SCHEMA
    assert writer.remaining == 0


def test_fake_writer_raises_scripted_errors_and_when_exhausted():
    writer = FakeWriter([RateLimitError("slow down")])
    with pytest.raises(RateLimitError):
        writer.write("s", "m")
    with pytest.raises(FakeWriterExhausted):
        writer.write("s", "m")


def test_fake_writer_default_and_responder():
    writer = FakeWriter(default=lambda call: f"echo: {call.last_user_message}")
    assert writer.write("s", "one").text == "echo: one"
    assert writer.write("s", "two").text == "echo: two"


def test_fake_writer_json_reply_that_is_not_json():
    writer = FakeWriter(["not json"])
    with pytest.raises(InvalidJSONError):
        writer.write("s", "m", json_schema=SCHEMA)


def test_fake_writer_streams_word_by_word():
    writer = FakeWriter(["The quick  brown fox."])
    stream = writer.stream("s", "m")
    pieces = list(stream)
    assert len(pieces) == 4
    assert "".join(pieces) == "The quick  brown fox."
    assert stream.reply.text == "The quick  brown fox."
    assert writer.calls[0].stream is True
    with pytest.raises(RuntimeError):
        list(stream)  # a stream is read once


def test_fake_writer_streamed_json():
    writer = FakeWriter([{"n": 7}])
    assert writer.stream("s", "m", json_schema=SCHEMA).read().value == {"n": 7}


def test_fake_writer_is_thread_safe():
    writer = FakeWriter(default="ok")
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda i: writer.write("s", str(i)).text, range(200)))
    assert results == ["ok"] * 200
    assert sorted(int(c.last_user_message) for c in writer.calls) == list(range(200))


def test_fake_writer_add():
    writer = FakeWriter()
    writer.add("a", "b")
    assert [writer.write("s", "m").text for _ in range(2)] == ["a", "b"]


# ----- build_writer -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("provider", "cls"),
    [
        ("openrouter", OpenRouterWriter),
        ("anthropic", AnthropicWriter),
        ("google", GeminiWriter),
        ("gemini", GeminiWriter),
        ("cerebras", CerebrasWriter),
        (" OpenRouter ", OpenRouterWriter),
    ],
)
def test_build_writer_picks_the_adapter(provider, cls):
    writer = build_writer(provider, "some-model", FAKE_KEY)
    try:
        assert isinstance(writer, cls)
        assert writer.model == "some-model"
        assert writer.provider == canonical_provider(provider)
        assert FAKE_KEY not in repr(writer)
    finally:
        writer.close()


def test_providers_list_matches_the_settings():
    assert PROVIDERS == ("openrouter", "anthropic", "google", "cerebras")


def test_build_writer_rejects_bad_arguments():
    with pytest.raises(ValueError):
        build_writer("openai", "m", FAKE_KEY)
    with pytest.raises(ValueError):
        build_writer("anthropic", "", FAKE_KEY)
    with pytest.raises(AuthenticationError):
        build_writer("anthropic", "m", "")
    with pytest.raises(ValueError):
        build_writer("anthropic", "m", FAKE_KEY, providers=["cerebras"])
    with pytest.raises(ValueError):
        build_writer("openrouter", "m", FAKE_KEY, max_attempts=0)
    with pytest.raises(ValueError):
        build_writer("openrouter", "m", FAKE_KEY, json_mode="loose")
    with pytest.raises(TypeError):
        OpenRouterWriter("m", FAKE_KEY, providers="cerebras")


def test_build_writer_base_url_override():
    recorder = Recorder(
        [json_response(200, {"choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}]})]
    )
    client = httpx.Client(transport=httpx.MockTransport(recorder))
    writer = build_writer(
        "cerebras", "m", FAKE_KEY, base_url="https://proxy.example/v1/", http_client=client
    )
    reply = writer.write("s", "m")
    assert reply.text == "hi" and reply.input_tokens is None
    assert str(recorder.requests[0].url) == "https://proxy.example/v1/chat/completions"


def test_retry_policy_delays_grow_and_cap():
    policy = RetryPolicy(base_delay=1, max_delay=5, jitter=0)
    assert [policy.delay(n, None) for n in range(1, 6)] == [1, 2, 4, 5, 5]
    assert policy.delay(1, 60) == 5  # Retry-After is capped too
    assert policy.delay(3, 0.5) == 0.5


def test_writer_closes_its_own_client_only():
    shared = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    with build_writer("openrouter", "m", FAKE_KEY, http_client=shared):
        pass
    assert not shared.is_closed
    own = build_writer("openrouter", "m", FAKE_KEY)
    own.close()
    own.close()  # twice is fine


# ----- OpenRouter model list ----------------------------------------------------------------------


def _model(model_id, prompt="0.000001", params=("response_format",)):
    return {
        "id": model_id,
        "name": model_id.title(),
        "context_length": 1000,
        "pricing": {"prompt": prompt, "completion": "0.000002"},
        "supported_parameters": list(params),
    }


def test_list_openrouter_models_follows_pages_and_sorts():
    recorder = Recorder(
        [
            json_response(
                200,
                {
                    "data": [_model("z/zeta"), _model("a/alpha", params=())],
                    "links": {"next": "/api/v1/models?offset=2"},
                },
            ),
            json_response(200, {"data": [_model("m/mu", prompt="n/a")], "links": {"next": None}}),
        ]
    )
    client = httpx.Client(transport=httpx.MockTransport(recorder))
    models = list_openrouter_models(FAKE_KEY, http_client=client)
    assert [m.id for m in models] == ["a/alpha", "m/mu", "z/zeta"]
    assert models[2].prompt_price == 0.000001 and models[2].context_length == 1000
    assert models[1].prompt_price is None
    assert models[2].supports_structured_output and not models[0].supports_structured_output
    assert str(recorder.requests[0].url) == "https://openrouter.ai/api/v1/models"
    assert str(recorder.requests[1].url) == "https://openrouter.ai/api/v1/models?offset=2"
    assert recorder.requests[0].headers["authorization"] == f"Bearer {FAKE_KEY}"


def test_list_openrouter_models_without_key_and_with_retry():
    sleeps: list[float] = []
    recorder = Recorder(
        [httpx.ConnectError("down"), json_response(200, {"data": [_model("a/b")]})]
    )
    client = httpx.Client(transport=httpx.MockTransport(recorder))
    models = list_openrouter_models(
        http_client=client, retry=RetryPolicy(sleep=sleeps.append, jitter=0)
    )
    assert [m.id for m in models] == ["a/b"]
    assert "authorization" not in recorder.requests[-1].headers
    assert sleeps == [1.0]


def test_list_openrouter_models_errors_are_typed():
    recorder = Recorder([httpx.ConnectError("down")])
    client = httpx.Client(transport=httpx.MockTransport(recorder))
    with pytest.raises(NetworkError):
        list_openrouter_models(http_client=client, retry=RetryPolicy(max_attempts=1))


def test_lock_free_reads_of_calls_list():
    # FakeWriter.calls is a plain list that tests read after the threads finish.
    writer = FakeWriter(default="x")
    threads = [threading.Thread(target=writer.write, args=("s", "m")) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(writer.calls) == 10
