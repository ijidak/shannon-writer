"""Tests for the messages of the persuasive flow (Table 9): the round trip of every message
through to_dict and from_dict, and every refusal of the first half of PI-1."""

import json

import pytest

from shannon_writer.persuasive import (
    CONCLUSION,
    TITLE,
    EditingBrief,
    EditingKeyPoint,
    MessageError,
    NegotiationCase,
    NegotiationDecision,
    NewPart,
    Ordering,
    Part,
    PartOrigin,
    Pause,
    PauseChoice,
    Proposal,
    ReaderQuestion,
    ReaderRequest,
    ReaderRequestKind,
    ReaderVerdict,
    Rewrite,
    RewriteCause,
    Ruling,
    RulingKind,
    Segment,
    Selection,
    TruthText,
    Verdict,
    reader_answer_from_dict,
)
from shannon_writer.persuasive.messages import MESSAGE_TYPES

# The worked example of the specification (Section 9.2): made up, about a cast-iron pan.
SOUL = "A home cook who has bought three nonstick pans in five years and is tired of it."
THESIS = "A cast-iron pan is the last frying pan you need to buy."
PROMISE = "Buy one frying pan and never replace it."
T1 = TruthText("t1", "A cast-iron pan is one piece of metal with no coating to wear off.")
T2 = TruthText("t2", "Seasoning can be redone at home in about an hour.", "Maker's care guide")
T7 = TruthText("t7", "A nonstick coating wears with use and cannot be renewed at home.")


def every_message():
    """One or more examples of every message of Table 9, and of the pieces they carry."""
    return [
        T1,
        T2,
        ReaderRequest.thesis_request(SOUL, THESIS, PROMISE),
        ReaderRequest.truths_request(SOUL, THESIS, PROMISE, [T7, T1, T2]),
        ReaderRequest.question_request(SOUL, THESIS, PROMISE, "# Buy one pan\n\nText so far."),
        ReaderRequest.verdict_request(SOUL, THESIS, PROMISE, "# Buy one pan\n\nThe whole text."),
        ReaderVerdict.yes(),
        ReaderVerdict.yes("It answers my worry about rust."),
        ReaderVerdict.no("I have heard that cast iron rusts.", "It sounds like a lot of work."),
        ReaderQuestion("Isn't cast iron a lot of work?"),
        ReaderQuestion(None),
        Selection("b1", "p1", PROMISE, benefit_reason="It matters most to this cook."),
        Selection("b1", "p1", PROMISE),
        Proposal("t1", ("t1", "t7", "t2", "t5"), THESIS),
        NegotiationDecision(NegotiationCase.REVISE, "t3 answers rust.", ("t1", "t3"), THESIS),
        NegotiationDecision(NegotiationCase.REWORD, "The thesis stands.", ("t1",), "Reworded."),
        NegotiationDecision(NegotiationCase.ABANDON, "No truth speaks to cooking without fat."),
        Ordering(("t7", "t1", "t2", "t3", "t5")),
        Ruling.none(),
        Ruling(RulingKind.STRENGTHEN, "Asked before and answered.", "q6", earlier="q1"),
        Ruling(RulingKind.REPEAT, "Its answer is still planned.", "q4", earlier="q2"),
        Ruling(RulingKind.REJECT, "Who founded the company does not matter here.", "q3"),
        Ruling(RulingKind.PLANNED, "The part on seasoning answers it.", "q1", part="p3"),
        Ruling(
            RulingKind.ACCEPT,
            "t4 answers it.",
            "q2",
            new_parts=(NewPart(("t4",)), NewPart(("t4", "t1"), heading="On any hob")),
        ),
        Ruling(RulingKind.GAP, "No truth covers acidic food.", "q5"),
        NewPart(("t4",), heading="Induction"),
        Part("p1", PartOrigin.PROOF, ("t7",)),
        Part("p6", PartOrigin.ANSWER, ("t4",), question="q2", heading="Induction"),
        Segment(TITLE, "Buy One Frying Pan and Never Replace It"),
        Segment("p1", "Nonstick wears out.", ("t7",), heading="Why pans die"),
        Segment(CONCLUSION, "One pan, for life. Buy it.", ("t1", "t2", "t5")),
        Rewrite("p3", "Seasoning takes an hour.", ("t2",), RewriteCause.STRENGTHEN),
        Rewrite(CONCLUSION, "Buy it today.", ("t1",), RewriteCause.REVISION, heading="Last"),
        Pause(20, attended=True, choice=PauseChoice.CONTINUE),
        Pause(40, attended=True),
        Pause(20, attended=False),
        EditingKeyPoint("p1", "Nonstick coatings wear out and cannot be renewed."),
        EditingBrief(
            overall_thought=THESIS,
            reader_goal="To buy one frying pan and never replace it.",
            reader=SOUL,
            title="Buy One Frying Pan and Never Replace It",
            key_points=(
                EditingKeyPoint("p1", "Nonstick coatings wear out."),
                EditingKeyPoint("p6", "Answers: will it work on induction?", 2),
            ),
            truths=(T1, T2, T7),
            sections=("Why pans die", "What lasts"),
        ),
    ]


