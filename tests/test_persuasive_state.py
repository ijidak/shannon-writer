"""Tests for the state of a persuasive run (specification, Section 4): the worked example of
Section 9.2 one consultation at a time, every refusal, the invariants, the article as Markdown,
and replay from a record."""

import json
from datetime import UTC, datetime, timedelta

import pytest

from shannon_writer.core import (
    ILLUSTRATIVE_SCALE,
    KeyPoint,
    Metric,
    Outline,
    OutlineSection,
    ParagraphKind,
)
from shannon_writer.core.segmenter import MarkdownSegmenter
from shannon_writer.persuasive import (
    CONCLUSION,
    TITLE,
    Actor,
    EntryKind,
    Gap,
    GapSource,
    NegotiationCase,
    NegotiationDecision,
    NewPart,
    Ordering,
    OutlineChangeKind,
    PartOrigin,
    Pause,
    PauseChoice,
    Phase,
    Proposal,
    ReaderQuestion,
    ReaderRequest,
    ReaderVerdict,
    RecordWriter,
    ReplayError,
    Rewrite,
    RewriteCause,
    Ruling,
    RulingKind,
    RunState,
    Segment,
    Selection,
    StateError,
    TruthText,
    WrittenSegment,
    check_invariants,
    read_record,
    render_article,
    replay,
)
from shannon_writer.persuasive.parameters import PersuasiveParameters
from shannon_writer.persuasive.record import Entry
from shannon_writer.projects.model import Benefit, Persona, ProjectContent, Truth

# ---------------------------------------------------------------------- the worked example
# Section 9.2 of the specification: made up, about a cast-iron pan. t6 is a truth the run never
# uses.

SOUL = "# Home cook\n\nHas thrown away two nonstick pans, cooks on induction, distrusts upkeep."
PROJECT = ProjectContent(
    name="Cast-iron pans",
    truths=(
        Truth("t1", "A cast-iron pan is one piece of metal with no coating to wear off."),
        Truth("t2", "Seasoning is oil baked onto the iron and can be redone at home in an hour."),
        Truth("t3", "Surface rust can be scrubbed off and the pan seasoned again."),
        Truth("t4", "Cast iron works on gas, electric and induction hobs and in the oven."),
        Truth("t5", "The maker guarantees the pan for life against cracking.", "Guarantee card"),
        Truth("t6", "The pan weighs two kilograms."),
        Truth("t7", "A nonstick coating wears with use and cannot be renewed at home."),
    ),
    benefits=(
        Benefit("b1", "Stop replacing frying pans."),
        Benefit("b2", "Cook without any fat."),
    ),
    personas=(Persona("home-cook", "Home cook", SOUL), Persona("chef", "Chef", "# Chef\n\nBusy.")),
)
PROMISE = "Buy one frying pan and never replace it."
THESIS = (
    "A cast-iron pan is the last frying pan you need to buy, because nothing on it can wear out "
    "that you cannot restore yourself."
)
SELECTION = Selection("b1", "home-cook", PROMISE, benefit_reason="She is tired of replacing pans.")
AGREED = ("t7", "t1", "t2", "t3", "t5")  # so p1 = t7, p2 = t1, p3 = t2, p4 = t3, p5 = t5

YES = ReaderVerdict.yes()
NO = ReaderVerdict.no("I have heard that cast iron rusts.")


def text_of(part: str) -> str:
    return f"A paragraph written from {part}."


def new_state(**limits) -> RunState:
    return RunState(PROJECT, PersuasiveParameters(**limits))


def negotiate(state: RunState) -> None:
    """The negotiation of the worked example: one start, a no, case (a), then two yeses."""
    state.select(SELECTION)
    state.begin_start("t1")
    state.propose(Proposal("t1", ("t1", "t7", "t2", "t5"), THESIS))
    state.thesis_answer(NO)
    state.decide(
        NegotiationDecision(
            NegotiationCase.REVISE, "t3 answers rust.", ("t1", "t7", "t2", "t5", "t3"), THESIS
        )
    )
    state.thesis_answer(YES)
    state.order(Ordering(AGREED))
    state.truths_answer(YES)


def agreed(truths=AGREED, **limits) -> RunState:
    """A state at agreement on ``truths``, by the shortest way."""
    state = new_state(**limits)
    state.select(SELECTION)
    state.begin_start(truths[0])
    state.propose(Proposal(truths[0], truths, THESIS))
    state.thesis_answer(YES)
    state.order(Ordering(truths))
    state.truths_answer(YES)
    return state


def writing(truths=AGREED, **limits) -> RunState:
    """A state in the writing loop: the outline is set and the title written."""
    state = agreed(truths, **limits)
    state.start_outline()
    state.write_title(Segment(TITLE, PROMISE))
    return state


def write_next(state: RunState, truths=None, **fields) -> None:
    """Write the first planned part, from its own truths unless others are given."""
    part = state.next_part
    state.write_segment(
        Segment(part.id, text_of(part.id), truths or part.truths, heading=part.heading, **fields)
    )


def ask(state: RunState, text: str, kind: RulingKind, **needs) -> object:
    """One consultation with a question: log it and apply a ruling of ``kind`` on it."""
    question = state.log_question(text)
    return state.apply_ruling(Ruling(kind, f"The reason for {kind.value}.", question.id, **needs))


def no_question(state: RunState) -> None:
    state.apply_ruling(Ruling.none())


def write_all(state: RunState) -> None:
    """Write every planned part, each after a consultation with no question."""
    while state.planned:
        if state.consulting:
            no_question(state)
        write_next(state)
    if state.consulting:
        no_question(state)


def concluded(**limits) -> RunState:
    state = writing(("t1", "t2", "t5"), **limits)
    write_all(state)
    state.add_conclusion(Segment(CONCLUSION, "In short, buy it.", ("t1", "t2")))
    return state


def ids(parts) -> list[str]:
    return [part.id for part in parts]


def refused(rule: str, operation, *args, **kwargs) -> StateError:
    """``operation`` raises a StateError that names ``rule``."""
    with pytest.raises(StateError) as caught:
        operation(*args, **kwargs)
    assert caught.value.rule == rule, str(caught.value)
    assert str(caught.value).startswith(f"{rule}: ")
    return caught.value


# Table 13, one row per consultation: the Reader's question, the ruling, what the ruling needs,
# the outline after the ruling, the count of accepted questions, and the part written next.
TABLE_13 = [
    (
        "Isn't cast iron a lot of work?",
        RulingKind.PLANNED,
        {"part": "p3"},
        ["p3", "p1", "p2", "p4", "p5"],
        0,
        "p3",
    ),
    (
        "What if it rusts?",
        RulingKind.PLANNED,
        {"part": "p4"},
        ["p3", "p4", "p1", "p2", "p5"],
        0,
        "p4",
    ),
    (
        "Will it work on my induction hob?",
        RulingKind.ACCEPT,
        {"new_parts": (NewPart(("t4",)),)},
        ["p3", "p4", "p6", "p1", "p2", "p5"],
        1,
        "p6",
    ),
    (
        "Who founded the company?",
        RulingKind.REJECT,
        {},
        ["p3", "p4", "p6", "p1", "p2", "p5"],
        1,
        "p1",
    ),
    (
        "Can I cook tomato sauce in it?",
        RulingKind.GAP,
        {},
        ["p3", "p4", "p6", "p1", "p2", "p5"],
        1,
        "p2",
    ),
    (
        "Isn't it a lot of work to keep up?",
        RulingKind.STRENGTHEN,
        {"earlier": "q1"},
        ["p3", "p4", "p6", "p1", "p2", "p5"],
        1,
        "p5",
    ),
    (None, RulingKind.NONE, {}, ["p3", "p4", "p6", "p1", "p2", "p5"], 1, None),
]
STRENGTHENED = "Seasoning takes an hour, once or twice a year; day to day you wipe the pan dry."


def test_worked_example_negotiation_ends_in_the_agreement_of_section_9_2():
    state = new_state()
    assert state.phase is Phase.SETUP
    state.select(SELECTION)
    assert state.untried == ("t1", "t2", "t3", "t4", "t5", "t6", "t7")
    assert state.begin_start("t1") == 1
    assert (state.phase, state.tried, state.starting_truth) == (
        Phase.THESIS_NEGOTIATION,
        ("t1",),
        "t1",
    )
    state.propose(Proposal("t1", ("t1", "t7", "t2", "t5"), THESIS))
    state.thesis_answer(NO)
    assert state.rounds == 1
    state.decide(
        NegotiationDecision(
            NegotiationCase.REVISE, "t3 answers rust.", ("t1", "t7", "t2", "t5", "t3"), THESIS
        )
    )
    assert state.selected == ("t1", "t7", "t2", "t5", "t3")
    state.thesis_answer(YES)
    assert (state.phase, state.rounds) == (Phase.TRUTH_NEGOTIATION, 0)
    state.order(Ordering(AGREED))
    agreement = state.truths_answer(YES)

    # One start, three negotiation requests, n0 = 5.
    assert agreement is state.agreement
    assert agreement.to_dict() == {"start": 1, "thesis": THESIS, "truths": list(AGREED)}
    assert (state.starts, state.rounds, state.phase) == (1, 1, Phase.WRITING)
    assert not state.can_start


