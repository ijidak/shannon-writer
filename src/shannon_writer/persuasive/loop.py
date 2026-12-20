"""The writing loop of a persuasive run (specification, Sections 5.4 and 5.5, Algorithm 3,
Table 7, WL-1 to WL-11, RU-1 to RU-7).

``write_draft(state, reader, writer, record)`` starts from a state that has an agreement and
writes the draft: the title, then one segment at a time. Each pass consults the Reader once
with the whole article so far, has the Writer rule on the question, and writes exactly one
segment from the first planned part (WL-2, WL-3). The loop ends at the first consultation that
leaves no planned part (WL-9). It does not write the conclusion: the ending does.

The rules of the run live in ``persuasive.state``. This module adds the requests to the two
models and the order of events, and writes the record entries of what the Writer returned
(``docs/run-record.md``). It makes four kinds of request to the Writer, each through
``WriterRole.ask``, each with its own prompt file after ``writer.md``:

==================  ====================  ==========  =========================================
request             prompt file           step        what the reply becomes
==================  ====================  ==========  =========================================
the title           ``loop-title.md``     segment     ``Segment`` of part ``title`` (WL-1)
a ruling            ``loop-ruling.md``    ruling      ``Ruling`` on the question (Table 7)
a segment           ``loop-segment.md``   segment     ``Segment`` of the first planned part
a strengthened      ``loop-strengthen.md``  rewrite   ``Rewrite`` of the earlier answer (RU-3)
answer
==================  ====================  ==========  =========================================

**A reply is applied to the state while it is being read.** ``WriterRole.ask`` asks again, with
the reason, when reading a reply raises ``BadReply``. Each reply here is turned into its message
and passed to the state's operation inside that reading, so a reply the state refuses
(``StateError``: a Planned ruling that names a written part, a segment with a blank line in it)
is a failed request like any other (PI-1). A refused operation changes nothing, so the next
attempt starts from the same state.

**The ruling request** shows the Writer everything the run holds that bears on the question
(RL-3): the soul document, the promise, the thesis, every truth of the project, the outline with
what is written and what is planned, the question log with the earlier rulings, the article so
far and the question. Its reply walks the tests of Table 7 in their order: ``same_as`` (is it
the same as an earlier question), ``fundamental`` (RU-4), then the ruling. A reply whose ruling
contradicts its own tests is refused. When the Reader has no question the ruling *none* is
recorded and the Writer is not asked.

**The pause.** ``ask_pause`` is called with the number of accepted questions each time an accept
brings it to a multiple of ``pause_every`` (WL-10), and returns ``continue``, ``wrap up`` or
``stop`` (a ``PauseChoice`` or its text), or ``None`` when the person gave no answer. A run with
no ``ask_pause`` is unattended. With nobody to answer, the choice is *wrap up*. The ``pause``
entry is written either way. How the question is worded for the person is the caller's business.

**Faults** (Table 11). If the Reader fails at a consultation, or the Writer fails to rule, the
loop stops consulting and writes the planned parts that remain; a question the Writer could not
rule on stays unruled. If the Writer fails to write the title, a segment or a strengthened
answer, the loop stops writing and returns the draft as it stands. The roles write the ``fault``
entry; this module writes none. ``should_cancel`` is asked before every request to a model and
before the pause.

ADR 0027 records the choices the specification leaves open.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from shannon_writer.modes._prompting import BadReply, json_object
from shannon_writer.persuasive.messages import (
    TITLE,
    NewPart,
    Part,
    PartOrigin,
    Pause,
    PauseChoice,
    Rewrite,
    RewriteCause,
    Ruling,
    RulingKind,
    Segment,
)
from shannon_writer.persuasive.reader import Reader, ReaderFault
from shannon_writer.persuasive.record import Actor, EntryKind, RecordWriter, read_record
from shannon_writer.persuasive.state import (
    OutlineChange,
    Question,
    RulingEffect,
    RunState,
    StateError,
    render_article,
)
from shannon_writer.persuasive.writer_role import WriterRole, WriterRoleFault

__all__ = [
    "REWRITE_SCHEMA",
    "RULING_PROMPT",
    "RULING_SCHEMA",
    "SEGMENT_PROMPT",
    "SEGMENT_SCHEMA",
    "STRENGTHEN_PROMPT",
    "TITLE_PROMPT",
    "TITLE_SCHEMA",
    "LoopEnd",
    "LoopResult",
    "write_draft",
]

TITLE_PROMPT = "loop-title.md"
"""Asks for the title: a statement of the promise that makes no factual claim (WL-1)."""
RULING_PROMPT = "loop-ruling.md"
"""Asks for a ruling on the Reader's question, by the tests of Table 7 in their order."""
SEGMENT_PROMPT = "loop-segment.md"
"""Asks for one segment, written from the first planned part and its truths (WL-3, WL-5)."""
STRENGTHEN_PROMPT = "loop-strengthen.md"
"""Asks for the rewrite of an answer whose question came back (RU-3)."""

