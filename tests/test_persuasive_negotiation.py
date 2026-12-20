"""Tests for setup and negotiation, the first two phases of a persuasive run (specification,
Sections 5.2 and 5.3, Algorithm 2, IN-4, NG-1 to NG-8, Proposition 1, Table 11).

Every test drives the real Reader and WriterRole over scripted fakes. Most use the example
project (``examples/persuasive-cast-iron``), whose truths T1 to T5 and T7 are the six truths of
the worked example of Section 9.2 under the same numbers, and whose benefit B3 ("Cook without any
fat.") is the one its truths cannot carry.
"""

from __future__ import annotations

import json
import random
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from shannon_writer.persuasive import (
    Actor,
    EntryKind,
    NegotiationOutcome,
    Phase,
    ReaderFault,
    ReaderVerdict,
    RecordWriter,
    RunState,
    Selection,
    WriterRoleFault,
    fixed_choices,
    negotiate,
    read_record,
    replay,
    setup_and_negotiate,
    setup_selection,
)
from shannon_writer.persuasive._prompts import load_prompt
from shannon_writer.persuasive.fakes import BAD_REPLY, FakeReader, FakeWriterRole
from shannon_writer.persuasive.negotiation import (
    DECIDE_PROMPT,
    FAULT,
    NEGOTIATION_PROMPT_FILES,
    NO_AGREEMENT,
    ORDER_PROMPT,
    PROPOSE_PROMPT,
    REORDER_PROMPT,
    SELECT_PROMPT,
    STOPPED,
)
from shannon_writer.persuasive.parameters import PersuasiveParameters
from shannon_writer.projects import load_project
from shannon_writer.projects.model import Benefit, Defaults, Persona, ProjectContent, Truth

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "persuasive-cast-iron"
START = datetime(2026, 12, 20, 14, 3, 7, tzinfo=UTC)

PROMISE = "Buy one frying pan and never throw another away."
THESIS = (
    "A cast-iron pan is the last frying pan you need to buy, because nothing on it can wear out "
    "that you cannot restore yourself."
)
YES = ReaderVerdict.yes()
RUST = ReaderVerdict.no("I have heard that cast iron rusts.")
NO = ReaderVerdict.no("I am still not convinced.")


class FixedClock:
    def __init__(self):
        self.now = START

    def __call__(self):
        moment = self.now
        self.now += timedelta(seconds=1)
        return moment


@pytest.fixture(scope="module")
def project() -> ProjectContent:
    content = load_project(EXAMPLE)
    assert not content.problems
    return content


@pytest.fixture
def record(tmp_path):
    with RecordWriter(tmp_path / "run" / "record.jsonl", FixedClock()) as writer:
        yield writer


def start_record(record: RecordWriter, state: RunState, fixed: Defaults) -> None:
    """The run_start entry a run writes before setup, so that the record can be replayed."""
    record.append(
        EntryKind.RUN_START,
        Actor.CONTROLLER,
        {
            "type": "persuasive",
            "project": state.project.to_dict(),
            "parameters": state.parameters.to_dict(),
            "models": {"writer": {"model": "fake-writer"}, "reader": {"model": "fake-reader"}},
            "attended": False,
            "fixed": fixed.to_dict(),
        },
    )


def entries(record: RecordWriter):
    return read_record(record.path).entries


def kinds(record: RecordWriter) -> list[str]:
    return [entry.kind.value for entry in entries(record)]


def soul(project: ProjectContent, persona: str) -> str:
    found = project.persona(persona)
    assert found is not None
    return found.soul_document


# ---------------------------------------------------------------------- a scripted Writer
# For the longer runs a scripted list of replies is impractical, so the Writer is a function of
# the request: it reads which prompt file was sent and the material blocks, and answers with a
# well-formed reply. ``case`` picks the decision after a no to the thesis.