def test_worked_example_writing_loop_row_by_row():
    state = new_state()
    negotiate(state)

    change = state.start_outline()
    # NG-8: one proof step per agreed truth, in the agreed order.
    assert change.change is OutlineChangeKind.START
    assert [(p.id, p.origin, p.truths, p.question) for p in state.outline] == [
        (f"p{n}", PartOrigin.PROOF, (truth,), None) for n, truth in enumerate(AGREED, start=1)
    ]
    assert (state.pointer, state.accepted) == (0, 0)
    state.write_title(Segment(TITLE, PROMISE))

    for k, (asked, kind, needs, outline, accepted, next_part) in enumerate(TABLE_13):
        written_before = ids(state.written)
        if asked is None:
            effect = state.apply_ruling(Ruling.none())
        else:
            question = state.log_question(asked)
            assert (question.id, question.asked_after) == (f"q{k + 1}", k)
            effect = state.apply_ruling(Ruling(kind, "The reason.", question.id, **needs))

        # After the ruling: the outline of the row, the same written parts, the same pointer.
        assert ids(state.outline) == outline, f"row {k}"
        assert ids(state.written) == written_before == outline[:k]
        assert (state.pointer, state.accepted, state.consultations) == (k, accepted, k + 1)
        assert state.next_part is None if next_part is None else state.next_part.id == next_part
        assert check_invariants(state) == ()

        if kind is RulingKind.STRENGTHEN:
            # The t2 segment, which answered question 1, is rewritten in its place.
            assert effect.rewrite == ("p3",) == state.strengthen_owed
            state.strengthen_segment(Rewrite("p3", STRENGTHENED, ("t2",), RewriteCause.STRENGTHEN))
            assert state.body[0].text == STRENGTHENED
            assert ids(state.outline) == outline and state.pointer == k
        if next_part is not None:
            write_next(state)
            assert (state.pointer, ids(state.written)) == (k + 1, outline[: k + 1])
            assert check_invariants(state) == ()

    # x = 1, n = n0 + x = 6 body segments after n + 1 = 7 consultations.
    assert (state.accepted, len(state.body), state.consultations) == (1, 6, 7)
    assert [s.truths for s in state.body] == [("t2",), ("t3",), ("t4",), ("t7",), ("t1",), ("t5",)]
    # Three segments answer the question asked just before them; three carry proof steps.
    assert [(s.part, s.origin, s.answers) for s in state.body] == [
        ("p3", PartOrigin.PROOF, ("q1",)),
        ("p4", PartOrigin.PROOF, ("q2",)),
        ("p6", PartOrigin.ANSWER, ("q3",)),
        ("p1", PartOrigin.PROOF, ()),
        ("p2", PartOrigin.PROOF, ()),
        ("p5", PartOrigin.PROOF, ()),
    ]
    assert state.part("p6").to_dict() == {
        "id": "p6",
        "origin": "answer",
        "truths": ["t4"],
        "question": "q3",
        "heading": None,
    }
    # The question log: six questions, each with its ruling; question 6 names question 1.
    assert [(q.id, q.kind, q.asked_after) for q in state.questions] == [
        ("q1", RulingKind.PLANNED, 0),
        ("q2", RulingKind.PLANNED, 1),
        ("q3", RulingKind.ACCEPT, 2),
        ("q4", RulingKind.REJECT, 3),
        ("q5", RulingKind.GAP, 4),
        ("q6", RulingKind.STRENGTHEN, 5),
    ]
    assert state.question("q6").earlier == "q1" and state.question("q1").strengthened
    assert state.gaps == (Gap(GapSource.RULING, "Can I cook tomato sauce in it?", "q5"),)

    # The ending: the conclusion rests on t1, t2 and t5, all used in the body (EN-3).
    state.add_conclusion(Segment(CONCLUSION, "Buy the pan once.", ("t1", "t2", "t5")))
    assert state.phase is Phase.ENDING
    state.draft_verdict(YES)
    assert state.revisions == 0
    state.hand_over()
    assert state.phase is Phase.HANDED_OVER
    assert check_invariants(state) == ()


# ---------------------------------------------------------------------- setup and negotiation


def test_selection_must_name_a_benefit_and_a_persona_of_the_project():
    state = new_state()
    refused("PI-1", state.select, Selection("b9", "home-cook", PROMISE))
    refused("PI-1", state.select, Selection("b1", "nobody", PROMISE))
    state.select(SELECTION)
    assert state.promise == PROMISE
    refused("PI-3", state.select, SELECTION)


def test_a_start_needs_a_selection_an_existing_truth_and_one_not_tried():
    state = new_state()
    refused("PI-3", state.begin_start, "t1")
    state.select(SELECTION)
    refused("PI-1", state.begin_start, "t99")
    state.begin_start("t1")
    # NG-6: the start is still negotiating.
    refused("NG-6", state.begin_start, "t2")
    state.propose(Proposal("t1", ("t1", "t2", "t3"), THESIS))
    state.thesis_answer(NO)
    state.decide(NegotiationDecision(NegotiationCase.ABANDON, "No truth speaks to it."))
    assert state.start_over and state.can_start
    # NG-1: a truth already tried is not drawn again.
    refused("NG-1", state.begin_start, "t1")
    assert state.begin_start("t2") == 2
    assert state.tried == ("t1", "t2") and state.untried == ("t3", "t4", "t5", "t6", "t7")


def test_a_proposal_must_contain_the_starting_truth_that_was_drawn():
    state = new_state()
    state.select(SELECTION)
    refused("PI-3", state.propose, Proposal("t1", ("t1", "t2"), THESIS))
    state.begin_start("t1")
    # The proposal is built around another truth, so S does not contain t*.
    refused("PI-1", state.propose, Proposal("t2", ("t2", "t3"), THESIS))
    # S contains t*, but the proposal names another starting truth.
    refused("PI-1", state.propose, Proposal("t2", ("t1", "t2"), THESIS))
    # A truth that does not exist.
    refused("PI-1", state.propose, Proposal("t1", ("t1", "t99"), THESIS))
    state.propose(Proposal("t1", ("t1", "t2"), THESIS))
    refused("PI-3", state.propose, Proposal("t1", ("t1", "t2"), THESIS))


def test_a_revised_selection_must_still_contain_the_starting_truth():
    state = new_state()
    state.select(SELECTION)
    state.begin_start("t1")
    state.propose(Proposal("t1", ("t1", "t2"), THESIS))
    refused("PI-3", state.decide, NegotiationDecision(NegotiationCase.ABANDON, "Too early."))
    state.thesis_answer(NO)
    revise = NegotiationCase.REVISE
    refused("PI-1", state.decide, NegotiationDecision(revise, "r", ("t2", "t3"), THESIS))
    refused("PI-1", state.decide, NegotiationDecision(revise, "r", ("t1", "t99"), THESIS))
    state.decide(NegotiationDecision(NegotiationCase.REWORD, "r", ("t1", "t3"), "Reworded."))
    assert (state.selected, state.thesis) == (("t1", "t3"), "Reworded.")


def test_the_first_ordering_must_be_a_rearrangement_of_the_selected_truths():
    state = new_state()
    state.select(SELECTION)
    state.begin_start("t1")
    state.propose(Proposal("t1", ("t1", "t2", "t3"), THESIS))
    refused("PI-3", state.order, Ordering(("t1", "t2", "t3")))
    state.thesis_answer(YES)
    refused("PI-1", state.order, Ordering(("t1", "t2")))  # one missing
    refused("PI-1", state.order, Ordering(("t1", "t2", "t3", "t4")))  # one added
    refused("PI-1", state.order, Ordering(("t1", "t2", "t7")))  # one replaced
    state.order(Ordering(("t3", "t1", "t2")))
    assert state.selected == ("t3", "t1", "t2")

    # After a no to the truths the Writer may add, replace or reorder (NG-5), but the starting
    # truth stays and every truth must exist.
    state.truths_answer(ReaderVerdict.no("The second step does not follow."))
    refused("PI-1", state.order, Ordering(("t3", "t2", "t4")))
    refused("PI-1", state.order, Ordering(("t1", "t99")))
    state.order(Ordering(("t1", "t4", "t2")))
    assert state.truths_answer(YES).truths == ("t1", "t4", "t2")
    assert state.thesis == THESIS  # the thesis does not change in the truth negotiation


def test_each_negotiation_ends_after_max_rounds_and_the_start_is_abandoned():
    state = new_state(max_rounds=2)
    state.select(SELECTION)
    state.begin_start("t1")
    state.propose(Proposal("t1", ("t1", "t2"), THESIS))
    state.thesis_answer(NO)
    state.decide(NegotiationDecision(NegotiationCase.REVISE, "r", ("t1", "t3"), THESIS))
    assert not state.start_over
    state.thesis_answer(NO)
    assert state.start_over
    # The Writer may still record its decision, but there is no third round.
    state.decide(NegotiationDecision(NegotiationCase.REVISE, "r", ("t1", "t4"), THESIS))
    refused("NG-6", state.thesis_answer, YES)

    # The truth negotiation has its own two rounds.
    state.begin_start("t2")
    state.propose(Proposal("t2", ("t2", "t3"), THESIS))
    state.thesis_answer(NO)
    state.decide(NegotiationDecision(NegotiationCase.REVISE, "r", ("t2", "t4"), THESIS))
    state.thesis_answer(YES)
    state.order(Ordering(("t4", "t2")))
    state.truths_answer(NO)
    state.order(Ordering(("t2", "t4")))
    state.truths_answer(NO)
    assert state.start_over and state.agreement is None
    state.order(Ordering(("t2", "t4", "t5")))
    refused("NG-6", state.truths_answer, YES)
    refused("NG-8", state.start_outline)


def test_at_most_max_starts_are_made():
    state = new_state(max_starts=2, max_rounds=1)
    state.select(SELECTION)
    for truth in ("t1", "t2"):
        state.begin_start(truth)
        state.propose(Proposal(truth, (truth, "t5"), THESIS))
        state.thesis_answer(NO)
    assert state.start_over and not state.can_start
    refused("NG-7", state.begin_start, "t3")


def test_no_start_is_left_when_every_truth_was_tried():
    project = ProjectContent(
        truths=PROJECT.truths[:1], benefits=PROJECT.benefits, personas=PROJECT.personas
    )
    state = RunState(project, PersuasiveParameters(max_rounds=1))
    state.select(SELECTION)
    state.begin_start("t1")
    state.propose(Proposal("t1", ("t1",), THESIS))
    state.thesis_answer(NO)
    assert state.start_over and state.untried == () and not state.can_start


