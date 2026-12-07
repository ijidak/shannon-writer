"""Live test: draft one very short made-up piece with a real model, then stitch and humanize it.

Skipped unless ``SHANNON_LIVE_TESTS=1`` is set and the provider's key is in the environment, so
``uv run pytest`` never reaches the network. Three small requests per provider. Run with:

    SHANNON_LIVE_TESTS=1 uv run pytest tests/live/test_finalize_live.py -v -rs
"""

from __future__ import annotations

import pytest
from test_writer_live import _live_writer

from shannon_writer.core import Brief, BriefHeading, BriefKeyPoint, HeadingFault, Parameters
from shannon_writer.core.outline import KeyPoint, Outline, OutlineSection
from shannon_writer.core.segmenter import MarkdownSegmenter
from shannon_writer.modes.drafter import ModelDrafter
from shannon_writer.modes.finalize import ModelHumanizer, ModelStitcher, structural_faults
from shannon_writer.modes.planner import metric_for

PROVIDERS = ["google", "anthropic"]

TITLE = "A balcony herb garden"
HEADINGS = ("What to plant", "How to keep it alive")


def _brief() -> Brief:
    return Brief(
        title=TITLE,
        form="very short blog post, about 120 words",
        target_length=120,
        overall_thought="A few pots of herbs on a balcony are easy and worth it.",
        reader_goal="Decide whether to start a small herb garden on a balcony.",
        reader_knows="Plants need water and light.",
        headings=(
            BriefHeading(HEADINGS[0], (BriefKeyPoint("Basil, mint and chives grow fast"),)),
            BriefHeading(HEADINGS[1], (BriefKeyPoint("Water when the top of the soil is dry"),)),
        ),
    )


def _outline(brief: Brief) -> Outline:
    return Outline(
        metric=metric_for(brief),
        sections=(
            OutlineSection(TITLE, "It is easy.", (KeyPoint("k0.1", "Herbs are easy", 1),), 20),
            OutlineSection(
                HEADINGS[0], "Pick fast growers.", (KeyPoint("k1.1", "Fast herbs", 3),), 50
            ),
            OutlineSection(
                HEADINGS[1], "Little care.", (KeyPoint("k2.1", "Water when dry", 3),), 50
            ),
        ),
    )


@pytest.mark.parametrize("provider", PROVIDERS)
def test_live_draft_stitch_and_humanize(provider):
    brief = _brief()
    outline = _outline(brief)
    segmenter = MarkdownSegmenter()
    pieces: list[str] = []
    with _live_writer(provider) as writer:
        drafter = ModelDrafter(writer, Parameters(), on_text=pieces.append, max_tokens=1024)
        draft = drafter.draft(outline, brief)
        try:
            structure = segmenter.segment(draft, outline)
        except HeadingFault as fault:  # a weak model may change a heading; feed it back once
            structure = segmenter.segment(drafter.draft(outline, brief, fault.faults), outline)
        assert pieces

        stitched = ModelStitcher(writer, Parameters()).stitch(structure, brief)
        found, faults = structural_faults(stitched, structure, outline, segmenter)
        assert faults == [] and found is not None

        humanized = ModelHumanizer(writer, Parameters()).humanize(stitched, brief)
        _, faults = structural_faults(humanized, structure, outline, segmenter)
        assert faults == []