def blocks(call) -> dict[str, object]:
    """The material blocks of the first user message of a call, decoded."""
    text = call.messages[0].content
    return {
        name: json.loads(body)
        for name, body in re.findall(r"<([a-z_]+)>\n(.*?)\n</\1>", text, flags=re.DOTALL)
    }


def asks(call, prompt_file: str) -> bool:
    return load_prompt(prompt_file).strip() in call.system


class ScriptedWriter:
    """Answers every negotiation request of the Writer with a well-formed reply."""

    def __init__(self, persona: str = "induction-cook", cases=("b",)):
        self.persona = persona
        self.cases = list(cases)
        self.theses = 0

    def __call__(self, call):
        material = blocks(call)
        if asks(call, SELECT_PROMPT):
            fixed = material["fixed"]
            return {
                "benefit": fixed["benefit"] or material["benefits"][0]["id"],
                "benefit_reason": "" if fixed["benefit"] else "The truths carry it.",
                "persona": fixed["persona"] or self.persona,
                "persona_reason": "" if fixed["persona"] else "This reader wants it most.",
                "promise": PROMISE,
            }
        if asks(call, PROPOSE_PROMPT):
            start = material["starting_truth"]["id"]
            others = [t["id"] for t in material["truths"] if t["id"] != start]
            return {"truths": [start, *others[: material["size"] - 1]], "thesis": self.thesis()}
        if asks(call, DECIDE_PROMPT):
            case = self.cases.pop(0) if len(self.cases) > 1 else self.cases[0]
            if case == "c":
                return {"case": "c", "reason": "No truth answers that.", "truths": [], "thesis": ""}
            selected = [t["id"] for t in material["selected"]]
            if case == "a":
                spare = next(t["id"] for t in material["truths"] if t["id"] not in selected)
                selected = [*selected, spare]
            return {
                "case": case,
                "reason": "It can be put better.",
                "truths": selected,
                "thesis": self.thesis(),
            }
        if asks(call, ORDER_PROMPT):
            return {"truths": [t["id"] for t in material["selected"]]}
        if asks(call, REORDER_PROMPT):
            order = [t["id"] for t in material["order"]]
            return {"truths": [*order[1:], order[0]] if len(order) > 1 else order}
        raise AssertionError("an unexpected request to the Writer")

    def thesis(self) -> str:
        self.theses += 1
        return f"Thesis number {self.theses}: this pan gives you what you were promised."


def scripted_writer(record, brain=None, count=200, **kwargs) -> FakeWriterRole:
    brain = brain or ScriptedWriter(**kwargs)
    return FakeWriterRole([brain] * count, record=record)


def answering(rule):
    """A FakeReader reply list of one callable, repeated: ``rule(kind)`` gives the answer to a
    request of that kind ("thesis" or "truths")."""

    def reply(call):
        kind = "truths" if "<truths>" in call.messages[0].content else "thesis"
        return rule(kind)

    return [reply] * 200


# ---------------------------------------------------------------------- the worked example