@pytest.mark.parametrize("message", every_message(), ids=lambda m: type(m).__name__)
def test_round_trip(message):
    data = message.to_dict()
    assert type(message).from_dict(data) == message
    # The data is plain JSON, and survives being written as text.
    assert type(message).from_dict(json.loads(json.dumps(data))) == message
    assert type(message).from_json(message.to_json()) == message


def test_every_message_of_table_9_has_an_example():
    examples = {type(message) for message in every_message()}
    assert set(MESSAGE_TYPES) <= examples
    assert len(MESSAGE_TYPES) == 12  # Table 9 has thirteen rows; the last is the record entry


def test_lists_are_held_as_tuples():
    proposal = Proposal("t1", ["t1", "t2"], THESIS)
    assert proposal.truths == ("t1", "t2")
    assert proposal == Proposal("t1", ("t1", "t2"), THESIS)
    assert ReaderVerdict("no", ["a reason"]).verdict is Verdict.NO


def test_reader_answer_from_dict_tells_a_verdict_from_a_question():
    assert reader_answer_from_dict({"verdict": "yes", "reasons": []}) == ReaderVerdict.yes()
    assert reader_answer_from_dict({"question": None}) == ReaderQuestion(None)
    assert reader_answer_from_dict({"question": "Why?"}).question == "Why?"


def test_helpers():
    assert ReaderQuestion(None).is_none and not ReaderQuestion("Why?").is_none
    assert ReaderVerdict.yes().is_yes and not ReaderVerdict.no("x").is_yes
    assert Pause(20, False).outcome is PauseChoice.WRAP_UP
    assert Pause(20, True, PauseChoice.STOP).outcome is PauseChoice.STOP
    assert Segment(TITLE, "A title").is_title
    assert Segment(CONCLUSION, "End.", ("t1",)).is_conclusion
    assert Ruling.none().kind is RulingKind.NONE and Ruling.none().question is None


# ---------------------------------------------------------------------- refusals (PI-1)


def refused(build, *words):
    """``build()`` raises MessageError whose text contains every one of ``words``."""
    with pytest.raises(MessageError) as caught:
        build()
    for word in words:
        assert word in str(caught.value), str(caught.value)
    return str(caught.value)


def test_a_verdict_of_no_needs_reasons():
    refused(lambda: ReaderVerdict(Verdict.NO), "no", "reason")
    refused(lambda: ReaderVerdict.from_dict({"verdict": "no", "reasons": []}), "reason")
    refused(lambda: ReaderVerdict.from_dict({"verdict": "no"}), "reason")
    refused(lambda: ReaderVerdict.no("  "), "reason", "empty")
    refused(lambda: ReaderVerdict.from_dict({"verdict": "maybe"}), "maybe", "yes, no")


def test_a_question_message_holds_one_question():
    refused(lambda: ReaderQuestion("Will it rust? Can I fix it?"), "more than one question")
    refused(
        lambda: ReaderQuestion.from_dict({"question": ["Will it rust?", "Is it heavy?"]}),
        "more than one question",
    )
    refused(lambda: ReaderQuestion(""), "empty")
    # One question, even with a question mark inside a quotation or several at its end.
    assert ReaderQuestion('Does "why bother?" apply to me?').question
    assert ReaderQuestion("Really??").question
    assert ReaderQuestion.from_dict({"question": ["Will it rust?"]}).question == "Will it rust?"
    assert ReaderQuestion.from_dict({"question": []}).is_none


