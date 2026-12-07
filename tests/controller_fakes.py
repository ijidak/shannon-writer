"""Scripted components for tests that drive the Controller. Nothing here calls a model.

Import this module from a test with ``import controller_fakes as fakes``. The Segmenter and the
Restructurer are the real ones; everything a model would do is scripted:

- ``ScriptedPlanner`` and ``ScriptedDrafter`` hand out the answers they were given, in order, and
  raise any answer that is an exception. The last answer repeats.
- ``ScriptedMeasurer`` scores by what a sentence says: a sentence containing ``filler`` is noise,
  ``(k2)`` in a sentence means it conveys key point ``k2``. Links between paragraphs come from a
  function of the paragraphs' first words. Both can be replaced per test.
- ``FakeFinalizer`` writes the structure out as Markdown and returns its measurement.

``DRAFT`` is a small piece that goes with ``outline()``: a title, two headings, four body
paragraphs and one filler sentence.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from shannon_writer.core import (
    ILLUSTRATIVE_SCALE,
    Brief,
    KeyPoint,
    MarkdownSegmenter,
    Measurement,
    Metric,
    Outline,
    OutlineSection,
    PairTable,
    Paragraph,
    Parameters,
    Plan,
    Reason,
    ScoringFault,
    Sentence,
    Structure,
    UtilityScore,
)
from shannon_writer.core.controller import FinalDraft

TITLE = "Guide"
HEADINGS = ("First", "Second")

DRAFT = """# Guide

Alpha opens the piece (k0). Alpha sets the scene.

## First

Beta makes the first point (k1). Beta filler line here.

Gamma makes the second point (k2).

## Second