def test_nothing_is_negotiated_after_agreement_and_nothing_written_before_it():
    state = new_state()
    state.select(SELECTION)
    refused("NG-8", state.start_outline)
    refused("NG-8", state.write_title, Segment(TITLE, PROMISE))
    refused("NG-8", state.write_segment, Segment("p1", "Text.", ("t1",)))
    refused("NG-8", state.log_question, "Why?")

    state = agreed()
    refused("NG-8", state.begin_start, "t2")
    refused("NG-8", state.order, Ordering(AGREED))
    refused("NG-8", state.truths_answer, YES)
    refused("NG-8", state.write_title, Segment(TITLE, PROMISE))  # the outline is not set yet
    state.start_outline()
    refused("NG-8", state.start_outline)


def test_parameters_out_of_range_are_refused_when_the_state_is_built():
    with pytest.raises(ValueError, match="max_rounds"):
        RunState(PROJECT, PersuasiveParameters(max_rounds=0))


# ---------------------------------------------------------------------- writing a segment


def test_the_title_is_written_once_before_any_segment():
    state = agreed()
    state.start_outline()
    refused("WL-1", state.write_segment, Segment("p1", "Text.", ("t7",)))
    refused("WL-2", state.log_question, "Why?")
    refused("WL-1", state.add_conclusion, Segment(CONCLUSION, "Text.", ("t7",)))
    refused("WL-1", state.write_title, Segment("p1", "Text.", ("t7",)))
    refused("WL-7", state.write_title, Segment(TITLE, "A title\nover two lines"))
    refused("WL-7", state.write_title, Segment(TITLE, "# A title"))
    state.write_title(Segment(TITLE, PROMISE))
    assert state.title == PROMISE
    refused("EN-5", state.write_title, Segment(TITLE, "Another title"))


def test_a_segment_is_written_from_the_first_planned_part_only():
    state = writing()
    no_question(state)
    refused("WL-3", state.write_segment, Segment("p2", "Text.", ("t1",)))  # planned, not first
    refused("PI-1", state.write_segment, Segment("p9", "Text.", ("t1",)))  # does not exist
    refused("WL-3", state.write_segment, Segment(TITLE, "A title"))
    refused("WL-3", state.write_segment, Segment(CONCLUSION, "Text.", ("t1",)))
    written = state.write_segment(Segment("p1", "Text.", ("t7",)))
    assert (written.part, written.origin, written.answers) == ("p1", PartOrigin.PROOF, ())
    assert (state.pointer, ids(state.written), ids(state.planned)) == (
        1,
        ["p1"],
        ["p2", "p3", "p4", "p5"],
    )
    no_question(state)
    refused("WL-3", state.write_segment, Segment("p1", "Again.", ("t7",)))  # already written


def test_a_segment_rests_on_truths_that_exist():
    state = writing()
    no_question(state)
    refused("PI-1", state.write_segment, Segment("p1", "Text.", ("t7", "t99")))
    # WL-5: the truths may come from anywhere in the project, not only from the agreed set.
    state.write_segment(Segment("p1", "Text.", ("t7", "t6")))
    assert state.body[0].truths == ("t7", "t6")
    assert state.used_truths == ("t7", "t6")


@pytest.mark.parametrize(
    ("text", "rule"),
    [
        ("One paragraph.\n\nAnd another.", "WL-3"),
        ("One paragraph.\n   \nAnd another.", "WL-3"),
        ("## A heading\nThen the paragraph.", "WL-7"),
        ("A paragraph.\n# A heading inside", "WL-7"),
        ("- A list item first.\n- And another.", "WL-3"),
        ("1. A numbered item first.", "WL-3"),
    ],
)
def test_a_segment_is_exactly_one_paragraph(text, rule):
    state = writing()
    no_question(state)
    refused(rule, state.write_segment, Segment("p1", text, ("t7",)))
    assert state.pointer == 0


def test_a_paragraph_may_wrap_over_lines_and_hold_a_list_after_its_first_line():
    state = writing()
    no_question(state)
    text = "A paragraph wrapped\nover two lines, with:\n- one item\n- another #1 item"
    state.write_segment(Segment("p1", text, ("t7",)))
    assert state.body[0].text == text


def test_a_heading_is_written_with_its_part_and_only_with_it():
    state = writing(answers_per_question=2)
    new = (NewPart(("t4",), heading="On any hob"), NewPart(("t6",)))
    ask(state, "Will it work on induction?", RulingKind.ACCEPT, new_parts=new)
    assert [(p.id, p.heading) for p in state.planned[:2]] == [("p6", "On any hob"), ("p7", None)]
    # p6 has a heading: the segment must carry one, on one line, without its mark.
    refused("WL-7", state.write_segment, Segment("p6", "Text.", ("t4",)))
    refused("WL-7", state.write_segment, Segment("p6", "Text.", ("t4",), heading="## On any hob"))
    refused("WL-7", state.write_segment, Segment("p6", "Text.", ("t4",), heading="Two\nlines"))
    state.write_segment(Segment("p6", "Text.", ("t4",), heading="On every hob"))
    assert state.body[0].heading == "On every hob"
    # p7 has none: the segment must not bring one.
    no_question(state)
    refused("WL-7", state.write_segment, Segment("p7", "Text.", ("t6",), heading="Weight"))
    state.write_segment(Segment("p7", "Text.", ("t6",)))


def test_while_consulting_each_segment_follows_one_consultation():
    state = writing()
    # WL-2: no segment before the consultation after the title.
    refused("WL-2", state.write_segment, Segment("p1", "Text.", ("t7",)))
    question = state.log_question("Why?")
    assert state.open_question == question
    # The question has no ruling yet.
    refused("RU-1", state.write_segment, Segment("p1", "Text.", ("t7",)))
    refused("RU-1", state.log_question, "And why?")
    refused("RU-1", state.apply_ruling, Ruling.none())
    state.apply_ruling(Ruling(RulingKind.REJECT, "Beside the point.", "q1"))
    assert state.open_question is None
    # One consultation per text: not a second on the same one.
    refused("WL-2", state.log_question, "And why?")
    refused("WL-2", state.apply_ruling, Ruling.none())
    write_next(state)
    refused("WL-2", state.write_segment, Segment("p2", "Text.", ("t1",)))


def test_the_reader_s_none_is_not_logged_as_a_question():
    state = writing()
    refused("RU-1", state.log_question, ReaderQuestion(None))
    refused("PI-1", state.log_question, "   ")
    assert state.log_question(ReaderQuestion("Why?")).text == "Why?"


# ---------------------------------------------------------------------- the rulings


def test_none_repeat_and_reject_change_nothing():
    state = writing()
    ask(state, "Is it heavy?", RulingKind.REJECT)
    write_next(state)
    before = (state.outline, state.pointer, state.body, state.gaps, state.accepted)

    effect = state.apply_ruling(Ruling.none())
    assert (effect.outline_change, effect.gap, effect.rewrite, effect.pause_due) == (
        None,
        None,
        (),
        False,
    )
    assert before == (state.outline, state.pointer, state.body, state.gaps, state.accepted)
    write_next(state)

    before = (state.outline, state.pointer, state.body, state.gaps, state.accepted)
    effect = ask(state, "Is it heavy, though?", RulingKind.REPEAT, earlier="q1")
    assert effect.outline_change is None and effect.rewrite == ()
    assert before == (state.outline, state.pointer, state.body, state.gaps, state.accepted)
    assert state.question("q2").earlier == "q1"
    write_next(state)

    before = (state.outline, state.pointer, state.body, state.gaps, state.accepted)
    effect = ask(state, "Who founded the company?", RulingKind.REJECT)
    assert effect.outline_change is None
    assert before == (state.outline, state.pointer, state.body, state.gaps, state.accepted)
    assert state.consultations == 4


def test_a_ruling_must_name_the_question_that_waits_for_one():
    state = writing()
    refused("PI-1", state.apply_ruling, Ruling(RulingKind.REJECT, "r", "q1"))  # none asked yet
    state.log_question("Why?")
    refused("PI-1", state.apply_ruling, Ruling(RulingKind.REJECT, "r", "q7"))
    state.apply_ruling(Ruling(RulingKind.REJECT, "r", "q1"))
    # RU-1: exactly one ruling per question.
    refused("RU-1", state.apply_ruling, Ruling(RulingKind.GAP, "r", "q1"))
    write_next(state)
    state.log_question("And?")
    refused("RU-1", state.apply_ruling, Ruling(RulingKind.REJECT, "r", "q1"))
    assert state.open_question.id == "q2"


def test_planned_moves_a_planned_part_to_directly_after_the_pointer():
    state = writing()
    no_question(state)
    write_next(state)  # p1 is written
    effect = ask(state, "Does the maker stand behind it?", RulingKind.PLANNED, part="p5")
    assert ids(state.outline) == ["p1", "p5", "p2", "p3", "p4"]
    assert state.pointer == 1 and state.accepted == 0  # adds no part, not counted in x
    change = effect.outline_change
    assert (change.change, change.parts, change.pointer) == (OutlineChangeKind.MOVE, ("p5",), 1)
    assert ids(change.outline) == ["p1", "p5", "p2", "p3", "p4"]
    assert state.answer_parts("q1") == ("p5",)
    write_next(state)
    assert state.body[1].part == "p5" and state.body[1].answers == ("q1",)

    # Naming the part that is already next moves nothing, and is still a planned ruling.
    effect = ask(state, "Why is nonstick worse?", RulingKind.PLANNED, part="p2")
    assert ids(state.outline) == ["p1", "p5", "p2", "p3", "p4"]
    assert effect.outline_change.parts == ("p2",)


def test_planned_must_name_a_part_that_exists_and_is_still_planned():
    state = writing()
    no_question(state)
    write_next(state)
    state.log_question("Why?")
    # PI-1: a planned that names a written part. Written parts never move (WL-4).
    error = refused("PI-1", state.apply_ruling, Ruling(RulingKind.PLANNED, "r", "q1", part="p1"))
    assert "WL-4" in str(error)
    refused("PI-1", state.apply_ruling, Ruling(RulingKind.PLANNED, "r", "q1", part="p9"))
    assert ids(state.outline) == ["p1", "p2", "p3", "p4", "p5"] and state.open_question.id == "q1"


