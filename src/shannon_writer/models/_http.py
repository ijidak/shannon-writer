"""What the four HTTP adapters share: the httpx client, retries, server-sent events and errors.

An adapter subclasses ``HttpWriter`` and supplies four things: how to build a request, how to read a
whole reply, how to read a streamed reply, and how to read an error body. Everything else (retry
with a growing delay, turning HTTP failures into typed errors, logging without text or keys) lives
here, once.
"""

from __future__ import annotations

import json
import logging
import random
import time
from abc import abstractmethod
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, TypeVar

import httpx

from .errors import (
    AuthenticationError,
    InsufficientCreditError,
    NetworkError,
    RateLimitError,
    RequestError,
    UnavailableError,
    UnknownModelError,
    WriterError,
    redact,
)
from .writer import (
    JsonMode,
    Message,
    MessagesLike,
    Writer,
    WriterReply,
    WriterStream,
    add_schema_to_system,
    normalize_messages,
    parse_json_reply,
)

logger = logging.getLogger("shannon_writer.models")

T = TypeVar("T")

#: Default number of tries for one request (the specification's T_max = 2 retries, plus the first).
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_TIMEOUT = 120.0


@dataclass(frozen=True)
class RetryPolicy:
    """How rate limits and network failures are retried.

    ``max_attempts`` is the total number of tries (1 means no retry). The wait before retry ``n``
    is ``base_delay * 2 ** (n - 1)`` seconds, capped at ``max_delay``, plus up to ``jitter`` of it
    at random so that parallel threads do not retry in step. A ``Retry-After`` from the provider is
    used instead when it is given (still capped at ``max_delay``).
    """

    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    base_delay: float = 1.0
    max_delay: float = 30.0
    jitter: float = 0.25
    sleep: Callable[[float], None] = time.sleep

    def __post_init__(self) -> None:
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")

    def delay(self, attempt: int, retry_after: float | None) -> float:
        """Seconds to wait after failed try number ``attempt`` (counted from 1)."""
        if retry_after is not None and retry_after >= 0:
            return min(retry_after, self.max_delay)
        wait = min(self.base_delay * (2 ** (attempt - 1)), self.max_delay)
        if self.jitter:
            wait += random.uniform(0, wait * self.jitter)
        return wait


@dataclass
class PreparedRequest:
    """A request ready to send: where, which headers, which JSON body."""

    url: str
    headers: dict[str, str]
    body: dict[str, Any]