_TEXT: dict[str, Any] = {"type": "string"}
_IDS: dict[str, Any] = {"type": "array", "items": {"type": "string"}}

TITLE_SCHEMA: dict[str, Any] = json_object({"title": _TEXT})
"""The reply to the title request."""

RULING_SCHEMA: dict[str, Any] = json_object(
    {
        "same_as": _TEXT,
        "fundamental": {"type": "boolean"},
        "ruling": {
            "type": "string",
            "enum": [kind.value for kind in RulingKind if kind is not RulingKind.NONE],
        },
        "reason": _TEXT,
        "part": _TEXT,
        "new_parts": {"type": "array", "items": json_object({"truths": _IDS, "heading": _TEXT})},
        "reorder": _IDS,
        "reorder_reason": _TEXT,
    }
)
"""The reply to a ruling request, in the order the tests are made: ``same_as`` (an earlier
question's identifier, or empty), ``fundamental``, then the ruling and what it needs. An empty
string or an empty list stands for nothing."""

SEGMENT_SCHEMA: dict[str, Any] = json_object({"heading": _TEXT, "text": _TEXT, "truths": _IDS})
"""The reply to a segment request. ``heading`` is empty when the part has none."""

REWRITE_SCHEMA: dict[str, Any] = json_object(
    {"part": _TEXT, "heading": _TEXT, "text": _TEXT, "truths": _IDS}
)
"""The reply to a strengthen request: which part's segment was rewritten, and its new text."""

_KIND_OF_PART = {PartOrigin.PROOF: "proof step", PartOrigin.ANSWER: "answer"}
_REPEATS = (RulingKind.STRENGTHEN, RulingKind.REPEAT)


# ---------------------------------------------------------------------------------------------
# The result


class LoopEnd(StrEnum):
    """How the writing loop ended."""

    FINISHED = "finished"
    """No planned part remains (WL-9). The run goes on to the ending."""
    STOPPED = "stopped"
    """The person chose *stop* at the pause (WL-11): the draft is delivered as it stands, with
    the outcome Partial and no further stage."""
    WRITER_FAILED = "writer_failed"
    """The Writer could not write the title, a segment or a strengthened answer, after its
    retries (Table 11): writing stopped, and the draft is handed over as it stands. The run goes
    straight to the hand-over, with no conclusion and no verdict: parts are still planned, or a
    rewrite is still owed, so ``run_ending`` refuses this state. When no body segment was
    written there is no draft to hand over, and the run is Rejected."""
    CANCELLED = "cancelled"
    """``should_cancel`` said to stop. Nothing was written after it."""


