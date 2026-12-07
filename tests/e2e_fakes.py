"""Fake models for tests that run a whole piece through the harness. Nothing here calls a model.

Import this module from a test with ``import e2e_fakes as fakes``. The components are the real
ones (Planner, Drafter, Measurer, Controller, Finalizer); only the two models behind them are
scripted:

- ``piece_writer()`` is a FakeWriter that answers by what it is asked for: a completed brief, an
  outline, the draft (streamed), and for the Stitcher and the Humanizer the paragraphs they were
  sent, unchanged.
- ``scoring_model()`` is a FakeScoringModel that scores by what a sentence says: a sentence
  with the word ``filler`` is noise, every other sentence is signal and conveys the key points of
  its section. Every pair of paragraphs gets the same middling disjointedness. A second look at
  a key point is answered "not conveyed".

``components()`` wires them with ``Components.assemble``, and ``factory()`` gives a Session the
function it calls to build them. The text is made up.
"""

from __future__ import annotations

import json
import re

from shannon_writer.core import Brief, BriefHeading, BriefKeyPoint, Parameters
from shannon_writer.models import FakeScoringModel, FakeWriter
from shannon_writer.modes.finalize import PARAGRAPHS_SCHEMA
from shannon_writer.modes.planner import COMPLETE_BRIEF_SCHEMA, OUTLINE_SCHEMA
from shannon_writer.runner.assemble import Components

TITLE = "Keeping basil alive"
HEADINGS = ("Light", "Water")

DRAFT = f"""# {TITLE}

Basil dies in most kitchens within a month. Two habits keep it alive all summer.

## {HEADINGS[0]}

Basil needs six hours of direct sun each day. A south window gives it that.

This is a filler line about nothing. Turn the pot every week so the stems grow straight.

## {HEADINGS[1]}

Water the pot only when the top of the soil is dry. Pour until water runs out of the base.

Empty the saucer after ten minutes so the roots do not sit in water.
"""

FILLER = "This is a filler line about nothing."


def full_brief(**changes) -> Brief:
    """A brief with every answer given, so the Planner asks the model only for the outline."""
    brief = Brief(
        title=TITLE,
        form="how-to article",
        target_length=100,
        overall_thought="Basil lives all summer with enough sun and careful watering.",
        reader_goal="Keep a basil plant alive.",
        reader="Someone who has killed a supermarket basil plant.",
        reader_knows="Plants need light and water.",
        reader_wants="How much sun and how much water.",
        headings=(
            BriefHeading(
                HEADINGS[0], (BriefKeyPoint("Six hours of sun"), BriefKeyPoint("Turn the pot"))
            ),
            BriefHeading(
                HEADINGS[1], (BriefKeyPoint("Water when dry"), BriefKeyPoint("Empty the saucer"))
            ),
        ),
    )
    return Brief.from_dict({**brief.to_dict(), **changes})


COMPLETION = {
    "title": TITLE,
    "form": "how-to article",
    "target_length": 100,
    "overall_thought": "Basil lives all summer with enough sun and careful watering.",
    "reader_goal": "Keep a basil plant alive.",
    "reader_knows": "Plants need light and water.",
    "reader_wants": "How much sun and how much water.",
    "headings": [
        {"text": HEADINGS[0], "key_points": ["Six hours of sun", "Turn the pot"]},
        {"text": HEADINGS[1], "key_points": ["Water when dry", "Empty the saucer"]},
    ],
}


def outline_reply(opening: float = 2.0) -> dict:
    """An outline that passes the planning checks: 10% / 45% / 45% of weight and of length.

    An ``opening`` of 10 puts too much of the planned utility in the opening, so it fails.
    """
    return {
        "sections": [
            {
                "heading": TITLE,
                "thought_part": "Basil can live all summer.",
                "length_budget": 10,
                "key_points": [{"ref": "", "statement": "Two habits", "weight": opening}],
            },
            {
                "heading": HEADINGS[0],
                "thought_part": "It needs enough sun.",
                "length_budget": 45,
                "key_points": [
                    {"ref": "k1.1", "statement": "Six hours of sun", "weight": 5.0},
                    {"ref": "k1.2", "statement": "Turn the pot", "weight": 4.0},
                ],
            },
            {
                "heading": HEADINGS[1],
                "thought_part": "It needs careful watering.",
                "length_budget": 45,
                "key_points": [
                    {"ref": "k2.1", "statement": "Water when dry", "weight": 5.0},
                    {"ref": "k2.2", "statement": "Empty the saucer", "weight": 4.0},
                ],
            },
        ]
    }


def _echo_paragraphs(call) -> dict:
    """What the Stitcher or the Humanizer was sent, with each body paragraph unchanged."""
    block = re.search(r"<work_material>\n(.*?)\n</work_material>", call.last_user_message, re.S)
    work = json.loads(block.group(1))
    paragraphs = []
    for item in work["paragraphs"]:
        if item["kind"] != "body":
            continue
        text = item["text"] if "text" in item else " ".join(item["sentences"])
        paragraphs.append({"id": item["id"], "text": text})
    return {"paragraphs": paragraphs}


REDRAFT = "Tip the saucer out once the pot has drained."


def piece_writer(draft: str = DRAFT, outline=None, redraft: str = REDRAFT, **options) -> FakeWriter:
    """A FakeWriter that plays every writing job for the made-up piece.

    ``outline`` is the outline reply, or a list of them to give in turn (the last one repeats).
    ``redraft`` is the paragraph it writes when asked to convey a missing key point.
    """
    outlines = list(outline) if isinstance(outline, list) else [outline or outline_reply()]

    def respond(call):
        if call.json_schema == COMPLETE_BRIEF_SCHEMA:
            return COMPLETION
        if call.json_schema == OUTLINE_SCHEMA:
            return outlines.pop(0) if len(outlines) > 1 else outlines[0]
        if call.json_schema == PARAGRAPHS_SCHEMA:
            return _echo_paragraphs(call)
        if "<surrounding_text>" in call.last_user_message:
            return redraft
        return draft

    return FakeWriter(default=respond, **options)


def _sentence_of(request) -> str:
    return request.context.rstrip().splitlines()[-1]


def score(request) -> dict:
    """Answers for one scoring request, by what its sentence or its pair of texts says."""
    answers = {}
    noise = "filler" in _sentence_of(request)
    for question in request.questions:
        if question.id == "disjointedness":
            answers[question.id] = 3
        elif question.id == "gain":
            answers[question.id] = 0 if noise else 3
        elif question.id == "reason":
            answers[question.id] = "irrelevant"
        elif question.id == "repeats":
            answers[question.id] = question.options[-1]
        elif question.id == "conveyed":  # the second look: the section does not convey it
            answers[question.id] = False
        elif question.id == "carrier":
            answers[question.id] = question.options[-1]  # "none"
        else:  # does the sentence convey key point n?
            answers[question.id] = not noise
    return answers


def scoring_model(default=score, **options) -> FakeScoringModel:
    return FakeScoringModel(default=default, **options)


def components(writer=None, scoring=None, parameters: Parameters | None = None) -> Components:
    return Components.assemble(
        {"primary": writer if writer is not None else piece_writer()},
        scoring if scoring is not None else scoring_model(),
        parameters,
    )


def factory(writer=None, scoring=None, parameters: Parameters | None = None, built=None):
    """A ``components_factory`` for a Session. ``built`` collects what it builds."""

    def build(settings, cache_path):
        made = components(writer, scoring, parameters)
        if built is not None:
            built.append((made, cache_path))
        return made

    return build
