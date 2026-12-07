"""Live test: the scoring model asks one question of each type of each real provider.

Skipped unless both of these are true, so ``uv run pytest`` never reaches the network:

- ``SHANNON_LIVE_TESTS=1`` is set, and
- the provider's key is set: ``OPENROUTER_API_KEY``, ``ANTHROPIC_API_KEY``, ``GEMINI_API_KEY`` or
  ``CEREBRAS_API_KEY``.

Each test sends one small request (three questions about a made-up sentence) and then asks again
to check that the answer comes from the cache. The model is the provider's default scoring model
from ``shannon_writer/config/defaults.py``, or ``SHANNON_LIVE_<PROVIDER>_MODEL`` if set. Run with:

    SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_scoring_live.py -v -rs
"""

from __future__ import annotations

import os

import pytest

from shannon_writer.config.defaults import PROVIDER_DEFAULTS
from shannon_writer.models import LLMScoringModel, Question, build_writer

# Room for models that think before they answer; the reply itself is a few words.
MAX_TOKENS = 2048

QUESTIONS = [
    Question.rating(
        "usefulness",
        "How much does the sentence help someone who wants to keep a houseplant alive?",
        {0: "not at all", 1: "a little", 2: "a lot"},
    ),
    Question.choice("topic", "What is the sentence mainly about?", ["water", "light", "soil"]),
    Question.yes_no("about_plants", "Is the sentence about looking after a plant?"),
]
INSTRUCTIONS = "You judge single sentences of advice for a beginner gardener."
CONTEXT = "Water the fern twice a week and never let its pot stand in water."


@pytest.mark.parametrize("provider", list(PROVIDER_DEFAULTS))
def test_live_scoring(provider, tmp_path):
    if os.environ.get("SHANNON_LIVE_TESTS") != "1":
        pytest.skip("live tests are off; set SHANNON_LIVE_TESTS=1 to run them")
    defaults = PROVIDER_DEFAULTS[provider]
    key = os.environ.get(defaults.key_env)
    if not key:
        pytest.skip(f"{defaults.key_env} is not set")
    model = os.environ.get(f"SHANNON_LIVE_{provider.upper()}_MODEL") or defaults.scoring_model
    writer = build_writer(provider, model, key)
    with LLMScoringModel(
        writer, cache_path=tmp_path / "cache.jsonl", max_tokens=MAX_TOKENS, owns_writer=True
    ) as scorer:
        answers = scorer.ask(INSTRUCTIONS, CONTEXT, QUESTIONS)
        assert answers["usefulness"] in (1, 2)
        assert answers["topic"] == "water"
        assert answers["about_plants"] is True
        again = scorer.ask(INSTRUCTIONS, CONTEXT, QUESTIONS)
        assert again.cached and dict(again) == dict(answers)
        usage = scorer.usage()
        assert usage.cache_hits == 1 and usage.requests >= 1
        assert usage.input_tokens > 0 and usage.output_tokens > 0
