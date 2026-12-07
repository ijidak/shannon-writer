"""The four Writer adapters, driven against canned HTTP replies (httpx.MockTransport).

The first half runs the same checks on every adapter: a whole reply, a stream, a JSON reply, each
typed error, and the retry. The second half checks what is particular to each provider.
"""

from __future__ import annotations

import json
import logging
import threading
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest

from models_helpers import (
    FAKE_KEY,
    SPECS,
    anthropic_error,
    anthropic_ok,
    anthropic_stream,
    gemini_error,
    gemini_ok,
    json_response,
    make_writer,
    openai_error,
    openai_ok,
    openai_stream,
    sse,
    stream_response,
)
from shannon_writer.models import (
    AuthenticationError,
    InsufficientCreditError,
    InvalidJSONError,
    NetworkError,
    RateLimitError,
    RequestError,
    UnavailableError,
    UnknownModelError,
)

PROVIDERS = ["openrouter", "anthropic", "google", "cerebras"]
SCHEMA = {
    "type": "object",
    "properties": {"score": {"type": "integer"}, "reason": {"type": "string"}},
    "required": ["score", "reason"],
    "additionalProperties": False,
}
SECRET_PROMPT = "The confidential brief about Project Bluebird"


# ----- the same checks on every adapter -----------------------------------------------------------


@pytest.mark.parametrize("provider", PROVIDERS)
def test_write_returns_text_and_token_counts(provider):
    spec = SPECS[provider]
    writer, rec, _ = make_writer(provider, [json_response(200, spec.ok("Hello there."))])
    reply = writer.write("Be brief.", "Say hello.", temperature=0.2, max_tokens=50)
    assert reply.text == "Hello there."
    assert (reply.input_tokens, reply.output_tokens) == (11, 7)
    assert reply.provider == provider and reply.model == "test-model"
    assert reply.value is None
    assert len(rec.requests) == 1


@pytest.mark.parametrize("provider", PROVIDERS)
def test_stream_yields_pieces_then_the_whole_reply(provider):
    spec = SPECS[provider]
    pieces = ["Once ", "upon ", "a time."]
    writer, rec, _ = make_writer(provider, [stream_response(spec.stream(pieces, 5, 3))])
    stream = writer.stream("Tell a story.", [{"role": "user", "content": "Go."}])
    assert stream.reply is None
    assert list(stream) == pieces
    reply = stream.reply
    assert reply.text == "Once upon a time."
    assert (reply.input_tokens, reply.output_tokens) == (5, 3)
    assert reply.finish_reason is not None


@pytest.mark.parametrize("provider", PROVIDERS)
def test_json_reply_is_parsed(provider):
    spec = SPECS[provider]
    body = spec.ok(json.dumps({"score": 3, "reason": "new point"}))
    writer, _, _ = make_writer(provider, [json_response(200, body)])
    reply = writer.write("Rate it.", "A sentence.", json_schema=SCHEMA)
    assert reply.value == {"score": 3, "reason": "new point"}


@pytest.mark.parametrize("provider", PROVIDERS)
def test_write_json_returns_the_value(provider):
    spec = SPECS[provider]
    writer, _, _ = make_writer(
        provider, [json_response(200, spec.ok('{"score": 1, "reason": "x"}'))]
    )
    assert writer.write_json("Rate it.", "A sentence.", SCHEMA) == {"score": 1, "reason": "x"}


@pytest.mark.parametrize("provider", PROVIDERS)
def test_streamed_json_reply_is_parsed_at_the_end(provider):
    spec = SPECS[provider]
    pieces = ['{"score": ', '2, "reason": ', '"ok"}']
    writer, _, _ = make_writer(provider, [stream_response(spec.stream(pieces))])
    stream = writer.stream("Rate it.", "A sentence.", json_schema=SCHEMA)
    assert stream.read().value == {"score": 2, "reason": "ok"}