@dataclass(frozen=True)
class LoopResult:
    """How the writing loop ended. The draft, the question log and the gaps are in the state.

    ``faults`` holds the ``ReaderFault`` or ``WriterRoleFault`` that ended consulting or
    writing, in the order they happened: at most one that ended consulting, and one that ended
    writing. ``unruled`` is the question the Writer could not rule on, if that is what ended
    consulting. ``pauses`` holds every pause reached, with the choice made.
    """

    end: LoopEnd
    faults: tuple[ReaderFault | WriterRoleFault, ...] = ()
    unruled: str | None = None
    pauses: tuple[Pause, ...] = ()

    @property
    def finished(self) -> bool:
        """Every planned part is written: the ending comes next, and ``run_ending`` accepts the
        state. This is so also when a fault ended consulting (``cut_short`` is then true)."""
        return self.end is LoopEnd.FINISHED

    @property
    def cut_short(self) -> bool:
        """A fault, a *stop* or a cancellation cut the drafting short: the run is Partial at
        best. A *wrap up* at the pause does not cut it short."""
        return bool(self.faults) or self.end is not LoopEnd.FINISHED

    @property
    def wrapped_up(self) -> bool:
        """A pause ended in *wrap up*, chosen or for want of an answer (WL-10)."""
        return any(pause.outcome is PauseChoice.WRAP_UP for pause in self.pauses)


# ---------------------------------------------------------------------------------------------
# The loop


def write_draft(
    state: RunState,
    reader: Reader,
    writer: WriterRole,
    record: RecordWriter,
    *,
    ask_pause: Callable[[int], PauseChoice | str | None] | None = None,
    should_cancel: Callable[[], bool] | None = None,
    agreement_seq: int | None = None,
) -> LoopResult:
    """Write the draft of a persuasive run (Algorithm 3). See the module docstring.

    ``state`` has an agreement and no segment yet: this sets the starting outline, has the
    title written, and then consults, rules and writes until no planned part remains. ``reader``
    and ``writer`` are the two roles and ``record`` the run's record, which all three write to.

    ``ask_pause`` makes the run attended: it is called with the number of accepted questions at
    each pause and returns a ``PauseChoice`` (or ``"continue"``, ``"wrap up"``, ``"stop"``), or
    ``None`` for no answer. ``should_cancel`` is asked between steps. ``agreement_seq`` is the
    record's ``agreement`` entry (``NegotiationResult.agreement_seq``), which the starting
    outline's entry refers to; when it is not given it is looked up in the record.

    Returns a ``LoopResult``. The state and the record are left ready for what comes next.
    After ``finished`` that is the ending (``run_ending``), also when a fault ended consulting
    on the way. After ``writer_failed`` it is the hand-over of the draft as it stands, if a body
    segment was written. After ``stopped`` and ``cancelled`` no stage follows.
    """
    loop = _Loop(state, reader, writer, record, ask_pause, should_cancel, agreement_seq)
    return loop.run()


class _Ended(Exception):
    """The loop ends here, before the outline is empty."""

    def __init__(self, end: LoopEnd) -> None:
        super().__init__(end.value)
        self.end = end


@dataclass(frozen=True)
class _Ruled:
    """A ruling that was applied, with what it changed."""

    ruling: Ruling
    effect: RulingEffect
    reorder: OutlineChange | None = None


