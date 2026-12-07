"""Live test: Stage 1 measures a made-up sample with each real provider's scoring model.

Skipped unless both of these are true, so ``uv run pytest`` never reaches the network:

- ``SHANNON_LIVE_TESTS=1`` is set, and
- the provider's key is set: ``OPENROUTER_API_KEY``, ``ANTHROPIC_API_KEY``, ``GEMINI_API_KEY`` or
  ``CEREBRAS_API_KEY``.

The sample is a title and three short paragraphs of advice about a basil plant. Three of its
sentences are planted noise: one is off the subject (``s6``, the Eiffel Tower), one repeats an
earlier sentence (``s9`` repeats ``s5``), and one states what the brief says the reader already
knows (``s3``, that basil is a cooking herb). The test passes only if those three are noise with
the right reasons and every other body sentence is signal. It measures the sample, then builds
the pair table: 9 utility requests and 9 disjointedness requests per provider, 3 of which the
cache answers.

The model is the provider's default scoring model from ``shannon_writer/config/defaults.py``,
or ``SHANNON_LIVE_<PROVIDER>_MODEL`` if set. Run with ``-s`` to see every score:

    SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_measure_live.py -v -rs -s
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
    PairTable,
    Reason,
    Structure,
)
from shannon_writer.models import LLMScoringModel, build_writer
from shannon_writer.modes.measure import ModelMeasurer

# Room for models that think before they answer; the reply itself is a few words.
MAX_TOKENS = 4096

TITLE = "Keeping supermarket basil alive"
PARAGRAPHS = [
    [
        "Supermarket basil usually dies within two weeks because each pot is crammed with a dozen "
        "or more seedlings fighting over the same roots.",  # s2
        "Basil is a herb that people use in cooking.",  # s3: the reader already knows this
        "As soon as you get it home, split the clump into three or four smaller pots so that "
        "each group of stems has room to grow.",  # s4
    ],
    [
        "Basil needs at least six hours of direct sun a day, so a south-facing windowsill is the "
        "best spot in most kitchens.",  # s5
        "The Eiffel Tower was finished in 1889 for the World's Fair in Paris.",  # s6: off topic
        "Water it when the top centimetre of soil feels dry, and empty the saucer so the roots "
        "never stand in water.",  # s7
    ],
    [
        "To harvest, pinch off the top pair of leaves on each stem just above a leaf joint, "
        "which makes the plant branch and grow bushier.",  # s8
        "Basil needs at least six hours of direct sunlight every day.",  # s9: repeats s5
        "Never take more than a third of the leaves at once, or the plant cannot recover.",  # s10
    ],
]
NOISE = {"s3": Reason.KNOWN, "s6": Reason.IRRELEVANT, "s9": Reason.REPEATS}
REPEATS = {"s9": "s5"}

BRIEF = Brief(
    title=TITLE,
    form="short how-to article",
    overall_thought="Supermarket basil lives for months if you split it, give it sun and water "
    "it carefully, and harvest it from the top.",
    reader_goal="Keep a potted supermarket basil plant alive on a kitchen windowsill.",
    reader="Someone who has just bought their first pot of basil at the supermarket.",
    reader_knows="Basil is a herb used in cooking, and plants need water and light to live.",
    reader_wants="Why supermarket basil dies, how much light and water it needs, and how to "
    "pick leaves without killing it.",
)


def sample() -> tuple[Structure, Outline]:
    structure = Structure.from_texts(
        [("title", [TITLE]), *(("body", paragraph) for paragraph in PARAGRAPHS)]
    )
    metric = Metric(
        "Progress is advice the reader can act on to keep the plant alive and healthy. What the "
        "reader already knows does not count.",
        UTILITY_SCALE,
        "live-1",
    )
    outline = Outline(
        metric,
        (
            OutlineSection(
                TITLE,
                "Supermarket basil can live for months with the right care.",
                (
                    KeyPoint("k1", "Split the crowded pot into several smaller pots", 3),
                    KeyPoint("k2", "Give it at least six hours of direct sun a day", 2),
                    KeyPoint("k3", "Water it only when the top of the soil is dry", 2),
                    KeyPoint("k4", "Harvest by pinching leaves from the top", 2),
                ),
                150,
            ),
        ),
    )
    return structure, outline


def report(model: str, structure: Structure, table: PairTable) -> str:
    lines = [f"\nscores from {model}:"]
    for sentence in structure.sentences:
        score = sentence.score
        extra = f" repeats {score.repeats}" if score.repeats else ""
        points = f" key points {','.join(score.key_points)}" if score.key_points else ""
        lines.append(
            f"  {sentence.id:>3}  u={score.utility:+d}  {score.reason.value}{extra}{points}"
            f"  | {sentence.text[:60]}"
        )
    for paragraph in structure.paragraphs:
        lines.append(f"  D({paragraph.id}) = {paragraph.disjointedness:.2f}")
    for (first, second), value in table.scores.items():
        lines.append(f"  pair {first} -> {second}: {value:.2f}")
    return "\n".join(lines)


@pytest.mark.parametrize("provider", list(PROVIDER_DEFAULTS))
def test_live_measure(provider, tmp_path):
    if os.environ.get("SHANNON_LIVE_TESTS") != "1":
        pytest.skip("live tests are off; set SHANNON_LIVE_TESTS=1 to run them")
    defaults = PROVIDER_DEFAULTS[provider]
    key = os.environ.get(defaults.key_env)
    if not key:
        pytest.skip(f"{defaults.key_env} is not set")
    model = os.environ.get(f"SHANNON_LIVE_{provider.upper()}_MODEL") or defaults.scoring_model
    structure, outline = sample()
    writer = build_writer(provider, model, key)
    with LLMScoringModel(
        writer, cache_path=tmp_path / "cache.jsonl", max_tokens=MAX_TOKENS, owns_writer=True
    ) as scorer:
        measurer = ModelMeasurer.from_scoring_model(scorer)
        measurement = measurer.measure(structure, BRIEF, outline)
        table = measurer.pair_table(structure, BRIEF)
        usage = scorer.usage()
    scored = measurement.structure
    print(report(f"{provider} {model}", scored, table))
    print(f"  usage: {usage.to_dict()}")

    assert structure.sentences[1].score is None  # measuring did not change the work (ME-7)
    assert scored.is_measured and set(table.scores) == set(PairTable.required_pairs(structure))
    assert all(0 <= value <= 1 for value in table.scores.values())
    wrong = []
    for sentence in scored.body_sentences:
        expected = NOISE.get(sentence.id, Reason.SIGNAL)
        if sentence.reason is not expected or sentence.repeats != REPEATS.get(sentence.id):
            wrong.append(
                f"{sentence.id}: expected {expected.value}, got {sentence.reason.value} "
                f"(utility {sentence.utility}, repeats {sentence.repeats})"
            )
    assert not wrong, "; ".join(wrong)
    assert measurement.noise_count == len(NOISE)
    assert measurement.missing_key_points == ()
