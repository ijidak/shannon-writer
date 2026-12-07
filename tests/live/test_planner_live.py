"""Live test: plan one tiny made-up brief with a real writing model.

Skipped unless ``SHANNON_LIVE_TESTS=1`` is set and the provider's key is in the environment, so
``uv run pytest`` never reaches the network. It completes a brief that has no overall thought and
no key points, then builds and checks an outline: a few small requests per provider. Run with:

    SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_planner_live.py -v -rs
"""

from __future__ import annotations

import pytest
from test_writer_live import _live_writer

from shannon_writer.core import Brief, BriefHeading, Parameters, PlanningFault
from shannon_writer.modes.planner import ModelPlanner, check_outline

PROVIDERS = ["google", "anthropic"]


@pytest.mark.parametrize("provider", PROVIDERS)
def test_live_planner(provider):
    brief = Brief(
        form="short article",
        target_length=400,
        reader_goal="Decide whether a home bread maker is worth buying.",
        reader_knows="How to bake bread by hand.",
        headings=(BriefHeading("What it does well"), BriefHeading("Where it falls short")),
        source_material=(
            "Made-up notes: the machine kneads and bakes unattended in four hours. Loaves are "
            "tall and square. Crust is softer than oven bread. It takes counter space."
        ),
    )
    with _live_writer(provider) as writer:
        planner = ModelPlanner(writer, Parameters(), max_tokens=4096)
        try:
            plan = planner.plan(brief)
        except PlanningFault as fault:  # a weak model may fail the checks; say which
            pytest.fail(f"planning failed: {fault}")
    assert plan.brief.overall_thought and "overall_thought" in plan.brief.derived
    assert plan.outline.headings == ("What it does well", "Where it falls short")
    assert all(h.key_points for h in plan.brief.headings)
    assert check_outline(plan.outline, Parameters()) == []
