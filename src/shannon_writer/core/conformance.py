"""Conformance: the checks of the specification's Table 6, made from a run record alone.

Specification, Section 9.1 and Table 6. A run conforms if its record passes every check, and
every check is made from the record folder the Controller wrote, without calling a model again.
``check_record`` loads a folder and makes them all; ``check_run`` takes a ``RunRecord`` already
loaded::

    from shannon_writer.core.conformance import check_record

    result = check_record("path/to/record-folder")
    result.conforms            # False if any check failed
    for check in result.checks:
        print(check.status, check.codes, check.title)

Each check has one of three results:

- ``pass``: the record shows the requirement held.
- ``fail``: it did not. Each ``Finding`` says where, what was expected and what was found.
- ``not applicable``: the run never reached the part the check is about (a run Rejected while
  planning has no passes to replay, a cancelled run may have no final text). The summary says
  why. It is not a failure.

The program departs from the letter of the specification in recorded places, and the checks
follow the program as built, not the letter: ties and thresholds use the Restructurer's 1e-9
tolerance, a zero median skips split and merge, a repeat is judged after reordering, large
sections only promise not to get worse (ADR 0008); a section is reordered only when its cost
falls by more than the reorder margin ``eps_r``, which is 0 for a record made before it
(ADR 0019); the stability test has a 1e-9 slack, records
which pass it compared with, and a first measurement that cannot be made is Rejected (ADR 0012);
titles and headings carry fixed scores (ADR 0010); paragraphs are blocks between blank lines
(ADR 0007); a final check that fails delivers the stitched or rendered text with a note
(ADR 0013); ``known`` is a reason (ADR 0002); a key point still missing when no redraft is left
marks the run Partial without stopping the loop (ADR 0016). ADR 0015 records how each check
reads Table 6 and what it says about runs that ended early.

The checks are made in Table 6's order, followed by one the table does not list but GL-4 and
FD-5 ask for: that the record is complete and the report agrees with the pass files.

A run that kept its last paragraph in last place (``run.json`` names it under
``fixed_paragraph``, ADR 0023) gets one more check after those, ``FIXED_PARAGRAPH_CHECK``: in
every structure of the edit loop that paragraph is the last one. The reorder and the split and
merge checks leave it out of what they expect to be moved, divided or joined. A run that fixed
nothing gets exactly the checks of ``CHECKS``.

A run whose ``run.json`` names a writing type in ``PLANNER_FREE_TYPES`` (``persuasive``) had its
outline handed over with its draft, not made by the Planner, so ``plan-spread`` (PL-5, PL-6,
requirements on the Planner) does not apply to it (ADR 0029). Every other check is the same.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path
from typing import Any

from shannon_writer.core.controller import (
    OUTCOME_OF,
    RunRecord,
    StopReason,
    best_seen,
    is_stable,
)
from shannon_writer.core.errors import HeadingFault
from shannon_writer.core.measurement import (
    Measurement,
    PairTable,
    paragraph_signals,
    signal,
    signal_thresholds,
)
from shannon_writer.core.outline import Outline
from shannon_writer.core.parameters import Parameters
from shannon_writer.core.record import Operation, OperationKind, Outcome, PassRecord
from shannon_writer.core.restructurer import (
    TOLERANCE,
    best_order,
    order_cost,
    reshuffle_in_detail,
)
from shannon_writer.core.segmenter import MarkdownSegmenter
from shannon_writer.core.structure import (
    ParagraphKind,
    Reason,
    Sentence,
    Structure,
    StructureError,
)

__all__ = [
    "CHECKS",
    "FIXED_PARAGRAPH_CHECK",
    "PLANNER_FREE_TYPES",
    "Check",
    "CheckResult",
    "Conformance",
    "Finding",
    "Status",
    "check_record",
    "check_run",
]


class Status(StrEnum):
    """The result of one check."""

    PASS = "pass"
    FAIL = "fail"
    NOT_APPLICABLE = "not applicable"


@dataclass(frozen=True)
class Finding:
    """One way the record breaks a requirement: where, what was expected, what was found."""

    where: str
    expected: str
    found: str

    def line(self) -> str:
        """One plain line: ``where: expected ...; found ...``."""
        return f"{self.where}: expected {self.expected}; found {self.found}"

    def to_dict(self) -> dict[str, str]:
        return {"where": self.where, "expected": self.expected, "found": self.found}


@dataclass(frozen=True)
class CheckResult:
    """The result of one check on one record."""

    name: str
    """A short, stable name, such as ``replay``."""
    codes: tuple[str, ...]
    """The requirement codes of the check's row in Table 6."""
    title: str
    """What the check looks at, in plain words."""
    status: Status
    summary: str
    """What was checked, or why the check does not apply."""
    findings: tuple[Finding, ...] = ()
    """Every failure found; empty unless ``status`` is ``FAIL``."""
    basis: tuple[str, ...] = ()
    """The decision records the check follows where the program departs from the letter."""

    @property
    def code_text(self) -> str:
        """The codes joined for printing: ``GL-1, DR-1``."""
        return ", ".join(self.codes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "codes": list(self.codes),
            "title": self.title,
            "status": self.status.value,
            "summary": self.summary,
            "findings": [finding.to_dict() for finding in self.findings],
            "basis": list(self.basis),
        }


@dataclass(frozen=True)
class Conformance:
    """Every check made on one record folder."""

    folder: Path
    checks: tuple[CheckResult, ...]

    @property
    def conforms(self) -> bool:
        """True when no check failed. A check that does not apply is not a failure."""
        return all(check.status is not Status.FAIL for check in self.checks)

    def counts(self) -> dict[str, int]:
        """How many checks passed, failed and did not apply."""
        counts = {status.value: 0 for status in Status}
        for check in self.checks:
            counts[check.status.value] += 1
        return counts

    def to_dict(self) -> dict[str, Any]:
        return {
            "folder": str(self.folder),
            "conforms": self.conforms,
            "counts": self.counts(),
            "checks": [check.to_dict() for check in self.checks],
        }


# ====================================================================== making the checks


@dataclass(frozen=True)
class _Verdict:
    """What a check function returns: its findings, a summary, and whether it applied."""

    findings: list[Finding]
    summary: str
    applies: bool = True


def _na(reason: str, findings: list[Finding] | None = None) -> _Verdict:
    """A check that does not apply, unless what could be checked already failed."""
    return _Verdict(findings or [], reason, applies=False)


@dataclass(frozen=True)
class Check:
    """One check: its name, its row of Table 6, and the function that makes it."""

    name: str
    codes: tuple[str, ...]
    title: str
    basis: tuple[str, ...]
    function: Callable[[_Context], _Verdict]

    def run(self, context: _Context) -> CheckResult:
        try:
            verdict = self.function(context)
        except Exception as error:  # a record so broken the check itself cannot be made
            verdict = _Verdict(
                [
                    Finding(
                        "the record",
                        "a record this check can read",
                        f"{type(error).__name__}: {error}",
                    )
                ],
                "The check could not be made.",
            )
        if verdict.findings:
            status = Status.FAIL
        elif verdict.applies:
            status = Status.PASS
        else:
            status = Status.NOT_APPLICABLE
        return CheckResult(
            self.name,
            self.codes,
            self.title,
            status,
            verdict.summary,
            tuple(verdict.findings),
            self.basis,
        )


def check_record(folder: str | Path) -> Conformance:
    """Load the record in ``folder`` and make every check.

    Raises ``FileNotFoundError`` if the folder holds no record and ``ValueError`` (or a JSON
    error) if its files cannot be read at all.
    """
    return check_run(RunRecord.load(folder))


def check_run(record: RunRecord) -> Conformance:
    """Make every check on a loaded record, in the order of ``CHECKS``.

    A record that fixed a paragraph in last place gets ``FIXED_PARAGRAPH_CHECK`` after them.
    """
    context = _Context(record)
    checks = CHECKS + (FIXED_PARAGRAPH_CHECK,) if _fixed_something(record) else CHECKS
    return Conformance(record.folder, tuple(check.run(context) for check in checks))


def _fixed_something(record: RunRecord) -> bool:
    """The run says it fixed a paragraph in last place, or one of its structures has the mark."""
    return record.journal.get("fixed_paragraph") is not None or any(
        entry.structure.fixed_paragraph is not None for entry in record.passes
    )


# ====================================================================== what the checks share


class _Context:
    """The record, with what several checks need worked out once."""

    def __init__(self, record: RunRecord) -> None:
        self.record = record
        self.journal: Mapping[str, Any] = record.journal
        self.outline: Outline | None = record.outline
        self.parameters: Parameters = record.parameters
        self.passes: tuple[PassRecord, ...] = tuple(
            sorted(record.passes, key=lambda entry: entry.number)
        )
        self.by_number: dict[int, PassRecord] = {entry.number: entry for entry in self.passes}
        self.stop: Mapping[str, Any] = self.journal.get("stop") or {}
        self.redrafts: list[Mapping[str, Any]] = list(self.journal.get("redrafts") or [])
        self.abandoned: list[Mapping[str, Any]] = list(self.journal.get("abandoned") or [])
        self._steps: dict[int, _Steps] = {}

    # ------------------------------------------------------------------ passes

    def next_pass(self, entry: PassRecord) -> PassRecord | None:
        return self.by_number.get(entry.number + 1)

    def redrafts_after(self, number: int) -> list[Mapping[str, Any]]:
        """The redraft entries made after the measurement of pass ``number``, in order."""
        return [entry for entry in self.redrafts if entry.get("pass") == number]

    def discarded(self, entry: PassRecord) -> bool:
        """The pass's reshuffle failed and was discarded (Table 5; ADR 0012, point 5)."""
        return any(
            item.get("pass") == entry.number and item.get("step") == "reshuffle"
            for item in self.abandoned
        )

    def reshuffled(self) -> list[PassRecord]:
        """The passes whose reshuffle was made and kept in the record: those with a pair table
        whose reshuffle was not discarded."""
        return [p for p in self.passes if p.pair_table is not None and not self.discarded(p)]

    def steps(self, entry: PassRecord) -> _Steps:
        """The structure after each step of the pass's reshuffle, from its recorded operations."""
        if entry.number not in self._steps:
            self._steps[entry.number] = _Steps.of(entry)
        return self._steps[entry.number]

    # ------------------------------------------------------------------ what was delivered

    @property
    def final(self) -> Mapping[str, Any] | None:
        return self.record.final

    def measurements(self) -> list[tuple[str, Measurement]]:
        """Every measurement in the record: one per pass, then the final text's (FD-4)."""
        found = [(f"pass {entry.number}", entry.measurement) for entry in self.passes]
        final = self.record.final_measurement
        if final is not None:
            found.append(("the final text's measurement (final.json)", final))
        return found

    def outcome_note(self) -> str:
        """Why the run ended, as far as the record says, for a "not applicable" summary."""
        report = self.record.report
        outcome = report.outcome.value.capitalize() if report is not None else "unfinished"
        reason = self.stop.get("reason")
        if self.journal.get("status") == "cancelled":
            reason = f"cancelled ({reason})" if reason else "cancelled"
        return f"{outcome}, {reason}" if reason else outcome


