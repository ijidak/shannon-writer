"""The hand-over from a persuasive draft to Editing and Final draft (persuasive specification,
Section 5.6, Table 8; WT-5, HO-1 to HO-5, HO-7, RC-6; ADR 0029).

Every run here goes through the real Controller, Segmenter, Restructurer, Measurer and
Finalizer, over fake models. The run state is built directly with its operations. The scoring
model reads made-up code words: every truth names one tree (Alder, Birch, ...), and a sentence
conveys a key point when it names the tree its purpose names. Its links between paragraphs come
from a table keyed by the first word of each paragraph. Nothing here calls a model.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

import e2e_fakes
from shannon_writer.cli import main
from shannon_writer.core.conformance import CHECKS, Status, check_record
from shannon_writer.core.controller import RunRecord
from shannon_writer.core.errors import HeadingFault
from shannon_writer.core.record import OperationKind, Outcome
from shannon_writer.models import FakeScoringModel
from shannon_writer.modes.planner import metric_for
from shannon_writer.persuasive import (
    CONCLUSION,
    TITLE,
    Actor,
    EditingBrief,
    EntryKind,
    NewPart,
    Ordering,
    Proposal,
    ReaderRequest,
    ReaderVerdict,
    RecordWriter,
    Ruling,
    RulingKind,
    RunState,
    Segment,
    Selection,
    TruthText,
    read_record,
    replay,
)
from shannon_writer.persuasive.fakes import BAD_REPLY, FakeWriterRole
from shannon_writer.persuasive.handover import (
    FORM,
    REDRAFT_PROMPT,
    DisplacedAnswer,
    HandedOverPlanner,
    HandoverError,
    PersuasiveDrafter,
    Redraft,
    editing_plan,
    hand_over,
    purpose_statement,
)
from shannon_writer.persuasive.parameters import PersuasiveParameters
from shannon_writer.projects.model import Benefit, Persona, ProjectContent, Truth

# ====================================================================== the project

TREES = ("Alder", "Birch", "Cedar", "Dogwood", "Elm", "Fir", "Ginkgo", "Hazel")
SOUL = "# Gardener\n\nPlants one tree a year and wants it to last."
PROJECT = ProjectContent(
    name="Trees",
    truths=tuple(
        Truth(f"t{n}", f"{tree} wood is a made-up fact number {n}.")
        for n, tree in enumerate(TREES, 1)
    ),
    benefits=(Benefit("b1", "Plant a tree that outlives you."),),
    personas=(Persona("gardener", "Gardener", SOUL),),
)
PROMISE = "Plant one tree and never plant again."
THESIS = "The right tree outlives the gardener."
TITLE_TEXT = "The last tree you plant"


def paragraph(tree: str, *more: str) -> str:
    """Two signal sentences that name ``tree``, the first word being the tree."""
    return f"{tree} stands for this part. {' '.join(more) or f'{tree} is shown again here.'}"


# ====================================================================== the state


def agreed(truths=("t1", "t2", "t3", "t4")) -> RunState:
    state = RunState(PROJECT, PersuasiveParameters())
    state.select(Selection("b1", "gardener", PROMISE))
    state.begin_start(truths[0])
    state.propose(Proposal(truths[0], truths, THESIS))
    state.thesis_answer(ReaderVerdict.yes())
    state.order(Ordering(truths))
    state.truths_answer(ReaderVerdict.yes())
    state.start_outline()
    state.write_title(Segment(TITLE, TITLE_TEXT))
    return state


def write(state: RunState, text: str, truths=None) -> None:
    part = state.next_part
    state.write_segment(Segment(part.id, text, truths or part.truths, heading=part.heading))


def no_question(state: RunState) -> None:
    state.apply_ruling(Ruling.none())


def accept(state: RunState, question: str, truths, heading=None) -> str:
    asked = state.log_question(question)
    state.apply_ruling(
        Ruling(RulingKind.ACCEPT, "It matters.", asked.id, new_parts=(NewPart(truths, heading),))
    )
    return asked.id


CONCLUSION_TEXT = "Hazel closes the case for the right tree. Hazel asks the reader to plant it."


def six_segments(*, cedar: str | None = None, conclusion: str = CONCLUSION_TEXT) -> RunState:
    """Title; p1 (Alder); q1 accepted: p5 (Elm, with a heading); p2 (Birch); p3 (Cedar); q2
    accepted: p6 (Fir, no heading); p4 (Dogwood); the conclusion. Six body segments."""
    state = agreed()
    no_question(state)
    write(state, paragraph("Alder"))  # p1
    accept(state, "What about Elm?", ("t5",), heading="About Elm")
    write(state, paragraph("Elm"))  # p5
    no_question(state)
    write(state, paragraph("Birch"))  # p2
    no_question(state)
    write(state, cedar or paragraph("Cedar"))  # p3
    accept(state, "Is Fir true?", ("t6",))
    write(state, paragraph("Fir"))  # p6
    no_question(state)
    write(state, paragraph("Dogwood"))  # p4
    no_question(state)
    state.add_conclusion(Segment(CONCLUSION, conclusion, ("t1", "t2")))
    state.draft_verdict(ReaderVerdict.yes())
    return state


def no_headings() -> RunState:
    """Four proof steps and a conclusion, written without consulting: no heading at all."""
    state = agreed()
    state.stop_consulting()
    for tree in ("Alder", "Birch", "Cedar", "Dogwood"):
        write(state, paragraph(tree))
    state.add_conclusion(Segment(CONCLUSION, CONCLUSION_TEXT, ("t1",)))
    return state


def recorded_no_headings(record: RecordWriter, cedar: str | None = None) -> RunState:
    """``no_headings``, with every step written to ``record`` as docs/run-record.md says, so
    that the record replays."""
    state = RunState(PROJECT, PersuasiveParameters())
    truths = ("t1", "t2", "t3", "t4")
    record.append(
        EntryKind.RUN_START,
        Actor.CONTROLLER,
        {
            "type": "persuasive",
            "project": PROJECT.to_dict(),
            "parameters": state.parameters.to_dict(),
        },
    )
    selection = Selection("b1", "gardener", PROMISE)
    state.select(selection)
    record.append(EntryKind.SELECTION, Actor.WRITER, selection)
    start = state.begin_start("t1")
    draw = record.append(
        EntryKind.DRAW,
        Actor.CONTROLLER,
        {"start": start, "truth": "t1", "fixed": True, "candidates": []},
    )
    proposal = Proposal("t1", truths, THESIS)
    state.propose(proposal)
    record.append(EntryKind.PROPOSAL, Actor.WRITER, proposal, refs=[draw])
    asked = record.append(
        EntryKind.READER_REQUEST,
        Actor.CONTROLLER,
        ReaderRequest.thesis_request(SOUL, THESIS, PROMISE),
    )
    state.thesis_answer(ReaderVerdict.yes())
    yes = record.append(EntryKind.READER_ANSWER, Actor.READER, ReaderVerdict.yes(), refs=[asked])
    state.order(Ordering(truths))
    record.append(EntryKind.ORDERING, Actor.WRITER, Ordering(truths), refs=[yes])
    shown = [TruthText(t.id, t.statement, t.source) for t in PROJECT.truths[:4]]
    asked = record.append(
        EntryKind.READER_REQUEST,
        Actor.CONTROLLER,
        ReaderRequest.truths_request(SOUL, THESIS, PROMISE, shown),
    )
    agreement = state.truths_answer(ReaderVerdict.yes())
    yes2 = record.append(EntryKind.READER_ANSWER, Actor.READER, ReaderVerdict.yes(), refs=[asked])
    agreed_seq = record.append(EntryKind.AGREEMENT, Actor.CONTROLLER, agreement, refs=[yes, yes2])
    record.append(
        EntryKind.OUTLINE_CHANGE, Actor.CONTROLLER, state.start_outline(), refs=[agreed_seq]
    )
    title = Segment(TITLE, TITLE_TEXT)
    state.write_title(title)
    record.append(EntryKind.SEGMENT, Actor.WRITER, title)
    state.stop_consulting()  # as a Reader fault at the first consultation would
    record.append(
        EntryKind.FAULT,
        Actor.CONTROLLER,
        {"role": "reader", "step": "question", "attempts": 3, "error": "made up"},
    )
    for tree in ("Alder", "Birch", "Cedar", "Dogwood"):
        part = state.next_part
        text = cedar if tree == "Cedar" and cedar else paragraph(tree)
        segment = Segment(part.id, text, part.truths)
        state.write_segment(segment)
        record.append(EntryKind.SEGMENT, Actor.WRITER, segment)
    conclusion = Segment(CONCLUSION, CONCLUSION_TEXT, ("t1",))
    state.add_conclusion(conclusion)
    record.append(EntryKind.SEGMENT, Actor.WRITER, conclusion)
    return state


# ====================================================================== the fake scoring model

_KEY_POINTS = re.compile(r"Key points of this section, numbered:\n(.*?)\n\nThe text before", re.S)
_PAIR = re.compile(
    r"The first paragraph:\n(.*?)\n\nThe second paragraph, read directly after the first:\n(.*)",
    re.S,
)


def trees_in(text: str) -> set[str]:
    return {tree for tree in TREES if tree in text}


def scorer(links: dict[tuple[str, str], float] | None = None, default: float = 0.5):
    """A scoring function: ``filler`` sentences are noise, every other sentence is signal and
    conveys each key point that names a tree it names. A link is ``links[(first word of the
    first paragraph, first word of the second)]``, else ``default``."""
    links = links or {}

    def score(request) -> dict:
        answers: dict = {}
        context = request.context
        pair = _PAIR.search(context)
        sentence = context.rstrip().splitlines()[-1]
        noise = "filler" in sentence
        points: list[str] = []
        found = _KEY_POINTS.search(context)
        if found and found.group(1).strip() != "(none)":
            points = [line.split(". ", 1)[1] for line in found.group(1).splitlines()]
        for question in request.questions:
            if question.id == "disjointedness":
                assert pair is not None
                first, second = (pair.group(n).split()[0].strip("#") for n in (1, 2))
                value = links.get((first, second), default)
                top = max(step for step, _ in question.scale)
                answers[question.id] = round(value * top)
            elif question.id == "gain":
                answers[question.id] = 0 if noise else 3
            elif question.id == "reason":
                answers[question.id] = "irrelevant"
            elif question.id in ("repeats", "carrier"):
                answers[question.id] = question.options[-1]
            elif question.id == "conveyed":
                answers[question.id] = False
            else:  # key_point_<n>
                number = int(question.id.rsplit("_", 1)[1])
                statement = points[number - 1]
                answers[question.id] = not noise and bool(trees_in(statement) & trees_in(sentence))
        return answers

    return score


def components(links=None):
    return e2e_fakes.components(scoring=FakeScoringModel(default=scorer(links)))


# ====================================================================== running it


class Run:
    """One hand-over: the state, the record, the scripted Writer and the result."""

    def __init__(self, folder: Path, state: RunState, writer_replies=(), links=None, **options):
        self.folder = folder
        self.state = state
        self.record_path = folder / "record.jsonl"
        self.record = RecordWriter(self.record_path)
        self.writer = FakeWriterRole(list(writer_replies), record=self.record, retries=1)
        self.components = options.pop("made", None) or components(links)
        self.result = hand_over(state, self.writer, self.record, self.components, folder, **options)
        self.record.close()
        self.entries = read_record(self.record_path).entries

    def kinds(self) -> list[str]:
        return [entry.kind.value for entry in self.entries]

    def truths(self) -> list[tuple[tuple[str, ...], tuple[str, ...]]]:
        return [(p.sources, p.truths) for p in self.result.tracing.paragraphs]


def conforms(folder: Path) -> dict[str, tuple[Status, str]]:
    result = check_record(folder)
    lines = [f"{c.name}: {f.line()}" for c in result.checks for f in c.findings]
    assert result.conforms, "\n".join(lines)
    assert len(result.checks) == len(CHECKS) + 1  # and fixed-paragraph (HO-4)
    return {check.name: (check.status, check.summary) for check in result.checks}


# ====================================================================== the editing brief


def test_the_editing_brief_has_the_values_of_table_8():
    state = six_segments()
    made = editing_plan(state)
    brief = made.editing_brief
    assert brief.overall_thought == THESIS
    assert brief.reader_goal == "To obtain this benefit: Plant a tree that outlives you."
    assert brief.form == FORM == "Persuasive article"
    assert brief.reader == SOUL
    assert brief.title == TITLE_TEXT
    assert brief.sections == ("About Elm",)
    assert [p.part for p in brief.key_points] == ["p1", "p5", "p2", "p3", "p6", "p4"]
    assert all(p.weight == 1 for p in brief.key_points)
    assert brief.fixed_last == CONCLUSION
    assert [t.id for t in brief.truths] == [t.id for t in PROJECT.truths]
    assert EditingBrief.from_dict(json.loads(json.dumps(brief.to_dict()))) == brief

    # The purpose of each body segment: its question, its proof step, or both.
    by_part = {p.part: p.statement for p in brief.key_points}
    assert by_part["p5"] == "Answer the reader's question: What about Elm?"
    assert by_part["p1"] == "Prove to the reader: Alder wood is a made-up fact number 1."
    assert by_part["p2"] == purpose_statement(state, state.segment("p2"))


def test_the_plan_the_controller_reads_carries_the_same_values():
    state = six_segments()
    made = editing_plan(state)
    brief, outline = made.plan.brief, made.plan.outline
    assert brief.overall_thought == THESIS and brief.form == FORM and brief.reader == SOUL
    assert brief.title == TITLE_TEXT
    assert outline.metric == metric_for(brief)  # as the Planner derives it (PL-2)
    assert [s.heading for s in outline.sections] == [TITLE_TEXT, "About Elm"]
    assert [[p.id for p in s.key_points] for s in outline.sections] == [
        ["p1"],
        ["p5", "p2", "p3", "p6", "p4"],
    ]
    assert outline.problems() == []
    assert [h.text for h in brief.headings] == ["About Elm"]
    assert "t3: Cedar wood is a made-up fact number 3." in brief.source_material
    assert made.fix_last and made.segments[-1].part == CONCLUSION
    assert made.draft.startswith(f"# {TITLE_TEXT}\n\n")


def test_a_draft_with_no_heading_is_one_section_under_the_title():
    made = editing_plan(no_headings())
    assert made.editing_brief.sections == ()
    (section,) = made.plan.outline.sections
    assert section.heading == TITLE_TEXT
    assert [p.id for p in section.key_points] == ["p1", "p2", "p3", "p4"]
    assert made.plan.brief.headings == ()


def test_there_is_nothing_to_hand_over_before_a_body_segment():
    with pytest.raises(ValueError, match="HO-1"):
        editing_plan(agreed())


# ====================================================================== whole runs


def test_a_six_segment_draft_goes_through_editing_with_its_conclusion_last(tmp_path):
    run = Run(tmp_path / "run", six_segments())
    result = run.result
    assert result.outcome is Outcome.CONVERGED
    assert result.text is not None
    assert result.text.rstrip().endswith("Hazel asks the reader to plant it.")
    assert run.state.phase.value == "handed_over"

    # The record: the hand-over, then one edit_pass per pass, each referring to it.
    passes = result.run.report.passes
    assert run.kinds() == ["handover"] + ["edit_pass"] * len(passes)
    handover, *edits = run.entries
    assert handover.seq == result.handover_seq
    assert EditingBrief.from_dict(handover.data) == result.plan.editing_brief
    assert [e.data for e in edits] == [p.to_dict() for p in passes]
    assert all(e.refs == (handover.seq,) for e in edits)
    assert result.edit_pass_seqs == tuple(e.seq for e in edits)

    # The Controller's own record, in the same folder: type persuasive, conclusion fixed.
    controller = RunRecord.load(tmp_path / "run")
    assert controller.writing_type == "persuasive"
    assert controller.journal["planning"][0]["source"] == "given"
    assert controller.journal["drafting"][0]["source"] == "given"
    assert controller.fixed_paragraph == "p8"  # p0 is the title, p2 the heading
    assert all(p.structure.paragraphs[-1].fixed for p in controller.passes)

    # The truths of every paragraph (HO-7), at the level of the final text.
    assert result.tracing.level == "final"
    assert run.truths() == [
        (("p1",), ("t1",)),
        (("p5",), ("t5",)),
        (("p2",), ("t2",)),
        (("p3",), ("t3",)),
        (("p6",), ("t6",)),
        (("p4",), ("t4",)),
        ((CONCLUSION,), ("t1", "t2")),
    ]
    assert [p.heading for p in result.tracing.paragraphs] == [None] + ["About Elm"] * 6
    assert result.tracing.displaced == ()
    assert not result.tracing.conclusion_removed

    # shannon check passes, with plan-spread not applicable.
    checks = conforms(tmp_path / "run")
    assert checks["plan-spread"][0] is Status.NOT_APPLICABLE
    assert "do not apply" in checks["plan-spread"][1]
    assert checks["fixed-paragraph"][0] is Status.PASS


def test_shannon_check_passes_on_the_run_folder(tmp_path, capsys):
    Run(tmp_path / "run", six_segments())
    assert main(["check", str(tmp_path / "run")]) == 0
    last = capsys.readouterr().out.splitlines()[-1]
    count = len(CHECKS) + 1
    assert last == (
        f"{count} checks: {count - 1} passed, 0 failed, 1 not applicable. The run conforms."
    )


# Cedar -> Fir is a poor link and Dogwood -> Fir a good one, so the reorder step moves Fir (the
# answer to q2, raised by Cedar) after Dogwood. "About" -> Elm keeps Elm first in its section.
MOVE_FIR = {("Cedar", "Fir"): 1.0, ("Dogwood", "Fir"): 0.0, ("About", "Elm"): 0.0}


def test_an_answer_the_edit_loop_moves_is_listed_as_displaced(tmp_path):
    run = Run(tmp_path / "run", six_segments(), links=MOVE_FIR)
    result = run.result
    first = result.run.report.passes[0]
    assert OperationKind.MOVE in [o.kind for o in first.operations]
    edited = result.run.report.final.structure
    order = [p.sources[0] for p in result.tracing.paragraphs]
    assert order.index("p6") == order.index("p4") + 1  # Fir now follows Dogwood
    assert order[-1] == CONCLUSION

    (displaced,) = result.tracing.displaced
    assert displaced == DisplacedAnswer(
        part="p6",
        question="q2",
        question_text="Is Fir true?",
        raised_by="p3",
        now_after=displaced.now_after,
        why=displaced.why,
    )
    assert displaced.now_after == "p4"
    assert "now follows p4, not p3" in displaced.why
    # Elm still directly follows Alder, which raised q1: it is not listed.
    assert "p5" not in {d.part for d in result.tracing.displaced}
    # The truths still travel with each paragraph.
    assert dict((p.sources[0], p.truths) for p in result.tracing.paragraphs)["p6"] == ("t6",)
    assert edited.paragraphs[-1].fixed
    conforms(tmp_path / "run")


REDRAFT_REPLY = {"text": "Cedar is proved again by this new sentence.", "truths": ["t3", "t7"]}


def test_a_missing_key_point_is_redrafted_by_the_persuasive_writer_with_its_truths(tmp_path):
    vague = "Something is said here without a name. More of the same follows it."
    run = Run(tmp_path / "run", six_segments(cedar=vague), writer_replies=[REDRAFT_REPLY])
    result = run.result
    assert result.outcome is Outcome.CONVERGED

    # The Writer of this flow was asked, with its own prompt and the truths as material.
    ((name, prompt, payload),) = run.writer.asked
    assert (name, prompt) == ("redraft", REDRAFT_PROMPT)
    assert [p["part"] for p in payload["key_points"]] == ["p3"]
    assert payload["key_points"][0]["rested_on"] == ["t3"]
    assert payload["thesis"] == THESIS and payload["soul_document"] == SOUL
    assert len(payload["truths"]) == len(PROJECT.truths)
    system = run.writer.model.calls[0].system
    assert system.startswith("You are the Writer of a persuasive article.")

    # The redraft entry holds the new text and the truths it rests on (HO-5).
    assert run.kinds()[:2] == ["handover", "redraft"]
    redraft = run.entries[1]
    assert redraft.actor.value == "writer" and redraft.refs == (result.handover_seq,)
    assert Redraft.from_dict(redraft.data) == Redraft(
        ("p3",), 1, "About Elm", REDRAFT_REPLY["text"], ("t3", "t7")
    )
    ((made, seq),) = result.redrafts
    assert seq == redraft.seq and made.truths == ("t3", "t7")

    # The Controller put it in before the conclusion, and the tracing names it.
    journal = RunRecord.load(tmp_path / "run").journal
    (entry,) = journal["redrafts"]
    assert entry["text"] == REDRAFT_REPLY["text"]
    traced = {p.sources: p.truths for p in result.tracing.paragraphs}
    assert traced[("redraft-1",)] == ("t3", "t7")
    assert result.tracing.paragraphs[-1].sources == (CONCLUSION,)
    assert result.tracing.paragraphs[-2].sources == ("redraft-1",)
    conforms(tmp_path / "run")


def test_a_redraft_the_writer_cannot_give_is_a_fault_and_the_run_carries_on(tmp_path):
    vague = "Something is said here without a name. More of the same follows it."
    run = Run(tmp_path / "run", six_segments(cedar=vague), writer_replies=[BAD_REPLY] * 2 * 3)
    result = run.result
    assert result.outcome is Outcome.PARTIAL  # the key point was left missing (ADR 0016)
    assert "fault" in run.kinds() and "redraft" not in run.kinds()
    assert result.redrafts == ()
    assert result.tracing.level == "final"
    assert any("p3" in note for note in result.run.report.notes)
    conforms(tmp_path / "run")


def test_a_draft_with_no_heading_goes_through(tmp_path):
    run = Run(tmp_path / "run", no_headings())
    result = run.result
    assert result.outcome is Outcome.CONVERGED
    assert result.run.outline.headings == ()
    assert {p.section for p in result.run.report.final.structure.paragraphs} == {0}
    assert [p.heading for p in result.tracing.paragraphs] == [None] * 5
    assert run.truths() == [
        (("p1",), ("t1",)),
        (("p2",), ("t2",)),
        (("p3",), ("t3",)),
        (("p4",), ("t4",)),
        ((CONCLUSION,), ("t1",)),
    ]
    assert result.text.rstrip().endswith("Hazel asks the reader to plant it.")
    checks = conforms(tmp_path / "run")
    assert checks["plan-spread"][0] is Status.NOT_APPLICABLE


def test_a_conclusion_that_is_all_noise_is_reported_removed(tmp_path):
    noise = "Hazel filler line one. Hazel filler line two."
    run = Run(tmp_path / "run", six_segments(conclusion=noise))
    tracing = run.result.tracing
    assert tracing.conclusion_removed
    assert CONCLUSION not in {s for p in tracing.paragraphs for s in p.sources}
    assert any("removed the conclusion whole" in note for note in run.result.notes)
    conforms(tmp_path / "run")


def test_a_draft_cut_short_with_no_conclusion_fixes_nothing(tmp_path):
    state = agreed()
    state.stop_consulting()
    for tree in ("Alder", "Birch", "Cedar"):
        write(state, paragraph(tree))
    run = Run(tmp_path / "run", state)
    assert run.result.plan.editing_brief.fixed_last is None
    assert RunRecord.load(tmp_path / "run").fixed_paragraph is None
    assert run.result.notes[0].startswith("The draft was handed over with no conclusion")
    result = check_record(tmp_path / "run")
    assert result.conforms and len(result.checks) == len(CHECKS)


def test_a_cancelled_hand_over_stops_before_any_request(tmp_path):
    run = Run(tmp_path / "run", six_segments(), should_cancel=lambda: True)
    assert run.result.cancelled
    assert run.result.outcome is Outcome.REJECTED and run.result.text is None
    assert run.kinds() == ["handover"]
    assert run.result.tracing.level is None


def test_progress_events_reach_the_caller(tmp_path):
    seen = []
    Run(tmp_path / "run", six_segments(), progress=seen.append)
    assert any(event.kind.value == "pass" for event in seen)
    assert seen[-1].kind.value == "outcome"


# ====================================================================== hand-over bugs are loud


class RefusesTheDraft:
    """A Segmenter that refuses the first draft it is given, as if its headings were wrong."""

    def __init__(self, inner):
        self.inner, self.refused = inner, False

    def segment(self, text, outline):
        if not self.refused:
            self.refused = True
            raise HeadingFault(("the headings do not match",))
        return self.inner.segment(text, outline)

    def render(self, structure):
        return self.inner.render(structure)


def test_a_draft_the_controller_rejects_is_a_hand_over_bug_not_a_fallback(tmp_path):
    made = components()
    made.segmenter = RefusesTheDraft(made.segmenter)
    with pytest.raises(HandoverError, match="rejected the draft"):
        Run(tmp_path / "run", six_segments(), made=made)
    assert json.loads((tmp_path / "run" / "run.json").read_text())["status"] == "failed"


def test_the_planner_and_the_first_draft_are_never_asked_for():
    state = six_segments()
    plan = editing_plan(state).plan
    with pytest.raises(HandoverError, match="rejected the plan"):
        HandedOverPlanner().plan(plan.brief, ("PL-4: bad",))
    record = object()  # never written to: draft() is refused before anything is recorded
    drafter = PersuasiveDrafter(state, object(), record, 1, plan.outline)  # type: ignore[arg-type]
    with pytest.raises(HandoverError, match="rejected the draft"):
        drafter.draft(plan.outline, plan.brief)


def test_a_redraft_reply_must_rest_on_truths_of_the_project(tmp_path):
    vague = "Something is said here without a name. More of the same follows it."
    replies = [
        {"text": "Cedar again.", "truths": []},
        {"text": "Cedar again.", "truths": ["t99"]},
        {"text": "## Heading\n\nCedar again.", "truths": ["t3"]},
        REDRAFT_REPLY,
    ]
    folder = tmp_path / "run"
    state = six_segments(cedar=vague)
    record = RecordWriter(folder / "record.jsonl")
    writer = FakeWriterRole(replies, record=record, retries=3)
    result = hand_over(state, writer, record, components(), folder)
    record.close()
    retries = [e for e in read_record(folder / "record.jsonl").entries if e.kind.value == "retry"]
    errors = [e.data["error"] for e in retries]
    assert "at least one truth" in errors[0]
    assert "t99" in errors[1]
    assert "heading line" in errors[2]
    assert result.redrafts[0][0].truths == ("t3", "t7")


# ====================================================================== replay


def test_a_record_with_the_hand_over_redrafts_and_passes_replays(tmp_path):
    vague = "Something is said here without a name. More of the same follows it."
    folder = tmp_path / "run"
    record = RecordWriter(folder / "record.jsonl")
    state = recorded_no_headings(record, cedar=vague)
    writer = FakeWriterRole([REDRAFT_REPLY], record=record)
    result = hand_over(state, writer, record, components(), folder)
    record.close()
    contents = read_record(folder / "record.jsonl")
    kinds = [entry.kind.value for entry in contents.entries]
    handover = kinds.index("handover")
    assert kinds[handover:] == ["handover", "redraft"] + ["edit_pass"] * len(
        result.run.report.passes
    )
    replayed = replay(contents)
    assert replayed.state.phase.value == "handed_over"
    assert replayed.steps[-1].article == replayed.after(handover + 1).article
    assert result.tracing.paragraphs[-2].sources == ("redraft-1",)
    conforms(folder)