class _Loop:
    def __init__(
        self,
        state: RunState,
        reader: Reader,
        writer: WriterRole,
        record: RecordWriter,
        ask_pause: Callable[[int], PauseChoice | str | None] | None,
        should_cancel: Callable[[], bool] | None,
        agreement_seq: int | None,
    ) -> None:
        self.state = state
        self.reader = reader
        self.writer = writer
        self.record = record
        self.ask_pause = ask_pause
        self.should_cancel = should_cancel
        self.agreement_seq = agreement_seq
        self.faults: list[ReaderFault | WriterRoleFault] = []
        self.unruled: str | None = None
        self.pauses: list[Pause] = []
        self.latest: dict[str, int] = {}  # part -> the entry that holds its latest text

    # ------------------------------------------------------------------ the order of events

    def run(self) -> LoopResult:
        state = self.state
        if state.agreement is None or state.selection is None:
            raise StateError("NG-8", "the draft is written on agreement, and there is none yet")
        try:
            self._begin()
            while True:
                if state.consulting:
                    self._consult()
                if not state.planned:
                    return self._result(LoopEnd.FINISHED)
                self._write_next()
        except _Ended as ended:
            return self._result(ended.end)

    def _result(self, end: LoopEnd) -> LoopResult:
        return LoopResult(end, tuple(self.faults), self.unruled, tuple(self.pauses))

    def _check_cancel(self) -> None:
        if self.should_cancel is not None and self.should_cancel():
            raise _Ended(LoopEnd.CANCELLED)

    def _writer_failed(self, fault: WriterRoleFault) -> _Ended:
        """The Writer could not write: stop writing, and hand over what there is (Table 11)."""
        self.faults.append(fault)
        self.state.stop_consulting()  # as replay does for every fault in the writing loop
        return _Ended(LoopEnd.WRITER_FAILED)

    def _begin(self) -> None:
        """Set the starting outline and have the title written (Algorithm 3, lines 1 and 2)."""
        state = self.state
        if not state.outline:
            change = state.start_outline()
            agreed = self._agreement_seq()
            refs = [] if agreed is None else [agreed]
            self.record.append(EntryKind.OUTLINE_CHANGE, Actor.CONTROLLER, change, refs=refs)
        if state.title is not None:
            return
        self._check_cancel()
        payload = {"soul_document": self._soul(), "promise": state.promise}
        try:
            title = self.writer.ask(
                "segment", TITLE_PROMPT, payload, TITLE_SCHEMA, self._read_title
            )
        except WriterRoleFault as fault:
            raise self._writer_failed(fault) from None
        self.record.append(EntryKind.SEGMENT, Actor.WRITER, title)

    def _consult(self) -> None:
        """One consultation: the Reader's first question, the ruling and its effects."""
        state = self.state
        agreement = state.agreement
        assert agreement is not None and state.promise is not None
        self._check_cancel()
        try:
            reply = self.reader.question(agreement.thesis, state.promise, render_article(state))
        except ReaderFault as fault:
            self.faults.append(fault)
            state.stop_consulting()
            return
        if reply.answer.is_none:
            effect = state.apply_ruling(Ruling.none())
            self.record.append(
                EntryKind.RULING, Actor.CONTROLLER, effect.ruling, refs=[reply.answer_seq]
            )
            return

        question = state.log_question(reply.answer)
        self._check_cancel()
        try:
            ruled: _Ruled = self.writer.ask(
                "ruling",
                RULING_PROMPT,
                self._ruling_payload(question),
                RULING_SCHEMA,
                lambda value: self._read_ruling(value, question),
            )
        except WriterRoleFault as fault:
            self.faults.append(fault)
            self.unruled = question.id
            state.stop_consulting()
            return

        ruling_seq = self.record.append(
            EntryKind.RULING, Actor.WRITER, ruled.ruling, refs=[reply.answer_seq]
        )
        effect = ruled.effect
        for change in (effect.outline_change, ruled.reorder):
            if change is not None:
                self.record.append(
                    EntryKind.OUTLINE_CHANGE, Actor.CONTROLLER, change, refs=[ruling_seq]
                )
        if effect.gap is not None:
            self.record.append(EntryKind.GAP, Actor.CONTROLLER, effect.gap, refs=[ruling_seq])
        if effect.rewrite:
            self._strengthen(question, ruled, ruling_seq)
        if effect.pause_due:
            self._check_cancel()
            if self._pause(ruling_seq) is PauseChoice.STOP:
                raise _Ended(LoopEnd.STOPPED)

    def _strengthen(self, question: Question, ruled: _Ruled, ruling_seq: int) -> None:
        """After a Strengthen ruling: have the earlier answer rewritten in its place (RU-3)."""
        candidates = ruled.effect.rewrite
        self._check_cancel()
        try:
            rewrite: Rewrite = self.writer.ask(
                "rewrite",
                STRENGTHEN_PROMPT,
                self._strengthen_payload(question, ruled.ruling, candidates),
                REWRITE_SCHEMA,
                lambda value: self._read_rewrite(value, candidates),
            )
        except WriterRoleFault as fault:
            raise self._writer_failed(fault) from None
        refs = [seq for seq in (self._latest_entry(rewrite.part),) if seq is not None]
        self.latest[rewrite.part] = self.record.append(
            EntryKind.REWRITE, Actor.WRITER, rewrite, refs=[*refs, ruling_seq]
        )

    def _pause(self, ruling_seq: int) -> PauseChoice:
        """The pause (WL-10): ask the person if there is one, and record what the run does."""
        x = self.state.accepted
        attended = self.ask_pause is not None
        choice = _pause_choice(self.ask_pause(x)) if self.ask_pause is not None else None
        pause = Pause(x, attended, choice)
        outcome = self.state.resolve_pause(pause)
        actor = Actor.CONTROLLER if choice is None else Actor.HUMAN
        self.record.append(EntryKind.PAUSE, actor, pause, refs=[ruling_seq])
        self.pauses.append(pause)
        return outcome

    def _write_next(self) -> None:
        """Have the first planned part written as one segment (WL-3)."""
        part = self.state.next_part
        assert part is not None
        self._check_cancel()
        try:
            segment: Segment = self.writer.ask(
                "segment",
                SEGMENT_PROMPT,
                self._segment_payload(part),
                SEGMENT_SCHEMA,
                lambda value: self._read_segment(value, part),
            )
        except WriterRoleFault as fault:
            raise self._writer_failed(fault) from None
        self.latest[part.id] = self.record.append(EntryKind.SEGMENT, Actor.WRITER, segment)

    # ------------------------------------------------------------------ reading the replies
    # Each turns a reply into its message and applies it to the state. BadReply, MessageError
    # (which WriterRole counts the same) and a refusal by the state all mean: ask again.

    def _read_title(self, value: Any) -> Segment:
        reply = _object(value)
        title = Segment(TITLE, _text(reply, "title"))
        self._apply(self.state.write_title, title)
        return title

    def _read_ruling(self, value: Any, question: Question) -> _Ruled:
        state = self.state
        reply = _object(value)
        name = _text(reply, "ruling")
        try:
            kind = RulingKind(name)
        except ValueError:
            allowed = ", ".join(k.value for k in RulingKind if k is not RulingKind.NONE)
            raise BadReply(f"ruling {name!r} is not one of: {allowed}") from None
        if kind is RulingKind.NONE:
            raise BadReply(
                "none is recorded when the Reader has no question; this question needs one of "
                "the other six rulings"
            )
        same_as = _text(reply, "same_as")
        if kind in _REPEATS:
            if not same_as:
                raise BadReply(
                    f"{kind.value} is for a question that is the same as an earlier one: name "
                    "that question in same_as, or give another ruling"
                )
            self._need_original(same_as)
        elif same_as:
            raise BadReply(
                f"same_as says the question repeats {same_as}, so the ruling is strengthen or "
                f"repeat (Table 7 is tested in order), not {kind.value}; if it is a new "
                "question, leave same_as empty"
            )
        else:
            fundamental = reply.get("fundamental")
            if not isinstance(fundamental, bool):
                raise BadReply("fundamental must be true or false")
            if not fundamental and kind is not RulingKind.REJECT:
                raise BadReply(
                    f"fundamental is false, so the ruling is reject (RU-4), not {kind.value}; "
                    "only a fundamental question is ruled planned, accept or gap"
                )
            if fundamental and kind is RulingKind.REJECT:
                raise BadReply(
                    "fundamental is true, so the ruling is planned, accept or gap; reject is "
                    "for a question that is not fundamental (RU-4)"
                )

        new_parts = reply.get("new_parts") or []
        if not isinstance(new_parts, list):
            raise BadReply("new_parts must be a list")
        ruling = Ruling(
            kind,
            _text(reply, "reason"),
            question.id,
            earlier=same_as or None,
            part=_text(reply, "part") or None,
            new_parts=tuple(self._new_part(new) for new in new_parts),
        )
        order, why = self._read_reorder(reply, kind)
        effect = self._apply(state.apply_ruling, ruling)
        reorder = state.reorder_planned(order, why) if order else None
        return _Ruled(ruling, effect, reorder)

    def _need_original(self, same_as: str) -> None:
        """A repeat names the first asking of its question, so that Strengthen is tested on the
        question that has the answer (RU-1, RU-2)."""
        earlier = self.state.question(same_as)
        if earlier is None:
            raise BadReply(f"same_as names {same_as}, which is not a question in the log")
        original = self._original(earlier)
        if original.id != earlier.id:
            raise BadReply(
                f"question {earlier.id} was itself ruled the same as {original.id}: name "
                f"{original.id}, the first asking, in same_as"
            )

    def _original(self, question: Question) -> Question:
        seen = {question.id}
        while question.earlier is not None:
            earlier = self.state.question(question.earlier)
            if earlier is None or earlier.id in seen:
                break
            seen.add(earlier.id)
            question = earlier
        return question

    @staticmethod
    def _new_part(value: Any) -> NewPart:
        new = _object(value, "each new part")
        return NewPart(tuple(_ids(new, "truths")), _text(new, "heading") or None)

    def _read_reorder(self, reply: Mapping[str, Any], kind: RulingKind) -> tuple[list[str], str]:
        """The new order of the planned parts an accept may ask for (WL-8), checked before the
        ruling is applied, or an empty list when the order stays as it is."""
        order = _ids(reply, "reorder")
        if not order:
            return [], ""
        if kind is not RulingKind.ACCEPT:
            raise BadReply(
                f"only an accept may reorder the planned parts (WL-8), and the ruling is "
                f"{kind.value}; give an empty reorder"
            )
        planned = [part.id for part in self.state.planned]
        if len(set(order)) != len(order) or set(order) != set(planned):
            raise BadReply(
                f"reorder ({', '.join(order)}) must name every planned part exactly once "
                f"({', '.join(planned) or 'there is none'}) and no other part"
            )
        if order == planned:
            return [], ""  # the order the outline already has: nothing to record
        why = _text(reply, "reorder_reason")
        if not why:
            raise BadReply(
                "reorder changes the order of the planned parts: say why in reorder_reason"
            )
        return order, why

    def _read_segment(self, value: Any, part: Part) -> Segment:
        reply = _object(value)
        segment = Segment(
            part.id,
            _text(reply, "text"),
            tuple(_ids(reply, "truths")),
            _text(reply, "heading") or part.heading,
        )
        shown = (*part.truths, *self.state.used_truths)
        outside = [truth for truth in segment.truths if truth not in shown]
        if outside:
            raise BadReply(
                f"the paragraph names {', '.join(outside)}, which {_was(outside)} not shown for "
                f"this part; it may rest only on the part's truths ({', '.join(part.truths)}) "
                "and on truths the article already rests on"
            )
        if not set(segment.truths) & set(part.truths):
            raise BadReply(
                f"the paragraph is written from part {part.id}, so it must rest on at least one "
                f"of the part's truths ({', '.join(part.truths)})"
            )
        self._apply(self.state.write_segment, segment)
        return segment

    def _read_rewrite(self, value: Any, candidates: tuple[str, ...]) -> Rewrite:
        reply = _object(value)
        part = _text(reply, "part") or (candidates[0] if len(candidates) == 1 else "")
        if part not in candidates:
            raise BadReply(
                f"part {part!r} is not the paragraph to rewrite; name one of: "
                f"{', '.join(candidates)}"
            )
        current = self.state.segment(part)
        assert current is not None
        rewrite = Rewrite(
            part,
            _text(reply, "text"),
            tuple(_ids(reply, "truths")),
            RewriteCause.STRENGTHEN,
            _text(reply, "heading") or current.heading,
        )
        self._apply(self.state.strengthen_segment, rewrite)
        return rewrite

    @staticmethod
    def _apply(operation: Callable[[Any], Any], message: Any) -> Any:
        """Apply a message to the state. A refusal is a failed request (PI-1)."""
        try:
            return operation(message)
        except StateError as error:
            raise BadReply(str(error)) from None

    # ------------------------------------------------------------------ what the Writer is shown

    def _soul(self) -> str:
        selection = self.state.selection
        assert selection is not None
        persona = self.state.project.persona(selection.persona)
        return self.reader.soul_document if persona is None else persona.soul_document

    def _frame(self) -> dict[str, Any]:
        """The soul document, the promise and the thesis, which every request after the title
        carries."""
        agreement = self.state.agreement
        assert agreement is not None
        return {
            "soul_document": self._soul(),
            "promise": self.state.promise,
            "thesis": agreement.thesis,
        }

    def _truth(self, identifier: str) -> dict[str, Any]:
        truth = self.state.project.truth(identifier)
        assert truth is not None
        shown = {"id": truth.id, "statement": truth.statement}
        if truth.source is not None:
            shown["source"] = truth.source
        return shown

    def _all_truths(self) -> list[dict[str, Any]]:
        """Every truth of the project, each marked with whether the article rests on it."""
        state = self.state
        written = set(state.used_truths)
        planned = {truth for part in state.planned for truth in part.truths}
        shown = []
        for truth in state.project.truths:
            used = "written" if truth.id in written else "planned" if truth.id in planned else "no"
            shown.append({**self._truth(truth.id), "used": used})
        return shown

    def _answered(self, part: str) -> list[Question]:
        """The questions a part was added or moved up to answer."""
        state = self.state
        return [q for q in state.questions if part in state.answer_parts(q.id)]

    def _outline(self) -> dict[str, Any]:
        state = self.state
        written = []
        for part in state.written:
            segment = state.segment(part.id)
            assert segment is not None
            written.append(
                {
                    "part": part.id,
                    "kind": _KIND_OF_PART[part.origin],
                    "rests_on": list(segment.truths),
                    "answers": list(segment.answers),
                    "heading": segment.heading or "",
                }
            )
        planned = [
            {
                "part": part.id,
                "kind": _KIND_OF_PART[part.origin],
                "truths": [self._truth(truth) for truth in part.truths],
                "answers": [q.id for q in self._answered(part.id)],
                "heading": part.heading or "",
            }
            for part in state.planned
        ]
        return {"written": written, "planned": planned}

    def _question_log(self, current: Question) -> list[dict[str, Any]]:
        """Every earlier question with its ruling, and what a repeat of it would be ruled."""
        state = self.state
        planned = {part.id for part in state.planned}
        log = []
        for asked in state.questions:
            if asked.id == current.id:
                continue
            after = TITLE if asked.asked_after == 0 else state.body[asked.asked_after - 1].part
            entry: dict[str, Any] = {
                "id": asked.id,
                "question": asked.text,
                "asked_after": after,
                "ruling": "unruled" if asked.kind is None else asked.kind.value,
                "reason": asked.reason or "",
            }
            if asked.earlier is not None:
                entry["same_as"] = self._original(asked).id
            else:
                parts = state.answer_parts(asked.id)
                answered = asked.kind in (RulingKind.ACCEPT, RulingKind.PLANNED) and bool(parts)
                is_written = answered and not planned.intersection(parts)
                if answered:
                    entry["answered_by"] = list(parts)
                    entry["answer_written"] = is_written
                    entry["strengthened"] = asked.strengthened
                again = is_written and not asked.strengthened
                entry["if_asked_again"] = "strengthen" if again else "repeat"
            log.append(entry)
        return log

    def _ruling_payload(self, question: Question) -> dict[str, Any]:
        state = self.state
        return {
            **self._frame(),
            "truths": self._all_truths(),
            "outline": self._outline(),
            "question_log": self._question_log(question),
            "article_so_far": render_article(state),
            "limits": {"new_parts_at_most": state.parameters.answers_per_question},
            "question": {"id": question.id, "question": question.text},
        }

    def _segment_payload(self, part: Part) -> dict[str, Any]:
        state = self.state
        return {
            **self._frame(),
            "article_so_far": render_article(state),
            "part": {
                "id": part.id,
                "purpose": _KIND_OF_PART[part.origin],
                "answers": [q.text for q in self._answered(part.id)],
                "heading": part.heading or "",
            },
            "truths": [self._truth(truth) for truth in part.truths],
            "earlier_truths": [
                self._truth(truth) for truth in state.used_truths if truth not in part.truths
            ],
        }

    def _strengthen_payload(
        self, question: Question, ruling: Ruling, candidates: tuple[str, ...]
    ) -> dict[str, Any]:
        state = self.state
        earlier = state.question(ruling.earlier or "")
        assert earlier is not None
        answer = []
        for part in candidates:
            segment = state.segment(part)
            assert segment is not None
            answer.append(
                {
                    "part": part,
                    "heading": segment.heading or "",
                    "text": segment.text,
                    "truths": list(segment.truths),
                }
            )
        return {
            **self._frame(),
            "truths": self._all_truths(),
            "article_so_far": render_article(state),
            "earlier_question": {"id": earlier.id, "question": earlier.text},
            "question": {"id": question.id, "question": question.text},
            "reason": ruling.reason,
            "answer": answer,
        }

    # ------------------------------------------------------------------ the record's refs

    def _agreement_seq(self) -> int | None:
        """The record's ``agreement`` entry, which the starting outline's entry refers to."""
        if self.agreement_seq is not None:
            return self.agreement_seq
        found = self._entries(EntryKind.AGREEMENT)
        return found[-1][0] if found else None

    def _latest_entry(self, part: str) -> int | None:
        """The entry that holds the latest text of ``part``'s segment, which a rewrite names."""
        if part in self.latest:
            return self.latest[part]
        found = [
            seq
            for seq, data in self._entries(EntryKind.SEGMENT, EntryKind.REWRITE)
            if data.get("part") == part
        ]
        return found[-1] if found else None

    def _entries(self, *kinds: EntryKind) -> list[tuple[int, Mapping[str, Any]]]:
        entries = read_record(self.record.path).of_kind(*kinds)
        return [(entry.seq, entry.data) for entry in entries]


