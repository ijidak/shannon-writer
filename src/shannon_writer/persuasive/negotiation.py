"""Setup and negotiation: the first two phases of a persuasive run (specification, Sections 5.2
and 5.3, Algorithm 2, IN-4, NG-1 to NG-8, Proposition 1, Table 11).

**Setup** fixes who the article is for and what it promises. The benefit and the persona are
taken from what was fixed for the run, where anything was; the Writer chooses whichever is open,
seeing every benefit, every soul document and the truths, and gives its reason (IN-4). The Writer
then words the benefit for the chosen persona: the promise, which does not change for the rest of
the run. One request to the Writer, recorded as a ``selection`` entry.

**Negotiation** has the Writer and the simulated Reader agree on a thesis and on the truths that
prove it, before a word of the article is written (NG-8). It is Algorithm 2:

- Each *start* begins from one starting truth: the one fixed for the run on the first start, and
  otherwise one drawn uniformly at random, from the random source passed in, among the truths not
  yet tried (NG-1). Every start writes a ``draw`` entry.
- The Writer selects the truths that best support it and writes a thesis (NG-2), asked for a
  first selection of ``PersuasiveParameters.starting_outline_size(m)`` truths: a ``proposal``.
- **Thesis negotiation.** The Reader is asked the thesis question (NG-3). After a *no* the Writer
  decides case (a), (b) or (c) of NG-4: a ``decision``. Cases (a) and (b) revise the truths or
  the thesis and the thesis is asked again, a new round; case (c) abandons the start.
- **Truth negotiation.** After a *yes* the Writer orders the truths as the steps of a proof: an
  ``ordering``. The Reader is asked whether they prove the thesis in that order (NG-5). After a
  *no* the Writer adds, replaces or reorders truths, another ``ordering``, and is asked again.
  The thesis does not change.
- Each negotiation of a start has at most ``max_rounds`` rounds, and a start that ends without a
  *yes* is abandoned (NG-6). At most ``max_starts`` starts are made (NG-7).

On agreement an ``agreement`` entry is written and the result carries the thesis and the truths
in the agreed order. The state is then ready for ``RunState.start_outline()``, which the writing
loop calls; nothing is written before that point (NG-8). A run that reaches no agreement, or runs
out of untried truths, ends Rejected with the reason ``no agreement``; a Reader or Writer request
that fails after its retries ends it Rejected with the reason ``fault`` (Table 11). Neither is
raised: both are returned, and the whole exchange stays in the record. The Reader therefore
receives at most ``2 * max_starts * max_rounds`` requests, not counting retries (Proposition 1).

Every reply of the Writer is checked against the state before it is used, by applying it to the
state inside the reply's ``read`` function: the selection names a benefit and a persona of the
project, a proposal and a revision contain the starting truth, a first ordering is a
rearrangement of the selection, and every truth named exists. A refused reply is an unusable
reply (PI-1), which ``WriterRole`` asks for again with the reason.

This module calls no model of its own, opens no file and prints nothing: the run command builds
the roles and the record and calls ``setup_and_negotiate``, or ``setup_selection`` then
``negotiate``.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any

from shannon_writer.core.errors import Fault
from shannon_writer.modes._prompting import BadReply, json_object
from shannon_writer.persuasive.messages import (
    MessageError,
    NegotiationCase,
    NegotiationDecision,
    Ordering,
    Proposal,
    ReaderVerdict,
    Selection,
    TruthText,
)
from shannon_writer.persuasive.reader import Reader, ReaderFault
from shannon_writer.persuasive.record import Actor, EntryKind, RecordWriter
from shannon_writer.persuasive.state import Agreement, RunState, StateError
from shannon_writer.persuasive.writer_role import WriterRole, WriterRoleFault
from shannon_writer.projects.model import Defaults, ProjectContent

__all__ = [
    "DECIDE_PROMPT",
    "FAULT",
    "NEGOTIATION_PROMPT_FILES",
    "NO_AGREEMENT",
    "ORDER_PROMPT",
    "PROPOSE_PROMPT",
    "REORDER_PROMPT",
    "SELECT_PROMPT",
    "STOPPED",
    "NegotiationOutcome",
    "NegotiationResult",
    "fixed_choices",
    "negotiate",
    "setup_and_negotiate",
    "setup_selection",
]

SELECT_PROMPT = "negotiation-select.md"
"""The Writer's setup request: choose what is open, give reasons, word the promise."""
PROPOSE_PROMPT = "negotiation-propose.md"
"""The Writer's proposal at the beginning of a start (NG-2)."""
DECIDE_PROMPT = "negotiation-decide.md"
"""The Writer's decision after a *no* to the thesis (NG-4)."""
ORDER_PROMPT = "negotiation-order.md"
"""The Writer's first ordering, after a *yes* to the thesis (NG-5)."""
REORDER_PROMPT = "negotiation-reorder.md"
"""The Writer's new ordering after a *no* to the truths (NG-5)."""
NEGOTIATION_PROMPT_FILES = (
    SELECT_PROMPT,
    PROPOSE_PROMPT,
    DECIDE_PROMPT,
    ORDER_PROMPT,
    REORDER_PROMPT,
)

