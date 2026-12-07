"""Live check that every built-in default model is still offered by its provider.

These calls only list models (they spend no tokens), but they use the network and a real key,
so they run only when SHANNON_LIVE_TESTS=1 is set and the provider's key is in the
environment. Otherwise they skip. Run: SHANNON_LIVE_TESTS=1 uv run pytest tests/live
"""

from __future__ import annotations

import os

import httpx
import pytest

from shannon_writer.config.defaults import PROVIDER_DEFAULTS

pytestmark = pytest.mark.skipif(
    os.environ.get("SHANNON_LIVE_TESTS") != "1", reason="set SHANNON_LIVE_TESTS=1 to run"
)


def _key(provider: str) -> str:
    key = os.environ.get(PROVIDER_DEFAULTS[provider].key_env, "").strip()
    if not key:
        pytest.skip(f"{PROVIDER_DEFAULTS[provider].key_env} is not set")
    return key


def _names(provider: str) -> set[str]:
    if provider == "openrouter":  # the model list is public
        response = httpx.get("https://openrouter.ai/api/v1/models", timeout=30)
        response.raise_for_status()
        return {m["id"] for m in response.json()["data"]}
    key = _key(provider)
    if provider == "anthropic":
        response = httpx.get(
            "https://api.anthropic.com/v1/models",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            params={"limit": 1000},
            timeout=30,
        )
        response.raise_for_status()
        return {m["id"] for m in response.json()["data"]}
    if provider == "google":
        response = httpx.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": key},
            params={"pageSize": 1000},
            timeout=30,
        )
        response.raise_for_status()
        return {m["name"].removeprefix("models/") for m in response.json()["models"]}
    response = httpx.get(
        "https://api.cerebras.ai/v1/models",
        headers={"Authorization": f"Bearer {key}"},
        timeout=30,
    )
    response.raise_for_status()
    return {m["id"] for m in response.json()["data"]}


@pytest.mark.parametrize("provider", list(PROVIDER_DEFAULTS))
def test_the_default_models_are_offered(provider):
    offered = _names(provider)
    defaults = PROVIDER_DEFAULTS[provider]
    assert defaults.writing_model in offered
    assert defaults.scoring_model in offered