def test_accept_adds_answer_parts_directly_after_the_pointer_and_counts_one():
    state = writing(answers_per_question=2)
    no_question(state)
    write_next(state)
    new = (NewPart(("t4",)), NewPart(("t4", "t6"), heading="On any hob"))
    effect = ask(state, "Will it work on induction?", RulingKind.ACCEPT, new_parts=new)
    assert ids(state.outline) == ["p1", "p6", "p7", "p2", "p3", "p4", "p5"]
    assert (state.pointer, state.accepted) == (1, 1)  # x rises by one, whatever the parts
    assert [(p.origin, p.truths, p.question, p.heading) for p in state.planned[:2]] == [
        (PartOrigin.ANSWER, ("t4",), "q1", None),
        (PartOrigin.ANSWER, ("t4", "t6"), "q1", "On any hob"),
    ]
    change = effect.outline_change
    assert (change.change, change.parts, change.pointer) == (OutlineChangeKind.ADD, ("p6", "p7"), 1)
    assert state.answer_parts("q1") == ("p6", "p7") == state._new_parts
    write_next(state)
    assert state.body[1].origin is PartOrigin.ANSWER and state.body[1].answers == ("q1",)

    # The next accept names its part p8: parts are numbered in order of creation.
    ask(state, "And in the oven?", RulingKind.ACCEPT, new_parts=(NewPart(("t4",)),))
    assert ids(state.outline) == ["p1", "p6", "p8", "p7", "p2", "p3", "p4", "p5"]
    assert state.accepted == 2


def test_accept_adds_at_most_answers_per_question_parts_from_truths_that_exist():
    state = writing()  # answers_per_question is 1
    state.log_question("Will it work on induction?")
    two = (NewPart(("t4",)), NewPart(("t6",)))
    refused("RU-6", state.apply_ruling, Ruling(RulingKind.ACCEPT, "r", "q1", new_parts=two))
    unknown = (NewPart(("t4", "t99")),)
    refused("PI-1", state.apply_ruling, Ruling(RulingKind.ACCEPT, "r", "q1", new_parts=unknown))
    assert ids(state.outline) == ["p1", "p2", "p3", "p4", "p5"] and state.accepted == 0
    # WL-5: an answer's truths may come from anywhere in the project, here t6.
    state.apply_ruling(Ruling(RulingKind.ACCEPT, "r", "q1", new_parts=(NewPart(("t6",)),)))
    assert state.next_part.truths == ("t6",)


def test_gap_records_the_question_and_changes_no_part():
    state = writing()
    effect = ask(state, "Can I cook tomato sauce in it?", RulingKind.GAP)
    gap = Gap(GapSource.RULING, "Can I cook tomato sauce in it?", "q1")
    assert effect.gap == gap and state.gaps == (gap,)
    assert gap.to_dict() == {
        "source": "ruling",
        "question": "q1",
        "text": "Can I cook tomato sauce in it?",
    }
    assert ids(state.outline) == ["p1", "p2", "p3", "p4", "p5"] and state.accepted == 0
    assert state.answer_parts("q1") == ()


def strengthen(part: str, text: str = "A better answer.", truths=("t7",)) -> Rewrite:
    return Rewrite(part, text, truths, RewriteCause.STRENGTHEN)


def test_strengthen_rewrites_the_answer_in_its_place_once():
    state = writing()
    ask(state, "Why is nonstick worse?", RulingKind.PLANNED, part="p1")
    write_next(state)
    no_question(state)
    write_next(state)
    outline, pointer = state.outline, state.pointer

    effect = ask(state, "But why is nonstick worse?", RulingKind.STRENGTHEN, earlier="q1")
    assert effect.rewrite == ("p1",) and effect.outline_change is None
    # The rewrite is owed before the run goes on.
    refused("RU-3", state.write_segment, Segment("p3", "Text.", ("t2",)))
    refused("RU-3", state.strengthen_segment, strengthen("p2"))  # p2 did not answer q1
    refused("RU-3", state.strengthen_segment, Rewrite("p1", "T.", ("t7",), RewriteCause.REVISION))
    refused("PI-1", state.strengthen_segment, strengthen("p1", truths=("t99",)))
    refused("WL-3", state.strengthen_segment, strengthen("p1", "One.\n\nTwo."))
    refused("WL-7", state.strengthen_segment, Rewrite("p1", "T.", ("t7",), "strengthen", "Head"))
    written = state.strengthen_segment(strengthen("p1", truths=("t7", "t1")))

    # In its place: the new text and the new truths, the same part, purpose, outline and pointer.
    assert state.body[0] == written
    assert (written.part, written.text, written.truths, written.answers) == (
        "p1",
        "A better answer.",
        ("t7", "t1"),
        ("q1",),
    )
    assert (state.outline, state.pointer, state.accepted) == (outline, pointer, 0)
    assert state.strengthen_owed == ()
    refused("RU-3", state.strengthen_segment, strengthen("p1"))  # none is owed now
    write_next(state)

    # RU-3: at most once to a question. A third asking is a repeat.
    state.log_question("Still, why is nonstick worse?")
    again = Ruling(RulingKind.STRENGTHEN, "r", "q3", earlier="q1")
    assert "strengthened before" in str(refused("RU-3", state.apply_ruling, again))
    state.apply_ruling(Ruling(RulingKind.REPEAT, "Already strengthened.", "q3", earlier="q1"))
    assert check_invariants(state) == ()


def test_strengthen_needs_an_earlier_question_that_was_answered():
    state = writing(answers_per_question=2)
    ask(state, "Who founded the company?", RulingKind.REJECT)  # q1: no answer
    write_next(state)
    ask(state, "Can I cook tomato sauce in it?", RulingKind.GAP)  # q2: no answer
    write_next(state)
    new = (NewPart(("t4",)), NewPart(("t6",)))
    ask(state, "Will it work on induction?", RulingKind.ACCEPT, new_parts=new)  # q3: p6, p7
    write_next(state)  # p6 is written; p7, the rest of the answer, is still planned

    state.log_question("So will it work on induction?")
    for earlier, why in (("q1", "ruled reject"), ("q2", "ruled gap"), ("q3", "not written yet")):
        ruling = Ruling(RulingKind.STRENGTHEN, "r", "q4", earlier=earlier)
        assert why in str(refused("RU-3", state.apply_ruling, ruling))
    refused("PI-1", state.apply_ruling, Ruling(RulingKind.STRENGTHEN, "r", "q4", earlier="q9"))
    refused("PI-1", state.apply_ruling, Ruling(RulingKind.REPEAT, "r", "q4", earlier="q9"))
    # Its answer is on its way, so the repeat stands (Table 7).
    state.apply_ruling(Ruling(RulingKind.REPEAT, "The answer is planned.", "q4", earlier="q3"))
    write_next(state)  # p7

    # Now the whole answer is written: the same question is strengthen, and either part of the
    # answer may be the one rewritten.
    effect = ask(state, "Will it really work?", RulingKind.STRENGTHEN, earlier="q3")
    assert effect.rewrite == ("p6", "p7")
    state.strengthen_segment(strengthen("p7", truths=("t6",)))
    assert state.body[3].text == "A better answer."


def test_repeat_is_refused_where_strengthen_applies():
    state = writing()
    ask(state, "Why is nonstick worse?", RulingKind.PLANNED, part="p1")
    write_next(state)
    state.log_question("But why is nonstick worse?")
    # Table 7 is tested in order (RU-1): the answer is written and was never strengthened.
    repeat = Ruling(RulingKind.REPEAT, "Asked before.", "q2", earlier="q1")
    assert "strengthen" in str(refused("RU-1", state.apply_ruling, repeat))
    state.apply_ruling(Ruling(RulingKind.STRENGTHEN, "Asked before.", "q2", earlier="q1"))


# ---------------------------------------------------------------------- reordering (WL-8)


def test_after_an_accept_the_planned_parts_that_follow_may_be_reordered():
    state = writing()
    no_question(state)
    write_next(state)
    refused("WL-8", state.reorder_planned, ["p5", "p4", "p3", "p2"], "A better order.")
    ask(state, "Will it work on induction?", RulingKind.ACCEPT, new_parts=(NewPart(("t4",)),))
    assert state.reorderable == ("p2", "p3", "p4", "p5")

    change = state.reorder_planned(["p5", "p2", "p4", "p3"], "The guarantee follows best.")
    assert ids(state.outline) == ["p1", "p6", "p5", "p2", "p4", "p3"] and state.pointer == 1
    assert change.to_dict() == {
        "change": "reorder",
        "parts": ["p1", "p6", "p5", "p2", "p4", "p3"],
        "outline": [part.to_dict() for part in state.outline],
        "pointer": 1,
        "reason": "The guarantee follows best.",
    }
    # The next segment is still the new answer part, and after it no reorder is allowed.
    write_next(state)
    assert state.body[1].part == "p6" and state.reorderable == ()
    refused("WL-8", state.reorder_planned, ["p2", "p5", "p4", "p3"], "Another order.")


def test_a_reorder_touches_only_the_planned_parts_after_the_new_part():
    state = writing()
    no_question(state)
    write_next(state)
    ask(state, "Will it work on induction?", RulingKind.ACCEPT, new_parts=(NewPart(("t4",)),))
    # WL-4: written parts are never reordered.
    refused("WL-4", state.reorder_planned, ["p1", "p2", "p3", "p4", "p5"], "r")
    # WL-8: the new part stays directly after the pointer.
    refused("WL-8", state.reorder_planned, ["p2", "p6", "p3", "p4", "p5"], "r")
    refused("PI-1", state.reorder_planned, ["p2", "p3", "p4", "p9"], "r")
    refused("WL-8", state.reorder_planned, ["p2", "p3", "p4"], "r")  # one left out
    refused("WL-8", state.reorder_planned, ["p2", "p3", "p4", "p4"], "r")  # one twice
    refused("WL-8", state.reorder_planned, ["p5", "p4", "p3", "p2"], " ")  # no reason
    with pytest.raises(TypeError, match="list of part identifiers"):
        state.reorder_planned("p5", "r")
    assert ids(state.outline) == ["p1", "p6", "p2", "p3", "p4", "p5"]


