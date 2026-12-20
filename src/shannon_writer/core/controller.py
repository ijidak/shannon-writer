"""The Controller: runs a piece of writing from brief to final text and keeps the record.

Specification: Algorithm 1 (Section 5), loop control (Section 5.5), the states of Figure 3
(Section 4.6), the messages of Section 6 and the faults of Table 5 (Section 8). Requirements GL-1
to GL-4 and LP-1 to LP-3.

The Controller is deterministic (GL-2). It calls no model itself: it is handed its components,
each behind an interface of ``shannon_writer.core.interfaces``, and decides only what to call
next, whether an answer is usable, and when to stop. The same components giving the same answers
always produce the same run and the same record, byte for byte: nothing in the record depends on
the clock, the folder's name or the order of a set.

A run::

    controller = Controller(planner=..., drafter=..., measurer=..., finalizer=...,
                            parameters=Parameters())
    result = controller.run(brief, record_dir, progress=print_event, should_cancel=event.is_set)
    result.outcome      # Converged, Bounded, Partial or Rejected (GL-4)
    result.text         # the final text, or None when Rejected
    result.report       # the Report (FD-5), also saved as report.json

What a run does:

1. **Plan.** ``Planner.plan``. A ``PlanningFault`` that names missing answers ends the run as
   Rejected. Any other ``PlanningFault``, or an outline that fails ``Outline.problems()`` or the
   optional ``outline_check``, is re-planned with one line per failure as feedback, at most
   ``r_max`` times, then Rejected.
2. **Draft.** ``Drafter.draft`` then ``Segmenter.segment``. A ``HeadingFault`` is fed back and
   the draft asked for again, at most ``r_max`` times, then Rejected.
3. **The edit loop**, Algorithm 1: measure; if key points are missing, redraft them into their
   sections and measure again; stop if stable; stop at ``k_max`` reshuffles; otherwise ask for
   the pair table, reshuffle, and stop if nothing changed or the structure was seen before.
   When a key point is still missing and no redraft is left (or the redraft gave no text), the
   run is marked to end as Partial and the loop carries on as if nothing were missing, so the
   text delivered is still pruned and ordered (ADR 0016).
4. **Finalize.** The injected ``finalizer`` turns the edited structure into the final text.

Every score is checked before it is used (GL-3, IF-1). A reshuffle is all-or-nothing (IF-2): if
anything about it fails, the structure before it stays in force. The final text is always built
from a structure that has a valid measurement of its own (GL-1), so a run whose first measurement
cannot be obtained is Rejected. ADR 0012 records these choices.

The record folder (all JSON, ``RunRecord.load`` reads it back):

- ``run.json``: the journal. Status, the states entered, why the loop stopped, every planning and
  drafting attempt, every redraft with the text and identifiers it added, every abandoned step,
  and under ``carried_on`` every pass the loop went on from with key points still missing.
- ``brief.json``, ``parameters.json``, ``outline.json``.
- ``passes/pass-001.json`` ...: one ``PassRecord`` per measurement of the loop.
- ``final.json``: the final text, its own measurement (FD-4) and the finalizer's notes.
- ``report.json``: the ``Report``.

Replay (GL-2): for a pass with a pair table, ``reshuffle(record.structure, record.measurement,
record.pair_table, parameters)`` gives a structure equal, once ``without_scores()`` is applied to
both, to the next pass's structure, unless the journal lists a redraft after that pass, in which
case the redraft's paragraphs come after it.

A run may be told to keep the last paragraph of the draft in last place:
``controller.run(..., fix_last_paragraph=True)`` (ADR 0023). The paragraph is then marked
``fixed`` in every structure of the run, the Restructurer leaves it where it is, a redraft for
its section goes in before it, and ``run.json`` names it under ``fixed_paragraph``. A run that
is not told so writes the record it always wrote: no such key, and no mark.
"""

from __future__ import annotations

import json
import math
import os
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, NamedTuple, Protocol

from shannon_writer.core.brief import Brief
from shannon_writer.core.errors import (
    Fault,
    HeadingFault,
    PlanningFault,
    ScoringFault,
    WritingFault,
)
from shannon_writer.core.interfaces import Drafter, Measurer, Planner, Restructurer, Segmenter
from shannon_writer.core.measurement import Measurement, PairTable
from shannon_writer.core.outline import KeyPoint, Outline, Plan
from shannon_writer.core.parameters import Parameters
from shannon_writer.core.record import Operation, OperationKind, Outcome, PassRecord, Report
from shannon_writer.core.restructurer import DefaultRestructurer
from shannon_writer.core.segmenter import MarkdownSegmenter
from shannon_writer.core.structure import ParagraphKind, Sentence, Structure, UtilityScore

__all__ = [
    "Controller",
    "FinalDraft",
    "Finalizer",
    "Progress",
    "ProgressKind",
    "RunRecord",
    "RunResult",
    "State",
    "StopReason",
    "best_seen",
    "describe_pass",
    "is_stable",
    "operation_counts",
    "run",
]

RECORD_FORMAT = 1
"""The version of the record folder's layout, written to ``run.json``."""

TOLERANCE = 1e-9
"""Slack on the stability test, so a change exactly on its tolerance counts as within it."""

OUTLINED_TYPE = "outlined"
"""The writing type ``run.json`` records when it names none: the base flow (WT-3)."""

RUN_FILE = "run.json"
BRIEF_FILE = "brief.json"
PARAMETERS_FILE = "parameters.json"
OUTLINE_FILE = "outline.json"
PASSES_DIR = "passes"
FINAL_FILE = "final.json"
REPORT_FILE = "report.json"

_MARKER = "SHANNONREDRAFTGOESHERE"
"""Stands where redrafted text will go while the Segmenter's own Markdown is built around it."""


def pass_file(number: int) -> str:
    """The path of a pass record inside the record folder: ``passes/pass-001.json``."""
    return f"{PASSES_DIR}/pass-{number:03d}.json"


# ====================================================================== what a caller sees


class State(StrEnum):
    """The states of a run (Figure 3). ``DELIVERED`` and ``REJECTED`` are the end states."""

    PLANNING = "Planning"
    DRAFTING = "Drafting"
    MEASURING = "Measuring"
    RESHUFFLING = "Reshuffling"
    FINALIZING = "Finalizing"
    DELIVERED = "Delivered"
    REJECTED = "Rejected"