@dataclass(frozen=True)
class _Steps:
    """The structures after each step of one reshuffle, rebuilt from the recorded operations.

    Operations are applied by step (moves, removes, splits, merges), each step in the order it
    was recorded. ``error`` names the first operation that could not be applied; the structures
    from that step on are ``None``.
    """

    moved: Structure | None
    pruned: Structure | None
    divided: Structure | None
    joined: Structure | None
    error: str | None
    parents: dict[str, str] = field(default_factory=dict)

    @classmethod
    def of(cls, entry: PassRecord) -> _Steps:
        work: Structure | None = entry.structure
        states: list[Structure | None] = []
        error: str | None = None
        parents: dict[str, str] = {}
        for kind in (
            OperationKind.MOVE,
            OperationKind.REMOVE,
            OperationKind.SPLIT,
            OperationKind.MERGE,
        ):
            for operation in entry.operations:
                if operation.kind is not kind or work is None:
                    continue
                try:
                    work = operation.apply(work)
                except (StructureError, ValueError, IndexError) as fault:
                    error = f"{_describe_operation(operation)} cannot be applied: {fault}"
                    work = None
                    continue
                if kind is OperationKind.SPLIT:
                    for part in operation.created:
                        parents[part] = parents.get(operation.ids[0], operation.ids[0])
            states.append(work)
        return cls(states[0], states[1], states[2], states[3], error, parents)


def _describe_operation(operation: Operation) -> str:
    ids = " and ".join(operation.ids)
    return f"the {operation.kind.value} of {ids}"


def _num(value: float | None) -> str:
    """A number as a person reads it: 1.9, not 1.9000000000000001."""
    if value is None:
        return "nothing"
    return f"{round(value, 9):g}"


def _clean(text: str) -> str:
    return " ".join(text.split())


def _anchor_texts(structure: Structure) -> tuple[str, list[str]]:
    """The title's text and the headings' texts, whitespace collapsed."""
    title = ""
    headings: list[str] = []
    for paragraph in structure.paragraphs:
        if paragraph.kind is ParagraphKind.TITLE:
            title = _clean(structure.text_of(paragraph))
        elif paragraph.kind is ParagraphKind.HEADING:
            headings.append(_clean(structure.text_of(paragraph)))
    return title, headings


def _without_fixed(structure: Structure) -> Structure:
    """The structure with no paragraph fixed; the structure itself when none is (ADR 0023)."""
    if structure.fixed_paragraph is None:
        return structure
    return replace(
        structure, paragraphs=tuple(replace(p, fixed=False) for p in structure.paragraphs)
    )


def _body_ids(structure: Structure, section: int) -> list[str]:
    return [paragraph.id for paragraph in structure.section_body(section)]


def _layout(structure: Structure) -> list[tuple[str, str, int, tuple[tuple[str, str], ...]]]:
    """Each paragraph as (identifier, kind, section, ((sentence id, text), ...))."""
    return [
        (
            paragraph.id,
            paragraph.kind.value,
            paragraph.section,
            tuple((s.id, s.text) for s in structure.sentences_of(paragraph)),
        )
        for paragraph in structure.paragraphs
    ]


def _difference(expected: Structure, found: Structure) -> tuple[str, str]:
    """The first place two structures differ, said both ways, for a finding."""
    left, right = _layout(expected), _layout(found)
    for index, (a, b) in enumerate(zip(left, right, strict=False)):
        if a != b:
            return _show_paragraph(index, a), _show_paragraph(index, b)
    return f"{len(left)} paragraphs", f"{len(right)} paragraphs"


def _show_paragraph(index: int, entry: tuple[str, str, int, tuple[tuple[str, str], ...]]) -> str:
    pid, kind, section, sentences = entry
    ids = " ".join(sid for sid, _ in sentences)
    return f"paragraph {index} = {pid} ({kind}, section {section}, sentences {ids})"


def _scores_differ(operation: Operation, wanted: Mapping[str, float], where: str) -> list[Finding]:
    """Compare the scores an operation recorded with the ones recomputed from the record."""
    found: list[Finding] = []
    for name, value in wanted.items():
        recorded = operation.scores.get(name)
        if not _is_number(recorded) or abs(recorded - value) > TOLERANCE:
            found.append(
                Finding(
                    f"{where}, the recorded {name} of {_describe_operation(operation)}",
                    _num(value),
                    _num(recorded) if _is_number(recorded) else repr(recorded),
                )
            )
    return found


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and math.isfinite(value)


def _fresh(measurement: Measurement, outline: Outline, parameters: Parameters) -> Measurement:
    """The measurement recomputed from its scores (raises ``ValueError`` if a score is missing)."""
    return Measurement.of(measurement.structure, outline, parameters)


# ====================================================================== GL-1, DR-1


def _check_sequence(c: _Context) -> _Verdict:
    """An outline precedes the draft; a pass precedes the final text; the draft covers the
    outline's headings and key points, or a redraft does."""
    findings: list[Finding] = []
    states: list[str] = list(c.journal.get("states") or [])
    planning = list(c.journal.get("planning") or [])
    drafting = list(c.journal.get("drafting") or [])

    if not states or states[0] != "Planning":
        findings.append(
            Finding("run.json states", "the run to start in Planning", ", ".join(states[:3]))
        )
    if "Drafting" in states:
        first_draft = states.index("Drafting")
        if "Planning" not in states[:first_draft]:
            findings.append(
                Finding(
                    "run.json states",
                    "Planning before the first Drafting",
                    ", ".join(states[: first_draft + 1]),
                )
            )
    if drafting:
        if c.outline is None:
            findings.append(
                Finding("outline.json", "an accepted outline before drafting", "no outline")
            )
        if not any(not attempt.get("faults") for attempt in planning):
            findings.append(
                Finding(
                    "run.json planning",
                    "a planning attempt that passed its checks before drafting",
                    "none",
                )
            )
        if "Drafting" not in states:
            findings.append(Finding("run.json states", "a Drafting state", "none"))
    if c.passes:
        if "Measuring" not in states or (
            "Drafting" in states and states.index("Measuring") < states.index("Drafting")
        ):
            findings.append(
                Finding("run.json states", "Drafting before the first Measuring", "otherwise")
            )
        if not any(not attempt.get("faults") for attempt in drafting):
            findings.append(
                Finding("run.json drafting", "an accepted draft before the first pass", "none")
            )

    final = c.final
    if final is not None:
        numbers = [entry.number for entry in c.passes]
        if not numbers:
            findings.append(
                Finding("final.json", "at least one pass record before the final text", "none")
            )
        elif final.get("pass") not in numbers:
            findings.append(
                Finding(
                    "final.json",
                    f"the final text built from a recorded pass ({numbers[0]} to {numbers[-1]})",
                    f"pass {final.get('pass')}",
                )
            )
        if "Finalizing" in states and "Measuring" not in states[: states.index("Finalizing")]:
            findings.append(
                Finding("run.json states", "Measuring before Finalizing", "Finalizing first")
            )

    if c.outline is None:
        if final is None and not drafting:
            return _na(
                f"The run was {c.outcome_note()} while planning: nothing was drafted, measured "
                "or delivered.",
                findings,
            )
        return _Verdict(findings, "The record has a draft or a final text but no outline.")
    if not c.passes:
        return _na(
            f"No pass was recorded ({c.outcome_note()}), so the draft's coverage cannot be "
            "seen; the outline came first and no text was delivered.",
            findings,
        )

    # DR-1: the draft's first measurement holds every heading, in order, and every key point,
    # unless a redraft wrote it (Table 5).
    first = c.passes[0].structure
    title, headings = _anchor_texts(first)
    expected = [_clean(h) for h in c.outline.headings]
    if headings != expected:
        findings.append(
            Finding(f"pass {c.passes[0].number}", f"the headings {expected}", f"{headings}")
        )
    if title != _clean(c.outline.title):
        findings.append(
            Finding(f"pass {c.passes[0].number}", f"the title {c.outline.title!r}", repr(title))
        )
    conveyed = {point for s in first.sentences if s.is_signal for point in s.key_points}
    redrafted = {
        point
        for entry in c.redrafts
        if entry.get("paragraphs")
        for point in entry.get("key_points") or ()
    }
    uncovered = [
        point.id
        for point in c.outline.key_points
        if point.id not in conveyed and point.id not in redrafted
    ]
    note = ""
    if uncovered:
        # A run may end with a key point never written: when no redraft is left or the redraft
        # gave no text (Table 5; the loop then carries on, ADR 0016), or when a fault or a
        # cancellation ends it first. It is then Partial, never Converged.
        report = c.record.report
        still_missing = set(c.passes[-1].measurement.missing_key_points)
        carried_on = {
            point
            for entry in c.journal.get("carried_on") or ()
            for point in entry.get("key_points") or ()
        }
        if (
            report is not None
            and report.outcome is Outcome.PARTIAL
            and set(uncovered) <= still_missing | carried_on
        ):
            note = (
                f" Key point(s) {', '.join(uncovered)} were never written; the run ended "
                f"with them missing ({c.outcome_note()}), as Table 5 allows."
            )
        else:
            findings.append(
                Finding(
                    "the draft and its redrafts",
                    "every key point conveyed by the first measurement or written by a redraft",
                    f"no sentence for {', '.join(uncovered)}",
                )
            )
    return _Verdict(
        findings,
        f"Planning, drafting, {len(c.passes)} pass(es) and the final text came in that order; "
        f"the draft held all {len(expected)} heading(s) in order and "
        f"{len(c.outline.key_points) - len(uncovered)} of {len(c.outline.key_points)} key "
        f"point(s) were covered by the draft or a redraft.{note}",
    )