NO_AGREEMENT = "no agreement"
"""The reason of a Rejected run whose starts all ended without agreement (NG-7)."""
FAULT = "fault"
"""The reason of a Rejected run whose Reader or Writer failed after its retries (Table 11)."""
STOPPED = "stopped"
"""The reason given when ``should_cancel`` stopped the negotiation."""

_TRUTHS_SCHEMA = {"type": "array", "items": {"type": "string"}}

SELECT_SCHEMA: dict[str, Any] = json_object(
    {
        "benefit": {"type": "string"},
        "benefit_reason": {"type": "string"},
        "persona": {"type": "string"},
        "persona_reason": {"type": "string"},
        "promise": {"type": "string"},
    }
)
PROPOSE_SCHEMA: dict[str, Any] = json_object(
    {"truths": _TRUTHS_SCHEMA, "thesis": {"type": "string"}}
)
DECIDE_SCHEMA: dict[str, Any] = json_object(
    {
        "case": {"type": "string", "enum": [case.value for case in NegotiationCase]},
        "reason": {"type": "string"},
        "truths": _TRUTHS_SCHEMA,
        "thesis": {"type": "string"},
    }
)
ORDER_SCHEMA: dict[str, Any] = json_object({"truths": _TRUTHS_SCHEMA})


def _never() -> bool:
    return False


# ====================================================================== the result


class NegotiationOutcome(StrEnum):
    """How setup and negotiation ended."""

    AGREED = "agreed"
    """Both negotiations of a start ended in *yes*: the writing loop may begin."""
    REJECTED = "rejected"
    """No agreement, or a fault: the run ends Rejected, with ``reason`` as its reason."""
    CANCELLED = "cancelled"
    """``should_cancel`` returned true between two requests: the run was stopped."""


@dataclass(frozen=True)
class NegotiationResult:
    """How setup and negotiation ended, and what the next piece of the run needs.

    - ``outcome``: agreed, rejected or cancelled.
    - ``reason``: ``None`` when agreed; ``"no agreement"`` or ``"fault"`` when rejected (the
      reasons of a ``run_end`` entry); ``"stopped"`` when cancelled.
    - ``selection``: the benefit, persona and promise, once setup fixed them; ``None`` if setup
      itself failed or was cancelled.
    - ``agreement``: the agreed start, thesis and truths in proving order (``Agreement``);
      ``None`` unless agreed. ``agreement_seq`` is its record entry, which the writing loop's
      ``outline_change`` (``start``) refers to.
    - ``starts``: starts made. ``reader_requests``: requests sent to the Reader, not counting
      retries; never more than ``2 * max_starts * max_rounds`` (Proposition 1).
    - ``fault``: the ``ReaderFault`` or ``WriterRoleFault`` when the reason is ``fault``. Its
      ``fault`` entry is already in the record.
    - ``notes``: one plain sentence per start that did not agree, and why the run stopped
      trying, for the run's report and the ``run_end`` entry.
    """

    outcome: NegotiationOutcome
    reason: str | None = None
    selection: Selection | None = None
    agreement: Agreement | None = None
    agreement_seq: int | None = None
    starts: int = 0
    reader_requests: int = 0
    fault: Fault | None = None
    notes: tuple[str, ...] = ()

    @property
    def agreed(self) -> bool:
        return self.outcome is NegotiationOutcome.AGREED

    @property
    def thesis(self) -> str | None:
        """The agreed thesis, or ``None``."""
        return None if self.agreement is None else self.agreement.thesis

    @property
    def truths(self) -> tuple[str, ...]:
        """The agreed truths in proving order, or ``()``."""
        return () if self.agreement is None else self.agreement.truths