def test_a_ruling_must_be_one_of_the_seven():
    refused(
        lambda: Ruling.from_dict({"kind": "maybe", "question": "q1", "reason": "why"}),
        "maybe",
        "none, strengthen, repeat, reject, planned, accept, gap",
    )
    assert [kind.value for kind in RulingKind] == [
        "none",
        "strengthen",
        "repeat",
        "reject",
        "planned",
        "accept",
        "gap",
    ]


@pytest.mark.parametrize("kind", list(RulingKind))
def test_a_ruling_needs_a_reason(kind):
    refused(lambda: Ruling(kind, "", None if kind is RulingKind.NONE else "q1"), "reason")
    refused(lambda: Ruling.from_dict({"kind": kind.value, "question": "q1"}), "reason")


def test_strengthen_and_repeat_need_the_earlier_question():
    for kind in (RulingKind.STRENGTHEN, RulingKind.REPEAT):
        refused(lambda kind=kind: Ruling(kind, "same as before", "q5"), "earlier")
        refused(lambda kind=kind: Ruling(kind, "same", "q5", earlier="q5"), "repeat itself")


def test_planned_needs_the_part_to_move():
    refused(lambda: Ruling(RulingKind.PLANNED, "a part answers it", "q1"), "part")
    refused(lambda: Ruling(RulingKind.PLANNED, "a part answers it", "q1", part=TITLE), "title")


def test_accept_needs_new_parts_with_truths():
    refused(lambda: Ruling(RulingKind.ACCEPT, "t4 answers it", "q2"), "new part")
    refused(lambda: NewPart(()), "truths", "empty")
    refused(
        lambda: Ruling.from_dict(
            {"kind": "accept", "question": "q2", "reason": "r", "new_parts": [{"truths": []}]}
        ),
        "truths",
        "empty",
    )
    refused(
        lambda: Ruling.from_dict(
            {"kind": "accept", "question": "q2", "reason": "r", "new_parts": [{"heading": "H"}]}
        ),
        "truths",
    )


def test_a_ruling_carries_only_what_its_kind_needs():
    refused(lambda: Ruling(RulingKind.REJECT, "r", "q1", earlier="q0"), "earlier")
    refused(lambda: Ruling(RulingKind.GAP, "r", "q1", part="p1"), "part")
    refused(lambda: Ruling(RulingKind.PLANNED, "r", "q1", part="p1", earlier="q0"), "earlier")
    refused(lambda: Ruling(RulingKind.REJECT, "r", "q1", new_parts=(NewPart(("t1",)),)), "accept")
    refused(lambda: Ruling(RulingKind.NONE, "r", "q1"), "no question")
    refused(lambda: Ruling(RulingKind.REJECT, "r"), "question")


def test_a_segment_needs_text_and_truths():
    refused(lambda: Segment("p1", "", ("t1",)), "text", "empty")
    refused(lambda: Segment("p1", "   \n", ("t1",)), "text", "empty")
    refused(lambda: Segment("p1", "Some text."), "truths", "empty")
    refused(lambda: Segment("p1", "Some text.", []), "truths", "empty")
    refused(lambda: Segment.from_dict({"part": "p1", "text": "x", "truths": []}), "truths")
    refused(lambda: Segment(CONCLUSION, "The end."), "truths", "empty")
    refused(lambda: Segment("p1", "x", ("t1", "t1")), "more than once")
    refused(lambda: Segment("p1", "x", ("t1", "")), "empty")
    # The title states the promise and makes no factual claim (WL-1).
    refused(lambda: Segment(TITLE, "A title", ("t1",)), "no truth")
    refused(lambda: Segment(TITLE, "A title", heading="H"), "heading")