# ====================================================================== GL-2


def _insert_redrafts(structure: Structure, entries: Iterable[Mapping[str, Any]]) -> Structure:
    """The structure with the redrafted paragraphs put where the journal says they went."""
    work = structure.without_scores()
    for entry in entries:
        for paragraph in entry.get("paragraphs") or ():
            sentences = [Sentence(s["id"], s["text"]) for s in paragraph["sentences"]]
            work = work.insert_paragraph(paragraph["after"], paragraph["id"], sentences)
    return work


def _check_replay(c: _Context) -> _Verdict:
    """Replay: the Restructurer, given each pass as recorded, gives the recorded next
    structure; so do the recorded operations; a redraft's paragraphs go where it says."""
    findings: list[Finding] = []
    replayed = 0
    redrafted = 0
    skipped: list[int] = []
    for entry in c.passes:
        following = c.next_pass(entry)
        where = f"pass {entry.number}"
        if entry.pair_table is None:
            rounds = c.redrafts_after(entry.number)
            if rounds and any(r.get("paragraphs") for r in rounds) and following is not None:
                try:
                    expected = _insert_redrafts(entry.structure, rounds)
                except StructureError as fault:
                    findings.append(
                        Finding(
                            f"{where}, the redraft", "paragraphs that can be inserted", str(fault)
                        )
                    )
                    continue
                redrafted += 1
                if expected != following.structure.without_scores():
                    want, got = _difference(expected, following.structure.without_scores())
                    findings.append(
                        Finding(
                            f"pass {following.number}, after the redraft of pass {entry.number}",
                            want,
                            got,
                        )
                    )
            elif following is not None and not rounds:
                findings.append(
                    Finding(
                        where,
                        "no further pass, since this one neither reshuffled nor redrafted",
                        f"pass {following.number}",
                    )
                )
            continue
        if c.discarded(entry):
            skipped.append(entry.number)
            if following is not None:
                findings.append(
                    Finding(
                        where,
                        "no further pass after a discarded reshuffle",
                        f"pass {following.number}",
                    )
                )
            continue
        try:
            result = reshuffle_in_detail(
                entry.structure, entry.measurement, entry.pair_table, c.parameters
            )
        except (ValueError, StructureError) as fault:
            findings.append(
                Finding(
                    where, "a pass the Restructurer accepts", f"{type(fault).__name__}: {fault}"
                )
            )
            continue
        replayed += 1
        again = result.structure.without_scores()
        chain: Structure | None = entry.structure
        try:
            for operation in entry.operations:
                chain = operation.apply(chain)
        except (StructureError, ValueError, IndexError) as fault:
            findings.append(
                Finding(f"{where}, the recorded operations", "operations that apply", str(fault))
            )
            chain = None
        if chain is not None and chain.without_scores() != again:
            want, got = _difference(again, chain.without_scores())
            findings.append(Finding(f"{where}, the recorded operations replayed", want, got))
        if following is not None:
            expected = again
            rounds = c.redrafts_after(entry.number)
            if rounds:
                expected = _insert_redrafts(expected, rounds)
            if expected != following.structure.without_scores():
                want, got = _difference(expected, following.structure.without_scores())
                findings.append(
                    Finding(
                        f"pass {following.number}, the structure after pass {entry.number}",
                        want,
                        got,
                    )
                )
    if not replayed and not redrafted:
        why = "no pass reshuffled the work"
        if skipped:
            why = f"the reshuffle of pass {', '.join(map(str, skipped))} was discarded"
        return _na(f"Nothing to replay: {why} ({c.outcome_note()}).", findings)
    summary = f"Replayed {replayed} reshuffle(s) with the Restructurer"
    if redrafted:
        summary += f" and {redrafted} redraft(s)"
    summary += "; each gave the recorded next structure exactly, as did the recorded operations."
    if skipped:
        summary += f" The discarded reshuffle of pass {', '.join(map(str, skipped))} was skipped."
    return _Verdict(findings, summary)


# ====================================================================== GL-3, IF-1


def _check_scores(c: _Context) -> _Verdict:
    """Every score is on its scale, every key point named exists, every disjointedness is in
    [0, 1], the title's is 1, every pair table is complete and in range, and the statistics
    recorded beside the scores are the ones the scores give."""
    if c.outline is None or not c.passes:
        return _na(f"No measurement was recorded ({c.outcome_note()}).")
    findings: list[Finding] = []
    metric = c.outline.metric
    scale = ", ".join(_num(v) for v in metric.values)
    points = {point.id for point in c.outline.key_points}
    counted = 0
    for label, measurement in c.measurements():
        structure = measurement.structure
        for sentence in structure.sentences:
            counted += 1
            score = sentence.score
            if score is None or not _is_number(score.utility):
                findings.append(
                    Finding(f"{label}, sentence {sentence.id}", "a utility score", "none")
                )
                continue
            if not metric.on_scale(score.utility):
                findings.append(
                    Finding(
                        f"{label}, sentence {sentence.id}",
                        f"a utility on the metric's scale ({scale})",
                        _num(score.utility),
                    )
                )
            for point in score.key_points:
                if point not in points:
                    findings.append(
                        Finding(
                            f"{label}, sentence {sentence.id}",
                            "key points of the outline",
                            f"key point {point}",
                        )
                    )
        for paragraph in structure.paragraphs:
            value = paragraph.disjointedness
            where = f"{label}, paragraph {paragraph.id}"
            if not _is_number(value) or not 0 <= value <= 1:
                findings.append(Finding(where, "a disjointedness in [0, 1]", repr(value)))
            elif paragraph.kind is ParagraphKind.TITLE and value != 1:
                findings.append(Finding(where, "the title's disjointedness to be 1", _num(value)))
        findings += _statistics_differ(label, measurement, c.outline, c.parameters)
    for entry in c.passes:
        if entry.pair_table is not None:
            findings += _pair_table_faults(f"pass {entry.number}", entry)
    return _Verdict(
        findings,
        f"{len(c.measurements())} measurement(s) and their pair tables: every utility on the "
        f"scale ({scale}), every disjointedness in [0, 1], the title's 1, and the recorded "
        "statistics match the scores (ADR 0012, point 4).",
    )


def _statistics_differ(
    label: str, measurement: Measurement, outline: Outline, parameters: Parameters
) -> list[Finding]:
    """The statistics that do not depend on parameters, recomputed from the scores."""
    try:
        fresh = _fresh(measurement, outline, parameters)
    except (ValueError, TypeError, AttributeError):
        return []  # the missing score is reported on its own
    found: list[Finding] = []
    for name in (
        "total_signal",
        "total_disjointedness",
        "mean_disjointedness",
        "noise_count",
        "signal_smoothness",
    ):
        recorded, wanted = getattr(measurement, name), getattr(fresh, name)
        if not _is_number(recorded) or abs(recorded - wanted) > TOLERANCE:
            found.append(
                Finding(f"{label}, {name}", f"{_num(wanted)} (from the scores)", repr(recorded))
            )
    if tuple(measurement.missing_key_points) != fresh.missing_key_points:
        found.append(
            Finding(
                f"{label}, missing_key_points",
                f"{list(fresh.missing_key_points)} (from the scores)",
                f"{list(measurement.missing_key_points)}",
            )
        )
    recorded_signals = dict(measurement.paragraph_signal)
    if set(recorded_signals) != set(fresh.paragraph_signal) or any(
        not _is_number(recorded_signals[k]) or abs(recorded_signals[k] - v) > TOLERANCE
        for k, v in fresh.paragraph_signal.items()
    ):
        found.append(
            Finding(
                f"{label}, paragraph_signal",
                f"{_show_signals(fresh.paragraph_signal)} (from the scores)",
                _show_signals(recorded_signals),
            )
        )
    return found


def _show_signals(signals: Mapping[str, Any]) -> str:
    return ", ".join(f"{k}={_num(v) if _is_number(v) else v!r}" for k, v in signals.items())


def _pair_table_faults(where: str, entry: PassRecord) -> list[Finding]:
    assert entry.pair_table is not None
    found: list[Finding] = []
    missing = entry.pair_table.missing_pairs(entry.structure)
    if missing:
        shown = ", ".join(f"{a}->{b}" for a, b in missing[:3])
        found.append(
            Finding(f"{where}, pair table", "every pair the reorder step needs", f"no {shown}")
        )
    for (first, second), value in entry.pair_table.scores.items():
        if not _is_number(value) or not 0 <= value <= 1:
            found.append(
                Finding(
                    f"{where}, pair {first} -> {second}", "a disjointedness in [0, 1]", repr(value)
                )
            )
    return found


# ====================================================================== PL-3, RS-5


def _accepted_draft(c: _Context) -> str | None:
    accepted = [a for a in c.journal.get("drafting") or () if not a.get("faults")]
    return accepted[-1].get("text") if accepted else None