# ====================================================================== what is fixed


def fixed_choices(
    project: ProjectContent,
    *,
    benefit: str | None = None,
    persona: str | None = None,
    starting_truth: str | None = None,
    length: int | None = None,
) -> Defaults:
    """The choices of IN-4 fixed for a run: each value given when the run was started, and
    otherwise the project's default (PJ-5). ``None`` leaves a choice to the Writer (benefit,
    persona) or to the draw (starting truth). Its ``to_dict()`` is the ``fixed`` field of the
    ``run_start`` entry."""
    defaults = project.defaults
    return Defaults(
        persona=persona if persona is not None else defaults.persona,
        benefit=benefit if benefit is not None else defaults.benefit,
        starting_truth=starting_truth if starting_truth is not None else defaults.starting_truth,
        length=length if length is not None else defaults.length,
    )


def _check_fixed(project: ProjectContent, fixed: Defaults) -> None:
    """Refuse a fixed value that names nothing in the project. A complete project's defaults are
    checked before the run (PJ-3); this guards a value given when the run is started."""
    for name, value, found in (
        ("benefit", fixed.benefit, project.benefit),
        ("persona", fixed.persona, project.persona),
        ("starting truth", fixed.starting_truth, project.truth),
    ):
        if value is not None and found(value) is None:
            raise ValueError(f"the {name} fixed for the run, {value!r}, is not in the project")
    if fixed.length is not None and (
        not isinstance(fixed.length, int) or isinstance(fixed.length, bool) or fixed.length < 1
    ):
        raise ValueError(f"the length fixed for the run must be 1 or more, not {fixed.length!r}")


# ====================================================================== setup


def setup_selection(
    state: RunState,
    writer: WriterRole,
    record: RecordWriter,
    *,
    fixed: Defaults | None = None,
) -> tuple[Selection, int]:
    """Setup (Section 5.2, IN-4): fix the benefit, the persona and the promise.

    ``fixed`` holds the choices fixed for the run (``fixed_choices``); ``None`` means the
    project's defaults. The Writer is asked once: it chooses whichever of the benefit and the
    persona is open, with a reason, and words the promise. Applies ``state.select`` and writes
    the ``selection`` entry. Returns the selection and the entry's ``seq``.

    Raises ``WriterRoleFault`` when the Writer gives no usable reply after its retries (the
    ``fault`` entry is already written), and ValueError for a fixed value the project lacks or
    a state whose selection is already made.
    """
    project = state.project
    fixed = project.defaults if fixed is None else fixed
    _check_fixed(project, fixed)
    if state.selection is not None:
        raise ValueError("the selection of this run is already made")

    def read(value: Any) -> Selection:
        if not isinstance(value, Mapping):
            raise BadReply("the reply must be a JSON object")
        benefit, benefit_reason = _chosen(value, "benefit", fixed.benefit)
        persona, persona_reason = _chosen(value, "persona", fixed.persona)
        selection = Selection(
            benefit=benefit,
            persona=persona,
            promise=_text(value, "promise"),
            benefit_reason=benefit_reason,
            persona_reason=persona_reason,
        )
        _apply(state.select, selection)
        return selection

    payload = {
        "benefits": [{"id": b.id, "statement": b.statement} for b in project.benefits],
        "personas": [
            {"id": p.id, "name": p.name, "soul_document": p.soul_document} for p in project.personas
        ],
        "truths": _all_truths(project),
        "fixed": {"benefit": fixed.benefit, "persona": fixed.persona},
    }
    selection = writer.ask("selection", SELECT_PROMPT, payload, SELECT_SCHEMA, read)
    seq = record.append(EntryKind.SELECTION, Actor.WRITER, selection)
    return selection, seq


