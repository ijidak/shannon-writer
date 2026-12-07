"""The OpenAI-style chat completions protocol, shared by the OpenRouter and Cerebras adapters.

Request: ``{"model", "messages": [{"role": "system"|"user"|"assistant", "content"}], "temperature",
"max_tokens", "stream", "response_format": {"type": "json_schema", "json_schema": {...}}}``.
Reply: ``choices[0].message.content`` and ``usage.prompt_tokens`` / ``usage.completion_tokens``.
Stream: server-sent events whose data is a chunk with ``choices[0].delta.content``, ending with
``data: [DONE]``; usage arrives in the last chunk.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

import httpx

from ._http import ErrorInfo, HttpWriter, PreparedRequest, StreamState, iter_sse, load_json_event
from .errors import (
    AuthenticationError,
    InsufficientCreditError,
    RateLimitError,
    UnavailableError,
    UnknownModelError,
    WriterError,
)
from .writer import Message, WriterReply

#: The name given to the schema in ``response_format`` (the protocol requires one).
SCHEMA_NAME = "reply"


class OpenAICompatibleWriter(HttpWriter):
    """A Writer for any OpenAI-style ``/chat/completions`` endpoint."""

    #: The request field that limits output tokens.
    max_tokens_field = "max_tokens"

    kind_map: dict[str, type[WriterError]] = {
        "invalid_api_key": AuthenticationError,
        "authentication_error": AuthenticationError,
        "insufficient_quota": InsufficientCreditError,
        "payment_required": InsufficientCreditError,
        "model_not_found": UnknownModelError,
        "rate_limit_exceeded": RateLimitError,
        "too_many_requests_error": RateLimitError,
        "queue_exceeded": RateLimitError,
        "server_error": UnavailableError,
        "service_unavailable": UnavailableError,
    }

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }

    def _extra_body(self) -> dict[str, Any]:
        """Fields a subclass adds to every request."""
        return {}

    def _build_request(
        self,
        system: str,
        messages: list[Message],
        *,
        temperature: float | None,
        max_tokens: int | None,
        json_schema: Mapping[str, Any] | None,
        stream: bool,
    ) -> PreparedRequest:
        wire: list[dict[str, str]] = []
        if system:
            wire.append({"role": "system", "content": system})
        wire.extend({"role": m.role, "content": m.content} for m in messages)
        body: dict[str, Any] = {"model": self.model, "messages": wire}
        if temperature is not None:
            body["temperature"] = temperature
        if max_tokens is not None:
            body[self.max_tokens_field] = max_tokens
        if json_schema is not None:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": SCHEMA_NAME, "strict": True, "schema": dict(json_schema)},
            }
        if stream:
            body["stream"] = True
        body.update(self._extra_body())
        return PreparedRequest(f"{self.base_url}/chat/completions", self._headers(), body)

    def _parse_reply(self, data: Any) -> WriterReply:
        if not isinstance(data, dict):
            raise UnavailableError("the reply had an unexpected shape", provider=self.provider)
        if data.get("error"):
            # OpenRouter can report a failure with HTTP 200 and an error body.
            raise self._make_error(None, self._error_info(data))
        choices = data.get("choices") or []
        if not choices:
            raise UnavailableError("the reply had no choices", provider=self.provider)
        choice = choices[0]
        if choice.get("error"):
            raise self._make_error(None, self._error_info({"error": choice["error"]}))
        message = choice.get("message") or {}
        usage = data.get("usage") or {}
        return WriterReply(
            text=message.get("content") or "",
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            finish_reason=choice.get("finish_reason"),
        )

    def _iter_stream(self, response: httpx.Response, state: StreamState) -> Iterator[str]:
        for _event, data in iter_sse(response):
            if data.strip() == "[DONE]":
                return
            chunk = load_json_event(data, self.provider)
            if not isinstance(chunk, dict):
                continue
            if chunk.get("error"):
                # A failure after the stream started (OpenRouter sends it as a chunk).
                raise self._make_error(None, self._error_info(chunk))
            usage = chunk.get("usage")
            if usage:
                state.input_tokens = usage.get("prompt_tokens", state.input_tokens)
                state.output_tokens = usage.get("completion_tokens", state.output_tokens)
            for choice in chunk.get("choices") or []:
                if choice.get("finish_reason"):
                    state.finish_reason = choice["finish_reason"]
                content = (choice.get("delta") or {}).get("content")
                if content:
                    yield content

    def _error_info(self, data: Any) -> ErrorInfo:
        if not isinstance(data, dict):
            return ErrorInfo()
        error = data.get("error")
        if isinstance(error, str):
            return ErrorInfo(message=error)
        if not isinstance(error, dict):
            return ErrorInfo(message=str(data.get("message") or ""))
        code = error.get("code")
        kind = error.get("type")
        message = str(error.get("message") or "")
        metadata = error.get("metadata")
        if isinstance(metadata, dict) and metadata.get("raw") and not message:
            message = str(metadata["raw"])
        if isinstance(code, int):
            # OpenRouter puts the HTTP status in ``code``; classify by it.
            return ErrorInfo(message=message, kind=str(code), reason=kind)
        return ErrorInfo(message=message, kind=kind, reason=str(code) if code else None)

    def _classify(self, status: int | None, info: ErrorInfo) -> type[WriterError]:
        if status is None and info.kind and info.kind.isdigit():
            # An error carried inside a 200 reply or a stream: its code is the HTTP status.
            return super()._classify(int(info.kind), ErrorInfo(info.message, None, info.reason))
        return super()._classify(status, info)


__all__ = ["OpenAICompatibleWriter"]
