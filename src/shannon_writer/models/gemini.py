"""The Google Gemini adapter, for calling the Gemini API directly.

It uses the stateless ``generateContent`` method:

- ``POST https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent``, and
  ``:streamGenerateContent?alt=sse`` for a stream, with the key in the ``x-goog-api-key`` header
  (never in the URL, so it cannot reach a log of URLs).
- Body: ``contents`` (roles ``user`` and ``model``, each with ``parts: [{"text"}]``),
  ``systemInstruction``, and ``generationConfig`` with ``temperature``, ``maxOutputTokens``, and for
  JSON ``responseMimeType: "application/json"`` with ``responseJsonSchema``.
- Reply: ``candidates[0].content.parts[].text`` (parts marked ``thought`` are skipped),
  ``finishReason``, and ``usageMetadata`` (``promptTokenCount``; output is ``candidatesTokenCount``
  plus ``thoughtsTokenCount``).

Gemini 3.6 Flash and newer ignore ``temperature`` silently; it is still sent for older models.
Google also offers a newer, stateful Interactions API; ADR 0005 says why this adapter does not use
it.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from typing import Any
from urllib.parse import quote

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

GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"

__all__ = ["GEMINI_BASE_URL", "GeminiWriter"]


class GeminiWriter(HttpWriter):
    """A Writer that calls Google's Gemini API directly."""

    provider = "google"
    kind_map: dict[str, type[WriterError]] = {
        "API_KEY_INVALID": AuthenticationError,
        "UNAUTHENTICATED": AuthenticationError,
        "PERMISSION_DENIED": AuthenticationError,
        "NOT_FOUND": UnknownModelError,
        "RESOURCE_EXHAUSTED": RateLimitError,
        "UNAVAILABLE": UnavailableError,
        "INTERNAL": UnavailableError,
        "DEADLINE_EXCEEDED": UnavailableError,
        "FAILED_PRECONDITION": RequestError,
        "INVALID_ARGUMENT": RequestError,
        "payment_required": InsufficientCreditError,
        "authentication": AuthenticationError,
        "model_not_found": UnknownModelError,
    }

    def __init__(
        self,
        model: str,
        api_key: str,
        *,
        base_url: str = GEMINI_BASE_URL,
        retry: RetryPolicy | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        http_client: httpx.Client | None = None,
        json_mode: JsonMode | None = None,
    ):
        model = model.strip()
        if model.startswith("models/"):
            model = model[len("models/") :]
        super().__init__(
            model,
            api_key,
            base_url=base_url,
            retry=retry,
            timeout=timeout,
            http_client=http_client,
            json_mode=json_mode,
        )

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
            "contents": [
                {
                    "role": "model" if m.role == "assistant" else "user",
                    "parts": [{"text": m.content}],
                }
                for m in messages
            ]
        }
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        config: dict[str, Any] = {}
        if temperature is not None:
            config["temperature"] = temperature
        if max_tokens is not None:
            config["maxOutputTokens"] = max_tokens
        if json_schema is not None:
            config["responseMimeType"] = "application/json"
            config["responseJsonSchema"] = dict(json_schema)
        if config:
            body["generationConfig"] = config
        model = quote(self.model, safe="-._~")
        if stream:
            url = f"{self.base_url}/models/{model}:streamGenerateContent?alt=sse"
        else:
            url = f"{self.base_url}/models/{model}:generateContent"
        headers = {"x-goog-api-key": self._api_key, "Content-Type": "application/json"}
        return PreparedRequest(url, headers, body)

    def _read_chunk(self, data: dict[str, Any], state: StreamState) -> str:
        """Read one GenerateContentResponse (a whole reply, or one chunk of a stream)."""
        if data.get("error"):
            raise self._make_error(None, self._error_info(data))
        usage = data.get("usageMetadata") or {}
        if usage:
            state.input_tokens = usage.get("promptTokenCount", state.input_tokens)
            output = usage.get("candidatesTokenCount")
            thoughts = usage.get("thoughtsTokenCount")
            if output is not None or thoughts is not None:
                state.output_tokens = (output or 0) + (thoughts or 0)
        candidates = data.get("candidates") or []
        if not candidates:
            blocked = (data.get("promptFeedback") or {}).get("blockReason")
            if blocked:
                raise RequestError(f"the prompt was blocked ({blocked})", provider=self.provider)
            return ""
        candidate = candidates[0]
        if candidate.get("finishReason"):
            state.finish_reason = candidate["finishReason"]
        parts = (candidate.get("content") or {}).get("parts") or []
        return "".join(
            part.get("text", "")
            for part in parts
            if isinstance(part, dict) and not part.get("thought")
        )

    def _parse_reply(self, data: Any) -> WriterReply:
        if not isinstance(data, dict):
            raise UnavailableError("the reply had an unexpected shape", provider=self.provider)
        state = StreamState()
        text = self._read_chunk(data, state)
        return WriterReply(
            text=text,
            input_tokens=state.input_tokens,
            output_tokens=state.output_tokens,
            finish_reason=state.finish_reason,
        )

    def _iter_stream(self, response: httpx.Response, state: StreamState) -> Iterator[str]:
        for _event, data in iter_sse(response):
            payload = load_json_event(data, self.provider)
            if isinstance(payload, dict):
                text = self._read_chunk(payload, state)
                if text:
                    yield text

    def _error_info(self, data: Any) -> ErrorInfo:
        if isinstance(data, list) and data:
            data = data[0]  # some Google errors arrive wrapped in a list
        if not isinstance(data, dict) or not isinstance(data.get("error"), dict):
            return ErrorInfo()
        error = data["error"]
        reason = None
        for detail in error.get("details") or []:
            if isinstance(detail, dict) and detail.get("reason"):
                reason = detail["reason"]
                break
        kind = error.get("status")
        if kind is None and isinstance(error.get("code"), str):
            kind = error["code"]
        return ErrorInfo(message=str(error.get("message") or ""), kind=kind, reason=reason)
