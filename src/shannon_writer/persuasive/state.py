"""The state of a persuasive run and the rules for changing it (specification, Section 4).

This is the part of the flow that has no model in it. ``RunState`` holds what Section 4.2 lists:
the selection, the agreement, the outline with its pointer, the article, the question log, the
gaps and the counters. It changes only through the operations below, and each operation checks
its input and refuses a change the specification does not allow by raising ``StateError``, which
names the requirement it breaks (``error.rule``). A refused operation changes nothing. Given
the same sequence of operations the state is always the same (RL-5).

The operations take the messages of ``persuasive.messages``. A message already refuses what is
wrong on its face (a ruling with no reason, a segment that rests on no truth). The state makes
the checks that need the run: the second half of PI-1 and the rules of NG, WL, RU and EN.

    state = RunState(project, parameters)
    state.select(selection)                    # setup
    state.begin_start("t1")                    # negotiation: one start
    state.propose(proposal)
    state.thesis_answer(ReaderVerdict.yes())
    state.order(ordering)
    state.truths_answer(ReaderVerdict.yes())   # agreement
    state.start_outline()                      # the writing loop
    state.write_title(Segment(TITLE, "..."))
    question = state.log_question("Isn't cast iron a lot of work?")
    effect = state.apply_ruling(Ruling(RulingKind.PLANNED, "...", question.id, part="p3"))
    state.write_segment(Segment("p3", "...", ("t2",)))
    ...
    state.add_conclusion(Segment(CONCLUSION, "...", ("t1", "t2")))   # the ending
    state.draft_verdict(ReaderVerdict.yes())
    state.hand_over()

``check_invariants`` tests Invariants 1 to 3 as far as a machine can, ``render_article`` gives the
article as Markdown, and ``replay`` rebuilds the state from a run's record alone (RC-4).
``docs/persuasive-state.md`` describes every operation and the entry each one is recorded as.

This module calls no model, and reads no file except when ``replay`` is given a path.
"""

from __future__ import annotations

import copy as _copy
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path
from typing import Any, Self

from shannon_writer.core.jsonio import JsonRecord
from shannon_writer.core.segmenter import is_list_item
from shannon_writer.persuasive.messages import (
    CONCLUSION,
    RESERVED_PARTS,
    TITLE,
    MessageError,
    NegotiationCase,
    NegotiationDecision,
    Ordering,
    Part,
    PartOrigin,
    Pause,
    PauseChoice,
    Proposal,
    ReaderQuestion,
    ReaderRequestKind,
    ReaderVerdict,
    Rewrite,
    RewriteCause,
    Ruling,
    RulingKind,
    Segment,
    Selection,
)
from shannon_writer.persuasive.parameters import PersuasiveParameters
from shannon_writer.persuasive.record import Entry, EntryKind, RecordContents, read_record
from shannon_writer.projects.model import (
    Benefit,
    Defaults,
    Persona,
    ProjectContent,
    Truth,
    freeze,
)

__all__ = [
    "Agreement",
    "Gap",
    "GapSource",
    "OutlineChange",
    "OutlineChangeKind",
    "Phase",
    "Question",
    "Replay",
    "ReplayError",
    "ReplayStep",
    "RulingEffect",
    "RunState",
    "StateError",
    "WrittenSegment",
    "check_invariants",
    "render_article",
    "replay",
]


class StateError(ValueError):
    """An operation the specification does not allow. Nothing was changed.

    ``rule`` is the requirement it breaks, such as ``"WL-3"`` or ``"PI-1"``, and ``message``
    says what was wrong. The text of the error is ``"<rule>: <message>"``. An output of the
    Writer or the Reader that raises it is a failed request (PI-1).
    """

    def __init__(self, rule: str, message: str) -> None:
        super().__init__(f"{rule}: {message}")
        self.rule = rule
        self.message = message


class Phase(StrEnum):
    """Where a run is, after Figure 2 of the specification. Rejected and the stages after the
    hand-over belong to the run, not to this state."""

    SETUP = "setup"
    """Before the first start."""
    THESIS_NEGOTIATION = "thesis_negotiation"
    """A start is negotiating its thesis, or was abandoned and the next has not begun."""
    TRUTH_NEGOTIATION = "truth_negotiation"
    """The thesis was accepted and the truths are being negotiated."""
    WRITING = "writing"
    """From agreement until the conclusion: the writing loop."""
    PAUSED = "paused"
    """An accept brought the count of accepted questions to a multiple of ``pause_every``, and
    the pause has not been answered (WL-10)."""
    ENDING = "ending"
    """The conclusion is written."""
    REVISING = "revising"
    """A revision pass is being made (EN-5)."""
    HANDED_OVER = "handed_over"
    """The draft was handed to Editing. Nothing changes after it."""
    STOPPED = "stopped"
    """The human chose *stop* at the pause (WL-11). Nothing changes after it."""


class OutlineChangeKind(StrEnum):
    """The four ways the outline is set or changed (``outline_change`` in the record)."""

    START = "start"
    ADD = "add"
    MOVE = "move"
    REORDER = "reorder"


class GapSource(StrEnum):
    """Where a gap came from."""

    RULING = "ruling"
    """A Gap ruling on a Reader's question (RU-7)."""
    VERDICT = "verdict"
    """A reason in a draft verdict that the Writer judges no truth can address (EN-7)."""


# ---------------------------------------------------------------------------------------------
# What the state holds


@dataclass(frozen=True)
class Agreement(JsonRecord):
    """What the Reader agreed to: the thesis and the selected truths in proving order (NG-8).
    ``to_dict`` is the data of the record's ``agreement`` entry."""

    start: int
    thesis: str
    truths: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {"start": self.start, "thesis": self.thesis, "truths": list(self.truths)}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(start=data["start"], thesis=data["thesis"], truths=tuple(data["truths"]))


@dataclass(frozen=True)
class OutlineChange(JsonRecord):
    """One change to the outline, and the whole outline after it. ``to_dict`` is the data of
    the record's ``outline_change`` entry.

    ``parts`` are the parts added (``add``) or moved (``move``), and every part of the outline
    for ``start`` and ``reorder``. ``pointer`` is the number of parts already written.
    ``reason`` is the Writer's reason for a ``reorder`` and ``None`` otherwise.
    """

    change: OutlineChangeKind
    parts: tuple[str, ...]
    outline: tuple[Part, ...]
    pointer: int
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "change": self.change.value,
            "parts": list(self.parts),
            "outline": [part.to_dict() for part in self.outline],
            "pointer": self.pointer,
            "reason": self.reason,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            change=OutlineChangeKind(data["change"]),
            parts=tuple(data["parts"]),
            outline=tuple(Part.from_dict(part) for part in data["outline"]),
            pointer=data["pointer"],
            reason=data.get("reason"),
        )


@dataclass(frozen=True)
class Gap(JsonRecord):
    """A question that matters to this reader and that no truth can answer (RU-7), or a reason
    in a verdict that no truth can address (EN-7). ``to_dict`` is the data of the record's
    ``gap`` entry."""

    source: GapSource
    text: str
    question: str | None = None
    """The question's identifier, for a gap from a ruling."""

    def to_dict(self) -> dict[str, Any]:
        return {"source": self.source.value, "question": self.question, "text": self.text}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            source=GapSource(data["source"]), text=data["text"], question=data.get("question")
        )


@dataclass(frozen=True)
class Question:
    """One entry of the question log: a question the Reader asked, and how it was ruled on."""

    id: str
    text: str
    asked_after: int
    """The prefix length at which it was asked: the number of body segments written, so 0 is
    the consultation after the title."""
    ruling: Ruling | None = None
    """The Writer's ruling with its reason, or ``None`` while the question is unruled."""
    strengthened: bool = False
    """True once a later question was ruled Strengthen against this one (RU-3: at most once)."""

    @property
    def kind(self) -> RulingKind | None:
        return None if self.ruling is None else self.ruling.kind

    @property
    def reason(self) -> str | None:
        return None if self.ruling is None else self.ruling.reason

    @property
    def earlier(self) -> str | None:
        """For a repeat or a strengthen: the earlier question it repeats."""
        return None if self.ruling is None else self.ruling.earlier

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "text": self.text,
            "asked_after": self.asked_after,
            "ruling": None if self.ruling is None else self.ruling.to_dict(),
            "strengthened": self.strengthened,
        }


@dataclass(frozen=True)
class WrittenSegment:
    """A segment of the article as it now reads: a body segment, or the conclusion.

    ``truths`` is beta, the truths it rests on (WL-5). ``origin`` and ``answers`` are its
    purpose (WL-6): ``origin`` is the origin of the part it was written from (``None`` for the
    conclusion, which has no part), and ``answers`` names the questions it was written to
    answer: the question an answer part was created for, and the question a Planned ruling
    moved the part up for. A proof step that no question moved has no ``answers``.
    """

    part: str
    text: str
    truths: tuple[str, ...]
    heading: str | None = None
    origin: PartOrigin | None = None
    answers: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "part": self.part,
            "heading": self.heading,
            "text": self.text,
            "truths": list(self.truths),
            "origin": None if self.origin is None else self.origin.value,
            "answers": list(self.answers),
        }


