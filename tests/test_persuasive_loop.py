"""Tests for the writing loop of a persuasive run (specification, Sections 5.4 and 5.5): the
worked example of Table 13 row by row with scripted models, what the Reader and the Writer are
shown, each of the seven rulings, the pause, every fault of Table 11, cancelling, and the bound
on an unattended run. No test calls a real model."""

from __future__ import annotations

import json
import re
from collections import deque
from datetime import UTC, datetime, timedelta

import pytest

from shannon_writer.models.errors import RequestError
from shannon_writer.persuasive import (
    TITLE,
    Actor,
    EntryKind,
    Gap,
    GapSource,
    LoopEnd,
    LoopResult,
    Ordering,
    PartOrigin,
    Pause,
    PauseChoice,
    Phase,
    Proposal,
    ReaderFault,
    ReaderQuestion,
    ReaderRequest,
    ReaderRequestKind,
    ReaderVerdict,
    RecordWriter,
    RulingKind,
    RunState,
    Selection,
    StateError,
    TruthText,
    WriterRoleFault,
    check_invariants,
    editing_plan,
    read_record,
    render_article,
    replay,
    run_ending,
    write_draft,
)
from shannon_writer.persuasive._prompts import load_prompt
from shannon_writer.persuasive.ending import CONCLUSION_PROMPT
from shannon_writer.persuasive.fakes import BAD_REPLY, FakeReader, FakeWriterRole
from shannon_writer.persuasive.loop import (
    REWRITE_SCHEMA,
    RULING_PROMPT,
    RULING_SCHEMA,
    SEGMENT_PROMPT,
    SEGMENT_SCHEMA,
    STRENGTHEN_PROMPT,
    TITLE_PROMPT,
    TITLE_SCHEMA,
)
from shannon_writer.persuasive.parameters import PersuasiveParameters
from shannon_writer.persuasive.reader import reader_prompt
from shannon_writer.persuasive.writer_role import WRITER_PROMPT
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
SHORT = ("t1", "t2", "t5")  # so p1 = t1, p2 = t2, p3 = t5
YES = ReaderVerdict.yes()
START = datetime(2026, 12, 20, 14, 3, 7, tzinfo=UTC)

HEADLINE = "The one frying pan you never have to replace"
STRENGTHENED = "Day to day you wipe the pan dry; the hour of seasoning comes once or twice a year."
# What the Writer wrote from each part of the worked example. None repeats a truth word for
# word or names an identifier, so a test can tell the article from the material behind it.
BODY = {
    "p3": "Keeping the pan up is an hour's job you can do in your own kitchen.",
    "p4": "Rust on the surface scrubs off, and then you season the pan again.",
    "p6": "It cooks on gas, on electric and on induction, and it goes in the oven.",
    "p1": "A nonstick coating wears out with use, and you cannot renew it yourself.",
    "p2": "A cast-iron pan is a single piece of metal with nothing on it to wear off.",
    "p5": "The maker guarantees it for life against cracking.",
}


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        self.now += timedelta(seconds=1)
        return self.now


# ---------------------------------------------------------------------- scripting the Writer


def ruling(kind: str, reason: str = "", **fields) -> dict:
    """A reply to a ruling request, with every field of the schema."""
    reply = {
        "same_as": "",
        "fundamental": kind in ("planned", "accept", "gap"),
        "ruling": kind,
        "reason": reason or f"The reason for {kind}.",
        "part": "",
        "new_parts": [],
        "reorder": [],
        "reorder_reason": "",
    }
    reply.update(fields)
    return reply


def planned(part: str, reason: str = "", **fields) -> dict:
    return ruling("planned", reason, part=part, **fields)


def accept(*truths: str, heading: str = "", **fields) -> dict:
    return ruling("accept", new_parts=[{"truths": list(truths), "heading": heading}], **fields)


def paragraph(part: str, truths, heading: str = "", text: str = "") -> dict:
    """A reply to a segment request."""
    text = text or f"A paragraph written for part {part}."
    return {"heading": heading, "text": text, "truths": list(truths)}


BLOCK = re.compile(r"<([a-z_]+)>\n(.*?)\n</\1>", re.S)


def shown(call) -> dict:
    """The material blocks of a request, as the model was shown them."""
    return {name: json.loads(text) for name, text in BLOCK.findall(call.messages[0].content)}


def request_of(call) -> str:
    """Which of the loop's four requests to the Writer a call is, by its prompt file, or the
    ending's request for the conclusion."""
    for name in (TITLE_PROMPT, RULING_PROMPT, SEGMENT_PROMPT, STRENGTHEN_PROMPT, CONCLUSION_PROMPT):
        if load_prompt(name).strip() in call.system:
            return name
    raise AssertionError("not a request of the writing loop")


class Obedient:
    """A Writer model that does what each request asks: a title, one paragraph from the truths
    of the part it is given, a rewrite of the answer it is shown, and for a ruling the next of
    ``rulings`` (a reply, or a callable that takes the call and returns one), or what ``rule``
    makes of the material when those have run out."""

    def __init__(self, rulings=(), rule=None):
        self.rulings = deque(rulings)
        self.rule = rule

    def __call__(self, call):
        blocks, request = shown(call), request_of(call)
        if request == TITLE_PROMPT:
            return {"title": HEADLINE}
        if request == CONCLUSION_PROMPT:
            return {"text": "Buy the pan once.", "truths": [blocks["truths_used"][0]["id"]]}
        if request == SEGMENT_PROMPT:
            return paragraph(blocks["part"]["id"], [truth["id"] for truth in blocks["truths"]])
        if request == STRENGTHEN_PROMPT:
            answer = blocks["answer"][0]
            return {
                "part": answer["part"],
                "heading": "",
                "text": STRENGTHENED,
                "truths": answer["truths"],
            }
        if self.rulings:
            scripted = self.rulings.popleft()
            return scripted(call) if callable(scripted) else scripted
        assert self.rule is not None, "the Writer was asked for a ruling that was not scripted"
        return self.rule(blocks)


class Harness:
    """A run at agreement, with its record written as ``docs/run-record.md`` says, and a
    scripted Reader and Writer over that record."""

    def __init__(self, tmp_path, truths=AGREED, retries=2, **limits):
        self.path = tmp_path / "record.jsonl"
        self.record = RecordWriter(self.path, Clock())
        self.state = state = RunState(PROJECT, PersuasiveParameters(**limits))
        add = self.record.append
        writer, reader, controller = Actor.WRITER, Actor.READER, Actor.CONTROLLER
        add(
            EntryKind.RUN_START,
            controller,
            {
                "type": "persuasive",
                "project": PROJECT.to_dict(),
                "parameters": state.parameters.to_dict(),
                "models": {"writer": {"model": "fake"}, "reader": {"model": "fake"}},
                "attended": False,
                "fixed": {"benefit": None, "persona": None, "starting_truth": None, "length": None},
            },
        )
        state.select(SELECTION)
        add(EntryKind.SELECTION, writer, SELECTION)
        candidates = list(state.untried)
        start = state.begin_start(truths[0])
        draw = {"start": start, "truth": truths[0], "fixed": False, "candidates": candidates}
        drawn = add(EntryKind.DRAW, controller, draw)
        proposal = Proposal(truths[0], truths, THESIS)
        state.propose(proposal)
        add(EntryKind.PROPOSAL, writer, proposal, [drawn])
        asked = add(
            EntryKind.READER_REQUEST,
            controller,
            ReaderRequest.thesis_request(SOUL, THESIS, PROMISE),
        )
        state.thesis_answer(YES)
        thesis_yes = add(EntryKind.READER_ANSWER, reader, YES, [asked])
        state.order(Ordering(truths))
        add(EntryKind.ORDERING, writer, Ordering(truths), [thesis_yes])
        texts = [TruthText(t.id, t.statement, t.source) for t in map(PROJECT.truth, truths)]
        request = ReaderRequest.truths_request(SOUL, THESIS, PROMISE, texts)
        asked = add(EntryKind.READER_REQUEST, controller, request)
        agreement = state.truths_answer(YES)
        truths_yes = add(EntryKind.READER_ANSWER, reader, YES, [asked])
        self.agreed_at = add(EntryKind.AGREEMENT, controller, agreement, [thesis_yes, truths_yes])
        self.reader = FakeReader(soul_document=SOUL, record=self.record, retries=retries)
        self.writer = FakeWriterRole(record=self.record, retries=retries)

    # Scripting.

    def ask(self, *questions) -> None:
        """Script the Reader's answers to its consultations: a question's text, or None."""
        self.reader.add(*(ReaderQuestion(question) for question in questions))

    def obey(self, *rulings, rule=None, times: int = 80) -> None:
        """Script an obedient Writer that gives ``rulings`` in order."""
        self.writer.add(*[Obedient(rulings, rule)] * times)

    def run(self, **options) -> LoopResult:
        return write_draft(self.state, self.reader, self.writer, self.record, **options)

    # Reading back.

    def entries(self, *kinds: str):
        """The entries the loop wrote, after the agreement."""
        entries = [e for e in read_record(self.path).entries if e.seq > self.agreed_at]
        return [e for e in entries if not kinds or e.kind.value in kinds]

    def kinds(self) -> list[str]:
        return [entry.kind.value for entry in self.entries()]

    def steps(self) -> list[str]:
        """The names of the requests made to the Writer, in order."""
        return [name for name, _file, _payload in self.writer.asked]

    def payloads(self, prompt_file: str) -> list[dict]:
        return [payload for _name, file, payload in self.writer.asked if file == prompt_file]

    def written(self) -> list[str]:
        return [segment.part for segment in self.state.body]

    def same_after_replay(self) -> None:
        """The record replays (RC-4), and ends in the state the run ended in."""
        replayed = replay(read_record(self.path))
        assert replayed.state.to_dict() == self.state.to_dict()
        assert render_article(replayed.state) == render_article(self.state)
        assert check_invariants(replayed.state) == ()