@pytest.mark.parametrize("provider", PROVIDERS)
def test_reply_that_is_not_json_raises_invalid_json(provider):
    spec = SPECS[provider]
    writer, _, _ = make_writer(provider, [json_response(200, spec.ok("Sure! The score is 3."))])
    with pytest.raises(InvalidJSONError) as info:
        writer.write("Rate it.", "A sentence.", json_schema=SCHEMA)
    assert info.value.raw_text == "Sure! The score is 3."
    assert "Sure!" not in str(info.value)


ERROR_CASES = [
    (401, "invalid key", AuthenticationError),
    (402, "add credits", InsufficientCreditError),
    (404, "no such model", UnknownModelError),
    (400, "messages: field required", RequestError),
]


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize(("status", "message", "expected"), ERROR_CASES)
def test_http_errors_become_typed_errors_without_retry(provider, status, message, expected):
    spec = SPECS[provider]
    writer, rec, sleeps = make_writer(
        provider, [json_response(status, spec.error(status, message))]
    )
    with pytest.raises(expected) as info:
        writer.write("s", "m")
    assert info.value.provider == provider
    assert info.value.status == status
    assert message in str(info.value)
    assert len(rec.requests) == 1 and sleeps == []


@pytest.mark.parametrize("provider", PROVIDERS)
def test_rate_limit_is_retried_until_the_tries_run_out(provider):
    spec = SPECS[provider]
    responses = [json_response(429, spec.error(429, "slow down")) for _ in range(3)]
    writer, rec, sleeps = make_writer(provider, responses, max_attempts=3, retry_delay=1.0)
    with pytest.raises(RateLimitError):
        writer.write("s", "m")
    assert len(rec.requests) == 3
    assert len(sleeps) == 2
    assert 1.0 <= sleeps[0] <= 1.25 and 2.0 <= sleeps[1] <= 2.5  # a growing delay, with jitter


@pytest.mark.parametrize("provider", PROVIDERS)
def test_rate_limit_then_success(provider):
    spec = SPECS[provider]
    responses = [
        json_response(429, spec.error(429, "slow down"), headers={"retry-after": "7"}),
        json_response(200, spec.ok("Done.")),
    ]
    writer, rec, sleeps = make_writer(provider, responses)
    assert writer.write("s", "m").text == "Done."
    assert sleeps == [7.0]  # the provider's Retry-After wins
    assert len(rec.requests) == 2


@pytest.mark.parametrize("provider", PROVIDERS)
@pytest.mark.parametrize("status", [500, 503])
def test_server_errors_are_network_failures_and_retried(provider, status):
    spec = SPECS[provider]
    responses = [
        json_response(status, spec.error(status, "down")),
        json_response(200, spec.ok("Up.")),
    ]
    writer, rec, sleeps = make_writer(provider, responses)
    assert writer.write("s", "m").text == "Up."
    assert len(sleeps) == 1


@pytest.mark.parametrize("provider", PROVIDERS)
def test_connection_failure_is_retried_then_raised(provider):
    failures = [httpx.ConnectError("refused") for _ in range(2)]
    writer, rec, sleeps = make_writer(provider, failures, max_attempts=2)
    with pytest.raises(NetworkError) as info:
        writer.write("s", "m")
    assert not isinstance(info.value, UnavailableError)
    assert len(rec.requests) == 2 and len(sleeps) == 1


@pytest.mark.parametrize("provider", PROVIDERS)
def test_timeout_is_a_network_failure(provider):
    spec = SPECS[provider]
    responses = [httpx.ReadTimeout("slow"), json_response(200, spec.ok("Late but here."))]
    writer, _, sleeps = make_writer(provider, responses)
    assert writer.write("s", "m").text == "Late but here."
    assert len(sleeps) == 1


@pytest.mark.parametrize("provider", PROVIDERS)
def test_one_try_means_no_retry(provider):
    spec = SPECS[provider]
    writer, rec, sleeps = make_writer(
        provider, [json_response(429, spec.error(429, "slow"))], max_attempts=1
    )
    with pytest.raises(RateLimitError):
        writer.write("s", "m")
    assert len(rec.requests) == 1 and sleeps == []