@dataclass(frozen=True)
class RulingEffect:
    """What ``apply_ruling`` did, as the entries that follow the ``ruling`` entry in the record.

    ``outline_change`` is set for planned (``move``) and accept (``add``); ``gap`` for gap;
    ``rewrite`` for strengthen: the parts whose segment answered the earlier question, one of
    which ``strengthen_segment`` must now rewrite. ``pause_due`` is true when an accept brought
    the count of accepted questions to a multiple of ``pause_every`` (WL-10).
    """

    ruling: Ruling
    outline_change: OutlineChange | None = None
    gap: Gap | None = None
    rewrite: tuple[str, ...] = ()
    pause_due: bool = False


# ---------------------------------------------------------------------------------------------
# Checking helpers

_HEADING_MARK = re.compile(r"^ {0,3}#{1,6}(?:\s|$)")

# What the negotiation is waiting for.
_PROPOSAL = "a proposal"
_THESIS_ANSWER = "the Reader's answer on the thesis"
_DECISION = "the Writer's decision after the no"
_ORDERING = "an ordering of the truths"
_TRUTHS_ANSWER = "the Reader's answer on the truths"


def _expect(value: object, kind: type, name: str) -> None:
    if not isinstance(value, kind):
        raise TypeError(f"{name} takes a {kind.__name__}, got {type(value).__name__}")


def _check_line(what: str, name: str, text: str) -> None:
    """A title or a heading: one line of words, with no Markdown heading mark."""
    if len(text.strip().splitlines()) > 1:
        raise StateError("WL-7", f"{what}: the {name} must be one line")
    if _HEADING_MARK.match(text.strip()):
        raise StateError(
            "WL-7", f"{what}: give the words of the {name} only, without the # that marks it"
        )


def _check_paragraph(what: str, text: str) -> None:
    """A segment is exactly one paragraph. Its heading, if any, is given apart from it."""
    lines = text.strip().splitlines()
    if any(not line.strip() for line in lines):
        raise StateError(
            "WL-3",
            f"{what}: the text has a blank line inside it; a segment is exactly one paragraph",
        )
    if any(_HEADING_MARK.match(line) for line in lines):
        raise StateError(
            "WL-7",
            f"{what}: the text holds a heading line; a segment is one paragraph, and its "
            "heading is given apart from the text",
        )
    if is_list_item(lines[0]):
        raise StateError(
            "WL-3",
            f"{what}: the text begins with a list item, which would read as part of the "
            "paragraph before it; a segment is exactly one paragraph",
        )


def _named(ids: Iterable[str]) -> str:
    return ", ".join(ids)


# ---------------------------------------------------------------------------------------------
# The state