def ids(parts) -> list[str]:
    return [part.id for part in parts]


def article(*paragraphs: str) -> str:
    return "\n\n".join([f"# {HEADLINE}", *paragraphs]) + "\n"


# ---------------------------------------------------------------------- Table 13

# One row per consultation: the Reader's first question, the Writer's reply to the ruling
# request, the ruling, the outline after it, the accepted questions, and the part written next.
TABLE_13 = [
    (
        "Isn't cast iron a lot of work?",
        planned("p3", "The step on seasoning answers it."),
        RulingKind.PLANNED,
        ["p3", "p1", "p2", "p4", "p5"],
        0,
        "p3",
    ),
    (
        "What if it rusts?",
        planned("p4", "The step on rust answers it."),
        RulingKind.PLANNED,
        ["p3", "p4", "p1", "p2", "p5"],
        0,
        "p4",
    ),
    (
        "Will it work on my induction hob?",
        accept("t4", reason="She cooks on induction, and a truth says it works there."),
        RulingKind.ACCEPT,
        ["p3", "p4", "p6", "p1", "p2", "p5"],
        1,
        "p6",
    ),
    (
        "Who founded the company?",
        ruling("reject", "She would believe every step without knowing it."),
        RulingKind.REJECT,
        ["p3", "p4", "p6", "p1", "p2", "p5"],
        1,
        "p1",
    ),
    (
        "Can I cook tomato sauce in it?",
        ruling("gap", "No truth says anything about acidic food."),
        RulingKind.GAP,
        ["p3", "p4", "p6", "p1", "p2", "p5"],
        1,
        "p2",
    ),
    (
        "Isn't it a lot of work to keep up?",
        ruling("strengthen", "It is the first question again.", same_as="q1", fundamental=False),
        RulingKind.STRENGTHEN,
        ["p3", "p4", "p6", "p1", "p2", "p5"],
        1,
        "p5",
    ),
    (None, None, RulingKind.NONE, ["p3", "p4", "p6", "p1", "p2", "p5"], 1, None),
]
TRUTH_OF = {"p1": "t7", "p2": "t1", "p3": "t2", "p4": "t3", "p5": "t5", "p6": "t4"}
EFFECTS = {
    RulingKind.PLANNED: ["outline_change"],
    RulingKind.ACCEPT: ["outline_change"],
    RulingKind.GAP: ["gap"],
    RulingKind.STRENGTHEN: ["rewrite"],
}


def worked_example(tmp_path) -> Harness:
    """The worked example with every reply scripted in the order it is asked for: the title,
    then for each row the ruling, the rewrite a strengthen asks for, and the next segment."""
    run = Harness(tmp_path)
    run.ask(*(row[0] for row in TABLE_13))
    replies: list[dict] = [{"title": HEADLINE}]
    for _question, reply, kind, _outline, _accepted, next_part in TABLE_13:
        if reply is not None:
            replies.append(reply)
        if kind is RulingKind.STRENGTHEN:
            replies.append({"part": "p3", "heading": "", "text": STRENGTHENED, "truths": ["t2"]})
        if next_part is not None:
            replies.append(paragraph(next_part, [TRUTH_OF[next_part]], text=BODY[next_part]))
    run.writer.add(*replies)
    return run


def test_the_worked_example_of_table_13_row_by_row(tmp_path):
    run = worked_example(tmp_path)
    result = run.run()

    assert result == LoopResult(LoopEnd.FINISHED)
    assert result.finished and not result.cut_short and not result.wrapped_up
    state = run.state

    # Before the first consultation: the starting outline, which names the agreement, then
    # the title, a statement of the promise that rests on no truth (NG-8, WL-1).
    entries = run.entries()
    start, title = entries[0], entries[1]
    assert (start.kind, start.actor, start.refs) == (
        EntryKind.OUTLINE_CHANGE,
        Actor.CONTROLLER,
        (run.agreed_at,),
    )
    assert start.data["change"] == "start" and start.data["pointer"] == 0
    assert [(p["id"], p["truths"]) for p in start.data["outline"]] == [
        (f"p{n}", [truth]) for n, truth in enumerate(AGREED, start=1)
    ]
    assert (title.kind, title.actor) == (EntryKind.SEGMENT, Actor.WRITER)
    assert title.data == {"part": TITLE, "heading": None, "text": HEADLINE, "truths": []}

    # One group of entries per consultation, each beginning with the request to the Reader.
    rows: list[list] = []
    for entry in entries[2:]:
        if entry.kind is EntryKind.READER_REQUEST:
            rows.append([])
        rows[-1].append(entry)
    assert len(rows) == len(TABLE_13) == 7

    replayed = replay(read_record(run.path))
    paragraphs: list[str] = []
    latest: dict[str, int] = {}
    for k, (row, (asked, _reply, kind, outline, accepted, next_part)) in enumerate(
        zip(rows, TABLE_13, strict=True)
    ):
        request, answer, ruled, *rest = row
        expected = ["reader_request", "reader_answer", "ruling", *EFFECTS.get(kind, [])]
        expected += ["segment"] if next_part else []
        assert [entry.kind.value for entry in row] == expected, f"row {k}"

        # WL-2: the Reader is shown the whole article so far, and nothing of the run's workings.
        assert request.data["kind"] == "question" and request.data["truths"] == []
        assert request.data["text"] == article(*paragraphs), f"row {k}"
        assert (answer.data, answer.refs) == ({"question": asked}, (request.seq,))

        # The ruling of the row, by the Writer; none is the Controller's (Table 7).
        assert ruled.data["kind"] == kind.value and ruled.refs == (answer.seq,)
        assert ruled.actor is (Actor.CONTROLLER if asked is None else Actor.WRITER)
        assert ruled.data["question"] == (None if asked is None else f"q{k + 1}")
        after = replayed.after(ruled.seq)
        assert (ids(after.outline), after.pointer, after.accepted) == (outline, k, accepted)
        for effect in rest[: len(rest) - bool(next_part)]:
            assert effect.refs[-1] == ruled.seq

        if kind is RulingKind.STRENGTHEN:
            # RU-3: the segment that answered question 1 is rewritten in its place.
            rewrite = rest[0]
            assert rewrite.data == {
                "part": "p3",
                "cause": "strengthen",
                "heading": None,
                "text": STRENGTHENED,
                "truths": ["t2"],
            }
            assert (rewrite.refs, rewrite.actor) == ((latest["p3"], ruled.seq), Actor.WRITER)
            paragraphs[0] = STRENGTHENED
        if next_part is not None:
            # WL-3: exactly one segment, from the first planned part.
            segment = row[-1]
            assert segment.data == {
                "part": next_part,
                "heading": None,
                "text": BODY[next_part],
                "truths": [TRUTH_OF[next_part]],
            }
            assert outline[k] == next_part
            latest[next_part] = segment.seq
            paragraphs.append(BODY[next_part])

    # x = 1, and n = n0 + x = 6 body segments after n + 1 = 7 consultations.
    assert (state.accepted, len(state.body), state.consultations) == (1, 6, 7)
    assert not state.planned and state.consulting and state.phase is Phase.WRITING
    assert render_article(state) == article(*paragraphs)
    # Three segments answer the question asked just before them; three carry proof steps.
    assert [(s.part, s.origin, s.answers) for s in state.body] == [
        ("p3", PartOrigin.PROOF, ("q1",)),
        ("p4", PartOrigin.PROOF, ("q2",)),
        ("p6", PartOrigin.ANSWER, ("q3",)),
        ("p1", PartOrigin.PROOF, ()),
        ("p2", PartOrigin.PROOF, ()),
        ("p5", PartOrigin.PROOF, ()),
    ]
    assert [(q.id, q.kind) for q in state.questions] == [
        ("q1", RulingKind.PLANNED),
        ("q2", RulingKind.PLANNED),
        ("q3", RulingKind.ACCEPT),
        ("q4", RulingKind.REJECT),
        ("q5", RulingKind.GAP),
        ("q6", RulingKind.STRENGTHEN),
    ]
    assert state.question("q6").earlier == "q1" and state.question("q1").strengthened
    assert state.question("q4").reason == "She would believe every step without knowing it."
    assert state.gaps == (Gap(GapSource.RULING, "Can I cook tomato sauce in it?", "q5"),)
    assert check_invariants(state) == ()