class StopReason(StrEnum):
    """Why a run stopped. Each maps to one outcome; see ``OUTCOME_OF``."""

    STABLE = "stable"
    """The measurement was stable relative to the previous one (Equation 4, LP-1)."""
    UNCHANGED = "unchanged"
    """A reshuffle changed nothing."""
    K_MAX = "k_max"
    """``k_max`` reshuffles had been made and the work was not stable (LP-2)."""
    CYCLE = "cycle"
    """A reshuffle returned a structure seen earlier in the run (LP-3)."""
    KEY_POINTS_MISSING = "key_points_missing"
    """Not given to a run any more (ADR 0016): a key point that is still missing with no redraft
    left marks the run Partial, and the loop carries on to one of the other stops. Kept so that
    a record written before that change can still be read."""
    SCORING_FAULT = "scoring_fault"
    """A measurement or a pair table could not be obtained after the retries."""
    RESHUFFLE_FAULT = "reshuffle_fault"
    """The Restructurer failed or returned a structure that broke a rule."""
    CANCELLED = "cancelled"
    """The caller asked the run to stop."""
    BRIEF_INCOMPLETE = "brief_incomplete"
    """The brief lacks the overall thought or the reader's goal and it could not be derived."""
    OUTLINE_REJECTED = "outline_rejected"
    """The outline still failed its checks after ``r_max`` re-plans."""
    PLANNING_FAULT = "planning_fault"
    """The Planner produced nothing usable."""
    DRAFT_REJECTED = "draft_rejected"
    """The draft's headings still did not match the outline after ``r_max`` redrafts."""
    DRAFTING_FAULT = "drafting_fault"
    """The Drafter produced no text."""


OUTCOME_OF: dict[StopReason, Outcome] = {
    StopReason.STABLE: Outcome.CONVERGED,
    StopReason.UNCHANGED: Outcome.CONVERGED,
    StopReason.K_MAX: Outcome.BOUNDED,
    StopReason.CYCLE: Outcome.BOUNDED,
    StopReason.KEY_POINTS_MISSING: Outcome.PARTIAL,
    StopReason.SCORING_FAULT: Outcome.PARTIAL,
    StopReason.RESHUFFLE_FAULT: Outcome.PARTIAL,
    StopReason.CANCELLED: Outcome.PARTIAL,
    StopReason.BRIEF_INCOMPLETE: Outcome.REJECTED,
    StopReason.OUTLINE_REJECTED: Outcome.REJECTED,
    StopReason.PLANNING_FAULT: Outcome.REJECTED,
    StopReason.DRAFT_REJECTED: Outcome.REJECTED,
    StopReason.DRAFTING_FAULT: Outcome.REJECTED,
}
"""The outcome each stop gives when a text can be delivered. A run that has no measured
structure to deliver is Rejected whatever the reason, and a run whose final draft could not be
written, that was cancelled, or that carried on with a key point missing (ADR 0016), is Partial
at best."""


class ProgressKind(StrEnum):
    """What a progress event reports."""

    STATE = "state"
    """The run entered ``Progress.state``."""
    NOTE = "note"
    """Something worth a line: a retry, a re-plan, a redraft."""
    PASS = "pass"
    """A pass of the edit loop ended; ``Progress.record`` is its pass record."""
    OUTCOME = "outcome"
    """The run ended; ``Progress.outcome`` is set."""


@dataclass(frozen=True)
class Progress:
    """One event sent to the progress callback, in the order things happen."""

    kind: ProgressKind
    state: State
    message: str
    """One plain line a screen can print as it is."""
    record: PassRecord | None = None
    outcome: Outcome | None = None


class FinalDraft(NamedTuple):
    """What a finalizer returns."""

    text: str
    """The final text, as Markdown."""
    measurement: Measurement | None = None
    """The measurement of the final text (FD-4), when it was measured."""
    notes: tuple[str, ...] = ()
    """Lines for the report, such as that the stitched text was delivered (FD-4)."""


class Finalizer(Protocol):
    """Final draft mode (Section 5.6) as one callable: stitch, humanize, check, fall back.

    ``shannon_writer.modes.finalize.Finalizer`` is one; any function of the same shape will do.
    The answer may be a ``FinalDraft`` (this module's or that one's), any object with ``text``,
    ``measurement`` and ``notes``, a ``(text, measurement, notes)`` tuple, or the text alone. It
    raises a ``Fault`` if it cannot deliver any text; the Controller then delivers the edited
    structure as the Segmenter renders it and marks the run Partial.
    """

    def __call__(
        self, structure: Structure, measurement: Measurement, brief: Brief, outline: Outline
    ) -> Any:
        """Turn the edited, measured structure into the final text."""
        ...


@dataclass(frozen=True)
class RunResult:
    """What ``Controller.run`` returns."""

    outcome: Outcome
    stop: StopReason
    text: str | None
    """The final text. ``None`` exactly when the outcome is Rejected."""
    report: Report
    record_dir: Path
    brief: Brief
    """The brief the run used: the completed brief once planning succeeded."""
    outline: Outline | None
    cancelled: bool = False
    final_measurement: Measurement | None = None
    """The measurement of the final text, when the finalizer made one (FD-4)."""


# ====================================================================== loop control


def is_stable(previous: Measurement, current: Measurement, parameters: Parameters) -> bool:
    """Equation 4: ``current`` is stable relative to ``previous``.

    Mean disjointedness has moved by at most ``eps_d``, signal smoothness by at most
    ``eps_gamma``, and ``current`` has at most ``nu_max`` noise sentences. A change within
    ``TOLERANCE`` of its limit counts as on it.
    """
    moved_d = abs(current.mean_disjointedness - previous.mean_disjointedness)
    moved_gamma = abs(current.signal_smoothness - previous.signal_smoothness)
    return (
        moved_d <= parameters.eps_d + TOLERANCE
        and moved_gamma <= parameters.eps_gamma + TOLERANCE
        and current.noise_count <= parameters.nu_max
    )


def best_seen(seen: Sequence[tuple[int, Measurement]]) -> tuple[int, Measurement]:
    """The best structure seen (Section 5.5): least noise, then lowest mean disjointedness, then
    lowest signal smoothness. ``seen`` is ``(pass number, measurement)`` in the order seen, and
    the earliest wins a tie on all three."""
    return min(
        seen,
        key=lambda item: (
            item[1].noise_count,
            item[1].mean_disjointedness,
            item[1].signal_smoothness,
        ),
    )


def operation_counts(operations: Iterable[Operation]) -> dict[str, int]:
    """How many operations of each kind, in the order move, remove, split, merge."""
    counts = {kind.value: 0 for kind in OperationKind}
    for operation in operations:
        counts[operation.kind.value] += 1
    return counts


def describe_pass(record: PassRecord) -> str:
    """One line about a pass: its statistics and what its reshuffle did."""
    m = record.measurement
    line = (
        f"Pass {record.number}: mean disjointedness {m.mean_disjointedness:.2f}, "
        f"signal smoothness {m.signal_smoothness:.2f}, {m.noise_count} noise sentence(s)"
    )
    if m.missing_key_points:
        line += f", {len(m.missing_key_points)} key point(s) missing"
    if record.pair_table is None:
        return line + "; no reshuffle"
    counts = operation_counts(record.operations)
    return line + (
        f"; moved {counts['move']}, removed {counts['remove']}, "
        f"split {counts['split']}, merged {counts['merge']}"
    )


# ====================================================================== the Controller