class RunState:
    """The state of one persuasive run. See the module docstring for the order of a run.

    ``project`` is the project's content as it stood at the start (PJ-6), and ``parameters`` the
    limits in force. Neither changes. Everything else is read through the properties and changed
    through the operations, each of which raises ``StateError`` and changes nothing when the
    specification does not allow it.
    """

    def __init__(
        self, project: ProjectContent, parameters: PersuasiveParameters | None = None
    ) -> None:
        _expect(project, ProjectContent, "RunState")
        parameters = PersuasiveParameters() if parameters is None else parameters
        _expect(parameters, PersuasiveParameters, "RunState")
        problems = parameters.problems()
        if problems:
            raise ValueError("; ".join(problems))
        self._project = project
        self._parameters = parameters
        self._truth_ids = tuple(truth.id for truth in project.truths)
        # The selection.
        self._selection: Selection | None = None
        self._tried: list[str] = []
        # The negotiation of the current start.
        self._starts = 0
        self._rounds = 0
        self._starting_truth: str | None = None
        self._thesis: str | None = None
        self._selected: tuple[str, ...] = ()
        self._thesis_accepted = False
        self._awaiting: str | None = None
        self._last_no = False
        self._abandoned = False
        self._agreement: Agreement | None = None
        # The outline. None until start_outline.
        self._outline: list[Part] | None = None
        self._pointer = 0
        self._parts_made = 0
        self._new_parts: tuple[str, ...] = ()
        self._moved_for: dict[str, tuple[str, ...]] = {}
        # The article.
        self._title: str | None = None
        self._body: list[WrittenSegment] = []
        self._conclusion: WrittenSegment | None = None
        # The question log and the gaps.
        self._questions: list[Question] = []
        self._open: str | None = None
        self._consulted_at: int | None = None
        self._owed_strengthen: str | None = None
        self._gaps: list[Gap] = []
        # The counters, and how the run ends.
        self._consultations = 0
        self._accepted = 0
        self._revisions = 0
        self._consulting = True
        self._pause_due = False
        self._verdicts: list[ReaderVerdict] = []
        self._revising = False
        self._handed_over = False
        self._stopped = False

    # ------------------------------------------------------------------ reading the state

    @property
    def project(self) -> ProjectContent:
        """The project's content as it stood at the start (PJ-6)."""
        return self._project

    @property
    def parameters(self) -> PersuasiveParameters:
        return self._parameters

    @property
    def phase(self) -> Phase:
        """Where the run is (Figure 2)."""
        if self._stopped:
            return Phase.STOPPED
        if self._handed_over:
            return Phase.HANDED_OVER
        if self._conclusion is not None:
            return Phase.REVISING if self._revising else Phase.ENDING
        if self._agreement is not None:
            return Phase.PAUSED if self._pause_due else Phase.WRITING
        if self._starts == 0:
            return Phase.SETUP
        return Phase.TRUTH_NEGOTIATION if self._thesis_accepted else Phase.THESIS_NEGOTIATION

    # The selection.

    @property
    def selection(self) -> Selection | None:
        """The benefit, the persona and the promise, once fixed."""
        return self._selection

    @property
    def promise(self) -> str | None:
        return None if self._selection is None else self._selection.promise

    @property
    def tried(self) -> tuple[str, ...]:
        """The starting truths already tried, in the order they were drawn."""
        return tuple(self._tried)

    @property
    def untried(self) -> tuple[str, ...]:
        """The truths not yet tried as a starting truth, in project order: what the next draw
        is made from (NG-1)."""
        return tuple(t for t in self._truth_ids if t not in self._tried)

    # The negotiation.

    @property
    def starts(self) -> int:
        """Starts made. The current start's number, counted from 1."""
        return self._starts

    @property
    def rounds(self) -> int:
        """Rounds used in the current negotiation: Reader answers on the thesis, or, once the
        thesis is accepted, on the truths."""
        return self._rounds

    @property
    def starting_truth(self) -> str | None:
        """The starting truth of the current start."""
        return self._starting_truth

    @property
    def thesis(self) -> str | None:
        """The thesis: the agreed one, or the one the current start proposes."""
        return self._thesis

    @property
    def selected(self) -> tuple[str, ...]:
        """The selected truths ``S`` of the current start, in proving order once ordered."""
        return self._selected

    @property
    def start_over(self) -> bool:
        """True when the current start was abandoned: the Writer decided case (c), or a
        negotiation used its last round without a *yes* (NG-6)."""
        if self._starts == 0 or self._agreement is not None:
            return False
        return self._abandoned or (self._last_no and self._rounds >= self._parameters.max_rounds)

    @property
    def can_start(self) -> bool:
        """True when ``begin_start`` may be called: there is no agreement, no start is still
        negotiating, a start is left (NG-7) and an untried truth remains. When a start is over
        and this is false, the run ends as Rejected for *no agreement*."""
        return (
            self._selection is not None
            and self._agreement is None
            and (self._starts == 0 or self.start_over)
            and self._starts < self._parameters.max_starts
            and bool(self.untried)
        )

    @property
    def agreement(self) -> Agreement | None:
        """The agreed thesis and truths, once both negotiations ended in *yes*."""
        return self._agreement

    # The outline.

    @property
    def outline(self) -> tuple[Part, ...]:
        """Every part: the written ones first, in written order, then the planned ones."""
        return tuple(self._outline or ())

    @property
    def pointer(self) -> int:
        """The number of parts already written."""
        return self._pointer

    @property
    def written(self) -> tuple[Part, ...]:
        return self.outline[: self._pointer]

    @property
    def planned(self) -> tuple[Part, ...]:
        return self.outline[self._pointer :]

    @property
    def next_part(self) -> Part | None:
        """The first planned part, which the next segment is written from (WL-3)."""
        planned = self.planned
        return planned[0] if planned else None

    @property
    def reorderable(self) -> tuple[str, ...]:
        """The parts ``reorder_planned`` may put in a new order now: the planned parts that
        follow the parts of the accept just applied. Empty when no reorder is allowed."""
        if not self._new_parts or self._outline is None:
            return ()
        return tuple(p.id for p in self._outline[self._pointer + len(self._new_parts) :])

    def part(self, identifier: str) -> Part | None:
        """The part with this identifier, or ``None``."""
        return next((p for p in self.outline if p.id == identifier), None)

    # The article.

    @property
    def title(self) -> str | None:
        return self._title

    @property
    def body(self) -> tuple[WrittenSegment, ...]:
        """The body segments in written order, each as it now reads."""
        return tuple(self._body)

    @property
    def conclusion(self) -> WrittenSegment | None:
        return self._conclusion

    @property
    def used_truths(self) -> tuple[str, ...]:
        """The truths a body segment rests on, in order of first use: all a conclusion may
        rest on (EN-3)."""
        seen: dict[str, None] = {}
        for segment in self._body:
            seen.update(dict.fromkeys(segment.truths))
        return tuple(seen)

    def segment(self, part: str) -> WrittenSegment | None:
        """The segment written from ``part`` (or the conclusion, for ``CONCLUSION``), or
        ``None`` if it is not written."""
        if part == CONCLUSION:
            return self._conclusion
        return next((s for s in self._body if s.part == part), None)

    # The question log and the gaps.

    @property
    def questions(self) -> tuple[Question, ...]:
        """The question log: every question the Reader asked, in order."""
        return tuple(self._questions)

    @property
    def open_question(self) -> Question | None:
        """The question that has no ruling yet, if there is one."""
        return None if self._open is None else self.question(self._open)

    @property
    def gaps(self) -> tuple[Gap, ...]:
        return tuple(self._gaps)

    def question(self, identifier: str) -> Question | None:
        """The logged question with this identifier, or ``None``."""
        return next((q for q in self._questions if q.id == identifier), None)

    def answer_parts(self, question: str) -> tuple[str, ...]:
        """The parts that answer a question: those an Accept created for it, or the one a
        Planned ruling moved up for it. Empty for any other ruling."""
        asked = self.question(question)
        if asked is None or asked.ruling is None:
            return ()
        if asked.ruling.kind is RulingKind.ACCEPT:
            return tuple(p.id for p in self.outline if p.question == question)
        if asked.ruling.kind is RulingKind.PLANNED:
            return (asked.ruling.part,) if asked.ruling.part else ()
        return ()

    # The counters.

    @property
    def consultations(self) -> int:
        """Consultations made: questions logged, plus rulings of *none*."""
        return self._consultations

    @property
    def accepted(self) -> int:
        """``x``, the number of accepted questions."""
        return self._accepted

    @property
    def revisions(self) -> int:
        """Revision passes made (EN-5)."""
        return self._revisions

    @property
    def consulting(self) -> bool:
        """Whether the Reader is still consulted after each segment (WL-2, WL-11)."""
        return self._consulting

    @property
    def pause_due(self) -> bool:
        """True when the pause was reached and ``resolve_pause`` has not answered it."""
        return self._pause_due

    @property
    def strengthen_owed(self) -> tuple[str, ...]:
        """After a Strengthen ruling: the parts one of which ``strengthen_segment`` must
        rewrite before the run goes on. Empty otherwise."""
        return () if self._owed_strengthen is None else self.answer_parts(self._owed_strengthen)

    @property
    def verdicts(self) -> tuple[ReaderVerdict, ...]:
        """The draft verdicts so far, in order (EN-4)."""
        return tuple(self._verdicts)

    @property
    def revising(self) -> bool:
        """True between ``begin_revision`` and the next ``draft_verdict``."""
        return self._revising

    def copy(self) -> RunState:
        """A copy of this state that changes independently of it: an operation applied to the
        copy never changes this state, and one applied to this state never changes the copy.

        Used to try an operation before it is applied, so that what the rules refuse is found
        out first (the ending tries each Writer reply on a copy). The project, the parameters,
        the messages, the parts and the segments cannot change, so they are shared; every list,
        dictionary and set the operations change is copied.
        """
        clone = _copy.copy(self)
        for name, value in vars(self).items():
            if isinstance(value, (list, dict, set)):
                setattr(clone, name, _copy.copy(value))
        return clone

    def to_dict(self) -> dict[str, Any]:
        """The whole state as plain JSON values. Two states that give the same data behave
        the same from here on."""
        return {
            "phase": self.phase.value,
            "project": self._project.version,
            "parameters": self._parameters.to_dict(),
            "selection": None if self._selection is None else self._selection.to_dict(),
            "tried": list(self._tried),
            "negotiation": {
                "start": self._starts,
                "starting_truth": self._starting_truth,
                "thesis": self._thesis,
                "truths": list(self._selected),
                "thesis_accepted": self._thesis_accepted,
                "awaiting": self._awaiting,
                "last_answer_no": self._last_no,
                "abandoned": self._abandoned,
            },
            "agreement": None if self._agreement is None else self._agreement.to_dict(),
            "outline": None if self._outline is None else [p.to_dict() for p in self._outline],
            "pointer": self._pointer,
            "parts_made": self._parts_made,
            "new_parts": list(self._new_parts),
            "moved_for": {part: list(asked) for part, asked in self._moved_for.items()},
            "article": {
                "title": self._title,
                "body": [segment.to_dict() for segment in self._body],
                "conclusion": None if self._conclusion is None else self._conclusion.to_dict(),
            },
            "questions": [question.to_dict() for question in self._questions],
            "open_question": self._open,
            "consulted_at": self._consulted_at,
            "strengthen_owed": self._owed_strengthen,
            "gaps": [gap.to_dict() for gap in self._gaps],
            "counters": {
                "starts": self._starts,
                "rounds": self._rounds,
                "consultations": self._consultations,
                "accepted": self._accepted,
                "revisions": self._revisions,
                "consulting": self._consulting,
            },
            "pause_due": self._pause_due,
            "verdicts": [verdict.to_dict() for verdict in self._verdicts],
            "revising": self._revising,
            "handed_over": self._handed_over,
            "stopped": self._stopped,
        }

    # ------------------------------------------------------------------ setup

    def select(self, selection: Selection) -> None:
        """Fix the benefit, the persona and the promise (Section 5.2). Recorded as ``selection``.

        Refused: a second selection; a benefit or a persona the project does not have (PI-1).
        """
        _expect(selection, Selection, "select")
        self._live()
        if self._selection is not None:
            raise StateError(
                "PI-3", "the benefit, the persona and the promise are fixed once for the run"
            )
        if self._project.benefit(selection.benefit) is None:
            raise StateError(
                "PI-1",
                f"the selection names benefit {selection.benefit}, which the project lacks",
            )
        if self._project.persona(selection.persona) is None:
            raise StateError(
                "PI-1",
                f"the selection names persona {selection.persona}, which the project lacks",
            )
        self._selection = selection

    # ------------------------------------------------------------------ negotiation

    def begin_start(self, truth: str) -> int:
        """Begin a start from the starting truth ``truth``, which is marked as tried (NG-1).
        Returns the start's number, from 1. Recorded as ``draw``.

        Refused: before the selection; after agreement; while the current start can still go
        on (NG-6); once ``max_starts`` starts were made (NG-7); a truth that does not exist
        (PI-1) or was tried before (NG-1).
        """
        self._live()
        if self._selection is None:
            raise StateError("PI-3", "a start begins after the benefit and persona are selected")
        if self._agreement is not None:
            raise StateError("NG-8", "the thesis and the truths are agreed; no new start is made")
        if self._starts and not self.start_over:
            raise StateError(
                "NG-6",
                f"start {self._starts} is still negotiating; a start is abandoned only by case "
                "(c) or when a negotiation has used its rounds without a yes",
            )
        if self._starts >= self._parameters.max_starts:
            raise StateError(
                "NG-7", f"all {self._parameters.max_starts} starts were made; the run is Rejected"
            )
        self._need_truths("the draw", (truth,))
        if truth in self._tried:
            raise StateError("NG-1", f"truth {truth} was already tried as a starting truth")
        self._starts += 1
        self._tried.append(truth)
        self._rounds = 0
        self._starting_truth = truth
        self._thesis = None
        self._selected = ()
        self._thesis_accepted = False
        self._awaiting = _PROPOSAL
        self._last_no = False
        self._abandoned = False
        return self._starts

    def propose(self, proposal: Proposal) -> None:
        """Take the Writer's selection of truths and thesis for the current start (NG-2).
        Recorded as ``proposal``.

        Refused: out of turn; a starting truth that is not the one drawn, or truths that do not
        contain it (PI-1); a truth that does not exist (PI-1).
        """
        _expect(proposal, Proposal, "propose")
        self._negotiating(_PROPOSAL, "a proposal")
        self._need_starting_truth("the proposal", proposal.truths)
        if proposal.starting_truth != self._starting_truth:
            raise StateError(
                "PI-1",
                f"the proposal names starting truth {proposal.starting_truth}, but this start "
                f"drew {self._starting_truth}",
            )
        self._need_truths("the proposal", proposal.truths)
        self._selected = proposal.truths
        self._thesis = proposal.thesis
        self._awaiting = _THESIS_ANSWER

    def thesis_answer(self, verdict: ReaderVerdict) -> None:
        """Take the Reader's answer to a thesis request: one round of the thesis negotiation
        (NG-3). Recorded as ``reader_answer``. After a *yes* the truths are ordered; after a
        *no* the Writer decides.

        Refused: out of turn; once ``max_rounds`` rounds were used (NG-6).
        """
        _expect(verdict, ReaderVerdict, "thesis_answer")
        self._negotiating(_THESIS_ANSWER, "the Reader's answer on the thesis")
        self._rounds += 1
        if verdict.is_yes:
            self._thesis_accepted = True
            self._rounds = 0
            self._last_no = False
            self._awaiting = _ORDERING
        else:
            self._last_no = True
            self._awaiting = _DECISION

    def decide(self, decision: NegotiationDecision) -> None:
        """Take the Writer's decision after a *no* to the thesis (NG-4). Recorded as
        ``decision``. Cases (a) and (b) replace the truths and the thesis; case (c) abandons
        the start.

        Refused: out of turn; revised truths that do not contain the starting truth, or that
        do not exist (PI-1).
        """
        _expect(decision, NegotiationDecision, "decide")
        self._negotiating(_DECISION, "a decision")
        if decision.case is NegotiationCase.ABANDON:
            self._abandoned = True
            self._awaiting = None
            return
        self._need_starting_truth("the decision", decision.truths)
        self._need_truths("the decision", decision.truths)
        self._selected = decision.truths
        self._thesis = decision.thesis
        self._awaiting = _THESIS_ANSWER

    def order(self, ordering: Ordering) -> None:
        """Take the selected truths in proving order (NG-5). Recorded as ``ordering``.

        The first ordering, after the thesis is accepted, must be a rearrangement of the
        selected truths. After a *no* to the truths the Writer may also add or replace truths,
        so a later ordering may be any truths of the project that contain the starting truth.
        The thesis does not change.

        Refused: out of turn; a first ordering that is not a rearrangement of the selected
        truths (PI-1); a truth that does not exist, or truths without the starting truth (PI-1).
        """
        _expect(ordering, Ordering, "order")
        self._negotiating(_ORDERING, "an ordering")
        if self._rounds == 0:
            if set(ordering.truths) != set(self._selected):
                raise StateError(
                    "PI-1",
                    f"the ordering ({_named(ordering.truths)}) is not a rearrangement of the "
                    f"selected truths ({_named(self._selected)})",
                )
        else:
            self._need_starting_truth("the ordering", ordering.truths)
            self._need_truths("the ordering", ordering.truths)
        self._selected = ordering.truths
        self._awaiting = _TRUTHS_ANSWER

    def truths_answer(self, verdict: ReaderVerdict) -> Agreement | None:
        """Take the Reader's answer to a truths request: one round of the truth negotiation
        (NG-5). Recorded as ``reader_answer``. A *yes* is agreement, which is returned and is
        recorded as ``agreement``; after a *no* the Writer orders again.

        Refused: out of turn; once ``max_rounds`` rounds were used (NG-6).
        """
        _expect(verdict, ReaderVerdict, "truths_answer")
        self._negotiating(_TRUTHS_ANSWER, "the Reader's answer on the truths")
        self._rounds += 1
        if not verdict.is_yes:
            self._last_no = True
            self._awaiting = _ORDERING
            return None
        assert self._thesis is not None
        self._last_no = False
        self._awaiting = None
        self._agreement = Agreement(self._starts, self._thesis, self._selected)
        return self._agreement

    # ------------------------------------------------------------------ the writing loop

    def start_outline(self) -> OutlineChange:
        """Set the starting outline: one proof step per agreed truth, in the agreed order,
        named ``p1``, ``p2``, ... (NG-8). Recorded as ``outline_change`` (``start``).

        Refused: before agreement (NG-8); a second time.
        """
        self._live()
        if self._agreement is None:
            raise StateError("NG-8", "the outline is set on agreement, and there is none yet")
        if self._outline is not None:
            raise StateError("NG-8", "the starting outline is already set")
        self._outline = [
            Part(f"p{number}", PartOrigin.PROOF, (truth,))
            for number, truth in enumerate(self._agreement.truths, start=1)
        ]
        self._parts_made = len(self._outline)
        return self._change(OutlineChangeKind.START, [p.id for p in self._outline])

    def write_title(self, segment: Segment) -> None:
        """Write the title, segment ``a_0`` (WL-1). Recorded as ``segment`` (part ``title``).

        Refused: before the outline is set (NG-8); a second title (EN-5); a segment of any
        other part; a title of more than one line.
        """
        _expect(segment, Segment, "write_title")
        self._writing("the title is written")
        if segment.part != TITLE:
            raise StateError("WL-1", f"write_title writes the title, not part {segment.part}")
        if self._title is not None:
            raise StateError("EN-5", "the title is written once and never changed")
        _check_line("the title", "title", segment.text)
        self._title = segment.text

    def log_question(self, question: str | ReaderQuestion) -> Question:
        """Log the question the Reader asked at this consultation, and name it ``q1``, ``q2``,
        ... in order. Returns the log entry; its ``id`` is what the ruling must name. Recorded
        as the ``reader_answer`` of a question request. When the Reader had no question, log
        nothing and apply ``Ruling.none()``.

        Refused: before the title (WL-2); a second consultation on the same text (WL-2); while
        a question is unruled (RU-1); while a pause or a strengthened rewrite is owed; after
        the run stopped consulting (WL-11).
        """
        if isinstance(question, ReaderQuestion):
            if question.question is None:
                raise StateError(
                    "RU-1", "the Reader had no question: apply Ruling.none(), and log nothing"
                )
            question = question.question
        if not isinstance(question, str) or not question.strip():
            raise StateError("PI-1", "a question must be text that is not empty")
        self._consultation("a question is logged")
        asked = Question(f"q{len(self._questions) + 1}", question, self._pointer)
        self._questions.append(asked)
        self._open = asked.id
        self._consulted_at = self._pointer
        self._consultations += 1
        return asked

    def apply_ruling(self, ruling: Ruling) -> RulingEffect:
        """Apply a ruling to the outline, the article, the gaps and the counters (Table 7,
        RU-1 to RU-7). Recorded as ``ruling``, followed by the entries of the returned effect.

        *None*, *repeat* and *reject* change nothing. *Planned* moves the named planned part
        to directly after the pointer (RU-5). *Accept* adds the new answer parts directly after
        the pointer, in the order given, and raises ``accepted`` by one (RU-6). *Gap* records
        the question as a gap (RU-7). *Strengthen* marks the earlier question as strengthened
        and leaves a rewrite owed: ``strengthen_segment`` must replace the text of the segment
        that answered it before the run goes on (RU-3).

        Refused: out of turn (as ``log_question``); a ruling that does not name the question
        waiting for one, or a *none* while a question waits (RU-1); an earlier question, a part
        or a truth that does not exist (PI-1); a *strengthen* whose earlier question was not
        ruled accept or planned, whose answer is not yet written, or which was strengthened
        before (RU-3); a *repeat* where *strengthen* applies (RU-1); a *planned* that names a
        written part (PI-1); an *accept* with more than ``answers_per_question`` parts (RU-6).
        """
        _expect(ruling, Ruling, "apply_ruling")
        if ruling.kind is RulingKind.NONE:
            if self._open is not None:
                raise StateError(
                    "RU-1",
                    f"question {self._open} is waiting for a ruling; none is for a consultation "
                    "with no question",
                )
            self._consultation("a ruling of none is recorded")
            self._consulted_at = self._pointer
            self._consultations += 1
            self._new_parts = ()
            return RulingEffect(ruling)

        self._writing("a ruling is applied")
        self._ready_to_go_on("a ruling is applied")
        asked = self._question_to_rule(ruling)
        assert self._outline is not None
        effect = RulingEffect(ruling)
        outline = list(self._outline)
        moved_for = dict(self._moved_for)
        strengthen: Question | None = None
        new_parts: tuple[str, ...] = ()
        gap: Gap | None = None

        if ruling.kind in (RulingKind.STRENGTHEN, RulingKind.REPEAT):
            earlier = self.question(ruling.earlier or "")
            if earlier is None:
                raise StateError(
                    "PI-1",
                    f"the ruling names earlier question {ruling.earlier}, which does not exist",
                )
            problem = self._why_not_strengthen(earlier)
            if ruling.kind is RulingKind.STRENGTHEN:
                if problem is not None:
                    raise StateError("RU-3", problem)
                strengthen = earlier
            elif problem is None:
                raise StateError(
                    "RU-1",
                    f"question {earlier.id} was answered and has not been strengthened, so the "
                    "first ruling whose condition holds is strengthen, not repeat (Table 7)",
                )
        elif ruling.kind is RulingKind.PLANNED:
            index = next((i for i, p in enumerate(outline) if p.id == ruling.part), None)
            if index is None:
                raise StateError(
                    "PI-1", f"the ruling names part {ruling.part}, which does not exist"
                )
            if index < self._pointer:
                raise StateError(
                    "PI-1",
                    f"a planned ruling names part {ruling.part}, which is already written; "
                    "written parts never move (WL-4)",
                )
            outline.insert(self._pointer, outline.pop(index))
            moved_for[ruling.part] = (*moved_for.get(ruling.part, ()), asked.id)
        elif ruling.kind is RulingKind.ACCEPT:
            most = self._parameters.answers_per_question
            if len(ruling.new_parts) > most:
                raise StateError(
                    "RU-6",
                    f"an accept adds at most {most} answer part{'s' if most != 1 else ''} "
                    f"(answers_per_question), and this one adds {len(ruling.new_parts)}",
                )
            for new in ruling.new_parts:
                self._need_truths("a new part", new.truths)
            made = [
                Part(
                    f"p{self._parts_made + number}",
                    PartOrigin.ANSWER,
                    new.truths,
                    question=asked.id,
                    heading=new.heading,
                )
                for number, new in enumerate(ruling.new_parts, start=1)
            ]
            outline[self._pointer : self._pointer] = made
            new_parts = tuple(p.id for p in made)
        elif ruling.kind is RulingKind.GAP:
            gap = Gap(GapSource.RULING, asked.text, asked.id)

        # Every check has passed: commit.
        self._outline = outline
        self._moved_for = moved_for
        self._parts_made += len(new_parts)
        self._new_parts = new_parts
        self._replace_question(replace(asked, ruling=ruling))
        self._open = None
        if strengthen is not None:
            self._replace_question(replace(strengthen, strengthened=True))
            self._owed_strengthen = strengthen.id
            effect = replace(effect, rewrite=self.answer_parts(strengthen.id))
        if gap is not None:
            self._gaps.append(gap)
            effect = replace(effect, gap=gap)
        if ruling.kind is RulingKind.PLANNED:
            assert ruling.part is not None
            effect = replace(
                effect, outline_change=self._change(OutlineChangeKind.MOVE, [ruling.part])
            )
        if ruling.kind is RulingKind.ACCEPT:
            self._accepted += 1
            self._pause_due = self._accepted % self._parameters.pause_every == 0
            effect = replace(
                effect,
                outline_change=self._change(OutlineChangeKind.ADD, new_parts),
                pause_due=self._pause_due,
            )
        return effect

    def strengthen_segment(self, rewrite: Rewrite) -> WrittenSegment:
        """Replace, in its place, the text of the segment that answered the question a
        Strengthen ruling named, and record its new truths (RU-3). Recorded as ``rewrite``.
        It adds no part and moves nothing. Returns the segment as it now reads.

        Refused: when no Strengthen ruling is waiting for its rewrite (RU-3); a rewrite whose
        cause is not *strengthen*; a part that did not answer the earlier question (RU-3); a
        truth that does not exist (PI-1); a text that is not one paragraph.
        """
        _expect(rewrite, Rewrite, "strengthen_segment")
        self._writing("a segment is strengthened")
        if self._owed_strengthen is None:
            raise StateError(
                "RU-3",
                "no strengthen ruling is waiting for its rewrite; a segment is "
                "rewritten in the loop only by a strengthen ruling",
            )
        if rewrite.cause is not RewriteCause.STRENGTHEN:
            raise StateError(
                "RU-3",
                f"strengthen_segment takes a rewrite of cause strengthen, not "
                f"{rewrite.cause.value}",
            )
        allowed = self.answer_parts(self._owed_strengthen)
        if rewrite.part not in allowed:
            raise StateError(
                "RU-3",
                f"the rewrite names {rewrite.part}, but question {self._owed_strengthen} was "
                f"answered by {_named(allowed)}",
            )
        written = self._rewritten(rewrite)
        self._owed_strengthen = None
        return written

    def reorder_planned(self, order: Sequence[str], reason: str) -> OutlineChange:
        """After an accept, put the planned parts that follow the new part in a new order
        (WL-8). ``order`` names exactly the parts of ``reorderable``; ``reason`` is the
        Writer's. Recorded as ``outline_change`` (``reorder``).

        Refused: when the last ruling was not an accept, or a segment was written since
        (WL-8); an order that names a written part (WL-4), a new part of the accept (WL-8) or a
        part that does not exist (PI-1), or that is not a rearrangement of ``reorderable``;
        no reason (WL-8).
        """
        self._writing("the planned parts are reordered")
        if isinstance(order, str):
            raise TypeError("reorder_planned takes a list of part identifiers")
        order = tuple(order)
        if not self._new_parts:
            raise StateError(
                "WL-8",
                "the planned parts may be reordered only after an accept, before the next "
                "segment is written",
            )
        assert self._outline is not None
        written = {p.id for p in self._outline[: self._pointer]}
        known = {p.id for p in self._outline}
        for identifier in order:
            if identifier in written:
                raise StateError(
                    "WL-4", f"part {identifier} is written; written parts are never reordered"
                )
            if identifier in self._new_parts:
                raise StateError(
                    "WL-8",
                    f"part {identifier} is the new answer part, which stays directly after the "
                    "pointer; only the planned parts that follow it are reordered",
                )
            if identifier not in known:
                raise StateError("PI-1", f"the order names part {identifier}, which does not exist")
        following = self.reorderable
        if len(set(order)) != len(order) or set(order) != set(following):
            raise StateError(
                "WL-8",
                f"the order ({_named(order)}) is not a rearrangement of the planned parts that "
                f"follow the new part ({_named(following)})",
            )
        if not isinstance(reason, str) or not reason.strip():
            raise StateError("WL-8", "a reorder is recorded with the Writer's reason")
        by_id = {p.id: p for p in self._outline}
        fixed = self._pointer + len(self._new_parts)
        self._outline[fixed:] = [by_id[identifier] for identifier in order]
        return self._change(OutlineChangeKind.REORDER, [p.id for p in self._outline], reason)

    def resolve_pause(self, pause: Pause) -> PauseChoice:
        """Answer the pause (WL-10) and return what the run does: *continue* goes on
        consulting, *wrap up* stops consulting so that the planned parts are written and the
        run goes to its ending, and *stop* ends the run at once (WL-11). A pause with no
        choice is *wrap up*. Recorded as ``pause``.

        Refused: when no pause is due (WL-10); a pause whose ``x`` is not ``accepted``.
        """
        _expect(pause, Pause, "resolve_pause")
        self._live()
        if not self._pause_due:
            raise StateError(
                "WL-10",
                "no pause is due; the run pauses when the accepted questions reach a multiple "
                f"of {self._parameters.pause_every}",
            )
        if pause.x != self._accepted:
            raise StateError(
                "WL-10", f"the pause gives x = {pause.x}, but {self._accepted} are accepted"
            )
        self._pause_due = False
        outcome = pause.outcome
        if outcome is PauseChoice.WRAP_UP:
            self._consulting = False
        elif outcome is PauseChoice.STOP:
            self._stopped = True
        return outcome

    def stop_consulting(self) -> None:
        """Stop consulting the Reader: the planned parts that remain are written without a
        consultation, and a question left unruled stays so. This is what a fault at a
        consultation or a ruling does (Table 11); *wrap up* at the pause does it through
        ``resolve_pause``. Recorded by the ``fault`` entry. Calling it again changes nothing.

        Refused: before the outline is set, or after the conclusion.
        """
        self._writing("consulting stops")
        self._consulting = False

    def write_segment(self, segment: Segment) -> WrittenSegment:
        """Write one body segment from the first planned part, and advance the pointer by one
        (WL-3). The segment carries its text, the truths it rests on (WL-5), and, from its
        part, its purpose (WL-6). Recorded as ``segment``. Returns the segment as held.

        Refused: a segment that names any part but the first planned one (WL-3), a written
        part (WL-3) or a part that does not exist (PI-1); before the title (WL-1); while the
        run is consulting and this text has had no consultation, or its question no ruling
        (WL-2); while a pause (WL-10) or a strengthened rewrite (RU-3) is owed; a truth that
        does not exist (PI-1); a heading where the part has none, or none where it has one
        (WL-7); a text that is not one paragraph (WL-3).
        """
        _expect(segment, Segment, "write_segment")
        self._writing("a segment is written")
        if segment.part in RESERVED_PARTS:
            raise StateError(
                "WL-3",
                f"write_segment writes a body segment; the {segment.part} goes through "
                f"{'write_title' if segment.part == TITLE else 'add_conclusion'}",
            )
        if self._title is None:
            raise StateError("WL-1", "the article begins with its title; write it first")
        self._ready_to_go_on("a segment is written")
        self._consulted("a segment is written")
        part = self.next_part
        if part is None:
            raise StateError("WL-9", "no planned part remains; the loop has ended")
        if segment.part != part.id:
            named = self.part(segment.part)
            if named is None:
                raise StateError(
                    "PI-1", f"the segment names part {segment.part}, which does not exist"
                )
            if named in self.written:
                raise StateError(
                    "WL-3", f"part {segment.part} is already written; a part is written once"
                )
            raise StateError(
                "WL-3",
                f"the next segment is written from the first planned part, {part.id}, not "
                f"{segment.part}",
            )
        what = f"segment {part.id}"
        self._need_truths(what, segment.truths)
        self._need_heading(what, part.heading is not None, segment.heading, "its part")
        _check_paragraph(what, segment.text)
        answers = (*((part.question,) if part.question else ()), *self._moved_for.get(part.id, ()))
        written = WrittenSegment(
            part.id, segment.text, segment.truths, segment.heading, part.origin, answers
        )
        self._body.append(written)
        self._pointer += 1
        self._new_parts = ()
        return written

    # ------------------------------------------------------------------ the ending

    def add_conclusion(self, segment: Segment) -> WrittenSegment:
        """Write the conclusion, placed last (EN-2). Its truths must all be truths a body
        segment already rests on (EN-3). Recorded as ``segment`` (part ``conclusion``).

        Refused: a segment of any other part; a second conclusion; while a planned part
        remains (WL-9); while the run is consulting and the last segment has had no
        consultation, or its question no ruling (WL-2); while a pause or a strengthened rewrite
        is owed; a truth that does not exist (PI-1) or that no body segment rests on (EN-3); a
        text that is not one paragraph.
        """
        _expect(segment, Segment, "add_conclusion")
        self._writing("the conclusion is written")
        if segment.part != CONCLUSION:
            raise StateError(
                "EN-2", f"add_conclusion writes the conclusion, not part {segment.part}"
            )
        if self._title is None:
            raise StateError("WL-1", "the article begins with its title; write it first")
        self._ready_to_go_on("the conclusion is written")
        if self.planned:
            raise StateError(
                "WL-9",
                f"planned parts remain ({_named(p.id for p in self.planned)}); the conclusion "
                "is written after the loop",
            )
        self._consulted("the conclusion is written")
        self._need_truths("the conclusion", segment.truths)
        self._need_used("the conclusion", segment.truths, self.used_truths)
        if segment.heading is not None:
            _check_line("the conclusion", "heading", segment.heading)
        _check_paragraph("the conclusion", segment.text)
        self._conclusion = WrittenSegment(CONCLUSION, segment.text, segment.truths, segment.heading)
        return self._conclusion

    def draft_verdict(self, verdict: ReaderVerdict) -> None:
        """Take the Reader's verdict on the whole draft (EN-4). It ends the revision pass in
        progress, if there is one. Recorded as the ``reader_answer`` of a verdict request.

        Refused: before the conclusion (EN-4); after a *yes*; after a *no* with no revision
        pass since (EN-5).
        """
        _expect(verdict, ReaderVerdict, "draft_verdict")
        self._ending("EN-4", "the draft verdict is asked on the whole draft, conclusion included")
        if self._verdicts and self._verdicts[-1].is_yes:
            raise StateError("EN-5", "the draft verdict was yes; it is not asked again")
        if self._verdicts and not self._revising:
            raise StateError(
                "EN-5", "after a no the verdict is asked again only after a revision pass"
            )
        self._verdicts.append(verdict)
        self._revising = False

    def begin_revision(self) -> int:
        """Begin a revision pass after a draft verdict of *no* (EN-5). Returns its number,
        from 1. A pass has no entry of its own in the record: it is the ``rewrite`` entries
        between one draft verdict and the next verdict request.

        Refused: unless the last draft verdict is *no* (EN-5); while a pass is in progress;
        once ``max_revisions`` passes were made (EN-6).
        """
        self._ending("EN-5", "a revision pass follows a draft verdict of no")
        if not self._verdicts or self._verdicts[-1].is_yes:
            raise StateError("EN-5", "a revision pass follows a draft verdict of no")
        if self._revising:
            raise StateError(
                "EN-5", f"revision pass {self._revisions} is in progress; ask the verdict again"
            )
        if self._revisions >= self._parameters.max_revisions:
            raise StateError(
                "EN-6",
                f"all {self._parameters.max_revisions} revision passes were made; the run "
                "proceeds whatever the verdict",
            )
        self._revisions += 1
        self._revising = True
        return self._revisions

    def revise_segment(self, rewrite: Rewrite) -> WrittenSegment:
        """Replace a segment's text in its place during a revision pass (EN-5). The segment is
        a body segment or the conclusion; no segment is added, removed or moved, and the title
        never changes. Recorded as ``rewrite``. Returns the segment as it now reads.

        Refused: outside a revision pass (EN-5); a rewrite whose cause is not *revision*; a
        part with no segment (PI-1); a truth that does not exist (PI-1); a conclusion that
        would rest on a truth no body segment rests on, whether its own truths change or a
        body segment's do (EN-3); a text that is not one paragraph.
        """
        _expect(rewrite, Rewrite, "revise_segment")
        self._ending("EN-5", "segments are revised after the conclusion and a verdict of no")
        if not self._revising:
            raise StateError(
                "EN-5", "a segment is revised only in a revision pass; call begin_revision first"
            )
        if rewrite.cause is not RewriteCause.REVISION:
            raise StateError(
                "EN-5",
                f"revise_segment takes a rewrite of cause revision, not {rewrite.cause.value}",
            )
        return self._rewritten(rewrite)

    def add_verdict_gap(self, text: str) -> Gap:
        """Record as a gap a reason in the last draft verdict that the Writer judges no truth
        can address (EN-7). Recorded as ``gap`` (source ``verdict``).

        Refused: unless the last draft verdict is *no*; a reason that is empty.
        """
        self._ending("EN-7", "a gap from a verdict needs a draft verdict")
        if not self._verdicts or self._verdicts[-1].is_yes:
            raise StateError("EN-7", "a gap from a verdict is a reason given with a verdict of no")
        if not isinstance(text, str) or not text.strip():
            raise StateError("EN-7", "a gap needs the reason it records")
        gap = Gap(GapSource.VERDICT, text)
        self._gaps.append(gap)
        return gap

    def hand_over(self) -> None:
        """Hand the draft to Editing. After it this state changes no more. Recorded as
        ``handover``. A draft cut short by a fault is handed over as it stands (Table 11), so
        neither a conclusion nor a verdict is required.

        Refused: with no body segment written; while a pause is owed (WL-10).
        """
        self._live()
        if not self._body:
            raise StateError(
                "HO-1", "there is no draft to hand over: no body segment has been written"
            )
        if self._pause_due:
            raise StateError("WL-10", "the pause must be answered before the hand-over")
        self._handed_over = True
        self._revising = False

    # ------------------------------------------------------------------ shared checks

    def _live(self) -> None:
        if self._stopped:
            raise StateError("WL-11", "the run was stopped at the pause; it ends at once")
        if self._handed_over:
            raise StateError(
                "HO-1", "the draft was handed over; the drafting flow changes nothing after that"
            )

    def _negotiating(self, awaiting: str, what: str) -> None:
        self._live()
        if self._agreement is not None:
            raise StateError("NG-8", f"the negotiation ended in agreement; {what} is out of turn")
        if self._awaiting != awaiting:
            waiting = (
                f"the negotiation is waiting for {self._awaiting}"
                if self._awaiting is not None
                else "no start is negotiating"
            )
            raise StateError("PI-3", f"{what} is out of turn: {waiting}")
        if awaiting in (_THESIS_ANSWER, _TRUTHS_ANSWER):
            most = self._parameters.max_rounds
            if self._rounds >= most:
                raise StateError(
                    "NG-6",
                    f"this negotiation has used its {most} round{'s' if most != 1 else ''}; "
                    "the start is abandoned",
                )

    def _writing(self, what: str) -> None:
        """The run is in its writing loop: the outline is set and the conclusion is not."""
        self._live()
        if self._outline is None:
            raise StateError(
                "NG-8", f"{what} only after agreement, once the starting outline is set"
            )
        if self._conclusion is not None:
            raise StateError(
                "EN-5",
                f"{what} only in the writing loop, and the conclusion is written; after it no "
                "segment is added, removed or reordered",
            )

    def _ending(self, rule: str, message: str) -> None:
        self._live()
        if self._conclusion is None:
            raise StateError(rule, f"{message}; the conclusion is not written")

    def _ready_to_go_on(self, what: str) -> None:
        if self._pause_due:
            raise StateError("WL-10", f"{what} only after the pause is answered (resolve_pause)")
        if self._owed_strengthen is not None:
            raise StateError(
                "RU-3",
                f"{what} only after the strengthen ruling on question {self._owed_strengthen} "
                "has its rewrite (strengthen_segment)",
            )

    def _consultation(self, what: str) -> None:
        """A new consultation may be made on the article as it stands."""
        self._writing(what)
        if self._title is None:
            raise StateError("WL-2", "the Reader is first consulted after the title")
        if not self._consulting:
            raise StateError(
                "WL-11", "the run has stopped consulting; the Reader is not consulted again"
            )
        self._ready_to_go_on(what)
        if self._open is not None:
            raise StateError("RU-1", f"question {self._open} is still waiting for its ruling")
        if self._consulted_at == self._pointer:
            raise StateError(
                "WL-2",
                "the Reader was already consulted on this text; it is consulted once after "
                "the title and once after every body segment",
            )

    def _consulted(self, what: str) -> None:
        """While consulting, the article as it stands has had its consultation and ruling."""
        if not self._consulting:
            return
        if self._open is not None:
            raise StateError("RU-1", f"{what} only after question {self._open} has its ruling")
        if self._consulted_at != self._pointer:
            raise StateError(
                "WL-2",
                f"{what} only after the Reader was consulted on the article so far; it is "
                "consulted once after the title and once after every body segment",
            )

    def _question_to_rule(self, ruling: Ruling) -> Question:
        named = self.question(ruling.question or "")
        if named is None:
            raise StateError(
                "PI-1", f"the ruling names question {ruling.question}, which does not exist"
            )
        if named.ruling is not None:
            raise StateError(
                "RU-1",
                f"question {named.id} already has its ruling ({named.ruling.kind.value}); a "
                "question gets exactly one",
            )
        if not self._consulting:
            raise StateError(
                "WL-11", "the run has stopped consulting; a question left unruled stays so"
            )
        assert named.id == self._open
        return named

    def _why_not_strengthen(self, earlier: Question) -> str | None:
        """Why a question that repeats ``earlier`` may not be ruled strengthen, or ``None``."""
        kind = earlier.kind
        if kind not in (RulingKind.ACCEPT, RulingKind.PLANNED):
            ruled = "has no ruling" if kind is None else f"was ruled {kind.value}"
            return (
                f"question {earlier.id} {ruled}, not accept or planned, so no segment answers "
                "it and a repeat of it is ruled repeat"
            )
        parts = self.answer_parts(earlier.id)
        waiting = [p.id for p in self.planned if p.id in parts]
        if waiting:
            return (
                f"the answer to question {earlier.id} ({_named(waiting)}) is not written yet; "
                "a repeat of it is ruled repeat"
            )
        if earlier.strengthened:
            return (
                f"question {earlier.id} was strengthened before; strengthen applies at most "
                "once to a question"
            )
        return None

    def _need_truths(self, what: str, truths: Iterable[str]) -> None:
        missing = [t for t in truths if t not in self._truth_ids]
        if missing:
            raise StateError(
                "PI-1",
                f"{what} names {_named(missing)}, which {'is' if len(missing) == 1 else 'are'} "
                "not in the project's truths",
            )

    def _need_starting_truth(self, what: str, truths: Sequence[str]) -> None:
        if self._starting_truth not in truths:
            raise StateError(
                "PI-1",
                f"the truths of {what} ({_named(truths)}) do not contain the starting truth "
                f"{self._starting_truth}",
            )

    @staticmethod
    def _need_used(what: str, truths: Iterable[str], used: Sequence[str]) -> None:
        unused = [t for t in truths if t not in used]
        if unused:
            raise StateError(
                "EN-3",
                f"{what} would rest on {_named(unused)}, which no body segment rests on",
            )

    @staticmethod
    def _need_heading(what: str, expected: bool, heading: str | None, of: str) -> None:
        if heading is None and expected:
            raise StateError(
                "WL-7", f"{what} has no heading, but {of} has one; they are written together"
            )
        if heading is not None and not expected:
            raise StateError("WL-7", f"{what} has a heading, but {of} has none")
        if heading is not None:
            _check_line(what, "heading", heading)

    def _rewritten(self, rewrite: Rewrite) -> WrittenSegment:
        """Replace the text, truths and heading of one written segment, in its place."""
        what = f"the rewrite of {rewrite.part}"
        current = self.segment(rewrite.part)
        if current is None:
            raise StateError(
                "PI-1",
                f"{what} names a segment that does not exist: nothing was written "
                f"from {rewrite.part}",
            )
        self._need_truths(what, rewrite.truths)
        self._need_heading(what, current.heading is not None, rewrite.heading, "the segment")
        _check_paragraph(what, rewrite.text)
        new = replace(current, text=rewrite.text, truths=rewrite.truths, heading=rewrite.heading)
        if rewrite.part == CONCLUSION:
            self._need_used("the conclusion", rewrite.truths, self.used_truths)
            self._conclusion = new
            return new
        index = self._body.index(current)
        if self._conclusion is not None:
            used = {
                t for s in (*self._body[:index], new, *self._body[index + 1 :]) for t in s.truths
            }
            lost = [t for t in self._conclusion.truths if t not in used]
            if lost:
                raise StateError(
                    "EN-3",
                    f"{what} would leave the conclusion resting on {_named(lost)}, which no "
                    "body segment would rest on",
                )
        self._body[index] = new
        return new

    def _replace_question(self, question: Question) -> None:
        index = next(i for i, q in enumerate(self._questions) if q.id == question.id)
        self._questions[index] = question

    def _change(
        self, kind: OutlineChangeKind, parts: Iterable[str], reason: str | None = None
    ) -> OutlineChange:
        return OutlineChange(kind, tuple(parts), self.outline, self._pointer, reason)