def test_no_reorder_after_a_ruling_that_is_not_an_accept():
    state = writing()
    ask(state, "Does the maker stand behind it?", RulingKind.PLANNED, part="p5")
    refused("WL-8", state.reorder_planned, ["p1", "p2", "p3", "p4"], "r")
    write_next(state)
    ask(state, "Will it work on induction?", RulingKind.ACCEPT, new_parts=(NewPart(("t4",)),))
    write_next(state)
    ask(state, "Who founded the company?", RulingKind.REJECT)
    refused("WL-8", state.reorder_planned, ["p4", "p3", "p2", "p1"], "r")


# ---------------------------------------------------------------------- the pause (WL-10, WL-11)


def accept(state: RunState, text: str = "Will it work on induction?") -> object:
    return ask(state, text, RulingKind.ACCEPT, new_parts=(NewPart(("t4",)),))


def test_the_run_pauses_each_time_accepted_questions_reach_a_multiple_of_pause_every():
    state = writing(pause_every=2)
    assert not accept(state).pause_due
    refused("WL-10", state.resolve_pause, Pause(1, attended=False))  # none is due
    write_next(state)
    effect = accept(state, "And in the oven?")
    assert effect.pause_due and state.pause_due and state.phase is Phase.PAUSED
    assert state.accepted == 2

    # Nothing goes on until the pause is answered.
    refused("WL-10", state.write_segment, Segment("p7", "Text.", ("t4",)))
    refused("WL-10", state.hand_over)
    refused("WL-10", state.resolve_pause, Pause(3, attended=True, choice="continue"))
    assert state.resolve_pause(Pause(2, attended=True, choice="continue")) is PauseChoice.CONTINUE
    assert state.phase is Phase.WRITING and state.consulting
    write_next(state)
    assert not accept(state, "And on gas?").pause_due
    write_next(state)
    assert accept(state, "And on electric?").pause_due  # x = 4, the next multiple


def test_wrap_up_stops_consulting_and_the_planned_parts_are_written():
    state = writing(("t1", "t2", "t5"), pause_every=1)
    accept(state)
    # An unattended run has nobody to choose: the outcome is wrap up.
    assert state.resolve_pause(Pause(1, attended=False)) is PauseChoice.WRAP_UP
    assert not state.consulting and state.phase is Phase.WRITING
    # WL-11: the Reader is not consulted again.
    refused("WL-11", state.log_question, "Why?")
    refused("WL-11", state.apply_ruling, Ruling.none())
    while state.planned:
        write_next(state)
    assert ids(state.written) == ["p4", "p1", "p2", "p3"]
    state.add_conclusion(Segment(CONCLUSION, "In short.", ("t1",)))


def test_stop_ends_the_run_at_once():
    state = writing(pause_every=1)
    accept(state)
    assert state.resolve_pause(Pause(1, attended=True, choice="stop")) is PauseChoice.STOP
    assert state.phase is Phase.STOPPED
    refused("WL-11", state.write_segment, Segment("p6", "Text.", ("t4",)))
    refused("WL-11", state.log_question, "Why?")
    refused("WL-11", state.hand_over)
    refused("WL-11", state.reorder_planned, ["p1", "p2", "p3", "p4", "p5"], "r")


def test_a_fault_stops_consulting_and_leaves_its_question_unruled():
    state = writing(("t1", "t2", "t5"))
    state.log_question("Why?")
    # The Writer failed to rule: the question stays unruled and the rest is written (Table 11).
    state.stop_consulting()
    refused("WL-11", state.apply_ruling, Ruling(RulingKind.REJECT, "r", "q1"))
    while state.planned:
        write_next(state)
    state.add_conclusion(Segment(CONCLUSION, "In short.", ("t1",)))
    assert state.questions[0].ruling is None and state.questions[0].kind is None
    refused("EN-5", state.stop_consulting)


# ---------------------------------------------------------------------- the ending


def test_the_conclusion_comes_last_after_the_loop_has_ended():
    state = writing(("t1", "t2", "t5"))
    conclusion = Segment(CONCLUSION, "In short, buy it.", ("t1",))
    refused("WL-9", state.add_conclusion, conclusion)  # planned parts remain
    refused("EN-2", state.add_conclusion, Segment("p1", "Text.", ("t1",)))
    while state.planned:
        no_question(state)
        write_next(state)
    # WL-9: the loop ends at a consultation that leaves the outline empty.
    refused("WL-2", state.add_conclusion, conclusion)
    state.log_question("Why?")
    refused("RU-1", state.add_conclusion, conclusion)
    state.apply_ruling(Ruling(RulingKind.REJECT, "r", "q1"))
    written = state.add_conclusion(conclusion)
    assert state.conclusion == written and written.origin is None and written.part == CONCLUSION
    assert state.segment(CONCLUSION) == written

    # After the conclusion no segment is added, and the loop's operations are over.
    refused("EN-5", state.add_conclusion, conclusion)
    refused("EN-5", state.write_segment, Segment("p4", "Text.", ("t1",)))
    refused("EN-5", state.log_question, "Why?")
    refused("EN-5", state.apply_ruling, Ruling.none())
    assert check_invariants(state) == ()


def test_no_segment_is_written_once_no_planned_part_remains():
    state = writing(("t1", "t2", "t5"))
    write_all(state)
    refused("WL-9", state.write_segment, Segment("p4", "Text.", ("t1",)))


def test_the_conclusion_rests_only_on_truths_a_body_segment_rests_on():
    state = writing(("t1", "t2", "t5"))
    write_all(state)
    assert state.used_truths == ("t1", "t2", "t5")
    # EN-3: t3 is a truth of the project, but no body segment rests on it.
    error = refused("EN-3", state.add_conclusion, Segment(CONCLUSION, "Text.", ("t1", "t3")))
    assert "t3" in str(error)
    refused("PI-1", state.add_conclusion, Segment(CONCLUSION, "Text.", ("t99",)))
    refused("WL-3", state.add_conclusion, Segment(CONCLUSION, "One.\n\nTwo.", ("t1",)))
    refused("WL-7", state.add_conclusion, Segment(CONCLUSION, "Text.", ("t1",), "# Mark"))
    state.add_conclusion(Segment(CONCLUSION, "Text.", ("t5", "t1"), heading="What to do"))
    assert state.conclusion.heading == "What to do"


def revision(part: str, text: str = "Rewritten.", truths=("t1",), heading=None) -> Rewrite:
    return Rewrite(part, text, truths, RewriteCause.REVISION, heading)


def test_a_revision_pass_follows_a_no_and_rewrites_segments_in_place():
    state = concluded()
    refused("EN-5", state.begin_revision)  # no verdict yet
    refused("EN-5", state.revise_segment, revision("p1"))
    state.draft_verdict(ReaderVerdict.no("The middle did not convince me."))
    refused("EN-5", state.draft_verdict, YES)  # asked again only after a pass
    refused("EN-5", state.revise_segment, revision("p1"))  # the pass has not begun
    assert state.begin_revision() == 1
    assert state.phase is Phase.REVISING and state.revising
    refused("EN-5", state.begin_revision)  # one pass at a time

    outline, pointer = state.outline, state.pointer
    written = state.revise_segment(revision("p2", "A clearer middle.", ("t2", "t6")))
    assert state.body[1] == written
    assert (written.text, written.truths, written.origin) == (
        "A clearer middle.",
        ("t2", "t6"),
        PartOrigin.PROOF,
    )
    # A pass may rewrite the conclusion, here onto a truth the body now rests on.
    state.revise_segment(revision(CONCLUSION, "A firmer ending.", ("t6",)))
    assert state.conclusion.text == "A firmer ending."
    # It adds, removes and reorders nothing.
    assert (state.outline, state.pointer, len(state.body)) == (outline, pointer, 3)
    assert state.title == PROMISE

    state.draft_verdict(YES)
    assert state.phase is Phase.ENDING and state.revisions == 1
    refused("EN-5", state.draft_verdict, YES)  # a yes is final
    refused("EN-5", state.begin_revision)
    assert [v.is_yes for v in state.verdicts] == [False, True]
    assert check_invariants(state) == ()


def test_a_revision_is_checked_like_the_segment_it_replaces():
    state = concluded()
    state.draft_verdict(NO)
    state.begin_revision()
    refused("PI-1", state.revise_segment, revision("p9"))  # no such segment
    refused("PI-1", state.revise_segment, revision("p1", truths=("t99",)))
    refused("EN-5", state.revise_segment, Rewrite("p1", "T.", ("t1",), RewriteCause.STRENGTHEN))
    refused("WL-3", state.revise_segment, revision("p1", "One.\n\nTwo."))
    refused("WL-7", state.revise_segment, revision("p1", heading="A new heading"))
    # EN-3, both ways: the conclusion onto an unused truth, and a body segment off a truth the
    # conclusion rests on (the conclusion rests on t1 and t2; only p1 rests on t1).
    refused("EN-3", state.revise_segment, revision(CONCLUSION, truths=("t3",)))
    error = refused("EN-3", state.revise_segment, revision("p1", truths=("t6",)))
    assert "t1" in str(error)
    assert state.body[0].truths == ("t1",)


def test_at_most_max_revisions_passes_are_made():
    state = concluded(max_revisions=2)
    for number in (1, 2):
        state.draft_verdict(NO)
        assert state.begin_revision() == number
        state.revise_segment(revision("p1"))
    state.draft_verdict(NO)
    # EN-6: after N_v passes the run proceeds whatever the verdict.
    refused("EN-6", state.begin_revision)
    assert state.revisions == 2 and len(state.verdicts) == 3
    state.hand_over()


def test_a_reason_no_truth_can_address_is_recorded_as_a_gap():
    state = concluded()
    refused("EN-7", state.add_verdict_gap, "Is it safe for acidic food?")
    state.draft_verdict(ReaderVerdict.no("Nothing says whether it is safe for acidic food."))
    refused("EN-7", state.add_verdict_gap, " ")
    gap = state.add_verdict_gap("Nothing says whether it is safe for acidic food.")
    assert gap == Gap(GapSource.VERDICT, "Nothing says whether it is safe for acidic food.")
    assert gap.to_dict()["question"] is None and state.gaps == (gap,)

    state = writing()
    refused("EN-7", state.add_verdict_gap, "A reason.")  # no conclusion, so no verdict


