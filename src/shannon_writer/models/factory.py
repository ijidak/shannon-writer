"""``build_writer``: make a Writer from plain arguments.

It does not read the settings file. The settings code (``shannon_writer.config``) decides which
provider, model and key to use and passes them in.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence

import httpx

from ._http import DEFAULT_MAX_ATTEMPTS, DEFAULT_TIMEOUT, RetryPolicy
from .anthropic import AnthropicWriter
from .cerebras import CerebrasWriter
from .gemini import GeminiWriter
from .openrouter import OpenRouterWriter
from .writer import JsonMode, Writer

__all__ = ["PROVIDERS", "build_writer", "canonical_provider"]

#: The providers a Writer can be built for, in the order a setup screen should offer them.
PROVIDERS: tuple[str, ...] = ("openrouter", "anthropic", "google", "cerebras")

_ALIASES = {"gemini": "google", "claude": "anthropic"}


def canonical_provider(provider: str) -> str:
    """Return the canonical provider name (``"gemini"`` becomes ``"google"``)."""
    name = (provider or "").strip().lower()
    name = _ALIASES.get(name, name)
    if name not in PROVIDERS:
        raise ValueError(
            f"unknown provider {provider!r}; expected one of: {', '.join(PROVIDERS)}"
        )
    return name


def build_writer(
    provider: str,
    model: str,
    api_key: str,
    *,
    providers: Sequence[str] | None = None,
    max_attempts: int = DEFAULT_MAX_ATTEMPTS,
    retry_delay: float = 1.0,
    max_retry_delay: float = 30.0,
    timeout: float = DEFAULT_TIMEOUT,
    json_mode: JsonMode | None = None,
    base_url: str | None = None,
    http_client: httpx.Client | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> Writer:
    """Build a Writer for ``provider`` (``openrouter``, ``anthropic``, ``google`` or ``cerebras``).

    - ``model``: the model name exactly as the provider knows it. There is no default.
    - ``api_key``: the key for that provider. ``AuthenticationError`` if it is empty.
    - ``providers``: OpenRouter only. Hosting providers to route to, in order, with no fallback,
      such as ``["cerebras"]``.
    - ``max_attempts``: total tries for a request that hits a rate limit or a network failure.
      The wait doubles from ``retry_delay`` up to ``max_retry_delay`` seconds.
    - ``timeout``: seconds to wait for the provider (per read, so a long stream is fine).
    - ``json_mode``: how JSON replies are asked for: ``native``, ``prompt`` or ``both``. Defaults
      to ``both`` for OpenRouter and ``native`` for the others.
    - ``base_url``: another address for the provider's API (a proxy or a test server).
    - ``http_client`` and ``sleep``: for tests.
    """
    name = canonical_provider(provider)
    if providers and name != "openrouter":
        raise ValueError("providers=... applies only to the openrouter provider")
    retry = RetryPolicy(
        max_attempts=max_attempts, base_delay=retry_delay, max_delay=max_retry_delay, sleep=sleep
    )
    common = {
        "retry": retry,
        "timeout": timeout,
        "http_client": http_client,
        "json_mode": json_mode,
    }
    if base_url:
        common["base_url"] = base_url
    if name == "openrouter":
        return OpenRouterWriter(model, api_key, providers=providers, **common)
    if name == "anthropic":
        return AnthropicWriter(model, api_key, **common)
    if name == "google":
        return GeminiWriter(model, api_key, **common)
    return CerebrasWriter(model, api_key, **common)