@pytest.mark.parametrize("provider", PROVIDERS)
def test_stream_is_retried_when_it_fails_before_any_text(provider):
    spec = SPECS[provider]
    responses = [
        json_response(429, spec.error(429, "slow down")),
        httpx.ConnectError("refused"),
        stream_response(spec.stream(["Fine."])),
    ]
    writer, rec, sleeps = make_writer(provider, responses)
    assert writer.stream("s", "m").read().text == "Fine."
    assert len(rec.requests) == 3 and len(sleeps) == 2


@pytest.mark.parametrize("provider", PROVIDERS)
def test_stream_error_status_raises_typed_error(provider):
    spec = SPECS[provider]
    writer, _, _ = make_writer(provider, [json_response(401, spec.error(401, "bad key"))])
    with pytest.raises(AuthenticationError):
        list(writer.stream("s", "m"))


@pytest.mark.parametrize("provider", PROVIDERS)
def test_writer_is_safe_to_share_between_threads(provider):
    spec = SPECS[provider]
    lock = threading.Lock()
    seen = []

    def echo(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        text = json.dumps(body)  # each reply depends only on its own request
        with lock:
            seen.append(text)
        marker = text.split("item-")[1].split('"')[0].split("\\")[0]
        return json_response(200, spec.ok(f"reply-{marker}"))

    writer, _, _ = make_writer(provider, [echo] * 40)
    with ThreadPoolExecutor(max_workers=8) as pool:
        replies = list(pool.map(lambda i: writer.write("s", f"item-{i}").text, range(40)))
    assert replies == [f"reply-{i}" for i in range(40)]
    assert len(seen) == 40


@pytest.mark.parametrize("provider", PROVIDERS)
def test_logs_never_contain_the_key_or_the_text(provider, caplog):
    spec = SPECS[provider]
    responses = [
        json_response(429, spec.error(429, "slow down")),
        json_response(200, spec.ok("A reply about Project Bluebird.")),
        stream_response(spec.stream(["Project ", "Bluebird."])),
        json_response(401, spec.error(401, f"Incorrect API key provided: {FAKE_KEY}")),
    ]
    writer, _, _ = make_writer(provider, responses)
    with caplog.at_level(logging.DEBUG):
        writer.write(SECRET_PROMPT, SECRET_PROMPT, temperature=0.5)
        writer.stream(SECRET_PROMPT, SECRET_PROMPT).read()
        with pytest.raises(AuthenticationError) as info:
            writer.write(SECRET_PROMPT, SECRET_PROMPT)
        logging.getLogger("test").error("failed: %s", info.value)
    assert caplog.records, "expected some log lines"
    text = "\n".join(r.getMessage() for r in caplog.records)
    assert FAKE_KEY not in text and "sk-test" not in text
    assert "Bluebird" not in text
    assert FAKE_KEY not in str(info.value)
    assert FAKE_KEY not in repr(writer)


# ----- OpenRouter ---------------------------------------------------------------------------------


def test_openrouter_request_shape():
    writer, rec, _ = make_writer(
        "openrouter", [json_response(200, openai_ok("ok"))], model="anthropic/claude-haiku-5.5"
    )
    writer.write(
        "System text.",
        [
            {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "Hello"},
            {"role": "user", "content": "More"},
        ],
        temperature=0.3,
        max_tokens=64,
    )
    request = rec.requests[0]
    assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {FAKE_KEY}"
    body = rec.body()
    assert body["model"] == "anthropic/claude-haiku-5.5"
    assert body["messages"] == [
        {"role": "system", "content": "System text."},
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello"},
        {"role": "user", "content": "More"},
    ]
    assert body["temperature"] == 0.3 and body["max_tokens"] == 64
    assert "provider" not in body and "stream" not in body


def test_openrouter_routes_to_chosen_hosting_providers():
    writer, rec, _ = make_writer(
        "openrouter",
        [json_response(200, openai_ok("ok"))],
        model="openai/gpt-oss-120b",
        providers=["cerebras"],
    )
    writer.write("s", "m")
    assert rec.body()["provider"] == {"order": ["cerebras"], "allow_fallbacks": False}


def test_openrouter_asks_for_json_natively_and_in_the_prompt():
    writer, rec, _ = make_writer(
        "openrouter", [json_response(200, openai_ok('{"score": 1, "reason": "r"}'))]
    )
    writer.write("Rate it.", "x", json_schema=SCHEMA)
    body = rec.body()
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "reply", "strict": True, "schema": SCHEMA},
    }
    system = body["messages"][0]["content"]
    assert system.startswith("Rate it.") and '"additionalProperties": false' in system