# ---------------------------------------------------------------------------------------------
# The invariants and the article


def check_invariants(state: RunState) -> tuple[str, ...]:
    """Test Invariants 1 to 3 of the specification as far as a machine can, and EN-3.

    Returns one line per violation, each beginning with the invariant it breaks; an empty
    tuple means they hold. A state changed only through its operations always passes, so this
    is a check on the operations themselves and on a state rebuilt from a record.

    1. Honesty: every body segment and the conclusion has a recorded set of truths that is not
       empty and names truths of the project. (Whether the text rests on them is a judgement.)
       The conclusion rests only on truths a body segment rests on (EN-3).
    2. Written order: the written parts are a prefix of the outline, in written order.
    3. One purpose: every body segment came from exactly one part, and carries its origin.
    """
    found: list[str] = []
    truths = {truth.id for truth in state.project.truths}
    outline = list(state._outline or [])
    body = list(state._body)
    pointer = state._pointer

    def honest(what: str, segment: WrittenSegment) -> None:
        if not segment.truths:
            found.append(f"Invariant 1 (honesty): {what} rests on no truth")
        missing = [t for t in segment.truths if t not in truths]
        if missing:
            found.append(
                f"Invariant 1 (honesty): {what} names {_named(missing)}, not in the "
                "project's truths"
            )

    for segment in body:
        honest(f"segment {segment.part}", segment)
    if state._conclusion is not None:
        honest("the conclusion", state._conclusion)
        used = {t for segment in body for t in segment.truths}
        unused = [t for t in state._conclusion.truths if t not in used]
        if unused:
            found.append(
                f"Invariant 1 (honesty, EN-3): the conclusion rests on {_named(unused)}, which "
                "no body segment rests on"
            )

    if pointer != len(body):
        found.append(
            f"Invariant 2 (written order): the pointer is {pointer} but {len(body)} "
            f"segment{'s are' if len(body) != 1 else ' is'} written"
        )
    if pointer > len(outline):
        found.append(
            f"Invariant 2 (written order): the pointer is {pointer} but the outline has "
            f"{len(outline)} part{'s' if len(outline) != 1 else ''}"
        )
    written = [part.id for part in outline[: len(body)]]
    segments = [segment.part for segment in body]
    if written != segments:
        found.append(
            "Invariant 2 (written order): the segments were written from "
            f"{_named(segments) or 'no part'}, but the outline begins {_named(written) or 'empty'}"
        )

    by_id: dict[str, list[Part]] = {}
    for part in outline:
        by_id.setdefault(part.id, []).append(part)
    for identifier, same in by_id.items():
        if len(same) > 1:
            found.append(f"Invariant 3 (one purpose): the outline holds part {identifier} twice")
    for identifier in sorted({s for s in segments if segments.count(s) > 1}):
        found.append(f"Invariant 3 (one purpose): two segments were written from {identifier}")
    for segment in body:
        parts = by_id.get(segment.part)
        if not parts:
            found.append(
                f"Invariant 3 (one purpose): segment {segment.part} was written from no part "
                "of the outline"
            )
        elif segment.origin is not parts[0].origin:
            found.append(
                f"Invariant 3 (one purpose): segment {segment.part} does not carry the origin "
                "of its part"
            )
    return tuple(found)


