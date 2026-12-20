"""Conformance of a persuasive run: the checks of the persuasive specification's Table 12, made
from the run folder alone, with no request to a model.

Persuasive specification, Section 9.1 (Table 12) and Section 9.4. ``shannon check`` recognizes a
persuasive run by its record (``record.jsonl`` whose first entry is a ``run_start`` of the type
``persuasive``) and makes, in this order:

1. the checks of the base specification's Table 6 on the edit loop and the final draft
   (``shannon_writer.core.conformance``), exactly as for a run of the outlined type. Those about
   the Planner do not apply (``SKIPPED_BASE_CHECKS``); a run that never reached the edit loop
   has no ``run.json`` and every one of them is reported as not applicable;
2. one check per row of Table 12 (``PERSUASIVE_CHECKS``), named by its requirement codes.

The checks read ``record.jsonl``, ``persuasive-report.json`` (the report's JSON, RC-6) and, for
the final verdict and the hand-over, ``final.json`` and ``run.json`` of the edit loop. Nothing
else, and they call no model::

    from shannon_writer.persuasive.conformance import check_persuasive_run, is_persuasive_run

    if is_persuasive_run(folder):
        result = check_persuasive_run(folder)       # earlier=<an earlier copy of the record>
        for check in result.checks:
            print(check.status, check.code_text, check.title, check.not_checkable)

``replay`` (``persuasive.state``) is one of the checks: it applies the recorded outputs, choices
and draws to a new run state under the rules of the run, and refuses a record that breaks them.
The other checks do not repeat what it enforces; they look at what replay cannot see: what the
Reader was shown, the draws against the seed, the request bounds of the negotiation, the
written parts across outline changes, the truths behind each segment, the pause, the hand-over,
the report and the record itself.

Some of what a row asks is not in the files of a run (what a model did inside itself, what the
Writer was shown, whether a file of the project was written to). A check says so in
``not_checkable``, with the reason, rather than skipping it in silence. ADR 0031 records how
each row is read.
"""

from __future__ import annotations

import json
import random
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from shannon_writer.core.conformance import (
    CHECKS as BASE_CHECKS,
)
from shannon_writer.core.conformance import (
    CheckResult,
    Conformance,
    Finding,
    Status,
    check_record,
)
from shannon_writer.core.controller import RUN_FILE
from shannon_writer.persuasive.handover import FORM, purpose_statement
from shannon_writer.persuasive.parameters import PersuasiveParameters
from shannon_writer.persuasive.record import (
    ACTORS,
    RECORD_FILE,
    Actor,
    Entry,
    EntryKind,
    RecordError,
    read_record,
)
from shannon_writer.persuasive.report import REPORT_JSON
from shannon_writer.persuasive.report import _negotiation as report_negotiation
from shannon_writer.persuasive.state import (
    Replay,
    ReplayError,
    ReplayStep,
    RunState,
    _project_from_snapshot,
    replay,
)
from shannon_writer.projects.check import check_complete
from shannon_writer.projects.model import ProjectContent

__all__ = [
    "PERSUASIVE_CHECKS",
    "SKIPPED_BASE_CHECKS",
    "TYPE_NAME",
    "PersuasiveCheckResult",
    "PersuasiveConformance",
    "check_persuasive_run",
    "compare_copies",
    "is_persuasive_run",
]

TYPE_NAME = "persuasive"

FINAL_FILE = "final.json"
"""The edit loop's final text, in the run folder (``core.controller``)."""

SKIPPED_BASE_CHECKS: Mapping[str, str] = {
    "plan-spread": (
        "it checks the Planner's outline, and a persuasive run has no Planner: its outline is "
        "handed over with its draft (ADR 0029, ADR 0031)"
    ),
}
"""The checks of the base specification that do not apply to a persuasive run, with the reason.
``core.conformance`` already reports ``plan-spread`` as not applicable for a run whose
``run.json`` names the type; this list is what ``shannon check`` prints (ADR 0031)."""

EDITING_BRIEF_FIELDS = frozenset(
    {
        "overall_thought",
        "reader_goal",
        "form",
        "reader",
        "title",
        "sections",
        "key_points",
        "fixed_last",
        "truths",
    }
)
"""The fields of the editing brief (Table 8), as the ``handover`` entry holds them."""

READER_REQUEST_FIELDS = frozenset({"kind", "soul_document", "thesis", "promise", "truths", "text"})
"""What a Reader request may hold: its kind, the soul document and the content of its kind
(Table 6). Anything else, such as an outline or an earlier question, is refused (RL-1)."""

RC6_FIELDS = (
    "project",
    "type",
    "selection",
    "thesis",
    "starting_truth",
    "negotiation",
    "questions",
    "gaps",
    "accepted",
    "pause_reached",
    "draft_verdicts",
    "final_verdict",
    "paragraphs",
    "displaced",
)
"""The fields of ``persuasive-report.json`` that hold the items RC-6 adds to the report."""


# ====================================================================== results


@dataclass(frozen=True)
class PersuasiveCheckResult(CheckResult):
    """A check of Table 12. ``not_checkable`` names what its row asks that the files of a run
    cannot show, each with the reason."""

    not_checkable: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {**super().to_dict(), "not_checkable": list(self.not_checkable)}


@dataclass(frozen=True)
class PersuasiveConformance(Conformance):
    """Every check made on a persuasive run folder: the base checks of the edit loop first, then
    those of Table 12. ``skipped`` lists the base checks that do not apply, with the reason."""

    skipped: tuple[tuple[str, str], ...] = ()
    edited: bool = False
    """Whether the run folder holds the edit loop's record (``run.json``)."""
    base_count: int = 0
    """How many of ``checks`` are the base specification's."""

    @property
    def base_checks(self) -> tuple[CheckResult, ...]:
        return self.checks[: self.base_count]

    @property
    def own_checks(self) -> tuple[CheckResult, ...]:
        return self.checks[self.base_count :]

    def to_dict(self) -> dict[str, Any]:
        return {
            **super().to_dict(),
            "type": TYPE_NAME,
            "edited": self.edited,
            "skipped": [{"name": name, "reason": reason} for name, reason in self.skipped],
        }


# ====================================================================== the entry points