def test_the_verdict_is_asked_on_the_whole_draft():
    state = writing()
    refused("EN-4", state.draft_verdict, YES)
    refused("EN-5", state.begin_revision)


def test_after_the_hand_over_nothing_changes():
    state = writing(("t1", "t2", "t5"))
    refused("HO-1", state.hand_over)  # no body segment yet
    no_question(state)
    write_next(state)
    # A draft cut short by a fault is handed over as it stands: no conclusion is needed.
    state.hand_over()
    assert state.phase is Phase.HANDED_OVER
    for operation, argument in (
        (state.write_segment, Segment("p2", "Text.", ("t2",))),
        (state.log_question, "Why?"),
        (state.apply_ruling, Ruling.none()),
        (state.add_conclusion, Segment(CONCLUSION, "Text.", ("t1",))),
        (state.draft_verdict, YES),
        (state.revise_segment, revision("p1")),
        (state.resolve_pause, Pause(1, attended=False)),
        (state.select, SELECTION),
    ):
        refused("HO-1", operation, argument)
    refused("HO-1", state.hand_over)
    refused("HO-1", state.stop_consulting)


# ---------------------------------------------------------------------- refusals change nothing


def test_a_refused_operation_leaves_the_state_as_it_was():
    state = writing(answers_per_question=1)
    ask(state, "Why is nonstick worse?", RulingKind.PLANNED, part="p1")
    write_next(state)
    state.log_question("Will it work on induction?")
    before = json.dumps(state.to_dict(), sort_keys=True)
    two = (NewPart(("t4",)), NewPart(("t6",)))
    attempts = [
        (state.apply_ruling, Ruling(RulingKind.ACCEPT, "r", "q2", new_parts=two)),
        (state.apply_ruling, Ruling(RulingKind.ACCEPT, "r", "q2", new_parts=(NewPart(("t0",)),))),
        (state.apply_ruling, Ruling(RulingKind.PLANNED, "r", "q2", part="p1")),
        (state.apply_ruling, Ruling(RulingKind.PLANNED, "r", "q2", part="p9")),
        (state.apply_ruling, Ruling(RulingKind.REPEAT, "r", "q2", earlier="q1")),
        (state.apply_ruling, Ruling(RulingKind.STRENGTHEN, "r", "q2", earlier="q5")),
        (state.apply_ruling, Ruling(RulingKind.GAP, "r", "q1")),
        (state.apply_ruling, Ruling.none()),
        (state.write_segment, Segment("p2", "Text.", ("t1",))),
        (state.log_question, "Another?"),
        (state.add_conclusion, Segment(CONCLUSION, "Text.", ("t7",))),
        (state.strengthen_segment, strengthen("p1")),
        (state.revise_segment, revision("p1")),
        (state.write_title, Segment(TITLE, "Another title")),
        (state.begin_start, "t2"),
        (state.start_outline,),
        (state.draft_verdict, YES),
        (state.begin_revision,),
        (state.resolve_pause, Pause(1, attended=False)),
        (state.add_verdict_gap, "A reason."),
    ]
    for operation, *arguments in attempts:
        with pytest.raises(StateError):
            operation(*arguments)
        assert json.dumps(state.to_dict(), sort_keys=True) == before, operation.__name__
    with pytest.raises(StateError):
        state.reorder_planned(["p2", "p3"], "r")
    assert json.dumps(state.to_dict(), sort_keys=True) == before


def test_an_operation_takes_its_own_message_and_nothing_else():
    state = writing()
    with pytest.raises(TypeError, match="Segment"):
        state.write_segment({"part": "p1"})
    with pytest.raises(TypeError, match="Ruling"):
        state.apply_ruling("none")
    with pytest.raises(TypeError, match="ProjectContent"):
        RunState({"truths": []})


def test_every_state_error_names_the_rule_it_breaks():
    error = StateError("WL-4", "written parts never move")
    assert (error.rule, error.message) == ("WL-4", "written parts never move")
    assert str(error) == "WL-4: written parts never move"
    assert isinstance(error, ValueError)


# ---------------------------------------------------------------------- the invariants


def test_the_invariants_hold_throughout_a_run_made_through_the_operations():
    state = new_state()
    assert check_invariants(state) == ()
    negotiate(state)
    state.start_outline()
    assert check_invariants(state) == ()


def test_invariant_1_every_segment_has_truths_that_exist():
    state = concluded()
    state._body[0] = WrittenSegment("p1", "Text.", (), None, PartOrigin.PROOF)
    state._body[1] = WrittenSegment("p2", "Text.", ("t99",), None, PartOrigin.PROOF)
    found = check_invariants(state)
    assert "Invariant 1 (honesty): segment p1 rests on no truth" in found
    assert any("segment p2 names t99" in line for line in found)
    # The conclusion rested on t1, which no body segment rests on any more (EN-3).
    assert any("EN-3" in line and "t1" in line for line in found)


def test_invariant_2_the_written_parts_are_a_prefix_of_the_outline_in_written_order():
    state = writing()
    no_question(state)
    write_next(state)
    no_question(state)
    write_next(state)
    assert check_invariants(state) == ()

    state._outline[0], state._outline[1] = state._outline[1], state._outline[0]
    assert any(line.startswith("Invariant 2") for line in check_invariants(state))
    state._outline[0], state._outline[1] = state._outline[1], state._outline[0]

    state._pointer = 1  # two segments written, but the pointer says one
    assert any("the pointer is 1 but 2 segments" in line for line in check_invariants(state))
    state._pointer = 9
    assert any("the outline has 5 parts" in line for line in check_invariants(state))


def test_invariant_3_every_segment_came_from_exactly_one_part():
    state = writing()
    no_question(state)
    write_next(state)
    no_question(state)
    write_next(state)

    twice = writing()
    twice._body, twice._pointer = [state._body[0], state._body[0]], 2
    assert any("two segments were written from p1" in line for line in check_invariants(twice))

    orphan = writing()
    orphan._body, orphan._pointer = list(state._body), 2
    orphan._outline = orphan._outline[2:]
    assert any("was written from no part" in line for line in check_invariants(orphan))

    wrong = writing()
    wrong._body = [WrittenSegment("p1", "T.", ("t7",), None, PartOrigin.ANSWER)]
    wrong._pointer = 1
    assert any("does not carry the origin" in line for line in check_invariants(wrong))

    double = writing()
    double._outline.append(double._outline[0])
    assert any("holds part p1 twice" in line for line in check_invariants(double))


# ---------------------------------------------------------------------- the article as Markdown


def test_render_article_gives_the_title_the_headings_and_the_paragraphs():
    state = agreed(("t1", "t2"))
    state.start_outline()
    assert render_article(state) == ""
    state.write_title(Segment(TITLE, "  Buy one pan  "))
    assert render_article(state) == "# Buy one pan\n"

    new = (NewPart(("t4",), heading="On any hob"),)
    ask(state, "Will it work on induction?", RulingKind.ACCEPT, new_parts=new)
    state.write_segment(Segment("p3", "It works on\nevery hob.\n", ("t4",), "On any hob"))
    assert render_article(state) == "# Buy one pan\n\n## On any hob\n\nIt works on\nevery hob.\n"
    write_all(state)
    state.add_conclusion(Segment(CONCLUSION, "Buy it once.", ("t1",), heading="What to do"))
    assert render_article(state) == (
        "# Buy one pan\n\n"
        "## On any hob\n\nIt works on\nevery hob.\n\n"
        "A paragraph written from p1.\n\n"
        "A paragraph written from p2.\n\n"
        "## What to do\n\nBuy it once.\n"
    )


def test_the_rendered_article_reads_back_as_one_paragraph_per_segment():
    # The edit loop reads the draft with the Segmenter: one body paragraph per segment, the
    # conclusion included, and one heading paragraph per heading.
    state = writing(("t1", "t2", "t5"))
    new = (NewPart(("t4",), heading="On any hob"),)
    ask(state, "Will it work on induction?", RulingKind.ACCEPT, new_parts=new)
    state.write_segment(
        Segment("p4", "It works on\nevery hob:\n- gas\n- induction", ("t4",), "On any hob")
    )
    write_all(state)
    state.add_conclusion(Segment(CONCLUSION, "In short, buy it once.", ("t1",)))

    metric = Metric("Shows the reader the pan lasts.", ILLUSTRATIVE_SCALE, "m1")
    outline = Outline(
        metric,
        (
            OutlineSection(PROMISE, THESIS, (), 20),
            OutlineSection("On any hob", "It works.", (KeyPoint("k1", "Hobs", 1),), 20),
        ),
    )
    structure = MarkdownSegmenter().segment(render_article(state), outline)
    kinds = [paragraph.kind for paragraph in structure.paragraphs]
    assert kinds.count(ParagraphKind.BODY) == len(state.body) + 1 == 5
    assert kinds.count(ParagraphKind.HEADING) == 1 and kinds[0] is ParagraphKind.TITLE


# ---------------------------------------------------------------------- replay

