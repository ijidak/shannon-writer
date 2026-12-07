"""Canned HTTP replies for the Writer adapter tests. Nothing here touches the network."""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from shannon_writer.models import build_writer

FAKE_KEY = "sk-test-0123456789abcdef-not-a-real-key"


def sse(events: list[Any], *, with_names: bool = False, done: bool = False) -> bytes:
    """Encode server-sent events. Each item is a dict (sent as JSON) or a raw string line."""
    out = []
    for item in events:
        if isinstance(item, str):
            out.append(item + "\n\n")
            continue
        prefix = f"event: {item['type']}\n" if with_names and "type" in item else ""
        out.append(f"{prefix}data: {json.dumps(item)}\n\n")
    if done:
        out.append("data: [DONE]\n\n")
    return "".join(out).encode()


@dataclass
class Recorder:
    """A MockTransport handler that replays scripted responses and records every request."""

    responses: list[Any]
    requests: list[httpx.Request] = field(default_factory=list)

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if not self.responses:
            raise AssertionError("no scripted response left")
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        if callable(item):
            return item(request)
        return item

    def body(self, index: int = -1) -> dict[str, Any]:
        return json.loads(self.requests[index].content)


def json_response(status: int, body: Any, headers: dict[str, str] | None = None) -> httpx.Response:
    return httpx.Response(status, json=body, headers=headers)


def stream_response(payload: bytes, status: int = 200) -> httpx.Response:
    return httpx.Response(status, content=payload, headers={"content-type": "text/event-stream"})


def make_writer(provider: str, responses: list[Any], **kwargs: Any):
    """Build a writer whose HTTP goes to a Recorder; returns (writer, recorder, sleeps)."""
    recorder = Recorder(list(responses))
    sleeps: list[float] = []
    client = httpx.Client(transport=httpx.MockTransport(recorder))
    writer = build_writer(
        provider,
        kwargs.pop("model", "test-model"),
        kwargs.pop("api_key", FAKE_KEY),
        http_client=client,
        sleep=sleeps.append,
        **kwargs,
    )
    return writer, recorder, sleeps


# ----- per-provider canned bodies -----------------------------------------------------------------


def openai_ok(text: str, tin: int = 11, tout: int = 7) -> dict[str, Any]:
    return {
        "id": "gen-1",
        "object": "chat.completion",
        "choices": [
            {"index": 0, "message": {"role": "assistant", "content": text}, "finish_reason": "stop"}
        ],
        "usage": {"prompt_tokens": tin, "completion_tokens": tout, "total_tokens": tin + tout},
    }


def openai_stream(pieces: list[str], tin: int = 11, tout: int = 7) -> bytes:
    events: list[Any] = [": OPENROUTER PROCESSING"]
    for piece in pieces:
        events.append(
            {
                "object": "chat.completion.chunk",
                "choices": [{"index": 0, "delta": {"content": piece}}],
            }
        )
    events.append(
        {
            "object": "chat.completion.chunk",
            "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": tin, "completion_tokens": tout},
        }
    )
    return sse(events, done=True)


def openai_error(status: int, message: str, code: Any = None) -> dict[str, Any]:
    return {"error": {"code": code if code is not None else status, "message": message}}


def anthropic_ok(text: str, tin: int = 11, tout: int = 7) -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "content": [
            {"type": "thinking", "thinking": "private reasoning", "signature": "x"},
            {"type": "text", "text": text},
        ],
        "stop_reason": "end_turn",
        "usage": {"input_tokens": tin, "output_tokens": tout},
    }


def anthropic_stream(pieces: list[str], tin: int = 11, tout: int = 7) -> bytes:
    events: list[Any] = [
        {"type": "message_start", "message": {"usage": {"input_tokens": tin, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "ping"},
    ]
    for piece in pieces:
        events.append(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": piece},
            }
        )
    events += [
        {"type": "content_block_stop", "index": 0},
        {
            "type": "message_delta",
            "delta": {"stop_reason": "end_turn"},
            "usage": {"output_tokens": tout},
        },
        {"type": "message_stop"},
    ]
    return sse(events, with_names=True)


def anthropic_error(status: int, message: str, kind: str | None = None) -> dict[str, Any]:
    kinds = {
        400: "invalid_request_error",
        401: "authentication_error",
        402: "billing_error",
        404: "not_found_error",
        429: "rate_limit_error",
        500: "api_error",
        529: "overloaded_error",
    }
    return {
        "type": "error",
        "error": {"type": kind or kinds.get(status, "api_error"), "message": message},
        "request_id": "req_1",
    }


def gemini_ok(text: str, tin: int = 11, tout: int = 7) -> dict[str, Any]:
    return {
        "candidates": [
            {
                "content": {
                    "role": "model",
                    "parts": [{"text": "thinking...", "thought": True}, {"text": text}],
                },
                "finishReason": "STOP",
            }
        ],
        "usageMetadata": {
            "promptTokenCount": tin,
            "candidatesTokenCount": tout - 2,
            "thoughtsTokenCount": 2,
        },
    }


def gemini_stream(pieces: list[str], tin: int = 11, tout: int = 7) -> bytes:
    events: list[Any] = []
    for i, piece in enumerate(pieces):
        last = i == len(pieces) - 1
        chunk: dict[str, Any] = {
            "candidates": [{"content": {"role": "model", "parts": [{"text": piece}]}}]
        }
        if last:
            chunk["candidates"][0]["finishReason"] = "STOP"
            chunk["usageMetadata"] = {"promptTokenCount": tin, "candidatesTokenCount": tout}
        events.append(chunk)
    return sse(events)


def gemini_error(status: int, message: str, kind: str | None = None) -> dict[str, Any]:
    statuses = {
        400: "INVALID_ARGUMENT",
        403: "PERMISSION_DENIED",
        404: "NOT_FOUND",
        429: "RESOURCE_EXHAUSTED",
        500: "INTERNAL",
        503: "UNAVAILABLE",
    }
    error: dict[str, Any] = {"code": status, "message": message}
    if kind or status in statuses:
        error["status"] = kind or statuses[status]
    return {"error": error}


@dataclass
class Spec:
    """How one provider's canned replies look."""

    provider: str
    ok: Callable[..., dict[str, Any]]
    stream: Callable[..., bytes]
    error: Callable[..., dict[str, Any]]


SPECS = {
    "openrouter": Spec("openrouter", openai_ok, openai_stream, openai_error),
    "cerebras": Spec("cerebras", openai_ok, openai_stream, openai_error),
    "anthropic": Spec("anthropic", anthropic_ok, anthropic_stream, anthropic_error),
    "google": Spec("google", gemini_ok, gemini_stream, gemini_error),
}