def _chosen(value: Mapping[str, Any], name: str, fixed: str | None) -> tuple[str, str | None]:
    """The identifier and the reason of the benefit or the persona in a selection reply. A fixed
    one keeps its identifier and has no reason; the reply may repeat it or leave it empty, but
    may not name another."""
    given = value.get(name)
    if given is not None and not isinstance(given, str):
        raise BadReply(f"{name} must be text")
    given = (given or "").strip()
    if fixed is not None:
        if given and given != fixed:
            raise BadReply(f"the {name} is fixed for this run as {fixed}; do not choose {given}")
        return fixed, None
    if not given:
        raise BadReply(f"the {name} is yours to choose: give its identifier")
    return given, _text(value, f"{name}_reason")


# ====================================================================== negotiation


def negotiate(
    state: RunState,
    reader: Reader,
    writer: WriterRole,
    record: RecordWriter,
    *,
    rng: random.Random,
    fixed: Defaults | None = None,
    should_cancel: Callable[[], bool] = _never,
) -> NegotiationResult:
    """Algorithm 2: negotiate a thesis and a starting outline. See the module docstring.

    ``state`` must have its selection (``setup_selection``) and no start yet. ``reader`` plays
    the chosen persona: its soul document must be that persona's. ``rng`` is the random source
    of every draw (NG-1); pass a seeded ``random.Random`` to repeat a run. ``fixed`` holds the
    choices fixed for the run, of which only ``starting_truth`` and ``length`` are used here
    (``None``: the project's defaults). ``should_cancel`` is checked before every request to a
    model.

    Returns a ``NegotiationResult``. Never raises for a fault or for no agreement; raises
    ValueError only when called on a state or with a Reader that does not fit.
    """
    project = state.project
    fixed = project.defaults if fixed is None else fixed
    _check_fixed(project, fixed)
    selection = state.selection
    if selection is None:
        raise ValueError("negotiation begins after setup: the state has no selection")
    if state.starts or state.agreement is not None:
        raise ValueError("this run's negotiation has already begun")
    persona = project.persona(selection.persona)
    assert persona is not None  # state.select checked it
    if reader.soul_document != persona.soul_document:
        raise ValueError(
            f"the Reader must play the chosen persona {persona.id}, but its soul document is "
            "another"
        )
    return _Negotiation(state, reader, writer, record, rng, fixed, should_cancel).run()


def setup_and_negotiate(
    state: RunState,
    make_reader: Callable[[str], Reader],
    writer: WriterRole,
    record: RecordWriter,
    *,
    rng: random.Random,
    fixed: Defaults | None = None,
    should_cancel: Callable[[], bool] = _never,
) -> NegotiationResult:
    """Setup, then negotiation: what a persuasive run calls first.

    ``make_reader(soul_document)`` builds the Reader once the persona is known, for example
    ``lambda soul: Reader(components.reader, soul, record, retries=parameters.t_max)``. The other
    arguments are those of ``negotiate``. A fault in setup is returned as Rejected with the
    reason ``fault``, as in negotiation.
    """
    if should_cancel():
        return NegotiationResult(NegotiationOutcome.CANCELLED, STOPPED)
    try:
        selection, _ = setup_selection(state, writer, record, fixed=fixed)
    except WriterRoleFault as fault:
        return NegotiationResult(
            NegotiationOutcome.REJECTED,
            FAULT,
            fault=fault,
            notes=(f"Setup failed: {fault}",),
        )
    persona = state.project.persona(selection.persona)
    assert persona is not None
    return negotiate(
        state,
        make_reader(persona.soul_document),
        writer,
        record,
        rng=rng,
        fixed=fixed,
        should_cancel=should_cancel,
    )


class _Cancelled(Exception):
    """``should_cancel`` returned true. Internal: becomes the result ``cancelled``."""


