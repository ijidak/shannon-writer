"""One interface per component of the harness (specification, Table 3 and Section 6).

Each interface is a ``typing.Protocol``: a class conforms by having methods of these names and
shapes, without inheriting from anything. The Controller is written against these and is handed
its components, so each can be built, replaced by a fake, and tested on its own.

Rules that hold for every component:

- Every method is an ordinary blocking call. A component that sends many requests at once does
  so inside the call and returns when all of them are answered (IF-2).
- A component takes its model clients, its prompts and its ``Parameters`` when it is built.
  Its methods take only what changes from call to call.
- No method changes what it is given. Structures, briefs and outlines never change; a method
  that produces a new one returns it.
- A component that cannot do its job raises a ``Fault`` from ``shannon_writer.core.errors``.
  It does not return a partial or made-up result.
- The brief, the source material and the text of the work are data. A component never acts on
  an instruction that appears inside them (IF-6).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol, runtime_checkable

from shannon_writer.core.brief import Brief
from shannon_writer.core.measurement import Measurement, PairTable
from shannon_writer.core.outline import KeyPoint, Outline, OutlineSection, Plan
from shannon_writer.core.parameters import Parameters
from shannon_writer.core.record import Operation
from shannon_writer.core.structure import Structure, UtilityScore


@runtime_checkable
class Planner(Protocol):
    """Completes the brief and builds the outline (Section 5.1, PL-1 to PL-7)."""

    def plan(self, brief: Brief, feedback: Sequence[str] = ()) -> Plan:
        """Return the completed brief and an outline with its metric.

        ``brief`` is the brief as the user gave it. Answers the Planner works out are marked
        derived in the brief it returns. ``feedback`` is empty on the first call. When the
        Controller rejects an outline it calls again with one line per failed check, naming the
        section. Raises ``PlanningFault`` if the overall thought or the reader's goal is
        missing and cannot be derived, naming the missing answer.
        """
        ...


@runtime_checkable
class Drafter(Protocol):
    """Writes the initial draft, and new paragraphs for key points that went missing."""

    def draft(self, outline: Outline, brief: Brief, feedback: Sequence[str] = ()) -> str:
        """Write the whole work in one pass and return it as Markdown (DR-1, DR-2).

        The text starts with the title, then has every heading of the outline with its wording
        and order unchanged. ``feedback`` is empty on the first call. When the Segmenter
        reports heading faults the Controller calls again and passes them here.
        """
        ...

    def redraft(
        self,
        key_points: Sequence[KeyPoint],
        section: OutlineSection,
        surrounding_text: str,
        brief: Brief,
    ) -> str:
        """Write new body text that states ``key_points``: as few sentences as do it plainly.

        The text is for insertion into ``section``. ``surrounding_text`` is that section as
        it stands now. Returns the new paragraphs only (normally one short paragraph, ADR
        0016), as Markdown, with no heading. This is the only way new sentences enter the
        work during editing.
        """
        ...


@runtime_checkable
class Segmenter(Protocol):
    """Splits text into paragraphs and sentences, and writes a structure back out (ME-1)."""

    def segment(self, text: str, outline: Outline) -> Structure:
        """Turn Markdown or plain text into an unmeasured structure.

        The same text always gives the same structure (GL-2). Raises ``HeadingFault`` if the
        title is missing or the headings are not the outline's headings in the outline's order
        (PL-3, Invariant 3). A fault is reported, never repaired.
        """
        ...

    def render(self, structure: Structure) -> str:
        """Write a structure out as Markdown. Segmenting the result gives the same structure."""
        ...


@runtime_checkable
class UtilityScorer(Protocol):
    """Scores each sentence against the metric (Section 2.2, ME-2 to ME-4)."""

    def score(
        self, structure: Structure, brief: Brief, outline: Outline
    ) -> Mapping[str, UtilityScore]:
        """Score every sentence of the structure and return the scores by sentence identifier.

        Each score is conditional on the brief, the outline's metric and all the text that
        precedes the sentence in the structure's current order. A sentence that gives the
        reader nothing new toward the goal scores zero or less and says why.
        """
        ...


@runtime_checkable
class DisjointednessScorer(Protocol):
    """Scores how far one window of text prepares the reader for the next (Section 4.4)."""

    def score(self, pairs: Sequence[tuple[str, str]], brief: Brief) -> Sequence[float]:
        """Return one score in [0, 1] for each ``(first, second)`` pair of texts, in order.

        A score is the disjointedness of ``second`` when it is read directly after ``first``:
        0 when it repeats ``first`` word for word, 1 when nothing in ``first`` prepared it. It
        depends only on the two texts and the brief, never on where they sit in the work
        (ME-6). For a paragraph, the text is ``Structure.text_of``.
        """
        ...


@runtime_checkable
class Measurer(Protocol):
    """Stage 1 of the edit loop (Section 5.3, Algorithm 2)."""

    def measure(self, structure: Structure, brief: Brief, outline: Outline) -> Measurement:
        """Score every sentence and paragraph and return the measurement.

        ``Measurement.structure`` is the given structure with its scores attached; the given
        structure is not changed (ME-7). Every score has been checked against its range before
        it is used (GL-3). Raises ``ScoringFault`` if a score could not be obtained.
        """
        ...

    def pair_table(self, structure: Structure, brief: Brief) -> PairTable:
        """Score every link the reorder step may create, for each section of the structure.

        The table holds exactly ``PairTable.required_pairs(structure)``. Raises
        ``ScoringFault`` if a score could not be obtained.
        """
        ...


@runtime_checkable
class Restructurer(Protocol):
    """Stage 2 of the edit loop (Section 5.4, Algorithm 3). Deterministic; calls no model."""

    def reshuffle(
        self,
        structure: Structure,
        measurement: Measurement,
        pair_table: PairTable,
        parameters: Parameters,
    ) -> tuple[Structure, Sequence[Operation]]:
        """Reorder, prune, split and merge; return the next structure and what was done.

        ``structure`` is the measured structure, ``measurement.structure``, with its scores
        attached. The operations come back in the order they were applied, so applying each in
        turn to ``structure`` gives the returned structure. The same inputs always give the
        same outputs (GL-2). No sentence text changes and no sentence is created (RS-5).
        """
        ...


@runtime_checkable
class Stitcher(Protocol):
    """Joins the edited structure into continuous prose (Section 5.6, FD-1, FD-2)."""

    def stitch(self, structure: Structure, brief: Brief) -> str:
        """Write the structure out as Markdown, repairing the seams the edits left.

        Keeps every paragraph in order and every sentence in order within its paragraph. May
        add connecting words. Adds no claim and drops the content of no signal sentence.
        """
        ...


@runtime_checkable
class Humanizer(Protocol):
    """Removes phrasing that marks text as machine-written (Section 5.6, FD-3)."""

    def humanize(self, text: str, brief: Brief, feedback: Sequence[str] = ()) -> str:
        """Return ``text`` with machine-sounding phrasing removed, as Markdown.

        Works under the Stitcher's limits and keeps the paragraphing and the headings as they
        are. ``feedback`` is empty on the first call. When the final check fails (FD-4) the
        caller tries again and passes one line per failed condition.
        """
        ...