def test_prompt_only_json_mode_strips_code_fences():
    fenced = '```json\n{"score": 4, "reason": "r"}\n```'
    writer, rec, _ = make_writer(
        "openrouter", [json_response(200, openai_ok(fenced))], json_mode="prompt"
    )
    assert writer.write("", "x", json_schema=SCHEMA).value == {"score": 4, "reason": "r"}
    body = rec.body()
    assert "response_format" not in body
    assert "JSON schema" in body["messages"][0]["content"]


def test_openrouter_error_inside_a_200_reply():
    body = {"error": {"code": 402, "message": "Insufficient credits"}}
    writer, _, _ = make_writer("openrouter", [json_response(200, body)])
    with pytest.raises(InsufficientCreditError):
        writer.write("s", "m")


def test_openrouter_unknown_model_is_a_400():
    body = openai_error(400, "nonsense/model is not a valid model ID")
    writer, _, _ = make_writer("openrouter", [json_response(400, body)])
    with pytest.raises(UnknownModelError):
        writer.write("s", "m")


def test_openrouter_mid_stream_error_is_raised_and_not_retried():
    payload = sse(
        [
            {"choices": [{"index": 0, "delta": {"content": "Half a "}}]},
            {
                "error": {"code": 502, "message": "Provider disconnected"},
                "choices": [{"index": 0, "delta": {}, "finish_reason": "error"}],
            },
        ]
    )
    writer, rec, sleeps = make_writer("openrouter", [stream_response(payload)])
    stream = writer.stream("s", "m")
    pieces = []
    with pytest.raises(UnavailableError):
        for piece in stream:
            pieces.append(piece)
    assert pieces == ["Half a "]
    assert len(rec.requests) == 1 and sleeps == []


def test_openrouter_stream_request_sets_stream_true():
    writer, rec, _ = make_writer("openrouter", [stream_response(openai_stream(["a"]))])
    writer.stream("s", "m").read()
    assert rec.body()["stream"] is True


# ----- Cerebras -----------------------------------------------------------------------------------


def test_cerebras_request_shape():
    writer, rec, _ = make_writer(
        "cerebras",
        [json_response(200, openai_ok('{"score": 1, "reason": "r"}'))],
        model="qwen-3.8-27b",
    )
    writer.write("Sys.", "Hi", max_tokens=99, temperature=0, json_schema=SCHEMA)
    request = rec.requests[0]
    assert str(request.url) == "https://api.cerebras.ai/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {FAKE_KEY}"
    body = rec.body()
    assert body["max_completion_tokens"] == 99 and "max_tokens" not in body
    assert body["temperature"] == 0
    assert body["response_format"]["json_schema"]["schema"] == SCHEMA
    assert body["messages"][0] == {
        "role": "system",
        "content": "Sys.",
    }  # native only: no schema text
    assert "provider" not in body


def test_cerebras_openai_style_error_codes():
    body = {
        "message": "x",
        "error": {
            "message": "Wrong API Key",
            "type": "invalid_request_error",
            "code": "wrong_api_key",
        },
    }
    writer, _, _ = make_writer("cerebras", [json_response(401, body)])
    with pytest.raises(AuthenticationError):
        writer.write("s", "m")


# ----- Anthropic ----------------------------------------------------------------------------------