def render_article(state: RunState) -> str:
    """The article so far as Markdown: the title as a ``#`` line, each heading as a ``##``
    line above its paragraph, the paragraphs, and the conclusion last. Blocks are separated by
    one blank line and the text ends with a line ending. Before the title it is empty.

    This is the text a question request shows the Reader (the article so far) and the text a
    draft verdict request shows it (the whole draft).
    """
    blocks: list[str] = []
    if state.title is not None:
        blocks.append(f"# {state.title.strip()}")
    segments = [*state.body, *([state.conclusion] if state.conclusion is not None else [])]
    for segment in segments:
        if segment.heading is not None:
            blocks.append(f"## {segment.heading.strip()}")
        blocks.append(segment.text.strip())
    return "\n\n".join(blocks) + "\n" if blocks else ""


# ---------------------------------------------------------------------------------------------
# Replay


class ReplayError(ValueError):
    """A record that cannot be replayed: an entry asks for a change the rules refuse, or a
    recorded outline, agreement or gap differs from the one rebuilt. ``seq`` is the entry."""

    def __init__(self, seq: int, kind: str, message: str) -> None:
        super().__init__(f"entry {seq} ({kind}): {message}")
        self.seq = seq
        self.kind = kind
        self.message = message


@dataclass(frozen=True)
class ReplayStep:
    """The outline and the article after one entry of the record."""

    seq: int
    kind: EntryKind
    phase: Phase
    outline: tuple[Part, ...]
    pointer: int
    article: str
    """The article as ``render_article`` gives it."""
    accepted: int