def test_the_worked_example_makes_the_requests_of_section_9_2(tmp_path):
    run = worked_example(tmp_path)
    run.run()

    # The Reader: one consultation per segment and one after the last, n + 1 = 7.
    assert len(run.reader.requests) == len(run.reader.model.calls) == 7
    assert {request.kind for request in run.reader.requests} == {ReaderRequestKind.QUESTION}
    # The Writer: the title, six rulings (none is not asked for), six segments and one rewrite.
    # With the selection, three negotiation requests and the conclusion that makes W = 19.
    assert run.steps() == [
        "segment",
        *["ruling", "segment"] * 5,
        "ruling",
        "rewrite",
        "segment",
    ]
    assert len(run.writer.asked) == len(run.writer.model.calls) == 14
    assert run.reader.model.remaining == 0 and run.writer.model.remaining == 0
    assert not run.entries("retry", "fault")


def test_the_record_of_the_worked_example_replays_to_the_same_state(tmp_path):
    run = worked_example(tmp_path)
    run.run()
    run.same_after_replay()

    # The ending can go straight on: the conclusion is accepted, and the record still replays.
    assert run.state.planned == () and run.state.open_question is None


def test_the_starting_outline_names_the_agreement_it_is_given(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask(None, None, None, None)
    run.obey()
    run.run(agreement_seq=3)
    assert run.entries("outline_change")[0].refs == (3,)


def test_a_draft_is_written_only_on_agreement(tmp_path):
    record = RecordWriter(tmp_path / "record.jsonl", Clock())
    state = RunState(PROJECT)
    reader = FakeReader(soul_document=SOUL, record=record)
    with pytest.raises(StateError) as caught:
        write_draft(state, reader, FakeWriterRole(record=record), record)
    assert caught.value.rule == "NG-8"
    assert not reader.requests and record.last_seq == 0


# ---------------------------------------------------------------------- what each role is shown


def test_no_reader_request_in_the_loop_holds_the_outline_a_truth_or_an_earlier_question(tmp_path):
    run = worked_example(tmp_path)
    run.run()

    earlier: list[str] = []
    reasons = [row[1]["reason"] for row in TABLE_13 if row[1] is not None]
    systems = set()
    for request, call, row in zip(
        run.reader.requests, run.reader.model.calls, TABLE_13, strict=True
    ):
        # Table 6: the soul document, the thesis, the promise and the article so far.
        assert (request.kind, request.truths) == (ReaderRequestKind.QUESTION, ())
        assert (request.soul_document, request.thesis, request.promise) == (SOUL, THESIS, PROMISE)
        assert len(call.messages) == 1  # one new conversation per request (RL-2)
        user = call.messages[0].content
        assert user == reader_prompt(request).user
        assert list(shown(call)) == ["soul_document", "thesis", "promise", "article_so_far"]
        assert shown(call)["article_so_far"] == request.text
        systems.add(call.system)

        sent = call.system + user
        for truth in PROJECT.truths:  # no truth, by its statement or its source
            assert truth.statement not in sent
        assert "Guarantee card" not in sent
        for benefit in PROJECT.benefits:
            assert benefit.statement not in sent
        assert not re.search(r"\b[pqt]\d\b", sent)  # no part, question or truth identifier
        for word in ("outline", "planned", "ruling", "proof step", "question_log"):
            assert word not in sent
        for question in earlier:  # none of its own earlier questions
            assert question not in sent
        for reason in reasons:  # and none of the Writer's reasons
            assert reason not in sent
        if row[0] is not None:
            earlier.append(row[0])
    assert len(systems) == 1  # the same fixed system prompt every time


def test_the_ruling_request_shows_the_writer_everything_the_run_holds(tmp_path):
    run = worked_example(tmp_path)
    run.run()

    # The sixth ruling request: consultation 5, where the first question comes back.
    payload = run.payloads(RULING_PROMPT)[5]
    assert list(payload) == [
        "soul_document",
        "promise",
        "thesis",
        "truths",
        "outline",
        "question_log",
        "article_so_far",
        "limits",
        "question",
    ]
    assert (payload["soul_document"], payload["promise"], payload["thesis"]) == (
        SOUL,
        PROMISE,
        THESIS,
    )
    # Every truth of the project, the unused one included, marked with its use.
    assert [(t["id"], t["used"]) for t in payload["truths"]] == [
        ("t1", "written"),
        ("t2", "written"),
        ("t3", "written"),
        ("t4", "written"),
        ("t5", "planned"),
        ("t6", "no"),
        ("t7", "written"),
    ]
    assert payload["truths"][4] == {
        "id": "t5",
        "statement": "The maker guarantees the pan for life against cracking.",
        "source": "Guarantee card",
        "used": "planned",
    }
    assert "source" not in payload["truths"][0]
    # The outline: what is written, in written order, and what is planned.
    assert payload["outline"]["written"] == [
        {"part": "p3", "kind": "proof step", "rests_on": ["t2"], "answers": ["q1"], "heading": ""},
        {"part": "p4", "kind": "proof step", "rests_on": ["t3"], "answers": ["q2"], "heading": ""},
        {"part": "p6", "kind": "answer", "rests_on": ["t4"], "answers": ["q3"], "heading": ""},
        {"part": "p1", "kind": "proof step", "rests_on": ["t7"], "answers": [], "heading": ""},
        {"part": "p2", "kind": "proof step", "rests_on": ["t1"], "answers": [], "heading": ""},
    ]
    assert payload["outline"]["planned"] == [
        {
            "part": "p5",
            "kind": "proof step",
            "truths": [
                {
                    "id": "t5",
                    "statement": "The maker guarantees the pan for life against cracking.",
                    "source": "Guarantee card",
                }
            ],
            "answers": [],
            "heading": "",
        }
    ]
    # The question log: every earlier question with its ruling and reason, and what a repeat
    # of it would be ruled (RU-2).
    assert payload["question_log"] == [
        {
            "id": "q1",
            "question": "Isn't cast iron a lot of work?",
            "asked_after": "title",
            "ruling": "planned",
            "reason": "The step on seasoning answers it.",
            "answered_by": ["p3"],
            "answer_written": True,
            "strengthened": False,
            "if_asked_again": "strengthen",
        },
        {
            "id": "q2",
            "question": "What if it rusts?",
            "asked_after": "p3",
            "ruling": "planned",
            "reason": "The step on rust answers it.",
            "answered_by": ["p4"],
            "answer_written": True,
            "strengthened": False,
            "if_asked_again": "strengthen",
        },
        {
            "id": "q3",
            "question": "Will it work on my induction hob?",
            "asked_after": "p4",
            "ruling": "accept",
            "reason": "She cooks on induction, and a truth says it works there.",
            "answered_by": ["p6"],
            "answer_written": True,
            "strengthened": False,
            "if_asked_again": "strengthen",
        },
        {
            "id": "q4",
            "question": "Who founded the company?",
            "asked_after": "p6",
            "ruling": "reject",
            "reason": "She would believe every step without knowing it.",
            "if_asked_again": "repeat",
        },
        {
            "id": "q5",
            "question": "Can I cook tomato sauce in it?",
            "asked_after": "p1",
            "ruling": "gap",
            "reason": "No truth says anything about acidic food.",
            "if_asked_again": "repeat",
        },
    ]
    assert payload["article_so_far"] == article(*(BODY[p] for p in ("p3", "p4", "p6", "p1", "p2")))
    assert payload["limits"] == {"new_parts_at_most": 1}
    assert payload["question"] == {"id": "q6", "question": "Isn't it a lot of work to keep up?"}

    # What was sent is that material, block by block, under the Writer's two prompt files.
    call = [c for c in run.writer.model.calls if request_of(c) == RULING_PROMPT][5]
    assert shown(call) == payload
    assert call.system == "\n\n".join(
        load_prompt(name).strip() for name in (WRITER_PROMPT, RULING_PROMPT)
    )
    assert call.json_schema == RULING_SCHEMA

    # At the first consultation there is no earlier question and nothing is written.
    first = run.payloads(RULING_PROMPT)[0]
    assert first["question_log"] == [] and first["outline"]["written"] == []
    assert [part["part"] for part in first["outline"]["planned"]] == ["p1", "p2", "p3", "p4", "p5"]
    assert first["article_so_far"] == article()


def test_the_ruling_prompt_puts_the_rulings_of_table_7_in_the_order_they_are_tested():
    prompt = load_prompt(RULING_PROMPT)
    flat = " ".join(prompt.split())

    # The six rulings the Writer may give, numbered in the order of Table 7.
    numbered = re.findall(r'^(\d)\. "(\w+)"', prompt, re.M)
    assert numbered == [
        (str(number), kind.value)
        for number, kind in enumerate([k for k in RulingKind if k is not RulingKind.NONE], 1)
    ]
    # Is it a repeat, then is it fundamental, and only then what can answer it (RU-1, RU-2).
    tests = [flat.index(f"Test {n}.") for n in (1, 2, 3)]
    marks = [flat.index(f'{n}. "') for n in range(1, 7)]
    assert tests[0] < marks[0] < marks[1] < tests[1] < marks[2] < tests[2] < marks[3]
    assert marks == sorted(marks)
    # RU-4, in the words of the specification.
    assert (
        "A question is fundamental if, left unanswered, this reader would withhold belief in a "
        "truth that is used, in the step from the truths to the thesis, or in the step from the "
        "thesis to the benefit."
    ) in flat
    # The condition of each ruling (Table 7), and RU-7: a gap is not answered.
    for words in (
        "it was ruled accept or planned, its answer is written, and that answer has not been "
        "strengthened before",
        '"repeat" in every other case',
        '"reject" if the question is not fundamental',
        '"planned" if a part listed under "planned" in <outline> answers it',
        '"accept" if no planned part answers it and truths in <truths> can',
        '"gap" if no truths in <truths> can answer it. Do not answer it',
    ):
        assert words in flat, words
    # Every block the request carries is explained.
    for block in (
        "soul_document",
        "promise",
        "thesis",
        "truths",
        "outline",
        "question_log",
        "article_so_far",
        "limits",
        "question",
    ):
        assert f"<{block}>" in prompt


def test_the_title_the_segment_and_the_strengthen_requests(tmp_path):
    run = worked_example(tmp_path)
    run.run()

    # The title is a statement of the promise: the Writer is shown no truth and no thesis, so
    # it has no fact to claim (WL-1).
    (title,) = run.payloads(TITLE_PROMPT)
    assert title == {"soul_document": SOUL, "promise": PROMISE}
    calls = run.writer.model.calls
    assert calls[0].json_schema == TITLE_SCHEMA

    # A segment: the part, the truths it names, the article so far, and the truths already
    # used. The first one answers the question the part was moved up for.
    segments = run.payloads(SEGMENT_PROMPT)
    assert len(segments) == 6
    assert segments[0] == {
        "soul_document": SOUL,
        "promise": PROMISE,
        "thesis": THESIS,
        "article_so_far": article(),
        "part": {
            "id": "p3",
            "purpose": "proof step",
            "answers": ["Isn't cast iron a lot of work?"],
            "heading": "",
        },
        "truths": [{"id": "t2", "statement": PROJECT.truth("t2").statement}],
        "earlier_truths": [],
    }
    assert segments[2]["part"] == {
        "id": "p6",
        "purpose": "answer",
        "answers": ["Will it work on my induction hob?"],
        "heading": "",
    }
    assert segments[3]["part"]["answers"] == []  # a proof step nothing moved
    assert [t["id"] for t in segments[3]["earlier_truths"]] == ["t2", "t3", "t4"]
    assert segments[3]["article_so_far"] == article(BODY["p3"], BODY["p4"], BODY["p6"])
    assert calls[2].json_schema == SEGMENT_SCHEMA

    # The strengthen request: both wordings of the question, the answer to rewrite, and every
    # truth of the project to rewrite it from.
    (strengthen,) = run.payloads(STRENGTHEN_PROMPT)
    assert list(strengthen) == [
        "soul_document",
        "promise",
        "thesis",
        "truths",
        "article_so_far",
        "earlier_question",
        "question",
        "reason",
        "answer",
    ]
    assert strengthen["earlier_question"] == {
        "id": "q1",
        "question": "Isn't cast iron a lot of work?",
    }
    assert strengthen["question"] == {"id": "q6", "question": "Isn't it a lot of work to keep up?"}
    assert strengthen["reason"] == "It is the first question again."
    assert strengthen["answer"] == [
        {"part": "p3", "heading": "", "text": BODY["p3"], "truths": ["t2"]}
    ]
    assert len(strengthen["truths"]) == len(PROJECT.truths)
    rewrite_call = next(c for c in calls if request_of(c) == STRENGTHEN_PROMPT)
    assert rewrite_call.json_schema == REWRITE_SCHEMA

    # Every request to the Writer opens with writer.md, the role and the honesty rule.
    opening = load_prompt(WRITER_PROMPT).strip()
    assert all(call.system.startswith(opening) for call in calls)


# ---------------------------------------------------------------------- the seven rulings


def test_none_is_recorded_without_a_request_to_the_writer(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask(None, None, None, None)
    run.obey()
    result = run.run()

    assert result.finished and run.written() == ["p1", "p2", "p3"]
    assert run.steps() == ["segment"] * 4  # the title and three segments: no ruling request
    rulings = run.entries("ruling")
    assert len(rulings) == 4 == run.state.consultations
    for entry in rulings:
        assert entry.actor is Actor.CONTROLLER
        assert entry.data["kind"] == "none" and entry.data["question"] is None
        assert entry.data["reason"] == "The Reader had no question."
    assert run.state.questions == ()
    run.same_after_replay()


def test_planned_moves_the_part_up_and_records_the_move(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask("Is it guaranteed?", None, None, None)
    run.obey(planned("p3"))
    run.run()

    assert run.written() == ["p3", "p1", "p2"]
    assert run.kinds()[2:7] == [
        "reader_request",
        "reader_answer",
        "ruling",
        "outline_change",
        "segment",
    ]
    (start, move) = run.entries("outline_change")
    (ruled,) = [e for e in run.entries("ruling") if e.actor is Actor.WRITER]
    assert (move.data["change"], move.data["parts"], move.refs) == ("move", ["p3"], (ruled.seq,))
    assert ruled.data == {
        "kind": "planned",
        "question": "q1",
        "reason": "The reason for planned.",
        "earlier": None,
        "part": "p3",
        "new_parts": [],
    }
    assert run.state.body[0].answers == ("q1",)
    run.same_after_replay()


def test_accept_adds_an_answer_part_to_be_written_next(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask("Will it work on induction?", None, None, None, None)
    run.obey(accept("t4", "t6"))
    run.run()

    assert run.written() == ["p4", "p1", "p2", "p3"] and run.state.accepted == 1
    (start, added) = run.entries("outline_change")
    assert (added.data["change"], added.data["parts"], added.data["pointer"]) == ("add", ["p4"], 0)
    assert added.data["outline"][0] == {
        "id": "p4",
        "origin": "answer",
        "truths": ["t4", "t6"],
        "question": "q1",
        "heading": None,
    }
    # WL-5: an answer's truths come from anywhere in the project, not only the agreed ones.
    assert run.state.body[0].truths == ("t4", "t6")
    assert run.state.body[0].origin is PartOrigin.ANSWER
    assert not run.entries("pause")  # one accepted question is no multiple of twenty
    run.same_after_replay()


def test_an_answer_part_may_carry_a_heading_which_is_written_with_its_segment(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask("Will it work on induction?", None, None, None, None)
    # The obedient Writer gives no heading of its own, so the part's wording is used (WL-7).
    run.obey(accept("t4", heading="On an induction hob"))
    run.run()

    assert run.state.body[0].heading == "On an induction hob"
    assert run.payloads(SEGMENT_PROMPT)[0]["part"]["heading"] == "On an induction hob"
    assert render_article(run.state).startswith(
        f"# {HEADLINE}\n\n## On an induction hob\n\nA paragraph written for part p4."
    )
    assert run.entries("segment")[1].data["heading"] == "On an induction hob"
    run.same_after_replay()


def test_the_writer_may_reword_the_heading_and_not_give_one_to_a_proof_step(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask("Will it work on induction?", None, None, None, None)
    run.writer.add(
        {"title": HEADLINE},
        accept("t4", heading="On an induction hob"),
        paragraph("p4", ["t4"], heading="Yes, on induction too"),
        paragraph("p1", ["t1"], heading="A heading nobody planned"),  # refused: WL-7
        paragraph("p1", ["t1"]),
    )
    run.obey()
    run.run()

    assert [s.heading for s in run.state.body] == ["Yes, on induction too", None, None, None]
    (retry,) = run.entries("retry")
    assert retry.data["step"] == "segment" and retry.data["error"].startswith("WL-7: ")
    run.same_after_replay()


def test_reject_and_gap_add_nothing_and_a_gap_is_recorded(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask("Who founded the company?", "Can I cook tomato sauce in it?", None, None)
    run.obey(ruling("reject"), ruling("gap"))
    run.run()

    assert run.written() == ["p1", "p2", "p3"] and run.state.accepted == 0
    assert len(run.entries("outline_change")) == 1  # the starting outline only
    (gap,) = run.entries("gap")
    gap_ruling = run.entries("ruling")[1]
    assert (gap.actor, gap.refs) == (Actor.CONTROLLER, (gap_ruling.seq,))
    assert gap.data == {
        "source": "ruling",
        "question": "q2",
        "text": "Can I cook tomato sauce in it?",
    }
    # RU-7: the gap is not answered. No segment names the question as the one it answers.
    assert all("q2" not in segment.answers for segment in run.state.body)
    assert [q.kind for q in run.state.questions] == [RulingKind.REJECT, RulingKind.GAP]
    run.same_after_replay()


def test_repeat_leaves_the_earlier_ruling_standing(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask("Who founded the company?", "Who started the firm?", None, None)
    run.obey(ruling("reject"), ruling("repeat", same_as="q1", fundamental=False))
    run.run()

    assert run.written() == ["p1", "p2", "p3"]
    second = run.state.question("q2")
    assert (second.kind, second.earlier) == (RulingKind.REPEAT, "q1")
    assert run.kinds().count("outline_change") == 1 and not run.entries("gap", "rewrite")
    # The second ruling request showed what a repeat of the first question would be ruled.
    log = run.payloads(RULING_PROMPT)[1]["question_log"]
    assert [(entry["id"], entry["if_asked_again"]) for entry in log] == [("q1", "repeat")]
    run.same_after_replay()


def test_a_question_that_returns_is_strengthened_once_and_then_ruled_repeat(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask("Is it a lot of work?", "Isn't it hard to keep up?", "How much upkeep is it?", None)
    again = {"same_as": "q1", "fundamental": False}
    run.obey(planned("p2"), ruling("strengthen", **again), ruling("repeat", **again))
    run.run()

    assert run.written() == ["p2", "p1", "p3"]
    assert [q.kind for q in run.state.questions] == [
        RulingKind.PLANNED,
        RulingKind.STRENGTHEN,
        RulingKind.REPEAT,
    ]
    assert run.state.body[0].text == STRENGTHENED and len(run.entries("rewrite")) == 1
    # The rewrite comes after its ruling and before the next segment.
    assert run.kinds()[7:12] == ["reader_request", "reader_answer", "ruling", "rewrite", "segment"]
    # The log told the Writer which ruling a repeat would get, before and after the rewrite.
    logs = [payload["question_log"] for payload in run.payloads(RULING_PROMPT)]
    assert logs[1][0]["if_asked_again"] == "strengthen"
    assert (logs[2][0]["strengthened"], logs[2][0]["if_asked_again"]) == (True, "repeat")
    assert logs[2][1] == {
        "id": "q2",
        "question": "Isn't it hard to keep up?",
        "asked_after": "p2",
        "ruling": "strengthen",
        "reason": "The reason for strengthen.",
        "same_as": "q1",
    }
    assert run.steps() == [
        "segment",
        "ruling",
        "segment",
        "ruling",
        "rewrite",
        "segment",
        "ruling",
        "segment",
    ]
    run.same_after_replay()


def test_a_repeat_while_the_answer_is_still_planned_is_ruled_repeat(tmp_path):
    run = Harness(tmp_path, SHORT, answers_per_question=2)
    run.ask("Will it work on induction?", "And on my induction hob?", None, None, None, None)
    two = ruling("accept", new_parts=[{"truths": ["t4"], "heading": ""}, {"truths": ["t6"]}])
    run.obey(two, ruling("repeat", same_as="q1", fundamental=False))
    run.run()

    assert run.written() == ["p4", "p5", "p1", "p2", "p3"]
    entry = run.payloads(RULING_PROMPT)[1]["question_log"][0]
    assert (entry["answered_by"], entry["answer_written"]) == (["p4", "p5"], False)
    assert entry["if_asked_again"] == "repeat"  # the rest of the answer is on its way
    assert run.payloads(RULING_PROMPT)[0]["limits"] == {"new_parts_at_most": 2}
    run.same_after_replay()


def test_after_an_accept_the_writer_may_reorder_the_planned_parts(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask("Will it work on induction?", None, None, None, None)
    run.obey(
        accept("t4", reorder=["p3", "p1", "p2"], reorder_reason="The guarantee settles it best.")
    )
    run.run()

    assert run.written() == ["p4", "p3", "p1", "p2"]
    ruled = run.entries("ruling")[0]
    (start, added, reordered) = run.entries("outline_change")
    assert (added.data["change"], reordered.data["change"]) == ("add", "reorder")
    assert reordered.data["reason"] == "The guarantee settles it best."
    assert [p["id"] for p in reordered.data["outline"]] == ["p4", "p3", "p1", "p2"]
    assert added.refs == reordered.refs == (ruled.seq,)
    assert run.kinds()[4:8] == ["ruling", "outline_change", "outline_change", "segment"]
    run.same_after_replay()


def test_an_order_that_changes_nothing_is_not_recorded_as_a_reorder(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask("Will it work on induction?", None, None, None, None)
    run.obey(accept("t4", reorder=["p1", "p2", "p3"]))
    run.run()
    assert [e.data["change"] for e in run.entries("outline_change")] == ["start", "add"]
    assert run.written() == ["p4", "p1", "p2", "p3"]


# ---------------------------------------------------------------------- replies that break a rule


def test_a_planned_ruling_that_names_a_written_part_is_asked_for_again(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask("Is it a lot of work?", "What about the guarantee?", None, None)
    # The second ruling names p2, which is written by then; the Writer is told and names p3.
    run.obey(planned("p2"), planned("p2"), planned("p3"))
    result = run.run()

    assert result == LoopResult(LoopEnd.FINISHED)
    assert run.written() == ["p2", "p3", "p1"]
    (retry,) = run.entries("retry")
    assert retry.data["role"] == "writer" and retry.data["step"] == "ruling"
    assert retry.data["attempt"] == 1
    assert retry.data["error"] == (
        "PI-1: a planned ruling names part p2, which is already written; written parts never "
        "move (WL-4)"
    )
    assert json.loads(retry.data["output"])["part"] == "p2"
    # A retry is not a new consultation: one request to the Reader, one ruling entry.
    assert run.steps().count("ruling") == 2 and len(run.entries("ruling")) == 4
    assert run.state.consultations == 4 and len(run.reader.requests) == 4
    assert [e.kind.value for e in run.entries()][7:11] == [
        "reader_request",
        "reader_answer",
        "retry",
        "ruling",
    ]
    # The Writer was asked again in the same conversation, with its reply and the reason.
    again = run.writer.model.calls[4]
    assert [message.role for message in again.messages] == ["user", "assistant", "user"]
    assert "already written" in again.messages[2].content
    assert not run.entries("fault")
    run.same_after_replay()


@pytest.mark.parametrize(
    ("bad", "problem"),
    [
        (
            ruling("accept", fundamental=False, new_parts=[{"truths": ["t4"]}]),
            "fundamental is false",
        ),
        (ruling("reject", fundamental=True), "fundamental is true"),
        (ruling("gap", fundamental="yes"), "fundamental must be true or false"),
        (ruling("accept", same_as="q1", new_parts=[{"truths": ["t4"]}]), "same_as says"),
        (ruling("repeat"), "name that question in same_as"),
        (ruling("strengthen", same_as="q7"), "q7, which is not a question in the log"),
        (ruling("repeat", same_as="q2"), "name q1, the first asking"),
        (ruling("repeat", same_as="q3"), "a question cannot repeat itself"),
        (ruling("strengthen", same_as="q1"), "RU-3: question q1 was ruled reject"),
        (ruling("none"), "none is recorded when the Reader has no question"),
        (ruling("maybe"), "is not one of: strengthen, repeat, reject, planned, accept, gap"),
        (planned("p9"), "PI-1: the ruling names part p9, which does not exist"),
        (planned(""), "part (the planned part to move)"),
        (ruling("accept"), "accept needs at least one new part"),
        (accept("t9"), "PI-1: a new part names t9"),
        (accept("t4", "t4"), "names t4 more than once"),
        (ruling("accept", new_parts=[{"truths": ["t4"]}, {"truths": ["t6"]}]), "RU-6: "),
        (ruling("reject", new_parts=[{"truths": ["t4"]}]), "only accept adds new parts"),
        (ruling("reject", part="p3"), "only planned names a part to move"),
        (ruling("gap", reason="  "), "reason is empty"),
        (planned("p3", reorder=["p3"]), "only an accept may reorder"),
        (accept("t4", reorder=["p3"]), "must name every planned part exactly once"),
        (accept("t4", reorder=["p3", "p3", "p4"]), "must name every planned part exactly once"),
        (accept("t4", reorder=["p4", "p3"]), "say why in reorder_reason"),
        (ruling("gap", new_parts="none"), "new_parts must be a list"),
        (["gap"], "the reply must be a JSON object"),
    ],
)
def test_a_ruling_that_is_not_well_formed_is_refused_and_asked_for_again(tmp_path, bad, problem):
    # Two questions are ruled first: q1 is rejected and q2 is its repeat. The bad reply is to
    # the third question, with p3 and p4 planned; a gap ruling follows it.
    run = Harness(tmp_path, ("t1", "t2", "t5", "t3"))
    run.ask("Who founded it?", "Who started it?", "Does the handle get hot?", None, None, None)
    seen: list[dict] = []

    def seeing(reply):
        """Give ``reply``, noting the state of the run as the request arrives."""

        def scripted(call):
            seen.append(run.state.to_dict())
            return reply

        return scripted

    run.obey(
        ruling("reject"),
        ruling("repeat", same_as="q1", fundamental=False),
        seeing(bad),
        seeing(ruling("gap")),
    )
    result = run.run()

    assert result == LoopResult(LoopEnd.FINISHED)
    (retry,) = run.entries("retry")
    assert problem in retry.data["error"], retry.data["error"]
    assert (retry.data["step"], retry.data["attempt"]) == ("ruling", 1)
    # The refused reply changed nothing: the second attempt found the state the first one did.
    assert len(seen) == 2 and seen[0] == seen[1] and seen[0]["open_question"] == "q3"
    third = run.state.question("q3")
    assert third.kind is RulingKind.GAP and run.state.accepted == 0
    assert run.written() == ["p1", "p2", "p3", "p4"]
    run.same_after_replay()


@pytest.mark.parametrize(
    ("bad", "problem"),
    [
        ({"heading": "", "text": "It weighs little.", "truths": ["t6"]}, "t6, which was not shown"),
        ({"heading": "", "text": "It is old.", "truths": ["t9"]}, "t9, which was not shown"),
        (
            {"heading": "", "text": "As said before.", "truths": ["t1"]},
            "at least one of the part's",
        ),
        ({"heading": "", "text": "No truths.", "truths": []}, "truths is empty"),
        ({"heading": "", "text": "", "truths": ["t2"]}, "text is empty"),
        ({"heading": "", "text": "One.\n\nTwo.", "truths": ["t2"]}, "WL-3: "),
        ({"heading": "", "text": "- a list", "truths": ["t2"]}, "WL-3: "),
        ({"heading": "", "text": "Fine.", "truths": "t2"}, "truths must be a list of identifiers"),
        ({"heading": 3, "text": "Fine.", "truths": ["t2"]}, "heading must be text"),
        (["Just a paragraph."], "the reply must be a JSON object"),
    ],
)
def test_a_segment_that_is_not_well_formed_is_refused_and_asked_for_again(tmp_path, bad, problem):
    run = Harness(tmp_path, SHORT)
    run.ask(None, None, None, None)
    good = {"heading": "", "text": "The second paragraph.", "truths": ["t2", "t1"]}
    run.writer.add({"title": HEADLINE}, paragraph("p1", ["t1"]), bad, good)
    run.obey()
    result = run.run()

    assert result.finished
    (retry,) = run.entries("retry")
    assert problem in retry.data["error"], retry.data["error"]
    assert retry.data["step"] == "segment"
    # The second segment rests on its part's truth and on one the article already rests on.
    assert run.state.body[1].truths == ("t2", "t1")
    assert [s.text for s in run.state.body][1] == "The second paragraph."
    run.same_after_replay()


@pytest.mark.parametrize(
    ("bad", "problem"),
    [
        ({"title": ""}, "text is empty"),
        ({"title": "# A marked title"}, "WL-7: "),
        ({"title": "Two\nlines"}, "WL-7: "),
        ({"headline": "Wrong key"}, "text is empty"),
    ],
)
def test_a_title_that_is_not_well_formed_is_refused_and_asked_for_again(tmp_path, bad, problem):
    run = Harness(tmp_path, SHORT)
    run.ask(None, None, None, None)
    run.writer.add(bad)
    run.obey()
    assert run.run().finished
    (retry,) = run.entries("retry")
    assert problem in retry.data["error"] and run.state.title == HEADLINE


def test_a_strengthened_answer_that_is_not_well_formed_is_asked_for_again(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask("Is it a lot of work?", "Isn't it hard to keep up?", None, None)
    run.writer.add(
        {"title": HEADLINE},
        planned("p2"),
        paragraph("p2", ["t2"]),
        ruling("strengthen", same_as="q1", fundamental=False),
        {"part": "p1", "heading": "", "text": STRENGTHENED, "truths": ["t2"]},  # not the answer
        {"part": "p2", "heading": "Upkeep", "text": STRENGTHENED, "truths": ["t2"]},  # WL-7
        {"part": "", "heading": "", "text": STRENGTHENED, "truths": ["t2", "t3"]},
    )
    run.obey()
    result = run.run()

    assert result.finished
    errors = [entry.data["error"] for entry in run.entries("retry")]
    assert len(errors) == 2 and "is not the paragraph to rewrite; name one of: p2" in errors[0]
    assert errors[1].startswith("WL-7: ")
    # With one answer to rewrite, the part need not be named. Its new truths are recorded.
    (rewrite,) = run.entries("rewrite")
    assert (rewrite.data["part"], rewrite.data["truths"]) == ("p2", ["t2", "t3"])
    assert run.state.body[0].truths == ("t2", "t3")
    run.same_after_replay()


# ---------------------------------------------------------------------- the pause


def pausing(tmp_path, pause_every=2) -> Harness:
    """A run whose Reader asks about induction, then about rust, and whose Writer accepts both:
    with ``pause_every`` 2 the second accept brings the run to its pause."""
    run = Harness(tmp_path, SHORT, pause_every=pause_every)
    run.ask("Will it work on induction?", "What if it rusts?", None, None, None, None)
    run.obey(accept("t4"), accept("t3"))
    return run


def test_an_attended_run_pauses_at_the_multiple_and_goes_on_when_told_to(tmp_path):
    run = pausing(tmp_path)
    asked: list[int] = []

    def ask_pause(count: int) -> PauseChoice:
        asked.append(count)
        return PauseChoice.CONTINUE

    result = run.run(ask_pause=ask_pause)

    # The first accept is no multiple of two; the second is, and the person is asked once.
    assert asked == [2]
    assert result == LoopResult(LoopEnd.FINISHED, pauses=(Pause(2, True, PauseChoice.CONTINUE),))
    assert not result.wrapped_up and not result.cut_short
    (pause,) = run.entries("pause")
    second_accept = run.entries("ruling")[1]
    assert (pause.actor, pause.refs) == (Actor.HUMAN, (second_accept.seq,))
    assert pause.data == {"x": 2, "attended": True, "choice": "continue"}
    assert run.kinds()[9:14] == ["ruling", "outline_change", "pause", "segment", "reader_request"]
    # After continue the Reader is still consulted: once per segment and once after the last.
    assert run.written() == ["p4", "p5", "p1", "p2", "p3"]
    assert len(run.reader.requests) == 6 and run.state.consulting
    run.same_after_replay()


def test_an_attended_run_wraps_up_when_told_to(tmp_path):
    run = pausing(tmp_path)
    result = run.run(ask_pause=lambda count: "wrap up")

    assert result.finished and result.wrapped_up and not result.cut_short
    (pause,) = run.entries("pause")
    assert (pause.actor, pause.data) == (
        Actor.HUMAN,
        {"x": 2, "attended": True, "choice": "wrap_up"},
    )
    # WL-11: no consultation after wrap up; the planned parts that remain are written.
    assert len(run.reader.requests) == 2 and not run.state.consulting
    assert run.written() == ["p4", "p5", "p1", "p2", "p3"]
    after = run.kinds()[run.kinds().index("pause") + 1 :]
    assert after == ["segment"] * 4
    run.same_after_replay()


def test_an_attended_run_stops_at_once_when_told_to(tmp_path):
    run = pausing(tmp_path)
    result = run.run(ask_pause=lambda count: PauseChoice.STOP)

    assert result.end is LoopEnd.STOPPED and result.cut_short and not result.finished
    assert result.pauses == (Pause(2, True, PauseChoice.STOP),)
    # WL-11: the run ends at once, with the draft as it stands.
    assert run.state.phase is Phase.STOPPED
    assert run.written() == ["p4"] and ids(run.state.planned) == ["p5", "p1", "p2", "p3"]
    assert run.kinds()[-1] == "pause" and run.entries("pause")[0].actor is Actor.HUMAN
    assert len(run.reader.requests) == 2 and run.steps().count("segment") == 2
    run.same_after_replay()


def test_an_attended_run_wraps_up_when_the_person_does_not_answer(tmp_path):
    run = pausing(tmp_path)
    result = run.run(ask_pause=lambda count: None)

    assert result.finished and result.wrapped_up
    assert result.pauses == (Pause(2, True, None),)
    (pause,) = run.entries("pause")
    assert (pause.actor, pause.data) == (
        Actor.CONTROLLER,
        {"x": 2, "attended": True, "choice": None},
    )
    assert len(run.reader.requests) == 2 and len(run.state.body) == 5
    run.same_after_replay()


def test_an_unattended_run_wraps_up_at_the_pause(tmp_path):
    run = pausing(tmp_path)
    result = run.run()

    assert result == LoopResult(LoopEnd.FINISHED, pauses=(Pause(2, False, None),))
    assert result.wrapped_up and not result.cut_short
    (pause,) = run.entries("pause")
    second_accept = run.entries("ruling")[1]
    assert (pause.actor, pause.refs) == (Actor.CONTROLLER, (second_accept.seq,))
    assert pause.data == {"x": 2, "attended": False, "choice": None}
    # No question is put to a person, and the Reader is not consulted again (PJ-4, WL-10).
    assert len(run.reader.requests) == 2 and not run.state.consulting
    assert run.written() == ["p4", "p5", "p1", "p2", "p3"]
    assert run.kinds()[run.kinds().index("pause") + 1 :] == ["segment"] * 4
    run.same_after_replay()


def test_the_run_pauses_again_at_every_multiple_while_the_answer_is_continue(tmp_path):
    run = pausing(tmp_path, pause_every=1)
    asked: list[int] = []
    result = run.run(ask_pause=lambda count: asked.append(count) or "Continue")

    assert asked == [1, 2] and len(result.pauses) == 2
    assert [entry.data["x"] for entry in run.entries("pause")] == [1, 2]
    assert len(run.state.body) == 5
    run.same_after_replay()


def test_an_answer_to_the_pause_that_is_no_choice_is_an_error(tmp_path):
    run = pausing(tmp_path, pause_every=1)
    with pytest.raises(ValueError, match="continue, wrap up or stop"):
        run.run(ask_pause=lambda count: "carry on")
    assert run.state.pause_due and not run.entries("pause")


# ---------------------------------------------------------------------- faults (Table 11)


def test_a_reader_fault_at_a_consultation_ends_consulting_and_the_rest_is_written(tmp_path):
    run = Harness(tmp_path, SHORT)
    # The second consultation gets three replies that are not answers: two retries, a fault.
    run.reader.add(ReaderQuestion(None), BAD_REPLY, BAD_REPLY, BAD_REPLY)
    run.obey()
    result = run.run()

    # Stop consulting; write the planned parts that remain; go on to the ending; Partial.
    assert result.end is LoopEnd.FINISHED and result.finished and result.cut_short
    (fault,) = result.faults
    assert isinstance(fault, ReaderFault) and fault.attempts == 3
    assert result.unruled is None
    assert run.written() == ["p1", "p2", "p3"] and not run.state.consulting
    assert len(run.reader.requests) == 2 and run.state.consultations == 1
    (recorded,) = run.entries("fault")  # the Reader's own entry, and no second one
    assert (recorded.data["role"], recorded.data["step"]) == ("reader", "question")
    assert recorded.seq == fault.fault_seq and recorded.refs == (fault.request_seq,)
    assert len(run.entries("retry")) == 2
    after = run.kinds()[run.kinds().index("fault") + 1 :]
    assert after == ["segment", "segment"]  # no consultation, no ruling
    run.same_after_replay()
    # The ending may follow: the conclusion is not refused for want of a consultation.
    assert run.state.planned == ()


def test_a_reader_model_that_fails_is_a_fault_at_once(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.reader.add(RequestError("the service is down"))
    run.obey()
    result = run.run()

    assert result.finished and result.cut_short and result.faults[0].attempts == 1
    assert run.written() == ["p1", "p2", "p3"] and len(run.reader.requests) == 1
    assert not run.entries("ruling", "retry") and len(run.entries("fault")) == 1
    run.same_after_replay()


def test_a_writer_that_cannot_rule_leaves_the_question_unruled(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask(None, "Does the handle get hot?")
    run.writer.add({"title": HEADLINE}, paragraph("p1", ["t1"]), BAD_REPLY, BAD_REPLY, BAD_REPLY)
    run.obey()
    result = run.run()

    # The question is recorded as unruled; then as for a failed consultation.
    assert result.finished and result.cut_short and result.unruled == "q1"
    (fault,) = result.faults
    assert isinstance(fault, WriterRoleFault) and (fault.step, fault.attempts) == ("ruling", 3)
    question = run.state.question("q1")
    assert question.ruling is None and run.state.open_question == question
    assert run.written() == ["p1", "p2", "p3"] and not run.state.consulting
    assert len(run.reader.requests) == 2
    assert len(run.entries("ruling")) == 1  # the none of the first consultation only
    (recorded,) = run.entries("fault")
    assert (recorded.data["role"], recorded.data["step"]) == ("writer", "ruling")
    assert run.kinds()[run.kinds().index("fault") + 1 :] == ["segment", "segment"]
    run.same_after_replay()


def test_a_writer_that_cannot_write_a_segment_stops_the_writing(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask(None, None)
    run.writer.add({"title": HEADLINE}, paragraph("p1", ["t1"]), BAD_REPLY, BAD_REPLY, BAD_REPLY)
    result = run.run()

    # Stop writing; hand over the draft as it stands; Partial.
    assert result.end is LoopEnd.WRITER_FAILED and result.cut_short and not result.finished
    (fault,) = result.faults
    assert isinstance(fault, WriterRoleFault) and fault.step == "segment"
    assert run.written() == ["p1"] and ids(run.state.planned) == ["p2", "p3"]
    assert run.kinds()[-1] == "fault" and run.writer.model.remaining == 0
    assert len(run.reader.requests) == 2 and len(run.entries("fault")) == 1
    run.same_after_replay()
    run.state.hand_over()  # the draft as it stands can be handed over
    assert run.state.phase is Phase.HANDED_OVER


def test_a_writer_that_cannot_write_the_title_leaves_no_draft(tmp_path):
    run = Harness(tmp_path, SHORT, retries=0)
    run.writer.add(BAD_REPLY)
    result = run.run()

    assert result.end is LoopEnd.WRITER_FAILED and result.faults[0].step == "segment"
    assert run.state.title is None and run.state.body == ()
    assert run.kinds() == ["outline_change", "fault"] and not run.reader.requests
    run.same_after_replay()


def test_a_writer_that_cannot_rewrite_a_strengthened_answer_stops_the_writing(tmp_path):
    run = Harness(tmp_path, SHORT, retries=1)
    run.ask("Is it a lot of work?", "Isn't it hard to keep up?")
    run.writer.add(
        {"title": HEADLINE},
        planned("p2"),
        paragraph("p2", ["t2"]),
        ruling("strengthen", same_as="q1", fundamental=False),
        BAD_REPLY,
        BAD_REPLY,
    )
    result = run.run()

    assert result.end is LoopEnd.WRITER_FAILED and result.faults[0].step == "rewrite"
    # The ruling stands and its rewrite is owed, so nothing more is written. The first answer
    # is kept as it was.
    assert run.state.question("q2").kind is RulingKind.STRENGTHEN
    assert run.state.strengthen_owed == ("p2",) and run.written() == ["p2"]
    assert run.state.body[0].text == "A paragraph written for part p2."
    assert run.kinds()[-3:] == ["ruling", "retry", "fault"]
    run.same_after_replay()
    run.state.hand_over()


def test_a_reader_fault_and_then_a_writer_fault_are_both_reported(tmp_path):
    run = Harness(tmp_path, SHORT, retries=0)
    run.reader.add(BAD_REPLY)
    run.writer.add({"title": HEADLINE}, paragraph("p1", ["t1"]), BAD_REPLY)
    result = run.run()

    assert result.end is LoopEnd.WRITER_FAILED
    assert [type(fault) for fault in result.faults] == [ReaderFault, WriterRoleFault]
    assert run.written() == ["p1"] and len(run.entries("fault")) == 2
    run.same_after_replay()


# ---------------------------------------------------------------------- cancelling


class CancelAfter:
    """A cancel check that says yes from its ``n``-th call on."""

    def __init__(self, n: int):
        self.n = n
        self.calls = 0

    def __call__(self) -> bool:
        self.calls += 1
        return self.calls >= self.n


def test_cancelling_before_the_first_request_asks_no_model(tmp_path):
    run = Harness(tmp_path, SHORT)
    result = run.run(should_cancel=lambda: True)

    assert result == LoopResult(LoopEnd.CANCELLED) and result.cut_short
    assert not run.reader.model.calls and not run.writer.model.calls
    assert run.kinds() == ["outline_change"] and run.state.title is None
    run.same_after_replay()


@pytest.mark.parametrize(
    ("n", "requests", "last"),
    [
        (2, (1, 0), "segment"),  # before the first consultation
        (3, (1, 1), "reader_answer"),  # before the ruling: the question waits for it
        (4, (2, 1), "outline_change"),  # before the first segment
        (5, (3, 1), "segment"),  # before the second consultation
        (6, (3, 2), "reader_answer"),  # before the second ruling
        (7, (4, 2), "ruling"),  # before the rewrite a strengthen asks for
        (8, (5, 2), "rewrite"),  # before the second segment
    ],
)
def test_cancelling_between_steps_ends_the_loop_where_it_stands(tmp_path, n, requests, last):
    run = Harness(tmp_path, SHORT)
    run.ask("Is it a lot of work?", "Isn't it hard to keep up?", None, None)
    run.obey(planned("p2"), ruling("strengthen", same_as="q1", fundamental=False))
    cancel = CancelAfter(n)
    result = run.run(should_cancel=cancel)

    assert result.end is LoopEnd.CANCELLED and not result.faults
    # The check is made before every request to a model, and none is made after it says yes.
    assert cancel.calls == n
    assert (len(run.writer.model.calls), len(run.reader.model.calls)) == requests
    assert run.kinds()[-1] == last
    run.same_after_replay()


def test_cancelling_at_the_pause_asks_the_person_nothing(tmp_path):
    run = pausing(tmp_path, pause_every=1)
    asked: list[int] = []
    result = run.run(ask_pause=asked.append, should_cancel=CancelAfter(4))

    assert result.end is LoopEnd.CANCELLED and asked == []
    assert run.state.pause_due and run.kinds()[-1] == "outline_change"
    run.same_after_replay()


# ---------------------------------------------------------------------- the bound (Proposition 2)


@pytest.mark.parametrize(("per_question", "pause_every"), [(1, 3), (2, 2), (1, 1), (3, 1)])
def test_an_unattended_run_writes_at_most_n0_plus_g_times_x_max_segments(
    tmp_path, per_question, pause_every
):
    run = Harness(tmp_path, SHORT, answers_per_question=per_question, pause_every=pause_every)
    counter = iter(range(1, 1000))
    # The worst case: the Reader always has a new question, and the Writer accepts every one
    # with as many answer parts as it may.
    run.reader.add(*[lambda call: ReaderQuestion(f"What about matter {next(counter)}?")] * 100)

    def always_accept(blocks: dict) -> dict:
        most = blocks["limits"]["new_parts_at_most"]
        return ruling("accept", new_parts=[{"truths": ["t4"], "heading": ""}] * most)

    run.obey(rule=always_accept, times=200)
    result = run.run()

    n0 = len(SHORT)
    bound = n0 + per_question * pause_every
    assert result.finished and result.wrapped_up and not result.cut_short
    assert len(run.state.body) == bound  # the bound is reached, and not passed
    assert run.state.accepted == pause_every and len(result.pauses) == 1
    # At most n0 + g * X_max + 1 consultations: here the pause stops them after X_max.
    assert len(run.reader.requests) == pause_every <= bound + 1
    assert run.steps().count("segment") == bound + 1  # the title and one request per segment
    assert check_invariants(run.state) == ()
    run.same_after_replay()


def test_the_loop_ends_at_the_first_consultation_that_leaves_no_planned_part(tmp_path):
    run = Harness(tmp_path, SHORT)
    # After the last segment the Reader still has a question, and it is rejected: the outline
    # stays empty and the loop ends (WL-9).
    run.ask(None, None, None, "Who founded the company?")
    run.obey(ruling("reject"))
    result = run.run()

    assert result == LoopResult(LoopEnd.FINISHED)
    assert run.kinds()[-3:] == ["reader_request", "reader_answer", "ruling"]
    assert len(run.reader.requests) == len(run.state.body) + 1 == 4
    run.same_after_replay()


def test_a_question_accepted_after_the_last_segment_is_still_answered(tmp_path):
    run = Harness(tmp_path, SHORT)
    run.ask(None, None, None, "Will it work on induction?", None)
    run.obey(accept("t4"))
    result = run.run()

    assert result.finished and run.written() == ["p1", "p2", "p3", "p4"]
    assert len(run.reader.requests) == 5
    run.same_after_replay()


# ---------------------------------------------------------------------- the prompt files


@pytest.mark.parametrize("name", [TITLE_PROMPT, RULING_PROMPT, SEGMENT_PROMPT, STRENGTHEN_PROMPT])
def test_each_prompt_file_is_packaged_and_asks_for_the_fields_of_its_schema(name):
    schema = {
        TITLE_PROMPT: TITLE_SCHEMA,
        RULING_PROMPT: RULING_SCHEMA,
        SEGMENT_PROMPT: SEGMENT_SCHEMA,
        STRENGTHEN_PROMPT: REWRITE_SCHEMA,
    }[name]
    prompt = load_prompt(name)
    assert name.startswith("loop-") and prompt.startswith("This request: ")
    assert prompt.rstrip().endswith("Reply with JSON only.")
    for field in schema["properties"]:
        assert f'"{field}"' in prompt, field
    assert schema["required"] == list(schema["properties"])
    assert schema["additionalProperties"] is False


def test_the_title_and_the_segment_prompts_state_the_rules_of_wl_1_and_wl_5():
    title = " ".join(load_prompt(TITLE_PROMPT).split())
    assert "The title states the promise to this reader" in title
    assert "The title must not make a factual claim." in title
    segment = " ".join(load_prompt(SEGMENT_PROMPT).split())
    assert "Every factual claim in the paragraph must rest on the truths in <truths>" in segment
    assert "It is exactly one paragraph" in segment
    strengthen = " ".join(load_prompt(STRENGTHEN_PROMPT).split())
    assert "Every factual claim in it must rest on truths in <truths>." in strengthen
    assert "It stays where it is." in strengthen


# ---------------------------------------------------------------------- what follows the loop


def test_the_ending_follows_the_worked_example(tmp_path):
    run = worked_example(tmp_path)
    assert run.run().finished
    run.writer.add({"text": "Buy the pan once.", "truths": ["t1", "t2", "t5"]})
    run.reader.add(YES)
    ending = run_ending(run.state, run.reader, run.writer, run.record)

    assert ending.convincing and run.state.conclusion.truths == ("t1", "t2", "t5")
    # Section 9.2: with the three negotiation requests and the final verdict, R = 12; with the
    # selection and three negotiation requests, W = 19.
    assert len(run.reader.model.calls) == 7 + 1 and len(run.writer.model.calls) == 14 + 1
    run.same_after_replay()


@pytest.mark.parametrize("case", ["no fault", "reader fault", "unruled question", "wrap up"])
def test_the_ending_accepts_every_state_the_loop_leaves_finished(tmp_path, case):
    run = Harness(tmp_path, SHORT, pause_every=1)
    if case == "no fault":
        run.ask(None, None, None, None)
        run.obey()
    elif case == "reader fault":
        run.reader.add(ReaderQuestion(None), BAD_REPLY, BAD_REPLY, BAD_REPLY)
        run.obey()
    elif case == "unruled question":
        run.ask("Does the handle get hot?")
        run.writer.add({"title": HEADLINE}, BAD_REPLY, BAD_REPLY, BAD_REPLY)
        run.obey()
    else:
        run.ask("Will it work on induction?")
        run.obey(accept("t4"))
    result = run.run()

    assert result.finished and result.cut_short is (case in ("reader fault", "unruled question"))
    assert (result.unruled is not None) is (case == "unruled question")
    run.reader.add(YES)
    ending = run_ending(run.state, run.reader, run.writer, run.record)
    assert ending.convincing and run.state.phase is Phase.ENDING
    run.same_after_replay()


def test_after_a_writer_fault_the_run_goes_straight_to_the_hand_over(tmp_path):
    # Parts are still planned.
    run = Harness(tmp_path, SHORT, retries=0)
    run.ask(None, None)
    run.writer.add({"title": HEADLINE}, paragraph("p1", ["t1"]), BAD_REPLY)
    assert run.run().end is LoopEnd.WRITER_FAILED
    with pytest.raises(StateError) as caught:
        run_ending(run.state, run.reader, run.writer, run.record)
    assert caught.value.rule == "WL-9"
    plan = editing_plan(run.state)  # the draft as it stands, with no conclusion to keep last
    assert plan.editing_brief.fixed_last is None

    # A rewrite is still owed.
    owed = Harness(tmp_path / "owed", SHORT, retries=0)
    owed.ask(None, "Is it a lot of work?", "Isn't it hard to keep up?")
    owed.writer.add(
        {"title": HEADLINE},
        paragraph("p1", ["t1"]),
        planned("p2"),
        paragraph("p2", ["t2"]),
        ruling("strengthen", same_as="q2", fundamental=False),
        BAD_REPLY,
    )
    assert owed.run().end is LoopEnd.WRITER_FAILED
    with pytest.raises(StateError):
        run_ending(owed.state, owed.reader, owed.writer, owed.record)
    assert editing_plan(owed.state).editing_brief.fixed_last is None

    # No body segment: nothing to end and nothing to hand over.
    none = Harness(tmp_path / "none", SHORT, retries=0)
    none.writer.add(BAD_REPLY)
    assert none.run().end is LoopEnd.WRITER_FAILED
    for refused in (
        lambda: run_ending(none.state, none.reader, none.writer, none.record),
        none.state.hand_over,
    ):
        with pytest.raises(StateError) as caught:
            refused()
        assert caught.value.rule == "HO-1"