def _check_anchors(c: _Context) -> _Verdict:
    """The user's headings, in order, in the outline and in every structure; every sentence is
    one the draft or a redraft wrote, with its text and in its section."""
    if c.outline is None:
        return _na(f"No outline was accepted ({c.outcome_note()}).")
    findings: list[Finding] = []
    outline = c.outline
    title, headings = _clean(outline.title), [_clean(h) for h in outline.headings]

    # PL-3: the brief's headings, as the user (or the Planner) gave them, are the outline's.
    brief_headings = [_clean(text) for text in c.record.brief.heading_texts]
    if brief_headings and brief_headings != headings:
        findings.append(
            Finding("outline.json", f"the brief's headings {brief_headings}", f"{headings}")
        )

    # The report's final structure is one of the passes; the record check compares the two.
    structures: list[tuple[str, Structure]] = [
        (f"pass {entry.number}", entry.structure) for entry in c.passes
    ]
    final_measurement = c.record.final_measurement
    anchored = list(structures)
    if final_measurement is not None:
        anchored.append(("the final text's measurement", final_measurement.structure))
    for label, structure in anchored:
        found_title, found_headings = _anchor_texts(structure)
        if found_title != title:
            findings.append(Finding(f"{label}, title", repr(title), repr(found_title)))
        if found_headings != headings:
            findings.append(Finding(f"{label}, headings", f"{headings}", f"{found_headings}"))
        for paragraph in structure.anchors:
            if paragraph.size != 1:
                findings.append(
                    Finding(
                        f"{label}, {paragraph.id}", "an anchor of one sentence", f"{paragraph.size}"
                    )
                )

    if not c.passes:
        return _Verdict(
            findings,
            f"The outline keeps the brief's {len(headings)} heading(s); no structure was "
            f"recorded ({c.outcome_note()}).",
        )

    # RS-5 and Invariants 4 and 5: every sentence is one the draft or a redraft wrote.
    drafted: dict[str, tuple[str, int]] = {}
    text = _accepted_draft(c)
    if not isinstance(text, str):
        findings.append(Finding("run.json drafting", "the text of the accepted draft", "none"))
    else:
        try:
            origin = MarkdownSegmenter().segment(text, outline)
        except HeadingFault as fault:
            findings.append(
                Finding("the accepted draft", "a text that segments", "; ".join(fault.faults))
            )
        else:
            # The Segmenter fixes nothing; the Controller marks the fixed paragraph (ADR 0023).
            first = _without_fixed(c.passes[0].structure.without_scores())
            if origin != first:
                want, got = _difference(origin, first)
                findings.append(
                    Finding(f"pass {c.passes[0].number}, against the accepted draft", want, got)
                )
            for paragraph in origin.paragraphs:
                for sentence in origin.sentences_of(paragraph):
                    drafted[sentence.id] = (sentence.text, paragraph.section)
    for entry in c.redrafts:
        for paragraph in entry.get("paragraphs") or ():
            for sentence in paragraph.get("sentences") or ():
                drafted[sentence["id"]] = (sentence["text"], entry.get("section"))
    if drafted:
        for label, structure in structures:
            for paragraph in structure.paragraphs:
                for sentence in structure.sentences_of(paragraph):
                    where = f"{label}, sentence {sentence.id}"
                    if sentence.id not in drafted:
                        findings.append(
                            Finding(
                                where, "a sentence of the draft or of a redraft", "a new sentence"
                            )
                        )
                        continue
                    text_was, section_was = drafted[sentence.id]
                    if sentence.text != text_was:
                        findings.append(Finding(where, repr(text_was), repr(sentence.text)))
                    if paragraph.section != section_was:
                        findings.append(
                            Finding(where, f"section {section_was}", f"section {paragraph.section}")
                        )
    return _Verdict(
        findings,
        f"The title and {len(headings)} heading(s) are the brief's, in order, in "
        f"{len(anchored)} structure(s); every sentence of {len(structures)} structure(s) has "
        "the text it was drafted or redrafted with, in its own section.",
    )


# ====================================================================== PL-5, PL-6

PLANNER_FREE_TYPES: frozenset[str] = frozenset({"persuasive"})
"""The writing types whose outline is handed over with their draft rather than made by the
Planner (the persuasive specification, Section 5.6). ``plan-spread`` does not apply to them."""


def _check_plan(c: _Context) -> _Verdict:
    """Each section's share of planned utility within eps_plan of its share of length, the
    opening within rho_open, and a thought part for every section.

    PL-5 and PL-6 are requirements on the Planner. A run whose outline was handed over by a
    drafting flow with no Planner (``PLANNER_FREE_TYPES``) is not checked (ADR 0029)."""
    if c.record.writing_type in PLANNER_FREE_TYPES:
        return _na(
            f"The outline was handed over by the {c.record.writing_type} writing type, not made "
            "by the Planner: PL-5 and PL-6 are requirements on the Planner and do not apply to "
            "it (ADR 0029)."
        )
    if c.outline is None:
        return _na(
            f"No outline was accepted ({c.outcome_note()}); the rejected outlines and what "
            "was wrong with them are in run.json."
        )
    outline, p = c.outline, c.parameters
    findings: list[Finding] = []
    if outline.total_planned_utility <= 0 or outline.total_length <= 0:
        findings.append(
            Finding("outline.json", "planned utility and length budgets above zero", "none")
        )
        return _Verdict(findings, "The outline has nothing to compare.")
    utility, length = outline.utility_shares(), outline.length_shares()
    for index, section in enumerate(outline.sections):
        where = f"section {index} ({section.heading!r})"
        gap = abs(utility[index] - length[index])
        if gap > p.eps_plan + TOLERANCE:
            findings.append(
                Finding(
                    where,
                    f"a share of planned utility within {_num(p.eps_plan * 100)} points of its "
                    f"share of length ({length[index]:.0%})",
                    f"{utility[index]:.0%}, {gap * 100:.0f} points away",
                )
            )
        if not section.thought_part.strip():
            findings.append(
                Finding(where, "the part of the overall thought it establishes", "none")
            )
    widest = max(abs(u - n) for u, n in zip(utility, length, strict=True))
    if len(outline.sections) == 1:
        # A work with no heading is one section anchored by the title: the opening is the whole
        # work, so a cap on its share has nothing to limit (ADR 0023).
        return _Verdict(
            findings,
            "1 section, the opening: the work has no heading, so all of the planned utility is "
            "in it and the cap on the opening's share does not apply (ADR 0023).",
        )
    if utility[0] > p.rho_open + TOLERANCE:
        findings.append(
            Finding(
                "the opening",
                f"at most {p.rho_open:.0%} of the planned utility",
                f"{utility[0]:.0%}",
            )
        )
    return _Verdict(
        findings,
        f"{len(outline.sections)} section(s): the widest gap between shares is "
        f"{widest * 100:.0f} points (at most {_num(p.eps_plan * 100)}); the opening holds "
        f"{utility[0]:.0%} of the planned utility (at most {p.rho_open:.0%}).",
    )


# ====================================================================== ME-2, ME-3


def _check_reasons(c: _Context) -> _Verdict:
    """Every score of zero or less has a reason; a repeat names a sentence before it."""
    if c.outline is None or not c.passes:
        return _na(f"No measurement was recorded ({c.outcome_note()}).")
    findings: list[Finding] = []
    noise = 0
    for label, measurement in c.measurements():
        earlier: set[str] = set()
        for sentence in measurement.structure.sentences:
            score = sentence.score
            where = f"{label}, sentence {sentence.id}"
            if score is not None and _is_number(score.utility):
                if score.utility > 0 and score.reason is not Reason.SIGNAL:
                    findings.append(
                        Finding(
                            where, "the reason 'signal' for a score above zero", score.reason.value
                        )
                    )
                if score.utility <= 0:
                    noise += 1
                    if score.reason is Reason.SIGNAL:
                        findings.append(
                            Finding(
                                where,
                                "a reason (irrelevant, repeats or known) for a score of "
                                f"{_num(score.utility)}",
                                "signal",
                            )
                        )
                if (score.reason is Reason.REPEATS) != (score.repeats is not None):
                    findings.append(
                        Finding(
                            where,
                            "the sentence repeated named exactly when the reason is 'repeats'",
                            f"reason {score.reason.value}, repeats {score.repeats}",
                        )
                    )
                elif score.repeats is not None and score.repeats not in earlier:
                    findings.append(
                        Finding(where, "a repeat of a sentence that comes before it", score.repeats)
                    )
            earlier.add(sentence.id)
    return _Verdict(
        findings,
        f"{noise} score(s) of zero or less in {len(c.measurements())} measurement(s), each with "
        "a reason, and every repeat names a sentence that came before it. The requests "
        "themselves are not in the record; titles and headings carry fixed scores "
        "(ADR 0010, ADR 0015).",
    )


# ====================================================================== RS-1


def _section_path(structure: Structure, section: int, order: Sequence[str]) -> list[str]:
    anchors = structure.anchors
    path = [anchors[section].id, *order]
    if section + 1 < len(anchors):
        path.append(anchors[section + 1].id)
    return path