@dataclass(frozen=True)
class Replay:
    """What ``replay`` rebuilt: the state after the last entry, and one step per entry."""

    state: RunState
    steps: tuple[ReplayStep, ...]

    def after(self, seq: int) -> ReplayStep:
        """The step after the entry with sequence number ``seq``."""
        for step in self.steps:
            if step.seq == seq:
                return step
        raise KeyError(seq)


def _project_from_snapshot(data: Mapping[str, Any]) -> ProjectContent:
    """The project as the ``run_start`` entry recorded it (``ProjectContent.to_dict``)."""
    defaults = data.get("defaults") or {}
    return ProjectContent(
        name=str(data.get("name", "")),
        type=data.get("type"),
        defaults=Defaults(
            persona=defaults.get("persona"),
            benefit=defaults.get("benefit"),
            starting_truth=defaults.get("starting_truth"),
            length=defaults.get("length"),
        ),
        persuasive=freeze(data.get("persuasive") or {}),
        truths=tuple(
            Truth(t["id"], t["statement"], t.get("source")) for t in data.get("truths", ())
        ),
        benefits=tuple(Benefit(b["id"], b["statement"]) for b in data.get("benefits", ())),
        personas=tuple(
            Persona(p["id"], p["name"], p["soul_document"]) for p in data.get("personas", ())
        ),
    )