START = datetime(2026, 12, 20, 14, 3, 7, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        self.now += timedelta(seconds=1)
        return self.now


def snapshot(state: RunState) -> tuple:
    return (ids(state.outline), state.pointer, render_article(state), state.accepted)


class Run:
    """A state and, beside it, its record, written as ``docs/run-record.md`` says: each method
    applies one operation and appends the entries that describe it."""

    def __init__(self, path, parameters=None, attended=False):
        self.state = RunState(PROJECT, parameters)
        self.record = RecordWriter(path, Clock())
        self.path = path
        self.snapshots = {}
        self.written = {}  # part -> the entry that holds its latest text
        self.answers = []
        self.ruling = None
        self.last_verdict = None
        self.add(
            EntryKind.RUN_START,
            Actor.CONTROLLER,
            {
                "type": "persuasive",
                "project": PROJECT.to_dict(),
                "parameters": self.state.parameters.to_dict(),
                "models": {"writer": {"model": "fake"}, "reader": {"model": "fake"}},
                "attended": attended,
                "fixed": {"benefit": None, "persona": None, "starting_truth": None, "length": None},
            },
        )

    def add(self, kind, actor, data, refs=()):
        seq = self.record.append(kind, actor, data, refs)
        self.snapshots[seq] = snapshot(self.state)
        return seq

    def reader(self, request, answer):
        asked = self.add(EntryKind.READER_REQUEST, Actor.CONTROLLER, request)
        return self.add(EntryKind.READER_ANSWER, Actor.READER, answer, [asked])

    def select(self, selection):
        self.state.select(selection)
        self.add(EntryKind.SELECTION, Actor.WRITER, selection)

    def draw(self, truth):
        candidates = list(self.state.untried)
        start = self.state.begin_start(truth)
        data = {"start": start, "truth": truth, "fixed": False, "candidates": candidates}
        self.drawn = self.add(EntryKind.DRAW, Actor.CONTROLLER, data)

    def propose(self, proposal):
        self.state.propose(proposal)
        self.add(EntryKind.PROPOSAL, Actor.WRITER, proposal, [self.drawn])

    def thesis(self, verdict):
        request = ReaderRequest.thesis_request(SOUL, self.state.thesis, PROMISE)
        self.state.thesis_answer(verdict)
        self.answers.append(self.reader(request, verdict))

    def decide(self, decision):
        self.state.decide(decision)
        self.add(EntryKind.DECISION, Actor.WRITER, decision, [self.answers[-1]])

    def order(self, ordering):
        self.state.order(ordering)
        self.add(EntryKind.ORDERING, Actor.WRITER, ordering, [self.answers[-1]])

    def truths(self, verdict):
        chosen = [PROJECT.truth(t) for t in self.state.selected]
        shown = [TruthText(t.id, t.statement, t.source) for t in chosen]
        request = ReaderRequest.truths_request(SOUL, self.state.thesis, PROMISE, shown)
        thesis_yes = self.answers[-1]
        agreement = self.state.truths_answer(verdict)
        self.answers.append(self.reader(request, verdict))
        if agreement is not None:
            agreed_at = self.add(
                EntryKind.AGREEMENT, Actor.CONTROLLER, agreement, [thesis_yes, self.answers[-1]]
            )
            change = self.state.start_outline()
            self.add(EntryKind.OUTLINE_CHANGE, Actor.CONTROLLER, change, [agreed_at])

    def title(self, text):
        segment = Segment(TITLE, text)
        self.state.write_title(segment)
        self.add(EntryKind.SEGMENT, Actor.WRITER, segment)

    def consult(self, text, kind=RulingKind.NONE, **needs):
        """One consultation: the request, the Reader's answer, the ruling and its effects."""
        article = render_article(self.state)
        request = ReaderRequest.question_request(SOUL, self.state.thesis, PROMISE, article)
        if text is None:
            answer = self.reader(request, ReaderQuestion(None))
            ruling, actor = Ruling.none(), Actor.CONTROLLER
        else:
            asked = self.state.log_question(text)
            answer = self.reader(request, ReaderQuestion(text))
            ruling, actor = Ruling(kind, "The reason.", asked.id, **needs), Actor.WRITER
        effect = self.state.apply_ruling(ruling)
        self.ruling = self.add(EntryKind.RULING, actor, ruling, [answer])
        if effect.outline_change is not None:
            self.add(
                EntryKind.OUTLINE_CHANGE, Actor.CONTROLLER, effect.outline_change, [self.ruling]
            )
        if effect.gap is not None:
            self.add(EntryKind.GAP, Actor.CONTROLLER, effect.gap, [self.ruling])
        return effect

    def reorder(self, order, reason):
        change = self.state.reorder_planned(order, reason)
        self.add(EntryKind.OUTLINE_CHANGE, Actor.CONTROLLER, change, [self.ruling])

    def pause(self, pause, actor=Actor.CONTROLLER):
        self.state.resolve_pause(pause)
        self.add(EntryKind.PAUSE, actor, pause, [self.ruling])

    def strengthen(self, rewrite):
        self.state.strengthen_segment(rewrite)
        refs = [self.written[rewrite.part], self.ruling]
        self.written[rewrite.part] = self.add(EntryKind.REWRITE, Actor.WRITER, rewrite, refs)

    def segment(self, truths=None):
        part = self.state.next_part
        segment = Segment(part.id, text_of(part.id), truths or part.truths, part.heading)
        self.state.write_segment(segment)
        self.written[part.id] = self.add(EntryKind.SEGMENT, Actor.WRITER, segment)

    def conclusion(self, truths):
        segment = Segment(CONCLUSION, "Buy the pan once.", truths)
        self.state.add_conclusion(segment)
        self.written[CONCLUSION] = self.add(EntryKind.SEGMENT, Actor.WRITER, segment)

    def verdict(self, verdict):
        article = render_article(self.state)
        request = ReaderRequest.verdict_request(SOUL, self.state.thesis, PROMISE, article)
        self.state.draft_verdict(verdict)
        self.last_verdict = self.reader(request, verdict)

    def revise(self, rewrite):
        if not self.state.revising:
            self.state.begin_revision()
        self.state.revise_segment(rewrite)
        refs = [self.written[rewrite.part]]
        self.written[rewrite.part] = self.add(EntryKind.REWRITE, Actor.WRITER, rewrite, refs)

    def verdict_gap(self, text):
        gap = self.state.add_verdict_gap(text)
        self.add(EntryKind.GAP, Actor.WRITER, gap, [self.last_verdict])

    def fault(self, role, step):
        self.state.stop_consulting()
        data = {"role": role, "step": step, "attempts": 3, "error": "No answer."}
        self.add(EntryKind.FAULT, Actor.CONTROLLER, data)

    def handover(self):
        self.state.hand_over()
        self.add(EntryKind.HANDOVER, Actor.CONTROLLER, {"overall_thought": self.state.thesis})

    def end(self, outcome="converged"):
        self.add(EntryKind.RUN_END, Actor.CONTROLLER, {"outcome": outcome, "notes": []})
        self.record.close()
        return read_record(self.path)


def record_worked_example(path) -> Run:
    """The whole worked example, recorded in the order ``docs/run-record.md`` gives for it."""
    run = Run(path)
    run.select(SELECTION)
    run.draw("t1")
    run.propose(Proposal("t1", ("t1", "t7", "t2", "t5"), THESIS))
    run.thesis(NO)
    run.decide(
        NegotiationDecision(
            NegotiationCase.REVISE, "t3 answers rust.", ("t1", "t7", "t2", "t5", "t3"), THESIS
        )
    )
    run.thesis(YES)
    run.order(Ordering(AGREED))
    run.truths(YES)
    run.title(PROMISE)
    for asked, kind, needs, _outline, _accepted, next_part in TABLE_13:
        run.consult(asked, kind, **needs)
        if kind is RulingKind.STRENGTHEN:
            run.strengthen(Rewrite("p3", STRENGTHENED, ("t2",), RewriteCause.STRENGTHEN))
        if next_part is not None:
            run.segment()
    run.conclusion(("t1", "t2", "t5"))
    run.verdict(YES)
    run.handover()
    # After Editing and Final draft, the final verdict on the final text: recorded only.
    final = ReaderRequest.verdict_request(SOUL, THESIS, PROMISE, "# The final text\n\nEdited.")
    run.reader(final, ReaderVerdict.no("The edit lost me."))
    return run


def test_the_worked_example_is_recorded_in_the_order_of_the_record_page(tmp_path):
    run = record_worked_example(tmp_path / "record.jsonl")
    kinds = [entry.kind.value for entry in run.end().entries]
    assert kinds[:15] == [
        "run_start",
        "selection",
        "draw",
        "proposal",
        "reader_request",
        "reader_answer",
        "decision",
        "reader_request",
        "reader_answer",
        "ordering",
        "reader_request",
        "reader_answer",
        "agreement",
        "outline_change",
        "segment",
    ]
    # Consultation 0: request, answer, ruling, the move it causes, and the next segment.
    assert kinds[15:20] == [
        "reader_request",
        "reader_answer",
        "ruling",
        "outline_change",
        "segment",
    ]
    assert kinds.count("ruling") == 7 and kinds.count("outline_change") == 4
    assert (kinds.count("gap"), kinds.count("rewrite")) == (1, 1)
    assert kinds[-7:] == [
        "segment",  # the conclusion
        "reader_request",
        "reader_answer",
        "handover",
        "reader_request",
        "reader_answer",
        "run_end",
    ]


def test_replay_of_the_worked_example_ends_in_the_same_state_as_the_original(tmp_path):
    run = record_worked_example(tmp_path / "record.jsonl")
    contents = run.end()

    replayed = replay(contents)
    assert replayed.state.to_dict() == run.state.to_dict()
    assert render_article(replayed.state) == render_article(run.state)
    assert check_invariants(replayed.state) == ()
    assert replayed.state.phase is Phase.HANDED_OVER

    # The outline and the article after every entry are the ones the run held at that entry.
    assert len(replayed.steps) == len(contents.entries)
    for step, entry in zip(replayed.steps, contents.entries, strict=True):
        assert (step.seq, step.kind) == (entry.seq, entry.kind)
        assert (ids(step.outline), step.pointer, step.article, step.accepted) == run.snapshots[
            entry.seq
        ], f"entry {entry.seq} ({entry.kind.value})"
    last_segment = contents.of_kind("segment")[-2]  # the last body segment, p5
    assert replayed.after(last_segment.seq).pointer == 6
    with pytest.raises(KeyError):
        replayed.after(999)

    # The same from the entries alone, and from the file.
    assert replay(contents.entries).state.to_dict() == run.state.to_dict()
    assert replay(tmp_path / "record.jsonl").state.to_dict() == run.state.to_dict()
    assert replay(str(tmp_path / "record.jsonl")).state.to_dict() == run.state.to_dict()


def test_every_prefix_of_a_record_replays_to_the_state_at_that_entry(tmp_path):
    run = record_worked_example(tmp_path / "record.jsonl")
    entries = run.end().entries
    for count in range(1, len(entries) + 1):
        replayed = replay(entries[:count])
        assert snapshot(replayed.state) == run.snapshots[count]


def test_replay_reads_the_project_and_the_limits_from_run_start(tmp_path):
    run = Run(tmp_path / "record.jsonl", PersuasiveParameters(answers_per_question=2))
    state = replay(run.end()).state
    assert state.project.version == PROJECT.version
    assert state.project.truth("t5").source == "Guarantee card"
    assert state.parameters.answers_per_question == 2
    assert state.phase is Phase.SETUP


def loop_run(path, truths=("t1", "t2", "t5"), **limits) -> Run:
    """A recorded run at the start of its writing loop, after a one-round negotiation."""
    run = Run(path, PersuasiveParameters(**limits))
    run.select(SELECTION)
    run.draw(truths[0])
    run.propose(Proposal(truths[0], truths, THESIS))
    run.thesis(YES)
    run.order(Ordering(truths))
    run.truths(YES)
    run.title(PROMISE)
    return run


def test_replay_follows_an_accept_a_reorder_a_pause_and_a_wrap_up(tmp_path):
    run = loop_run(tmp_path / "record.jsonl", pause_every=1, answers_per_question=2)
    new = (NewPart(("t4",), heading="On any hob"), NewPart(("t6",)))
    effect = run.consult("Will it work on induction?", RulingKind.ACCEPT, new_parts=new)
    assert effect.pause_due
    run.reorder(["p3", "p1", "p2"], "The guarantee follows best.")
    run.pause(Pause(1, attended=False))
    while run.state.planned:
        run.segment()  # no consultation after wrap up
    run.conclusion(("t1",))
    run.handover()

    replayed = replay(run.end())
    assert replayed.state.to_dict() == run.state.to_dict()
    assert ids(replayed.state.outline) == ["p4", "p5", "p3", "p1", "p2"]
    assert not replayed.state.consulting and replayed.state.accepted == 1


def test_replay_follows_revision_passes_and_a_gap_from_a_verdict(tmp_path):
    run = loop_run(tmp_path / "record.jsonl")
    while run.state.planned:
        run.consult(None)
        run.segment()
    run.consult(None)
    run.conclusion(("t1", "t2"))
    run.verdict(ReaderVerdict.no("The middle did not convince me.", "Is it safe for tomatoes?"))
    run.verdict_gap("Is it safe for tomatoes?")
    run.revise(Rewrite("p2", "A clearer middle.", ("t2",), RewriteCause.REVISION))
    run.revise(Rewrite(CONCLUSION, "A firmer ending.", ("t1",), RewriteCause.REVISION))
    run.verdict(ReaderVerdict.no("Still not convinced."))
    # A second pass that rewrote nothing: the verdict is simply asked again.
    run.state.begin_revision()
    run.verdict(YES)
    run.handover()

    replayed = replay(run.end())
    assert replayed.state.to_dict() == run.state.to_dict()
    assert replayed.state.revisions == 2
    assert replayed.state.gaps == (Gap(GapSource.VERDICT, "Is it safe for tomatoes?"),)
    assert replayed.state.body[1].text == "A clearer middle."


def test_replay_stops_consulting_at_a_fault_in_the_writing_loop(tmp_path):
    run = loop_run(tmp_path / "record.jsonl")
    run.consult(None)
    run.segment()
    # The Reader asks, and the Writer fails to rule: the question stays unruled.
    article = render_article(run.state)
    request = ReaderRequest.question_request(SOUL, THESIS, PROMISE, article)
    run.state.log_question("Why?")
    run.reader(request, ReaderQuestion("Why?"))
    run.fault("writer", "ruling")
    while run.state.planned:
        run.segment()
    run.conclusion(("t1",))
    run.handover()

    replayed = replay(run.end("partial"))
    assert replayed.state.to_dict() == run.state.to_dict()
    assert not replayed.state.consulting
    assert replayed.state.questions[0].ruling is None


def changed(entries, seq, **data) -> list[Entry]:
    """The entries with the data of entry ``seq`` changed."""
    out = list(entries)
    entry = out[seq - 1]
    out[seq - 1] = Entry(
        entry.seq, entry.time, entry.kind, entry.actor, {**entry.data, **data}, entry.refs
    )
    return out


def test_replay_refuses_a_record_whose_outline_is_not_the_one_rebuilt(tmp_path):
    run = record_worked_example(tmp_path / "record.jsonl")
    entries = run.end().entries
    move = next(e for e in entries if e.kind == "outline_change" and e.data["change"] == "move")
    outline = list(move.data["outline"])
    outline[0], outline[1] = outline[1], outline[0]  # the moved part is not next after all

    with pytest.raises(ReplayError) as caught:
        replay(changed(entries, move.seq, outline=outline))
    assert caught.value.seq == move.seq and caught.value.kind == "outline_change"
    assert "differs from the one rebuilt" in str(caught.value)
    assert str(caught.value).startswith(f"entry {move.seq} (outline_change): ")

    with pytest.raises(ReplayError, match="differs"):
        replay(changed(entries, move.seq, pointer=3))

    start = next(e for e in entries if e.kind == "outline_change")
    with pytest.raises(ReplayError, match="differs"):
        replay(changed(entries, start.seq, outline=list(reversed(start.data["outline"]))))

    agreement = next(e for e in entries if e.kind == "agreement")
    with pytest.raises(ReplayError, match="recorded agreement differs"):
        replay(changed(entries, agreement.seq, truths=["t1", "t7", "t2", "t3", "t5"]))

    gap = next(e for e in entries if e.kind == "gap")
    with pytest.raises(ReplayError, match="recorded gap differs"):
        replay(changed(entries, gap.seq, text="Another question."))


def test_replay_refuses_an_entry_the_rules_do_not_allow(tmp_path):
    run = record_worked_example(tmp_path / "record.jsonl")
    entries = run.end().entries

    # A segment written from a part that is not the first planned one (WL-3).
    first = next(e for e in entries if e.kind == "segment" and e.data["part"] == "p3")
    with pytest.raises(ReplayError) as caught:
        replay(changed(entries, first.seq, part="p1"))
    assert caught.value.seq == first.seq and "WL-3" in str(caught.value)
    assert isinstance(caught.value.__cause__, StateError)

    # A ruling that is not well formed is refused by its message (the first half of PI-1).
    ruling = next(e for e in entries if e.kind == "ruling")
    with pytest.raises(ReplayError, match="part"):
        replay(changed(entries, ruling.seq, part=None))

    # A segment with no ruling before it: the consultation's ruling entry is missing (WL-2).
    without = [e for e in entries if e.seq != ruling.seq]
    with pytest.raises(ReplayError):
        replay(without)

    # A draw that gives the wrong start number, and an entry with a field missing.
    draw = next(e for e in entries if e.kind == "draw")
    with pytest.raises(ReplayError, match="records start 2, but it is start 1"):
        replay(changed(entries, draw.seq, start=2))
    broken = list(entries)
    broken[draw.seq - 1] = Entry(draw.seq, draw.time, draw.kind, draw.actor, {"start": 1})
    with pytest.raises(ReplayError, match="its data has no 'truth'"):
        replay(broken)


def test_replay_needs_a_record_that_begins_with_one_run_start(tmp_path):
    run = record_worked_example(tmp_path / "record.jsonl")
    entries = run.end().entries
    with pytest.raises(ReplayError, match="does not begin with run_start"):
        replay(entries[1:])
    with pytest.raises(ReplayError, match="one run_start"):
        replay([entries[0], entries[0]])
    with pytest.raises(ReplayError, match="empty"):
        replay([])


def test_replay_refuses_an_effect_no_ruling_made(tmp_path):
    run = loop_run(tmp_path / "record.jsonl")
    run.consult("Who founded the company?", RulingKind.REJECT)
    # The record claims a part was added, and a gap found, though the ruling was reject.
    stray = run.state._change(OutlineChangeKind.ADD, ["p1"])
    run.add(EntryKind.OUTLINE_CHANGE, Actor.CONTROLLER, stray, [run.ruling])
    with pytest.raises(ReplayError, match="no ruling before it made one"):
        replay(run.end())

    other = loop_run(tmp_path / "other.jsonl")
    other.consult("Who founded the company?", RulingKind.REJECT)
    other.add(EntryKind.GAP, Actor.CONTROLLER, Gap(GapSource.RULING, "Who?", "q1"), [other.ruling])
    with pytest.raises(ReplayError, match="no gap ruling before it made one"):
        replay(other.end())


def test_replay_calls_no_model_and_changes_no_file(tmp_path):
    folder = tmp_path / "run"
    run = record_worked_example(folder / "record.jsonl")
    run.end()
    before = (folder / "record.jsonl").read_bytes()
    replay(folder / "record.jsonl")
    assert (folder / "record.jsonl").read_bytes() == before
    assert sorted(p.name for p in folder.iterdir()) == ["record.jsonl"]


# ====================================================================== copy


def test_a_copy_changes_independently_of_the_state_it_was_made_from():
    state = writing()
    no_question(state)
    write_next(state)
    original = state.to_dict()

    # Changing the copy never changes the original...
    trial = state.copy()
    assert trial.to_dict() == original
    ask(trial, "Will it rust?", RulingKind.GAP)
    write_next(trial)
    write_all(trial)
    trial.add_conclusion(Segment(CONCLUSION, "In short, buy it.", (trial.used_truths[0],)))
    assert trial.to_dict() != original
    assert state.to_dict() == original
    assert state.questions == () and state.gaps == () and state.conclusion is None

    # ... and changing the original never changes a copy made before.
    before = state.copy()
    copied = before.to_dict()
    ask(state, "Is it heavy?", RulingKind.REJECT)
    write_next(state)
    assert state.to_dict() != copied
    assert before.to_dict() == copied
    assert len(before.body) == 1 and before.questions == ()