# ---------------------------------------------------------------------------------------------
# Reading helpers


def _object(value: Any, what: str = "the reply") -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise BadReply(f"{what} must be a JSON object")
    return value


def _text(reply: Mapping[str, Any], key: str) -> str:
    """The text under ``key``, stripped; empty when it is missing or null."""
    value = reply.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise BadReply(f"{key} must be text")
    return value.strip()


def _ids(reply: Mapping[str, Any], key: str) -> list[str]:
    """The list of identifiers under ``key``; empty when it is missing or null."""
    value = reply.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise BadReply(f"{key} must be a list of identifiers")
    return [item.strip() for item in value]


def _was(items: list[str]) -> str:
    return "was" if len(items) == 1 else "were"


def _pause_choice(answer: PauseChoice | str | None) -> PauseChoice | None:
    """What ``ask_pause`` returned, as a choice; ``None`` when the person gave no answer."""
    if answer is None or isinstance(answer, PauseChoice):
        return answer
    if isinstance(answer, str):
        name = "_".join(answer.strip().lower().replace("-", " ").split())
        try:
            return PauseChoice(name)
        except ValueError:
            pass
    raise ValueError(
        f"the pause is answered with continue, wrap up or stop (a PauseChoice), or None for no "
        f"answer, not {answer!r}"
    )
