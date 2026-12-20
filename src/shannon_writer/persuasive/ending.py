"""The ending of a persuasive run: the conclusion, the Reader's verdict on the draft, the revision
passes after a *no*, and the verdict on the final text (specification, Section 5.6, Algorithm 4,
requirements EN-1 to EN-7 and HO-6, Table 11).

``run_ending(state, reader, writer, record)`` starts from a state whose writing loop is over, with
every planned part written or the loop wrapped up, and does this:

1. ``introduction(state)``: the named step that produces nothing in this version (EN-1).
2. The Writer writes the conclusion, which summarizes the truths the body used and urges the
   reader to act (EN-2). It may rest only on truths a body segment rests on (EN-3).
3. The Reader is shown the whole draft and asked: are you convinced, and would you act? (EN-4)
4. After a *no*, while fewer than ``max_revisions`` passes were made, the Writer names the
   segments the reasons point at and rewrites each in place (EN-5), and the verdict is asked
   again. A reason the Writer judges no truth can address is recorded as a gap (EN-7).
5. After ``max_revisions`` passes the run goes on whatever the verdict was (EN-6). A last *no* is
   never reported as convincing, and the Writer is asked once which of its reasons no truth can
   address, so that they are recorded as gaps.

It stops where ``state.hand_over()`` is possible. It does not call ``hand_over``, run the edit
loop, open the record, load the project, build a model or print: the run does, and calls
``final_verdict`` after the edit loop.

``final_verdict(state, reader, text)`` asks the question of EN-4 once more, on the final text, and
records the request and the answer (HO-6). Nothing follows from it, and the state does not
change. It is recorded as the ``reader_request`` and ``reader_answer`` entries of a verdict
request written after the ``handover`` entry, which ``replay`` reads as the final verdict and
applies as nothing (``docs/run-record.md``). So it must be called after ``state.hand_over()``
and it refuses to run before.

**Faults** (Table 11). A Writer that fails to write the conclusion, to rewrite a segment or to
name the reasons it cannot address leaves the draft as it stands, ``end`` is ``CUT_SHORT`` and the
run is Partial. (After a failed conclusion the state also stops consulting, because ``replay``
reads a ``fault`` before the conclusion as a fault of the writing loop and does so.) A Reader
that fails at a verdict is recorded as missing: the Reader's own ``fault`` entry is the record,
``verdict_missing`` is true and the run goes on to the hand-over. Neither writes a second
``fault`` entry. A *state* refusal of something the Writer wrote (a
conclusion on a truth the body does not use, a rewrite of the title or of a segment that does
not exist, a paragraph with a blank line) is an unusable reply: the Writer is asked again with
the reason (PI-1, PI-2).

**The record.** The Reader writes its own request and answer entries. This module writes, for
the Writer's results: the conclusion as a ``segment`` entry (part ``conclusion``), each rewrite
as a ``rewrite`` entry of cause ``revision`` whose ``refs`` name the ``segment`` or ``rewrite``
entry it replaces, and each gap as a ``gap`` entry of source ``verdict`` whose ``refs`` name the
Reader's ``reader_answer``. A pass has no entry of its own. A pass is begun on the state only
once the Writer's reply is usable and names a rewrite, so a pass the Writer failed at leaves no
trace in the state that ``replay`` cannot reproduce.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from shannon_writer.modes._prompting import BadReply, json_object
from shannon_writer.persuasive.messages import (
    CONCLUSION,
    ReaderVerdict,
    Rewrite,
    RewriteCause,
    Segment,
)
from shannon_writer.persuasive.reader import Reader, ReaderFault
from shannon_writer.persuasive.record import Actor, EntryKind, RecordWriter, read_record
from shannon_writer.persuasive.state import (
    Gap,
    GapSource,
    Phase,
    RunState,
    StateError,
    WrittenSegment,
    render_article,
)
from shannon_writer.persuasive.writer_role import WriterRole, WriterRoleFault

__all__ = [
    "CONCLUSION_PROMPT",
    "GAPS_PROMPT",
    "REVISION_PROMPT",
    "EndingEnd",
    "EndingResult",
    "FinalVerdict",
    "final_verdict",
    "introduction",
    "run_ending",
]

CONCLUSION_PROMPT = "ending-conclusion.md"
"""The prompt file of the request for the conclusion (EN-2, EN-3)."""
REVISION_PROMPT = "ending-revision.md"
"""The prompt file of the request for a revision pass (EN-5, EN-7)."""
GAPS_PROMPT = "ending-gaps.md"
"""The prompt file of the request that names the reasons of a last *no* no truth can address."""

_CONCLUSION_SCHEMA = json_object(
    {"text": {"type": "string"}, "truths": {"type": "array", "items": {"type": "string"}}}
)
_REVISION_SCHEMA = json_object(
    {
        "rewrites": {
            "type": "array",
            "items": json_object(
                {
                    "part": {"type": "string"},
                    "text": {"type": "string"},
                    "truths": {"type": "array", "items": {"type": "string"}},
                }
            ),
        },
        "unanswerable": {"type": "array", "items": {"type": "string"}},
    }
)
_GAPS_SCHEMA = json_object({"unanswerable": {"type": "array", "items": {"type": "string"}}})


class EndingEnd(StrEnum):
    """How the ending ended. Each value but ``CANCELLED`` leaves the state ready for the
    hand-over."""

    CONVINCING = "convincing"
    """The last draft verdict is *yes*."""
    NOT_CONVINCING = "not_convincing"
    """The last draft verdict is *no*: the passes were used up (EN-6), or the Writer found nothing
    to rewrite. The draft is handed on and is never reported as convincing."""
    VERDICT_MISSING = "verdict_missing"
    """The Reader failed at a verdict (Table 11). The verdict is recorded as missing."""
    CUT_SHORT = "cut_short"
    """The Writer failed at the conclusion, a rewrite or the gaps (Table 11): the draft is
    handed over as it stands, and the run is Partial."""
    CANCELLED = "cancelled"
    """``should_cancel`` returned true between two requests. The state is as the last step left
    it; the caller decides whether to hand it over."""


@dataclass(frozen=True)
class EndingResult:
    """How the ending went. See the module docstring.

    ``verdict`` is the last draft verdict the Reader gave, or ``None`` if it gave none. When
    ``verdict_missing`` is true the last *request* failed, so ``verdict`` is an earlier one (a
    *no*, since a *yes* ends the loop) or ``None``. ``verdict_requests`` counts the draft verdict
    requests made, answered or not: never more than ``max_revisions + 1``. ``revisions`` is the
    passes made. ``gaps`` are the gaps from verdicts, all of them. ``conclusion`` is the
    conclusion as it now reads, ``None`` if it was not written. ``fault`` is the fault that made
    the end ``VERDICT_MISSING`` or ``CUT_SHORT``; its entry is already in the record.
    """

    end: EndingEnd
    verdict: ReaderVerdict | None
    verdict_requests: int
    revisions: int
    gaps: tuple[Gap, ...]
    conclusion: WrittenSegment | None
    fault: ReaderFault | WriterRoleFault | None = None

    @property
    def verdict_missing(self) -> bool:
        return self.end is EndingEnd.VERDICT_MISSING

    @property
    def cut_short(self) -> bool:
        return self.end is EndingEnd.CUT_SHORT

    @property
    def cancelled(self) -> bool:
        return self.end is EndingEnd.CANCELLED

    @property
    def convincing(self) -> bool:
        """True only when the last draft verdict is a *yes* (EN-6): never after a *no*, a missing
        verdict or a cut."""
        return self.end is EndingEnd.CONVINCING

    @property
    def partial(self) -> bool:
        """True when a fault cut the drafting flow short (Table 11): the run is Partial."""
        return self.end is EndingEnd.CUT_SHORT


@dataclass(frozen=True)
class FinalVerdict:
    """The Reader's verdict on the final text (HO-6), recorded and changing nothing.

    ``verdict`` is ``None`` and ``missing`` true if the Reader failed (Table 11); ``fault`` is
    then the error, whose entry is already in the record. ``request_seq`` and ``answer_seq`` are
    the record entries.
    """

    verdict: ReaderVerdict | None
    request_seq: int | None
    answer_seq: int | None
    fault: ReaderFault | None = None

    @property
    def missing(self) -> bool:
        return self.verdict is None

    @property
    def convincing(self) -> bool:
        return self.verdict is not None and self.verdict.is_yes


def _never() -> bool:
    return False


# ====================================================================== the steps


def introduction(state: RunState) -> None:
    """The introduction step (EN-1). In this version it produces nothing and returns nothing.

    It is a named step of the flow so that an introduction writer can be attached here later
    (Section 6.1): it would take the thesis, the promise, the persona and the article, and add
    its candidate text. Nothing is written to the state or the record, and no model is asked.
    """
    return None


def run_ending(
    state: RunState,
    reader: Reader,
    writer: WriterRole,
    record: RecordWriter,
    *,
    should_cancel: Callable[[], bool] = _never,
) -> EndingResult:
    """Write the conclusion, ask the Reader's verdict on the draft, and revise after a *no*
    (Algorithm 4, lines 1 to 7). See the module docstring.

    ``state`` is a state whose writing loop is over. ``reader`` and ``writer`` are the two
    roles, ``record`` the run's record they write to. ``should_cancel`` is checked before each
    request. Raises ``StateError`` if the state is not ready for the ending (a part still
    planned, a consultation still owed, a pause or a rewrite still owed, the conclusion already
    written): that is a mistake of the caller, not of a model.
    """
    _check_ready(state)
    introduction(state)
    if should_cancel():
        return _result(state, EndingEnd.CANCELLED, 0)
    try:
        _write_conclusion(state, writer, record)
    except WriterRoleFault as fault:
        # The Writer's fault entry comes before any conclusion, so replay reads it as a fault of
        # the writing loop and stops consulting. The state does the same, to be the state replay
        # rebuilds (docs/run-record.md, "fault").
        if state.consulting:
            state.stop_consulting()
        return _result(state, EndingEnd.CUT_SHORT, 0, fault=fault)

    asked = 0
    thesis, promise = _thesis(state), _promise(state)
    while True:
        if should_cancel():
            return _result(state, EndingEnd.CANCELLED, asked)
        asked += 1
        try:
            reply = reader.verdict(thesis, promise, render_article(state))
        except ReaderFault as fault:
            return _result(state, EndingEnd.VERDICT_MISSING, asked, fault=fault)
        state.draft_verdict(reply.answer)
        if reply.answer.is_yes:
            return _result(state, EndingEnd.CONVINCING, asked)
        if should_cancel():
            return _result(state, EndingEnd.CANCELLED, asked)
        try:
            if state.revisions >= state.parameters.max_revisions:
                _record_gaps(state, writer, record, reply.answer, reply.answer_seq)
                return _result(state, EndingEnd.NOT_CONVINCING, asked)
            if not _revise(state, writer, record, reply.answer, reply.answer_seq):
                return _result(state, EndingEnd.NOT_CONVINCING, asked)
        except WriterRoleFault as fault:
            return _result(state, EndingEnd.CUT_SHORT, asked, fault=fault)


def final_verdict(state: RunState, reader: Reader, text: str) -> FinalVerdict:
    """Ask the Reader the question of EN-4 on the final text and record the answer (HO-6).

    Nothing follows from the answer and the state is not changed. Call it after the edit loop,
    which is after ``state.hand_over()``: the request and answer are the ``reader_request`` and
    ``reader_answer`` entries the Reader writes, after the ``handover`` entry, and ``replay``
    reads a verdict there as the final verdict and applies it as nothing. Before the hand-over
    the same entries would be read as a draft verdict, so this raises ``ValueError`` then.

    A Reader that fails (Table 11) is recorded by the Reader's ``fault`` entry; the result says
    the verdict is missing and the run goes on.
    """
    if state.phase is not Phase.HANDED_OVER:
        raise ValueError(
            "the final verdict is asked after the hand-over: replay would read this request "
            f"as a draft verdict while the run is {state.phase.value}"
        )
    if not isinstance(text, str) or not text.strip():
        raise ValueError("the final verdict needs the final text")
    try:
        reply = reader.verdict(_thesis(state), _promise(state), text)
    except ReaderFault as fault:
        return FinalVerdict(None, fault.request_seq, None, fault)
    return FinalVerdict(reply.answer, reply.request_seq, reply.answer_seq)


# ====================================================================== the conclusion


def _check_ready(state: RunState) -> None:
    """Refuse, with the state's own error, a state the ending cannot start from. Everything the
    state refuses about the *state* (not about what the Writer writes) shows up when a harmless
    conclusion is tried on a copy."""
    if state.conclusion is not None:
        raise StateError("EN-5", "the conclusion is already written; the ending ran already")
    used = state.used_truths
    if not used:
        raise StateError("HO-1", "there is no draft to end: no body segment has been written")
    _trial(state).add_conclusion(Segment(CONCLUSION, "Probe.", (used[0],)))


def _write_conclusion(state: RunState, writer: WriterRole, record: RecordWriter) -> None:
    project = state.project
    used = state.used_truths
    payload = {
        "thesis": _thesis(state),
        "promise": _promise(state),
        "soul_document": _soul_document(state),
        "article": render_article(state),
        "truths_used": [_truth(project.truth(t)) for t in used],
    }

    def read(value: Any) -> Segment:
        if not isinstance(value, dict):
            raise BadReply("the reply must be a JSON object with text and truths")
        segment = Segment(CONCLUSION, _text(value.get("text")), _ids(value.get("truths"), "truths"))
        try:
            _trial(state).add_conclusion(segment)
        except StateError as error:
            raise BadReply(str(error)) from None
        return segment

    segment = writer.ask("segment", CONCLUSION_PROMPT, payload, _CONCLUSION_SCHEMA, read)
    state.add_conclusion(segment)
    record.append(EntryKind.SEGMENT, Actor.WRITER, segment)


# ====================================================================== a revision pass


@dataclass(frozen=True)
class _Plan:
    rewrites: tuple[Rewrite, ...]
    unanswerable: tuple[str, ...]


def _revise(
    state: RunState,
    writer: WriterRole,
    record: RecordWriter,
    verdict: ReaderVerdict,
    answer_seq: int,
) -> bool:
    """One revision pass (Algorithm 4, line 7). Returns whether a pass was made: False when the
    Writer rewrote nothing, so that the draft is as the Reader judged it and is not shown again."""
    payload = {
        "thesis": _thesis(state),
        "promise": _promise(state),
        "soul_document": _soul_document(state),
        "article": render_article(state),
        "segments": [_segment(s) for s in (*state.body, state.conclusion) if s is not None],
        "reasons": list(verdict.reasons),
        "truths": [_truth(t) for t in state.project.truths],
        "used_truths": list(state.used_truths),
    }

    def read(value: Any) -> _Plan:
        return _read_plan(state, verdict, value)

    plan = writer.ask("rewrite", REVISION_PROMPT, payload, _REVISION_SCHEMA, read)
    if plan.rewrites:
        latest = _latest_entries(record)
        state.begin_revision()
        for rewrite in plan.rewrites:
            state.revise_segment(rewrite)
            replaced = latest.get(rewrite.part)
            latest[rewrite.part] = record.append(
                EntryKind.REWRITE,
                Actor.WRITER,
                rewrite,
                refs=() if replaced is None else (replaced,),
            )
    _add_gaps(state, record, plan.unanswerable, answer_seq)
    return bool(plan.rewrites)


def _read_plan(state: RunState, verdict: ReaderVerdict, value: Any) -> _Plan:
    """The Writer's reply to a revision request as a plan, or ``BadReply`` saying why not. The
    rewrites are tried on a copy of the state, in order, so that what the state refuses (the
    title, a segment that does not exist, a conclusion left on a truth the body drops) is an
    unusable reply and nothing is applied twice on a retry."""
    if not isinstance(value, dict):
        raise BadReply("the reply must be a JSON object with rewrites and unanswerable")
    items = value.get("rewrites")
    if not isinstance(items, list):
        raise BadReply("rewrites must be a list")
    rewrites: list[Rewrite] = []
    for item in items:
        if not isinstance(item, dict):
            raise BadReply("each rewrite must be an object with part, text and truths")
        part = item.get("part")
        if not isinstance(part, str) or not part.strip():
            raise BadReply("each rewrite must name the part it rewrites")
        current = state.segment(part)
        if current is None:
            raise BadReply(
                f"rewrite of {part}: there is no such paragraph; a revision pass adds, removes "
                "and reorders nothing and never rewrites the title"
            )
        if any(r.part == part for r in rewrites):
            raise BadReply(f"rewrite of {part}: a paragraph is rewritten once in a pass")
        rewrites.append(
            Rewrite(
                part,
                _text(item.get("text")),
                _ids(item.get("truths"), f"truths of the rewrite of {part}"),
                RewriteCause.REVISION,
                heading=current.heading,
            )
        )
    unanswerable = _matched_reasons(verdict, value.get("unanswerable"))
    if not rewrites and not unanswerable:
        raise BadReply(
            "name the paragraphs to rewrite, or copy the reasons no truth can address into "
            "unanswerable; the reply has neither"
        )
    if rewrites:
        trial = _trial(state)
        trial.begin_revision()
        for rewrite in rewrites:
            try:
                trial.revise_segment(rewrite)
            except StateError as error:
                raise BadReply(f"rewrite of {rewrite.part}: {error}") from None
    return _Plan(tuple(rewrites), unanswerable)


# ====================================================================== gaps (EN-7)


def _record_gaps(
    state: RunState,
    writer: WriterRole,
    record: RecordWriter,
    verdict: ReaderVerdict,
    answer_seq: int,
) -> None:
    """After a last *no*, ask the Writer which of the reasons no truth can address and record
    them as gaps."""
    payload = {
        "thesis": _thesis(state),
        "promise": _promise(state),
        "soul_document": _soul_document(state),
        "article": render_article(state),
        "reasons": list(verdict.reasons),
        "truths": [_truth(t) for t in state.project.truths],
    }

    def read(value: Any) -> tuple[str, ...]:
        if not isinstance(value, dict):
            raise BadReply("the reply must be a JSON object with unanswerable")
        return _matched_reasons(verdict, value.get("unanswerable"))

    reasons = writer.ask("gap", GAPS_PROMPT, payload, _GAPS_SCHEMA, read)
    _add_gaps(state, record, reasons, answer_seq)


def _add_gaps(
    state: RunState, record: RecordWriter, reasons: tuple[str, ...], answer_seq: int
) -> None:
    for reason in reasons:
        if any(g.source is GapSource.VERDICT and g.text == reason for g in state.gaps):
            continue  # the same reason came again in a later verdict: one gap, not two
        gap = state.add_verdict_gap(reason)
        record.append(EntryKind.GAP, Actor.WRITER, gap, refs=(answer_seq,))


def _matched_reasons(verdict: ReaderVerdict, value: Any) -> tuple[str, ...]:
    """The reasons of ``verdict`` that ``value`` names, as the Reader worded them. A reason the
    Writer names must be one the Reader gave, up to spacing and case."""
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise BadReply("unanswerable must be a list of reasons, copied word for word")
    by_key = {_key(reason): reason for reason in verdict.reasons}
    found: dict[str, None] = {}
    for item in value:
        reason = by_key.get(_key(item))
        if reason is None:
            raise BadReply(
                f"unanswerable names {item!r}, which is not one of the reader's reasons; copy a "
                "reason word for word"
            )
        found[reason] = None
    return tuple(found)


def _key(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().casefold()


# ====================================================================== small helpers


def _result(
    state: RunState,
    end: EndingEnd,
    asked: int,
    *,
    fault: ReaderFault | WriterRoleFault | None = None,
) -> EndingResult:
    return EndingResult(
        end=end,
        verdict=state.verdicts[-1] if state.verdicts else None,
        verdict_requests=asked,
        revisions=state.revisions,
        gaps=tuple(g for g in state.gaps if g.source is GapSource.VERDICT),
        conclusion=state.conclusion,
        fault=fault,
    )


def _trial(state: RunState) -> RunState:
    """A copy of ``state`` to try an operation on, so that what the state refuses is found out
    before anything is applied. The project and the parameters, the messages and the segments
    are immutable and shared; the lists and dictionaries the state changes are copied."""
    clone = copy.copy(state)
    for name, value in vars(state).items():
        if isinstance(value, (list, dict, set)):
            setattr(clone, name, copy.copy(value))
    return clone


def _thesis(state: RunState) -> str:
    if state.agreement is None:
        raise StateError("NG-8", "the ending needs the agreed thesis")
    return state.agreement.thesis


def _promise(state: RunState) -> str:
    if state.promise is None:
        raise StateError("NG-8", "the ending needs the promise")
    return state.promise


def _soul_document(state: RunState) -> str:
    selection = state.selection
    persona = None if selection is None else state.project.persona(selection.persona)
    if persona is None:
        raise StateError("PI-1", "the ending needs the selected persona")
    return persona.soul_document


def _truth(truth: Any) -> dict[str, Any]:
    return {"id": truth.id, "statement": truth.statement, "source": truth.source}


def _segment(segment: WrittenSegment) -> dict[str, Any]:
    return {
        "part": segment.part,
        "heading": segment.heading,
        "text": segment.text,
        "truths": list(segment.truths),
    }


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise BadReply("text must be a paragraph that is not empty")
    return value.strip()


def _ids(value: Any, what: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise BadReply(f"{what} must be a list of truth identifiers")
    return tuple(value)


def _latest_entries(record: RecordWriter) -> dict[str, int]:
    """The ``seq`` of the entry that holds each part's latest text: the last ``segment`` or
    ``rewrite`` entry of the part. A rewrite's ``refs`` name it (docs/run-record.md)."""
    latest: dict[str, int] = {}
    for entry in read_record(record.path).entries:
        if entry.kind in (EntryKind.SEGMENT, EntryKind.REWRITE):
            part = entry.data.get("part")
            if isinstance(part, str):
                latest[part] = entry.seq
    return latest