def test_anthropic_request_shape():
    writer, rec, _ = make_writer(
        "anthropic",
        [json_response(200, anthropic_ok('{"score": 2, "reason": "r"}'))],
        model="claude-haiku-5-5",
    )
    reply = writer.write(
        "Sys.",
        [
            {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "Yo"},
            {"role": "user", "content": "Rate"},
        ],
        temperature=0.0,
        json_schema=SCHEMA,
    )
    assert reply.value == {"score": 2, "reason": "r"}
    request = rec.requests[0]
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == FAKE_KEY
    assert request.headers["anthropic-version"] == "2026-10-21"
    body = rec.body()
    assert body["model"] == "claude-haiku-5-5"
    assert body["system"] == "Sys."
    assert body["max_tokens"] == 8192  # the API requires one; the default is sent
    assert "temperature" not in body  # removed in API version 2026-10-21
    assert body["output_config"] == {"format": {"type": "json_schema", "schema": SCHEMA}}
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]


def test_anthropic_skips_thinking_blocks():
    writer, _, _ = make_writer("anthropic", [json_response(200, anthropic_ok("Only this."))])
    assert writer.write("s", "m").text == "Only this."


def test_anthropic_overloaded_529_is_retried():
    responses = [
        json_response(529, anthropic_error(529, "Overloaded")),
        json_response(200, anthropic_ok("ok")),
    ]
    writer, _, sleeps = make_writer("anthropic", responses)
    assert writer.write("s", "m").text == "ok"
    assert len(sleeps) == 1


def test_anthropic_low_credit_400_is_a_credit_error():
    body = anthropic_error(400, "Your credit balance is too low to access the Anthropic API.")
    writer, _, _ = make_writer("anthropic", [json_response(400, body)])
    with pytest.raises(InsufficientCreditError):
        writer.write("s", "m")


def test_anthropic_spend_cap_429_is_a_credit_error_not_retried():
    body = anthropic_error(429, "You have reached your API usage limits")
    body["error"]["details"] = {"error_code": "enforced_spend_limit_reached"}
    writer, rec, _ = make_writer("anthropic", [json_response(429, body)])
    with pytest.raises(InsufficientCreditError):
        writer.write("s", "m")
    assert len(rec.requests) == 1


def test_anthropic_stream_error_event_after_text_is_not_retried():
    payload = sse(
        [
            {"type": "message_start", "message": {"usage": {"input_tokens": 3}}},
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "Hi"},
            },
            {"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}},
        ],
        with_names=True,
    )
    writer, rec, sleeps = make_writer("anthropic", [stream_response(payload)])
    stream = writer.stream("s", "m")
    with pytest.raises(UnavailableError):
        list(stream)
    assert len(rec.requests) == 1 and sleeps == []


def test_anthropic_stream_ignores_thinking_deltas():
    payload = sse(
        [
            {
                "type": "message_start",
                "message": {"usage": {"input_tokens": 3, "output_tokens": 1}},
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "thinking_delta", "thinking": "hmm"},
            },
            {
                "type": "content_block_delta",
                "index": 1,
                "delta": {"type": "text_delta", "text": "Yes."},
            },
            {
                "type": "message_delta",
                "delta": {"stop_reason": "end_turn"},
                "usage": {"output_tokens": 9},
            },
            {"type": "message_stop"},
        ],
        with_names=True,
    )
    writer, _, _ = make_writer("anthropic", [stream_response(payload)])
    reply = writer.stream("s", "m").read()
    assert reply.text == "Yes." and reply.output_tokens == 9 and reply.finish_reason == "end_turn"


def test_anthropic_stream_shape():
    writer, rec, _ = make_writer("anthropic", [stream_response(anthropic_stream(["a"]))])
    writer.stream("s", "m", max_tokens=10).read()
    body = rec.body()
    assert body["stream"] is True and body["max_tokens"] == 10


# ----- Google Gemini ------------------------------------------------------------------------------


