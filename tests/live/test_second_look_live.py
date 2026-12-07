"""Live test: the second look at a key point, with each real provider's scoring model.

Skipped unless both of these are true, so ``uv run pytest`` never reaches the network:

- ``SHANNON_LIVE_TESTS=1`` is set, and
- the provider's key is set: ``OPENROUTER_API_KEY``, ``ANTHROPIC_API_KEY``, ``GEMINI_API_KEY`` or
  ``CEREBRAS_API_KEY``.

The sample is one made-up section of four sentences about repainting a village footbridge, and
two key points that no sentence was credited with (the test supplies the sentence scores itself,
so nothing depends on how the model scores single sentences):

- ``k1`` has two halves, the yearly cost of the paint and the cost of new planks, and the section
  gives each half in its own sentence (sentences 2 and 3). The second look must say the section
  conveys it and name one of those two sentences.
- ``k2``, that the school's oldest class paints the handrails, is not in the section at all. The
  second look must leave it missing.

Sentence 4 is marked as noise, so it is shown but is not offered as an answer. Two scoring
requests per provider (ADR 0016).

The model is the provider's default scoring model from ``shannon_writer/config/defaults.py``,
or ``SHANNON_LIVE_<PROVIDER>_MODEL`` if set. Run with ``-s`` to see the answers:

    SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_second_look_live.py -v -rs -s
"""

from __future__ import annotations

import os

import pytest

from shannon_writer.config.defaults import PROVIDER_DEFAULTS
from shannon_writer.core import (
    UTILITY_SCALE,
    Brief,
    KeyPoint,
    Metric,
    Outline,
    OutlineSection,
    Reason,
    Structure,
    UtilityScore,
)
from shannon_writer.models import LLMScoringModel, build_writer
from shannon_writer.modes.measure import ModelUtilityScorer

# Room for models that think before they answer; the reply itself is a few words.
MAX_TOKENS = 4096

TITLE = "Why Tarn Hollow repaints its footbridge every spring"
HEADING = "Who does the work"
SENTENCES = [
    "About twenty volunteers repaint the bridge on the second Saturday of April.",  # s3
    "The parish council buys the paint, which costs about 180 pounds a year.",  # s4
    "Replacing the planks would cost about 9,000 pounds.",  # s5
    "It is a good day out.",  # s6: marked as noise below
]
SPREAD = KeyPoint(
    "k1",
    "The paint costs about 180 pounds a year, whereas replacing the planks would cost about "
    "9,000 pounds",
    3,
)
ABSENT = KeyPoint("k2", "The school's oldest class paints the handrails", 1)

BRIEF = Brief(
    title=TITLE,
    form="short article for a village newsletter",
    reader_goal="Understand why the bridge is repainted every year and how to help.",
    reader="People who live in the made-up village of Tarn Hollow.",
)


def sample() -> tuple[Structure, Outline, dict[str, UtilityScore]]:
    structure = Structure.from_texts(
        [("title", [TITLE]), ("heading", [HEADING]), ("body", SENTENCES)]
    )
    outline = Outline(
        Metric("Progress is what the reader learns about the repainting.", UTILITY_SCALE, "live-1"),
        (
            OutlineSection(TITLE, "The bridge is repainted each year.", (), 20),
            OutlineSection(HEADING, "The village does it together.", (SPREAD, ABSENT), 80),
        ),
    )
    scores = {
        "s3": UtilityScore(2, Reason.SIGNAL),
        "s4": UtilityScore(2, Reason.SIGNAL),
        "s5": UtilityScore(2, Reason.SIGNAL),
        "s6": UtilityScore(0, Reason.IRRELEVANT),
    }
    return structure, outline, scores


@pytest.mark.parametrize("provider", list(PROVIDER_DEFAULTS))
def test_live_second_look(provider, tmp_path):
    if os.environ.get("SHANNON_LIVE_TESTS") != "1":
        pytest.skip("live tests are off; set SHANNON_LIVE_TESTS=1 to run them")
    defaults = PROVIDER_DEFAULTS[provider]
    key = os.environ.get(defaults.key_env)
    if not key:
        pytest.skip(f"{defaults.key_env} is not set")
    model = os.environ.get(f"SHANNON_LIVE_{provider.upper()}_MODEL") or defaults.scoring_model
    structure, outline, scores = sample()
    writer = build_writer(provider, model, key)
    with LLMScoringModel(
        writer, cache_path=tmp_path / "cache.jsonl", max_tokens=MAX_TOKENS, owns_writer=True
    ) as scorer:
        utility = ModelUtilityScorer(scorer)
        looks = utility.second_looks(structure, BRIEF, outline, scores)
        assert [look.key_point for look in looks] == ["k1", "k2"]
        assert all(dict(look.signals) == {"1": "s3", "2": "s4", "3": "s5"} for look in looks)
        answers = scorer.ask_many([look.request for look in looks])
        usage = scorer.usage()
    pairs = zip(looks, answers, strict=True)
    credited = [utility.read_second_look(look, answer) for look, answer in pairs]
    print(f"\nsecond looks from {provider} {model}:")
    for look, answer, sentence in zip(looks, answers, credited, strict=True):
        print(f"  {look.key_point}: {dict(answer)} -> credited to {sentence}")
    print(f"  usage: {usage.to_dict()}")

    assert credited[0] in ("s4", "s5"), "the key point spread over two sentences was not credited"
    assert credited[1] is None, "a key point that is not in the section was credited"