class _Replayer:
    """Applies the entries of one record to a new state, one at a time."""

    def __init__(self) -> None:
        self.state: RunState | None = None
        self.requests: dict[int, ReaderRequestKind] = {}
        self.last_request: int | None = None
        self.change: OutlineChange | None = None
        self.gap: Gap | None = None

    def apply(self, entry: Entry) -> None:
        if entry.kind is EntryKind.RUN_START:
            if self.state is not None:
                raise ValueError("a record has one run_start, and this is a second")
            self.state = RunState(
                _project_from_snapshot(entry.data.get("project") or {}),
                PersuasiveParameters.from_dict(entry.data.get("parameters") or {}),
            )
            return
        if self.state is None:
            raise ValueError("the record does not begin with run_start")
        handler = getattr(self, f"_{entry.kind.value}", None)
        if handler is not None:
            handler(self.state, entry)

    # One method per kind of entry that changes or checks the state. Kinds with no method
    # (handover's data, redraft, edit_pass, retry, run_end) leave it as it is.

    def _selection(self, state: RunState, entry: Entry) -> None:
        state.select(Selection.from_dict(entry.data))

    def _draw(self, state: RunState, entry: Entry) -> None:
        number = state.begin_start(entry.data["truth"])
        if entry.data.get("start") != number:
            raise ValueError(f"records start {entry.data.get('start')}, but it is start {number}")

    def _proposal(self, state: RunState, entry: Entry) -> None:
        state.propose(Proposal.from_dict(entry.data))

    def _decision(self, state: RunState, entry: Entry) -> None:
        state.decide(NegotiationDecision.from_dict(entry.data))

    def _ordering(self, state: RunState, entry: Entry) -> None:
        state.order(Ordering.from_dict(entry.data))

    def _reader_request(self, state: RunState, entry: Entry) -> None:
        kind = ReaderRequestKind(entry.data["kind"])
        self.requests[entry.seq] = kind
        self.last_request = entry.seq
        if kind is ReaderRequestKind.VERDICT and self._pass_not_begun(state):
            state.begin_revision()  # a pass that rewrote nothing

    def _reader_answer(self, state: RunState, entry: Entry) -> None:
        request = entry.refs[0] if entry.refs else self.last_request
        if request not in self.requests:
            raise ValueError("answers no recorded request to the Reader")
        kind = self.requests[request]
        if kind is ReaderRequestKind.THESIS:
            state.thesis_answer(ReaderVerdict.from_dict(entry.data))
        elif kind is ReaderRequestKind.TRUTHS:
            state.truths_answer(ReaderVerdict.from_dict(entry.data))
        elif kind is ReaderRequestKind.QUESTION:
            question = ReaderQuestion.from_dict(entry.data)
            if not question.is_none:
                state.log_question(question)
        elif state.phase is not Phase.HANDED_OVER:
            state.draft_verdict(ReaderVerdict.from_dict(entry.data))
        # A verdict after the hand-over is the final verdict (HO-6): nothing follows from it.

    def _agreement(self, state: RunState, entry: Entry) -> None:
        rebuilt = None if state.agreement is None else state.agreement.to_dict()
        self._same("agreement", entry.data, rebuilt)

    def _outline_change(self, state: RunState, entry: Entry) -> None:
        recorded = OutlineChange.from_dict(entry.data)
        if recorded.change is OutlineChangeKind.START:
            made: OutlineChange | None = state.start_outline()
        elif recorded.change is OutlineChangeKind.REORDER:
            ids = [part.id for part in recorded.outline]
            following = len(state.reorderable)
            order = ids[len(ids) - following :] if following else ids[state.pointer :]
            made = state.reorder_planned(order, recorded.reason or "")
        else:
            made, self.change = self.change, None
            if made is None:
                raise ValueError(
                    f"records a part {recorded.change.value}, but no ruling before it made one"
                )
        self._same("outline", recorded.to_dict(), made.to_dict())

    def _ruling(self, state: RunState, entry: Entry) -> None:
        effect = state.apply_ruling(Ruling.from_dict(entry.data))
        self.change, self.gap = effect.outline_change, effect.gap

    def _segment(self, state: RunState, entry: Entry) -> None:
        segment = Segment.from_dict(entry.data)
        if segment.is_title:
            state.write_title(segment)
        elif segment.is_conclusion:
            state.add_conclusion(segment)
        else:
            state.write_segment(segment)

    def _rewrite(self, state: RunState, entry: Entry) -> None:
        rewrite = Rewrite.from_dict(entry.data)
        if rewrite.cause is RewriteCause.STRENGTHEN:
            state.strengthen_segment(rewrite)
            return
        if self._pass_not_begun(state):
            state.begin_revision()
        state.revise_segment(rewrite)

    def _gap(self, state: RunState, entry: Entry) -> None:
        recorded = Gap.from_dict(entry.data)
        if recorded.source is GapSource.VERDICT:
            state.add_verdict_gap(recorded.text)
            return
        made, self.gap = self.gap, None
        if made is None:
            raise ValueError("records a gap from a ruling, but no gap ruling before it made one")
        self._same("gap", recorded.to_dict(), made.to_dict())

    def _pause(self, state: RunState, entry: Entry) -> None:
        state.resolve_pause(Pause.from_dict(entry.data))

    def _handover(self, state: RunState, entry: Entry) -> None:
        state.hand_over()

    def _fault(self, state: RunState, entry: Entry) -> None:
        # A fault in the writing loop ends consulting (Table 11).
        if state.phase in (Phase.WRITING, Phase.PAUSED) and state.outline and state.consulting:
            state.stop_consulting()

    @staticmethod
    def _pass_not_begun(state: RunState) -> bool:
        """A draft verdict of no was given and no revision pass has begun since."""
        return (
            state.phase is Phase.ENDING and bool(state.verdicts) and not state.verdicts[-1].is_yes
        )

    @staticmethod
    def _same(what: str, recorded: Any, rebuilt: Any) -> None:
        if recorded != rebuilt:
            raise ValueError(
                f"the recorded {what} differs from the one rebuilt: recorded {recorded!r}, "
                f"rebuilt {rebuilt!r}"
            )


