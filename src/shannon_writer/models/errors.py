"""The typed errors a Writer raises.

Every failure a provider can report is turned into one of a small set of errors, so the code that
calls a model never has to know which provider is behind it:

- ``AuthenticationError``: the key is missing, wrong, revoked or lacks permission.
- ``InsufficientCreditError``: the account or key is out of credit, or a spend limit was reached.
- ``UnknownModelError``: the provider does not know the model name.
- ``RateLimitError``: too many requests; retried with a growing delay.
- ``NetworkError``: the request did not get an answer (connection, timeout, or the provider was
  down or overloaded, which is ``UnavailableError``); retried with a growing delay.
- ``RequestError``: the provider refused the request for another reason (a bad parameter, a
  blocked prompt). Not retried.
- ``InvalidJSONError``: a JSON reply was asked for and the reply did not parse. Not retried here;
  the caller decides whether to ask again (specification IF-1, IF-4).

Messages never contain an API key or the prompt. The text of a reply that failed to parse is kept
on ``InvalidJSONError.raw_text`` for the caller, but is not part of the message.
"""

from __future__ import annotations

import re

__all__ = [
    "AuthenticationError",
    "InsufficientCreditError",
    "InvalidJSONError",
    "NetworkError",
    "RateLimitError",
    "RequestError",
    "UnavailableError",
    "UnknownModelError",
    "WriterError",
    "redact",
]


class WriterError(Exception):
    """Base class of every error a Writer raises.

    ``provider`` names the provider (``"openrouter"``, ``"anthropic"``, ...), ``status`` is the HTTP
    status when there was one, and ``retryable`` says whether the Writer retries it.
    """

    retryable = False

    def __init__(self, message: str, *, provider: str | None = None, status: int | None = None):
        prefix = f"{provider}: " if provider else ""
        super().__init__(prefix + message)
        self.provider = provider
        self.status = status


class AuthenticationError(WriterError):
    """The API key is missing, invalid, revoked, or not allowed to make this request."""


class InsufficientCreditError(WriterError):
    """The account or key has run out of credit, or a spend limit has been reached."""


class UnknownModelError(WriterError):
    """The provider does not offer a model by that name."""


class RateLimitError(WriterError):
    """The provider asked us to slow down. ``retry_after`` is its suggested wait, in seconds."""

    retryable = True

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        status: int | None = None,
        retry_after: float | None = None,
    ):
        super().__init__(message, provider=provider, status=status)
        self.retry_after = retry_after


class NetworkError(WriterError):
    """No usable answer arrived: the connection failed or timed out."""

    retryable = True

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        status: int | None = None,
        retry_after: float | None = None,
    ):
        super().__init__(message, provider=provider, status=status)
        self.retry_after = retry_after


class UnavailableError(NetworkError):
    """The provider answered with a server error: it is down, overloaded or failed internally."""


class RequestError(WriterError):
    """The provider refused the request for a reason not covered by the other errors."""


class InvalidJSONError(WriterError):
    """A JSON reply was asked for, but the reply is not valid JSON.

    ``raw_text`` holds the reply as received. It is deliberately left out of the message, so that
    logging the error never writes model output (which may quote the user's text) to a log.
    """

    def __init__(self, message: str, *, raw_text: str = "", provider: str | None = None):
        super().__init__(message, provider=provider)
        self.raw_text = raw_text


# Strings that look like API keys of the providers we talk to. Error messages from a provider can
# echo part of a key ("Incorrect API key provided: sk-...") so they are scrubbed before use.
_KEY_PATTERNS = re.compile(
    r"(sk-[A-Za-z0-9_\-]{6,}|csk-[A-Za-z0-9_\-]{6,}|AIza[0-9A-Za-z_\-]{10,}|"
    r"Bearer\s+[A-Za-z0-9_\-\.]{6,})"
)


def redact(text: str, *secrets: str | None, limit: int = 300) -> str:
    """Remove the given secrets and anything shaped like an API key from ``text``; shorten it."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[redacted]")
    text = _KEY_PATTERNS.sub("[redacted]", text)
    text = " ".join(text.split())
    if len(text) > limit:
        text = text[: limit - 3] + "..."
    return text