def test_the_worked_example_of_section_9_2_agrees_five_truths_after_three_reader_requests(
    project, record
):
    fixed = fixed_choices(project, benefit="B1", persona="induction-cook", starting_truth="T1")
    state = RunState(project, PersuasiveParameters())
    start_record(record, state, fixed)
    writer = FakeWriterRole(
        [
            {
                "benefit": "B1",
                "benefit_reason": "",
                "persona": "induction-cook",
                "persona_reason": "",
                "promise": PROMISE,
            },
            {"truths": ["T1", "T7", "T2", "T5"], "thesis": THESIS},
            {
                "case": "a",
                "reason": "T3 says rust can be scrubbed off.",
                "truths": ["T1", "T7", "T2", "T5", "T3"],
                "thesis": THESIS,
            },
            {"truths": ["T7", "T1", "T2", "T3", "T5"]},
        ],
        record=record,
    )
    readers = []

    def make_reader(soul_document):
        readers.append(FakeReader([RUST, YES, YES], soul_document=soul_document, record=record))
        return readers[0]

    result = setup_and_negotiate(
        state, make_reader, writer, record, rng=random.Random(1), fixed=fixed
    )

    # One start, three negotiation requests to the Reader, n0 = 5.
    assert result.outcome is NegotiationOutcome.AGREED and result.agreed
    assert result.reason is None and result.fault is None
    assert (result.starts, result.reader_requests, len(readers[0].requests)) == (1, 3, 3)
    assert result.truths == ("T7", "T1", "T2", "T3", "T5")
    assert result.thesis == THESIS
    assert result.selection == Selection("B1", "induction-cook", PROMISE)
    assert [r.kind.value for r in readers[0].requests] == ["thesis", "thesis", "truths"]
    assert [t.id for t in readers[0].requests[2].truths] == ["T7", "T1", "T2", "T3", "T5"]
    # The Reader played the chosen persona.
    assert readers[0].soul_document == soul(project, "induction-cook")

    # The record reads as docs/run-record.md says, up to the agreement.
    assert kinds(record) == [
        "run_start", "selection",
        "draw", "proposal",
        "reader_request", "reader_answer", "decision",
        "reader_request", "reader_answer", "ordering",
        "reader_request", "reader_answer", "agreement",
    ]  # fmt: skip
    by_kind = {entry.kind.value: entry for entry in entries(record)}
    seq = {kind: entry.seq for kind, entry in by_kind.items()}
    assert by_kind["draw"].data == {"start": 1, "truth": "T1", "fixed": True, "candidates": []}
    assert by_kind["proposal"].refs == (seq["draw"],)
    assert by_kind["decision"].data["case"] == "a"
    answers = [e for e in entries(record) if e.kind is EntryKind.READER_ANSWER]
    assert by_kind["decision"].refs == (answers[0].seq,)
    assert by_kind["ordering"].refs == (answers[1].seq,)
    assert by_kind["agreement"].refs == (answers[1].seq, answers[2].seq)
    assert by_kind["agreement"].data == {
        "start": 1,
        "thesis": THESIS,
        "truths": ["T7", "T1", "T2", "T3", "T5"],
    }
    assert result.agreement_seq == seq["agreement"]
    assert by_kind["selection"].data["benefit_reason"] is None
    assert by_kind["selection"].data["persona_reason"] is None

    # The first selection was asked for at the size of Equation 1: 4 with the defaults.
    assert writer.asked[1][0] == "proposal" and writer.asked[1][2]["size"] == 4

    # Nothing is written yet, and the writing loop can start the outline (NG-8).
    assert state.phase is Phase.WRITING and state.title is None
    change = state.start_outline()
    assert [(p.id, p.truths) for p in change.outline] == [
        ("p1", ("T7",)), ("p2", ("T1",)), ("p3", ("T2",)), ("p4", ("T3",)), ("p5", ("T5",)),
    ]  # fmt: skip

    # The record alone rebuilds the same state (RC-4).
    rebuilt = replay(read_record(record.path)).state
    assert rebuilt.agreement == result.agreement
    assert rebuilt.tried == ("T1",)


# ---------------------------------------------------------------------- runs that fail


