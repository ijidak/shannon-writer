"""One tiny request to a model, to check that a key and a model name work.

``Clients`` holds the functions that reach the network. The real ones build a Writer with
``build_writer`` and read OpenRouter's catalogue; tests pass fakes, so no test reaches a model.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field

from shannon_writer.models import (
    AuthenticationError,
    InsufficientCreditError,
    NetworkError,
    OpenRouterModel,
    RateLimitError,
    RequestError,
    UnavailableError,
    UnknownModelError,
    Writer,
    WriterError,
    build_writer,
    list_openrouter_models,
)
from shannon_writer.models.errors import redact

# The tiny request. A short reply is enough: success means the provider accepted the key and the
# model name and answered. The reply's text is not checked (a reasoning model may spend the few
# tokens thinking and return nothing, which is still a working model).
PROBE_SYSTEM = "You are a connection check. Reply with the single word OK."
PROBE_MESSAGE = "Reply with OK."
PROBE_MAX_TOKENS = 16
PROBE_TIMEOUT = 30.0
# A temporary failure (busy provider, rate limit, network) is tried again this many times, after
# these many seconds, before the check gives up.
PROBE_RETRIES = 2
PROBE_RETRY_DELAY = 2.0


def _real_writer(provider: str, model: str, key: str) -> Writer:
    # One attempt only: a check should report a problem quickly, not wait through retries.
    return build_writer(provider, model, key, max_attempts=1, timeout=PROBE_TIMEOUT)


def _real_catalogue(key: str | None) -> list[OpenRouterModel]:
    return list_openrouter_models(key, timeout=PROBE_TIMEOUT)


@dataclass
class Clients:
    """The functions setup and doctor use to reach providers. Swap them for fakes in tests."""

    build_writer: Callable[[str, str, str], Writer] = _real_writer
    list_openrouter_models: Callable[[str | None], list[OpenRouterModel]] = _real_catalogue
    clock: Callable[[], float] = field(default=time.perf_counter)
    sleep: Callable[[float], None] = field(default=time.sleep)


@dataclass(frozen=True)
class ProbeResult:
    ok: bool
    seconds: float
    error: Exception | None = None
    message: str = ""  # a short reason, never containing the key

    @property
    def key_refused(self) -> bool:
        return isinstance(self.error, AuthenticationError)

    @property
    def unknown_model(self) -> bool:
        return isinstance(self.error, UnknownModelError)

    @property
    def temporary(self) -> bool:
        """The provider was busy, rate limited or unreachable: worth trying again later."""
        return is_temporary(self.error)

    @property
    def short_reason(self) -> str:
        """A few words for a temporary failure, such as "the provider is busy"."""
        if isinstance(self.error, UnavailableError):
            return "the provider is busy or down"
        if isinstance(self.error, RateLimitError):
            return "the provider is rate limiting requests"
        if isinstance(self.error, NetworkError):
            return "the provider could not be reached"
        return self.message


def is_temporary(problem: Exception | None) -> bool:
    # UnavailableError is a NetworkError.
    return isinstance(problem, (NetworkError, RateLimitError))


def probe(
    clients: Clients,
    provider: str,
    model: str,
    key: str,
    *,
    retries: int = PROBE_RETRIES,
    retry_delay: float = PROBE_RETRY_DELAY,
) -> ProbeResult:
    """Send the tiny request and time it. Never raises for a provider or network failure.

    A temporary failure is tried again up to ``retries`` times, ``retry_delay`` seconds apart.
    The time reported is that of the last attempt.
    """
    attempt = 0
    while True:
        start = clients.clock()
        try:
            with clients.build_writer(provider, model, key) as writer:
                writer.write(
                    PROBE_SYSTEM, PROBE_MESSAGE, temperature=0, max_tokens=PROBE_MAX_TOKENS
                )
        except Exception as problem:  # every failure becomes a line of the report
            if is_temporary(problem) and attempt < retries:
                attempt += 1
                clients.sleep(retry_delay)
                continue
            return ProbeResult(
                False, clients.clock() - start, problem, failure_reason(problem, key)
            )
        return ProbeResult(True, clients.clock() - start)


def failure_reason(problem: Exception, key: str | None = None) -> str:
    """A short, plain reason for a failed request, with any key removed."""
    if isinstance(problem, AuthenticationError):
        kind = "the key was refused"
    elif isinstance(problem, InsufficientCreditError):
        kind = "the account is out of credit"
    elif isinstance(problem, UnknownModelError):
        kind = "the provider does not know this model"
    elif isinstance(problem, RateLimitError):
        kind = "rate limited"
    elif isinstance(problem, UnavailableError):
        kind = "the provider is unavailable"
    elif isinstance(problem, NetworkError):
        kind = "could not reach the provider"
    elif isinstance(problem, RequestError):
        kind = "the request was refused"
    elif isinstance(problem, WriterError):
        kind = "the request failed"
    else:
        kind = f"unexpected {problem.__class__.__name__}"
    detail = redact(str(problem), key, limit=160)
    return f"{kind} ({detail})" if detail else kind


# What to do about each kind of failure, for doctor's hints.
def failure_hint(problem: Exception | None) -> str:
    if isinstance(problem, AuthenticationError):
        return "Check the key, or run 'shannon setup' to enter a new one."
    if isinstance(problem, InsufficientCreditError):
        return "Add credit to the account, or switch models with 'shannon setup'."
    if isinstance(problem, UnknownModelError):
        return "Pick another model with 'shannon setup' or 'shannon config set'."
    if isinstance(problem, (NetworkError, RateLimitError)):
        return "Check the internet connection and try again in a minute."
    return "Run 'shannon setup' to choose the models again."