def _check_reorder(c: _Context) -> _Verdict:
    """Step 1 never raised the cost of a section, reordered one only when its cost fell by more
    than the margin eps_r (ADR 0019), and gave a section of at most r_exact body paragraphs the
    cheapest order unless that order was cheaper by eps_r or less; it ran first (RS-6)."""
    passes = c.reshuffled()
    if not passes:
        return _na(f"No reshuffle was made ({c.outcome_note()}).")
    findings: list[Finding] = []
    totals: list[str] = []
    margin = c.parameters.eps_r
    held_back: list[str] = []
    for entry in passes:
        where = f"pass {entry.number}"
        table = entry.pair_table
        assert table is not None
        kinds = [operation.kind for operation in entry.operations]
        if OperationKind.MOVE in kinds:
            last_move = max(i for i, k in enumerate(kinds) if k is OperationKind.MOVE)
            if any(k is not OperationKind.MOVE for k in kinds[:last_move]):
                findings.append(
                    Finding(where, "every move before any other operation (RS-6)", "a move later")
                )
        moved = c.steps(entry).moved
        if moved is None:
            findings.append(Finding(where, "moves that apply", c.steps(entry).error or "an error"))
            continue
        # J is 1 for the title plus every section's cost; a section with no body paragraphs
        # costs the link between its two anchors, which the measurement scored and step 1
        # cannot change.
        before_total = after_total = 0.0
        anchors = entry.structure.anchors
        for section in range(len(anchors)):
            label = f"{where}, section {section}"
            current = _body_ids(entry.structure, section)
            after = _body_ids(moved, section)
            if not current:
                if section + 1 < len(anchors):
                    link = anchors[section + 1].disjointedness or 0.0
                    before_total += link
                    after_total += link
                continue
            try:
                cost_before = table.cost(_section_path(entry.structure, section, current))
                cost_after = table.cost(_section_path(moved, section, after))
            except KeyError as missing:
                findings.append(Finding(label, "a pair table holding every link", f"no {missing}"))
                continue
            before_total += cost_before
            after_total += cost_after
            if cost_after > cost_before + TOLERANCE:
                findings.append(
                    Finding(label, f"a cost of at most {_num(cost_before)}", _num(cost_after))
                )
            elif after != current and not cost_before - cost_after > margin + TOLERANCE:
                findings.append(
                    Finding(
                        label,
                        f"the order kept unless a new one costs more than eps_r = {_num(margin)} "
                        f"less than {_num(cost_before)}",
                        f"a new order costing {_num(cost_after)}",
                    )
                )
            # A paragraph fixed in last place is not reordered: the others are ordered before
            # it, and the link into it counts as the link to a next anchor does (ADR 0023).
            fixed = entry.structure.fixed_paragraph
            free = [b for b in current if fixed is None or b != fixed.id]
            if 2 <= len(free) <= c.parameters.r_exact:
                following = anchors[section + 1].id if section + 1 < len(anchors) else None
                if len(free) < len(current):
                    assert fixed is not None
                    following = fixed.id
                start = [table.link(anchors[section].id, b) for b in free]
                links = [[0.0 if a == b else table.link(a, b) for b in free] for a in free]
                end = [0.0 if following is None else table.link(b, following) for b in free]
                best = best_order(start, links, end)
                lowest = order_cost(best, start, links, end)
                best_text = f"{_num(lowest)} ({', '.join(free[i] for i in best)})"
                if after != current and cost_after > lowest + TOLERANCE:
                    findings.append(
                        Finding(
                            label,
                            f"the lowest cost, {best_text}",
                            f"{_num(cost_after)} ({', '.join(after)})",
                        )
                    )
                elif after == current and cost_before - lowest > margin + TOLERANCE:
                    findings.append(
                        Finding(
                            label,
                            f"the lowest cost, {best_text}, which is more than eps_r = "
                            f"{_num(margin)} below the current order's",
                            f"the order kept at {_num(cost_before)} ({', '.join(after)})",
                        )
                    )
                elif after == current and lowest < cost_before - TOLERANCE:
                    held_back.append(
                        f"{label} kept its order at {_num(cost_before)}; the best, {best_text}, "
                        f"is within eps_r = {_num(margin)}"
                    )
            for operation in entry.operations:
                if operation.kind is OperationKind.MOVE and operation.ids[0] in current:
                    findings += _scores_differ(
                        operation,
                        {
                            "section": float(section),
                            "cost_before": cost_before,
                            "cost_after": cost_after,
                        },
                        where,
                    )
        totals.append(f"pass {entry.number}: J {_num(1 + before_total)} -> {_num(1 + after_total)}")
    held = f" Held back by the margin: {'; '.join(held_back)}." if held_back else ""
    return _Verdict(
        findings,
        "Recomputed from the pair tables, the reorder step never raised a section's cost, "
        f"reordered a section only when its cost fell by more than eps_r = {_num(margin)} "
        f"(ADR 0019), and chose the cheapest order of every section of at most "
        f"{c.parameters.r_exact} paragraphs that it reordered ({'; '.join(totals)}). Larger "
        f"sections are only held to no rise (ADR 0008).{held}",
    )


# ====================================================================== RS-2


def _check_prune(c: _Context) -> _Verdict:
    """After step 2 no noise sentence is left except a repeat whose original no longer comes
    before it, judged after the reorder (ADR 0008, point 6)."""
    passes = c.reshuffled()
    if not passes:
        return _na(f"No reshuffle was made ({c.outcome_note()}).")
    findings: list[Finding] = []
    removed_total = kept_total = 0
    for entry in passes:
        where = f"pass {entry.number}"
        kinds = [operation.kind for operation in entry.operations]
        removes = [i for i, k in enumerate(kinds) if k is OperationKind.REMOVE]
        if removes and (
            any(k is OperationKind.MOVE for k in kinds[removes[0] :])
            or any(k in (OperationKind.SPLIT, OperationKind.MERGE) for k in kinds[: removes[-1]])
        ):
            findings.append(
                Finding(
                    where,
                    "removals after the moves and before any split or merge (RS-6)",
                    "otherwise",
                )
            )
        moved = c.steps(entry).moved
        if moved is None:
            continue  # the reorder check reports it
        position = {sentence.id: i for i, sentence in enumerate(moved.sentences)}
        expected: dict[str, Sentence] = {}
        kept: dict[str, Sentence] = {}
        for sentence in moved.body_sentences:
            if not sentence.is_noise:
                continue
            original = sentence.repeats
            if sentence.reason is Reason.REPEATS and not (
                original in position and position[original] < position[sentence.id]
            ):
                kept[sentence.id] = sentence
            else:
                expected[sentence.id] = sentence
        recorded = {
            operation.ids[0]: operation
            for operation in entry.operations
            if operation.kind is OperationKind.REMOVE
        }
        for sentence_id, sentence in expected.items():
            if sentence_id not in recorded:
                findings.append(
                    Finding(
                        f"{where}, sentence {sentence_id}",
                        f"removed (noise: utility {_num(sentence.utility)}, "
                        f"{sentence.reason.value if sentence.reason else 'no reason'})",
                        "kept",
                    )
                )
        for sentence_id, operation in recorded.items():
            if sentence_id in expected:
                findings += _scores_differ(
                    operation, {"utility": float(expected[sentence_id].utility or 0)}, where
                )
                continue
            if sentence_id in kept:
                why = (
                    f"kept: it repeats {kept[sentence_id].repeats}, which no longer comes before it"
                )
            elif sentence_id in position:
                why = "kept: it is signal"
            else:
                why = "a sentence of the structure"
            findings.append(Finding(f"{where}, sentence {sentence_id}", why, "removed"))
        removed_total += len(recorded)
        kept_total += len(kept)
    return _Verdict(
        findings,
        f"{removed_total} noise sentence(s) removed and {kept_total} repeat(s) kept back "
        f"across {len(passes)} reshuffle(s); no other noise was left after step 2.",
    )


# ====================================================================== RS-3, RS-4


def _balanced_cut(utilities: Sequence[float]) -> tuple[int, float, float]:
    """The boundary that makes the two parts' signals most nearly equal, the earliest on a tie."""
    best = (1, signal(utilities[:1]), signal(utilities[1:]))
    best_gap = math.inf
    for cut in range(1, len(utilities)):
        left, right = signal(utilities[:cut]), signal(utilities[cut:])
        gap = abs(left - right)
        if gap < best_gap - TOLERANCE:
            best, best_gap = (cut, left, right), gap
    return best


def _expected_merges(
    work: Structure, table: PairTable, parents: Mapping[str, str], low: float, high: float
) -> list[tuple[str, str, dict[str, float]]]:
    """Step 4 worked out from the record: each merge as (first, second, its scores)."""

    def link(first: str, second: str) -> float:
        return table.link(parents.get(first, first), parents.get(second, second))

    signals = paragraph_signals(work)
    merged: set[str] = set()
    found: list[tuple[str, str, dict[str, float]]] = []
    for paragraph_id in list(signals):
        if paragraph_id in merged or not signals[paragraph_id] < low - TOLERANCE:
            continue
        own = signals[paragraph_id]
        paragraphs = work.paragraphs
        index = next(i for i, p in enumerate(paragraphs) if p.id == paragraph_id)
        if paragraphs[index].fixed:
            continue  # fixed in last place: never merged (ADR 0023)
        section = paragraphs[index].section
        candidates: list[tuple[str, str, str]] = []
        for neighbour_index in (index - 1, index + 1):
            if not 0 <= neighbour_index < len(paragraphs):
                continue
            neighbour = paragraphs[neighbour_index]
            if not neighbour.is_body or neighbour.section != section or neighbour.id in merged:
                continue
            if neighbour.fixed:
                continue
            if own + signals[neighbour.id] > high + TOLERANCE:
                continue
            if neighbour_index < index:
                candidates.append((neighbour.id, neighbour.id, paragraph_id))
            else:
                candidates.append((neighbour.id, paragraph_id, neighbour.id))
        if not candidates:
            continue
        chosen = candidates[0]
        if len(candidates) == 2:
            previous, following = candidates
            if link(following[1], following[2]) < link(previous[1], previous[2]) - TOLERANCE:
                chosen = following
        neighbour_id, first, second = chosen
        scores = {
            "signal": own,
            "neighbour_signal": signals[neighbour_id],
            "merged_signal": own + signals[neighbour_id],
            "link": link(first, second),
            "tau_lo": low,
            "tau_hi": high,
        }
        found.append((first, second, scores))
        work = work.merge_paragraphs(first, second)
        merged.update((first, second, f"{first}+{second}"))
    return found