@dataclass
class StreamState:
    """What an adapter gathers while reading a stream, besides the text pieces."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    finish_reason: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ErrorInfo:
    """What an adapter could read from an error body."""

    message: str = ""
    #: The provider's own error kind: ``"rate_limit_error"``, ``"RESOURCE_EXHAUSTED"``, a numeric
    #: code as a string, and so on. Adapters map it with ``kind_map``.
    kind: str | None = None
    #: A finer reason, such as Gemini's ``API_KEY_INVALID`` or Anthropic's error code.
    reason: str | None = None


def parse_retry_after(headers: Mapping[str, str] | httpx.Headers | None) -> float | None:
    """Read a ``Retry-After`` header given in seconds. Dates are ignored."""
    if not headers:
        return None
    value = headers.get("retry-after")
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def iter_sse(response: httpx.Response) -> Iterator[tuple[str | None, str]]:
    """Yield ``(event, data)`` for each server-sent event. Comment lines are skipped."""
    event: str | None = None
    data: list[str] = []
    for line in response.iter_lines():
        if line == "":
            if data:
                yield event, "\n".join(data)
            event, data = None, []
            continue
        if line.startswith(":"):
            continue  # a comment, such as OpenRouter's ": OPENROUTER PROCESSING"
        name, _, value = line.partition(":")
        if value.startswith(" "):
            value = value[1:]
        if name == "event":
            event = value
        elif name == "data":
            data.append(value)
    if data:
        yield event, "\n".join(data)


_MESSAGE_HINTS: list[tuple[type[WriterError], tuple[str, ...]]] = [
    (
        InsufficientCreditError,
        (
            "credit balance",
            "insufficient credit",
            "insufficient_quota",
            "out of credit",
            "payment required",
            "credits are depleted",
            "spend limit",
        ),
    ),
    (
        AuthenticationError,
        (
            "api key not valid",
            "api_key_invalid",
            "invalid api key",
            "incorrect api key",
            "invalid x-api-key",
            "no auth credentials",
        ),
    ),
    (
        UnknownModelError,
        ("not a valid model", "model not found", "model_not_found", "unknown model"),
    ),
]


class HttpWriter(Writer):
    """A Writer that talks to a provider over HTTP with httpx. Subclassed by each adapter."""

    provider = ""
    #: Maps the provider's error kinds (see ``ErrorInfo.kind``) to typed errors.
    kind_map: dict[str, type[WriterError]] = {}
    #: How JSON replies are asked for unless the caller says otherwise.
    default_json_mode: JsonMode = "native"

    def __init__(
        self,
        model: str,
        api_key: str,
        *,
        base_url: str,
        retry: RetryPolicy | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        http_client: httpx.Client | None = None,
        json_mode: JsonMode | None = None,
    ):
        if not model or not model.strip():
            raise ValueError("a model name is required")
        if not api_key or not api_key.strip():
            raise AuthenticationError("no API key was given", provider=self.provider)
        self.model = model.strip()
        self._api_key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.retry = retry or RetryPolicy()
        self.json_mode: JsonMode = json_mode or self.default_json_mode
        if self.json_mode not in ("native", "prompt", "both"):
            raise ValueError("json_mode must be 'native', 'prompt' or 'both'")
        self._owns_client = http_client is None
        # httpx.Client is safe to share between threads; it holds a connection pool.
        self._client = http_client or httpx.Client(
            timeout=httpx.Timeout(timeout, connect=min(timeout, 15.0))
        )

    def __repr__(self) -> str:  # never shows the key
        return f"{type(self).__name__}(model={self.model!r})"

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    # ----- what an adapter supplies -------------------------------------------------------------

    @abstractmethod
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
        """Build the request. ``json_schema`` is set only when native structured output is used."""

    @abstractmethod
    def _parse_reply(self, data: Any) -> WriterReply:
        """Read a whole reply from the decoded JSON body. Raise a WriterError for an error body."""

    @abstractmethod
    def _iter_stream(self, response: httpx.Response, state: StreamState) -> Iterator[str]:
        """Yield text pieces from a streamed response, filling ``state`` as it goes."""

    @abstractmethod
    def _error_info(self, data: Any) -> ErrorInfo:
        """Read an error body (already decoded from JSON, or ``None``)."""

    # ----- the public calls ---------------------------------------------------------------------

    def write(
        self,
        system: str,
        messages: MessagesLike,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_schema: Mapping[str, Any] | None = None,
    ) -> WriterReply:
        request = self._prepare(system, messages, temperature, max_tokens, json_schema, False)
        started = time.monotonic()
        data = self._with_retries(lambda: self._post(request))
        reply = self._parse_reply(data)
        reply.provider, reply.model = self.provider, self.model
        if json_schema is not None:
            reply.value = parse_json_reply(reply.text, provider=self.provider)
        self._log_done(reply, started, streamed=False)
        return reply

    def stream(
        self,
        system: str,
        messages: MessagesLike,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
        json_schema: Mapping[str, Any] | None = None,
    ) -> WriterStream:
        request = self._prepare(system, messages, temperature, max_tokens, json_schema, True)
        state = StreamState()
        started = time.monotonic()

        def finish(text: str) -> WriterReply:
            reply = WriterReply(
                text=text,
                input_tokens=state.input_tokens,
                output_tokens=state.output_tokens,
                model=self.model,
                provider=self.provider,
                finish_reason=state.finish_reason,
            )
            if json_schema is not None:
                reply.value = parse_json_reply(text, provider=self.provider)
            self._log_done(reply, started, streamed=True)
            return reply

        return WriterStream(self._stream_pieces(request, state), finish)

    # ----- internals ----------------------------------------------------------------------------

    def _prepare(
        self,
        system: str,
        messages: MessagesLike,
        temperature: float | None,
        max_tokens: int | None,
        json_schema: Mapping[str, Any] | None,
        stream: bool,
    ) -> PreparedRequest:
        if max_tokens is not None and max_tokens < 1:
            raise ValueError("max_tokens must be at least 1")
        msgs = normalize_messages(messages)
        native_schema = None
        if json_schema is not None:
            if self.json_mode in ("prompt", "both"):
                system = add_schema_to_system(system or "", json_schema)
            if self.json_mode in ("native", "both"):
                native_schema = json_schema
        return self._build_request(
            system or "",
            msgs,
            temperature=temperature,
            max_tokens=max_tokens,
            json_schema=native_schema,
            stream=stream,
        )

    def _with_retries(self, call: Callable[[], T]) -> T:
        attempt = 1
        while True:
            try:
                return call()
            except (RateLimitError, NetworkError) as exc:
                if attempt >= self.retry.max_attempts:
                    raise
                wait = self.retry.delay(attempt, exc.retry_after)
                self._log_retry(exc, attempt, wait)
                self.retry.sleep(wait)
                attempt += 1

    def _post(self, request: PreparedRequest) -> Any:
        try:
            response = self._client.post(request.url, headers=request.headers, json=request.body)
        except httpx.TransportError as exc:
            raise self._transport_error(exc) from None
        if response.status_code >= 400:
            raise self._error_from_response(response)
        try:
            return response.json()
        except ValueError:
            raise UnavailableError(
                "the reply was not JSON", provider=self.provider, status=response.status_code
            ) from None

    def _stream_pieces(self, request: PreparedRequest, state: StreamState) -> Iterator[str]:
        attempt = 1
        while True:
            yielded = False
            try:
                with self._client.stream(
                    "POST", request.url, headers=request.headers, json=request.body
                ) as response:
                    if response.status_code >= 400:
                        response.read()
                        raise self._error_from_response(response)
                    for piece in self._iter_stream(response, state):
                        if piece:
                            yielded = True
                            yield piece
                return
            except httpx.TransportError as exc:
                error: WriterError = self._transport_error(exc)
            except (RateLimitError, NetworkError) as exc:
                error = exc
            # Once text has been handed out, a retry would repeat it, so only a stream that failed
            # before its first piece is retried.
            if yielded or attempt >= self.retry.max_attempts:
                raise error
            retry_after = getattr(error, "retry_after", None)
            wait = self.retry.delay(attempt, retry_after)
            self._log_retry(error, attempt, wait)
            self.retry.sleep(wait)
            state.input_tokens = state.output_tokens = state.finish_reason = None
            attempt += 1

    def _transport_error(self, exc: httpx.TransportError) -> NetworkError:
        kind = "timed out" if isinstance(exc, httpx.TimeoutException) else "failed"
        return NetworkError(
            f"the request {kind} ({type(exc).__name__})", provider=self.provider
        )

    def _error_from_response(self, response: httpx.Response) -> WriterError:
        try:
            data = response.json()
        except ValueError:
            data = None
        info = self._error_info(data)
        if not info.message and data is None:
            info.message = response.text[:300] or response.reason_phrase
        return self._make_error(
            response.status_code, info, retry_after=parse_retry_after(response.headers)
        )

    def _make_error(
        self, status: int | None, info: ErrorInfo, *, retry_after: float | None = None
    ) -> WriterError:
        """Choose the typed error from the provider's error kind, the status and the message."""
        message = redact(info.message or "no details given", self._api_key)
        if status is not None:
            message = f"{message} (HTTP {status})"
        cls = self._classify(status, info)
        if cls in (RateLimitError, NetworkError, UnavailableError):
            return cls(message, provider=self.provider, status=status, retry_after=retry_after)
        return cls(message, provider=self.provider, status=status)

    def _classify(self, status: int | None, info: ErrorInfo) -> type[WriterError]:
        # Most specific first: the fine reason, then known phrases in the message (a 400 that says
        # "credit balance is too low" is about credit), then the broad kind, then the status.
        if info.reason and info.reason in self.kind_map:
            return self.kind_map[info.reason]
        lowered = (info.message or "").lower()
        for cls, hints in _MESSAGE_HINTS:
            if any(hint in lowered for hint in hints):
                if cls is UnknownModelError and status not in (None, 400, 404):
                    continue
                return cls
        if info.kind and info.kind in self.kind_map:
            return self.kind_map[info.kind]
        if status is None:
            return RequestError
        if status in (401, 403):
            return AuthenticationError
        if status == 402:
            return InsufficientCreditError
        if status == 404:
            return UnknownModelError
        if status == 408:
            return NetworkError
        if status == 429:
            return RateLimitError
        if status >= 500:
            return UnavailableError
        return RequestError

    def _log_retry(self, error: WriterError, attempt: int, wait: float) -> None:
        logger.warning(
            "%s %s: %s; retrying in %.1f s (try %d of %d)",
            self.provider,
            self.model,
            type(error).__name__,
            wait,
            attempt + 1,
            self.retry.max_attempts,
        )

    def _log_done(self, reply: WriterReply, started: float, *, streamed: bool) -> None:
        # Counts and timings only: never the prompt, the reply or the key.
        logger.debug(
            "%s %s: %s in %.2f s, %s input tokens, %s output tokens, finish %s",
            self.provider,
            self.model,
            "streamed reply" if streamed else "reply",
            time.monotonic() - started,
            reply.input_tokens,
            reply.output_tokens,
            reply.finish_reason,
        )


def load_json_event(data: str, provider: str) -> Any:
    """Decode the JSON of one server-sent event; a malformed event counts as a network failure."""
    try:
        return json.loads(data)
    except json.JSONDecodeError:
        raise UnavailableError("a streamed event was not valid JSON", provider=provider) from None