def test_gemini_request_shape():
    writer, rec, _ = make_writer(
        "google",
        [json_response(200, gemini_ok('{"score": 0, "reason": "r"}'))],
        model="models/gemini-3.5-flash-lite",
    )
    reply = writer.write(
        "Sys.",
        [
            {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "Yo"},
            {"role": "user", "content": "Rate"},
        ],
        temperature=0.1,
        max_tokens=32,
        json_schema=SCHEMA,
    )
    assert reply.value == {"score": 0, "reason": "r"}
    assert reply.output_tokens == 7  # candidates plus thoughts
    request = rec.requests[0]
    assert str(request.url) == (
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
    )
    assert request.headers["x-goog-api-key"] == FAKE_KEY
    assert FAKE_KEY not in str(request.url)
    body = rec.body()
    assert body["systemInstruction"] == {"parts": [{"text": "Sys."}]}
    assert [c["role"] for c in body["contents"]] == ["user", "model", "user"]
    assert body["contents"][0]["parts"] == [{"text": "Hi"}]
    assert body["generationConfig"] == {
        "temperature": 0.1,
        "maxOutputTokens": 32,
        "responseMimeType": "application/json",
        "responseJsonSchema": SCHEMA,
    }


def test_gemini_skips_thought_parts():
    writer, _, _ = make_writer("google", [json_response(200, gemini_ok("Visible."))])
    assert writer.write("s", "m").text == "Visible."


def test_gemini_stream_url_uses_sse():
    from models_helpers import gemini_stream

    writer, rec, _ = make_writer("google", [stream_response(gemini_stream(["a", "b"]))], model="gm")
    assert writer.stream("", "m").read().text == "ab"
    assert str(rec.requests[0].url).endswith("/models/gm:streamGenerateContent?alt=sse")
    assert "systemInstruction" not in rec.body()


def test_gemini_invalid_key_400_is_an_authentication_error():
    body = gemini_error(400, "API key not valid. Please pass a valid API key.")
    body["error"]["details"] = [
        {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID"}
    ]
    writer, _, _ = make_writer("google", [json_response(400, body)])
    with pytest.raises(AuthenticationError):
        writer.write("s", "m")


def test_gemini_blocked_prompt_is_a_request_error():
    body = {"promptFeedback": {"blockReason": "SAFETY"}, "usageMetadata": {"promptTokenCount": 4}}
    writer, _, _ = make_writer("google", [json_response(200, body)])
    with pytest.raises(RequestError):
        writer.write("s", "m")


def test_gemini_rate_limit_status_without_429():
    # RESOURCE_EXHAUSTED is a rate limit, whatever the HTTP status says.
    body = gemini_error(429, "Quota exceeded", "RESOURCE_EXHAUSTED")
    writer, _, sleeps = make_writer(
        "google", [json_response(429, body), json_response(200, gemini_ok("ok"))]
    )
    assert writer.write("s", "m").text == "ok"
    assert len(sleeps) == 1


# ----- shapes that do not parse -------------------------------------------------------------------


def test_reply_that_is_not_json_at_all_is_a_network_failure():
    writer, _, sleeps = make_writer(
        "openrouter",
        [httpx.Response(200, content=b"<html>gateway</html>"), json_response(200, openai_ok("ok"))],
    )
    assert writer.write("s", "m").text == "ok"
    assert len(sleeps) == 1


def test_error_body_that_is_not_json_still_maps_by_status():
    writer, _, _ = make_writer("anthropic", [httpx.Response(401, content=b"Unauthorized")])
    with pytest.raises(AuthenticationError):
        writer.write("s", "m")


def test_bad_max_tokens_is_rejected_before_sending():
    writer, rec, _ = make_writer("openrouter", [])
    with pytest.raises(ValueError):
        writer.write("s", "m", max_tokens=0)
    assert rec.requests == []


def test_anthropic_helpers_shapes_are_consistent():
    # Guard the canned replies themselves, so the shared tests mean what they say.
    assert anthropic_ok("x")["content"][-1] == {"type": "text", "text": "x"}
    assert b"message_stop" in anthropic_stream(["x"])