class Controller:
    """Runs the modes in order, validates, decides when to stop, and keeps the record.

    Components (each may be a fake):

    - ``planner``, ``drafter``, ``measurer``: the interfaces of ``core.interfaces``.
    - ``segmenter``, ``restructurer``: default to the real ``MarkdownSegmenter`` and
      ``DefaultRestructurer``. If the restructurer offers ``reshuffle_in_detail`` it is used and
      its notes go into the pass record.
    - ``finalizer``: a ``Finalizer``: any callable ``(structure, measurement, brief, outline)``,
      such as ``shannon_writer.modes.finalize.Finalizer``.

    Options:

    - ``parameters``: Table 2. ``k_max``, ``r_max``, ``t_max``, ``eps_d``, ``eps_gamma`` and
      ``nu_max`` are the ones the Controller itself reads.
    - ``outline_check``: ``(outline, parameters) -> lines``, one line per failed check (PL-5,
      PL-6). ``Outline.problems()`` (PL-4) is always checked. Leave it out when the Planner
      checks its own outline and raises ``PlanningFault``.
    - ``scoring_retries``: how many times a failed ``measure`` or ``pair_table`` call is made
      again. ``None`` means ``parameters.t_max`` (Table 5). Give 0 when the Measurer already
      retries each request ``t_max`` times, as ``modes.measure.ModelMeasurer`` does through the
      scoring model, so that no request is tried more often than IF-4 allows.
    - ``usage``: called once at the end; the whole numbers it returns (a mapping, or an object
      with ``to_dict``) are added to ``Report.counts``, for request and token totals that only
      the model clients know.

    A Planner whose ``plan`` already re-plans ``r_max`` times before raising still works, but a
    hopeless outline is then tried ``(r_max + 1) ** 2`` times; build such a Planner with
    ``r_max = 0``. One Controller can run many pieces; it keeps nothing between runs.
    """

    writing_type: str = OUTLINED_TYPE
    """The writing type ``run.json`` records as ``type`` (WT-1, ADR 0021)."""

    def __init__(
        self,
        *,
        planner: Planner,
        drafter: Drafter,
        measurer: Measurer,
        finalizer: Finalizer,
        segmenter: Segmenter | None = None,
        restructurer: Restructurer | None = None,
        parameters: Parameters | None = None,
        outline_check: Callable[[Outline, Parameters], Sequence[str]] | None = None,
        scoring_retries: int | None = None,
        usage: Callable[[], Any] | None = None,
    ) -> None:
        self.planner = planner
        self.drafter = drafter
        self.measurer = measurer
        self.finalizer = finalizer
        self.segmenter = segmenter if segmenter is not None else MarkdownSegmenter()
        self.restructurer = restructurer if restructurer is not None else DefaultRestructurer()
        self.parameters = parameters if parameters is not None else Parameters()
        problems = self.parameters.problems()
        if problems:
            raise ValueError("the parameters are out of range: " + "; ".join(problems))
        self.outline_check = outline_check
        self.scoring_retries = self.parameters.t_max if scoring_retries is None else scoring_retries
        if self.scoring_retries < 0:
            raise ValueError("scoring_retries must not be negative")
        self.usage = usage

    def run(
        self,
        brief: Brief,
        record_dir: str | Path,
        *,
        plan: Plan | None = None,
        draft: str | None = None,
        fix_last_paragraph: bool = False,
        progress: Callable[[Progress], None] | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> RunResult:
        """Run one piece from ``brief`` to its final text and write the record to ``record_dir``.

        ``plan`` is a plan already made (and approved); it takes the place of the first call to
        the Planner and is checked like any other. ``draft`` is a draft already written; it takes
        the place of the first call to the Drafter. ``progress`` gets a ``Progress`` for every
        state change, every pass and the outcome. ``should_cancel`` is asked between steps; once
        it returns true no further component is called, the record is completed, and the result
        is Partial with the edited structure as it stood (rendered by the Segmenter), or Rejected
        if nothing had been measured yet.

        ``fix_last_paragraph`` keeps the last paragraph of the draft (a conclusion, say) the last
        paragraph of the work through the whole edit loop: it is never moved, divided or merged,
        though noise sentences may still be removed from it (ADR 0023). ``run.json`` then names
        it under ``fixed_paragraph``. A draft that ends with a heading has no such paragraph;
        that is a fault, fed back to the Drafter like a heading fault. Left false, the run and
        its record are what they have always been.

        Raises ``FileExistsError`` if ``record_dir`` already holds a run. An exception that is
        not a ``Fault`` passes through, after ``run.json`` is marked failed.
        """
        folder = Path(record_dir)
        if (folder / RUN_FILE).exists():
            raise FileExistsError(f"{folder} already holds the record of a run")
        run = _Run(self, brief, folder, plan, draft, progress, should_cancel, fix_last_paragraph)
        return run.execute()


def run(
    brief: Brief,
    record_dir: str | Path,
    *,
    planner: Planner,
    drafter: Drafter,
    measurer: Measurer,
    finalizer: Finalizer,
    segmenter: Segmenter | None = None,
    restructurer: Restructurer | None = None,
    parameters: Parameters | None = None,
    outline_check: Callable[[Outline, Parameters], Sequence[str]] | None = None,
    scoring_retries: int | None = None,
    usage: Callable[[], Any] | None = None,
    plan: Plan | None = None,
    draft: str | None = None,
    fix_last_paragraph: bool = False,
    progress: Callable[[Progress], None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
) -> RunResult:
    """Build a ``Controller`` from the components and run one piece. See ``Controller``."""
    controller = Controller(
        planner=planner,
        drafter=drafter,
        measurer=measurer,
        finalizer=finalizer,
        segmenter=segmenter,
        restructurer=restructurer,
        parameters=parameters,
        outline_check=outline_check,
        scoring_retries=scoring_retries,
        usage=usage,
    )
    return controller.run(
        brief,
        record_dir,
        plan=plan,
        draft=draft,
        fix_last_paragraph=fix_last_paragraph,
        progress=progress,
        should_cancel=should_cancel,
    )


# ====================================================================== one run


class _Stop(Exception):
    """The run has reached its end; carries why, and a line for the report."""

    def __init__(self, reason: StopReason, note: str) -> None:
        super().__init__(note)
        self.reason = reason
        self.note = note


class _Cancelled(Exception):
    """The caller asked the run to stop."""


class _ReshuffleFault(Exception):
    """A reshuffle failed or returned something unusable; the structure before it stands."""


_COUNTS = (
    "plan_calls",
    "draft_calls",
    "redrafts",
    "redraft_calls",
    "passes",
    "measure_calls",
    "measurements",
    "pair_table_calls",
    "pair_tables",
    "reshuffles",
    "sentence_scores",
    "paragraph_scores",
    "pair_scores",
    "scoring_retries",
)
"""The totals the Controller keeps itself, in the order they appear in ``Report.counts``.

``sentence_scores`` and ``paragraph_scores`` count the scores of the valid measurements (one per
sentence, one per paragraph after the title), and ``pair_scores`` the entries of the valid pair
tables: the requests Algorithm 2 and the reorder step make, before any cache or retry."""


class _Run:
    """The state of one run. Made by ``Controller.run`` and used once."""

    def __init__(
        self,
        controller: Controller,
        brief: Brief,
        folder: Path,
        plan: Plan | None,
        draft: str | None,
        progress: Callable[[Progress], None] | None,
        should_cancel: Callable[[], bool] | None,
        fix_last_paragraph: bool = False,
    ) -> None:
        self.c = controller
        self.p = controller.parameters
        self.brief = brief
        self.outline: Outline | None = None
        self.folder = folder
        self.given_plan = plan
        self.given_draft = draft
        self.progress = progress
        self.should_cancel = should_cancel
        self.fix_last_paragraph = fix_last_paragraph

        self.state = State.PLANNING
        self.passes: list[PassRecord] = []
        self.notes: list[str] = []
        self.counts: dict[str, int] = dict.fromkeys(_COUNTS, 0)
        self.latest: tuple[int, Measurement] | None = None  # the last valid measurement
        self.final: tuple[int, Measurement] | None = None  # what the final text is built from
        self.stop: StopReason | None = None
        self.cancelled = False
        self.final_draft: FinalDraft | None = None
        self.used_sentences: set[str] = set()
        self.used_paragraphs: set[str] = set()
        self.journal: dict[str, Any] = {
            "format": RECORD_FORMAT,
            "type": controller.writing_type,
            "status": "running",
            "state": self.state.value,
            "states": [],
            "outcome": None,
            "stop": None,
            "reshuffles": 0,
            "planning": [],
            "drafting": [],
            "redrafts": [],
            "abandoned": [],
            "carried_on": [],
            "seen": [],
            "final": None,
        }

    # ------------------------------------------------------------------ the run

    def execute(self) -> RunResult:
        self._open()
        try:
            try:
                self._plan()
                self._edit(self._draft())
            except _Stop as stop:
                self.stop = stop.reason
                self.notes.append(stop.note)
            except _Cancelled:
                self._cancel()
            if not self.cancelled and self.final is not None:
                try:
                    self._finalize()
                except _Cancelled:
                    self._cancel()
            return self._close()
        except BaseException as error:
            self.journal["status"] = "failed"
            self.journal["error"] = type(error).__name__
            try:
                self._write_journal()
            except OSError:
                pass
            raise

    def _open(self) -> None:
        (self.folder / PASSES_DIR).mkdir(parents=True, exist_ok=True)
        self._write(BRIEF_FILE, self.brief.to_dict())
        self._write(PARAMETERS_FILE, self.p.to_dict())
        self._enter(State.PLANNING)

    # ------------------------------------------------------------------ plan

    def _plan(self) -> None:
        """Get an outline that passes its checks, re-planning at most ``r_max`` times."""
        brief, feedback = self.brief, ()
        plan = self.given_plan
        for attempt in range(1, self.p.r_max + 2):
            self._check_cancel()
            faults: tuple[str, ...] = ()
            outline: Outline | None = None
            source = "given"
            if plan is None:
                source = "planner"
                self.counts["plan_calls"] += 1
                try:
                    plan = self.c.planner.plan(brief, feedback)
                except PlanningFault as fault:
                    if fault.missing:
                        self._log_plan(attempt, source, feedback, (str(fault),), None)
                        raise _Stop(
                            StopReason.BRIEF_INCOMPLETE,
                            f"The brief lacks {' and '.join(fault.missing)}, and it could not "
                            f"be derived ({fault}).",
                        ) from None
                    faults = _lines(getattr(fault, "faults", ()), fault)
                    failed = getattr(fault, "plan", None)
                    if isinstance(failed, Plan):
                        brief, outline = failed.brief, failed.outline
                except Fault as fault:
                    self._log_plan(attempt, source, feedback, (str(fault),), None)
                    raise _Stop(
                        StopReason.PLANNING_FAULT, f"The Planner gave no plan ({fault})."
                    ) from None
            if plan is not None:
                faults = self._outline_faults(plan)
                if isinstance(plan, Plan):
                    brief, outline = plan.brief, plan.outline
            self._log_plan(attempt, source, feedback, faults, outline)
            if not faults:
                assert plan is not None
                self.brief, self.outline = plan.brief, plan.outline
                self._write(BRIEF_FILE, self.brief.to_dict())
                self._write(OUTLINE_FILE, self.outline.to_dict())
                return
            if attempt > self.p.r_max:
                raise _Stop(
                    StopReason.OUTLINE_REJECTED,
                    f"The outline still failed its checks after {self.p.r_max} re-plan(s): "
                    f"{' '.join(faults)}",
                )
            self._note(f"The outline failed {len(faults)} check(s); re-planning.")
            feedback, plan = faults, None
        raise AssertionError("unreachable")  # pragma: no cover

    def _outline_faults(self, plan: Any) -> tuple[str, ...]:
        if not isinstance(plan, Plan):
            return ("the Planner did not return a plan",)
        found = list(plan.outline.problems())
        if self.c.outline_check is not None:
            found += [str(line) for line in self.c.outline_check(plan.outline, self.p)]
        return tuple(dict.fromkeys(found))

    def _log_plan(
        self,
        attempt: int,
        source: str,
        feedback: Sequence[str],
        faults: Sequence[str],
        outline: Outline | None,
    ) -> None:
        self.journal["planning"].append(
            {
                "attempt": attempt,
                "source": source,
                "feedback": list(feedback),
                "faults": list(faults),
                # The accepted outline is outline.json; a rejected one is kept here.
                "outline": None if outline is None or not faults else outline.to_dict(),
            }
        )
        self._write_journal()

    # ------------------------------------------------------------------ draft

    def _draft(self) -> Structure:
        """Get a draft whose title and headings are the outline's (Invariant 3)."""
        assert self.outline is not None
        self._enter(State.DRAFTING)
        feedback: tuple[str, ...] = ()
        text = self.given_draft
        for attempt in range(1, self.p.r_max + 2):
            self._check_cancel()
            source = "given"
            if text is None:
                source = "drafter"
                self.counts["draft_calls"] += 1
                try:
                    text = self.c.drafter.draft(self.outline, self.brief, feedback)
                except Fault as fault:
                    self._log_draft(attempt, source, feedback, None, (str(fault),))
                    raise _Stop(
                        StopReason.DRAFTING_FAULT, f"The Drafter gave no draft ({fault})."
                    ) from None
            structure: Structure | None = None
            try:
                if not isinstance(text, str):
                    raise HeadingFault(("the Drafter did not return text",))
                structure = self.c.segmenter.segment(text, self.outline)
                faults = tuple(structure.check_invariants(self.outline))
                if not faults and not structure.body_paragraphs:
                    faults = ("the draft has a title and headings but no body text",)
                if not faults and self.fix_last_paragraph:
                    structure, faults = self._fix_last_paragraph(structure)
            except HeadingFault as fault:
                faults = _lines(fault.faults, fault)
            self._log_draft(attempt, source, feedback, text, faults)
            if not faults:
                assert structure is not None
                self._remember_ids(structure)
                return structure.without_scores()
            if attempt > self.p.r_max:
                raise _Stop(
                    StopReason.DRAFT_REJECTED,
                    f"The draft still did not match the outline after {self.p.r_max} "
                    f"redraft(s): {'; '.join(faults)}",
                )
            self._note(f"The draft has {len(faults)} heading fault(s); drafting again.")
            feedback, text = faults, None
        raise AssertionError("unreachable")  # pragma: no cover

    def _fix_last_paragraph(self, structure: Structure) -> tuple[Structure, tuple[str, ...]]:
        """Mark the draft's last paragraph as fixed in last place and name it in the journal
        (ADR 0023). A draft that ends with a heading has no such paragraph: that is a fault."""
        if not structure.paragraphs[-1].is_body:
            return structure, (
                "the draft ends with a heading; its last paragraph must be body text, because "
                "that paragraph is kept in last place",
            )
        fixed = structure.with_last_paragraph_fixed()
        self.journal["fixed_paragraph"] = fixed.paragraphs[-1].id
        return fixed, ()

    def _log_draft(
        self,
        attempt: int,
        source: str,
        feedback: Sequence[str],
        text: Any,
        faults: Sequence[str],
    ) -> None:
        self.journal["drafting"].append(
            {
                "attempt": attempt,
                "source": source,
                "feedback": list(feedback),
                "text": text if isinstance(text, str) else None,
                "faults": list(faults),
            }
        )
        self._write_journal()

    # ------------------------------------------------------------------ the edit loop

    def _edit(self, structure: Structure) -> None:
        """Algorithm 1, lines 3 to 26. Always ends by raising ``_Stop``.

        One departure (ADR 0016): missing key points with no redraft left do not stop the loop.
        The run is marked Partial and the pass goes on to the stability test and the reshuffle.
        Redrafts are still bounded by ``r_max`` and reshuffles by ``k_max``, so the loop ends.
        """
        current = structure  # S: the structure to measure next, without scores
        origin = structure  # every sentence as it was drafted, for Invariants 4 and 5
        reshuffles = 0  # k
        redrafts = 0
        previous: tuple[int, Measurement] | None = None  # M_prev and the pass it came from
        seen: list[tuple[int, Measurement]] = []

        while True:
            self._check_cancel()
            self._enter(State.MEASURING)
            number = len(self.passes) + 1
            measurement = self._measure(current, number)
            self.latest = self.final = (number, measurement)
            record = PassRecord(number, measurement)
            self._save_pass(record)  # kept even if the run is cancelled before the pass ends

            missing = measurement.missing_key_points
            if missing:
                names = ", ".join(missing)
                if redrafts < self.p.r_max:
                    self._check_cancel()
                    self._enter(State.DRAFTING)
                    redrafts += 1
                    self.counts["redrafts"] = redrafts
                    work, lines, added = self._redraft(current, measurement, number, redrafts)
                    sent = f"key point(s) {names} sent for redraft ({redrafts} of {self.p.r_max})"
                    if added:
                        self._end_pass(record, (sent, *lines))
                        current = origin = work
                        continue
                    note = f"the redraft of key point(s) {names} gave no usable text"
                    record = self._carry_on(record, missing, "no_text", note, (sent, *lines))
                else:
                    note = (
                        f"key point(s) {names} have no signal sentence and no redraft is left "
                        f"({self.p.r_max} allowed in a run)"
                    )
                    record = self._carry_on(record, missing, "none_left", note)
            carried = record.notes  # what this pass has noted so far, kept in its final record

            if previous is not None and is_stable(previous[1], measurement, self.p):
                self._end_pass(record, (f"stable relative to pass {previous[0]} (Equation 4)",))
                raise self._stopped(
                    StopReason.STABLE,
                    number,
                    f"Pass {number} was stable relative to pass {previous[0]}.",
                    compared_with=previous[0],
                )
            if reshuffles >= self.p.k_max:
                self._end_pass(record, (f"not stable after {reshuffles} reshuffle(s) (LP-2)",))
                raise self._stopped(
                    StopReason.K_MAX,
                    number,
                    f"The work was not stable after {reshuffles} reshuffle(s), the most allowed.",
                    compared_with=None if previous is None else previous[0],
                )

            seen.append((number, measurement))
            self.journal["seen"].append(
                {"pass": number, "hash": measurement.structure.stable_hash()}
            )
            self._check_cancel()
            self._enter(State.RESHUFFLING)
            table = self._pair_table(measurement.structure, record)
            try:
                after, operations, lines = self._reshuffle(measurement, table, origin)
            except _ReshuffleFault as fault:
                note = f"the reshuffle was discarded and the structure before it kept: {fault}"
                self._abandon(number, "reshuffle", 1, (str(fault),))
                self._end_pass(PassRecord(number, measurement, table, (), (*carried, note)))
                raise self._stopped(
                    StopReason.RESHUFFLE_FAULT, number, f"In pass {number}, {note}."
                ) from None
            record = PassRecord(number, measurement, table, operations, (*carried, *lines))
            self._end_pass(record)

            if after.same_as(measurement.structure):
                raise self._stopped(
                    StopReason.UNCHANGED,
                    number,
                    f"The reshuffle of pass {number} changed nothing.",
                )
            repeated = next((n for n, m in seen if m.structure.same_as(after)), None)
            if repeated is not None:
                best = best_seen(seen)
                self.final = best
                raise self._stopped(
                    StopReason.CYCLE,
                    number,
                    f"The reshuffle of pass {number} returned the structure of pass "
                    f"{repeated}; the structure of pass {best[0]} is the best seen and was kept.",
                    repeats=repeated,
                )
            current = after.without_scores()
            self._remember_ids(current)
            previous = (number, measurement)
            reshuffles += 1
            self.counts["reshuffles"] = self.journal["reshuffles"] = reshuffles

    def _carry_on(
        self,
        record: PassRecord,
        missing: Sequence[str],
        why: str,
        note: str,
        before: Sequence[str] = (),
    ) -> PassRecord:
        """Mark the run Partial for key points left missing, and let the pass go on (ADR 0016).

        ``why`` is ``none_left`` (no redraft is left) or ``no_text`` (the redraft gave no usable
        text). The journal lists the pass under ``carried_on``; the report gets ``note`` once
        for each different set of missing key points. Returns the pass record with its notes.
        """
        number = record.number
        entry = {"pass": number, "key_points": list(missing), "why": why}
        listed = self.journal["carried_on"]
        if not listed or listed[-1]["key_points"] != entry["key_points"]:
            self.notes.append(
                f"In pass {number}, {note}. The edit loop carried on without them, so the text "
                "is still pruned and ordered, and the run is Partial."
            )
        listed.append(entry)
        self._write_journal()
        self._note(f"In pass {number}, {note}; carrying on, and the run will end as Partial.")
        carried = "the loop carried on with them missing; the run ends as Partial (ADR 0016)"
        return PassRecord(
            number,
            record.measurement,
            record.pair_table,
            record.operations,
            (*record.notes, *before, note, carried),
        )

    def _stopped(self, reason: StopReason, number: int, note: str, **more: Any) -> _Stop:
        self.journal["stop"] = {"reason": reason.value, "pass": number, **more}
        return _Stop(reason, note)

    # ------------------------------------------------------------------ measuring

    def _measure(self, structure: Structure, number: int) -> Measurement:
        """One valid measurement of ``structure``, or the end of the run (Table 5, scorer row)."""
        assert self.outline is not None
        outline = self.outline

        def call() -> Any:
            self.counts["measure_calls"] += 1
            return self.c.measurer.measure(structure, self.brief, outline)

        def faults(answer: Any) -> list[str]:
            return self._measurement_faults(answer, structure)

        result, problems, tries = self._scored(call, faults)
        if result is None:
            self._abandon(number, "measure", tries, problems)
            why = (
                f"The measurement of pass {number} failed after {tries} tr{_ies(tries)} "
                f"({'; '.join(problems)})."
            )
            if self.latest is None:
                kept = "Nothing had been measured, so no text is delivered (GL-1)."
            else:
                self.final = self.latest
                kept = (
                    f"The pass was abandoned and the structure of pass {self.latest[0]}, the "
                    "last one measured, was kept."
                )
            raise self._stopped(StopReason.SCORING_FAULT, number, f"{why} {kept}")
        # The statistics are recomputed here, so they are the run's parameters' and no one else's.
        measurement = Measurement.of(result.structure, outline, self.p)
        self.counts["measurements"] += 1
        self.counts["sentence_scores"] += len(measurement.structure.sentences)
        self.counts["paragraph_scores"] += len(measurement.structure.paragraphs) - 1
        return measurement

    def _measurement_faults(self, result: Any, structure: Structure) -> list[str]:
        """Every reason to reject a measurement (GL-3, IF-1, ME-5, ME-7); empty if it is valid."""
        assert self.outline is not None
        if not isinstance(result, Measurement):
            return ["the Measurer did not return a measurement"]
        scored = result.structure
        if scored.without_scores() != structure.without_scores():
            return ["the measured structure is not the structure that was given (ME-7)"]
        found: list[str] = []
        key_points = {point.id for point in self.outline.key_points}
        earlier: list[str] = []
        for sentence in scored.sentences:
            score = sentence.score
            if not isinstance(score, UtilityScore) or not _is_number(score.utility):
                found.append(f"sentence {sentence.id} has no utility score")
            else:
                found += [
                    f"sentence {sentence.id}: {line}"
                    for line in score.problems(self.outline.metric, earlier, key_points)
                ]
            earlier.append(sentence.id)
        for paragraph in scored.paragraphs:
            value = paragraph.disjointedness
            if not _is_number(value) or not 0 <= value <= 1:
                found.append(f"paragraph {paragraph.id}: disjointedness {value!r} is not in [0, 1]")
            elif paragraph.kind is ParagraphKind.TITLE and value != 1:
                found.append(f"the title's disjointedness is {value}, not 1 (ME-5)")
        return found

    def _pair_table(self, measured: Structure, record: PassRecord) -> PairTable:
        """A valid pair table for the pass, or the end of the run with its structure kept."""
        required = PairTable.required_pairs(measured)

        def call() -> Any:
            self.counts["pair_table_calls"] += 1
            return self.c.measurer.pair_table(measured, self.brief)

        def faults(table: Any) -> list[str]:
            if not isinstance(table, PairTable):
                return ["the Measurer did not return a pair table"]
            found = [f"the pair {a} -> {b} is missing" for a, b in table.missing_pairs(measured)]
            for a, b in required:
                value = table.scores.get((a, b), 0.0)
                if not _is_number(value) or not 0 <= value <= 1:
                    found.append(f"the pair {a} -> {b}: {value!r} is not in [0, 1]")
            return found

        table, problems, tries = self._scored(call, faults)
        if table is None:
            number = record.number
            self._abandon(number, "pair_table", tries, problems)
            note = (
                f"the pair table could not be scored after {tries} tr{_ies(tries)} "
                f"({'; '.join(problems)}); the pass was abandoned and its structure kept"
            )
            self._end_pass(record, (note,))
            raise self._stopped(StopReason.SCORING_FAULT, number, f"In pass {number}, {note}.")
        self.counts["pair_tables"] += 1
        self.counts["pair_scores"] += len(required)
        return PairTable({pair: float(table.scores[pair]) for pair in required})

    def _scored(
        self, call: Callable[[], Any], faults: Callable[[Any], list[str]]
    ) -> tuple[Any, list[str], int]:
        """Call a scoring step until its answer is valid, at most ``scoring_retries`` more times.

        An answer that fails its checks is treated as a failed request (IF-1). Returns the valid
        answer or ``None``, the problems of the last try, and the number of tries made.
        """
        problems: list[str] = []
        tries = self.c.scoring_retries + 1
        for attempt in range(1, tries + 1):
            if attempt > 1:
                self._check_cancel()
                self.counts["scoring_retries"] += 1
                self._note(f"A scoring step failed ({_short(problems)}); trying again.")
            try:
                result = call()
            except ScoringFault as fault:
                problems = [str(fault)]
                continue
            problems = faults(result)
            if not problems:
                return result, [], attempt
        return None, problems, tries

    def _abandon(self, number: int, step: str, tries: int, problems: Sequence[str]) -> None:
        self.journal["abandoned"].append(
            {"pass": number, "step": step, "tries": tries, "problems": list(problems)}
        )

    # ------------------------------------------------------------------ reshuffling

    def _reshuffle(
        self, measurement: Measurement, table: PairTable, origin: Structure
    ) -> tuple[Structure, tuple[Operation, ...], tuple[str, ...]]:
        """One reshuffle, checked. Raises ``_ReshuffleFault`` if any part of it fails (IF-2)."""
        before = measurement.structure
        try:
            detailed = getattr(self.c.restructurer, "reshuffle_in_detail", None)
            if callable(detailed):
                result = detailed(before, measurement, table, self.p)
                after, operations, notes = result.structure, result.operations, result.notes
            else:
                after, operations = self.c.restructurer.reshuffle(
                    before, measurement, table, self.p
                )
                notes = ()
            operations = tuple(operations)
            notes = tuple(str(note) for note in notes)
            if not isinstance(after, Structure):
                raise TypeError("the Restructurer did not return a structure")
            if not all(isinstance(operation, Operation) for operation in operations):
                raise TypeError("the Restructurer returned something that is not an operation")
            broken = after.check_invariants(self.outline, original=origin)
            if broken:
                raise ValueError("; ".join(broken))
            replayed = before
            for operation in operations:
                replayed = operation.apply(replayed)
            if replayed.without_scores() != after.without_scores():
                raise ValueError("the operations do not reproduce the structure that was returned")
        except Exception as error:  # whatever fails, the structure before the reshuffle stands
            raise _ReshuffleFault(f"{type(error).__name__}: {error}") from error
        return after, operations, notes

    # ------------------------------------------------------------------ redrafting key points

    def _redraft(
        self, current: Structure, measurement: Measurement, number: int, round_number: int
    ) -> tuple[Structure, list[str], bool]:
        """Have the missing key points written and put each new paragraph in its section.

        Returns the structure with the new paragraphs at the end of their sections (before a
        paragraph fixed in last place), one note per section, and whether anything was added. A
        section whose redraft fails is left as it was.
        """
        assert self.outline is not None
        outline = self.outline
        by_section: dict[int, list[KeyPoint]] = {}
        for point_id in measurement.missing_key_points:
            section = outline.section_of(point_id)
            point = next(p for p in outline.sections[section].key_points if p.id == point_id)
            by_section.setdefault(section, []).append(point)

        work = current
        notes: list[str] = []
        added = False
        sentence_count = paragraph_count = 0
        for section in sorted(by_section):
            points = by_section[section]
            names = ", ".join(point.id for point in points)
            entry: dict[str, Any] = {
                "round": round_number,
                "pass": number,
                "section": section,
                "key_points": [point.id for point in points],
                "text": None,
                "paragraphs": [],
                "fault": None,
            }
            self.journal["redrafts"].append(entry)
            self.counts["redraft_calls"] += 1
            try:
                text = self.c.drafter.redraft(
                    points,
                    outline.sections[section],
                    self._section_text(measurement.structure, section),
                    self.brief,
                )
                entry["text"] = text if isinstance(text, str) else None
                paragraphs = self._segment_redraft(text, section)
            except Fault as fault:
                entry["fault"] = str(fault)
                notes.append(f"the redraft of {names} for section {section} failed: {fault}")
                continue
            # The end of the section, but before a paragraph fixed in last place (ADR 0023).
            after = [p for p in work.paragraphs if p.section == section and not p.fixed][-1].id
            for texts in paragraphs:
                paragraph_count += 1
                paragraph_id = self._fresh(
                    f"r{round_number}p{paragraph_count}", self.used_paragraphs
                )
                sentences = []
                for sentence_text in texts:
                    sentence_count += 1
                    sentence_id = self._fresh(
                        f"r{round_number}s{sentence_count}", self.used_sentences
                    )
                    sentences.append(Sentence(sentence_id, sentence_text))
                work = work.insert_paragraph(after, paragraph_id, sentences)
                entry["paragraphs"].append(
                    {
                        "id": paragraph_id,
                        "after": after,
                        "sentences": [{"id": s.id, "text": s.text} for s in sentences],
                    }
                )
                after = paragraph_id
            added = True
            where = f"the end of section {section}"
            if any(p.fixed and p.section == section for p in work.paragraphs):
                where = f"section {section}, before the paragraph fixed in last place"
            notes.append(f"{len(paragraphs)} new paragraph(s) for {names} added to {where}")
        self._write_journal()
        return work, notes, added

    def _section_text(self, structure: Structure, section: int) -> str:
        """One section as it stands, as the Segmenter writes it: its anchor and body paragraphs."""
        parts = [
            (paragraph.kind, [sentence.text for sentence in structure.sentences_of(paragraph)])
            for paragraph in structure.paragraphs
            if paragraph.section == section
        ]
        return self.c.segmenter.render(Structure.from_texts(parts))

    def _segment_redraft(self, text: Any, section: int) -> list[list[str]]:
        """Cut redrafted text into paragraphs of sentences, with the run's own Segmenter.

        The text is placed under its heading in an otherwise empty copy of the work and that is
        segmented, so the new text is cut by the same rules as the draft. A heading inside the
        text is a ``HeadingFault``; text with no sentences is a ``WritingFault``.
        """
        assert self.outline is not None
        if not isinstance(text, str) or not text.strip():
            raise WritingFault("the Drafter returned no text")
        parts: list[tuple[ParagraphKind, list[str]]] = []
        for index, entry in enumerate(self.outline.sections):
            kind = ParagraphKind.TITLE if index == 0 else ParagraphKind.HEADING
            parts.append((kind, [entry.heading]))
            if index == section:
                parts.append((ParagraphKind.BODY, [_MARKER]))
        scaffold = self.c.segmenter.render(Structure.from_texts(parts))
        if scaffold.count(_MARKER) != 1:
            raise WritingFault("the Segmenter's rendering has no place for the redrafted text")
        segmented = self.c.segmenter.segment(scaffold.replace(_MARKER, text.strip()), self.outline)
        body = segmented.body_paragraphs
        if not body or any(paragraph.section != section for paragraph in body):
            raise WritingFault("the redrafted text has no paragraph for its section")
        return [[sentence.text for sentence in segmented.sentences_of(p)] for p in body]

    # ------------------------------------------------------------------ finalize

    def _finalize(self) -> None:
        """Hand the edited structure and its measurement to the finalizer (GL-1)."""
        assert self.final is not None and self.outline is not None
        self._check_cancel()
        self._enter(State.FINALIZING)
        _, measurement = self.final
        try:
            answer = self.c.finalizer(measurement.structure, measurement, self.brief, self.outline)
            self.final_draft = _read_final(answer)
        except Fault as fault:
            self.notes.append(
                f"The final draft could not be written ({fault}). The edited structure is "
                "delivered as it stands, not stitched or humanized, and the run is Partial."
            )

    def _cancel(self) -> None:
        self.cancelled = True
        if self.stop is None:
            self.stop = StopReason.CANCELLED
            self.final = self.latest
            self.journal["stop"] = {
                "reason": StopReason.CANCELLED.value,
                "pass": None if self.latest is None else self.latest[0],
            }
        self.notes.append(f"The run was cancelled during {self.state.value}.")

    def _close(self) -> RunResult:
        """Decide the outcome, write the final text, the report and the journal, and return."""
        assert self.stop is not None
        outcome = OUTCOME_OF[self.stop]
        if self.journal["carried_on"] and outcome in (Outcome.CONVERGED, Outcome.BOUNDED):
            outcome = Outcome.PARTIAL  # a key point was left missing (Table 5, ADR 0016)
        text: str | None = None
        final: Measurement | None = None
        if self.final is None:
            outcome = Outcome.REJECTED
            if self.cancelled:
                self.notes.append("Nothing had been measured, so no text is delivered (GL-1).")
        else:
            number, final = self.final
            delivered = "final"
            if self.final_draft is not None:
                text = self.final_draft.text
                self.notes += list(self.final_draft.notes)
            else:
                # Cancelled, or the finalizer failed: the measured structure, as it stands.
                text = self.c.segmenter.render(final.structure)
                delivered = "rendered"
                outcome = Outcome.PARTIAL
                if self.cancelled:
                    self.notes.append(
                        f"The text delivered is the edited structure of pass {number} as it "
                        "stood, not stitched or humanized."
                    )
            checked = None if self.final_draft is None else self.final_draft.measurement
            self.journal["final"] = {"pass": number, "delivered": delivered}
            self._write(
                FINAL_FILE,
                {
                    "pass": number,
                    "delivered": delivered,
                    "text": text,
                    "measurement": None if checked is None else checked.to_dict(),
                    "notes": [] if self.final_draft is None else list(self.final_draft.notes),
                },
            )

        self.counts["passes"] = len(self.passes)
        report = Report(outcome, final, tuple(self.passes), tuple(self.notes), self._counts())
        self._write(REPORT_FILE, report.to_dict())
        self.journal["status"] = "cancelled" if self.cancelled else "finished"
        self.journal["outcome"] = outcome.value
        self._enter(State.REJECTED if text is None else State.DELIVERED)
        self._emit(
            ProgressKind.OUTCOME,
            " ".join([f"{outcome.value.capitalize()}.", *self.notes]),
            outcome=outcome,
        )
        return RunResult(
            outcome=outcome,
            stop=self.stop,
            text=text,
            report=report,
            record_dir=self.folder,
            brief=self.brief,
            outline=self.outline,
            cancelled=self.cancelled,
            final_measurement=None if self.final_draft is None else self.final_draft.measurement,
        )

    def _counts(self) -> dict[str, int]:
        counts = dict(self.counts)
        if self.c.usage is not None:
            extra = self.c.usage()
            if not isinstance(extra, Mapping):
                extra = extra.to_dict()
            for name in sorted(extra):
                value = extra[name]
                if isinstance(value, int) and not isinstance(value, bool) and name not in counts:
                    counts[str(name)] = value
        return counts

    # ------------------------------------------------------------------ record and progress

    def _save_pass(self, record: PassRecord) -> None:
        if self.passes and self.passes[-1].number == record.number:
            self.passes[-1] = record
        else:
            self.passes.append(record)
        self._write(pass_file(record.number), record.to_dict())

    def _end_pass(self, record: PassRecord, notes: Sequence[str] = ()) -> None:
        """Write a pass record in its final form and tell the progress callback."""
        if notes:
            record = PassRecord(
                record.number,
                record.measurement,
                record.pair_table,
                record.operations,
                (*record.notes, *notes),
            )
        self._save_pass(record)
        self._write_journal()
        self._emit(ProgressKind.PASS, describe_pass(record), record=record)

    def _enter(self, state: State) -> None:
        self.state = state
        self.journal["state"] = state.value
        self.journal["states"].append(state.value)
        self._write_journal()
        self._emit(ProgressKind.STATE, state.value)

    def _note(self, message: str) -> None:
        self._emit(ProgressKind.NOTE, message)

    def _emit(
        self,
        kind: ProgressKind,
        message: str,
        record: PassRecord | None = None,
        outcome: Outcome | None = None,
    ) -> None:
        if self.progress is not None:
            self.progress(Progress(kind, self.state, message, record, outcome))

    def _check_cancel(self) -> None:
        if self.should_cancel is not None and self.should_cancel():
            raise _Cancelled

    def _remember_ids(self, structure: Structure) -> None:
        self.used_sentences.update(sentence.id for sentence in structure.sentences)
        self.used_paragraphs.update(paragraph.id for paragraph in structure.paragraphs)

    @staticmethod
    def _fresh(wanted: str, used: set[str]) -> str:
        """An identifier no structure of this run has used: ``wanted``, or ``wanted`` plus a
        letter suffix if a Segmenter happened to hand out the same name."""
        candidate, suffix = wanted, 0
        while candidate in used:
            suffix += 1
            candidate = f"{wanted}x{suffix}"
        used.add(candidate)
        return candidate

    def _write_journal(self) -> None:
        self._write(RUN_FILE, self.journal)

    def _write(self, name: str, data: Mapping[str, Any]) -> None:
        """Write one JSON file whole: to a temporary file first, then moved into place."""
        path = self.folder / name
        text = json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        temporary = path.with_name(path.name + ".tmp")
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)


# ====================================================================== small helpers


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _lines(lines: Any, fault: BaseException) -> tuple[str, ...]:
    """A fault's lines as strings, or its message when it carries none."""
    found = tuple(str(line) for line in lines or ())
    return found or (str(fault),)


def _ies(count: int) -> str:
    return "y" if count == 1 else "ies"


def _short(problems: Sequence[str], limit: int = 120) -> str:
    text = "; ".join(problems)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _read_final(answer: Any) -> FinalDraft:
    """Read whatever shape a finalizer answered in. Raises ``WritingFault`` if it has no text."""
    if isinstance(answer, str):
        text, measurement, notes = answer, None, ()
    elif isinstance(answer, tuple) and not hasattr(answer, "text"):
        padded = (*answer, None, ())
        text, measurement, notes = padded[0], padded[1], padded[2]
    else:
        text = getattr(answer, "text", None)
        measurement = getattr(answer, "measurement", None)
        notes = getattr(answer, "notes", ())
    if not isinstance(text, str) or not text.strip():
        raise WritingFault("the finalizer returned no text")
    if measurement is not None and not isinstance(measurement, Measurement):
        raise WritingFault("the finalizer's measurement is not a measurement")
    if isinstance(notes, str):
        notes = (notes,)
    return FinalDraft(text, measurement, tuple(str(note) for note in notes or ()))


# ====================================================================== reading a record back


@dataclass(frozen=True)
class RunRecord:
    """A record folder, loaded. What ``shannon check`` and the report writer start from."""

    folder: Path
    journal: dict[str, Any]
    """``run.json`` as written."""
    brief: Brief
    parameters: Parameters
    outline: Outline | None
    """``None`` when the run was Rejected before an outline was accepted."""
    passes: tuple[PassRecord, ...]
    report: Report | None
    """``None`` only for a run that was interrupted before it could end."""
    final: dict[str, Any] | None
    """``final.json`` as written (``text``, ``measurement``, ``notes``, ``pass``,
    ``delivered``), or ``None`` when no text was delivered."""

    @property
    def writing_type(self) -> str:
        """The run's writing type. A record written before types existed has none: outlined."""
        return self.journal.get("type") or OUTLINED_TYPE

    @property
    def final_text(self) -> str | None:
        return None if self.final is None else self.final["text"]

    @property
    def fixed_paragraph(self) -> str | None:
        """The identifier of the paragraph the run kept in last place (ADR 0023), or ``None``
        for a run that fixed nothing."""
        return self.journal.get("fixed_paragraph")

    @property
    def final_measurement(self) -> Measurement | None:
        """The measurement of the final text (FD-4), when the finalizer made one."""
        if self.final is None or self.final["measurement"] is None:
            return None
        return Measurement.from_dict(self.final["measurement"])

    @classmethod
    def load(cls, folder: str | Path) -> RunRecord:
        """Read the record ``Controller.run`` wrote to ``folder``."""
        folder = Path(folder)

        def read(name: str) -> Any:
            path = folder / name
            return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

        journal = read(RUN_FILE)
        if journal is None:
            raise FileNotFoundError(f"{folder} holds no run record ({RUN_FILE} is missing)")
        outline, report = read(OUTLINE_FILE), read(REPORT_FILE)
        paths = sorted((folder / PASSES_DIR).glob("pass-*.json"))
        return cls(
            folder=folder,
            journal=journal,
            brief=Brief.from_dict(read(BRIEF_FILE)),
            parameters=Parameters.from_record(read(PARAMETERS_FILE)),
            outline=None if outline is None else Outline.from_dict(outline),
            passes=tuple(PassRecord.load_json(path) for path in paths),
            report=None if report is None else Report.from_dict(report),
            final=read(FINAL_FILE),
        )