def test_benefit_b3_never_agrees_and_stays_within_proposition_1(project, record):
    """Section 9.2, 'A run that fails': cook without any fat. The Reader keeps saying no."""
    parameters = PersuasiveParameters()
    fixed = fixed_choices(project, benefit="B3")
    state = RunState(project, parameters)
    start_record(record, state, fixed)
    reader = FakeReader(
        answering(lambda kind: ReaderVerdict.no("I would still need fat.")),
        soul_document=soul(project, "induction-cook"),
        record=record,
    )
    writer = scripted_writer(record, persona="induction-cook", cases=("a", "b", "b", "c"))

    result = setup_and_negotiate(
        state, lambda _soul: reader, writer, record, rng=random.Random(2026), fixed=fixed
    )

    assert result.outcome is NegotiationOutcome.REJECTED
    assert result.reason == NO_AGREEMENT and result.agreement is None and result.fault is None
    assert result.starts == parameters.max_starts == 3
    bound = 2 * parameters.max_starts * parameters.max_rounds
    assert result.reader_requests == len(reader.requests) <= bound
    # The Writer chose the persona and gave its reason; the benefit was fixed.
    selection = next(e for e in entries(record) if e.kind is EntryKind.SELECTION)
    assert selection.data["benefit"] == "B3" and selection.data["benefit_reason"] is None
    assert selection.data["persona_reason"] == "This reader wants it most."
    # Three draws, each from the truths not tried before, reproducible from the seed (NG-1).
    draws = [e.data for e in entries(record) if e.kind is EntryKind.DRAW]
    expected, untried = [], [t.id for t in project.truths]
    same = random.Random(2026)
    for _ in range(3):
        truth = same.choice(tuple(untried))
        expected.append(truth)
        untried.remove(truth)
    assert [d["truth"] for d in draws] == expected
    assert all(not d["fixed"] for d in draws)
    assert len(draws[0]["candidates"]) == 25 and len(draws[2]["candidates"]) == 23
    assert draws[0]["truth"] not in draws[1]["candidates"]
    # The record holds the theses and the Reader's reasons against each: the whole exchange.
    assert sum(1 for e in entries(record) if e.kind is EntryKind.PROPOSAL) == 3
    nos = [e for e in entries(record) if e.kind is EntryKind.READER_ANSWER]
    assert nos and all(e.data["verdict"] == "no" and e.data["reasons"] for e in nos)
    decisions = [e for e in entries(record) if e.kind is EntryKind.DECISION]
    assert len(decisions) == len(nos)  # every no to a thesis is followed by a decision
    assert len(result.notes) == 4 and "No agreement after 3 starts" in result.notes[-1]
    replay(read_record(record.path))  # the record is one the rules allow


@pytest.mark.parametrize(("max_starts", "max_rounds"), [(1, 1), (2, 3), (3, 3), (3, 2), (4, 1)])
def test_the_reader_is_never_asked_more_than_2_starts_rounds_times(
    project, record, max_starts, max_rounds
):
    """Proposition 1, at its bound: every thesis is accepted in its last round and every
    ordering refused, so every start uses both negotiations to the full."""
    parameters = PersuasiveParameters(max_starts=max_starts, max_rounds=max_rounds)
    state = RunState(project, parameters)
    state_fixed = fixed_choices(project, benefit="B1", persona="weekend-searer")
    start_record(record, state, state_fixed)
    script = ([NO] * (max_rounds - 1) + [YES] + [NO] * max_rounds) * max_starts
    reader = FakeReader(script, soul_document=soul(project, "weekend-searer"), record=record)
    writer = scripted_writer(record, cases=("b",))

    result = setup_and_negotiate(
        state, lambda _soul: reader, writer, record, rng=random.Random(5), fixed=state_fixed
    )

    assert result.reason == NO_AGREEMENT
    assert result.reader_requests == len(reader.requests) == 2 * max_starts * max_rounds
    assert result.starts == max_starts
    # Each start orders once after the thesis yes and once after every no to the truths.
    orderings = [e for e in entries(record) if e.kind is EntryKind.ORDERING]
    assert len(orderings) == max_starts * (1 + max_rounds)
    replay(read_record(record.path))  # the record is one the rules allow


