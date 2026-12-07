"""Live test: the real Disjointedness Scorer can tell a natural paragraph order from a shuffled one.

This is what the disjointedness scale is for: the reorder step (Algorithm 3, step 1) picks the
order of a section's paragraphs with the lowest total disjointedness, read from the pair table.

The sample is one section of five short paragraphs, the steps of making fresh pasta by hand, in
which each step works on the result of the step before (the well, the shaggy dough, the rested
ball, the sheets). The structure is built with the paragraphs shuffled so that no two neighbours
are in their natural order. The test gets the pair table from the real scorer and then:

(a) checks that the natural order costs less than the shuffled order (Equation 3). The test
    passes or fails on this alone.
(b) reports whether the cheapest order, found with the Restructurer's own ``best_order``, is the
    natural one, and if not, which order it is and both costs.

Skipped unless ``SHANNON_LIVE_TESTS=1`` is set and the provider's key is set. The model is the
provider's default scoring model, or ``SHANNON_LIVE_<PROVIDER>_MODEL`` if set. 25 requests per
provider. Run with ``-s`` to see the pair table and the costs:

    SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_order_recovery_live.py -v -rs -s
"""

from __future__ import annotations

import os

import pytest

from shannon_writer.config.defaults import PROVIDER_DEFAULTS
from shannon_writer.core import Brief, PairTable, Structure
from shannon_writer.core.restructurer import best_order, order_cost
from shannon_writer.models import LLMScoringModel, build_writer
from shannon_writer.modes.measure import ModelMeasurer

MAX_TOKENS = 4096

TITLE = "Making fresh pasta by hand"
# The natural order: each step uses what the one before it made.
STEPS = {
    "flour": "Pour 200 grams of flour onto a clean worktop and press a wide well into the centre "
    "of the mound with your fist.",
    "eggs": "Crack two eggs into the well and beat them with a fork, pulling in a little flour "
    "from the inner wall each time, until the eggs and flour have turned into a shaggy dough.",
    "knead": "Gather the shaggy dough into a ball and knead it for ten minutes, until it is smooth "
    "and springs back when pressed. Wrap the ball in film and leave it to rest for half an hour.",
    "roll": "Unwrap the rested ball, cut it into quarters, and roll each quarter out into a sheet "
    "thin enough to see your hand through.",
    "cut": "Dust the sheets with flour, fold each one loosely, and slice across the folds to make "
    "ribbons. Shake the ribbons loose and they are ready for the pot.",
}
NATURAL = ("flour", "eggs", "knead", "roll", "cut")
SHUFFLED = ("knead", "cut", "eggs", "roll", "flour")  # no neighbours in natural order

BRIEF = Brief(
    title=TITLE,
    form="recipe",
    overall_thought="Fresh egg pasta needs only flour, eggs and half an hour of patience.",
    reader_goal="Make fresh egg pasta by hand at home for the first time.",
    reader="A home cook who has never made pasta.",
)


def shuffled_structure() -> tuple[Structure, dict[str, str]]:
    """The section with its paragraphs shuffled, and each step's paragraph identifier."""
    structure = Structure.from_texts(
        [("title", [TITLE]), *(("body", [STEPS[name]]) for name in SHUFFLED)]
    )
    ids = {name: f"p{index}" for index, name in enumerate(SHUFFLED, start=1)}
    return structure, ids


@pytest.mark.parametrize("provider", list(PROVIDER_DEFAULTS))
def test_live_natural_order_costs_less(provider, tmp_path):
    if os.environ.get("SHANNON_LIVE_TESTS") != "1":
        pytest.skip("live tests are off; set SHANNON_LIVE_TESTS=1 to run them")
    defaults = PROVIDER_DEFAULTS[provider]
    key = os.environ.get(defaults.key_env)
    if not key:
        pytest.skip(f"{defaults.key_env} is not set")
    model = os.environ.get(f"SHANNON_LIVE_{provider.upper()}_MODEL") or defaults.scoring_model
    structure, ids = shuffled_structure()
    writer = build_writer(provider, model, key)
    with LLMScoringModel(
        writer, cache_path=tmp_path / "cache.jsonl", max_tokens=MAX_TOKENS, owns_writer=True
    ) as scorer:
        table = ModelMeasurer.from_scoring_model(scorer).pair_table(structure, BRIEF)
        usage = scorer.usage()
    assert set(table.scores) == set(PairTable.required_pairs(structure))

    title = structure.paragraphs[0].id
    natural_cost = table.cost([title, *(ids[name] for name in NATURAL)])
    shuffled_cost = table.cost([title, *(ids[name] for name in SHUFFLED)])

    body = [ids[name] for name in SHUFFLED]  # the current order, as the Restructurer sees it
    start = [table.link(title, b) for b in body]
    links = [[0.0 if a == b else table.link(a, b) for b in body] for a in body]
    end = [0.0 for _ in body]  # no heading follows the section
    found = best_order(start, links, end)
    names = {v: k for k, v in ids.items()}
    best = tuple(names[body[i]] for i in found)
    best_cost = order_cost(found, start, links, end)

    lines = [f"\norder recovery with {provider} {model}:"]
    lines.append("  pair table, D(row -> column):")
    columns = [names[b] for b in body]
    lines.append("    " + " " * 8 + "".join(f"{c:>7}" for c in columns))
    for row in [title, *body]:
        label = "title" if row == title else names[row]
        cells = "".join(
            f"{table.scores[(row, b)]:>7.2f}" if (row, b) in table.scores else f"{'-':>7}"
            for b in body
        )
        lines.append(f"    {label:<8}{cells}")
    lines.append(f"  natural  {' > '.join(NATURAL)}: cost {natural_cost:.2f}")
    lines.append(f"  shuffled {' > '.join(SHUFFLED)}: cost {shuffled_cost:.2f}")
    verdict = "the natural order" if best == NATURAL else "NOT the natural order"
    lines.append(f"  best     {' > '.join(best)}: cost {best_cost:.2f} ({verdict})")
    lines.append(f"  usage: {usage.to_dict()}")
    print("\n".join(lines))

    assert natural_cost < shuffled_cost, (
        f"the natural order costs {natural_cost:.2f}, the shuffled {shuffled_cost:.2f}"
    )