def is_persuasive_run(folder: str | Path) -> bool:
    """True when ``folder`` holds a record whose first entry starts a run of the persuasive type.

    A run of the outlined type has no ``record.jsonl``, so it is never taken for one.
    """
    path = Path(folder) / RECORD_FILE
    if not path.is_file():
        return False
    try:
        with path.open("rb") as handle:
            first = json.loads(handle.readline().decode("utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    return (
        isinstance(first, Mapping)
        and first.get("kind") == EntryKind.RUN_START.value
        and isinstance(first.get("data"), Mapping)
        and first["data"].get("type") == TYPE_NAME
    )


def check_persuasive_run(
    folder: str | Path, earlier: str | Path | None = None
) -> PersuasiveConformance:
    """Make every check on the persuasive run in ``folder``.

    ``earlier`` is an earlier copy of the same record, for RC-2: every entry it holds must be
    in the record unchanged. Raises ``ValueError`` (or a JSON error) only if the edit loop's
    record is there but cannot be read at all, as ``core.conformance.check_record`` does.
    """
    folder = Path(folder)
    run = _Run(folder, None if earlier is None else Path(earlier))
    edited = (folder / RUN_FILE).is_file()
    if edited:
        base = check_record(folder).checks
    else:
        base = tuple(_not_edited(check, run) for check in BASE_CHECKS)
    own = tuple(check.run(run) for check in PERSUASIVE_CHECKS)
    return PersuasiveConformance(
        folder,
        base + own,
        skipped=tuple(SKIPPED_BASE_CHECKS.items()),
        edited=edited,
        base_count=len(base),
    )


def compare_copies(earlier: str | Path, later: str | Path) -> list[Finding]:
    """RC-2 across two copies of one record taken at different times: every whole entry of the
    earlier copy is in the later one, unchanged and at the same place. Empty when they agree."""
    findings: list[Finding] = []
    try:
        before = read_record(earlier)
    except RecordError as error:
        return [Finding(f"the earlier copy {earlier}", "a record that can be read", str(error))]
    try:
        after = read_record(later).entries
    except RecordError as error:
        return [Finding(f"the record {later}", "a record that can be read", str(error))]
    for entry in before.entries:
        if entry.seq > len(after):
            findings.append(
                Finding(
                    f"entry {entry.seq} ({entry.kind.value})",
                    "every entry of the earlier copy still in the record",
                    f"the record ends at entry {len(after)}",
                )
            )
            break
        now = after[entry.seq - 1]
        if now.to_dict() != entry.to_dict():
            findings.append(
                Finding(
                    f"entry {entry.seq} ({entry.kind.value})",
                    "the entry as the earlier copy holds it",
                    f"it was changed: {_show_change(entry.to_dict(), now.to_dict())}",
                )
            )
    return findings


def _not_edited(check: Any, run: _Run) -> CheckResult:
    """A base check on a run that never reached the edit loop: there is nothing for it."""
    outcome = run.run_end.data.get("outcome") if run.run_end is not None else None
    reason = run.run_end.data.get("reason") if run.run_end is not None else None
    ended = f"the run ended {outcome or 'without a run_end'}"
    if reason:
        ended += f" ({reason})"
    return CheckResult(
        check.name,
        check.codes,
        check.title,
        Status.NOT_APPLICABLE,
        f"The draft never reached the edit loop: {ended} before the hand-over, so there is no "
        f"edit-loop record ({RUN_FILE}) to check.",
        (),
        check.basis,
    )


# ====================================================================== what the checks share


class _Run:
    """The run folder, read once, with what several checks need worked out."""

    def __init__(self, folder: Path, earlier: Path | None = None) -> None:
        self.folder = folder
        self.path = folder / RECORD_FILE
        self.earlier = earlier
        self.read_error: str | None = None
        self.cut_short: str | None = None
        try:
            contents = read_record(self.path)
            self.entries: tuple[Entry, ...] = contents.entries
            self.cut_short = contents.cut_short
        except RecordError as error:
            self.read_error = str(error)
            self.entries = ()
        first = self.entries[0] if self.entries else None
        self.start: Mapping[str, Any] = (
            first.data if first is not None and first.kind is EntryKind.RUN_START else {}
        )
        project = self.start.get("project")
        self.snapshot: ProjectContent | None = (
            _project_from_snapshot(project) if isinstance(project, Mapping) else None
        )
        try:
            self.parameters = PersuasiveParameters.from_dict(self.start.get("parameters") or {})
        except (ValueError, TypeError):
            self.parameters = PersuasiveParameters()
        self.truth_ids: list[str] = (
            [] if self.snapshot is None else [t.id for t in self.snapshot.truths]
        )

        # Replay, and the steps it rebuilt before it stopped, if it stopped.
        self.replayed: Replay | None = None
        self.replay_error: ReplayError | None = None
        self.steps: dict[int, ReplayStep] = {}
        if self.entries:
            try:
                self.replayed = replay(self.entries)
                steps = self.replayed.steps
            except ReplayError as error:
                self.replay_error = error
                steps = self._steps_before(error.seq)
            self.steps = {step.seq: step for step in steps}

        self.report, self.report_error = _load_json(folder / REPORT_JSON)
        final, _ = _load_json(folder / FINAL_FILE)
        text = None if final is None else final.get("text")
        self.final_text: str | None = text if isinstance(text, str) else None
        self.run_json, _ = _load_json(folder / RUN_FILE)

        self.request_kinds: dict[int, str] = {
            e.seq: str(e.data.get("kind"))
            for e in self.entries
            if e.kind is EntryKind.READER_REQUEST
        }
        self.selection: Mapping[str, Any] | None = next(
            (e.data for e in self.entries if e.kind is EntryKind.SELECTION), None
        )
        self.agreement: Entry | None = self._first(EntryKind.AGREEMENT)
        self.handover: Entry | None = self._first(EntryKind.HANDOVER)
        ends = self.of(EntryKind.RUN_END)
        self.run_end: Entry | None = ends[-1] if ends else None
        self.title: Entry | None = next(
            (e for e in self.of(EntryKind.SEGMENT) if e.data.get("part") == "title"), None
        )
        self.conclusion: Entry | None = next(
            (e for e in self.of(EntryKind.SEGMENT) if e.data.get("part") == "conclusion"), None
        )

    def _steps_before(self, seq: int) -> tuple[ReplayStep, ...]:
        """The steps replay rebuilt before the entry it refused."""
        if seq <= 1:
            return ()
        try:
            return replay(self.entries[: seq - 1]).steps
        except ReplayError:
            return ()

    def _first(self, kind: EntryKind) -> Entry | None:
        return next((e for e in self.entries if e.kind is kind), None)

    def of(self, *kinds: EntryKind) -> list[Entry]:
        return [e for e in self.entries if e.kind in kinds]

    def index(self, entry: Entry | None) -> int:
        """The position of ``entry`` in the record; past the end for ``None``."""
        return len(self.entries) if entry is None else entry.seq - 1

    def request_of(self, answer: Entry) -> str | None:
        """The kind of the Reader request an answer refers to."""
        return self.request_kinds.get(answer.refs[0]) if answer.refs else None

    def article_before(self, entry: Entry) -> str | None:
        """The article as replay rebuilt it just before ``entry``; ``None`` if replay never got
        that far."""
        if entry.seq == 1:
            return ""
        step = self.steps.get(entry.seq - 1)
        return None if step is None else step.article

    @property
    def soul_document(self) -> str | None:
        if self.snapshot is None or self.selection is None:
            return None
        persona = self.snapshot.persona(str(self.selection.get("persona")))
        return None if persona is None else persona.soul_document

    def truth_dict(self, identifier: str) -> dict[str, Any] | None:
        truth = None if self.snapshot is None else self.snapshot.truth(identifier)
        if truth is None:
            return None
        return {"id": truth.id, "statement": truth.statement, "source": truth.source}

    @property
    def final_state(self) -> RunState | None:
        return None if self.replayed is None else self.replayed.state


def _load_json(path: Path) -> tuple[dict[str, Any] | None, str | None]:
    if not path.is_file():
        return None, f"{path.name} is missing"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        return None, f"{path.name} cannot be read ({error})"
    if not isinstance(value, dict):
        return None, f"{path.name} is not a JSON object"
    return value, None


def _where(entry: Entry, detail: str = "") -> str:
    where = f"entry {entry.seq} ({entry.kind.value})"
    return f"{where} {detail}" if detail else where


def _short(value: Any, limit: int = 90) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _ids(parts: Iterable[Any]) -> list[str]:
    return [str(p.get("id")) if isinstance(p, Mapping) else str(p) for p in parts]


def _show_change(before: Any, after: Any) -> str:
    """Where two JSON values first differ, briefly."""
    if isinstance(before, Mapping) and isinstance(after, Mapping):
        for key in [*before, *(k for k in after if k not in before)]:
            if before.get(key) != after.get(key):
                return f"{key}: {_show_change(before.get(key), after.get(key))}"
    if isinstance(before, str) and isinstance(after, str):
        return _text_difference(before, after)
    return f"{_short(before)} became {_short(after)}"


def _text_difference(expected: str, found: str) -> str:
    """The first line at which two texts differ."""
    want, got = expected.split("\n"), found.split("\n")
    for number, (a, b) in enumerate(zip(want, got, strict=False), start=1):
        if a != b:
            return f"line {number} is {_short(b)!r} where {_short(a)!r} was expected"
    if len(got) > len(want):
        extra = next((line for line in got[len(want) :] if line.strip()), "")
        return f"{len(got) - len(want)} more line(s), beginning {_short(extra)!r}"
    if len(want) > len(got):
        return f"{len(want) - len(got)} line(s) fewer than expected"
    return "the same text"


@dataclass(frozen=True)
class _Verdict:
    findings: list[Finding]
    summary: str
    applies: bool = True


def _na(reason: str) -> _Verdict:
    return _Verdict([], reason, applies=False)


@dataclass(frozen=True)
class PersuasiveCheck:
    """One row of Table 12: its name, its codes, what it looks at, and the function that makes
    it. ``not_checkable`` is what the row asks that the files of a run cannot show."""

    name: str
    codes: tuple[str, ...]
    title: str
    function: Callable[[_Run], _Verdict]
    not_checkable: tuple[str, ...] = ()
    basis: tuple[str, ...] = field(default=())

    def run(self, run: _Run) -> PersuasiveCheckResult:
        if run.read_error is not None and self.name != "record":
            verdict = _na(
                "The record could not be read, so this check could not be made; the record "
                "check (RC-2, RC-3) says why."
            )
        else:
            try:
                verdict = self.function(run)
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
        return PersuasiveCheckResult(
            self.name,
            self.codes,
            self.title,
            status,
            verdict.summary,
            tuple(verdict.findings),
            self.basis,
            () if self.name == "record" and run.earlier is not None else self.not_checkable,
        )


# ====================================================================== PJ-1, PJ-3, WT-1


def _check_run_start(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    entries = r.entries
    if not entries:
        return _Verdict(
            [Finding("the record", "a run_start entry first", "an empty record")],
            "The record holds no entry.",
        )
    first = entries[0]
    if first.kind is not EntryKind.RUN_START:
        findings.append(Finding(_where(first), "the first entry to be run_start", first.kind.value))
    for extra in r.of(EntryKind.RUN_START)[1:]:
        findings.append(Finding(_where(extra), "one run_start, the first entry", "a second one"))
    start = r.start
    if start.get("type") != TYPE_NAME:
        findings.append(
            Finding("entry 1 (run_start) type", f"the type {TYPE_NAME!r}", repr(start.get("type")))
        )
    project = start.get("project")
    if not isinstance(project, Mapping):
        findings.append(Finding("entry 1 (run_start) project", "the project's snapshot", "none"))
        return _Verdict(findings, "The run_start entry names no project.")
    name, version = project.get("name"), project.get("version")
    if not isinstance(name, str) or not name.strip():
        findings.append(
            Finding("entry 1 (run_start) project.name", "the project's name", repr(name))
        )
    assert r.snapshot is not None
    if version != r.snapshot.version:
        findings.append(
            Finding(
                "entry 1 (run_start) project.version",
                f"the version of the content recorded beside it, {r.snapshot.version}",
                repr(version),
            )
        )
    for key in ("parameters", "models", "attended", "fixed", "seed"):
        if key not in start:
            findings.append(Finding("entry 1 (run_start)", f"the field {key}", "none"))
    models = start.get("models")
    if not isinstance(models, Mapping) or not {"writer", "reader"} <= set(models):
        findings.append(
            Finding("entry 1 (run_start) models", "the model of the writer and the reader", "none")
        )

    # PJ-3: completeness is checked right after run_start, before any request to a model.
    problems = check_complete(r.snapshot, TYPE_NAME, r.parameters.min_truths)
    rest = entries[1:]
    incomplete_end = [
        e for e in r.of(EntryKind.RUN_END) if e.data.get("reason") == "incomplete project"
    ]
    if problems:
        end = rest[0] if len(rest) == 1 else None
        if (
            end is None
            or end.kind is not EntryKind.RUN_END
            or end.data.get("outcome") != "rejected"
            or end.data.get("reason") != "incomplete project"
        ):
            findings.append(
                Finding(
                    "entry 2",
                    "the project is incomplete in its recorded content "
                    f"({problems[0]}), so only a run_end, Rejected for an incomplete project, "
                    "after run_start",
                    ", ".join(e.kind.value for e in rest[:4]) or "nothing",
                )
            )
    elif incomplete_end:
        findings.append(
            Finding(
                _where(incomplete_end[0]),
                "no 'incomplete project' outcome: the recorded content is complete",
                "the reason 'incomplete project'",
            )
        )
    summary = (
        f"run_start names the project {_short(name, 40)!r}, version {version}, which is the "
        f"version of the content it records, and the type {start.get('type')!r}; "
        + (
            "the recorded content is not complete, and the run ended at once."
            if problems
            else "the recorded content is complete for the type."
        )
    )
    return _Verdict(findings, summary)


# ====================================================================== PJ-4


def _check_human(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    attended = r.start.get("attended")
    pauses = 0
    for e in r.entries:
        if e.actor is Actor.HUMAN and e.kind is not EntryKind.PAUSE:
            findings.append(Finding(_where(e), "only a pause answered by a human", "a human entry"))
        if e.kind is not EntryKind.PAUSE:
            continue
        pauses += 1
        choice = e.data.get("choice")
        if e.data.get("attended") != attended:
            findings.append(
                Finding(
                    _where(e, "attended"),
                    f"{attended!r}, as run_start records it",
                    repr(e.data.get("attended")),
                )
            )
        if not attended and (e.actor is Actor.HUMAN or choice is not None):
            findings.append(
                Finding(
                    _where(e),
                    "in an unattended run, a pause nobody answered (actor controller, choice "
                    "null, so wrap up)",
                    f"actor {e.actor.value}, choice {choice!r}",
                )
            )
        elif attended and (e.actor is Actor.HUMAN) != (choice is not None):
            findings.append(
                Finding(
                    _where(e),
                    "a choice from the human, or none from the controller",
                    f"actor {e.actor.value}, choice {choice!r}",
                )
            )
    mode = "attended" if attended else "unattended"
    return _Verdict(
        findings,
        f"An {mode} run; {pauses} pause(s), and no other entry from a human.",
    )


# ====================================================================== PJ-6, PJ-7


def _check_project(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    if r.snapshot is None:
        return _na("run_start records no project.")
    snapshot = r.snapshot
    souls = {p.soul_document for p in snapshot.personas}
    shown = 0

    if r.selection is not None:
        if snapshot.benefit(str(r.selection.get("benefit"))) is None:
            findings.append(
                Finding(
                    "selection benefit",
                    "a benefit of the project",
                    repr(r.selection.get("benefit")),
                )
            )
        if snapshot.persona(str(r.selection.get("persona"))) is None:
            findings.append(
                Finding(
                    "selection persona",
                    "a persona of the project",
                    repr(r.selection.get("persona")),
                )
            )

    def truths_as_recorded(entry: Entry, items: Any, label: str) -> None:
        nonlocal shown
        for item in items or ():
            shown += 1
            identifier = item.get("id") if isinstance(item, Mapping) else item
            expected = r.truth_dict(str(identifier))
            if expected is None or dict(item) != expected:
                findings.append(
                    Finding(
                        _where(entry, label),
                        f"the truth {identifier} as the project's recorded content holds it",
                        _short(item) if expected is not None else "a truth the project lacks",
                    )
                )

    for e in r.of(EntryKind.READER_REQUEST, EntryKind.HANDOVER):
        soul = e.data.get("soul_document" if e.kind is EntryKind.READER_REQUEST else "reader")
        shown += 1
        if soul not in souls:
            findings.append(
                Finding(
                    _where(e, "soul document"),
                    "the soul document of a persona in the project's recorded content",
                    _short(soul),
                )
            )
        truths_as_recorded(e, e.data.get("truths"), "truths")
    if r.handover is not None and r.selection is not None:
        benefit = snapshot.benefit(str(r.selection.get("benefit")))
        goal = r.handover.data.get("reader_goal")
        if benefit is not None and (
            not isinstance(goal, str) or benefit.statement.strip() not in goal
        ):
            findings.append(
                Finding(
                    _where(r.handover, "reader_goal"),
                    f"the benefit {benefit.id} as the project states it",
                    _short(goal),
                )
            )

    # Every truth named anywhere is a truth of the project.
    for e in r.entries:
        for label, ids in _named_truths(e):
            unknown = [t for t in ids if t not in r.truth_ids]
            if unknown:
                findings.append(
                    Finding(_where(e, label), "truths of the project", ", ".join(unknown))
                )

    if r.report is not None:
        recorded = r.report.get("project") or {}
        if recorded.get("version") != snapshot.version or recorded.get("name") != snapshot.name:
            findings.append(
                Finding(
                    f"{REPORT_JSON} project",
                    f"the project of run_start, {snapshot.name!r} version {snapshot.version}",
                    f"{recorded.get('name')!r} version {recorded.get('version')}",
                )
            )
    return _Verdict(
        findings,
        f"{shown} truth(s) and soul document(s) shown to the Reader or handed over, each as the "
        "project's recorded content holds it; every truth named is the project's; no entry "
        "records a change to the project, and the report names the same project and version.",
    )


def _named_truths(e: Entry) -> list[tuple[str, list[str]]]:
    """The truth identifiers an entry names, with where."""
    d = e.data
    found: list[tuple[str, list[str]]] = []
    if e.kind is EntryKind.DRAW:
        found.append(("truth", [str(d.get("truth"))]))
    elif e.kind in (
        EntryKind.PROPOSAL,
        EntryKind.DECISION,
        EntryKind.ORDERING,
        EntryKind.AGREEMENT,
    ):
        found.append(("truths", [str(t) for t in d.get("truths") or ()]))
    elif e.kind is EntryKind.OUTLINE_CHANGE:
        for part in d.get("outline") or ():
            found.append((f"part {part.get('id')}", [str(t) for t in part.get("truths") or ()]))
    elif e.kind in (EntryKind.SEGMENT, EntryKind.REWRITE, EntryKind.REDRAFT):
        found.append(("truths", [str(t) for t in d.get("truths") or ()]))
    elif e.kind is EntryKind.RULING:
        for number, part in enumerate(d.get("new_parts") or (), start=1):
            found.append((f"new part {number}", [str(t) for t in part.get("truths") or ()]))
    return found


# ====================================================================== WT-3, WT-6


def _check_outlined(r: _Run) -> _Verdict:
    return _na(
        "This run is of the persuasive type. The row is about runs of the outlined type: they "
        "have no record.jsonl, and shannon check gives them the base specification's checks "
        "alone, exactly as before this type existed."
    )


# ====================================================================== RL-1, RL-2


def _check_isolation(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    soul = r.soul_document
    promise = None if r.selection is None else r.selection.get("promise")
    thesis: Any = None
    order: list[str] = []
    handed = False
    requests = 0
    uncompared: list[int] = []
    earlier: list[tuple[str, str]] = []  # what the Reader must not see again: (what, text)
    question_number = 0

    for e in r.entries:
        d = e.data
        if e.kind is EntryKind.PROPOSAL:
            thesis = d.get("thesis")
        elif e.kind is EntryKind.DECISION and d.get("thesis"):
            thesis = d.get("thesis")
        elif e.kind is EntryKind.ORDERING:
            order = [str(t) for t in d.get("truths") or ()]
        elif e.kind is EntryKind.AGREEMENT:
            thesis = d.get("thesis")
        elif e.kind is EntryKind.HANDOVER:
            handed = True
        elif e.kind is EntryKind.READER_ANSWER:
            if d.get("question"):
                question_number += 1
                earlier.append((f"earlier question q{question_number}", str(d["question"])))
            for reason in d.get("reasons") or ():
                earlier.append(("earlier answer", str(reason)))
        elif e.kind is EntryKind.RULING and d.get("kind") != "none":
            earlier.append(("ruling", str(d.get("reason") or "")))
        if e.kind is not EntryKind.READER_REQUEST:
            continue

        requests += 1
        kind = d.get("kind")
        extra = sorted(set(d) - READER_REQUEST_FIELDS)
        if extra:
            findings.append(
                Finding(
                    _where(e),
                    f"only the content of a {kind} request (Table 6)",
                    f"also {', '.join(extra)}",
                )
            )
        missing = sorted(READER_REQUEST_FIELDS - set(d))
        if missing:
            findings.append(
                Finding(_where(e), "every field of a Reader request", f"no {', '.join(missing)}")
            )
        if soul is not None and d.get("soul_document") != soul:
            findings.append(
                Finding(
                    _where(e, "soul_document"),
                    "the soul document of the selected persona",
                    _short(d.get("soul_document")),
                )
            )
        if promise is not None and d.get("promise") != promise:
            findings.append(
                Finding(
                    _where(e, "promise"),
                    f"the promise {_short(promise)!r}",
                    _short(d.get("promise")),
                )
            )
        if d.get("thesis") != thesis:
            findings.append(
                Finding(
                    _where(e, "thesis"), f"the thesis {_short(thesis)!r}", _short(d.get("thesis"))
                )
            )

        if kind == "truths":
            want_truths: list[Any] = [r.truth_dict(t) or {"id": t} for t in order]
        else:
            want_truths = []
        if list(d.get("truths") or ()) != want_truths:
            findings.append(
                Finding(
                    _where(e, "truths"),
                    "the selected truths in order" if kind == "truths" else "no truths",
                    ", ".join(_ids(d.get("truths") or ())) or "none",
                )
            )

        text = d.get("text")
        if kind in ("thesis", "truths"):
            want_text: str | None = None
        elif kind == "verdict" and handed:
            want_text = r.final_text
        else:
            want_text = r.article_before(e)
        if kind in ("thesis", "truths"):
            if text is not None:
                findings.append(Finding(_where(e, "text"), "no text", _short(text)))
        elif kind not in ("question", "verdict"):
            findings.append(
                Finding(_where(e, "kind"), "thesis, truths, question or verdict", repr(kind))
            )
        elif want_text is None:
            uncompared.append(e.seq)
        elif text != want_text:
            what = "the final text" if handed else "the article so far, as replay rebuilds it"
            found = _text_difference(want_text, text if isinstance(text, str) else "")
            leaked = [
                f"the {label} {_short(said, 50)!r}"
                for label, said in earlier
                if said and isinstance(text, str) and said in text and said not in want_text
            ]
            if leaked:
                found += "; it holds " + ", ".join(leaked)
            findings.append(Finding(_where(e, "text"), what, found))

        # The other strings may not carry what the Reader said before, or a ruling.
        for label, said in earlier:
            for name in ("thesis", "promise"):
                value = d.get(name)
                if (
                    said
                    and isinstance(value, str)
                    and said in value
                    and said not in str({"thesis": thesis, "promise": promise}[name])
                ):
                    findings.append(Finding(_where(e, name), f"no {label}", _short(said)))

    # RL-2: one answer per request, each to its own request.
    answered: dict[int, int] = {}
    for e in r.of(EntryKind.READER_ANSWER):
        if not e.refs or e.refs[0] not in r.request_kinds:
            findings.append(Finding(_where(e), "the answer to a recorded Reader request", "none"))
            continue
        answered[e.refs[0]] = answered.get(e.refs[0], 0) + 1
    for seq, count in answered.items():
        if count > 1:
            findings.append(
                Finding(f"entry {seq} (reader_request)", "one answer", f"{count} answers")
            )
    summary = (
        f"{requests} Reader request(s), each holding exactly its kind's content: the selected "
        "persona's soul document, the thesis and the promise, the truths in order only for a "
        "truths request, and the text only for a question (the article so far) or a verdict "
        "(the whole draft, or the final text)."
    )
    if uncompared:
        summary += (
            f" The text of {len(uncompared)} request(s) (from entry {uncompared[0]}) could not be "
            "compared, because the record does not replay that far or the final text is missing."
        )
    return _Verdict(findings, summary)


# ====================================================================== RL-5, RC-4


def _check_replay(r: _Run) -> _Verdict:
    if r.replay_error is not None:
        error = r.replay_error
        return _Verdict(
            [
                Finding(
                    f"entry {error.seq} ({error.kind})",
                    "a change the rules of the run allow, and the outline, agreement or gap the "
                    "record rebuilds",
                    error.message,
                )
            ],
            f"Replay stopped at entry {error.seq} of {len(r.entries)}.",
        )
    assert r.replayed is not None
    state = r.replayed.state
    return _Verdict(
        [],
        f"All {len(r.entries)} entries replay: the outline and the article were rebuilt after "
        "each, every recorded outline change, agreement and gap is the one rebuilt, and the "
        f"run ends {state.phase.value} with {len(state.body)} body segment(s).",
    )


# ====================================================================== NG-1, NG-7


def _check_starts(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    draws = r.of(EntryKind.DRAW)
    if not draws:
        return _na("No start was made.")
    seed = r.start.get("seed")
    rng = random.Random(seed) if isinstance(seed, int) and not isinstance(seed, bool) else None
    fixed = (r.start.get("fixed") or {}).get("starting_truth")
    tried: list[str] = []
    for number, e in enumerate(draws, start=1):
        d = e.data
        truth = str(d.get("truth"))
        if d.get("start") != number:
            findings.append(Finding(_where(e, "start"), str(number), repr(d.get("start"))))
        if truth in tried:
            findings.append(Finding(_where(e), "a starting truth not tried before", truth))
        if d.get("fixed"):
            if number != 1 or truth != fixed:
                findings.append(
                    Finding(
                        _where(e),
                        "a fixed starting truth only for the first start, as run_start fixes it",
                        f"start {number}, {truth}",
                    )
                )
        else:
            untried = [t for t in r.truth_ids if t not in tried]
            if list(d.get("candidates") or ()) != untried:
                findings.append(
                    Finding(
                        _where(e, "candidates"),
                        "every untried truth of the project, in project order",
                        ", ".join(d.get("candidates") or ()) or "none",
                    )
                )
            if rng is not None and untried:
                drawn = rng.choice(untried)
                if truth != drawn:
                    findings.append(
                        Finding(
                            _where(e),
                            f"{drawn}, the truth random.Random(seed) draws from the candidates",
                            truth,
                        )
                    )
        tried.append(truth)
        following = next((x for x in r.entries[e.seq :] if x.kind not in (EntryKind.RETRY,)), None)
        if following is not None and following.kind not in (EntryKind.FAULT, EntryKind.RUN_END):
            if following.kind is not EntryKind.PROPOSAL or list(following.refs) != [e.seq]:
                findings.append(
                    Finding(
                        _where(following),
                        f"the proposal of start {number}, referring to its draw",
                        following.kind.value,
                    )
                )
    limit = r.parameters.max_starts
    if len(draws) > limit:
        findings.append(
            Finding(_where(draws[limit]), f"at most {limit} starts", f"start {len(draws)}")
        )
    if r.run_end is not None and r.run_end.data.get("reason") == "no agreement":
        left = [t for t in r.truth_ids if t not in tried]
        if r.agreement is not None or (len(draws) < limit and left):
            findings.append(
                Finding(
                    _where(r.run_end),
                    f"'no agreement' only after {limit} starts or when no untried truth remains",
                    f"{len(draws)} start(s), {len(left)} truth(s) untried",
                )
            )
    return _Verdict(
        findings,
        f"{len(draws)} start(s) of at most {limit}, each from a truth not tried before; every "
        "drawn truth is the one the run's seed draws from the untried truths.",
    )


# ====================================================================== NG-3 to NG-6


def _starts(r: _Run) -> list[list[Entry]]:
    """The entries of each start: from its draw to the next draw, the agreement or the end."""
    starts: list[list[Entry]] = []
    for e in r.entries:
        if e.kind is EntryKind.DRAW:
            starts.append([e])
        elif e.kind in (EntryKind.AGREEMENT, EntryKind.OUTLINE_CHANGE, EntryKind.SEGMENT):
            if starts and starts[-1][-1].kind is not EntryKind.AGREEMENT:
                starts[-1].append(e)
            if e.kind is not EntryKind.AGREEMENT:
                break
        elif starts and starts[-1][-1].kind is not EntryKind.AGREEMENT:
            starts[-1].append(e)
    return starts


def _check_negotiation(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    starts = _starts(r)
    if not starts:
        return _na("No start was made.")
    limit = r.parameters.max_rounds
    for entries in starts:
        number = entries[0].data.get("start")
        rounds = {"thesis": 0, "truths": 0}
        accepted: Any = None
        for i, e in enumerate(entries):
            if e.kind is EntryKind.READER_REQUEST and e.data.get("kind") in rounds:
                kind = str(e.data["kind"])
                rounds[kind] += 1
                if rounds[kind] == limit + 1:
                    findings.append(
                        Finding(
                            _where(e),
                            f"at most {limit} {kind} requests in start {number}",
                            f"request {rounds[kind]}",
                        )
                    )
                if kind == "thesis" and rounds["truths"]:
                    findings.append(
                        Finding(_where(e), "no thesis request once the truths were asked", "one")
                    )
                if kind == "truths" and e.data.get("thesis") != accepted:
                    findings.append(
                        Finding(
                            _where(e, "thesis"),
                            "the thesis the Reader accepted, unchanged across the truths requests",
                            _short(e.data.get("thesis")),
                        )
                    )
            elif e.kind is EntryKind.READER_ANSWER and r.request_of(e) in rounds:
                kind = str(r.request_of(e))
                verdict = e.data.get("verdict")
                if verdict == "yes" and kind == "thesis":
                    accepted = r.entries[e.refs[0] - 1].data.get("thesis")
                if verdict != "no":
                    continue
                if not e.data.get("reasons"):
                    findings.append(Finding(_where(e), "reasons with a no", "none"))
                wanted = EntryKind.DECISION if kind == "thesis" else EntryKind.ORDERING
                following = next(
                    (x for x in entries[i + 1 :] if x.kind is not EntryKind.RETRY),
                    None,
                ) or next((x for x in r.entries[e.seq :] if x.kind is not EntryKind.RETRY), None)
                if following is None or following.kind in (EntryKind.FAULT, EntryKind.RUN_END):
                    continue
                if following.kind is not wanted or list(following.refs) != [e.seq]:
                    findings.append(
                        Finding(
                            _where(following),
                            f"the Writer's {wanted.value} after the no of entry {e.seq}",
                            following.kind.value,
                        )
                    )
            elif e.kind is EntryKind.AGREEMENT and e.data.get("thesis") != accepted:
                findings.append(
                    Finding(
                        _where(e, "thesis"),
                        "the thesis the Reader accepted",
                        _short(e.data.get("thesis")),
                    )
                )
    return _Verdict(
        findings,
        f"{len(starts)} start(s): each with at most {limit} thesis and {limit} truths requests; "
        "every no has reasons and is followed by the Writer's decision or ordering; the thesis "
        "is unchanged across the truths requests.",
    )


# ====================================================================== NG-8, WL-1


def _check_agreement(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    loop_kinds = (
        EntryKind.SEGMENT,
        EntryKind.OUTLINE_CHANGE,
        EntryKind.REWRITE,
        EntryKind.RULING,
        EntryKind.PAUSE,
        EntryKind.HANDOVER,
    )
    agreed_at = r.index(r.agreement)
    for e in r.entries[:agreed_at]:
        if e.kind in loop_kinds or r.request_kinds.get(e.seq) in ("question", "verdict"):
            findings.append(
                Finding(_where(e), "nothing of the writing loop before the agreement", e.kind.value)
            )
    if r.agreement is None:
        if findings:
            return _Verdict(findings, "There is no agreement, yet the writing loop began.")
        return _na("No agreement was reached, and nothing was written.")

    truths = [str(t) for t in r.agreement.data.get("truths") or ()]
    after = r.entries[agreed_at + 1 :]
    change = next((e for e in after if e.kind is EntryKind.OUTLINE_CHANGE), None)
    want = [
        {"id": f"p{n}", "origin": "proof", "truths": [t], "question": None, "heading": None}
        for n, t in enumerate(truths, start=1)
    ]
    if change is None:
        if any(e.kind is EntryKind.SEGMENT for e in after):
            findings.append(Finding("after the agreement", "the starting outline", "none"))
    else:
        d = change.data
        if (
            d.get("change") != "start"
            or list(d.get("outline") or ()) != want
            or d.get("pointer") != 0
            or list(change.refs) != [r.agreement.seq]
        ):
            findings.append(
                Finding(
                    _where(change),
                    "the starting outline: one proof step per agreed truth, in order "
                    f"({', '.join(truths)}), referring to the agreement",
                    f"{d.get('change')}: "
                    + ", ".join(
                        f"{p.get('id')} {'/'.join(p.get('truths') or ())}"
                        for p in d.get("outline") or ()
                    ),
                )
            )
    segments = [e for e in after if e.kind is EntryKind.SEGMENT]
    if segments and segments[0].data.get("part") != "title":
        findings.append(
            Finding(_where(segments[0]), "the title first", f"part {segments[0].data.get('part')}")
        )
    titles = [e for e in segments if e.data.get("part") == "title"]
    for extra in titles[1:]:
        findings.append(Finding(_where(extra), "one title", "a second"))
    for title in titles[:1]:
        if title.data.get("truths") or title.data.get("heading") is not None:
            findings.append(
                Finding(_where(title), "a title with no heading and no truths", _short(title.data))
            )
    return _Verdict(
        findings,
        f"Nothing was written before the agreement of start {r.agreement.data.get('start')}; "
        f"the starting outline is its {len(truths)} truth(s) in the agreed order, and the first "
        "segment is the title.",
    )


# ====================================================================== WL-2, WL-3


def _check_consulting(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    if r.title is None:
        return _na("No title was written, so the writing loop never began.")
    consulting = True
    at_start = True  # consulting when the current stretch (since the last segment) began
    count = 0
    fault = False
    stretches = 0
    ended = False
    for e in r.entries[r.title.seq :]:
        if ended:
            if r.request_kinds.get(e.seq) == "question":
                findings.append(
                    Finding(_where(e), "no question request after the conclusion", "one")
                )
            continue
        if e.kind is EntryKind.PAUSE and e.data.get("choice") != "continue":
            consulting = False
        elif e.kind is EntryKind.FAULT:
            consulting, fault = False, True
        elif r.request_kinds.get(e.seq) == "question":
            count += 1
            if not at_start:
                findings.append(
                    Finding(
                        _where(e),
                        "no question once consulting ended (a wrap up, a stop or a fault)",
                        "a question request",
                    )
                )
        is_segment = e.kind is EntryKind.SEGMENT
        if not (is_segment or e.kind in (EntryKind.HANDOVER, EntryKind.RUN_END)):
            continue
        stretches += 1
        if at_start and count != 1 and not (fault and count == 0):
            what = f"segment {e.data.get('part')}" if is_segment else e.kind.value
            findings.append(
                Finding(
                    _where(e),
                    f"exactly one question request (one consultation) before {what}, since the "
                    "segment before it",
                    f"{count}",
                )
            )
        if not is_segment or e.data.get("part") == "conclusion":
            ended = True
        count, fault, at_start = 0, False, consulting
    return _Verdict(
        findings,
        f"{stretches} stretch(es) between segments: while consulting, each has exactly one "
        "question request and one segment; none after consulting ended.",
    )


# ====================================================================== WL-4, RU-5, RU-6


def _check_outline_changes(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    g = r.parameters.answers_per_question
    outline: list[dict[str, Any]] | None = None
    written = 0
    ruling: Entry | None = None
    changes = 0
    for e in r.entries:
        d = e.data
        if e.kind is EntryKind.RULING:
            ruling = e
            if d.get("kind") == "accept" and len(d.get("new_parts") or ()) > g:
                findings.append(
                    Finding(
                        _where(e), f"an accept of at most {g} part(s)", f"{len(d['new_parts'])}"
                    )
                )
        elif e.kind is EntryKind.SEGMENT and d.get("part") not in ("title", "conclusion"):
            written += 1
        if e.kind is not EntryKind.OUTLINE_CHANGE:
            continue
        changes += 1
        new = [dict(p) for p in d.get("outline") or ()]
        parts = [str(p) for p in d.get("parts") or ()]
        pointer = d.get("pointer")
        if pointer != written:
            findings.append(
                Finding(
                    _where(e, "pointer"), f"{written}, the body segments written", repr(pointer)
                )
            )
        kind = d.get("change")
        if outline is not None:
            if new[:written] != outline[:written]:
                findings.append(
                    Finding(
                        _where(e),
                        "the written parts unchanged, in order: "
                        + (", ".join(_ids(outline[:written])) or "none"),
                        ", ".join(_ids(new[:written])) or "none",
                    )
                )
            old_planned = _ids(outline[written:])
            new_ids = _ids(new)
            if kind in ("add", "move"):
                if new_ids[written : written + len(parts)] != parts:
                    findings.append(
                        Finding(
                            _where(e),
                            f"the {'new' if kind == 'add' else 'moved'} part(s) "
                            f"{', '.join(parts)} directly after the pointer ({written})",
                            ", ".join(new_ids[written:]) or "nothing planned",
                        )
                    )
                rest = [p for p in old_planned if p not in parts]
                if [p for p in new_ids[written:] if p not in parts] != rest:
                    findings.append(
                        Finding(
                            _where(e),
                            "the other planned parts in their order: "
                            + (", ".join(rest) or "none"),
                            ", ".join(p for p in new_ids[written:] if p not in parts) or "none",
                        )
                    )
            if kind == "add":
                rd = {} if ruling is None else ruling.data
                if rd.get("kind") != "accept":
                    findings.append(
                        Finding(_where(e), "an added part after an accept", repr(rd.get("kind")))
                    )
                if len(parts) > g:
                    findings.append(
                        Finding(_where(e), f"at most {g} part(s) added", str(len(parts)))
                    )
                for part in new:
                    if part.get("id") in parts and (
                        part.get("origin") != "answer" or part.get("question") != rd.get("question")
                    ):
                        findings.append(
                            Finding(
                                _where(e, f"part {part.get('id')}"),
                                f"an answer to {rd.get('question')}",
                                f"{part.get('origin')} to {part.get('question')}",
                            )
                        )
            elif kind == "move":
                rd = {} if ruling is None else ruling.data
                if rd.get("kind") != "planned" or parts != [rd.get("part")]:
                    findings.append(
                        Finding(
                            _where(e),
                            "the part a planned ruling named, moved",
                            f"{', '.join(parts)} after a {rd.get('kind')} ruling",
                        )
                    )
                if parts and parts[0] not in old_planned:
                    findings.append(
                        Finding(_where(e), "a planned part moved", f"{parts[0]}, not planned")
                    )
            elif kind == "reorder":
                if sorted(new_ids[written:]) != sorted(old_planned):
                    findings.append(
                        Finding(
                            _where(e),
                            "the same planned parts in a new order: " + ", ".join(old_planned),
                            ", ".join(new_ids[written:]),
                        )
                    )
            elif kind == "start":
                findings.append(Finding(_where(e), "one starting outline", "a second"))
        outline = new
    if changes == 0:
        return _na("The outline was never set.")
    return _Verdict(
        findings,
        f"{changes} outline change(s): the written parts never changed; every added or moved "
        f"part went directly after the pointer, and no accept added more than {g} part(s).",
    )


# ====================================================================== WL-5, WL-6, EN-3


def _check_segments(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    parts: dict[str, Mapping[str, Any]] = {}
    latest: dict[str, list[str]] = {}
    counted = 0

    def within_body(entry: Entry) -> None:
        if "conclusion" not in latest:
            return
        body = {t for part, ts in latest.items() if part != "conclusion" for t in ts}
        outside = [t for t in latest["conclusion"] if t not in body]
        if outside:
            findings.append(
                Finding(
                    _where(entry),
                    "the conclusion resting only on truths a body segment rests on",
                    f"also {', '.join(outside)}",
                )
            )

    for e in r.entries:
        d = e.data
        if e.kind is EntryKind.OUTLINE_CHANGE:
            parts = {str(p.get("id")): p for p in d.get("outline") or ()}
            continue
        if e.kind not in (EntryKind.SEGMENT, EntryKind.REWRITE):
            continue
        part = str(d.get("part"))
        truths = [str(t) for t in d.get("truths") or ()]
        if part == "title":
            continue
        counted += 1
        if not truths:
            findings.append(Finding(_where(e, f"part {part}"), "a non-empty set of truths", "none"))
        unknown = [t for t in truths if t not in r.truth_ids]
        if unknown:
            findings.append(
                Finding(
                    _where(e, f"part {part}"),
                    "truths of the project's recorded content",
                    ", ".join(unknown),
                )
            )
        if part != "conclusion":
            planned = parts.get(part)
            if planned is None:
                findings.append(
                    Finding(_where(e), "a part of the outline, its purpose", f"part {part}")
                )
            elif planned.get("origin") not in ("proof", "answer") or (
                planned.get("origin") == "answer" and not planned.get("question")
            ):
                findings.append(
                    Finding(
                        _where(e),
                        "a purpose: a proof step, or the answer to a named question",
                        _short(planned),
                    )
                )
        latest[part] = truths
        within_body(e)
    return _Verdict(
        findings,
        f"{counted} body segment(s), conclusion and rewrite(s): each names at least one truth, "
        "all of them the project's, and each body segment carries the purpose of its part; the "
        "conclusion rests only on truths the body rests on.",
    )


# ====================================================================== RU-1 to RU-3


def _check_rulings(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    asked: dict[str, Entry] = {}  # question id -> its answer
    texts: dict[str, str] = {}
    rulings: dict[str, list[Entry]] = {}
    strengthened: set[str] = set()
    number = 0
    answers = [e for e in r.of(EntryKind.READER_ANSWER) if r.request_of(e) == "question"]
    for answer in answers:
        if answer.data.get("question"):
            number += 1
            asked[f"q{number}"] = answer
            texts[f"q{number}"] = str(answer.data["question"])
    by_answer = {a.seq: qid for qid, a in asked.items()}

    for e in r.of(EntryKind.RULING):
        d = e.data
        kind = d.get("kind")
        if not str(d.get("reason") or "").strip():
            findings.append(Finding(_where(e), "a reason", "none"))
        ref = e.refs[0] if e.refs else None
        if kind == "none":
            answer = r.entries[ref - 1] if ref else None
            if (
                answer is None
                or answer.kind is not EntryKind.READER_ANSWER
                or r.request_of(answer) != "question"
                or answer.data.get("question")
            ):
                findings.append(
                    Finding(
                        _where(e),
                        "none only for a consultation with no question",
                        f"refers to {ref}",
                    )
                )
            continue
        question = d.get("question")
        if ref not in by_answer or by_answer[ref] != question:
            findings.append(
                Finding(
                    _where(e),
                    f"a ruling on the question it refers to ({by_answer.get(ref, 'none')})",
                    repr(question),
                )
            )
        rulings.setdefault(str(question), []).append(e)
        if kind in ("strengthen", "repeat"):
            named = str(d.get("earlier"))
            if named not in asked or asked[named].seq >= asked.get(str(question), e).seq:
                findings.append(Finding(_where(e, "earlier"), "an earlier question", repr(named)))
                continue
        if kind == "strengthen":
            first = rulings.get(named, [None])[0]
            if first is None or first.data.get("kind") not in ("accept", "planned"):
                findings.append(
                    Finding(
                        _where(e, "earlier"),
                        f"{named} answered: ruled accept or planned",
                        "ruled " + (str(first.data.get("kind")) if first else "nothing"),
                    )
                )
            if named in strengthened:
                findings.append(
                    Finding(_where(e), f"{named} strengthened at most once", "a second time")
                )
            strengthened.add(named)
            rewrite = next(
                (x for x in r.entries[e.seq :] if x.kind is EntryKind.REWRITE),
                None,
            )
            if (
                rewrite is None
                or rewrite.data.get("cause") != "strengthen"
                or e.seq not in rewrite.refs
            ):
                findings.append(
                    Finding(_where(e), "the rewrite of the strengthened segment", "none")
                )
    faults = [e.seq for e in r.of(EntryKind.FAULT)]
    for qid, answer in asked.items():
        given = rulings.get(qid, [])
        if len(given) > 1:
            findings.append(Finding(_where(given[1]), f"one ruling on {qid}", f"{len(given)}"))
        elif not given and not any(f > answer.seq for f in faults):
            findings.append(
                Finding(_where(answer), f"a ruling on {qid} ({_short(texts[qid], 40)!r})", "none")
            )
    return _Verdict(
        findings,
        f"{len(asked)} question(s), each with one ruling and a reason; every strengthen names an "
        "earlier question that was answered, and none is strengthened twice.",
    )


# ====================================================================== RU-7


def _check_gaps(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    gap_rulings = [e for e in r.of(EntryKind.RULING) if e.data.get("kind") == "gap"]
    gap_entries = r.of(EntryKind.GAP)
    questions = {str(e.data.get("question")) for e in gap_rulings}
    texts: dict[str, str] = {}
    number = 0
    for e in r.of(EntryKind.READER_ANSWER):
        if r.request_of(e) == "question" and e.data.get("question"):
            number += 1
            texts[f"q{number}"] = str(e.data["question"])
    for ruling in gap_rulings:
        q = str(ruling.data.get("question"))
        want = {"source": "ruling", "question": q, "text": texts.get(q)}
        entry = next((g for g in gap_entries if list(g.refs) == [ruling.seq]), None)
        if entry is None or entry.data != want:
            findings.append(
                Finding(
                    _where(ruling),
                    f"a gap entry for {q} referring to the ruling",
                    "none" if entry is None else _short(entry.data),
                )
            )
    for e in r.of(EntryKind.OUTLINE_CHANGE):
        for part in e.data.get("outline") or ():
            if part.get("question") in questions:
                findings.append(
                    Finding(
                        _where(e, f"part {part.get('id')}"),
                        "no part answering a question ruled a gap",
                        f"it answers {part.get('question')}",
                    )
                )
                questions.discard(part.get("question"))  # report each once
    if gap_entries:
        if r.report is None:
            findings.append(
                Finding(REPORT_JSON, "the report, with every gap", r.report_error or "none")
            )
        else:
            reported = list(r.report.get("gaps") or ())
            for g in gap_entries:
                if g.data not in reported:
                    findings.append(
                        Finding(f"{REPORT_JSON} gaps", f"the gap of entry {g.seq}", "not there")
                    )
    if not gap_rulings and not gap_entries:
        return _na("No question was ruled a gap and no verdict reason was recorded as one.")
    return _Verdict(
        findings,
        f"{len(gap_entries)} gap(s), each recorded and in the report; no part or segment answers "
        "a question ruled a gap.",
    )


# ====================================================================== WL-10, WL-11


def _check_pause(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    every = r.parameters.pause_every
    accepted = 0
    due: tuple[int, int] | None = None  # (the ruling's seq, x)
    wrapped = stopped = False
    pauses = 0
    for e in r.entries:
        if stopped and e.kind is not EntryKind.RUN_END:
            findings.append(Finding(_where(e), "no further stage after stop", e.kind.value))
            continue
        if e.kind is EntryKind.PAUSE:
            pauses += 1
            if due is None:
                findings.append(
                    Finding(
                        _where(e),
                        f"a pause only when an accept brings x to a multiple of {every}",
                        f"x = {accepted}",
                    )
                )
            else:
                if e.data.get("x") != due[1] or list(e.refs) != [due[0]]:
                    findings.append(
                        Finding(
                            _where(e),
                            f"x = {due[1]}, referring to the accept of entry {due[0]}",
                            f"x = {e.data.get('x')}, refs {list(e.refs)}",
                        )
                    )
                due = None
            choice = e.data.get("choice")
            if choice == "stop":
                stopped = True
            elif choice != "continue":
                wrapped = True
            continue
        if due is not None and (
            e.kind in (EntryKind.SEGMENT, EntryKind.RULING, EntryKind.HANDOVER)
            or e.kind is EntryKind.READER_REQUEST
        ):
            findings.append(
                Finding(
                    _where(e), f"the pause first: x reached {due[1]} at entry {due[0]}", "no pause"
                )
            )
            due = None
        if e.kind is EntryKind.RULING and e.data.get("kind") == "accept":
            accepted += 1
            if accepted % every == 0:
                due = (e.seq, accepted)
        if wrapped and r.request_kinds.get(e.seq) == "question":
            findings.append(
                Finding(_where(e), "no consultation after wrap up", "a question request")
            )
    if due is not None and not (
        r.run_end is not None and r.run_end.data.get("reason") in ("fault", "stopped")
    ):
        findings.append(Finding(f"the accept of entry {due[0]}", "a pause after it", "none"))
    if pauses == 0 and not findings:
        return _na(f"x reached {accepted}, never a multiple of {every}: no pause was due.")
    return _Verdict(
        findings,
        f"x reached {accepted}; a pause followed each accept that brought it to a multiple of "
        f"{every}; after wrap up no question was asked, and after stop nothing followed.",
    )


# ====================================================================== EN-4 to EN-6


def _check_verdicts(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    titles = [e for e in r.of(EntryKind.SEGMENT) if e.data.get("part") == "title"]
    for e in r.of(EntryKind.REWRITE):
        if e.data.get("part") == "title":
            findings.append(Finding(_where(e), "the title unchanged", "a rewrite of the title"))
    if r.conclusion is None:
        early = [
            e for e in r.entries[: r.index(r.handover)] if r.request_kinds.get(e.seq) == "verdict"
        ]
        if early:
            findings.append(
                Finding(_where(early[0]), "a verdict only after the conclusion", "one before it")
            )
        if findings:
            return _Verdict(findings, "No conclusion was written.")
        return _na("No conclusion was written, so there was no draft verdict.")
    stretch = r.entries[r.conclusion.seq : r.index(r.handover)]
    verdicts = [e for e in stretch if r.request_kinds.get(e.seq) == "verdict"]
    first_request = next((e for e in stretch if e.kind is EntryKind.READER_REQUEST), None)
    if first_request is not None and first_request.data.get("kind") != "verdict":
        findings.append(
            Finding(
                _where(first_request),
                "a verdict request after the conclusion",
                repr(first_request.data.get("kind")),
            )
        )
    if not verdicts and not any(e.kind is EntryKind.FAULT for e in stretch):
        findings.append(
            Finding(_where(r.conclusion), "a verdict request on the whole draft after it", "none")
        )
    passes = max(0, len(verdicts) - 1)
    if passes > r.parameters.max_revisions:
        findings.append(
            Finding(
                _where(verdicts[r.parameters.max_revisions + 1]),
                f"at most {r.parameters.max_revisions} revision pass(es)",
                f"pass {passes}",
            )
        )
    written = {str(e.data.get("part")) for e in r.of(EntryKind.SEGMENT)}
    last: str | None = None
    for e in stretch:
        if e.kind is EntryKind.SEGMENT:
            findings.append(
                Finding(
                    _where(e), "no segment added after the conclusion", f"part {e.data.get('part')}"
                )
            )
        elif e.kind is EntryKind.READER_ANSWER and r.request_of(e) == "verdict":
            last = str(e.data.get("verdict"))
        elif r.request_kinds.get(e.seq) == "verdict" and last == "yes":
            findings.append(Finding(_where(e), "no verdict after a yes", "another verdict request"))
        elif e.kind is EntryKind.REWRITE:
            part = str(e.data.get("part"))
            if e.data.get("cause") != "revision" or last != "no" or part not in written:
                findings.append(
                    Finding(
                        _where(e),
                        "a revision, after a no, of a segment already written",
                        f"{e.data.get('cause')} of {part} after {last or 'no verdict'}",
                    )
                )
    if r.report is not None and last == "no" and r.report.get("convincing"):
        findings.append(
            Finding(f"{REPORT_JSON} convincing", "false: the last draft verdict was no", "true")
        )
    return _Verdict(
        findings,
        f"{len(verdicts)} verdict request(s) on the draft after the conclusion, so {passes} "
        f"revision pass(es) of at most {r.parameters.max_revisions}; each pass only rewrote "
        f"existing segments, and the title ({len(titles)}) was never rewritten.",
    )


# ====================================================================== HO-1 to HO-5


def _check_handover(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    handovers = r.of(EntryKind.HANDOVER)
    if not handovers:
        if r.of(EntryKind.EDIT_PASS, EntryKind.REDRAFT):
            findings.append(Finding("the record", "a handover before the edit loop", "none"))
            return _Verdict(findings, "The edit loop ran without a hand-over.")
        return _na("The run ended before the hand-over.")
    h = handovers[0]
    for extra in handovers[1:]:
        findings.append(Finding(_where(extra), "one hand-over", "a second"))
    d = h.data
    if set(d) != EDITING_BRIEF_FIELDS:
        missing = sorted(EDITING_BRIEF_FIELDS - set(d))
        extra = sorted(set(d) - EDITING_BRIEF_FIELDS)
        findings.append(
            Finding(
                _where(h),
                "the fields of the editing brief (Table 8)",
                "; ".join(
                    x
                    for x in (
                        f"missing {', '.join(missing)}" if missing else "",
                        f"also {', '.join(extra)}" if extra else "",
                    )
                    if x
                ),
            )
        )
    thesis = None if r.agreement is None else r.agreement.data.get("thesis")
    expected: dict[str, Any] = {
        "overall_thought": thesis,
        "form": FORM,
        "reader": r.soul_document,
        "title": None if r.title is None else str(r.title.data.get("text")).strip(),
        "truths": [r.truth_dict(t) for t in r.truth_ids],
    }
    state = r.final_state
    if state is not None:
        segments = [*state.body, *([state.conclusion] if state.conclusion is not None else [])]
        expected["sections"] = [s.heading.strip() for s in segments if s.heading is not None]
        expected["key_points"] = [
            {"part": s.part, "statement": purpose_statement(state, s), "weight": 1.0}
            for s in state.body
        ]
        expected["fixed_last"] = "conclusion" if state.conclusion is not None else None
    for key, want in expected.items():
        found = d.get(key)
        if key == "key_points" and isinstance(found, list):
            found = [
                {**k, "weight": float(k.get("weight", 0))} for k in found if isinstance(k, Mapping)
            ]
        if found != want:
            findings.append(Finding(_where(h, key), _short(want), _short(found)))
    if d.get("fixed_last") == "conclusion" and r.run_json is not None:
        if not r.run_json.get("fixed_paragraph"):
            findings.append(
                Finding(
                    f"{RUN_FILE} fixed_paragraph",
                    "the conclusion's paragraph fixed in last place for the edit loop (HO-4)",
                    "none",
                )
            )
    keys = {str(k.get("part")) for k in d.get("key_points") or () if isinstance(k, Mapping)}
    for e in r.of(EntryKind.REDRAFT):
        truths = [str(t) for t in e.data.get("truths") or ()]
        if list(e.refs) != [h.seq]:
            findings.append(Finding(_where(e), "a reference to the hand-over", repr(list(e.refs))))
        if not truths or any(t not in r.truth_ids for t in truths):
            findings.append(
                Finding(
                    _where(e, "truths"),
                    "a non-empty set of the project's truths",
                    ", ".join(truths) or "none",
                )
            )
        others = [k for k in e.data.get("key_points") or () if str(k) not in keys]
        if others:
            findings.append(
                Finding(
                    _where(e, "key_points"),
                    "key points of the editing brief",
                    ", ".join(map(str, others)),
                )
            )
    for e in r.of(EntryKind.EDIT_PASS):
        if list(e.refs) != [h.seq] or e.seq < h.seq:
            findings.append(
                Finding(
                    _where(e), "a pass after the hand-over, referring to it", repr(list(e.refs))
                )
            )
    return _Verdict(
        findings,
        "The hand-over holds the fields of Table 8, built from the draft: the thesis, the "
        "benefit, the form, the soul document, the title, the headings in order, one key point "
        "per body segment, the conclusion fixed last (the edit loop's HO-4 check then follows "
        "it through every structure) and the project's truths; every redraft rests on truths.",
    )


# ====================================================================== HO-6, RC-6


def _check_final_and_report(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    passes = r.of(EntryKind.EDIT_PASS)
    asked = False
    if passes and r.final_text is not None:
        after = r.entries[passes[-1].seq :]
        verdict = next((e for e in after if r.request_kinds.get(e.seq) == "verdict"), None)
        if verdict is None:
            findings.append(
                Finding("after the last edit_pass", "a verdict request on the final text", "none")
            )
        else:
            asked = True
            if not any(
                (x.kind is EntryKind.READER_ANSWER or x.kind is EntryKind.FAULT)
                and verdict.seq in x.refs
                for x in after
            ):
                findings.append(
                    Finding(_where(verdict), "its answer recorded, or a fault", "neither")
                )
    if r.report is None:
        findings.append(
            Finding(REPORT_JSON, "the report of the run (RC-6)", r.report_error or "none")
        )
        return _Verdict(findings, "There is no report to check.")
    missing = [key for key in RC6_FIELDS if key not in r.report]
    if missing:
        findings.append(Finding(REPORT_JSON, "every item of RC-6", f"no {', '.join(missing)}"))
    if r.report.get("type") != TYPE_NAME:
        findings.append(Finding(f"{REPORT_JSON} type", repr(TYPE_NAME), repr(r.report.get("type"))))
    accepted = sum(1 for e in r.of(EntryKind.RULING) if e.data.get("kind") == "accept")
    if "accepted" in r.report and r.report["accepted"] != accepted:
        findings.append(
            Finding(f"{REPORT_JSON} accepted", str(accepted), repr(r.report["accepted"]))
        )
    reached = bool(r.of(EntryKind.PAUSE))
    if "pause_reached" in r.report and r.report["pause_reached"] != reached:
        findings.append(
            Finding(
                f"{REPORT_JSON} pause_reached",
                str(reached).lower(),
                repr(r.report["pause_reached"]),
            )
        )
    return _Verdict(
        findings,
        ("A verdict on the final text was asked after the edit loop. " if asked else "")
        + f"{REPORT_JSON} holds every item of RC-6, and its counts agree with the record.",
    )


# ====================================================================== RC-2, RC-3


def _check_record(r: _Run) -> _Verdict:
    findings: list[Finding] = []
    if r.read_error is not None:
        return _Verdict(
            [
                Finding(
                    RECORD_FILE,
                    "every line one entry, with seq running 1, 2, 3 ... with no break",
                    r.read_error,
                )
            ],
            "The record could not be read.",
        )
    previous: datetime | None = None
    latest: dict[str, int] = {}
    for e in r.entries:
        if e.actor not in ACTORS[e.kind]:
            findings.append(Finding(_where(e), "an actor that may write it", e.actor.value))
        try:
            moment = datetime.strptime(e.time, "%Y-%m-%dT%H:%M:%S.%fZ")
        except ValueError:
            findings.append(
                Finding(_where(e, "time"), "UTC, ISO 8601 with microseconds", repr(e.time))
            )
        else:
            if previous is not None and moment < previous:
                findings.append(
                    Finding(_where(e, "time"), "no earlier than the entry before", e.time)
                )
            previous = moment
        if e.kind is EntryKind.SEGMENT:
            latest[str(e.data.get("part"))] = e.seq
        elif e.kind is EntryKind.REWRITE:
            part = str(e.data.get("part"))
            if not e.refs or e.refs[0] != latest.get(part):
                findings.append(
                    Finding(
                        _where(e, "refs"),
                        f"the entry it replaces first: {latest.get(part, 'none')}",
                        repr(list(e.refs)),
                    )
                )
            latest[part] = e.seq
    starts = r.of(EntryKind.RUN_START)
    ends = r.of(EntryKind.RUN_END)
    if not r.entries or r.entries[0].kind is not EntryKind.RUN_START or len(starts) != 1:
        findings.append(Finding("the record", "one run_start, the first entry", f"{len(starts)}"))
    if len(ends) != 1 or r.entries[-1].kind is not EntryKind.RUN_END:
        findings.append(
            Finding(
                "the record",
                "exactly one run_end, the last entry",
                f"{len(ends)} run_end(s); the last entry is "
                + (r.entries[-1].kind.value if r.entries else "none"),
            )
        )
    findings += _report_agrees(r)
    if r.earlier is not None:
        findings += compare_copies(r.earlier, r.path)
    summary = (
        f"{len(r.entries)} entries, numbered 1 to {len(r.entries)} with no break, in time order, "
        "each by an actor that may write it, from one run_start to one run_end; every rewrite "
        "names the entry it replaces; the report, written at the end of the run, agrees with "
        "every entry it repeats"
    )
    summary += (
        f", and every entry of the earlier copy {r.earlier} is unchanged."
        if r.earlier is not None
        else "."
    )
    if r.cut_short is not None:
        summary += " The last line was cut short (a run killed while writing it)."
    return _Verdict(findings, summary)


def _report_agrees(r: _Run) -> list[Finding]:
    """The report repeats some entries; an entry changed after the report was written shows as a
    difference. Each difference is one finding."""
    report = r.report
    if report is None:
        return []
    found: list[Finding] = []

    def same(field: str, recorded: Any, where: str) -> None:
        if field in report and report[field] != recorded:
            found.append(
                Finding(
                    where,
                    f"what {REPORT_JSON} {field} says, as it was written at the end of the run",
                    _show_change(report[field], recorded),
                )
            )

    end = r.run_end
    if end is not None:
        same("outcome", end.data.get("outcome"), _where(end, "outcome"))
        same("reason", end.data.get("reason"), _where(end, "reason"))
    if r.selection is not None:
        same("selection", dict(r.selection), "the selection entry")
    same("negotiation", report_negotiation(r.entries), "the negotiation entries")
    if r.title is not None:
        same("title", r.title.data.get("text"), _where(r.title))
    if r.agreement is not None:
        same("thesis", r.agreement.data.get("thesis"), _where(r.agreement, "thesis"))
        same("truths", list(r.agreement.data.get("truths") or ()), _where(r.agreement, "truths"))
    same("gaps", [g.data for g in r.of(EntryKind.GAP)], "the gap entries")
    if "questions" in report:
        found += _questions_agree(r, list(report["questions"] or ()))
    pauses = [
        {k: p.data.get(k) for k in ("x", "attended", "choice")} for p in r.of(EntryKind.PAUSE)
    ]
    if "pauses" in report:
        listed = [
            {k: p.get(k) for k in ("x", "attended", "choice")} for p in report["pauses"] or ()
        ]
        if listed != pauses:
            found.append(
                Finding(
                    "the pause entries",
                    f"the pauses {REPORT_JSON} lists",
                    _show_change(listed, pauses),
                )
            )
    handed = r.index(r.handover)
    drafts, final = [], None
    for e in r.of(EntryKind.READER_ANSWER):
        if r.request_of(e) != "verdict":
            continue
        verdict = {"verdict": e.data.get("verdict"), "reasons": list(e.data.get("reasons") or ())}
        if e.seq - 1 < handed:
            drafts.append(verdict)
        else:
            final = verdict
    same("draft_verdicts", drafts, "the draft verdict answers")
    if report.get("final_verdict") is not None or final is not None:
        same("final_verdict", final, "the final verdict answer")
    return found


def _questions_agree(r: _Run, listed: Sequence[Any]) -> list[Finding]:
    found: list[Finding] = []
    asked: list[Entry] = [
        e
        for e in r.of(EntryKind.READER_ANSWER)
        if r.request_of(e) == "question" and e.data.get("question")
    ]
    rulings = {str(e.data.get("question")): e for e in r.of(EntryKind.RULING)}
    if len(listed) != len(asked):
        found.append(
            Finding(
                "the question entries",
                f"{len(listed)} question(s), as {REPORT_JSON} lists",
                str(len(asked)),
            )
        )
    for number, (answer, item) in enumerate(zip(asked, listed, strict=False), start=1):
        qid = f"q{number}"
        if not isinstance(item, Mapping):
            continue
        if item.get("text") != answer.data.get("question"):
            found.append(
                Finding(
                    _where(answer),
                    f"the question {qid} as {REPORT_JSON} gives it, "
                    f"{_short(item.get('text'), 60)!r}",
                    _short(answer.data.get("question"), 60),
                )
            )
        ruling = rulings.get(qid)
        if ruling is not None and (
            item.get("ruling") != ruling.data.get("kind")
            or item.get("reason") != ruling.data.get("reason")
        ):
            found.append(
                Finding(
                    _where(ruling),
                    f"the ruling on {qid} as {REPORT_JSON} gives it, {item.get('ruling')}: "
                    f"{_short(item.get('reason'), 50)!r}",
                    f"{ruling.data.get('kind')}: {_short(ruling.data.get('reason'), 50)!r}",
                )
            )
    return found


# ====================================================================== the list

_NOT_IN_WRITER_REQUESTS = (
    "PJ-6 for the requests to the Writer: the record holds what the Writer returned, not what it "
    "was sent, so the project's text it was shown cannot be compared (RL-3 lets it see all of it)."
)

PERSUASIVE_CHECKS: tuple[PersuasiveCheck, ...] = (
    PersuasiveCheck(
        "run-start",
        ("PJ-1", "PJ-3", "WT-1"),
        "The first entry names the project, its version and the type; an incomplete project "
        "ends the run before any request",
        _check_run_start,
        (
            "That no request reached a model before the completeness check: requests to the "
            "Writer are not recorded; the record shows that nothing but run_end followed "
            "run_start for an incomplete project.",
        ),
    ),
    PersuasiveCheck(
        "unattended",
        ("PJ-4",),
        "Only the pause is put to a human, and only in an attended run",
        _check_human,
    ),
    PersuasiveCheck(
        "project-content",
        ("PJ-6", "PJ-7"),
        "Every truth, benefit and soul document shown is the project's recorded content; no "
        "entry changes the project",
        _check_project,
        (
            _NOT_IN_WRITER_REQUESTS,
            "PJ-7 on disk: whether the run wrote to the project's files is not in the record. "
            "The run opens none of them for writing (tests/test_persuasive_run.py compares the "
            "corpus before and after).",
        ),
    ),
    PersuasiveCheck(
        "outlined-type",
        ("WT-3", "WT-6"),
        "An outlined run passes the base checks and has no entry of the persuasive flow",
        _check_outlined,
    ),
    PersuasiveCheck(
        "reader-isolation",
        ("RL-1", "RL-2"),
        "Every Reader request holds exactly its kind's content: no outline, earlier question, "
        "ruling or earlier answer",
        _check_isolation,
        (
            "RL-2 inside the model: that the Reader model kept nothing from one request to the "
            "next is a property of how it was called, not of the record; the record shows that "
            "each request carried only its own content.",
        ),
    ),
    PersuasiveCheck(
        "replay",
        ("RL-5", "RC-4"),
        "Replaying the recorded outputs, choices and draws rebuilds the recorded outline and "
        "article at every step",
        _check_replay,
    ),
    PersuasiveCheck(
        "starts",
        ("NG-1", "NG-7"),
        "Each start has a recorded draw of a truth not tried before, from the run's seed; at "
        "most N_s starts",
        _check_starts,
    ),
    PersuasiveCheck(
        "negotiation",
        ("NG-3", "NG-4", "NG-5", "NG-6"),
        "At most N_r thesis then N_r truths requests per start; every no has reasons and a "
        "decision; the thesis holds across the truths requests",
        _check_negotiation,
    ),
    PersuasiveCheck(
        "agreement",
        ("NG-8", "WL-1"),
        "Nothing is written before the agreement; the starting outline is the agreed truths in "
        "order; the first segment is the title",
        _check_agreement,
        (
            "WL-1's wording: that the title states the promise and makes no factual claim is a "
            "judgement of meaning.",
        ),
    ),
    PersuasiveCheck(
        "consulting",
        ("WL-2", "WL-3"),
        "While consulting, one question request before each body segment and one after the "
        "last; each pass writes one segment",
        _check_consulting,
    ),
    PersuasiveCheck(
        "outline-changes",
        ("WL-4", "RU-5", "RU-6"),
        "Written parts never change; a new or moved part goes directly after the pointer; an "
        "accept adds at most g parts",
        _check_outline_changes,
    ),
    PersuasiveCheck(
        "segments",
        ("WL-5", "WL-6", "EN-3"),
        "Every body segment names truths of the project and has a purpose; the conclusion rests "
        "only on the body's truths",
        _check_segments,
        (
            "WL-5's second half: that every factual claim in a segment rests on its truths is a "
            "judgement of meaning (Assumption 4).",
        ),
    ),
    PersuasiveCheck(
        "rulings",
        ("RU-1", "RU-2", "RU-3"),
        "Every question has one ruling with a reason; a strengthen names an earlier answered "
        "question, at most once",
        _check_rulings,
        (
            "RU-1's 'the first whose condition holds' and RU-2's sameness: whether a question is "
            "fundamental or the same as an earlier one is the Writer's judgement.",
        ),
    ),
    PersuasiveCheck(
        "gaps",
        ("RU-7",),
        "Every gap is recorded and in the report; no segment answers a question ruled a gap",
        _check_gaps,
        ("That no truth could answer the question is the Writer's judgement.",),
    ),
    PersuasiveCheck(
        "pause",
        ("WL-10", "WL-11"),
        "A pause follows each accept that brings x to a multiple of X_max; no question after "
        "wrap up; nothing after stop",
        _check_pause,
    ),
    PersuasiveCheck(
        "verdicts",
        ("EN-4", "EN-5", "EN-6"),
        "A verdict on the whole draft follows the conclusion; at most N_v revision passes, each "
        "changing only the text of existing segments; the title unchanged",
        _check_verdicts,
    ),
    PersuasiveCheck(
        "handover",
        ("HO-1", "HO-2", "HO-3", "HO-4", "HO-5"),
        "The hand-over holds the fields of Table 8; the conclusion is fixed last; every redraft "
        "has truths",
        _check_handover,
    ),
    PersuasiveCheck(
        "final-verdict-and-report",
        ("HO-6", "RC-6"),
        "A verdict on the final text is recorded; the report holds every item of RC-6",
        _check_final_and_report,
    ),
    PersuasiveCheck(
        "record",
        ("RC-2", "RC-3"),
        "Sequence numbers run from one without a break, one run_start to one run_end; no entry "
        "was altered after it was written",
        _check_record,
        (
            "RC-2 across time, without --earlier: one copy of the record cannot show that no "
            "entry changed after it was written. The check finds a change wherever the report, "
            "written at the end of the run, repeats the entry; give an earlier copy of the "
            "record with --earlier to compare every entry.",
        ),
    ),
)
"""One check per row of the persuasive specification's Table 12, in the table's order."""
