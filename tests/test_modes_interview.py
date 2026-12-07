"""Tests for the brief interview: a screenless state machine that asks seven questions in order."""

import pytest

from shannon_writer.core import Brief, Origin
from shannon_writer.modes.interview import (
    KEY_POINT_NOTES_LABEL,
    QUESTIONS,
    BriefInterview,
    parse_kind_and_length,
    parse_list,
)

WORDING = [
    "What kind of piece is this, and about how long should it be?",
    "What overall thought should the piece convey?",
    "What is the reader's goal in reading it?",
    "What does the reader already know?",
    "What does the reader want to know as they read?",
    "What are the main headings?",
    "What key points must be covered under each heading?",
]


def run(interview: BriefInterview, answers: list[str]) -> list:
    """Answer the interview in turn; return the questions it asked."""
    asked = []
    for answer in answers:
        question = interview.next_question()
        assert question is not None
        asked.append(question)
        interview.answer(answer)
    return asked


def test_the_questions_have_the_fixed_wording_and_order():
    assert [text for _, text in QUESTIONS] == WORDING


def test_the_interview_asks_each_question_in_order_and_key_points_once_per_heading():
    interview = BriefInterview()
    asked = run(
        interview,
        [
            "An advertorial, about 400 words",
            "The service pays for itself by ending late fees and manual entry.",
            "Learn how the service would save their business money.",
            "What an invoice is, and that suppliers charge late fees.",
            "How much they lose today, and when the service pays back.",
            "1. Where the money goes\n2. What it costs to fix",
            "- The cost of late fees\n- The cost of rework after errors",
            "The price\nThe payback period",
        ],
    )
    assert [q.number for q in asked] == [1, 2, 3, 4, 5, 6, 7, 7]
    assert [q.text for q in asked] == WORDING + [WORDING[6]]
    assert [q.heading for q in asked[6:]] == ["Where the money goes", "What it costs to fix"]
    assert "Heading 2: What it costs to fix" in asked[7].display
    assert interview.finished
    assert interview.next_question() is None

    brief = interview.brief
    assert brief.form == "An advertorial"
    assert brief.target_length == 400
    assert brief.overall_thought.startswith("The service pays for itself")
    assert brief.reader_goal.startswith("Learn how")
    assert brief.reader_knows.startswith("What an invoice is")
    assert brief.reader_wants.startswith("How much they lose")
    assert brief.heading_texts == ("Where the money goes", "What it costs to fix")
    assert [p.statement for p in brief.headings[0].key_points] == [
        "The cost of late fees",
        "The cost of rework after errors",
    ]
    assert [p.statement for p in brief.headings[1].key_points] == [
        "The price",
        "The payback period",
    ]
    # Everything the user answered is supplied.
    assert brief.derived == frozenset()
    assert all(p.origin is Origin.SUPPLIED for h in brief.headings for p in h.key_points)
    assert brief.missing_answers() == ()


def test_skipped_questions_are_left_empty_for_the_planner():
    interview = BriefInterview()
    interview.skip()  # kind and length
    interview.answer("   ")  # a blank answer skips too
    run(interview, ["Learn how to save money.", "", "", "Costs; Savings", "", "Price"])
    assert interview.finished
    brief = interview.brief
    assert brief.form == "" and brief.target_length is None
    assert brief.overall_thought == ""
    assert brief.reader_goal == "Learn how to save money."
    assert brief.heading_texts == ("Costs", "Savings")
    assert brief.headings[0].key_points == ()
    assert interview.skipped == [
        "kind_and_length",
        "overall_thought",
        "reader_knows",
        "reader_wants",
        "key_points",
    ]
    assert brief.missing_answers() == ("overall_thought", "key_points")


def test_answering_after_the_end_is_an_error():
    interview = BriefInterview()
    for _ in range(7):
        interview.skip()
    assert interview.finished
    with pytest.raises(RuntimeError):
        interview.answer("more")
    with pytest.raises(RuntimeError):
        interview.skip()


def test_asking_twice_returns_the_same_question():
    interview = BriefInterview()
    assert interview.next_question() == interview.next_question()


def test_source_material_can_be_pasted_at_any_time():
    interview = BriefInterview()
    interview.add_source_material("Late fees average 1.5% a month.")
    interview.skip()
    interview.add_source_material("Entering one invoice takes 12 minutes.")
    interview.add_source_material("   ")
    assert interview.brief.source_material == (
        "Late fees average 1.5% a month.\n\nEntering one invoice takes 12 minutes."
    )
    assert interview.brief.origin_of("source_material") is Origin.SUPPLIED


def test_key_points_without_headings_are_kept_with_the_source_material():
    interview = BriefInterview()
    interview.add_source_material("Some notes.")
    for _ in range(5):
        interview.skip()
    interview.skip()  # no headings
    question = interview.next_question()
    assert question.number == 7 and question.heading is None
    interview.answer("Late fees\nRework")
    assert interview.finished
    material = interview.brief.source_material
    assert material.startswith("Some notes.")
    assert KEY_POINT_NOTES_LABEL in material
    assert "- Late fees\n- Rework" in material
    assert interview.brief.headings == ()


def test_an_answer_replaces_the_starting_brief_and_a_skip_keeps_it():
    start = Brief(form="email", target_length=200).derive(reader_goal="Derived goal")
    interview = BriefInterview(start)
    interview.skip()
    interview.skip()
    interview.answer("The user's goal.")
    brief = interview.brief
    assert brief.form == "email" and brief.target_length == 200
    assert brief.reader_goal == "The user's goal."
    assert brief.origin_of("reader_goal") is Origin.SUPPLIED


@pytest.mark.parametrize(
    ("text", "form", "length"),
    [
        ("An advertorial, about 400 words", "An advertorial", 400),
        ("a blog post of 1,200 words", "a blog post", 1200),
        ("300-500 words, article", "article", 400),
        ("email, 1.5k words", "email", 1500),
        ("white paper 2000", "white paper", 2000),
        ("an article (around 800 words long)", "an article", 800),
        ("A sales letter", "A sales letter", None),
    ],
)
def test_parse_kind_and_length(text, form, length):
    assert parse_kind_and_length(text) == (form, length)


def test_an_unrecognised_first_answer_is_kept_as_the_form():
    interview = BriefInterview()
    interview.answer("two pages")
    assert interview.brief.form == "two pages"
    assert interview.brief.target_length is None


def test_parse_list_strips_bullets_and_numbers_but_not_commas():
    assert parse_list("1. Costs, fees and rework\n* Savings\n\n- Next steps") == [
        "Costs, fees and rework",
        "Savings",
        "Next steps",
    ]
    assert parse_list("One; Two", allow_semicolons=True) == ["One", "Two"]
    assert parse_list("One; Two") == ["One; Two"]