def _check_split_merge(c: _Context) -> _Verdict:
    """The thresholds recomputed from the median signal after pruning; every split at the
    balancing boundary with both parts at least tau_lo; every merge with the neighbour of the
    lowest link, never above tau_hi; none at all with fewer than three body paragraphs or a
    median of zero (ADR 0008, point 4)."""
    passes = c.reshuffled()
    if not passes:
        return _na(f"No reshuffle was made ({c.outcome_note()}).")
    findings: list[Finding] = []
    lines: list[str] = []
    for entry in passes:
        where = f"pass {entry.number}"
        table = entry.pair_table
        assert table is not None
        kinds = [operation.kind for operation in entry.operations]
        splits = [o for o in entry.operations if o.kind is OperationKind.SPLIT]
        merges = [o for o in entry.operations if o.kind is OperationKind.MERGE]
        if (
            OperationKind.MERGE in kinds
            and OperationKind.SPLIT in kinds[kinds.index(OperationKind.MERGE) :]
        ):
            findings.append(Finding(where, "every split before any merge (RS-6)", "a split later"))
        steps = c.steps(entry)
        if steps.pruned is None:
            continue  # the reorder or prune check reports it
        signals = paragraph_signals(steps.pruned)
        band = signal_thresholds(
            list(signals.values()), c.parameters.theta_lo, c.parameters.theta_hi
        )
        if band is None or band[1] <= 0:
            why = (
                f"{len(signals)} body paragraph(s), fewer than three"
                if band is None
                else "a median signal of zero (ADR 0008, point 4)"
            )
            if splits or merges:
                findings.append(
                    Finding(
                        where,
                        f"no split or merge: {why}",
                        f"{len(splits)} split(s) and {len(merges)} merge(s)",
                    )
                )
            lines.append(f"pass {entry.number}: skipped, {why}")
            continue
        low, high = band
        median = statistics.median(list(signals.values()))

        # Step 3.
        expected_splits: list[tuple[str, str, dict[str, float]]] = []
        reasons: dict[str, str] = {}
        for paragraph in steps.pruned.body_paragraphs:
            sentences = steps.pruned.sentences_of(paragraph)
            utilities = [s.utility or 0.0 for s in sentences]
            total = signal(utilities)
            if not total > high + TOLERANCE:
                reasons[paragraph.id] = (
                    f"not divided: signal {_num(total)} is not above {_num(high)}"
                )
                continue
            if paragraph.fixed:
                reasons[paragraph.id] = "not divided: it is fixed in last place (ADR 0023)"
                continue
            if len(sentences) < 2:
                reasons[paragraph.id] = "not divided: it has one sentence"
                continue
            cut, left, right = _balanced_cut(utilities)
            if left < low - TOLERANCE or right < low - TOLERANCE:
                reasons[paragraph.id] = (
                    f"not divided: its most balanced parts ({_num(left)} and {_num(right)}) do "
                    f"not both reach {_num(low)}"
                )
                continue
            expected_splits.append(
                (
                    paragraph.id,
                    sentences[cut - 1].id,
                    {
                        "signal": total,
                        "first_signal": left,
                        "second_signal": right,
                        "tau_lo": low,
                        "tau_hi": high,
                    },
                )
            )
        recorded_splits = {operation.ids[0]: operation for operation in splits}
        for paragraph_id, after, scores in expected_splits:
            operation = recorded_splits.get(paragraph_id)
            label = f"{where}, paragraph {paragraph_id}"
            wanted = (
                f"divided after {after} into parts of {_num(scores['first_signal'])} and "
                f"{_num(scores['second_signal'])} (thresholds {_num(low)} and {_num(high)})"
            )
            if operation is None:
                findings.append(Finding(label, wanted, "not divided"))
            elif operation.ids[1] != after:
                findings.append(Finding(label, wanted, f"divided after {operation.ids[1]}"))
            else:
                findings += _scores_differ(operation, scores, where)
        planned = {paragraph_id for paragraph_id, _, _ in expected_splits}
        for paragraph_id in recorded_splits:
            if paragraph_id not in planned:
                findings.append(
                    Finding(
                        f"{where}, paragraph {paragraph_id}",
                        reasons.get(paragraph_id, "no such body paragraph after pruning"),
                        "divided",
                    )
                )

        # Step 4.
        if steps.divided is None:
            continue
        try:
            expected_merges = _expected_merges(steps.divided, table, steps.parents, low, high)
        except (KeyError, StructureError) as fault:
            findings.append(Finding(where, "a merge step that can be worked out", str(fault)))
            continue
        recorded_merges = [(o.ids[0], o.ids[1], o) for o in merges]
        for index in range(max(len(expected_merges), len(recorded_merges))):
            want = expected_merges[index] if index < len(expected_merges) else None
            got = recorded_merges[index] if index < len(recorded_merges) else None
            label = f"{where}, merge {index + 1}"
            if want is None:
                assert got is not None
                findings.append(Finding(label, "no further merge", f"{got[0]} with {got[1]}"))
            elif got is None:
                findings.append(
                    Finding(
                        label,
                        f"{want[0]} with {want[1]} (signal {_num(want[2]['merged_signal'])}, "
                        f"link {_num(want[2]['link'])})",
                        "no merge",
                    )
                )
            elif (want[0], want[1]) != (got[0], got[1]):
                findings.append(
                    Finding(
                        label,
                        f"{want[0]} with {want[1]} (the neighbour with the lower link)",
                        f"{got[0]} with {got[1]}",
                    )
                )
            else:
                findings += _scores_differ(got[2], want[2], where)
        lines.append(
            f"pass {entry.number}: median {_num(median)}, thresholds {_num(low)} and "
            f"{_num(high)}, {len(expected_splits)} split(s), {len(expected_merges)} merge(s)"
        )
    return _Verdict(
        findings,
        "Thresholds recomputed from the signals after pruning, and every split and merge is "
        f"the one they call for ({'; '.join(lines)}).",
    )


# ====================================================================== LP-1 to LP-3


@dataclass
class _Stop:
    reason: str
    """A ``StopReason`` value, or ``fault`` / ``fault after`` for a stop only a fault or a
    cancellation can explain."""
    number: int
    compared_with: int | None = None
    repeats: int | None = None
    final: int | None = None


def _recompute_stop(
    c: _Context, findings: list[Finding]
) -> tuple[_Stop | None, int, list[dict[str, Any]]]:
    """Walk Algorithm 1 over the recorded passes (ADR 0012, points 6 to 8; ADR 0016). Returns
    where the loop should have stopped, how many reshuffles it should have made, and the passes
    it should have carried on from with key points still missing (ADR 0016), as the journal
    lists them under ``carried_on``."""
    assert c.outline is not None
    p = c.parameters
    previous: tuple[int, Measurement] | None = None
    seen: list[tuple[int, Measurement]] = []
    carried: list[dict[str, Any]] = []
    reshuffles = rounds = 0
    for entry in c.passes:
        n = entry.number
        try:
            m = _fresh(entry.measurement, c.outline, p)
        except (ValueError, TypeError, AttributeError) as fault:
            findings.append(Finding(f"pass {n}", "a fully scored measurement", str(fault)))
            return None, reshuffles, carried
        if m.missing_key_points:
            # Table 5 and ADR 0016: redraft while a redraft is left; after that, or when the
            # redraft gave no text, the run is Partial and the pass goes on as if nothing were
            # missing.
            why = "none_left"
            if rounds < p.r_max:
                redrafts = c.redrafts_after(n)
                if not redrafts:
                    return _Stop("fault", n), reshuffles, carried
                rounds += 1
                if any(r.get("paragraphs") for r in redrafts):
                    continue
                why = "no_text"
            carried.append({"pass": n, "key_points": list(m.missing_key_points), "why": why})
        if previous is not None and is_stable(previous[1], m, p):
            stop = _Stop(StopReason.STABLE.value, n, compared_with=previous[0])
            return stop, reshuffles, carried
        if reshuffles >= p.k_max:
            compared = None if previous is None else previous[0]
            return _Stop(StopReason.K_MAX.value, n, compared_with=compared), reshuffles, carried
        seen.append((n, m))
        if entry.pair_table is None:
            return _Stop("fault", n), reshuffles, carried
        if c.discarded(entry):
            return _Stop(StopReason.RESHUFFLE_FAULT.value, n), reshuffles, carried
        after = c.steps(entry).joined
        if after is None:
            findings.append(
                Finding(f"pass {n}", "operations that apply", c.steps(entry).error or "")
            )
            return None, reshuffles, carried
        if after.same_as(entry.structure):
            return _Stop(StopReason.UNCHANGED.value, n), reshuffles, carried
        repeated = next((sn for sn, sm in seen if sm.structure.same_as(after)), None)
        if repeated is not None:
            best = best_seen(seen)
            stop = _Stop(StopReason.CYCLE.value, n, repeats=repeated, final=best[0])
            return stop, reshuffles, carried
        previous = (n, m)
        reshuffles += 1
    # The last pass asked for a next measurement (after a reshuffle or a redraft) that was never
    # recorded: only a fault or a cancellation explains that.
    return _Stop("fault after", c.passes[-1].number), reshuffles, carried


