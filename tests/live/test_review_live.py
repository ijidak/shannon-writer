"""Live test: review one tiny made-up outline with a second writer from another provider.

Skipped unless ``SHANNON_LIVE_TESTS=1`` is set and both ``ANTHROPIC_API_KEY`` and
``GEMINI_API_KEY`` are in the environment, so ``uv run pytest`` never reaches the network.
Anthropic plans; Google's ``gemini-3.5-flash-lite`` (or ``SHANNON_LIVE_GOOGLE_MODEL``) reviews the
outline; Anthropic revises it if asked. A handful of small requests. Run with:

    SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_review_live.py -v -rs
"""

from __future__ import annotations

import pytest
from test_writer_live import _live_writer

from shannon_writer.core import Brief, BriefHeading, BriefKeyPoint, Parameters, PlanningFault
from shannon_writer.modes.planner import ModelPlanner, check_outline
from shannon_writer.modes.review import ModelReviewer, ReviewingPlanner, ReviewLog


def test_live_outline_review():
    brief = Brief(
        title="Should you buy a bread maker?",
        form="short article",
        target_length=300,
        overall_thought="A bread maker suits someone who wants fresh bread without the work.",
        reader_goal="Decide whether a home bread maker is worth buying.",
        reader_knows="How to bake bread by hand.",
        reader_wants="What the machine does well and what it does badly.",
        headings=(
            BriefHeading(
                "What it does well",
                (BriefKeyPoint("Kneads and bakes unattended"), BriefKeyPoint("Timer for mornings")),
            ),
            BriefHeading(
                "Where it falls short",
                (BriefKeyPoint("Soft crust"), BriefKeyPoint("Takes counter space")),
            ),
        ),
        source_material="Made-up notes: four hours a loaf; tall square loaves; soft crust.",
    )
    with _live_writer("anthropic") as first, _live_writer("google") as second:
        log = ReviewLog()
        reviewer = ModelReviewer(second, Parameters(), max_tokens=4096)
        planner = ReviewingPlanner(
            ModelPlanner(first, Parameters(), max_tokens=4096), reviewer, log, rounds=1
        )
        try:
            plan = planner.plan(brief)
        except PlanningFault as fault:  # a weak model may fail the checks; say which
            pytest.fail(f"planning failed: {fault}")
    assert check_outline(plan.outline, Parameters()) == []
    assert plan.outline.headings == ("What it does well", "Where it falls short")
    (entry,) = log.entries
    assert entry.stage == "outline"
    assert entry.outcome in ("revised", "kept", "unchanged"), entry.detail
    assert entry.critique is not None and entry.critique.summary
    print(f"\nreviewer: {entry.reviewer}; outcome: {entry.outcome}")
    print(f"summary: {entry.critique.summary}")
    for point in entry.critique.points:
        print(f"- {point}")