Delta makes the third point (k3). Delta adds a detail.
"""

ANCHOR_SCORE = UtilityScore(1, Reason.SIGNAL)


def brief() -> Brief:
    return Brief(overall_thought="The guide is worth reading.", reader_goal="Learn the method.")


def outline(opening_weight: float = 1) -> Outline:
    """The outline ``DRAFT`` covers. It passes the planning checks (PL-4 to PL-6) as it is; an
    ``opening_weight`` of 5 puts too much of the planned utility in the opening (PL-6)."""
    opening = (KeyPoint("k0", "The promise", opening_weight),)
    return Outline(
        Metric("Shows the reader the method.", ILLUSTRATIVE_SCALE, "m1"),
        (
            OutlineSection(TITLE, "There is a method.", opening, 40),
            OutlineSection(
                HEADINGS[0],
                "The method has two parts.",
                (KeyPoint("k1", "The first point", 3), KeyPoint("k2", "The second point", 3)),
                200,
            ),
            OutlineSection(
                HEADINGS[1], "It pays off.", (KeyPoint("k3", "The third point", 3),), 100
            ),
        ),
    )


def plan(opening_weight: float = 1) -> Plan:
    return Plan(brief(), outline(opening_weight))


def _next(answers: list, calls: int):
    answer = answers[min(calls, len(answers)) - 1]
    if isinstance(answer, BaseException):
        raise answer
    return answer


class ScriptedPlanner:
    """Returns its answers in order; an answer that is an exception is raised."""

    def __init__(self, *answers) -> None:
        self.answers = list(answers) or [plan()]
        self.calls: list[tuple[Brief, tuple[str, ...]]] = []

    def plan(self, brief, feedback=()):
        self.calls.append((brief, tuple(feedback)))
        return _next(self.answers, len(self.calls))


class ScriptedDrafter:
    """Returns its drafts, then its redrafts, in order; an exception is raised."""

    def __init__(self, drafts: Sequence = (DRAFT,), redrafts: Sequence = ()) -> None:
        self.drafts = list(drafts)
        self.redrafts = list(redrafts)
        self.draft_calls: list[tuple[str, ...]] = []
        self.redraft_calls: list[tuple[tuple[str, ...], str, str]] = []

    def draft(self, outline, brief, feedback=()):
        self.draft_calls.append(tuple(feedback))
        return _next(self.drafts, len(self.draft_calls))

    def redraft(self, key_points, section, surrounding_text, brief):
        ids = tuple(point.id for point in key_points)
        self.redraft_calls.append((ids, section.heading, surrounding_text))
        return _next(self.redrafts, len(self.redraft_calls))


def name_of(structure: Structure, paragraph: Paragraph) -> str:
    """The first word of a paragraph, without punctuation: what the link tables are keyed by."""
    return structure.text_of(paragraph).split()[0].strip(".,:;!?")


def text_utility(call: int, structure: Structure, sentence: Sentence) -> UtilityScore:
    """Noise if the sentence says ``filler``; otherwise signal, naming any ``(k...)`` it holds."""
    if "filler" in sentence.text:
        return UtilityScore(-1, Reason.IRRELEVANT)
    points = tuple(re.findall(r"\((k\d+)\)", sentence.text))
    return UtilityScore(3 if points else 2, Reason.SIGNAL, key_points=points)


def links(table: dict[tuple[str, str], float] | None = None, default: float = 0.4):
    """A link function: ``table[(first word of a, first word of b)]``, or ``default``."""
    table = table or {}

    def link(call: int, structure: Structure, first: Paragraph, second: Paragraph) -> float:
        return table.get((name_of(structure, first), name_of(structure, second)), default)

    return link


class ScriptedMeasurer:
    """A Measurer whose scores come from two functions of the text.

    ``utility(call, structure, sentence)`` scores a body sentence and ``link(call, structure,
    first, second)`` a pair of paragraphs; ``call`` is the number of the ``measure`` call, counted
    from 1, and the pair table of a pass sees the same number as its measurement. The measure
    calls numbered in ``fail_measure`` raise ``ScoringFault``; those in ``spoil_measure`` return a
    utility that is not on the scale. ``fail_pairs`` and ``spoil_pairs`` do the same for
    ``pair_table`` calls, counted separately.
    """

    def __init__(
        self,
        parameters: Parameters | None = None,
        *,
        utility: Callable[[int, Structure, Sentence], UtilityScore] = text_utility,
        link: Callable[[int, Structure, Paragraph, Paragraph], float] | None = None,
        fail_measure: Sequence[int] = (),
        spoil_measure: Sequence[int] = (),
        fail_pairs: Sequence[int] = (),
        spoil_pairs: Sequence[int] = (),
    ) -> None:
        self.parameters = parameters or Parameters()
        self.utility = utility
        self.link = link or links()
        self.fail_measure = set(fail_measure)
        self.spoil_measure = set(spoil_measure)
        self.fail_pairs = set(fail_pairs)
        self.spoil_pairs = set(spoil_pairs)
        self.measure_calls = 0
        self.pair_calls = 0
        self.measured: list[Structure] = []

    def measure(self, structure, brief, outline):
        self.measure_calls += 1
        call = self.measure_calls
        self.measured.append(structure)
        if call in self.fail_measure:
            raise ScoringFault(f"the scorer did not answer (measure call {call})")
        body = {s.id for s in structure.body_sentences}
        scores = {
            s.id: self.utility(call, structure, s) if s.id in body else ANCHOR_SCORE
            for s in structure.sentences
        }
        if call in self.spoil_measure:
            scores[structure.body_sentences[0].id] = UtilityScore(7, Reason.SIGNAL)
        paragraphs = structure.paragraphs
        disjointedness = {paragraphs[0].id: 1.0}
        for before, after in zip(paragraphs, paragraphs[1:], strict=False):
            disjointedness[after.id] = self.link(call, structure, before, after)
        return Measurement.of(
            structure.with_scores(scores, disjointedness), outline, self.parameters
        )

    def pair_table(self, structure, brief):
        self.pair_calls += 1
        if self.pair_calls in self.fail_pairs:
            raise ScoringFault(f"the scorer did not answer (pair table call {self.pair_calls})")
        table = {
            (a, b): self.link(
                self.measure_calls, structure, structure.paragraph(a), structure.paragraph(b)
            )
            for a, b in PairTable.required_pairs(structure)
        }
        if self.pair_calls in self.spoil_pairs:
            table[next(iter(table))] = 1.5
        return PairTable(table)


class FakeFinalizer:
    """Final draft mode, scripted: the structure as Markdown, with its own measurement.

    ``fault`` is raised instead. ``notes`` go into the answer, as the real one's note that the
    stitched text was delivered would.
    """

    def __init__(self, *, notes: Sequence[str] = (), fault: Exception | None = None) -> None:
        self.notes = tuple(notes)
        self.fault = fault
        self.calls: list[tuple[Structure, Measurement]] = []

    def __call__(self, structure, measurement, brief, outline):
        self.calls.append((structure, measurement))
        if self.fault is not None:
            raise self.fault
        return FinalDraft(MarkdownSegmenter().render(structure), measurement, self.notes)