def _check_stopping(c: _Context) -> _Verdict:
    """The stopping condition and the outcome, worked out again from the scores."""
    findings: list[Finding] = []
    report = c.record.report
    final = c.final
    recorded_reason = c.stop.get("reason")
    recorded_pass = c.stop.get("pass")
    cancelled = c.journal.get("status") == "cancelled"

    if c.outline is None or not c.passes:
        if final is not None:
            findings.append(
                Finding("final.json", "no final text without a measurement (GL-1)", "a text")
            )
        if report is not None and report.outcome is not Outcome.REJECTED:
            findings.append(Finding("report.json outcome", "rejected", report.outcome.value))
        return _na(
            f"The edit loop never ran ({c.outcome_note()}); nothing was measured, so the run is "
            "Rejected (ADR 0012, point 5).",
            findings,
        )

    stop, reshuffles, carried = _recompute_stop(c, findings)
    if stop is None:
        return _Verdict(findings, "The stop could not be worked out.")
    p = c.parameters
    # ADR 0016: the passes the loop went on from with key points missing, as the journal lists.
    recorded_carried = [
        {"pass": e.get("pass"), "key_points": list(e.get("key_points") or ()), "why": e.get("why")}
        for e in c.journal.get("carried_on") or ()
    ]
    if recorded_carried != carried:
        findings.append(
            Finding(
                "run.json carried_on",
                f"{carried} (from the passes and the redrafts; ADR 0016)",
                f"{recorded_carried}",
            )
        )
    expected_final = stop.final if stop.final is not None else stop.number
    if stop.reason in ("fault", "fault after"):
        # Only a fault or a cancel explains a loop that stopped here: check the journal says so.
        next_number = stop.number + 1
        explained = cancelled and recorded_reason == StopReason.CANCELLED.value
        if recorded_reason == StopReason.SCORING_FAULT.value:
            step = "pair_table" if stop.reason == "fault" else "measure"
            at = stop.number if stop.reason == "fault" else next_number
            explained = recorded_pass == at and any(
                a.get("pass") == at and a.get("step") == step for a in c.abandoned
            )
        if not explained:
            expected = (
                f"the loop to go on after pass {stop.number}, or a recorded fault or "
                "cancellation there"
            )
            if recorded_reason == StopReason.KEY_POINTS_MISSING.value:
                expected += " (missing key points no longer stop the loop: ADR 0016)"
            findings.append(
                Finding("run.json stop", expected, f"{recorded_reason} at pass {recorded_pass}")
            )
        reason = recorded_reason
    else:
        reason = stop.reason
        if cancelled and recorded_reason == StopReason.CANCELLED.value:
            # Cancelled before the step that would have stopped the loop could be recorded.
            findings.append(
                Finding(
                    "run.json stop",
                    f"{stop.reason} at pass {stop.number}, which the loop reaches before any "
                    "point where it can be cancelled",
                    "cancelled",
                )
            )
        elif (recorded_reason, recorded_pass) != (stop.reason, stop.number):
            findings.append(
                Finding(
                    "run.json stop",
                    f"{stop.reason} at pass {stop.number}",
                    f"{recorded_reason} at pass {recorded_pass}",
                )
            )
        if stop.compared_with is not None and c.stop.get("compared_with") != stop.compared_with:
            findings.append(
                Finding(
                    "run.json stop",
                    f"compared with pass {stop.compared_with}",
                    f"compared with pass {c.stop.get('compared_with')}",
                )
            )
        if stop.repeats is not None and c.stop.get("repeats") != stop.repeats:
            findings.append(
                Finding(
                    "run.json stop",
                    f"a repeat of pass {stop.repeats}",
                    f"a repeat of pass {c.stop.get('repeats')}",
                )
            )

    # LP-2 and Proposition 1: the counts.
    if c.journal.get("reshuffles") != reshuffles:
        findings.append(
            Finding(
                "run.json reshuffles",
                f"{reshuffles} (from the passes)",
                repr(c.journal.get("reshuffles")),
            )
        )
    if report is not None and report.counts.get("reshuffles", reshuffles) != reshuffles:
        findings.append(
            Finding(
                "report.json counts.reshuffles",
                f"{reshuffles} (from the passes)",
                repr(report.counts.get("reshuffles")),
            )
        )
    if reshuffles > p.k_max:
        findings.append(
            Finding("the passes", f"at most {p.k_max} reshuffles (LP-2)", f"{reshuffles}")
        )
    if len(c.passes) > p.k_max + p.r_max + 1:
        findings.append(
            Finding(
                "the passes",
                f"at most {p.k_max + p.r_max + 1} measurements (Proposition 1)",
                f"{len(c.passes)}",
            )
        )

    # The outcome, and the structure the final text was built from: the last one measured, or
    # the best one seen on a repeat (Section 5.5).
    try:
        outcome = OUTCOME_OF[StopReason(reason)] if reason else Outcome.PARTIAL
    except ValueError:
        outcome = Outcome.PARTIAL
        findings.append(
            Finding("run.json stop", "one of the Controller's stop reasons", repr(reason))
        )
    if carried and outcome in (Outcome.CONVERGED, Outcome.BOUNDED):
        outcome = Outcome.PARTIAL  # a key point was left missing: Partial, whatever the stop
    if final is None:
        outcome = Outcome.REJECTED
        findings.append(
            Finding("final.json", f"a final text built from pass {expected_final}", "none")
        )
    else:
        if final.get("delivered") == "rendered":
            outcome = Outcome.PARTIAL  # cancelled, or the final draft was not written (ADR 0012)
        if final.get("pass") != expected_final:
            findings.append(
                Finding("final.json pass", f"pass {expected_final}", f"pass {final.get('pass')}")
            )
    if report is not None and report.outcome is not outcome:
        findings.append(Finding("report.json outcome", outcome.value, report.outcome.value))
    if c.journal.get("outcome") not in (None, outcome.value):
        findings.append(Finding("run.json outcome", outcome.value, repr(c.journal.get("outcome"))))

    detail = f"{reason} at pass {stop.number}"
    if stop.compared_with is not None:
        detail += f", compared with pass {stop.compared_with}"
    if stop.repeats is not None:
        detail += f", repeating pass {stop.repeats}; pass {stop.final} kept as the best seen"
    carry = ""
    if carried:
        passes = ", ".join(str(entry["pass"]) for entry in carried)
        names = ", ".join(dict.fromkeys(k for entry in carried for k in entry["key_points"]))
        carry = (
            f" The loop carried on from pass(es) {passes} with key point(s) {names} missing and "
            "no redraft to write them, which makes the run Partial whatever stopped the loop "
            "(ADR 0016)."
        )
    return _Verdict(
        findings,
        f"Worked out again from the scores: {detail}, after {reshuffles} reshuffle(s) "
        f"(at most {p.k_max}); the outcome is {outcome.value}, as recorded.{carry}",
    )


# ====================================================================== FD-1 to FD-4


def _sentence_texts(structure: Structure) -> list[list[str]]:
    return [[s.text for s in structure.sentences_of(p)] for p in structure.paragraphs]


def _final_faults(final: Measurement, edited: Measurement, p: Parameters) -> list[str]:
    """FD-4's conditions on two measurements; one line per condition failed."""
    faults: list[str] = []
    floor = (1 - p.eps_f) * edited.total_signal
    if final.total_signal < floor - TOLERANCE:
        faults.append(f"total signal {_num(final.total_signal)}, below {_num(floor)}")
    ceiling = edited.mean_disjointedness + p.eps_f
    if final.mean_disjointedness > ceiling + TOLERANCE:
        faults.append(
            f"mean disjointedness {_num(final.mean_disjointedness)}, above {_num(ceiling)}"
        )
    if final.noise_count > p.nu_max:
        faults.append(f"{final.noise_count} noise sentence(s), more than {p.nu_max}")
    return faults


_FALLBACK_WORDS = ("FD-4", "instead", "final check", "could not be written", "as it stood")


def _check_final(c: _Context) -> _Verdict:
    """The final text has the edited structure's paragraphs in order, and its measurement is
    within eps_F of the edited structure's or the report says the fallback was delivered."""
    final = c.final
    if final is None:
        return _na(f"No text was delivered ({c.outcome_note()}).")
    if c.outline is None:
        return _Verdict([Finding("final.json", "a final text only after an outline", "a text")], "")
    findings: list[Finding] = []
    text = final.get("text")
    number = final.get("pass")
    entry = c.by_number.get(number) if isinstance(number, int) else None
    if not isinstance(text, str) or entry is None:
        findings.append(
            Finding("final.json", "a text built from a recorded pass", f"pass {number}")
        )
        return _Verdict(findings, "")
    edited = entry.measurement
    segmenter = MarkdownSegmenter()
    report = c.record.report
    notes = [*(report.notes if report is not None else ()), *(final.get("notes") or ())]

    if final.get("delivered") == "rendered":
        if text != segmenter.render(edited.structure):
            findings.append(
                Finding(
                    "final.json text",
                    f"the edited structure of pass {number} written out as it stands",
                    "a different text",
                )
            )
        return _Verdict(
            findings,
            f"The final draft was not written ({c.outcome_note()}); the edited structure of pass "
            f"{number} was delivered as it stands, so its paragraphs are the structure's and "
            "FD-2 to FD-4 have nothing to check (ADR 0012, points 9 and 10).",
        )

    # FD-1: the paragraphs, in order.
    found: Structure | None = None
    try:
        found = segmenter.segment(text, c.outline)
    except HeadingFault as fault:
        findings.append(
            Finding("the final text", "the outline's title and headings", "; ".join(fault.faults))
        )
    if found is not None:
        expected = [(p.kind.value, p.section) for p in edited.structure.paragraphs]
        got = [(p.kind.value, p.section) for p in found.paragraphs]
        if expected != got:
            index = next(
                (i for i, (a, b) in enumerate(zip(expected, got, strict=False)) if a != b),
                min(len(expected), len(got)),
            )
            findings.append(
                Finding(
                    "the final text",
                    f"the {len(expected)} paragraphs of pass {number}, in order",
                    f"{len(got)} paragraphs, differing from paragraph {index}",
                )
            )
        if _anchor_texts(found) != _anchor_texts(edited.structure):
            findings.append(
                Finding("the final text", "the edited work's title and headings", "others")
            )

    # FD-4: one measurement, within tolerance, or the fallback noted.
    measured = c.record.final_measurement
    fallback = ""
    if measured is None:
        findings.append(Finding("final.json measurement", "the final text measured once", "none"))
    else:
        if found is not None and _sentence_texts(measured.structure) != _sentence_texts(found):
            findings.append(
                Finding(
                    "final.json measurement",
                    "a measurement of the delivered text",
                    "a measurement of another text",
                )
            )
        try:
            faults = _final_faults(
                _fresh(measured, c.outline, c.parameters),
                _fresh(edited, c.outline, c.parameters),
                c.parameters,
            )
        except (ValueError, TypeError, AttributeError):
            faults = _final_faults(measured, edited, c.parameters)
        if faults:
            if any(word in note for note in notes for word in _FALLBACK_WORDS):
                fallback = (
                    f" It is outside the tolerance ({'; '.join(faults)}), and the report notes "
                    "the fallback (ADR 0013)."
                )
            else:
                findings.append(
                    Finding(
                        "the final text's measurement",
                        f"within {_num(c.parameters.eps_f)} of pass {number}'s, or a note that "
                        "the stitched text was delivered instead",
                        "; ".join(faults),
                    )
                )
    return _Verdict(
        findings,
        f"The final text has the {len(edited.structure.paragraphs)} paragraphs of pass {number} "
        f"in order, with its title and headings, and was measured once.{fallback}",
    )