def test_case_c_abandons_a_start_and_the_next_start_draws_again(project, record):
    state = RunState(project, PersuasiveParameters())
    fixed = fixed_choices(project, benefit="B1", persona="induction-cook")
    reader = FakeReader(
        [NO, YES, YES], soul_document=soul(project, "induction-cook"), record=record
    )
    writer = scripted_writer(record, cases=("c", "b"))

    result = setup_and_negotiate(
        state, lambda _soul: reader, writer, record, rng=random.Random(3), fixed=fixed
    )

    assert result.agreed and result.starts == 2 and result.reader_requests == 3
    assert result.agreement.start == 2
    assert kinds(record) == [
        "selection",
        "draw", "proposal", "reader_request", "reader_answer", "decision",
        "draw", "proposal", "reader_request", "reader_answer", "ordering",
        "reader_request", "reader_answer", "agreement",
    ]  # fmt: skip
    decision = next(e for e in entries(record) if e.kind is EntryKind.DECISION)
    assert decision.data == {
        "case": "c",
        "reason": "No truth answers that.",
        "truths": [],
        "thesis": None,
    }
    assert "case c" in result.notes[0]


def test_running_out_of_untried_truths_ends_with_no_agreement(record):
    small = ProjectContent(
        name="Three truths",
        truths=(Truth("t1", "One."), Truth("t2", "Two."), Truth("t3", "Three.")),
        benefits=(Benefit("b1", "A benefit."),),
        personas=(Persona("p", "P", "# P\n\nA reader."),),
    )
    state = RunState(small, PersuasiveParameters(max_starts=5))
    reader = FakeReader([NO] * 3, soul_document="# P\n\nA reader.", record=record)
    writer = scripted_writer(record, persona="p", cases=("c",))

    result = setup_and_negotiate(state, lambda _soul: reader, writer, record, rng=random.Random(0))

    assert result.reason == NO_AGREEMENT
    assert result.starts == 3 and sorted(state.tried) == ["t1", "t2", "t3"]
    assert result.reader_requests == 3
    assert "every truth has been tried" in result.notes[-1]
    draws = [e.data for e in entries(record) if e.kind is EntryKind.DRAW]
    assert [len(d["candidates"]) for d in draws] == [3, 2, 1]


def test_a_fixed_starting_truth_is_used_for_the_first_start_only(project, record):
    state = RunState(project, PersuasiveParameters(max_starts=2))
    fixed = fixed_choices(project, benefit="B2", persona="weekend-searer", starting_truth="T18")
    reader = FakeReader([NO, NO], soul_document=soul(project, "weekend-searer"), record=record)
    writer = scripted_writer(record, cases=("c",))

    result = setup_and_negotiate(
        state, lambda _soul: reader, writer, record, rng=random.Random(11), fixed=fixed
    )

    assert result.reason == NO_AGREEMENT and result.starts == 2
    first, second = (e.data for e in entries(record) if e.kind is EntryKind.DRAW)
    assert first == {"start": 1, "truth": "T18", "fixed": True, "candidates": []}
    assert second["fixed"] is False and second["truth"] != "T18"
    assert "T18" not in second["candidates"] and len(second["candidates"]) == 24
    assert second["truth"] == random.Random(11).choice(tuple(second["candidates"]))


def test_the_project_s_default_starting_truth_counts_as_fixed(record):
    project = ProjectContent(
        name="Defaults",
        defaults=Defaults(persona="p", benefit="b1", starting_truth="t2"),
        truths=(Truth("t1", "One."), Truth("t2", "Two."), Truth("t3", "Three.")),
        benefits=(Benefit("b1", "A benefit."), Benefit("b2", "Another.")),
        personas=(Persona("p", "P", "# P\n\nA reader."), Persona("q", "Q", "# Q\n\nOther.")),
    )
    state = RunState(project, PersuasiveParameters())
    reader = FakeReader([YES, YES], soul_document="# P\n\nA reader.", record=record)
    writer = scripted_writer(record)

    result = setup_and_negotiate(state, lambda _soul: reader, writer, record, rng=random.Random())

    assert result.agreed and result.selection.benefit == "b1" and result.selection.persona == "p"
    draw = next(e.data for e in entries(record) if e.kind is EntryKind.DRAW)
    assert (draw["truth"], draw["fixed"]) == ("t2", True)


# ---------------------------------------------------------------------- faults and cancelling