def test_a_rewrite_needs_text_truths_and_a_cause():
    refused(lambda: Rewrite("p1", "", ("t1",), RewriteCause.REVISION), "text")
    refused(lambda: Rewrite("p1", "x", (), RewriteCause.REVISION), "truths")
    refused(lambda: Rewrite("p1", "x", ("t1",), "because"), "cause")
    refused(lambda: Rewrite(TITLE, "x", ("t1",), RewriteCause.REVISION), "title")
    refused(lambda: Rewrite(CONCLUSION, "x", ("t1",), RewriteCause.STRENGTHEN), "conclusion")


def test_reader_requests_carry_only_their_kind_of_content():
    refused(lambda: ReaderRequest.thesis_request("", THESIS, PROMISE), "soul document")
    refused(lambda: ReaderRequest.thesis_request(SOUL, "", PROMISE), "thesis")
    refused(lambda: ReaderRequest.truths_request(SOUL, THESIS, PROMISE, []), "truths")
    refused(lambda: ReaderRequest.question_request(SOUL, THESIS, PROMISE, ""), "text")
    refused(lambda: ReaderRequest(ReaderRequestKind.THESIS, SOUL, THESIS, PROMISE, (T1,)), "RL-1")
    refused(lambda: ReaderRequest(ReaderRequestKind.TRUTHS, SOUL, THESIS, PROMISE, (T1,), "x"))
    refused(lambda: ReaderRequest("story", SOUL, THESIS, PROMISE), "story")
    refused(lambda: ReaderRequest.truths_request(SOUL, THESIS, PROMISE, [T1, T1]), "more than once")


def test_negotiation_messages():
    refused(lambda: Proposal("t9", ("t1", "t2"), THESIS), "starting truth t9")
    refused(lambda: Proposal("t1", ("t1",), ""), "thesis")
    refused(lambda: Proposal("t1", (), THESIS), "truths")
    refused(lambda: NegotiationDecision("d", "r"), "case")
    refused(lambda: NegotiationDecision(NegotiationCase.REVISE, "r"), "truths")
    refused(lambda: NegotiationDecision(NegotiationCase.REWORD, "r", ("t1",)), "thesis")
    refused(lambda: NegotiationDecision(NegotiationCase.ABANDON, "r", ("t1",)), "abandons")
    refused(lambda: NegotiationDecision(NegotiationCase.ABANDON, ""), "reason")
    refused(lambda: Ordering(()), "truths")
    refused(lambda: Ordering(("t1", "t2", "t1")), "more than once")
    refused(lambda: Selection("b1", "p1", ""), "promise")
    refused(lambda: Selection("b1", "p1", PROMISE, persona_reason=" "), "persona reason")


def test_parts_pauses_and_the_editing_brief():
    refused(lambda: Part("p1", PartOrigin.ANSWER, ("t1",)), "question")
    refused(lambda: Part("p1", PartOrigin.PROOF, ("t1",), question="q1"), "proof step")
    refused(lambda: Part(TITLE, PartOrigin.PROOF, ("t1",)), "reserved")
    refused(lambda: Part("p1", PartOrigin.PROOF, ()), "truths")
    refused(lambda: Pause(0, True), "x")
    refused(lambda: Pause(20, False, PauseChoice.CONTINUE), "unattended")
    refused(lambda: Pause(20, True, "later"), "later")
    refused(lambda: EditingKeyPoint("p1", "x", 0), "weight")
    good = every_message()[-1]
    data = good.to_dict()
    refused(lambda: EditingBrief.from_dict({**data, "key_points": []}), "key points")
    refused(lambda: EditingBrief.from_dict({**data, "overall_thought": ""}), "overall thought")
    refused(lambda: EditingBrief.from_dict({**data, "truths": []}), "truths")


def test_from_dict_reports_missing_and_mistyped_fields():
    refused(lambda: Proposal.from_dict({"truths": ["t1"], "thesis": THESIS}), "starting_truth")
    refused(lambda: Proposal.from_dict({"starting_truth": "t1", "truths": "t1", "thesis": "x"}))
    refused(lambda: Segment.from_dict("not an object"), "object")
    refused(lambda: Segment.from_dict({"part": "p1", "text": 3, "truths": ["t1"]}), "text")