# ====================================================================== GL-4, FD-5


def _check_record(c: _Context) -> _Verdict:
    """The run ended with one of the four outcomes, and the report holds every pass and the
    final structure, as the pass files do."""
    findings: list[Finding] = []
    status = c.journal.get("status")
    if status not in ("finished", "cancelled"):
        findings.append(Finding("run.json status", "finished or cancelled", repr(status)))
    report = c.record.report
    if report is None:
        findings.append(Finding("report.json", "a report with the outcome (FD-5)", "none"))
        return _Verdict(findings, "")
    numbers = [entry.number for entry in c.passes]
    if numbers != list(range(1, len(numbers) + 1)):
        findings.append(Finding("passes/", "passes numbered 1, 2, 3, ...", f"{numbers}"))
    reported = [entry.to_dict() for entry in report.passes]
    files = [entry.to_dict() for entry in c.passes]
    if reported != files:
        index = next(
            (i for i, (a, b) in enumerate(zip(files, reported, strict=False)) if a != b),
            min(len(files), len(reported)),
        )
        findings.append(
            Finding(
                "report.json passes",
                f"the {len(files)} pass file(s), as written",
                f"{len(reported)} pass(es), differing from pass {index + 1}",
            )
        )
    final = c.final
    if final is None:
        if report.final is not None:
            findings.append(
                Finding("report.json final", "none, as no text was delivered", "a structure")
            )
    else:
        entry = c.by_number.get(final.get("pass"))
        if report.final is None or entry is None or report.final != entry.measurement:
            findings.append(
                Finding(
                    "report.json final",
                    f"the measurement of pass {final.get('pass')}, the structure delivered",
                    "something else" if report.final is not None else "none",
                )
            )
    if report.outcome is not Outcome.CONVERGED and not report.notes:
        findings.append(
            Finding(
                "report.json notes", f"a note saying why the run is {report.outcome.value}", "none"
            )
        )
    return _Verdict(
        findings,
        f"The run ended {report.outcome.value} ({status}); the report holds all "
        f"{len(c.passes)} pass(es) and the final structure.",
    )


# ====================================================================== HO-4 (ADR 0023)


def _check_fixed(c: _Context) -> _Verdict:
    """The paragraph the run fixed in last place is the last paragraph of every structure of
    the edit loop: each pass's, and the one after each step of each reshuffle. It may lose
    noise sentences, and it is gone only if pruning removed the last of them."""
    named = c.journal.get("fixed_paragraph")
    findings: list[Finding] = []
    if not isinstance(named, str) or not named:
        findings.append(
            Finding(
                "run.json fixed_paragraph",
                "the identifier of the paragraph the structures mark as fixed",
                repr(named),
            )
        )
        return _Verdict(findings, "")
    if not c.passes:
        return _na(f"No structure was recorded ({c.outcome_note()}).")

    # Every structure of the loop, in the order the run made them. ``pruning`` says that the
    # step that made the structure is the only one that can remove a paragraph.
    structures: list[tuple[str, Structure, bool]] = []
    for entry in c.passes:
        structures.append((f"pass {entry.number}", entry.structure, False))
        if entry.pair_table is None or c.discarded(entry):
            continue
        steps = c.steps(entry)
        for step, after in (
            ("reorder", steps.moved),
            ("prune", steps.pruned),
            ("split", steps.divided),
            ("merge", steps.joined),
        ):
            if after is not None:  # the reorder, prune or replay check reports a step that fails
                label = f"pass {entry.number}, after the {step} step"
                structures.append((label, after, step == "prune"))

    removed_at: str | None = None
    for label, structure, pruning in structures:
        marked = [paragraph.id for paragraph in structure.paragraphs if paragraph.fixed]
        if any(paragraph.id == named for paragraph in structure.paragraphs):
            last = structure.paragraphs[-1]
            if removed_at is not None:
                findings.append(
                    Finding(label, f"no paragraph {named}, removed at {removed_at}", "it is back")
                )
            if last.id != named:
                findings.append(
                    Finding(label, f"paragraph {named} as the last paragraph", f"{last.id} is last")
                )
            if marked != [named]:
                findings.append(
                    Finding(
                        label,
                        f"paragraph {named}, and no other, marked as fixed",
                        f"marked: {', '.join(marked) or 'none'}",
                    )
                )
            continue
        if marked:
            findings.append(
                Finding(label, "no paragraph marked as fixed", f"marked: {', '.join(marked)}")
            )
        if removed_at is None:
            removed_at = label
            if not pruning:
                findings.append(
                    Finding(
                        label,
                        f"paragraph {named}, which only the prune step can remove, with its "
                        "last sentence",
                        "no such paragraph",
                    )
                )
    summary = (
        f"Paragraph {named} was fixed in last place and is the last paragraph of "
        f"{len(structures)} structure(s) of the edit loop: {len(c.passes)} pass(es) and the "
        f"steps of {len(c.reshuffled())} reshuffle(s)."
    )
    if removed_at is not None:
        summary = (
            f"Paragraph {named} was fixed in last place and was the last paragraph of every "
            f"structure of the edit loop until its last sentence was removed as noise "
            f"({removed_at}); it is in no structure after that."
        )
    return _Verdict(findings, summary)


# ====================================================================== the list


CHECKS: tuple[Check, ...] = (
    Check(
        "sequence",
        ("GL-1", "DR-1"),
        "The outline came before the draft, a pass before the final text, and the draft "
        "covered every heading and key point",
        ("ADR 0012 (a first measurement that fails is Rejected; redrafts)",),
        _check_sequence,
    ),
    Check(
        "replay",
        ("GL-2",),
        "Replaying each pass through the Restructurer gives the recorded next structure",
        ("ADR 0008 (tolerances, large sections)", "ADR 0012 (redrafted paragraphs)"),
        _check_replay,
    ),
    Check(
        "scores",
        ("GL-3", "IF-1"),
        "Every recorded score is on its scale and the title's disjointedness is 1",
        ("ADR 0010 (the -1 to 3 utility scale; fixed scores for titles and headings)",),
        _check_scores,
    ),
    Check(
        "headings-and-sentences",
        ("PL-3", "RS-5"),
        "Every structure has the user's headings in order, and only sentences of the draft "
        "or a redraft, unchanged",
        ("ADR 0007 (blank-line paragraphs)", "ADR 0012 (redraft identifiers)"),
        _check_anchors,
    ),
    Check(
        "plan-spread",
        ("PL-5", "PL-6"),
        "Each section's share of planned utility matches its share of length; the opening "
        "holds at most rho_open",
        (),
        _check_plan,
    ),
    Check(
        "reasons",
        ("ME-2", "ME-3"),
        "Every score of zero or less has a reason, and a repeat names an earlier sentence",
        ("ADR 0002 (the 'known' reason)", "ADR 0010 (titles and headings)"),
        _check_reasons,
    ),
    Check(
        "reorder",
        ("RS-1",),
        "Reordering never raised total disjointedness, and small sections got their best order "
        "unless it was within the reorder margin",
        (
            "ADR 0008 (1e-9 tolerance; large sections only promise no rise)",
            "ADR 0019 (the reorder margin eps_r; 0 for a record made before it)",
        ),
        _check_reorder,
    ),
    Check(
        "prune",
        ("RS-2",),
        "After pruning no noise sentence is left, except a repeat whose original now follows it",
        ("ADR 0008 (a repeat is judged after reordering; 'known' is always removed)",),
        _check_prune,
    ),
    Check(
        "split-merge",
        ("RS-3", "RS-4"),
        "Splits and merges are the ones the recomputed thresholds call for",
        ("ADR 0008 (1e-9 tolerance; a zero median skips split and merge)",),
        _check_split_merge,
    ),
    Check(
        "stopping",
        ("LP-1", "LP-2", "LP-3"),
        "The stopping condition worked out from the record matches the recorded outcome",
        (
            "ADR 0012 (1e-9 slack; the pass compared with; Rejected without a measurement)",
            "ADR 0016 (key points still missing with no redraft left make the run Partial but "
            "do not stop the loop)",
        ),
        _check_stopping,
    ),
    Check(
        "final-text",
        ("FD-1", "FD-2", "FD-3", "FD-4"),
        "The final text has the structure's paragraphs in order, and its measurement is "
        "within tolerance or the fallback is noted",
        (
            "ADR 0013 (the stitched or rendered fallback)",
            "ADR 0012 (cancelled or failed finalizer)",
        ),
        _check_final,
    ),
    Check(
        "record",
        ("GL-4", "FD-5"),
        "The run ended with one of the four outcomes and its report holds every pass",
        ("ADR 0012 (the record folder)",),
        _check_record,
    ),
)
"""Every check, in the order of the specification's Table 6, then the record check."""

FIXED_PARAGRAPH_CHECK = Check(
    "fixed-paragraph",
    ("HO-4",),
    "The paragraph fixed in last place is the last paragraph of every structure of the edit loop",
    ("ADR 0023 (a paragraph fixed in last place; noise may still be removed from it)",),
    _check_fixed,
)
"""The check added for a run that fixed a paragraph in last place. HO-4 is a requirement of the
persuasive writing flow's specification, not of Table 6; ``check_run`` makes this check after
those of ``CHECKS``, and only for such a run."""