def test_a_reader_fault_ends_the_run_rejected_with_the_exchange_kept(project, record):
    state = RunState(project, PersuasiveParameters())
    fixed = fixed_choices(project, benefit="B1", persona="induction-cook")
    reader = FakeReader(
        [NO, BAD_REPLY, BAD_REPLY, BAD_REPLY],
        soul_document=soul(project, "induction-cook"),
        record=record,
        retries=2,
    )
    writer = scripted_writer(record, cases=("b",))

    result = setup_and_negotiate(
        state, lambda _soul: reader, writer, record, rng=random.Random(4), fixed=fixed
    )

    assert result.outcome is NegotiationOutcome.REJECTED and result.reason == FAULT
    assert isinstance(result.fault, ReaderFault)
    assert result.reader_requests == 2 and result.starts == 1
    assert kinds(record)[-5:] == ["decision", "reader_request", "retry", "retry", "fault"]
    assert kinds(record).count("fault") == 1
    assert "fault" in result.notes[-1]


def test_a_writer_fault_in_negotiation_ends_the_run_rejected(project, record):
    state = RunState(project, PersuasiveParameters())
    fixed = fixed_choices(project, benefit="B1", persona="induction-cook")
    brain = ScriptedWriter()
    writer = FakeWriterRole([brain, brain, BAD_REPLY, BAD_REPLY, BAD_REPLY], record=record)
    reader = FakeReader([NO], soul_document=soul(project, "induction-cook"), record=record)

    result = setup_and_negotiate(
        state, lambda _soul: reader, writer, record, rng=random.Random(4), fixed=fixed
    )

    assert result.reason == FAULT and isinstance(result.fault, WriterRoleFault)
    assert result.fault.step == "decision"
    assert kinds(record)[-3:] == ["retry", "retry", "fault"]
    assert kinds(record).count("fault") == 1


def test_a_writer_fault_in_setup_ends_the_run_rejected_before_any_start(project, record):
    state = RunState(project, PersuasiveParameters())
    writer = FakeWriterRole([BAD_REPLY] * 3, record=record)

    def no_reader(_soul):
        raise AssertionError("no Reader is needed when setup fails")

    result = setup_and_negotiate(state, no_reader, writer, record, rng=random.Random())

    assert result.reason == FAULT and isinstance(result.fault, WriterRoleFault)
    assert result.selection is None and result.starts == 0
    assert kinds(record) == ["retry", "retry", "fault"]


def test_cancelling_stops_cleanly_between_requests(project, record):
    state = RunState(project, PersuasiveParameters())
    fixed = fixed_choices(project, benefit="B1", persona="induction-cook")
    reader = FakeReader([NO], soul_document=soul(project, "induction-cook"), record=record)
    writer = scripted_writer(record)
    checks = iter([False, False, False, True])  # setup, draw, proposal, then the thesis request

    result = setup_and_negotiate(
        state,
        lambda _soul: reader,
        writer,
        record,
        rng=random.Random(),
        fixed=fixed,
        should_cancel=lambda: next(checks),
    )

    assert result.outcome is NegotiationOutcome.CANCELLED and result.reason == STOPPED
    assert result.reader_requests == 0 and reader.requests == []
    assert kinds(record) == ["selection", "draw", "proposal"]


def test_cancelling_before_setup_asks_nothing(project, record):
    state = RunState(project, PersuasiveParameters())
    writer = scripted_writer(record)
    result = setup_and_negotiate(
        state, lambda _soul: None, writer, record, rng=random.Random(), should_cancel=lambda: True
    )
    assert result.outcome is NegotiationOutcome.CANCELLED
    assert writer.asked == [] and kinds(record) == []


# ---------------------------------------------------------------------- checking the Writer


def retries(record) -> list[str]:
    return [e.data["error"] for e in entries(record) if e.kind is EntryKind.RETRY]