def replay(entries: Iterable[Entry] | RecordContents | str | Path) -> Replay:
    """Rebuild the state of a run from its record alone, with no request to a model (RC-4).

    ``entries`` is the record's entries in order, the ``RecordContents`` that ``read_record``
    returns, or the path of a record file. Each entry is applied to a new ``RunState`` as the
    operation it records (``docs/persuasive-state.md`` gives the table), under the same rules
    as the run itself. The result holds the state after the last entry and, for every entry,
    the outline, the pointer and the article after it.

    Raises ``ReplayError``, naming the entry, when the record does not begin with
    ``run_start``, when an entry asks for a change the rules refuse, and when a recorded
    outline, agreement or gap is not the one rebuilt. A record that replays is one in which
    the Controller did only what the recorded outputs, choices and draws allow (RL-5).
    """
    if isinstance(entries, (str, Path)):
        entries = read_record(entries).entries
    elif isinstance(entries, RecordContents):
        entries = entries.entries
    replayer = _Replayer()
    steps: list[ReplayStep] = []
    for entry in entries:
        try:
            replayer.apply(entry)
        except KeyError as error:
            raise ReplayError(entry.seq, entry.kind.value, f"its data has no {error}") from error
        except (StateError, MessageError, ValueError, TypeError) as error:
            raise ReplayError(entry.seq, entry.kind.value, str(error)) from error
        state = replayer.state
        assert state is not None
        steps.append(
            ReplayStep(
                seq=entry.seq,
                kind=entry.kind,
                phase=state.phase,
                outline=state.outline,
                pointer=state.pointer,
                article=render_article(state),
                accepted=state.accepted,
            )
        )
    if replayer.state is None:
        raise ReplayError(0, "run_start", "the record is empty")
    return Replay(replayer.state, tuple(steps))