class _Negotiation:
    """One run of Algorithm 2 over a state. Internal to ``negotiate``."""

    def __init__(
        self,
        state: RunState,
        reader: Reader,
        writer: WriterRole,
        record: RecordWriter,
        rng: random.Random,
        fixed: Defaults,
        should_cancel: Callable[[], bool],
    ) -> None:
        self.state = state
        self.reader = reader
        self.writer = writer
        self.record = record
        self.rng = rng
        self.fixed = fixed
        self.should_cancel = should_cancel
        self.project = state.project
        selection = state.selection
        assert selection is not None
        self.selection = selection
        self.promise = selection.promise
        benefit = self.project.benefit(selection.benefit)
        persona = self.project.persona(selection.persona)
        assert benefit is not None and persona is not None
        self.benefit = {"id": benefit.id, "statement": benefit.statement}
        self.soul = persona.soul_document
        parameters = state.parameters
        if fixed.length is not None:
            parameters = replace(parameters, length=fixed.length)
        self.size = parameters.starting_outline_size(len(self.project.truths))
        self.reader_requests = 0
        self.notes: list[str] = []

    # ------------------------------------------------------------------ the whole negotiation

    def run(self) -> NegotiationResult:
        try:
            while self.state.can_start:
                agreed = self._start()
                if agreed is not None:
                    return self._result(
                        NegotiationOutcome.AGREED,
                        None,
                        agreement=agreed[0],
                        agreement_seq=agreed[1],
                    )
        except _Cancelled:
            self.notes.append(
                f"Stopped by request after {self.state.starts} start"
                f"{'s' if self.state.starts != 1 else ''} had begun."
            )
            return self._result(NegotiationOutcome.CANCELLED, STOPPED)
        except (ReaderFault, WriterRoleFault) as fault:
            self.notes.append(f"Start {self.state.starts} ended in a fault: {fault}")
            return self._result(NegotiationOutcome.REJECTED, FAULT, fault=fault)
        if self.state.starts >= self.state.parameters.max_starts:
            self.notes.append(
                f"No agreement after {self.state.starts} start"
                f"{'s' if self.state.starts != 1 else ''}, the most allowed."
            )
        else:
            self.notes.append(
                f"No agreement, and every truth has been tried as a starting truth after "
                f"{self.state.starts} start{'s' if self.state.starts != 1 else ''}."
            )
        return self._result(NegotiationOutcome.REJECTED, NO_AGREEMENT)

    def _result(
        self, outcome: NegotiationOutcome, reason: str | None, **fields: Any
    ) -> NegotiationResult:
        return NegotiationResult(
            outcome,
            reason,
            selection=self.selection,
            starts=self.state.starts,
            reader_requests=self.reader_requests,
            notes=tuple(self.notes),
            **fields,
        )

    # ------------------------------------------------------------------ one start

    def _start(self) -> tuple[Agreement, int] | None:
        """One start: the draw, the proposal, the thesis negotiation and, after a *yes*, the
        truth negotiation. Returns the agreement and its entry, or ``None`` when the start was
        abandoned."""
        state = self.state
        self._check_cancel()
        if state.starts == 0 and self.fixed.starting_truth is not None:
            truth, was_fixed, candidates = self.fixed.starting_truth, True, ()
        else:
            candidates = state.untried
            truth, was_fixed = self.rng.choice(candidates), False
        number = state.begin_start(truth)
        draw_seq = self.record.append(
            EntryKind.DRAW,
            Actor.CONTROLLER,
            {"start": number, "truth": truth, "fixed": was_fixed, "candidates": list(candidates)},
        )

        proposal = self._ask(
            "proposal", PROPOSE_PROMPT, self._propose_payload(), PROPOSE_SCHEMA, self._read_proposal
        )
        self.record.append(EntryKind.PROPOSAL, Actor.WRITER, proposal, refs=[draw_seq])

        thesis_yes = self._thesis_negotiation(number)
        if thesis_yes is None:
            return None
        return self._truth_negotiation(number, thesis_yes)

    def _thesis_negotiation(self, number: int) -> int | None:
        """Rounds of the thesis question (NG-3, NG-4, NG-6). Returns the *yes* answer's entry,
        or ``None`` when the start was abandoned."""
        state = self.state
        while True:
            self._check_cancel()
            assert state.thesis is not None
            self.reader_requests += 1
            reply = self.reader.thesis(state.thesis, self.promise)
            state.thesis_answer(reply.answer)
            if reply.answer.is_yes:
                return reply.answer_seq
            last_round = state.start_over
            decision = self._ask(
                "decision",
                DECIDE_PROMPT,
                self._decide_payload(reply.answer),
                DECIDE_SCHEMA,
                self._read_decision,
            )
            self.record.append(EntryKind.DECISION, Actor.WRITER, decision, refs=[reply.answer_seq])
            if decision.case is NegotiationCase.ABANDON:
                self.notes.append(
                    f"Start {number} (from {state.starting_truth}) was abandoned: the Writer "
                    "decided no truth can answer the Reader's reasons (case c)."
                )
                return None
            if last_round:
                self.notes.append(
                    f"Start {number} (from {state.starting_truth}) was abandoned: the Reader did "
                    f"not accept the thesis in {state.parameters.max_rounds} rounds."
                )
                return None

    def _truth_negotiation(self, number: int, thesis_yes: int) -> tuple[Agreement, int] | None:
        """Rounds of the truths question (NG-5, NG-6). Returns the agreement and its entry, or
        ``None`` when the start was abandoned."""
        state = self.state
        after = thesis_yes
        first = True
        last_no: ReaderVerdict | None = None
        while True:
            if first:
                ordering = self._ask(
                    "ordering",
                    ORDER_PROMPT,
                    self._order_payload(),
                    ORDER_SCHEMA,
                    self._read_ordering,
                )
            else:
                assert last_no is not None
                ordering = self._ask(
                    "ordering",
                    REORDER_PROMPT,
                    self._reorder_payload(last_no),
                    ORDER_SCHEMA,
                    self._read_reordering,
                )
            self.record.append(EntryKind.ORDERING, Actor.WRITER, ordering, refs=[after])
            if not first and state.start_over:
                # The Writer's answer to the last *no* is recorded (Algorithm 2), but no round
                # is left to ask the Reader again (NG-6).
                self.notes.append(
                    f"Start {number} (from {state.starting_truth}) was abandoned: the Reader did "
                    f"not accept the truths in {state.parameters.max_rounds} rounds."
                )
                return None
            first = False
            self._check_cancel()
            assert state.thesis is not None
            self.reader_requests += 1
            reply = self.reader.truths(
                state.thesis, self.promise, [self._truth(t) for t in state.selected]
            )
            agreement = state.truths_answer(reply.answer)
            if agreement is not None:
                seq = self.record.append(
                    EntryKind.AGREEMENT,
                    Actor.CONTROLLER,
                    agreement.to_dict(),
                    refs=[thesis_yes, reply.answer_seq],
                )
                return agreement, seq
            after, last_no = reply.answer_seq, reply.answer

    # ------------------------------------------------------------------ asking the Writer

    def _ask(
        self,
        name: str,
        prompt_file: str,
        payload: Mapping[str, Any],
        schema: Mapping[str, Any],
        read: Callable[[Any], Any],
    ) -> Any:
        self._check_cancel()
        return self.writer.ask(name, prompt_file, payload, schema, read)

    def _check_cancel(self) -> None:
        if self.should_cancel():
            raise _Cancelled

    def _read_proposal(self, value: Any) -> Proposal:
        state = self.state
        assert state.starting_truth is not None
        if not isinstance(value, Mapping):
            raise BadReply("the reply must be a JSON object with truths and thesis")
        proposal = Proposal(
            starting_truth=state.starting_truth,
            truths=_ids(value, "truths"),
            thesis=_text(value, "thesis"),
        )
        _apply(state.propose, proposal)
        return proposal

    def _read_decision(self, value: Any) -> NegotiationDecision:
        state = self.state
        if not isinstance(value, Mapping):
            raise BadReply("the reply must be a JSON object with case, reason, truths and thesis")
        case = value.get("case")
        reason = _text(value, "reason")
        if case == NegotiationCase.ABANDON.value:
            # What a case (c) reply puts in truths and thesis is ignored: it revises nothing.
            decision = NegotiationDecision(NegotiationCase.ABANDON, reason)
        else:
            decision = NegotiationDecision(
                case=case,
                reason=reason,
                truths=_ids(value, "truths"),
                thesis=_text(value, "thesis"),
            )
            if decision.case is NegotiationCase.REVISE and set(decision.truths) == set(
                state.selected
            ):
                raise BadReply(
                    "case (a) changes the selected truths: add, remove or replace at least one"
                )
            if decision.truths == state.selected and decision.thesis == state.thesis:
                raise BadReply(
                    "case (b) changes the supporting truths or the wording; this is the thesis "
                    "and the truths the Reader refused"
                )
        _apply(state.decide, decision)
        return decision

    def _read_ordering(self, value: Any) -> Ordering:
        if not isinstance(value, Mapping):
            raise BadReply("the reply must be a JSON object with truths")
        ordering = Ordering(_ids(value, "truths"))
        _apply(self.state.order, ordering)
        return ordering

    def _read_reordering(self, value: Any) -> Ordering:
        if not isinstance(value, Mapping):
            raise BadReply("the reply must be a JSON object with truths")
        ordering = Ordering(_ids(value, "truths"))
        if ordering.truths == self.state.selected:
            raise BadReply(
                "these are the truths the Reader refused, in the same order: add, replace or "
                "reorder truths"
            )
        _apply(self.state.order, ordering)
        return ordering

    # ------------------------------------------------------------------ what the Writer is shown

    def _common(self) -> dict[str, Any]:
        return {"benefit": self.benefit, "promise": self.promise, "soul_document": self.soul}

    def _propose_payload(self) -> dict[str, Any]:
        assert self.state.starting_truth is not None
        return {
            **self._common(),
            "truths": _all_truths(self.project),
            "starting_truth": self._truth(self.state.starting_truth),
            "size": self.size,
        }

    def _decide_payload(self, verdict: ReaderVerdict) -> dict[str, Any]:
        state = self.state
        assert state.starting_truth is not None
        return {
            **self._common(),
            "truths": _all_truths(self.project),
            "starting_truth": self._truth(state.starting_truth),
            "selected": [self._truth(t) for t in state.selected],
            "thesis": state.thesis,
            "reasons": list(verdict.reasons),
        }

    def _order_payload(self) -> dict[str, Any]:
        state = self.state
        return {
            "thesis": state.thesis,
            "promise": self.promise,
            "soul_document": self.soul,
            "selected": [self._truth(t) for t in state.selected],
        }

    def _reorder_payload(self, verdict: ReaderVerdict) -> dict[str, Any]:
        state = self.state
        assert state.starting_truth is not None
        return {
            "thesis": state.thesis,
            "promise": self.promise,
            "soul_document": self.soul,
            "truths": _all_truths(self.project),
            "starting_truth": self._truth(state.starting_truth),
            "order": [self._truth(t) for t in state.selected],
            "reasons": list(verdict.reasons),
        }

    def _truth(self, identifier: str) -> TruthText:
        truth = self.project.truth(identifier)
        assert truth is not None  # the state checked every truth named
        return TruthText(truth.id, truth.statement, truth.source)


# ====================================================================== helpers


def _all_truths(project: ProjectContent) -> list[TruthText]:
    return [TruthText(t.id, t.statement, t.source) for t in project.truths]


def _text(value: Mapping[str, Any], name: str) -> str:
    text = value.get(name)
    if not isinstance(text, str) or not text.strip():
        raise BadReply(f"{name} must be text that is not empty")
    return text.strip()


def _ids(value: Mapping[str, Any], name: str) -> tuple[str, ...]:
    ids = value.get(name)
    if not isinstance(ids, Sequence) or isinstance(ids, (str, bytes)):
        raise BadReply(f"{name} must be a list of truth identifiers")
    if not all(isinstance(item, str) for item in ids):
        raise BadReply(f"every item of {name} must be a truth identifier in quotes")
    return tuple(item.strip() for item in ids)


def _apply(operation: Callable[[Any], Any], message: Any) -> None:
    """Apply a Writer's message to the state; a refusal is an unusable reply (PI-1)."""
    try:
        operation(message)
    except (StateError, MessageError) as error:
        raise BadReply(str(error)) from None