def agreed_after(project, record, writer_replies, reader_replies, **fixed):
    state = RunState(project, PersuasiveParameters())
    fixed = fixed_choices(project, **({"benefit": "B1", "persona": "induction-cook"} | fixed))
    writer = FakeWriterRole(writer_replies, record=record)
    reader = FakeReader(
        reader_replies, soul_document=soul(project, "induction-cook"), record=record
    )
    result = setup_and_negotiate(
        state, lambda _soul: reader, writer, record, rng=random.Random(0), fixed=fixed
    )
    return result, state


SELECTED = {
    "benefit": "B1",
    "benefit_reason": "",
    "persona": "induction-cook",
    "persona_reason": "",
    "promise": PROMISE,
}


def test_a_proposal_without_the_starting_truth_or_with_an_unknown_truth_is_asked_again(
    project, record
):
    result, _ = agreed_after(
        project,
        record,
        [
            SELECTED,
            {"truths": ["T2", "T7"], "thesis": THESIS},
            {"truths": ["T1", "T99"], "thesis": THESIS},
            {"truths": ["T1", "T7"], "thesis": THESIS},
            {"truths": ["T7", "T1"]},
        ],
        [YES, YES],
        starting_truth="T1",
    )
    assert result.agreed and result.truths == ("T7", "T1")
    problems = retries(record)
    assert len(problems) == 2
    assert "starting truth T1" in problems[0] and "T99" in problems[1]


def test_a_first_ordering_must_be_a_rearrangement_of_the_selection(project, record):
    result, _ = agreed_after(
        project,
        record,
        [
            SELECTED,
            {"truths": ["T1", "T7"], "thesis": THESIS},
            {"truths": ["T7", "T1", "T2"]},
            {"truths": ["T7"]},
            {"truths": ["T7", "T1"]},
        ],
        [YES, YES],
        starting_truth="T1",
    )
    assert result.agreed and result.truths == ("T7", "T1")
    assert all("rearrangement" in problem for problem in retries(record))
    assert len(retries(record)) == 2


def test_a_new_ordering_after_a_no_may_add_truths_but_must_change_something(project, record):
    result, state = agreed_after(
        project,
        record,
        [
            SELECTED,
            {"truths": ["T1", "T7"], "thesis": THESIS},
            {"truths": ["T7", "T1"]},
            {"truths": ["T7", "T1"]},  # the same again: refused
            {"truths": ["T7", "T3"]},  # drops the starting truth: refused
            {"truths": ["T7", "T1", "T3"]},
        ],
        [YES, NO, YES],
        starting_truth="T1",
    )
    assert result.agreed and result.truths == ("T7", "T1", "T3")
    assert result.thesis == THESIS  # the thesis did not change (NG-5)
    problems = retries(record)
    assert "same order" in problems[0] and "starting truth T1" in problems[1]


def test_case_a_must_change_the_selection_and_case_b_must_change_something(project, record):
    result, _ = agreed_after(
        project,
        record,
        [
            SELECTED,
            {"truths": ["T1", "T7"], "thesis": THESIS},
            {"case": "a", "reason": "More truths.", "truths": ["T7", "T1"], "thesis": THESIS},
            {"case": "b", "reason": "Reworded.", "truths": ["T1", "T7"], "thesis": THESIS},
            {"case": "b", "reason": "Reworded.", "truths": ["T1", "T7"], "thesis": "Better."},
            {"truths": ["T7", "T1"]},
        ],
        [NO, YES, YES],
        starting_truth="T1",
    )
    assert result.agreed and result.thesis == "Better."
    problems = retries(record)
    assert "case (a) changes the selected truths" in problems[0]
    assert "case (b)" in problems[1]


