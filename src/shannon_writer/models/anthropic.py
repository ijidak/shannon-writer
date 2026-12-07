"""The Anthropic adapter, for calling the Claude API directly (``POST /v1/messages``).

- Headers: ``x-api-key``, ``anthropic-version: 2026-10-21``, ``content-type: application/json``.
- ``max_tokens`` is required by the API, so when the caller gives none, ``default_max_tokens`` is
  sent.
- Temperature: API version 2026-10-21 removed ``temperature``, ``top_p`` and ``top_k`` (sending
  any of them is a 400 error on every model), and current Claude models sample only at the default.
  So a temperature passed to this adapter is not sent; it is noted in the debug log.
- JSON replies use ``output_config.format = {"type": "json_schema", "schema": ...}``. The schema's
  objects must set ``"additionalProperties": false`` and avoid numeric and string-length
  constraints, which the API rejects.
- Thinking blocks in a reply are skipped; only text blocks make up the reply. Output token counts
  include thinking.
- Streaming is server-sent events: ``message_start`` (input tokens), ``content_block_delta`` with
  ``text_delta`` (the text), ``message_delta`` (output tokens, stop reason), ``error``.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any

import httpx

from ._http import (
    DEFAULT_TIMEOUT,
    ErrorInfo,
    HttpWriter,
    PreparedRequest,
    RetryPolicy,
    StreamState,
    iter_sse,
    load_json_event,
    logger,
)
from .errors import (
    AuthenticationError,
    InsufficientCreditError,
    RateLimitError,
    RequestError,
    UnavailableError,
    UnknownModelError,
    WriterError,
)
from .writer import JsonMode, Message, WriterReply

ANTHROPIC_BASE_URL = "https://api.anthropic.com/v1"
ANTHROPIC_VERSION = "2026-10-21"

__all__ = ["ANTHROPIC_BASE_URL", "ANTHROPIC_VERSION", "AnthropicWriter"]


class AnthropicWriter(HttpWriter):
    """A Writer that calls Anthropic's Messages API directly."""

    provider = "anthropic"
    kind_map: dict[str, type[WriterError]] = {
        "authentication_error": AuthenticationError,
        "permission_error": AuthenticationError,
        "billing_error": InsufficientCreditError,
        "enforced_spend_limit_reached": InsufficientCreditError,
        "not_found_error": UnknownModelError,
        "rate_limit_error": RateLimitError,
        "overloaded_error": UnavailableError,
        "api_error": UnavailableError,
        "timeout_error": UnavailableError,
        "invalid_request_error": RequestError,
        "request_too_large": RequestError,
    }

    def __init__(
        self,
        model: str,
        api_key: str,
        *,
        base_url: str = ANTHROPIC_BASE_URL,
        retry: RetryPolicy | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        http_client: httpx.Client | None = None,
        json_mode: JsonMode | None = None,
        default_max_tokens: int = 8192,
    ):
        super().__init__(
            model,
            api_key,
            base_url=base_url,
            retry=retry,
            timeout=timeout,
            http_client=http_client,
            json_mode=json_mode,
        )
        self.default_max_tokens = default_max_tokens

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
        body: dict[str, Any] = {
            "model": self.model,
            "max_tokens": max_tokens or self.default_max_tokens,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
        }
        if system:
            body["system"] = system
        if temperature is not None:
            logger.debug(
                "anthropic %s: temperature is not sent (API version %s removed it)",
                self.model,
                ANTHROPIC_VERSION,
            )
        if json_schema is not None:
            body["output_config"] = {"format": {"type": "json_schema", "schema": dict(json_schema)}}
        if stream:
            body["stream"] = True
        headers = {
            "x-api-key": self._api_key,
            "anthropic-version": ANTHROPIC_VERSION,
            "content-type": "application/json",
        }
        return PreparedRequest(f"{self.base_url}/messages", headers, body)

    def _parse_reply(self, data: Any) -> WriterReply:
        if not isinstance(data, dict):
            raise UnavailableError("the reply had an unexpected shape", provider=self.provider)
        if data.get("type") == "error":
            raise self._make_error(None, self._error_info(data))
        text = "".join(
            block.get("text", "")
            for block in data.get("content") or []
            if isinstance(block, dict) and block.get("type") == "text"
        )
        usage = data.get("usage") or {}
        return WriterReply(
            text=text,
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
            finish_reason=data.get("stop_reason"),
        )

    def _iter_stream(self, response: httpx.Response, state: StreamState) -> Iterator[str]:
        for event, data in iter_sse(response):
            payload = load_json_event(data, self.provider)
            if not isinstance(payload, dict):
                continue
            kind = payload.get("type") or event
            if kind == "message_start":
                usage = (payload.get("message") or {}).get("usage") or {}
                state.input_tokens = usage.get("input_tokens", state.input_tokens)
                state.output_tokens = usage.get("output_tokens", state.output_tokens)
            elif kind == "content_block_delta":
                delta = payload.get("delta") or {}
                if delta.get("type") == "text_delta" and delta.get("text"):
                    yield delta["text"]
            elif kind == "message_delta":
                usage = payload.get("usage") or {}
                state.output_tokens = usage.get("output_tokens", state.output_tokens)
                if usage.get("input_tokens") is not None:
                    state.input_tokens = usage["input_tokens"]
                stop = (payload.get("delta") or {}).get("stop_reason")
                if stop:
                    state.finish_reason = stop
            elif kind == "error":
                raise self._make_error(None, self._error_info(payload))
            elif kind == "message_stop":
                return

    def _error_info(self, data: Any) -> ErrorInfo:
        if not isinstance(data, dict) or not isinstance(data.get("error"), dict):
            return ErrorInfo()
        error = data["error"]
        details = error.get("details") if isinstance(error.get("details"), dict) else {}
        return ErrorInfo(
            message=str(error.get("message") or ""),
            kind=error.get("type"),
            reason=details.get("error_code"),
        )
