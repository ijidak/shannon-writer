"""Live tests: one tiny conversation with each real provider.

They are skipped unless both of these are true, so ``uv run pytest`` never reaches the network:

- ``SHANNON_LIVE_TESTS=1`` is set, and
- the provider's key is set: ``OPENROUTER_API_KEY``, ``ANTHROPIC_API_KEY``, ``GEMINI_API_KEY`` or
  ``CEREBRAS_API_KEY``.

Each test makes three small requests (a whole reply, a stream, a JSON reply) with made-up text.
The model comes from ``SHANNON_LIVE_<PROVIDER>_MODEL`` (for example
``SHANNON_LIVE_ANTHROPIC_MODEL``) and otherwise falls back to an inexpensive model named in the
provider's documentation in December 2026. Run them with:

    SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_writer_live.py -v -rs
"""

from __future__ import annotations

import os

import pytest

from shannon_writer.models import build_writer

# provider -> (key variable, fallback model, extra build_writer arguments)
LIVE = {
    # Routed to Cerebras on purpose, to exercise OpenRouter's provider selection.
    "openrouter": ("OPENROUTER_API_KEY", "openai/gpt-oss-120b", {"providers": ["cerebras"]}),
    "anthropic": ("ANTHROPIC_API_KEY", "claude-haiku-5-5", {}),
    "google": ("GEMINI_API_KEY", "gemini-3.5-flash-lite", {}),
    "cerebras": ("CEREBRAS_API_KEY", "qwen-3.8-27b", {}),
}

SCHEMA = {
    "type": "object",
    "properties": {
        "colour": {"type": "string"},
        "count": {"type": "integer"},
    },
    "required": ["colour", "count"],
    "additionalProperties": False,
}

# Room for models that think before they answer; the replies themselves are a few words.
MAX_TOKENS = 1024


def _live_writer(provider: str):
    key_var, fallback, extra = LIVE[provider]
    if os.environ.get("SHANNON_LIVE_TESTS") != "1":
        pytest.skip("live tests are off; set SHANNON_LIVE_TESTS=1 to run them")
    key = os.environ.get(key_var)
    if not key:
        pytest.skip(f"{key_var} is not set")
    model = os.environ.get(f"SHANNON_LIVE_{provider.upper()}_MODEL") or fallback
    return build_writer(provider, model, key, **extra)


@pytest.mark.parametrize("provider", list(LIVE))
def test_live_provider(provider):
    with _live_writer(provider) as writer:
        reply = writer.write(
            "You are a terse assistant. Answer in at most five words.",
            "Name a colour of the sky on a clear day.",
            temperature=0,
            max_tokens=MAX_TOKENS,
        )
        assert reply.text.strip()
        assert reply.input_tokens and reply.output_tokens

        stream = writer.stream(
            "You are a terse assistant.",
            "Count from one to five in words, separated by spaces.",
            max_tokens=MAX_TOKENS,
        )
        pieces = list(stream)
        assert pieces and "".join(pieces) == stream.reply.text
        assert "three" in stream.reply.text.lower()

        value = writer.write_json(
            "Extract facts from the user's sentence.",
            "The made-up village has four green doors.",
            SCHEMA,
            temperature=0,
            max_tokens=MAX_TOKENS,
        )
        assert isinstance(value, dict)
        assert value["count"] == 4
        assert "green" in value["colour"].lower()
        print(f"\n{provider} {writer.model}: ok")