def test_a_selection_may_not_change_what_was_fixed_and_must_give_reasons_for_choices(
    project, record
):
    state = RunState(project, PersuasiveParameters())
    fixed = fixed_choices(project, benefit="B2")
    writer = FakeWriterRole(
        [
            {
                "benefit": "B1",
                "benefit_reason": "",
                "persona": "weekend-searer",
                "persona_reason": "He wants a crust.",
                "promise": PROMISE,
            },
            {
                "benefit": "B2",
                "benefit_reason": "",
                "persona": "weekend-searer",
                "persona_reason": "",
                "promise": PROMISE,
            },
            {
                "benefit": "B2",
                "benefit_reason": "",
                "persona": "nobody",
                "persona_reason": "A guess.",
                "promise": PROMISE,
            },
            {
                "benefit": "",
                "benefit_reason": "ignored",
                "persona": "weekend-searer",
                "persona_reason": "He wants a crust.",
                "promise": PROMISE,
            },
        ],
        record=record,
        retries=3,
    )
    selection, seq = setup_selection(state, writer, record, fixed=fixed)
    assert selection == Selection(
        "B2", "weekend-searer", PROMISE, persona_reason="He wants a crust."
    )
    assert state.selection == selection
    problems = retries(record)
    assert "fixed for this run as B2" in problems[0]
    assert "persona_reason" in problems[1]
    assert "nobody" in problems[2]
    assert entries(record)[-1].seq == seq and entries(record)[-1].kind is EntryKind.SELECTION
    # The Writer saw every benefit, every soul document and the truths, and what was fixed.
    payload = writer.asked[0][2]
    assert [b["id"] for b in payload["benefits"]] == ["B1", "B2", "B3"]
    assert {p["id"] for p in payload["personas"]} == {"induction-cook", "weekend-searer"}
    assert all(p["soul_document"] for p in payload["personas"])
    assert len(payload["truths"]) == 25
    assert payload["fixed"] == {"benefit": "B2", "persona": None}


# ---------------------------------------------------------------------- the edges


def test_fixed_choices_take_the_run_s_values_over_the_project_s_defaults():
    project = ProjectContent(defaults=Defaults(persona="p", benefit="b1", length=6))
    assert fixed_choices(project) == Defaults(persona="p", benefit="b1", length=6)
    assert fixed_choices(project, benefit="b2", starting_truth="t1") == Defaults(
        persona="p", benefit="b2", starting_truth="t1", length=6
    )


def test_a_fixed_length_sizes_the_first_selection(project, record):
    state = RunState(project, PersuasiveParameters())
    fixed = fixed_choices(project, benefit="B1", persona="induction-cook", length=12)
    reader = FakeReader([YES, YES], soul_document=soul(project, "induction-cook"), record=record)
    writer = scripted_writer(record)
    setup_and_negotiate(
        state, lambda _soul: reader, writer, record, rng=random.Random(), fixed=fixed
    )
    # round(12 * 0.6 - 0.4) = round(6.8) = 7
    proposal = next(asked for asked in writer.asked if asked[0] == "proposal")
    assert proposal[2]["size"] == 7


def test_values_that_do_not_fit_are_refused_before_any_request(project, record):
    state = RunState(project, PersuasiveParameters())
    writer = scripted_writer(record)
    with pytest.raises(ValueError, match="not in the project"):
        setup_selection(state, writer, record, fixed=Defaults(benefit="B9"))
    with pytest.raises(ValueError, match="not in the project"):
        setup_selection(state, writer, record, fixed=Defaults(starting_truth="T99"))
    with pytest.raises(ValueError, match="after setup"):
        negotiate(state, FakeReader(record=record), writer, record, rng=random.Random())
    assert writer.asked == []

    setup_selection(state, writer, record, fixed=Defaults(benefit="B1", persona="induction-cook"))
    wrong = FakeReader(soul_document=soul(project, "weekend-searer"), record=record)
    with pytest.raises(ValueError, match="chosen persona induction-cook"):
        negotiate(state, wrong, writer, record, rng=random.Random())
    with pytest.raises(ValueError, match="already made"):
        setup_selection(state, writer, record)


def test_the_prompt_files_exist_and_ask_for_json():
    for name in NEGOTIATION_PROMPT_FILES:
        text = load_prompt(name)
        assert text.strip().endswith("Reply with JSON only."), name
