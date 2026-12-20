"""Tests for the ending of a persuasive run (specification, Section 5.6, Algorithm 4, EN-1 to
EN-7, HO-6, Table 11): the conclusion, the Reader's verdict on the draft, the revision passes
after a *no*, the gaps a last *no* leaves, the faults, and the verdict on the final text.

Everything runs on a scripted Reader and Writer. In each run the record is replayed and must give
the state the run ended in."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from shannon_writer.persuasive import (
    CONCLUSION,
    TITLE,
    Actor,
    EntryKind,
    Gap,
    GapSource,
    Ordering,
    Phase,
    Proposal,
    ReaderQuestion,
    ReaderRequest,
    ReaderVerdict,
    RecordWriter,
    Rewrite,
    RewriteCause,
    Ruling,
    RunState,
    Segment,
    Selection,
    StateError,
    TruthText,
    check_invariants,
    read_record,
    render_article,
    replay,
)
from shannon_writer.persuasive.ending import (
    CONCLUSION_PROMPT,
    GAPS_PROMPT,
    REVISION_PROMPT,
    EndingEnd,
    final_verdict,
    introduction,
    run_ending,
)
from shannon_writer.persuasive.fakes import BAD_REPLY, FakeReader, FakeWriterRole
from shannon_writer.persuasive.parameters import PersuasiveParameters
from shannon_writer.projects.model import Benefit, Persona, ProjectContent, Truth

SOUL = "# Home cook\n\nSOUL-MARK. Distrusts anything that needs special care."
PROJECT = ProjectContent(
    name="Cast-iron pans",
    truths=(
        Truth("t1", "A cast-iron pan is one piece of metal with no coating to wear off."),
        Truth("t2", "Seasoning is oil baked onto the iron and can be redone at home in an hour."),
        Truth("t3", "Surface rust can be scrubbed off and the pan seasoned again."),
        Truth("t4", "The pan weighs two kilograms."),
    ),
    benefits=(Benefit("b1", "Stop replacing frying pans."),),
    personas=(Persona("home-cook", "Home cook", SOUL),),
)
PROMISE = "Buy one frying pan and never replace it."
THESIS = "A cast-iron pan is the last frying pan you need, because nothing on it can wear out."
SELECTION = Selection("b1", "home-cook", PROMISE)
AGREED = ("t1", "t2", "t3")  # p1 = t1, p2 = t2, p3 = t3

YES = ReaderVerdict.yes()
NO = ReaderVerdict.no("I do not see why it will not rust.", "Is it safe for tomato sauce?")
NO_AGAIN = ReaderVerdict.no("I still do not see why it will not rust.")

CONCLUSION_TEXT = "In short: one piece of iron, renewed at home. Buy it once."
CONCLUSION_REPLY = {"text": CONCLUSION_TEXT, "truths": ["t1", "t2"]}
REWRITE_P3 = {
    "part": "p3",
    "text": "Rust is only on the surface: scrub it off, season again, and the pan is as new.",
    "truths": ["t3"],
}
REWRITE_CONCLUSION = {
    "part": "conclusion",
    "text": "So buy it once and keep it for life; rust and wear are yours to undo.",
    "truths": ["t1", "t3"],
}


class Clock:
    def __init__(self):
        self.now = datetime(2026, 12, 20, 14, 0, 0, tzinfo=UTC)

    def __call__(self):
        self.now += timedelta(seconds=1)
        return self.now


class Run:
    """A recorded run that stands at the end of its writing loop: agreement, the title, three
    body segments, each after a consultation with no question. Its record is written as
    ``docs/run-record.md`` says, so that ``replay`` can rebuild the state."""

    def __init__(self, path: Path, **limits):
        self.path = path
        self.state = RunState(PROJECT, PersuasiveParameters(**limits))
        self.record = RecordWriter(path, Clock())
        self.record.append(
            EntryKind.RUN_START,
            Actor.CONTROLLER,
            {
                "type": "persuasive",
                "project": PROJECT.to_dict(),
                "parameters": self.state.parameters.to_dict(),
                "models": {"writer": {"model": "fake"}, "reader": {"model": "fake"}},
                "attended": False,
                "fixed": {"benefit": None, "persona": None, "starting_truth": None, "length": None},
            },
        )
        self._negotiate()
        self._write()

    def _reader(self, request, answer) -> int:
        asked = self.record.append(EntryKind.READER_REQUEST, Actor.CONTROLLER, request)
        return self.record.append(EntryKind.READER_ANSWER, Actor.READER, answer, [asked])

    def _negotiate(self) -> None:
        state, record = self.state, self.record
        state.select(SELECTION)
        record.append(EntryKind.SELECTION, Actor.WRITER, SELECTION)
        number = state.begin_start("t1")
        drawn = record.append(
            EntryKind.DRAW,
            Actor.CONTROLLER,
            {
                "start": number,
                "truth": "t1",
                "fixed": False,
                "candidates": ["t1", "t2", "t3", "t4"],
            },
        )
        proposal = Proposal("t1", AGREED, THESIS)
        state.propose(proposal)
        record.append(EntryKind.PROPOSAL, Actor.WRITER, proposal, [drawn])
        state.thesis_answer(YES)
        thesis_yes = self._reader(ReaderRequest.thesis_request(SOUL, THESIS, PROMISE), YES)
        ordering = Ordering(AGREED)
        state.order(ordering)
        record.append(EntryKind.ORDERING, Actor.WRITER, ordering, [thesis_yes])
        shown = [TruthText(t, PROJECT.truth(t).statement, None) for t in AGREED]
        request = ReaderRequest.truths_request(SOUL, THESIS, PROMISE, shown)
        agreement = state.truths_answer(YES)
        truths_yes = self._reader(request, YES)
        agreed = record.append(
            EntryKind.AGREEMENT, Actor.CONTROLLER, agreement, [thesis_yes, truths_yes]
        )
        change = state.start_outline()
        record.append(EntryKind.OUTLINE_CHANGE, Actor.CONTROLLER, change, [agreed])

    def _consult(self) -> None:
        request = ReaderRequest.question_request(SOUL, THESIS, PROMISE, render_article(self.state))
        answer = self._reader(request, ReaderQuestion(None))
        self.state.apply_ruling(Ruling.none())
        self.record.append(EntryKind.RULING, Actor.CONTROLLER, Ruling.none(), [answer])

    def _write(self) -> None:
        title = Segment(TITLE, PROMISE)
        self.state.write_title(title)
        self.record.append(EntryKind.SEGMENT, Actor.WRITER, title)
        while self.state.planned:
            self._consult()
            part = self.state.next_part
            text = f"Paragraph {part.id}: it rests on {', '.join(part.truths)}."
            segment = Segment(part.id, text, part.truths)
            self.state.write_segment(segment)
            self.record.append(EntryKind.SEGMENT, Actor.WRITER, segment)
        self._consult()

    def reader(self, replies, retries=2) -> FakeReader:
        return FakeReader(replies, soul_document=SOUL, record=self.record, retries=retries)

    def writer(self, replies, retries=2) -> FakeWriterRole:
        return FakeWriterRole(replies, record=self.record, retries=retries)

    def hand_over(self) -> None:
        self.state.hand_over()
        self.record.append(
            EntryKind.HANDOVER, Actor.CONTROLLER, {"overall_thought": self.state.thesis}
        )

    def entries(self):
        return read_record(self.path).entries

    def kinds(self, since: int = 0) -> list[str]:
        return [e.kind.value for e in self.entries() if e.seq > since]

    def replayed(self) -> RunState:
        """The state rebuilt from the record alone."""
        return replay(read_record(self.path)).state

    def assert_replays(self) -> RunState:
        replayed = self.replayed()
        assert replayed.to_dict() == self.state.to_dict()
        assert render_article(replayed) == render_article(self.state)
        assert check_invariants(self.state) == ()
        return replayed


@pytest.fixture
def make(tmp_path):
    runs = []

    def build(**limits) -> Run:
        run = Run(tmp_path / f"run{len(runs)}" / "record.jsonl", **limits)
        runs.append(run)
        return run

    yield build
    for run in runs:
        run.record.close()


def verdict_requests(reader: FakeReader):
    return [r for r in reader.requests if r.kind.value == "verdict"]


# ====================================================================== EN-1, the introduction


def test_the_introduction_is_a_named_step_that_produces_nothing(make):
    run = make()
    before = (run.state.to_dict(), run.record.last_seq)
    assert introduction(run.state) is None
    assert (run.state.to_dict(), run.record.last_seq) == before


# ====================================================================== a yes at the first verdict


def test_a_yes_at_the_first_verdict_ends_with_no_revision_pass(make):
    run = make()
    reader, writer = run.reader([YES]), run.writer([CONCLUSION_REPLY])
    mark = run.record.last_seq

    result = run_ending(run.state, reader, writer, run.record)

    assert result.end is EndingEnd.CONVINCING and result.convincing
    assert result.verdict == YES
    assert (result.verdict_requests, result.revisions, result.gaps) == (1, 0, ())
    assert result.conclusion.text == CONCLUSION_TEXT and result.fault is None
    assert not (result.cut_short or result.verdict_missing or result.partial or result.cancelled)
    # The conclusion is last, the state is ready for the hand-over, and one Writer request was made.
    assert run.state.phase is Phase.ENDING
    assert run.state.conclusion.truths == ("t1", "t2")
    assert render_article(run.state).rstrip().endswith(CONCLUSION_TEXT)
    assert [name for name, _, _ in writer.asked] == ["segment"]
    # The record: the conclusion, then the verdict request and its answer. Nothing else.
    assert run.kinds(mark) == ["segment", "reader_request", "reader_answer"]
    segment, request, answer = (e for e in run.entries() if e.seq > mark)
    assert segment.actor is Actor.WRITER and segment.data["part"] == CONCLUSION
    assert segment.data["text"] == CONCLUSION_TEXT and segment.data["truths"] == ["t1", "t2"]
    assert request.data["kind"] == "verdict" and answer.refs == (request.seq,)
    # The Reader judged the whole draft, as the state renders it, conclusion included.
    assert request.data["text"] == render_article(run.state)
    assert verdict_requests(reader)[0].text == request.data["text"]
    run.assert_replays()
    run.hand_over()
    assert run.assert_replays().phase is Phase.HANDED_OVER


def test_the_writer_is_shown_the_truths_the_body_used_and_the_reader_only_the_draft(make):
    run = make()
    reader, writer = run.reader([YES]), run.writer([CONCLUSION_REPLY])
    run_ending(run.state, reader, writer, run.record)

    name, prompt_file, payload = writer.asked[0]
    assert (name, prompt_file) == ("segment", CONCLUSION_PROMPT)
    assert [t["id"] for t in payload["truths_used"]] == ["t1", "t2", "t3"]  # t4 is not used
    assert payload["soul_document"] == SOUL and payload["thesis"] == THESIS
    assert payload["article"].startswith("# " + PROMISE)
    # Table 6: the Reader's request holds the soul document, thesis, promise and the text.
    request = reader.requests[0]
    assert (request.soul_document, request.thesis, request.promise) == (SOUL, THESIS, PROMISE)
    assert request.truths == ()


# ====================================================================== a no, a pass, a yes


def test_a_no_then_one_revision_pass_then_a_yes(make):
    run = make()
    reader = run.reader([NO, YES])
    writer = run.writer([CONCLUSION_REPLY, {"rewrites": [REWRITE_P3], "unanswerable": []}])

    result = run_ending(run.state, reader, writer, run.record)

    assert result.convincing and result.verdict == YES
    assert (result.verdict_requests, result.revisions, result.gaps) == (2, 1, ())
    assert run.state.revisions == 1 and run.state.verdicts == (NO, YES)
    assert run.state.segment("p3").text == REWRITE_P3["text"]
    assert [name for name, _, _ in writer.asked] == ["segment", "rewrite"]

    # The Writer was shown the reasons, the paragraphs one by one and the truths.
    _, prompt_file, payload = writer.asked[1]
    assert prompt_file == REVISION_PROMPT
    assert payload["reasons"] == list(NO.reasons)
    assert [s["part"] for s in payload["segments"]] == ["p1", "p2", "p3", CONCLUSION]
    assert [t["id"] for t in payload["truths"]] == ["t1", "t2", "t3", "t4"]

    entries = run.entries()
    kinds = [e.kind.value for e in entries]
    assert kinds[-5:] == [
        "reader_request",
        "reader_answer",
        "rewrite",
        "reader_request",
        "reader_answer",
    ]
    request1, answer1, rewrite, request2, _ = entries[-5:]
    # Each verdict request carries the article as it stood: the second shows the rewrite.
    assert REWRITE_P3["text"] not in request1.data["text"]
    assert REWRITE_P3["text"] in request2.data["text"]
    assert request2.data["text"] == render_article(run.state)
    # The rewrite names the entry it replaces: the segment p3 was written as.
    original = next(e for e in entries if e.kind is EntryKind.SEGMENT and e.data["part"] == "p3")
    assert rewrite.kind is EntryKind.REWRITE and rewrite.actor is Actor.WRITER
    assert rewrite.data["cause"] == "revision" and rewrite.data["part"] == "p3"
    assert rewrite.data["heading"] is None
    assert rewrite.refs == (original.seq,)
    assert answer1.data["verdict"] == "no"
    run.assert_replays()


def test_a_rewrite_of_a_rewritten_segment_names_the_rewrite_it_replaces(make):
    run = make(max_revisions=2)
    reader = run.reader([NO, NO_AGAIN, YES])
    writer = run.writer(
        [
            CONCLUSION_REPLY,
            {"rewrites": [REWRITE_P3], "unanswerable": []},
            {
                "rewrites": [{**REWRITE_P3, "text": "A second, firmer take on rust."}],
                "unanswerable": [],
            },
        ]
    )

    result = run_ending(run.state, reader, writer, run.record)

    assert result.convincing and result.revisions == 2
    rewrites = [e for e in run.entries() if e.kind is EntryKind.REWRITE]
    first = next(e for e in run.entries() if e.kind is EntryKind.SEGMENT and e.data["part"] == "p3")
    assert [r.refs for r in rewrites] == [(first.seq,), (rewrites[0].seq,)]
    run.assert_replays()


def test_a_pass_may_rewrite_the_conclusion_and_several_segments_once_each(make):
    run = make()
    reader = run.reader([NO, YES])
    reply = {"rewrites": [REWRITE_P3, REWRITE_CONCLUSION], "unanswerable": []}
    writer = run.writer([CONCLUSION_REPLY, reply])

    result = run_ending(run.state, reader, writer, run.record)

    assert result.convincing and result.revisions == 1
    assert result.conclusion.text == REWRITE_CONCLUSION["text"]
    assert run.state.conclusion.truths == ("t1", "t3")
    rewrites = [e for e in run.entries() if e.kind is EntryKind.REWRITE]
    assert [r.data["part"] for r in rewrites] == ["p3", CONCLUSION]
    conclusion = next(e for e in run.entries() if e.data.get("part") == CONCLUSION)
    assert rewrites[1].refs == (conclusion.seq,)
    run.assert_replays()


# ====================================================================== no after every pass


def test_a_no_after_every_pass_goes_on_with_the_last_verdict_and_records_the_gaps(make):
    run = make(max_revisions=2)
    reader = run.reader([NO, NO, ReaderVerdict.no("I do not trust the maker.", "Is it safe?")])
    writer = run.writer(
        [
            CONCLUSION_REPLY,
            {"rewrites": [REWRITE_P3], "unanswerable": []},
            {
                "rewrites": [{**REWRITE_P3, "text": "Rust comes off; season again."}],
                "unanswerable": ["Is it safe for tomato sauce?"],
            },
            # The passes are used up: the Writer is asked which reasons of the last no no truth
            # can address (spacing and case are forgiven; the Reader's wording is recorded).
            {"unanswerable": ["is it  SAFE?"]},
        ]
    )

    result = run_ending(run.state, reader, writer, run.record)

    # EN-6: the run goes on, and a draft whose last verdict is no is not reported as convincing.
    assert result.end is EndingEnd.NOT_CONVINCING and not result.convincing
    assert result.verdict.reasons == ("I do not trust the maker.", "Is it safe?")
    assert (result.verdict_requests, result.revisions) == (3, 2)
    assert result.verdict_requests <= run.state.parameters.max_revisions + 1
    assert len(verdict_requests(reader)) == 3
    assert result.gaps == (
        Gap(GapSource.VERDICT, "Is it safe for tomato sauce?"),
        Gap(GapSource.VERDICT, "Is it safe?"),
    )
    assert [name for name, _, _ in writer.asked] == ["segment", "rewrite", "rewrite", "gap"]
    assert writer.asked[3][1] == GAPS_PROMPT
    assert run.state.verdicts[-1] == ReaderVerdict.no("I do not trust the maker.", "Is it safe?")
    # The draft is still handed on.
    with pytest.raises(StateError) as refused:
        run.state.begin_revision()
    assert refused.value.rule == "EN-6"
    run.hand_over()
    assert run.assert_replays().gaps == result.gaps

    # Each gap names the Reader's answer whose reason it records.
    answers = [e for e in run.entries() if e.kind is EntryKind.READER_ANSWER]
    gaps = [e for e in run.entries() if e.kind is EntryKind.GAP]
    assert [g.data["source"] for g in gaps] == ["verdict", "verdict"]
    assert gaps[0].refs == (answers[-2].seq,) and gaps[1].refs == (answers[-1].seq,)
    assert gaps[0].actor is Actor.WRITER


def test_the_same_reason_in_two_verdicts_is_one_gap(make):
    run = make(max_revisions=1)
    reader = run.reader([NO, NO])
    reason = "Is it safe for tomato sauce?"
    writer = run.writer(
        [
            CONCLUSION_REPLY,
            {"rewrites": [REWRITE_P3], "unanswerable": [reason]},
            {"unanswerable": [reason]},
        ]
    )
    result = run_ending(run.state, reader, writer, run.record)
    assert result.gaps == (Gap(GapSource.VERDICT, reason),)
    run.assert_replays()


# ====================================================================== EN-7, a reason as a gap


def test_a_reason_no_truth_can_address_is_recorded_as_a_gap_and_the_rest_is_rewritten(make):
    run = make()
    reader = run.reader([NO, YES])
    writer = run.writer(
        [
            CONCLUSION_REPLY,
            {"rewrites": [REWRITE_P3], "unanswerable": ["Is it safe for tomato sauce?"]},
        ]
    )

    result = run_ending(run.state, reader, writer, run.record)

    assert result.convincing
    assert result.gaps == (Gap(GapSource.VERDICT, "Is it safe for tomato sauce?"),)
    gap = next(e for e in run.entries() if e.kind is EntryKind.GAP)
    assert gap.data == {
        "source": "verdict",
        "question": None,
        "text": "Is it safe for tomato sauce?",
    }
    assert gap.refs == (next(e.seq for e in run.entries() if e.data.get("verdict") == "no"),)
    run.assert_replays()


def test_when_only_gaps_are_named_nothing_is_rewritten_and_the_draft_is_not_shown_again(make):
    run = make()
    reader = run.reader([ReaderVerdict.no("Is it safe?")])
    writer = run.writer([CONCLUSION_REPLY, {"rewrites": [], "unanswerable": ["Is it safe?"]}])

    result = run_ending(run.state, reader, writer, run.record)

    assert result.end is EndingEnd.NOT_CONVINCING
    assert (result.verdict_requests, result.revisions) == (1, 0)
    assert result.gaps == (Gap(GapSource.VERDICT, "Is it safe?"),)
    assert "rewrite" not in run.kinds()
    run.assert_replays()


def test_a_reply_that_names_neither_a_rewrite_nor_a_gap_is_asked_again(make):
    run = make()
    reader = run.reader([NO, YES])
    writer = run.writer(
        [
            CONCLUSION_REPLY,
            {"rewrites": [], "unanswerable": []},
            {"rewrites": [], "unanswerable": ["not what the Reader said"]},
            {"rewrites": [REWRITE_P3], "unanswerable": []},
        ]
    )
    result = run_ending(run.state, reader, writer, run.record)
    assert result.convincing
    retries = [e for e in run.entries() if e.kind is EntryKind.RETRY]
    assert len(retries) == 2 and retries[0].data["step"] == "rewrite"
    assert "neither" in retries[0].data["error"]
    assert "not one of the reader's reasons" in retries[1].data["error"]
    run.assert_replays()


# ====================================================================== what a rewrite may not do


@pytest.mark.parametrize(
    ("bad", "mentions"),
    [
        ({"part": "title", "text": "A new title.", "truths": []}, "title"),
        ({"part": "p9", "text": "A paragraph added at the end.", "truths": ["t1"]}, "no such"),
        (
            {"part": "p2", "text": "One paragraph.\n\nAnd a second one.", "truths": ["t2"]},
            "WL-3",
        ),
        ({"part": "p2", "text": "A rewrite on no truth that exists.", "truths": ["t9"]}, "PI-1"),
        (
            {"part": "p1", "text": "A rewrite that drops t1 from the body.", "truths": ["t4"]},
            "EN-3",
        ),
    ],
    ids=[
        "the title",
        "a new segment",
        "a split segment",
        "an unknown truth",
        "EN-3 for the conclusion",
    ],
)
def test_a_rewrite_that_changes_the_title_or_the_number_of_segments_is_refused(make, bad, mentions):
    run = make()
    reader = run.reader([NO, YES])
    writer = run.writer(
        [
            CONCLUSION_REPLY,
            {"rewrites": [bad], "unanswerable": []},
            {"rewrites": [REWRITE_P3], "unanswerable": []},
        ]
    )
    title_before = run.state.title

    result = run_ending(run.state, reader, writer, run.record)

    assert result.convincing and result.revisions == 1
    retry = next(e for e in run.entries() if e.kind is EntryKind.RETRY)
    assert retry.data["role"] == "writer" and retry.data["step"] == "rewrite"
    assert mentions in retry.data["error"]
    assert retry.data["attempt"] == 1
    # Nothing of the refused reply reached the state or the record.
    assert run.state.title == title_before
    assert [s.part for s in run.state.body] == ["p1", "p2", "p3"]
    assert [e.data["part"] for e in run.entries() if e.kind is EntryKind.REWRITE] == ["p3"]
    assert run.kinds().count("fault") == 0
    run.assert_replays()


def test_a_rewrite_keeps_the_heading_its_segment_has(make):
    run = make()
    reader, writer = run.reader([YES]), run.writer([CONCLUSION_REPLY])
    run_ending(run.state, reader, writer, run.record)
    # The Writer is not asked for a heading: the segment keeps what it had (none, here).
    assert run.state.segment("p1").heading is None
    assert "heading" not in writer.asked[0][2]


# ====================================================================== EN-3, the conclusion


def test_a_conclusion_that_names_a_truth_the_body_does_not_use_is_asked_for_again(make):
    run = make()
    reader = run.reader([YES])
    writer = run.writer(
        [
            {"text": "It weighs two kilograms, so buy it.", "truths": ["t1", "t4"]},
            CONCLUSION_REPLY,
        ]
    )

    result = run_ending(run.state, reader, writer, run.record)

    assert result.convincing and result.conclusion.truths == ("t1", "t2")
    retry = next(e for e in run.entries() if e.kind is EntryKind.RETRY)
    assert retry.data["step"] == "segment"
    assert "EN-3" in retry.data["error"] and "t4" in retry.data["error"]
    assert retry.data["output"] is not None
    # Only the usable conclusion was written to the record.
    assert [e.data["part"] for e in run.entries() if e.data.get("part") == CONCLUSION] == [
        CONCLUSION
    ]
    assert run.kinds().count("segment") == 5  # title, p1 to p3 and the conclusion
    run.assert_replays()


@pytest.mark.parametrize(
    "bad",
    [
        {"text": "A conclusion that rests on nothing.", "truths": []},
        {"text": "A conclusion on a truth nobody wrote.", "truths": ["t9"]},
        {"text": "Two paragraphs.\n\nThe second is not allowed.", "truths": ["t1"]},
        {"text": "   ", "truths": ["t1"]},
        ["not", "an", "object"],
    ],
)
def test_other_unusable_conclusions_are_asked_for_again(make, bad):
    run = make()
    result = run_ending(
        run.state,
        run.reader([YES]),
        run.writer([bad, CONCLUSION_REPLY]),
        run.record,
    )
    assert result.convincing
    assert run.kinds().count("retry") == 1
    run.assert_replays()


# ====================================================================== faults (Table 11)


def test_a_writer_that_cannot_write_the_conclusion_leaves_the_draft_as_it_stands(make):
    run = make()
    reader = run.reader([])
    writer = run.writer([BAD_REPLY, BAD_REPLY, BAD_REPLY])  # retries=2: three attempts
    mark = run.record.last_seq

    result = run_ending(run.state, reader, writer, run.record)

    assert result.end is EndingEnd.CUT_SHORT and result.cut_short and result.partial
    assert not result.convincing and result.verdict is None and result.conclusion is None
    assert result.fault.step == "segment" and result.fault.attempts == 3
    assert reader.requests == []  # no verdict was asked of a draft with no conclusion
    # One fault entry, written by the Writer role, and nothing else but the two retries.
    assert run.kinds(mark) == ["retry", "retry", "fault"]
    assert run.state.conclusion is None and run.state.phase is Phase.WRITING
    # The draft is handed over as it stands.
    run.hand_over()
    replayed = run.assert_replays()
    assert replayed.conclusion is None and replayed.phase is Phase.HANDED_OVER


def test_a_reader_that_fails_at_the_first_verdict_is_recorded_as_missing_and_the_run_goes_on(make):
    run = make()
    reader = run.reader([BAD_REPLY, BAD_REPLY, BAD_REPLY])
    writer = run.writer([CONCLUSION_REPLY])

    result = run_ending(run.state, reader, writer, run.record)

    assert result.end is EndingEnd.VERDICT_MISSING and result.verdict_missing
    assert result.verdict is None and not result.convincing and not result.cut_short
    assert (result.verdict_requests, result.revisions) == (1, 0)
    assert result.fault.kind.value == "verdict" and result.fault.attempts == 3
    faults = [e for e in run.entries() if e.kind is EntryKind.FAULT]
    assert len(faults) == 1 and faults[0].data["role"] == "reader"
    assert faults[0].data["step"] == "verdict"
    assert faults[0].refs == (result.fault.request_seq,)
    assert run.state.verdicts == ()
    run.hand_over()  # the run goes on to the hand-over
    run.assert_replays()


def test_a_reader_that_fails_at_a_later_verdict_leaves_the_pass_and_the_earlier_no(make):
    run = make()
    reader = run.reader([NO, BAD_REPLY, BAD_REPLY, BAD_REPLY])
    writer = run.writer([CONCLUSION_REPLY, {"rewrites": [REWRITE_P3], "unanswerable": []}])

    result = run_ending(run.state, reader, writer, run.record)

    assert result.end is EndingEnd.VERDICT_MISSING and not result.convincing
    assert result.verdict == NO  # the last verdict the Reader gave; the next one is missing
    assert (result.verdict_requests, result.revisions) == (2, 1)
    assert result.verdict_requests <= run.state.parameters.max_revisions + 1
    run.hand_over()
    run.assert_replays()


def test_a_writer_that_fails_at_a_rewrite_cuts_the_run_short_with_the_last_verdict_kept(make):
    run = make()
    reader = run.reader([NO])
    writer = run.writer([CONCLUSION_REPLY, BAD_REPLY, BAD_REPLY, BAD_REPLY])

    result = run_ending(run.state, reader, writer, run.record)

    assert result.end is EndingEnd.CUT_SHORT and result.partial
    assert result.verdict == NO and result.revisions == 0 and result.fault.step == "rewrite"
    assert run.kinds()[-3:] == ["retry", "retry", "fault"]
    assert run.kinds().count("fault") == 1
    run.hand_over()
    run.assert_replays()


def test_a_writer_that_fails_at_the_gaps_cuts_the_run_short(make):
    run = make(max_revisions=1)
    reply = {"rewrites": [REWRITE_P3], "unanswerable": []}
    writer = run.writer([CONCLUSION_REPLY, reply, BAD_REPLY, BAD_REPLY, BAD_REPLY])
    result = run_ending(run.state, run.reader([NO, NO_AGAIN]), writer, run.record)
    assert result.end is EndingEnd.CUT_SHORT and result.fault.step == "gap"
    assert result.verdict == NO_AGAIN and result.gaps == () and result.revisions == 1
    run.hand_over()
    run.assert_replays()


def test_a_run_that_is_cancelled_stops_between_requests(make):
    run = make()
    calls = []

    def cancel():
        calls.append(1)
        return True  # cancel before the conclusion

    reader, writer = run.reader([]), run.writer([])
    result = run_ending(run.state, reader, writer, run.record, should_cancel=cancel)
    assert result.end is EndingEnd.CANCELLED and result.cancelled and not result.convincing
    assert writer.asked == [] and reader.requests == []

    # Cancelled after the first verdict: no pass is made.
    run = make()
    flags = iter([False, False, True])  # before the conclusion, the verdict, the pass
    result = run_ending(
        run.state,
        run.reader([NO]),
        run.writer([CONCLUSION_REPLY]),
        run.record,
        should_cancel=lambda: next(flags),
    )
    assert result.cancelled and result.verdict == NO and result.revisions == 0
    run.hand_over()
    run.assert_replays()


# ====================================================================== the state must be ready


def test_the_ending_refuses_a_state_that_is_not_at_the_end_of_its_writing_loop(make):
    run = make()
    reader, writer = run.reader([YES]), run.writer([CONCLUSION_REPLY])
    run_ending(run.state, reader, writer, run.record)
    with pytest.raises(StateError):  # the conclusion is written already
        run_ending(run.state, reader, writer, run.record)

    other = RunState(PROJECT, PersuasiveParameters())
    with pytest.raises(StateError):
        run_ending(other, reader, writer, run.record)  # no agreement, no body


def test_a_state_with_planned_parts_left_is_refused_without_asking_the_writer(tmp_path):
    record = RecordWriter(tmp_path / "record.jsonl", Clock())
    state = RunState(PROJECT, PersuasiveParameters())
    state.select(SELECTION)
    state.begin_start("t1")
    state.propose(Proposal("t1", AGREED, THESIS))
    state.thesis_answer(YES)
    state.order(Ordering(AGREED))
    state.truths_answer(YES)
    state.start_outline()
    state.write_title(Segment(TITLE, PROMISE))
    state.apply_ruling(Ruling.none())
    state.write_segment(Segment("p1", "A first paragraph.", ("t1",)))
    writer = FakeWriterRole([CONCLUSION_REPLY], record=record)
    reader = FakeReader([YES], record=record)
    with pytest.raises(StateError) as refused:
        run_ending(state, reader, writer, record)
    assert refused.value.rule in {"WL-9", "WL-2"}
    assert writer.asked == [] and reader.requests == []
    record.close()


# ====================================================================== HO-6, the final verdict


def test_the_final_verdict_is_recorded_and_changes_nothing_and_the_record_still_replays(make):
    run = make()
    result = run_ending(run.state, run.reader([YES]), run.writer([CONCLUSION_REPLY]), run.record)
    assert result.convincing
    run.hand_over()
    final_text = "# The edited title\n\nThe edited text, shorter than the draft.\n"
    before = run.state.to_dict()
    reader = run.reader([ReaderVerdict.no("Editing lost the answer about rust.")])
    mark = run.record.last_seq

    final = final_verdict(run.state, reader, final_text)

    assert final.verdict == ReaderVerdict.no("Editing lost the answer about rust.")
    assert not final.missing and not final.convincing
    assert run.state.to_dict() == before  # HO-6: no action follows
    request, answer = (e for e in run.entries() if e.seq > mark)
    assert (request.kind, answer.kind) == (EntryKind.READER_REQUEST, EntryKind.READER_ANSWER)
    assert request.data["kind"] == "verdict" and request.data["text"] == final_text
    assert (final.request_seq, final.answer_seq) == (request.seq, answer.seq)
    assert answer.refs == (request.seq,)
    # The record, with the final verdict after the hand-over and the run end, replays to the
    # same state; a final yes is recorded the same way.
    run.record.append(EntryKind.RUN_END, Actor.CONTROLLER, {"outcome": "converged", "notes": []})
    replayed = run.assert_replays()
    assert replayed.phase is Phase.HANDED_OVER and replayed.verdicts == (YES,)
    assert final_verdict(run.state, run.reader([YES]), final_text).convincing


def test_a_final_verdict_after_a_no_still_replays(make):
    run = make(max_revisions=1)
    reader = run.reader([NO, NO_AGAIN])
    writer = run.writer(
        [CONCLUSION_REPLY, {"rewrites": [REWRITE_P3], "unanswerable": []}, {"unanswerable": []}]
    )
    assert run_ending(run.state, reader, writer, run.record).end is EndingEnd.NOT_CONVINCING
    run.hand_over()
    final_verdict(run.state, run.reader([YES]), "# Final\n\nFinal text.\n")
    replayed = run.assert_replays()
    assert replayed.verdicts == (NO, NO_AGAIN) and replayed.revisions == 1


def test_a_reader_fault_at_the_final_verdict_is_recorded_as_missing(make):
    run = make()
    run_ending(run.state, run.reader([YES]), run.writer([CONCLUSION_REPLY]), run.record)
    run.hand_over()
    reader = run.reader([BAD_REPLY, BAD_REPLY, BAD_REPLY])

    final = final_verdict(run.state, reader, "# Final\n\nFinal text.\n")

    assert final.missing and final.verdict is None and not final.convincing
    assert final.fault.kind.value == "verdict" and final.answer_seq is None
    assert run.kinds()[-1] == "fault" and run.kinds().count("fault") == 1
    run.assert_replays()


def test_the_final_verdict_is_refused_before_the_hand_over(make):
    run = make()
    run_ending(run.state, run.reader([YES]), run.writer([CONCLUSION_REPLY]), run.record)
    reader = run.reader([YES])
    with pytest.raises(ValueError, match="after the hand-over"):
        final_verdict(run.state, reader, "# Final\n\nText.\n")
    run.hand_over()
    with pytest.raises(ValueError, match="final text"):
        final_verdict(run.state, reader, "  ")
    assert reader.requests == []


def test_a_refused_try_leaves_the_state_as_it_was(make):
    """The ending tries a reply on a copy of the state: the copy changes, the state does not."""
    from shannon_writer.persuasive.ending import _trial

    run = make()
    run_ending(
        run.state, run.reader([NO]), run.writer([CONCLUSION_REPLY, BAD_REPLY] * 2), run.record
    )
    before = run.state.to_dict()
    trial = _trial(run.state)
    trial.begin_revision()
    trial.revise_segment(Rewrite("p3", "A different paragraph.", ("t3",), RewriteCause.REVISION))
    assert trial.to_dict() != before and run.state.to_dict() == before
    assert run.state.segment("p3").text != "A different paragraph."
